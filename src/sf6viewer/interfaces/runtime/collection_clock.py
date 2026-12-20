"""Ranked-log scheduling; all deadlines belong to the browser-owning thread."""

from dataclasses import dataclass


@dataclass(frozen=True)
class BroadcastCue:
    kind: str
    at: float


class CollectionClock:
    """Use OBS only to time reads. Buckler remains the sole source of match records."""

    def __init__(self, interval: float, now: float) -> None:
        self.interval = interval
        self.live = False
        self.due = now
        self.last = float("-inf")
        self.last_insert = float("-inf")
        self.rechecks: list[float] = []
        self.result_window = False
        self.last_result = float("-inf")
        self.last_rematch = float("-inf")
        self.insert_window: float | None = None
        self.bout_start: float | None = None
        self.window_start: float | None = None
        self.last_replay: float | None = None

    def reset(self, now: float) -> None:
        self._reset_bouts()
        self.due = now

    def _reset_bouts(self) -> None:
        self.rechecks.clear()
        self.bout_start = self.window_start = self.last_replay = None
        self.insert_window = None
        self.last_rematch = float("-inf")
        self.last_result = float("-inf")
        self.last_insert = float("-inf")

    def signal(self, cue: BroadcastCue, enabled: bool) -> None:
        t = cue.at
        if cue.kind == "offline":
            if self.live:
                self.live = False
                self._reset_bouts()
                self.due = min(self.due, max(t, self.last + self.interval))
            return
        if cue.kind == "live":
            if not self.live:
                self.live = True
                if enabled:
                    self.due = max(t, self.last + 5)
            return
        if not enabled or not self.live:
            return
        if cue.kind in ("result", "finish", "rematch"):
            # Keep one schedule across a held result, rematch and return to training.
            new_bout = self.bout_start is not None and self.bout_start > self.last_result
            if not new_bout and 0 <= t - self.last_result <= 15:
                return
            start = self.bout_start
            if cue.kind == "rematch":
                if 0 <= t - self.last_rematch <= 10:
                    return
                self.last_rematch = t
                self.bout_start = t
            if cue.kind == "result":
                self.last_result = t
            # A previous bout may arrive during this one. Only suppress a fresh
            # result if the inserted replay also belongs to the current bout.
            if 0 <= t - self.last_insert <= 10 and (
                (start is not None and start == self.insert_window and self.last_replay is not None
                 and start - 1 <= self.last_replay <= t + 1)
                or (start is None and cue.kind != "result")
            ):
                return
            self.window_start = start
            self.result_window = cue.kind == "result"
            delays = (3, 7, 15, 30, 60) if self.result_window else (5, 15, 30)
            self.rechecks = [t + delay for delay in delays]
            self.due = t
        elif cue.kind == "begin":
            self.bout_start = t
            if not self.rechecks and t - self.last >= self.interval:
                self.due = min(self.due, t)

    def complete(
        self, now: float, ok: bool, inserted: bool, *, replay_at: float | None = None,
    ) -> None:
        self.last = now
        if ok and inserted:
            self.last_insert = now
            self.last_replay = replay_at
            self.insert_window = self.window_start if self.rechecks else self.bout_start
        earlier = (
            replay_at is not None and self.window_start is not None
            and replay_at < self.window_start - 1
        )
        if not self.live or (inserted and not earlier) or not ok:
            self.rechecks.clear()
        self.rechecks = [t for t in self.rechecks if t > now]
        if self.rechecks:
            # Anchor results to detection time, not request completion. Skip missed
            # deadlines and avoid catching up with back-to-back browser requests.
            gap = 1 if self.result_window else 5
            self.due = max(now + gap, self.rechecks[0])
        elif self.live and ok:
            self.due = now + max(120.0, self.interval)
        else:
            self.due = now + self.interval


class RatingClock:
    """Retry only the profile, relative to the first unfinished rating check."""

    def __init__(self) -> None:
        self.deadlines: list[float] = []

    @property
    def due(self) -> float:
        return self.deadlines[0] if self.deadlines else float("inf")

    def start(self, now: float, pending: bool) -> None:
        self.deadlines = [now + delay for delay in (5, 15, 30)] if pending else []

    def complete(self, now: float, pending: bool) -> None:
        self.deadlines = [t for t in self.deadlines if pending and t > now]
