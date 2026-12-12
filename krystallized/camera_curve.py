"""Map the isolated drum level to a bounded, seekable camera envelope."""
from __future__ import annotations

import math

import numpy as np

DEFAULT_THRESHOLD = -36.
MIN_THRESHOLD = -60.
MAX_THRESHOLD = -1.
MAX_POINTS = 32
MAX_ZOOM = .035


def validate_curve(threshold, points):
    if type(threshold) not in (float, int) or not MIN_THRESHOLD <= threshold <= MAX_THRESHOLD:
        raise ValueError("鼓组推进阈值应在 −60 到 −1 dBFS 之间。")
    if not isinstance(points, list) or len(points) > MAX_POINTS:
        raise ValueError(f"镜头推进曲线最多支持 {MAX_POINTS} 个控制点。")
    prev = MIN_THRESHOLD
    for pair in points:
        if (not isinstance(pair, list) or len(pair) != 2
                or type(pair[0]) not in (float, int) or not prev < pair[0] <= 0
                or type(pair[1]) not in (float, int) or not 0 <= pair[1] <= 1):
            raise ValueError("镜头推进曲线需按电平递增，幅度应在 0 到 1 之间。")
        prev = pair[0]
    if points and prev != 0:
        raise ValueError("镜头推进曲线的最后一点应在 0 dBFS。")


def default_curve(threshold):
    # Relative spacing keeps the gentle knee when the user moves the gate.
    return [[threshold*ratio, amp] for ratio, amp in (
        (2/3, .12), (.5, .32), (1/3, .60), (1/6, .87), (0., 1.))]


def knots(threshold, points):
    """Absolute dBFS knots, with an implicit zero at the threshold.

    Keep muted custom knots on disk. Lowering the threshold restores them.
    """
    return [[threshold, 0.]] + [p for p in points or default_curve(threshold) if p[0] > threshold]


def response(db, threshold, points):
    x, y = zip(*knots(threshold, points))
    return np.interp(db, x, y)


def drum_amplitude(audio, fx, seconds):
    """Return None for mix playback, or drum displacement before the push gain.

    A peak reaches full height at its measured time and then eases back over
    the chosen decay. Use a bounded lookback so changing the curve or seeking
    never depends on playback order. Repeated hits cannot stack above 100%.
    """
    db = getattr(audio, "drum_db", None)
    if db is None:
        return None
    if not fx.push:
        return 0.
    pos = (seconds - audio.drum_delay) * audio.fps
    span = fx.decay * audio.fps
    start = max(0, math.ceil(pos - span))
    end = min(len(db), math.floor(pos) + 2)
    if start >= end:
        return 0.
    levels = db[start:end]
    if levels.max() <= fx.push_threshold:
        return 0.
    # Use at most one frame of attack for continuous motion at shutter times.
    age = pos - np.arange(start, end)
    phase = np.maximum(-age, age/span)
    weights = .5 + .5*np.cos(np.pi*phase)
    return float(np.max(weights * response(levels, fx.push_threshold, fx.push_curve)))
