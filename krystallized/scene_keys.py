"""Independent scalar animation tracks, timed relative to the entire song."""
from __future__ import annotations

from bisect import bisect_left
from dataclasses import replace
from operator import itemgetter

from .rhythm import BEAT_SOURCES


def validate_tracks(tracks, ranges):
    if not isinstance(tracks, dict):
        raise ValueError("场景关键帧应按参数分组。")
    for name, points in tracks.items():
        if (name not in ranges and name != "beat_source") or not isinstance(points, list) or not points:
            raise ValueError("未知的场景参数或空的关键帧列表。")
        label, low, high = ranges.get(name, ("节拍判定", 0, 1))
        previous = -1.
        for point in points:
            if (not isinstance(point, list) or len(point) != 2
                    or type(point[0]) not in (float, int)):
                raise ValueError(f"{label}关键帧需要时间和数值。")
            at, value = point
            if name == "beat_source":
                if not (0 <= at <= 1 and previous < at and isinstance(value, str) and value in BEAT_SOURCES):
                    raise ValueError("节拍判定关键帧需要递增时间和有效的模式。")
            elif not (0 <= at <= 1 and previous < at and type(value) in (float, int) and low <= value <= high):
                raise ValueError(f"{label}关键帧时间须在 0–1 之间递增，数值范围为 {low:g}–{high:g}。")
            previous = at


def sample(points, at):
    """Match the layer editor's smoothstep curve and hold both endpoints."""
    i = bisect_left(points, at, key=itemgetter(0))
    if not i:
        return points[0][1]
    if i == len(points):
        return points[-1][1]
    start, a = points[i-1]
    end, b = points[i]
    if abs(at - end) < 1e-14:
        return b
    if isinstance(a, str):
        return a  # Mode changes are instantaneous at the next key.
    t = (at-start) / (end-start)
    return a + (b-a) * (t*t*(3-2*t))


def sample_scene(scene, at):
    """Never mutate the template shared by the GUI and parallel frame workers."""
    if not scene.fx.scene_keys:
        return scene
    values = {key: sample(points, at) for key, points in scene.fx.scene_keys.items()}
    response = values.pop("response", scene.response)
    return replace(scene, response=response, fx=replace(scene.fx, **values))


def locate(points, seconds, duration):
    """Return the insertion index and whether a key is within half a 60 fps frame."""
    at = seconds / duration
    i = bisect_left(points, at, key=itemgetter(0))
    if i and (i == len(points) or at-points[i-1][0] < points[i][0]-at):
        if abs(points[i-1][0]-at) * duration <= .5/60:
            return i-1, True
    return i, i < len(points) and abs(points[i][0]-at) * duration <= .5/60


def record(scene, key, value, seconds, duration):
    points = scene.fx.scene_keys.setdefault(key, [])
    i, current = locate(points, seconds, duration)
    if current:
        points[i][1] = value
    else:
        points.insert(i, [seconds/duration, value])
