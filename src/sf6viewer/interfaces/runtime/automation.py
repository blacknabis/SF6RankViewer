"""One viewer-owned OBS worker. No login task, browser access or MCP dependency."""

from __future__ import annotations

import base64
import io
import json
import os
import select
import time
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path
from threading import Event, Thread

import psutil

from .broadcast import SCENES, Data, _helper, _Link
from .collection_clock import BroadcastCue
from .simulcast import Pairing, in_scope, pending_stop, read_json


def enabled() -> bool:
    return (
        os.name == "nt"
        and "LOCALAPPDATA" in os.environ
        and (_helper() / "viewer.enabled").is_file()
    )


def lock_legacy(
    root: Path,
    stack: ExitStack,
    filenames: tuple[str, ...] = ("scenes.lock", "sync.lock", "vertical.lock"),
) -> None:
    # Each role uses the same exclusive byte as its original helper.
    if os.name != "nt":
        raise OSError("Unsupported platform")
    import msvcrt

    for filename in filenames:
        handle = stack.enter_context((root / filename).open("a+b"))
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)


HANDOFF = b"SF6Viewer:finish-current-session:v1"


def claim_outputs(root: Path, stack: ExitStack) -> bool:
    """Wait for both original owners to finish, without ever claiming a running stream."""
    with ExitStack() as pair:
        try:
            lock_legacy(root, pair, ("sync.lock", "vertical.lock"))
        except PermissionError:
            # No partial ownership, even if just one of the old helpers is still closing.
            return False
        for name in ("vertical.disabled", "disabled"):
            marker = root / name
            if marker.is_file() and marker.read_bytes() == HANDOFF:
                marker.unlink()
        stack.enter_context(pair.pop_all())
        return True


def sample(link: _Link, source: str | None = None) -> tuple[str, bool, int | None]:
    from PIL import Image

    from . import match_hud as hud

    raw = link.request(
        "GetSourceScreenshot",
        sourceName=source or hud.GAME,
        imageFormat="jpg",
        imageWidth=860,
        imageCompressionQuality=92,
    )["imageData"]
    with Image.open(io.BytesIO(base64.b64decode(raw.split(",", 1)[1]))) as img:
        panel = hud.header(img)
        if panel is None:
            return "absent", False, None
        seen = hud.classify(panel)
        if seen != "match" and hud.has_result(img, panel):
            return "result", False, None
        return seen, hud.has_round(panel), hud.series(panel)


class Automation:
    def __init__(
        self, notify: Callable[[BroadcastCue], None],
        *, config: Data | None = None, runtime: Path | None = None,
    ) -> None:
        self.notify = notify
        self.stop_event = Event()
        self.thread = Thread(target=self.run, name="sf6viewer-obs", daemon=True)
        self.state = "waiting"
        self.last: Data = {}
        self.tracking = False
        self.follow: Pairing | None = None
        self.observe_stream: Callable[[Data], None] | None = None
        self._report_active = False
        self.root = runtime or _helper()
        self.scope: Data = config or {}
        self.managed = config is not None
        self.last_bout: Data = {}
        self.locks: ExitStack | None = None
        self.last_report = ""
        self.next_claim = 0.0

    def reset_detector(self) -> None:
        from .match_hud import Bout, Switch

        self.switch = Switch()
        self.bout = Bout()

    def status(self) -> Data:
        return {
            **self.last,
            **self.last_bout,
            "running": self.tracking,
            "viewer": self.state,
            "legacy": self.locks is not None,
            "paired": bool(self.follow and self.follow.owned),
            "unverified": sorted(self.follow.unverified) if self.follow else [],
        }

    def report(self) -> None:
        # Only state changes. No screenshots, connection details or chat data.
        try:
            data = json.dumps({"pid": os.getpid(), **self.status()})
            if data != self.last_report:
                temp = self.root / "viewer-status.tmp"
                temp.write_text(data, encoding="utf8")
                temp.replace(self.root / "viewer-status.json")
                self.last_report = data
        except OSError:
            pass

    def stop(self) -> None:
        self.stop_event.set()
        if self.thread.is_alive():
            self.thread.join(4)

    def track(self, on: bool, reason: str, now: float) -> None:
        self.state = reason
        if on == self.tracking:
            return
        self.tracking = on
        self.last_bout = {}
        if on:
            self.reset_detector()
        self.notify(BroadcastCue("live" if on else "offline", now))

    def inspect_scene(self, link: _Link, active: bool, now: float) -> None:
        if not active or self.stop_event.is_set() or self.scope.get("switch") is False:
            self.track(False, "idle", now)
            return
        if (
            not in_scope(link, self.scope)
            or (self.root / "pause-scenes").exists()
            or link.request("GetStudioModeEnabled")["studioModeEnabled"]
        ):
            self.track(False, "paused", now)
            return
        scene = link.request("GetCurrentProgramScene")["currentProgramSceneName"]
        scenes = self.scope.get("scenes", SCENES)
        if scene not in scenes.values():
            self.track(False, "paused", now)
            return
        if self.managed:
            seen, marked, score = sample(link, self.scope["source"])
        else:
            seen, marked, score = sample(link)
        self.track(True, "live", now)
        # Keep the detector's two logical modes independent of local OBS names.
        current = SCENES["rank"] if scene == scenes["rank"] else SCENES["game"]
        mode = self.switch.choose(seen, now, current)
        target = None if mode is None else scenes["rank" if mode == SCENES["rank"] else "game"]
        cue = self.bout.update(self.switch.mode, seen, marked, now, score)
        if cue:
            self.last_bout = {"bout": cue, "bout_at": time.strftime("%H:%M:%S")}
            self.notify(BroadcastCue(cue, now))
        if not target:
            return
        # Recheck immediately before switching. Respect manual overrides and studio mode.
        if (
            in_scope(link, self.scope)
            and not link.request("GetStudioModeEnabled")["studioModeEnabled"]
            and link.request("GetCurrentProgramScene")["currentProgramSceneName"] == scene
            and link.request("GetStreamStatus")["outputActive"]
            and not any(pending_stop(e) for e in link.events)
            and not self.stop_event.is_set()
        ):
            link.request("SetCurrentProgramScene", sceneName=target)
            self.last = {"at": time.strftime("%H:%M:%S"), "reason": seen}

    def connected(self, link: _Link, follow: Pairing) -> None:
        if self.locks is None:
            follow.attach(link)
        if self.observe_stream and self._report_active and not in_scope(link, self.scope):
            self.observe_stream({"outputActive": False})
            self._report_active = False
        pair_at = 0.0
        while not self.stop_event.is_set():
            now = time.monotonic()
            stream = link.request("GetStreamStatus")
            active = bool(stream["outputActive"])
            if self.locks is not None:
                # Discard every old event, including a previously queued start.
                link.events.clear()
                if now >= self.next_claim:
                    self.next_claim = now + 1
                    if claim_outputs(self.root, self.locks):
                        self.locks = None
                        follow.attach(link)
            else:
                while link.events and not self.stop_event.is_set():
                    follow.event(link, link.events.popleft(), now)
                    pair_at = 0
            if self.stop_event.is_set():
                return
            if self.locks is None and now >= pair_at:
                follow.tick(link, active, now)
                pair_at = now + (0.4 if follow.until else 1.2)
            if self.observe_stream and not stream.get("outputReconnecting"):
                # Observe the main output even with scene switching disabled.
                # A report failure must never disconnect the pairing worker.
                try:
                    if self._report_active or (active and in_scope(link, self.scope)):
                        self.observe_stream(stream)
                        self._report_active = active
                except Exception:
                    pass
            try:
                self.inspect_scene(link, active and not stream["outputReconnecting"], now)
            except (OSError, ValueError, KeyError):
                self.track(False, "capture", now)
            self.report()
            if active or follow.owned or link.events:
                self.stop_event.wait(max(0.05, 0.4 - (time.monotonic() - now)))
            else:
                # No idle screenshots. Wake immediately on a new stream event.
                sock = link.ws.sock
                if sock is None:
                    raise ConnectionError("OBS disconnected")
                select.select([sock], [], [], 2.0)

    def run(self) -> None:
        try:
            with ExitStack() as stack:
                if not self.managed:
                    lock_legacy(self.root, stack, ("scenes.lock",))
                    if not claim_outputs(self.root, stack):
                        self.locks = stack
                    self.scope = read_json(self.root / "scope.json")
                plugins = Path(os.environ["APPDATA"]) / "obs-studio/plugin_config"
                self.follow = Pairing(self.root, plugins, self.scope)
                while not self.stop_event.is_set():
                    link = None
                    try:
                        if not any(
                            (p.info["name"] or "").lower() == "obs64.exe"
                            for p in psutil.process_iter(["name"])
                        ):
                            self.stop_event.wait(4)
                            continue
                        link = _Link(events=True)
                        self.connected(link, self.follow)
                    except Exception:
                        # No request bodies, credentials or raw exceptions in the dashboard.
                        self.track(False, "waiting", time.monotonic())
                        self.report()
                    finally:
                        if link:
                            link.close()
                    self.stop_event.wait(2)
        except Exception:
            self.track(False, "blocked", time.monotonic())
