"""Read-only OBS scene-item checks, including nested scenes and groups."""

from math import cos, radians, sin

from .broadcast import Data, _Link

type Polygon = list[tuple[float, float]]


def _clip(points: Polygon, left: float, top: float, right: float, bottom: float) -> Polygon:
    """Intersect the transformed capture with an ancestor's visible rectangle."""
    if right <= left or bottom <= top:
        return []
    for axis, edge, sign in ((0, left, 1), (0, right, -1), (1, top, 1), (1, bottom, -1)):
        if not points:
            return []
        kept: Polygon = []
        prev = points[-1]
        for p in points:
            inside = (p[axis] - edge) * sign >= 0
            if inside != ((prev[axis] - edge) * sign >= 0):
                t = (edge - prev[axis]) / (p[axis] - prev[axis])
                kept.append((prev[0] + t * (p[0] - prev[0]), prev[1] + t * (p[1] - prev[1])))
            if inside:
                kept.append(p)
            prev = p
        points = kept
    return points


def _offset(align: int, left: int, right: int) -> float:
    return 0 if align & left else 1 if align & right else 0.5


def _project(points: Polygon, tr: Data) -> Polygon:
    x, y = tr.get("cropLeft", 0), tr.get("cropTop", 0)
    w = tr["sourceWidth"] - x - tr.get("cropRight", 0)
    h = tr["sourceHeight"] - y - tr.get("cropBottom", 0)
    points = _clip(points, x, y, x + w, y + h)
    if not points:
        return []
    sx, sy = tr.get("scaleX", 1), tr.get("scaleY", 1)
    if not sx or not sy:
        return []
    bw, bh = abs(w * sx), abs(h * sy)
    kind = tr.get("boundsType", "OBS_BOUNDS_NONE")
    if kind != "OBS_BOUNDS_NONE":
        bw, bh = tr["boundsWidth"], tr["boundsHeight"]
        fx, fy = bw / abs(w * sx), bh / abs(h * sy)
        if kind == "OBS_BOUNDS_STRETCH":
            sx, sy = sx * fx, sy * fy
        else:
            factor = {
                "OBS_BOUNDS_SCALE_INNER": min(fx, fy),
                "OBS_BOUNDS_SCALE_OUTER": max(fx, fy),
                "OBS_BOUNDS_SCALE_TO_WIDTH": fx,
                "OBS_BOUNDS_SCALE_TO_HEIGHT": fy,
                "OBS_BOUNDS_MAX_ONLY": min(1, fx, fy),
            }[kind]
            sx, sy = sx * factor, sy * factor
    alignment = tr.get("boundsAlignment", 0)
    dx = (bw - abs(w * sx)) * _offset(alignment, 1, 2)
    dy = (bh - abs(h * sy)) * _offset(alignment, 4, 8)
    points = [
        (dx + (px - x - (w if sx < 0 else 0)) * sx,
         dy + (py - y - (h if sy < 0 else 0)) * sy)
        for px, py in points
    ]
    if tr.get("cropToBounds"):
        points = _clip(points, 0, 0, bw, bh)
    ax = bw * _offset(tr["alignment"], 1, 2)
    ay = bh * _offset(tr["alignment"], 4, 8)
    angle = radians(tr.get("rotation", 0))
    c, s = cos(angle), sin(angle)
    return [
        (tr["positionX"] + (px - ax) * c - (py - ay) * s,
         tr["positionY"] + (px - ax) * s + (py - ay) * c)
        for px, py in points
    ]


def _visible(path: list[Data], width: int, height: int) -> bool:
    w, h = path[-1]["sourceWidth"], path[-1]["sourceHeight"]
    points: Polygon = [(0, 0), (w, 0), (w, h), (0, h)]
    for tr in reversed(path):
        points = _project(points, tr)
    points = _clip(points, 0, 0, width, height)
    return abs(sum(
        points[i - 1][0] * y - points[i - 1][1] * x for i, (x, y) in enumerate(points)
    )) >= 2


def inspect_layout(link: _Link, scenes: dict[str, str], source: str) -> dict[str, str]:
    cache: dict[tuple[str, bool], list[Data]] = {}
    try:
        canvas = link.request("GetVideoSettings")
        width, height = canvas["baseWidth"], canvas["baseHeight"]
    except Exception:
        return {key: "unknown" for key in scenes}

    def walk(name: str, group: bool, path: list[Data], parents: set[str], hidden: bool) -> str:
        if name in parents or len(path) >= 12:
            return "unknown"
        if (name, group) not in cache:
            if len(cache) >= 64:
                return "unknown"
            method = "GetGroupSceneItemList" if group else "GetSceneItemList"
            cache[name, group] = link.request(method, sceneName=name)["sceneItems"]
        failures = set()
        for item in cache[name, group]:
            child = item["sourceName"]
            is_group = bool(item.get("isGroup"))
            nested = is_group or item.get("sourceType") == "OBS_SOURCE_TYPE_SCENE"
            if child != source and not nested:
                continue
            inactive = hidden or not item["sceneItemEnabled"]
            chain = path + [item.get("sceneItemTransform", {})]
            if child == source:
                if inactive:
                    failures.add("hidden")
                elif _visible(chain, width, height):
                    return "visible"
                else:
                    failures.add("outside")
            else:
                result = walk(child, is_group, chain, parents | {name}, inactive)
                if result == "visible":
                    return result
                failures.add(result)
        return next((s for s in ("unknown", "outside", "hidden") if s in failures), "missing")

    result = {}
    for key, name in scenes.items():
        try:
            result[key] = walk(name, False, [], set(), False)
        except Exception:
            result[key] = "unknown"
    return result
