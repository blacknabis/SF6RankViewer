"""Notify local views after commits without polling the database or Buckler."""

import asyncio
from collections.abc import AsyncIterator
from threading import Event

from fastapi import FastAPI
from fastapi.responses import StreamingResponse


class ViewerUpdates:
    def __init__(self) -> None:
        self.revision = 1
        self.guide_overlay = (False, False)
        self._in_match = False
        self.closed = Event()

    def publish(self) -> None:
        # The single collection thread can commit twice in one Windows clock tick.
        self.revision += 1

    def observe_bout(self, kind: str) -> None:
        """Suppress guide cards only while the existing detector reports a match."""
        if kind not in {"begin", "rematch", "result", "finish", "offline", "live"}:
            return
        playing = kind in {"begin", "rematch"}
        if playing != self._in_match:
            self._in_match = playing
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
        async def guide_overlay() -> dict[str, bool]:
            enabled, unverified = self.guide_overlay
            enabled = enabled and not self._in_match
            return {"enabled": enabled, "unverified": enabled and unverified}

        @app.get("/api/v1/viewer-events", include_in_schema=False)
        async def stream() -> StreamingResponse:
            return StreamingResponse(
                self.events(),
                media_type="text/event-stream",
                headers={"Cache-Control": "no-store"},
            )

        app.state.viewer_updates = self
