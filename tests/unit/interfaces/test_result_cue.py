"""Synthetic score strips; no saved VOD, account, OBS or Buckler access required."""

import base64
import io
from typing import cast

import numpy as np
import pytest
from PIL import Image

from sf6viewer.interfaces.runtime import automation, broadcast
from sf6viewer.interfaces.runtime import match_hud as hud
from sf6viewer.interfaces.runtime.collection_clock import BroadcastCue, CollectionClock


def _frame(left: bool, width: int = 640, missing: str = "") -> Image.Image:
    pixels = np.full((360, width, 3), 28, dtype=np.uint8)
    x = (width - 640) // 2
    game = pixels[:, x : x + 640]
    if missing != "title":
        for col in range(16, 120, 18):
            game[20:42, col : col + 13] = (158, 60, 180)
    if missing != "words":
        game[280:290, 275:295] = 190 if left else 92
        game[280:290, 344:364] = 92 if left else 190
    if missing != "score":
        game[281:289, 318:322] = 235
    if missing != "bar":
        game[308:312, 257:383] = (65, 70, 188)
    return Image.fromarray(pixels)


@pytest.mark.parametrize("left", [True, False])
@pytest.mark.parametrize("width", [640, 860])
def test_result_on_either_side_including_ultrawide(left: bool, width: int) -> None:
    img = _frame(left, width)
    assert hud.has_result(img, hud.header(img))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92)

    class Source:
        def request(self, kind: str, **kwargs: object) -> dict[str, str]:
            assert kind == "GetSourceScreenshot"
            assert kwargs["sourceName"] == "SF6"
            data = base64.b64encode(buf.getvalue()).decode("ascii")
            return {"imageData": "data:image/jpeg;base64," + data}

    assert automation.sample(cast(broadcast._Link, Source()), "SF6") == ("result", False, None)


@pytest.mark.parametrize("missing", ["title", "words", "score", "bar"])
def test_no_result_on_partial_layout(missing: str) -> None:
    img = _frame(True, missing=missing)
    assert not hud.has_result(img, hud.header(img))


def test_one_cue_per_match_and_no_scene_override() -> None:
    b = hud.Bout()
    assert b.update(hud.FULL, "match", False, 0) == "begin"
    assert b.update(hud.FULL, "absent", False, 31) is None
    assert b.update(hud.FULL, "result", False, 32) == "result"
    for i in range(1, 100):
        assert b.update(hud.FULL, "result", False, 32 + i * 0.4) is None
    assert b.update(hud.RANK, "training", False, 75) is None
    assert b.update(hud.FULL, "match", False, 80) == "begin"
    assert b.update(hud.FULL, "result", False, 160) == "result"
    switch = hud.Switch()
    switch.choose("match", 0, hud.FULL)
    switch.choose("match", 0.4, hud.FULL)
    assert switch.choose("result", 0.8, hud.FULL) is None
    assert switch.mode == hud.FULL


def test_late_panel_after_cinematic_and_queued_fallback() -> None:
    b = hud.Bout()
    c = CollectionClock(30, 0)
    c.signal(BroadcastCue("live", 0), True)
    b.update(hud.FULL, "match", False, 0)
    assert b.update(hud.RANK, "absent", False, 90) == "finish"
    c.signal(BroadcastCue("finish", 90), True)
    c.complete(90.5, True, False)
    assert b.update(hud.RANK, "result", False, 93) == "result"
    c.signal(BroadcastCue("result", 93), True)
    assert c.due == 93 and c.rechecks == [96, 100, 108, 123, 153]
    c.complete(93.6, True, False)
    for cue in ("result", "rematch", "finish", "begin"):
        c.signal(BroadcastCue(cue, 95), True)
        assert c.due == 96 and c.rechecks == [96, 100, 108, 123, 153]
    c.complete(96.9, True, False)
    assert c.due == 100
    c.complete(100.4, True, False)
    assert c.due == 108
    c.complete(108.1, True, True)
    assert not c.rechecks and c.due > 200


def test_late_buckler_result_after_return_to_training() -> None:
    c = CollectionClock(30, 0)
    c.signal(BroadcastCue("live", 0), True)
    c.signal(BroadcastCue("result", 100), True)
    for offset in (0, 3, 7, 15, 30):
        assert c.due == 100 + offset
        c.complete(c.due + .2, True, False)
    assert c.due == 160
    c.complete(160.2, True, False)
    assert not c.rechecks and c.due == 280.2
    c.signal(BroadcastCue("result", 300), True)
    c.complete(316, True, False)
    assert c.due == 330
    c.complete(331, True, True)
    assert c.due == 451 and not c.rechecks


@pytest.mark.parametrize("first_upload", [100, 160, None])
def test_previous_insert_does_not_cancel_second_bout_after_rematch(
    first_upload: int | None,
) -> None:
    c = CollectionClock(30, 0)
    c.signal(BroadcastCue("live", 1), True)
    c.signal(BroadcastCue("begin", 10), True)
    c.signal(BroadcastCue("result", 100), True)
    c.signal(BroadcastCue("begin", 110), True)
    c.complete(160.1, True, True, replay_at=first_upload)
    c.signal(BroadcastCue("result", 165), True)
    assert c.due == 165 and c.rechecks == [168, 172, 180, 195, 225]
    c.complete(166, True, True, replay_at=102)
    assert c.due == 168
    c.complete(169, True, True, replay_at=165)
    assert c.due == 289 and not c.rechecks


def test_same_bout_periodic_save_does_not_trigger_duplicate_result() -> None:
    c = CollectionClock(30, 0)
    c.signal(BroadcastCue("live", 1), True)
    c.signal(BroadcastCue("begin", 30), True)
    c.complete(92, True, True, replay_at=90)
    c.signal(BroadcastCue("result", 95), True)
    assert c.due == 212 and not c.rechecks


def test_cancel_on_insert_offline_error_and_opt_out() -> None:
    c = CollectionClock(30, 0)
    c.signal(BroadcastCue("result", 1), True)
    assert c.due == 0 and not c.rechecks
    c.signal(BroadcastCue("live", 10), True)
    c.signal(BroadcastCue("result", 50), False)
    assert c.due == 10 and not c.rechecks
    c.signal(BroadcastCue("result", 100), True)
    c.complete(100.9, True, True)
    c.signal(BroadcastCue("rematch", 111), True)
    assert not c.rechecks and c.due > 200
    c.signal(BroadcastCue("result", 210), True)
    c.complete(214, True, False)
    assert c.due == 217
    c.signal(BroadcastCue("offline", 215), True)
    assert not c.live and not c.rechecks
    c.complete(221, True, False)
    assert c.due == 251
    c.signal(BroadcastCue("live", 250), True)
    c.signal(BroadcastCue("result", 300), True)
    c.complete(301, False, False)
    assert not c.rechecks and c.due == 331
