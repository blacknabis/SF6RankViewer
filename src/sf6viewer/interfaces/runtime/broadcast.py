"""Desktop-only OBS status and restricted SF6 scene selection."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from collections import deque
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Any

import psutil
from websocket import WebSocket

SCENES = {"rank": "SF6 ① 랭킹 · 전적", "game": "SF6 ② 게임 전체화면"}
OUTPUTS = {
    "cz": "adv_stream",
    "yt": "aitum_multi_output_YouTube",
    "vertical": "vertical_canvas_stream_YouTube Vertical",
}
type Data = dict[str, Any]


def _digest(value: str) -> str:
    return base64.b64encode(hashlib.sha256(value.encode()).digest()).decode()


class _Link:
    """OBS WebSocket v5 on loopback. Only the background worker subscribes to output events."""

    def __init__(self, *, events: bool = False) -> None:
        self.events: deque[Data] = deque()
        path = Path(os.environ["APPDATA"]) / "obs-studio/plugin_config/obs-websocket/config.json"
        config = json.loads(path.read_text(encoding="utf-8-sig"))
        if not (config["server_enabled"] and config["auth_required"] and config["server_password"]):
            raise ValueError("OBS authentication unavailable")
        port = int(config["server_port"])
        self.ws = WebSocket()
        self.ws.settimeout(1.5)
        self.serial = 0
        try:
            self.ws.connect(  # type: ignore[no-untyped-call]
                f"ws://127.0.0.1:{port}", http_no_proxy=["127.0.0.1"], redirect_limit=0
            )
            auth = self._receive(0)["authentication"]
            secret = _digest(config["server_password"] + auth["salt"])
            self._send(
                1,
                {
                    "rpcVersion": 1,
                    "eventSubscriptions": (1 << 6 | 1 << 9) if events else 0,
                    "authentication": _digest(secret + auth["challenge"]),
                },
            )
            self._receive(2)
        except Exception:
            self.close()
            raise

    def _send(self, op: int, data: Data) -> None:
        self.ws.send(json.dumps({"op": op, "d": data}))

    def _receive(self, op: int) -> Data:
        deadline = monotonic() + 3
        while True:
            response = json.loads(self.ws.recv())
            if op != 7 or response["op"] != 5:
                break
            if monotonic() > deadline or len(self.events) >= 256:
                raise TimeoutError("OBS event backlog")
            self.events.append(response["d"])
        if response["op"] != op or not isinstance(response["d"], dict):
            raise ValueError("Unexpected OBS response")
        data: Data = response["d"]
        return data

    def request(self, kind: str, **params: object) -> Data:
        self.serial += 1
        rid = str(self.serial)
        self._send(6, {"requestType": kind, "requestId": rid, "requestData": params})
        reply = self._receive(7)
        if reply["requestId"] != rid or not reply["requestStatus"]["result"]:
            raise ValueError("OBS request failed")
        data: Data = reply.get("responseData", {})
        return data

    def close(self) -> None:
        with suppress(Exception):
            self.ws.close(timeout=0.2)


def _helper() -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "CodexOBS/SF6Dual"


def _last_switch() -> Data:
    """Expose only known labels, never the contents of local logs."""
    with suppress(OSError, KeyError, ValueError, psutil.Error):
        root = _helper()
        path = root / "scenes.log"
        with path.open("rb") as log:
            log.seek(max(0, path.stat().st_size - 16384))
            lines = log.read().decode("utf-8", "replace").splitlines()
        result: Data = {"running": False}
        for line in reversed(lines):
            if "reason" not in result and "Switch to " in line:
                found = re.search(
                    r"(\d\d:\d\d:\d\d),\d+ INFO Switch to .+ "
                    r"\((match|training|absent|ambiguous)\)$",
                    line,
                )
                if found:
                    result.update(at=found[1], reason=found[2])
            if "running_pid" not in result and "Running pid=" in line:
                result["running_pid"] = int(line.rsplit("=", 1)[1])
            if "reason" in result and "running_pid" in result:
                break
        pid = result.pop("running_pid", None)
        if pid and not (root / "pause-scenes").exists():
            with suppress(psutil.Error):
                result["running"] = str(root / "scenes.py") in psutil.Process(pid).cmdline()
        return result
    return {"running": False}


class Broadcast:
    def __init__(self, config: Data | None = None) -> None:
        self.config = config
        self.automation_status: Callable[[], Data] | None = None
        self._lock = Lock()
        self._link: _Link | None = None
        self._previous: dict[str, tuple[float, int, int]] = {}
        self._last_live = False

    def _disconnect(self) -> None:
        if self._link:
            self._link.close()
        self._link = None
        self._previous.clear()

    def close(self) -> None:
        with self._lock:
            self._disconnect()

    def poll(self, target: str | None = None, expected: str | None = None) -> Data:
        with self._lock:
            try:
                if self._link is None:
                    self._link = _Link()
                data = self._read(self._link, target, expected)
                if data["state"] == "ok":
                    self._last_live = any(row["active"] for row in data["outputs"].values())
                return data
            except Exception:
                self._disconnect()
                return {"state": "offline"}

    def exit_warning(self) -> str:
        """Read status only. Closing the viewer must never send a stop command."""
        data = self.poll()
        labels = {
            "cz": "기본 방송" if self.config else "치지직",
            "yt": "YouTube 가로",
            "vertical": "YouTube 세로",
        }
        active = [labels[k] for k, row in data.get("outputs", {}).items() if row["active"]]
        auto = self.automation_status() if self.automation_status else {}
        if active:
            detail = "송출 중인 방송  " + ", ".join(active)
        elif auto.get("paired") or (data.get("state") != "ok" and self._last_live):
            detail = "방송이 모두 종료됐는지 확인되지 않았습니다."
        else:
            return ""
        return (
            detail + "\n\n뷰어를 닫으면 자동 전환과 추가 송출 종료 연동이 중단됩니다.\n"
            "OBS에서 방송을 중단하고 각 송출이 종료됐는지 확인해 주세요.\n\n"
            "그래도 뷰어를 종료하시겠습니까?"
        )

    def _read(self, link: _Link, target: str | None, expected: str | None) -> Data:
        req = link.request
        collection = self.config["collection"] if self.config else "SF6"
        if req("GetSceneCollectionList")["currentSceneCollectionName"] != collection:
            self._previous.clear()
            return {"state": "collection"}
        studio = req("GetStudioModeEnabled")["studioModeEnabled"]
        profile = req("GetProfileList")["currentProfileName"]
        scope = self.config or json.loads(
            (_helper() / "scope.json").read_text(encoding="utf-8-sig")
        )
        scenes = self.config["scenes"] if self.config else SCENES
        if profile != scope["profile"]:
            self._previous.clear()
            return {"state": "profile"}
        scene = req("GetCurrentProgramScene")["currentProgramSceneName"]
        action = ""
        if target is not None:
            if (
                studio
                or target not in scenes
                or expected is None
                or expected not in scenes
                or scene != scenes[expected]
                or target == expected
            ):
                action = "blocked"
            else:
                req("SetCurrentProgramScene", sceneName=scenes[target])
                scene = req("GetCurrentProgramScene")["currentProgramSceneName"]
                action = "changed" if scene == scenes[target] else "pending"
        current = next((key for key, name in scenes.items() if name == scene), "other")
        stats = req("GetStats")
        outputs = {o["outputName"]: o["outputActive"] for o in req("GetOutputList")["outputs"]}
        rows: Data = {}
        for key, name in OUTPUTS.items():
            if self.config and key != "cz" and not self.config[
                "youtube" if key == "yt" else "vertical"
            ]:
                continue
            if self.config and key == "cz":
                info = req("GetStreamStatus")
            elif outputs.get(name):
                info = req("GetOutputStatus", outputName=name)
            else:
                info = {"outputActive": False}
            if not info["outputActive"]:
                self._previous.pop(key, None)
                rows[key] = {"active": False}
                continue
            now = monotonic()
            count = int(info["outputBytes"])
            drops = int(info["outputSkippedFrames"])
            duration = int(info["outputDuration"])
            old = self._previous.get(key)
            rate = None
            if old and 0.2 < now - old[0] < 10 and count >= old[1] and duration >= old[2]:
                rate = round(8 * (count - old[1]) / (now - old[0]) / 1e6, 2)
            self._previous[key] = (now, count, duration)
            rows[key] = {
                "active": bool(info["outputActive"]),
                "rate": rate,
                "drop": drops,
                "reconnect": bool(info["outputReconnecting"]),
                "congestion": float(info["outputCongestion"]) > 0.5,
                "seconds": duration // 1000,
            }
        return {
            "state": "ok",
            "switch": bool(scenes),
            "custom": self.config is not None,
            "scene": current,
            "studio": bool(studio),
            "action": action,
            "fps": round(stats["activeFps"], 1),
            "outputs": rows,
            "auto": self.automation_status() if self.automation_status else _last_switch(),
        }
