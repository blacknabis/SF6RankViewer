"""Local desktop setup. No OBS writes, public API routes or credentials in preferences."""

import json
import os
import re
from contextlib import closing, suppress
from pathlib import Path
from threading import Lock

from sf6viewer.infrastructure.storage.app_paths import atomic_write_bytes

from . import broadcast, simulcast
from .broadcast import SCENES, Data, _Link


def _name(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 512


def _valid(data: Data) -> bool:
    scenes = data.get("scenes")
    if (
        data.get("version") != 1
        or any(type(data.get(k)) is not bool for k in ("switch", "youtube", "vertical"))
        or not all(_name(data.get(k)) for k in ("profile", "collection"))
        or not isinstance(scenes, dict)
        or not (data["switch"] or data["youtube"])
        or (data["vertical"] and not data["youtube"])
    ):
        return False
    if data["switch"]:
        if (
            set(scenes) != {"rank", "game"}
            or not all(map(_name, scenes.values()))
            or scenes["rank"] == scenes["game"]
            or not _name(data.get("source"))
        ):
            return False
    elif scenes or data.get("source"):
        return False
    return not data["youtube"] or bool(re.fullmatch("[a-f0-9]{64}", str(data.get("host_sha256"))))


def _outputs_busy(link: _Link) -> bool:
    main = link.request("GetStreamStatus")
    return bool(
        main["outputActive"]
        or main.get("outputReconnecting")
        or any(
            o["outputActive"] and o["outputName"] in broadcast.OUTPUTS.values()
            for o in link.request("GetOutputList")["outputs"]
        )
    )


def _available(link: _Link, root: Path, scope: Data, vertical: bool) -> bool:
    try:
        plugins = Path(os.environ["APPDATA"]) / "obs-studio/plugin_config"
        return simulcast.approved(link, root, plugins, scope, vertical) and (
            not vertical or not simulcast.vendor(link, "status")["streaming"]
        )
    except Exception:
        # Optional plugins must never prevent standalone scene switching.
        return False


def _scan(link: _Link, root: Path, *, outputs: bool) -> Data:
    cfg = {
        "version": 1,
        "profile": link.request("GetProfileList")["currentProfileName"],
        "collection": link.request("GetSceneCollectionList")["currentSceneCollectionName"],
        "youtube": True,
        "vertical": True,
        "host_sha256": "",
    }
    # Only the digest of the main host is used for matching. No URLs cross the bridge.
    if outputs:
        with suppress(Exception):
            cfg["host_sha256"] = simulcast.server_digest(link)
    horizontal = bool(cfg["host_sha256"]) and _available(link, root, cfg, False)
    result = {
        **cfg,
        "youtube": horizontal,
        "vertical": horizontal and _available(link, root, cfg, True),
        "studio": link.request("GetStudioModeEnabled")["studioModeEnabled"],
        "scenes": [s["sceneName"] for s in link.request("GetSceneList")["scenes"]],
        "sources": [
            s["inputName"]
            for s in link.request("GetInputList")["inputs"]
            if s.get("unversionedInputKind", s.get("inputKind"))
            in ("game_capture", "window_capture")
        ],
        "busy": _outputs_busy(link),
    }
    if not simulcast.in_scope(link, cfg):
        raise ValueError("OBS changed during inspection")
    return result


class ObsSetup:
    """Apply preferences on next launch. Preserve the running worker until shutdown."""

    def __init__(self, root: Path) -> None:
        self.path = root / "obs.json"
        self.runtime = root / "runtime"
        self._lock = Lock()
        self._probe: Data | None = None
        self.legacy = self._protected()
        self.invalid = False
        self.active: Data | None = None
        if not self.legacy and self.path.exists():
            try:
                data = simulcast.read_json(self.path)
                if _valid(data):
                    self.active = data
                else:
                    self.invalid = True
            except (OSError, ValueError):
                self.invalid = True
        self.saved = self.active

    def _protected(self) -> bool:
        if "LOCALAPPDATA" not in os.environ:
            return False
        old = broadcast._helper()
        return any((old / f).exists() for f in ("viewer.enabled", "scope.json"))

    def status(self) -> Data:
        with self._lock:
            data = self.saved or {}
            if self.legacy:
                try:
                    from .match_hud import GAME

                    old = broadcast._helper()
                    legacy = simulcast.read_json(old / "scope.json")
                    data = {
                        "profile": legacy["profile"],
                        "collection": legacy["collection"],
                        "scenes": SCENES,
                        "source": GAME,
                        "switch": not (old / "pause-scenes").exists(),
                        "youtube": not (old / "disabled").exists(),
                        "vertical": not (old / "vertical.disabled").exists(),
                    }
                except (OSError, KeyError, ValueError, TypeError):
                    data = {}
            return {
                "legacy": self.legacy,
                "invalid": self.invalid,
                "pending": self.saved != self.active,
                "configured": bool(data),
                "settings": {
                    k: data[k]
                    for k in (
                        "profile",
                        "collection",
                        "scenes",
                        "source",
                        "switch",
                        "youtube",
                        "vertical",
                    )
                    if k in data
                },
            }

    def inspect(self, outputs: bool = False) -> Data:
        with self._lock:
            self._probe = None
            try:
                with closing(broadcast._Link()) as link:
                    info = _scan(link, self.runtime, outputs=outputs is True)
                self._probe = info
                return {"ok": True, **{k: v for k, v in info.items() if k != "host_sha256"}}
            except Exception:
                return {"ok": False, "code": "offline"}

    def save(self, options: Data) -> Data:
        with self._lock:
            if self.legacy or self._protected() or self.invalid:
                return {"ok": False, "code": "protected"}
            try:
                if options == {"disable": True} and self.saved:
                    # A running worker keeps its snapshot and any paired streams.
                    if self._probe and self._probe["busy"]:
                        return {"ok": False, "code": "live"}
                    self.path.unlink(missing_ok=True)
                    self.saved = None
                else:
                    result = self._validated(options)
                    if "code" in result:
                        return {"ok": False, **result}
                    atomic_write_bytes(
                        self.path, json.dumps(result, ensure_ascii=False).encode("utf-8")
                    )
                    self.saved = result
                self._probe = None
                return {"ok": True, "pending": self.saved != self.active}
            except ConnectionError:
                return {"ok": False, "code": "offline"}
            except OSError:
                return {"ok": False, "code": "storage"}
            except Exception:
                return {"ok": False, "code": "offline"}

    def _validated(self, options: Data) -> Data:
        probe = self._probe
        if probe is None or not isinstance(options, dict):
            return {"code": "scan"}
        if any(type(options.get(k)) is not bool for k in ("switch", "youtube", "vertical")):
            return {"code": "invalid"}
        with closing(broadcast._Link()) as link:
            info = _scan(link, self.runtime, outputs=options["youtube"])
            if info["busy"]:
                return {"code": "live"}
            if any(
                probe[k] != info[k] or options.get(k) != info[k] for k in ("profile", "collection")
            ):
                return {"code": "changed"}
            data: Data = {
                "version": 1,
                "profile": info["profile"],
                "collection": info["collection"],
                "switch": options["switch"],
                "youtube": options["youtube"],
                "vertical": options["vertical"],
                "scenes": {},
                "source": "",
            }
            if data["switch"]:
                scenes = {k: options.get(k) for k in ("rank", "game")}
                if info["studio"]:
                    return {"code": "studio"}
                if (
                    any(v not in info["scenes"] for v in scenes.values())
                    or options.get("source") not in info["sources"]
                ):
                    return {"code": "scenes"}
                data.update(scenes=scenes, source=options["source"])
            if data["youtube"]:
                if (
                    not info["youtube"]
                    or not probe["youtube"]
                    or info["host_sha256"] != probe["host_sha256"]
                    or (data["vertical"] and not (info["vertical"] and probe["vertical"]))
                ):
                    return {"code": "outputs"}
                data["host_sha256"] = info["host_sha256"]
            if not _valid(data):
                return {"code": "invalid"}
            if not simulcast.in_scope(link, data) or _outputs_busy(link):
                return {"code": "changed"}
            return data
