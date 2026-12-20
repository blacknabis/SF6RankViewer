"""Last OBS main-stream interval. Resolve late-arriving results only on demand."""

import json
from collections.abc import Callable
from pathlib import Path
from threading import Lock
from time import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from sf6viewer.infrastructure.db.models import MatchModel, ProfileSnapshotModel
from sf6viewer.infrastructure.db.models.settings import SettingsModel
from sf6viewer.infrastructure.storage.app_paths import atomic_write_bytes
from sf6viewer.interfaces.api.match_delta import post_match_mr

from .broadcast import Data


class SessionReport:
    def __init__(self, root: Path, session_factory: Callable[[], Session]) -> None:
        self.path = root / "runtime" / "last-broadcast.json"
        self.session_factory = session_factory
        self._lock = Lock()
        self._start: int | None = None
        self._last: int | None = None
        self._duration: int | None = None
        self._finished: tuple[int, int] | None = None
        self._saved = True
        try:
            start, end = json.loads(self.path.read_text(encoding="utf8"))
            if type(start) is int and type(end) is int and 0 < start <= end < 10**14:
                self._finished = (start, end)
        except (ValueError, OSError, TypeError):
            pass

    def observe(self, stream: Data, *, now: int | None = None) -> None:
        """Only called by the OBS worker for successful in-scope status reads."""
        if stream.get("outputReconnecting"):
            return
        stamp = int(time() * 1000) if now is None else now
        with self._lock:
            if stream["outputActive"]:
                raw = stream.get("outputDuration")
                duration = raw if type(raw) is int and 0 <= raw < stamp else None
                if duration is not None and self._last is not None and (
                    (self._duration is not None and duration < self._duration)
                    or stamp - duration > self._last + 1000
                ):
                    # The stop happened while the WebSocket was unavailable.
                    # Never include the unobserved gap in either broadcast.
                    self._finish(min(self._last, stamp - duration - 1))
                if self._start is None:
                    self._start = stamp - (duration or 0)
                if duration is not None:
                    self._duration = duration
                self._last = stamp
                return
            self._finish(stamp)

    def _finish(self, stamp: int) -> None:
        if self._start is None or self._last is None:
            return
        self._finished = (self._start, max(self._start, min(stamp, self._last + 1000)))
        self._start = self._last = self._duration = None
        try:
            atomic_write_bytes(self.path, json.dumps(self._finished).encode())
            self._saved = True
        except OSError:
            self._saved = False

    def latest(self) -> int:
        with self._lock:
            return self._finished[1] if self._finished else 0

    def read(self) -> Data:
        with self._lock:
            period, live, saved = self._finished, self._start is not None, self._saved
        if not period:
            return {"state": "empty", "live": live}
        start, end = period
        with self.session_factory() as db:
            reset = db.scalar(select(SettingsModel.match_reset_at_ms).where(
                SettingsModel.id == 1
            )) or 0
            matches = db.scalars(select(MatchModel).where(
                MatchModel.account_id == 1, MatchModel.occurred_at_ms > reset,
                MatchModel.occurred_at_ms.between(start, end),
            ).order_by(MatchModel.occurred_at_ms, MatchModel.id)).all()
            groups: dict[str, list[MatchModel]] = {}
            opponents: dict[str, list[MatchModel]] = {}
            for row in matches:
                groups.setdefault(row.my_character, []).append(row)
                opponents.setdefault(row.opponent_character, []).append(row)
            fighters = [
                {"name": name, **_record(rows), "mr": _rating(db, rows, end)}
                for name, rows in groups.items()
            ]
            versus = [
                {"name": name, **_record(rows)}
                for name, rows in sorted(opponents.items(), key=lambda item: -len(item[1]))
            ]
            return {
                "state": "ok", "start": start, "end": end, "live": live, "saved": saved,
                "reset": reset >= start, **_record(list(matches)),
                "fighters": fighters, "versus": versus,
            }


def _record(rows: list[MatchModel]) -> dict[str, int]:
    return {
        "count": len(rows),
        "wins": sum(m.result == "WIN" for m in rows),
        "losses": sum(m.result == "LOSE" for m in rows),
    }


def _rating(db: Session, rows: list[MatchModel], end: int) -> Data | None:
    first, last = rows[0], rows[-1]
    if not first.my_mr or not last.my_mr:
        return None
    if len(rows) > 1 and (
        first.occurred_at_ms == rows[1].occurred_at_ms
        or last.occurred_at_ms == rows[-2].occurred_at_ms
    ):
        return None
    # Allow delayed banner reads but never borrow MR from the next game.
    following = db.scalar(select(MatchModel.occurred_at_ms).where(
        MatchModel.account_id == 1, MatchModel.my_character == last.my_character,
        MatchModel.occurred_at_ms > last.occurred_at_ms,
    ).order_by(MatchModel.occurred_at_ms).limit(1))
    limit = min(end + 90_000, following - 1) if following else end + 90_000
    profiles = db.scalars(select(ProfileSnapshotModel).where(
        ProfileSnapshotModel.account_id == 1,
        ProfileSnapshotModel.observed_at_ms > max(last.occurred_at_ms, last.created_at_ms),
        ProfileSnapshotModel.observed_at_ms <= limit,
    ).order_by(ProfileSnapshotModel.observed_at_ms.desc()))
    newest: int | None = None
    values: set[int] = set()
    for profile in profiles:
        if newest is not None and profile.observed_at_ms < newest:
            break
        if not profile.mr or (profile.character or "").strip() != last.my_character.strip():
            continue
        newest = profile.observed_at_ms
        value = post_match_mr(last, profile, ambiguous=False)
        if value is None:
            return None
        values.add(value)
    if len(values) != 1:
        return None
    final = values.pop()
    return {"start": first.my_mr, "end": final, "delta": final - first.my_mr}
