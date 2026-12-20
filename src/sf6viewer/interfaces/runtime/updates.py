"""Notify local views after commits without polling the database or Buckler."""

import asyncio
from collections.abc import AsyncIterator
from threading import Event, Lock

from fastapi import FastAPI
from fastapi.responses import StreamingResponse


class ViewerUpdates:
    def __init__(self) -> None:
        self.revision = 1
        self.guide_overlay = (False, False)
        self._in_match = False
        self._guide_lock = Lock()
        self._bout_start_ms: int | None = None
        self._committed: tuple[int, str] | None = None
        self.closed = Event()

    def publish(self) -> None:
        # The single collection thread can commit twice in one Windows clock tick.
        self.revision += 1

    def match_committed(self, occurred_ms: int, match_id: str) -> None:
        """Accept a fresh insert even if it precedes the result cue. The caller publishes."""
        with self._guide_lock:
            # Use the same one-second timestamp tolerance as CollectionClock.
            if self._bout_start_ms is None or occurred_ms < self._bout_start_ms - 1000:
                return
            if self._committed is None or (occurred_ms, match_id) > self._committed:
                self._committed = (occurred_ms, match_id)

    def observe_bout(self, kind: str, now_ms: int) -> None:
        """Hold cards across scene reloads until the new bout has a committed replay."""
        if kind not in {"begin", "rematch", "result", "finish", "offline", "live"}:
            return
        playing = kind in {"begin", "rematch"}
        with self._guide_lock:
            before = self._in_match, self._bout_start_ms, self._committed
            if playing:
                if kind == "begin" and self._in_match:
                    return
                self._bout_start_ms = now_ms
                self._committed = None
            elif kind in {"offline", "live"}:
                self._bout_start_ms = None
                self._committed = None
            elif self._bout_start_ms is None:
                # A result panel can be the first reliable observation of a match.
                self._bout_start_ms = now_ms
            self._in_match = playing
            if before == (self._in_match, self._bout_start_ms, self._committed):
                return
        if self.guide_overlay[0]:
            self.publish()

    async def events(self) -> AsyncIterator[str]:
        sent = 0
        while not self.closed.is_set():
            current = self.revision
            if sent != current:
                sent = current
                yield f"data: {current}\n\n"
            await asyncio.sleep(0.1)

    def attach(self, app: FastAPI) -> None:
        @app.get("/api/v1/guide-overlay", include_in_schema=False)
        async def guide_overlay() -> dict[str, bool | str]:
            enabled, unverified = self.guide_overlay
            with self._guide_lock:
                if not enabled or self._in_match:
                    return {"enabled": False, "unverified": False}
                if self._bout_start_ms is not None:
                    if self._committed is None:
                        return {"enabled": False, "unverified": False}
                    return {
                        "enabled": True, "unverified": unverified, "matchId": self._committed[1]
                    }
            return {"enabled": True, "unverified": unverified}

        @app.get("/api/v1/viewer-events", include_in_schema=False)
        async def stream() -> StreamingResponse:
            return StreamingResponse(
                self.events(),
                media_type="text/event-stream",
                headers={"Cache-Control": "no-store"},
            )

        app.state.viewer_updates = self
