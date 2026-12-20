"""Verify collection timing, matching locale, and desktop notifications."""

import asyncio

import pytest

from sf6viewer.infrastructure.buckler.profile_capture import normalize_profile
from sf6viewer.interfaces.runtime.collection_clock import BroadcastCue, CollectionClock, RatingClock
from sf6viewer.interfaces.runtime.updates import ViewerUpdates


def test_profile_matches_korean_replay_name() -> None:
    profile = normalize_profile({"fighter_banner_info": {
        "favorite_character_alpha": "YASMINE",
        "favorite_character_name": "야스민",
        "favorite_character_league_info": {"master_rating": 1663, "league_rank_info": {}},
        "personal_info": {},
    }})
    assert (profile.character, profile.mr) == ("야스민", 1663)


@pytest.mark.parametrize("cue", ["finish", "rematch"])
def test_immediate_then_recheck_without_duplicate_fetch(cue: str) -> None:
    c = CollectionClock(30, 0)
    c.signal(BroadcastCue("live", 0), True)
    c.complete(1, True, False)
    c.signal(BroadcastCue(cue, 70), True)
    assert c.due == 70
    c.complete(71, True, False)
    assert c.due == 76
    c.complete(77, True, True)
    assert c.due == 197 and not c.rechecks
    c.signal(BroadcastCue(cue, 79), True)
    assert c.due == 197
    c.signal(BroadcastCue("offline", 80), True)
    assert c.due == 107


@pytest.mark.asyncio
async def test_updates_emit_revision_only_and_stop() -> None:
    updates = ViewerUpdates()
    stream = updates.events()
    first = await anext(stream)
    updates.publish()
    second = await asyncio.wait_for(anext(stream), timeout=1)
    assert first != second and second.removeprefix("data: ").strip().isdigit()
    updates.closed.set()
    assert await anext(stream, None) is None


def test_rating_retry_deadlines_are_bounded_and_replaced_by_new_matches() -> None:
    c = RatingClock()
    c.start(100, True)
    for due in [105, 115, 130]:
        assert c.due == due
        c.complete(due + .5, True)
    assert not c.deadlines
    c.start(200, True)
    c.complete(218, True)
    assert c.due == 230
    c.start(220, True)
    assert c.due == 225
    c.complete(226, False)
    assert not c.deadlines


def test_rating_retry_matches_display_rules_and_handles_read_failure() -> None:
    from contextlib import nullcontext
    from types import SimpleNamespace
    from typing import cast

    from sqlalchemy.orm import Session

    from sf6viewer.interfaces.runtime.desktop import NativeLoginBridge

    bridge = NativeLoginBridge.__new__(NativeLoginBridge)
    match = SimpleNamespace(
        account_id=1, my_character="야스민", my_mr=1700, result="WIN",
        occurred_at_ms=10, created_at_ms=20,
    )
    profile = SimpleNamespace(account_id=1, character="야스민", mr=1695, observed_at_ms=21)

    def session() -> Session:
        rows = iter([match, profile])
        return cast(Session, nullcontext(SimpleNamespace(scalar=lambda _: next(rows))))

    bridge._session_factory = session
    assert bridge._rating_pending({"ok": False, "code": "UPSTREAM.TIMEOUT"})
    assert not bridge._rating_pending({"ok": False, "code": "SESSION.EXPIRED"})
    assert not bridge._rating_pending({"ok": False, "code": "UPSTREAM.RATE_LIMITED"})
    assert bridge._rating_pending({"ok": True})
    profile.mr = 1700
    assert bridge._rating_pending({"ok": True})
    profile.mr = 1706
    assert not bridge._rating_pending({"ok": True})
    assert bridge._rating_pending({"ok": False, "code": "UPSTREAM.UNAVAILABLE"})
    profile.observed_at_ms = 19
    assert bridge._rating_pending({"ok": True})
    match.my_mr = None
    assert not bridge._rating_pending({"ok": True})


def test_profile_retry_does_not_delay_or_repeat_match_queries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import threading
    from typing import cast

    from sf6viewer.interfaces.runtime import desktop

    now = [100.0]
    monkeypatch.setattr(desktop, "monotonic", lambda: now[0])
    first = threading.Event()
    retried = threading.Event()
    calls: list[str] = []

    class Bridge:
        def set_collection_dispatcher(self, dispatcher: object) -> None:
            pass

        def run_scheduled_collection(self, key: str, **kwargs: object) -> dict[str, object]:
            calls.append(key)
            if key == "MATCHES":
                first.set()
                return {"ok": True, "normalized": 1, "rating_pending": True}
            if calls.count("PROFILE") == 2:
                retried.set()
            return {"ok": True}

        def _refresh_rating(self, reason: str) -> bool:
            self.run_scheduled_collection("PROFILE", collection_reason=reason)
            return False

        def close(self) -> None:
            pass

    scheduler = desktop.AutoCollectionScheduler(
        cast(desktop.NativeLoginBridge, Bridge()), 30, automatic_enabled=True,
    )
    scheduler.start()
    try:
        assert first.wait(2)
        assert not retried.wait(0.1)
        now[0] = 106.0
        scheduler.cue(BroadcastCue("begin", 106.0))
        assert retried.wait(2)
        assert calls == ["PROFILE", "MATCHES", "PROFILE"]
    finally:
        scheduler.stop()
