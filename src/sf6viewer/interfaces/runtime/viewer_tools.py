"""User-requested desktop checks. No stream control or raw logs leave the viewer."""

import base64
import io
import json
import re
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from urllib.request import Request, urlopen

from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from sf6viewer import __version__
from sf6viewer.domain.errors import ERROR_SPECS
from sf6viewer.infrastructure.db.models import JobModel
from sf6viewer.infrastructure.storage.app_paths import atomic_write_bytes

from . import broadcast, simulcast
from .broadcast import Data
from .obs_setup import ObsSetup, _available, _outputs_busy
from .scene_visibility import inspect_layout

RELEASE_PAGE = "https://github.com/blacknabis/SF6RankViewer/releases/latest"
RELEASE_API = "https://api.github.com/repos/blacknabis/SF6RankViewer/releases/latest"


def check_release() -> Data:
    result: Data = {"current": __version__, "state": "offline"}
    try:
        request = Request(RELEASE_API, headers={
            "User-Agent": "SF6Viewer/" + __version__, "Accept": "application/vnd.github+json",
        })
        with urlopen(request, timeout=6) as response:
            data = json.loads(response.read(524288))
        tag = data.get("tag_name", "")
        if data.get("draft") or data.get("prerelease") or not re.fullmatch(
            r"v?[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", tag
        ):
            return result
        latest = tag.removeprefix("v")
        update = tuple(map(int, latest.split("."))) > tuple(map(int, __version__.split(".")))
        result.update(latest=latest, state="available" if update else "current")
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return result


def _signal(link: broadcast._Link, source: str) -> bool:
    """Single, explicit check. A nonblank frame is not proof of the game's identity."""
    try:
        frame = link.request(
            "GetSourceScreenshot", sourceName=source, imageFormat="jpg", imageWidth=320
        )["imageData"]
        with Image.open(io.BytesIO(base64.b64decode(frame.split(",", 1)[1]))) as image:
            low, high = image.convert("L").getextrema()
            return isinstance(high, (int, float)) and isinstance(low, (int, float)) and (
                high - low > 8
            )
    except Exception:
        return False


def preflight(setup: ObsSetup, worker: Data, collecting: bool) -> Data:
    prefs = setup.status()
    if prefs["pending"]:
        return {"state": "restart"}
    if not prefs["configured"] or prefs["invalid"]:
        return {"state": "setup"}
    cfg = prefs["settings"]
    root = broadcast._helper() if setup.legacy else setup.runtime
    checks: dict[str, bool] = {}
    layout: dict[str, str] = {}
    try:
        scope = simulcast.read_json(root / "scope.json") if setup.legacy else setup.active
        if not scope:
            return {"state": "setup"}
        with closing(broadcast._Link()) as link:
            if not simulcast.in_scope(link, scope):
                return {"state": "scope"}
            if _outputs_busy(link):
                return {"state": "live"}
            checks["obs"] = True
            checks["worker"] = worker.get("viewer") == "idle" and not worker.get("legacy")
            if cfg["switch"]:
                scenes = cfg["scenes"]
                listed = {s["sceneName"] for s in link.request("GetSceneList")["scenes"]}
                current = link.request("GetCurrentProgramScene")["currentProgramSceneName"]
                checks["scenes"] = (
                    set(scenes.values()) <= listed and current in scenes.values()
                    and not link.request("GetStudioModeEnabled")["studioModeEnabled"]
                    and not (root / "pause-scenes").exists()
                )
                source = cfg["source"]
                checks["source"] = any(
                    s["inputName"] == source and s.get("unversionedInputKind", s.get("inputKind"))
                    in ("game_capture", "window_capture")
                    for s in link.request("GetInputList")["inputs"]
                )
                if checks["source"]:
                    checks["signal"] = _signal(link, source)
                    layout = inspect_layout(link, scenes, source)
                    for key, visibility in layout.items():
                        checks[key] = visibility == "visible"
            if cfg["youtube"]:
                checks["youtube"] = _available(link, root, scope, False)
                if cfg["vertical"]:
                    checks["vertical"] = _available(link, root, scope, True)
            if not simulcast.in_scope(link, scope) or _outputs_busy(link):
                return {"state": "changed"}
        return {"state": "ok", "checks": checks, "collecting": collecting, "layout": layout}
    except Exception:
        return {"state": "offline"}


def export_diagnostics(db: Session, root: Path, setup: ObsSetup, worker: Data) -> str:
    """Construct a new allowlisted event log, excluding raw files and free text."""
    jobs = db.scalars(select(JobModel).order_by(JobModel.requested_at_ms.desc()).limit(50))
    prefs = setup.status()
    settings = prefs["settings"]
    now = datetime.now(UTC)
    events = []
    for job in jobs:
        events.append({
            "time_ms": job.requested_at_ms, "type": job.type, "reason": job.reason,
            "state": job.state, "error": job.error_code if job.error_code in ERROR_SPECS else None,
            "elapsed_ms": job.finished_at_ms - job.started_at_ms
            if job.started_at_ms and job.finished_at_ms else None,
        })
    output = {
        "version": __version__, "created_utc": now.isoformat(),
        "obs": {
            **{key: bool(prefs[key]) for key in ("configured", "legacy", "invalid", "pending")},
            **{key: bool(settings.get(key)) for key in ("switch", "youtube", "vertical")},
            **{key: bool(worker.get(key)) for key in ("running", "paired")},
            "worker": worker.get("viewer") if worker.get("viewer") in {
                "idle", "live", "waiting", "blocked", "paused", "capture",
            } else None,
        },
        "jobs": events,
    }
    name = now.strftime("SF6Viewer-%Y%m%d-%H%M%S-%fZ.json")
    atomic_write_bytes(root / "diagnostics" / name, json.dumps(output, indent=2).encode())
    return name
