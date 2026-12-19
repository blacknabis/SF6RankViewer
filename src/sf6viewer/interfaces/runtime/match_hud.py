"""SF6 game-capture HUD classifier. 640x360 active picture, independent of the stream layout."""

from collections import deque

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from .broadcast import SCENES

type Panel = NDArray[np.int16]

RANK = SCENES["rank"]
FULL = SCENES["game"]
GAME = "스트리트파이터"


def header(img: Image.Image) -> Panel | None:
    w, h = img.size
    if w < 450 or h < 260 or w / h < 1.74:
        return None
    # Center 16:9 inside the ultrawide capture, identical to the fullscreen scene.
    half = h * 8 / 9
    return np.asarray(
        img.convert("RGB").resize(
            (640, 52),
            Image.Resampling.BILINEAR,
            (max(0, w / 2 - half), 0, min(w, w / 2 + half), 52 * h / 360),
        ),
        dtype=np.int16,
    )


def classify(p: Panel | None) -> str:
    if p is None:
        return "absent"
    p = p.astype(np.int16, copy=False)
    # Both health strips have two long horizontal borders and a relatively smooth interior.
    for x in (82, 382):
        side = p[15:38, x : x + 176]
        edges = np.abs(side[2:] - side[:-2]).mean(axis=(1, 2))
        inner = edges[8:13].mean()
        if min(edges[:7].max(), edges[14:].max()) < max(22, inner * 1.6):
            return "absent"
    t = p[14:44, 298:342]
    # The two loops have bright horizontal rims enclosing dark bands.
    # Their edges stay fixed even when a bright stage or a super changes the backdrop.
    if t.shape == (30, 44, 3):
        g = t[:, :, 1]
        if all(
            (g[5, x : x + 9] - g[7, x : x + 9] > 85).sum() >= 7
            and (g[22, x : x + 9] - g[20, x : x + 9] > 55).sum() >= 7
            for x in (8, 27)
        ):
            return "training"
    ink = np.minimum(t[:, :, 0], t[:, :, 2]) - t[:, :, 1] > 40
    left = ink[6:23, 2:6].sum()
    right = ink[6:23, -6:-2].sum()
    caps = ink[:4].sum() + ink[-4:].sum()
    # Training's wide infinity glyph extends past the normal two-digit timer on BOTH sides.
    if min(left, right) >= 19 and caps < 45 and ink[7:23, 19:25].sum() > 12:
        return "training"
    if caps >= 17 and min(ink[:, 6:22].sum(), ink[:, 22:38].sum()) >= 64:
        if max(left, right) < 25:
            return "match"
        # Dark stages can tint both margins violet. For a wide mask also
        # require the black online connection badge and its green bars
        # directly underneath the digits. The infinity check still wins.
        badge = p[45:52, 315:325]
        if badge.shape == (7, 10, 3):
            green = badge[:, :, 1]
            bars = (green - badge[:, :, 0] > 25) & (green > 48)
            if (green < 60).sum() >= 30 and bars.sum() >= 6 and bars[2:, 3:].sum() >= 4:
                return "match"
    return "ambiguous"


def has_result(img: Image.Image, panel: Panel | None) -> bool:
    """Recognize the final result layout, never infer who won from an OBS image."""
    if panel is None or panel.shape != (52, 640, 3):
        return False
    # RESULT is a magenta six-letter heading. The banner alone isn't sufficient:
    # stage screens and player cards can show similar text even between rounds.
    title = panel[19:43, 14:122]
    purple = np.minimum(title[:, :, 0], title[:, :, 2]) - title[:, :, 1]
    columns = (purple > 28).reshape(24, 6, 18).mean(axis=(0, 2))
    if (columns > 0.30).sum() < 5:
        return False

    # Same centered 16:9 viewport as header(), but only resize the score strip.
    w, h = img.size
    scale = h / 360
    x = w / 2
    strip = np.asarray(
        img.convert("RGB").resize(
            (128, 40), Image.Resampling.BILINEAR,
            (x - 64 * scale, 274 * scale, x + 64 * scale, 314 * scale),
        ),
        dtype=np.int16,
    )
    r, g, b = strip[:, :, 0], strip[:, :, 1], strip[:, :, 2]
    luma = (r + 2 * g + b) // 4

    # WIN and LOSE flank the white set score. The winning word is brighter.
    def contrast(center: int) -> float:
        band = luma[:, center - 10 : center + 10]
        background = (band[1:4].mean() + band[18:21].mean()) / 2
        return float(band[6:16].mean() - background)

    dim, bright = sorted((contrast(29), contrast(98)))
    if dim < 10 or bright < 55 or bright - dim < 18 or luma[6:16, 53:76].max() < 155:
        return False
    # A slim red/blue history bar sits below the score even at 0-1 and 1-0.
    tint = (r - b)[34:38]
    return min(abs(float(tint[:, :30].mean())), abs(float(tint[:, -30:].mean()))) > 18


class Switch:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.frames: deque[str] = deque(maxlen=3)
        self.last_seen: float | None = None
        self.mode: str | None = None
        self.last_current: str | None = None
        self.override = False
        self.previous: float | None = None

    def choose(self, seen: str, now: float, current: str) -> str | None:
        if current not in (RANK, FULL):
            self.reset()
            return None
        if self.previous is not None and now - self.previous > 3:
            self.reset()
        self.previous = now
        if self.last_current is not None and self.last_current != current:
            self.override = True
        self.last_current = current
        self.frames.append(seen)
        if seen == "match":
            self.last_seen = now
        if self.last_seen is None:
            self.last_seen = now
        next_mode = self.mode
        if seen == "match" and self.frames.count("match") >= 2:
            next_mode = FULL
        elif (
            self.frames.count("training") >= 2
            and seen == "training"
            or now - self.last_seen >= 10.0
        ):
            next_mode = RANK
        if self.mode != next_mode:
            self.mode = next_mode
            self.override = False
        if self.mode and not self.override and current != self.mode:
            self.last_current = self.mode
            return self.mode
        return None


def has_round(panel: Panel) -> bool:
    """Different round finishes award different colours in the inner slanted slots."""
    for center in (272, 368):
        patch = panel[12:15, center - 2 : center + 2]
        peak = patch.max(axis=2)
        color = peak - patch.min(axis=2)
        if ((color >= 28) & (peak >= 135)).sum() >= 6:
            return True
    return False


def series(panel: Panel) -> int | None:
    """Read the two small FT2 counters. Ignore occluded/uncertain digits."""
    score = 0
    for x in (216, 422):
        region = panel[6:14, x - 8 : x + 9, 1]
        if min(region[:, :4].mean(), region[:, -4:].mean()) < 205:
            return None
        ink = region[:, 5:12]
        if ink.min() > 135:
            return None
        # The zero has two long ink strokes. The one has a single stem.
        width = (ink[2:6, :] < 120).sum(axis=1).mean()
        if width >= 1.7 and ink.mean() < 172:
            continue
        if width <= 2.25 and ink.mean() > 186:
            score += 1
        else:
            return None
    return score


class Bout:
    """Prefer the result panel; keep set scores and round resets as fallbacks."""

    def __init__(self) -> None:
        self.playing = False
        self.result_latched = False
        self.marked = False
        self.same = 0
        self.since = 0.0
        self.last = 0.0
        self.score: int | None = None
        self.observed: deque[int] = deque(maxlen=3)

    def update(
        self, mode: str | None, seen: str, marked: bool, now: float, score: int | None = None
    ) -> str | None:
        if seen == "result":
            # The timer can disappear during an extended cinematic before RESULT.
            # Accept a complete result panel even if FULL has already timed out.
            if self.result_latched:
                return None
            self.result_latched = True
            self.playing = False
            return "result"
        if mode == RANK and self.playing:
            self.playing = False
            return "finish"
        if mode != FULL or seen != "match":
            self.same = 0
            self.observed.clear()
            return None
        if not self.playing:
            self.result_latched = False
            self.playing = True
            self.since = now
            self.marked = False
            self.same = 0
            self.last = now
            self.score = None
            self.observed.clear()
            return "begin"
        if now - self.last > 2:
            self.same = 0
            self.observed.clear()
        self.last = now
        if score is None:
            self.observed.clear()
        else:
            self.observed.append(score)
            if self.observed.count(score) == 3:
                previous = self.score
                self.score = score
                if previous is not None and score > previous and now - self.since >= 15:
                    self.since = now
                    return "rematch"
        if self.score is not None:
            return None
        self.same = 0 if marked == self.marked else self.same + 1
        if self.same < 3:
            return None
        self.same = 0
        self.marked = marked
        if not marked and now - self.since >= 15:
            self.since = now
            return "rematch"
        return None
