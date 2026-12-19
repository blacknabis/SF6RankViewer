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

    def reset(self, now: float) -> None:
        self.rechecks.clear()
        self.last_insert = float("-inf")
        self.due = now

    def signal(self, cue: BroadcastCue, enabled: bool) -> None:
        t = cue.at
        if cue.kind == "offline":
            if self.live:
                self.live = False
                self.rechecks.clear()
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
        if cue.kind in ("finish", "rematch"):
            # A periodic read may already have saved this bout during the results screen.
            if 0 <= t - self.last_insert <= 10:
                return
            self.rechecks = [t + delay for delay in (5, 15, 30)]
            self.due = t
        elif cue.kind == "begin" and not self.rechecks and t - self.last >= self.interval:
            self.due = min(self.due, t)

    def complete(self, now: float, ok: bool, inserted: bool) -> None:
        self.last = now
        if ok and inserted:
            self.last_insert = now
        if not self.live or inserted or not ok:
            self.rechecks.clear()
        self.rechecks = [t for t in self.rechecks if t > now]
        if self.rechecks:
            self.due = max(now + 5, self.rechecks[0])
        elif self.live and ok:
            self.due = now + max(120.0, self.interval)
        else:
            self.due = now + self.interval
