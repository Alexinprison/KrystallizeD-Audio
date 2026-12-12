"""Seekable drum-level and MIDI envelopes for camera zoom."""
from __future__ import annotations

from bisect import bisect_right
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


def camera_decay(fx):
    return fx.decay if fx.push_decay is None else fx.push_decay


def trigger_amplitude(fx, seconds):
    """Maximum of all active Note On envelopes, independent of playback order.

    As every note has the same peak, only the latest note to reach its
    plateau and the earliest note still attacking can produce this maximum.
    """
    notes = fx.midi_notes
    t = seconds - fx.midi_offset
    peak_time = t - fx.push_attack
    # Allow roundoff at exact onsets, e.g. 0.3 - 0.1.
    split = bisect_right(notes, peak_time + 1e-10)
    phase = 1.
    if split:
        age = peak_time - notes[split-1]
        if age <= fx.push_sustain:
            return 1.
        phase = min(1., (age - fx.push_sustain) / camera_decay(fx))
    if fx.push_attack and split < len(notes) and notes[split] < t:
        phase = min(phase, (notes[split] - peak_time) / fx.push_attack)
    return .5 + .5*math.cos(math.pi*phase)


def drum_amplitude(audio, fx, seconds):
    """Apply the same attack, hold and return to each level measurement.

    With zero attack, preserve the original one-frame interpolation up to
    the measured peak. A positive attack starts at the measurement instead.
    """
    db = getattr(audio, "drum_db", None)
    if db is None:
        return None
    if not fx.push:
        return 0.
    fps = audio.fps
    pos = (seconds - audio.drum_delay) * fps
    attack = fx.push_attack * fps
    hold = fx.push_sustain * fps
    decay = camera_decay(fx) * fps
    start = max(0, math.ceil(pos - attack - hold - decay))
    end = min(len(db), math.floor(pos) + (1 if attack else 2))
    if start >= end:
        return 0.
    levels = db[start:end]
    if levels.max() <= fx.push_threshold:
        return 0.
    age = pos - np.arange(start, end) - attack
    phase = np.maximum(0., np.maximum(-age / (attack or 1.), (age - hold) / decay))
    weights = .5 + .5*np.cos(np.pi*phase)
    return float(np.max(weights * response(levels, fx.push_threshold, fx.push_curve)))
