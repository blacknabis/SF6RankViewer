"""Only follow a fresh OBS main-stream start for the local, approved SF6 profile."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

from .broadcast import OUTPUTS, Data, _Link

HORIZONTAL = "aitum-multistream"
VERTICAL = "aitum-vertical-canvas"
YT = "YouTube"
PORTRAIT = "YouTube Vertical"
YOUTUBE_SERVER = "rtmps://a.rtmps.youtube.com:443/live2"


def read_json(path: Path) -> Data:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("Invalid configuration")
    return data


def in_scope(link: _Link, scope: Data) -> bool:
    return bool(
        (scope.get("version") == 1 or scope["collection"] == "SF6")
        and link.request("GetSceneCollectionList")["currentSceneCollectionName"]
        == scope["collection"]
        and link.request("GetProfileList")["currentProfileName"] == scope["profile"]
    )


def vendor(link: _Link, action: str) -> Data:
    if action in {"get_outputs", "start_output", "stop_output"}:
        name = HORIZONTAL
        params: Data = {} if action == "get_outputs" else {"name": YT}
    elif action in {"status", "start_streaming", "stop_streaming"}:
        name = VERTICAL
        params = {"width": 1080, "height": 1920}
    else:
        raise ValueError("Unsupported output")
    result: Data = link.request(
        "CallVendorRequest", vendorName=name, requestType=action, requestData=params
    )["responseData"]
    if not result.get("success"):
        raise ValueError("Output request failed")
    return result


def server_digest(link: _Link) -> str:
    service = link.request("GetStreamServiceSettings")
    endpoint = urlsplit(service["streamServiceSettings"]["server"])
    if service["streamServiceType"] != "rtmp_custom" or not endpoint.hostname:
        return ""
    if endpoint.scheme not in ("rtmp", "rtmps"):
        return ""
    return hashlib.sha256(endpoint.hostname.encode()).hexdigest()


def approved(link: _Link, root: Path, plugins: Path, scope: Data, vertical: bool) -> bool:
    if scope.get("version") == 1 and (
        scope.get("youtube") is not True or (vertical and scope.get("vertical") is not True)
    ):
        return False
    if (root / "disabled").exists() or not in_scope(link, scope):
        return False
    if not scope.get("host_sha256") or server_digest(link) != scope["host_sha256"]:
        return False
    outputs = vendor(link, "get_outputs")["outputs"]
    if [o["vertical"] for o in outputs if o["name"] == YT] != [False]:
        return False
    cfg = read_json(plugins / "aitum-multistream/config.json")
    found = [
        o
        for p in cfg["profiles"]
        if p["name"] == scope["profile"]
        for o in p["outputs"]
        if o["name"] == YT
    ]
    if len(found) != 1:
        return False
    main = found[0]
    if (
        main.get("advanced")
        or not main.get("stream_key")
        or (main.get("stream_server") != YOUTUBE_SERVER)
    ):
        return False
    if not vertical:
        return True
    if (root / "vertical.disabled").exists() or [o["name"] for o in outputs if o["vertical"]] != [
        PORTRAIT
    ]:
        return False
    canvases = read_json(plugins / "vertical-canvas/config.json")["canvas"]
    if len(canvases) != 1 or len(canvases[0]["stream_outputs"]) != 1:
        return False
    canvas = canvases[0]
    out = canvas["stream_outputs"][0]
    return bool(
        not canvas["streaming_match_main"]
        and (canvas["width"], canvas["height"]) == (1080, 1920)
        and out["enabled"]
        and out["name"] == PORTRAIT
        and out["stream_server"] == YOUTUBE_SERVER
        and out["stream_key"]
        and out["stream_key"] != main["stream_key"]
    )


def pending_stop(event: Data) -> bool:
    d = event.get("eventData", {})
    return bool(
        (
            event["eventType"] == "StreamStateChanged"
            and d.get("outputState", "").endswith(("STOPPING", "STOPPED"))
        )
        or (
            event["eventType"] == "VendorEvent"
            and d.get("vendorName") == HORIZONTAL
            and d.get("eventType") == "output_stopped"
            and d.get("eventData", {}).get("name") == OUTPUTS["yt"]
        )
    )


def horizontal_active(link: _Link) -> bool:
    return any(
        o["outputName"] == OUTPUTS["yt"] and o["outputActive"]
        for o in link.request("GetOutputList")["outputs"]
    )


class Pairing:
    """Polling can stop our outputs, but cannot authorize a new broadcast."""

    def __init__(self, root: Path, plugins: Path, scope: Data) -> None:
        self.root = root
        self.plugins = plugins
        self.scope = scope
        self.live = False
        self.until = 0.0
        self.owned: dict[str, float] = {}
        self.confirmed: set[str] = set()
        self.last_stop: dict[str, float] = {}
        self.closing: set[str] = set()
        self._link: _Link | None = None
        self._seen: dict[str, float] = {}
        self.unverified: set[str] = set()

    def _continuous(self, link: _Link, key: str) -> bool:
        # An output started during the gap cannot predate our last observation.
        # A matching plugin name alone never grants permission to stop a stream.
        if key not in self._seen:
            return False
        try:
            status = link.request("GetOutputStatus", outputName=OUTPUTS[key])
            duration = status.get("outputDuration")
            now = monotonic()
            return bool(
                status["outputActive"] and type(duration) is int
                and now - self._seen[key] + 0.5 < duration / 1000
                <= now - self.owned[key] + 0.5
            )
        except (KeyError, ValueError, OSError):
            return False

    def attach(self, link: _Link) -> None:
        active = link.request("GetStreamStatus")["outputActive"]
        if self._link is not link and self.owned:
            scoped = in_scope(link, self.scope)
            for key in tuple(self.owned):
                if not scoped or not self._continuous(link, key):
                    self.release(key)
                    self.unverified.add(key)
        self._link = link
        self.until = 0
        if not active:
            self.live = False
            self.closing.update(self.owned)
        elif not any(e["eventType"] == "StreamStateChanged" for e in link.events):
            self.live = True

    def can_start(self, link: _Link, vertical: bool) -> bool:
        if not approved(link, self.root, self.plugins, self.scope, vertical):
            return False
        if vertical and vendor(link, "status")["streaming"]:
            return False
        s = link.request("GetStreamStatus")
        return bool(
            s["outputActive"]
            and not s["outputReconnecting"]
            and not any(pending_stop(e) for e in link.events)
        )

    def release(self, k: str) -> None:
        self.owned.pop(k, None)
        self._seen.pop(k, None)
        self.confirmed.discard(k)
        self.closing.discard(k)
        self.last_stop.pop(k, None)

    def event(self, link: _Link, e: Data, now: float) -> None:
        if self._link is None:
            self._link = link
        if pending_stop(e):
            self.until = 0
            if e["eventType"] == "StreamStateChanged":
                self.live = False
                self.closing.update(self.owned)
            else:
                self.release("yt")
                if "vertical" in self.owned:
                    self.closing.add("vertical")
            return
        d = e.get("eventData", {})
        if (
            e["eventType"] != "StreamStateChanged"
            or self.live
            or d.get("outputState") != "OBS_WEBSOCKET_OUTPUT_STARTED"
            or not d.get("outputActive")
        ):
            return
        self.live = True
        if self.owned or not self.can_start(link, False):
            return
        if not horizontal_active(link):
            if any(pending_stop(queued) for queued in link.events):
                return
            vendor(link, "start_output")
            self.unverified.discard("yt")
            self.owned["yt"] = now
        self.until = now + 25

    def tick(self, link: _Link, active: bool, now: float) -> None:
        if not active:
            self.live = False
            self.until = 0
            self.closing.update(self.owned)
        if not self.owned and not self.until:
            return
        if not in_scope(link, self.scope):
            self.until = 0
            return
        horizontal = horizontal_active(link)
        if not horizontal and "vertical" in self.owned:
            self.closing.add("vertical")
        for key in ("vertical", "yt"):
            if key not in self.owned:
                continue
            try:
                running = horizontal if key == "yt" else bool(vendor(link, "status")["streaming"])
            except (KeyError, ValueError):
                # A missing portrait plugin must not strand the horizontal output.
                if not active and now - self.owned[key] > 15:
                    self.release(key)
                continue
            if running:
                self.confirmed.add(key)
                self._seen[key] = now
            elif key in self.confirmed or now - self.owned[key] > 15:
                self.release(key)
                if key == "yt":
                    self.until = 0
                continue
            if key in self.closing and now - self.last_stop.get(key, -100) > 3:
                self.last_stop[key] = now
                try:
                    vendor(link, "stop_output" if key == "yt" else "stop_streaming")
                except (KeyError, ValueError):
                    continue
        if self.until and now > self.until:
            self.until = 0
        if self.until and horizontal and self.live:
            self.until = 0
            if (
                self.can_start(link, True)
                and horizontal_active(link)
                and not any(pending_stop(e) for e in link.events)
            ):
                vendor(link, "start_streaming")
                self.unverified.discard("vertical")
                self.owned["vertical"] = now
