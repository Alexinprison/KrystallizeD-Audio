"""Seekable level mapping and beat, onset or MIDI envelopes for camera zoom."""
from __future__ import annotations

from bisect import bisect_right
from functools import lru_cache
import math

import numpy as np

from .rhythm import event_times

DEFAULT_THRESHOLD = -36.
MIN_THRESHOLD = -60.
MAX_THRESHOLD = -1.
MAX_POINTS = 32
MAX_ZOOM = .035
CAMERA_MODES = {"audio": "Audio · 电平", "downbeat": "下拍", "onset": "起音", "trigger": "MIDI"}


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


def event_amplitude(fx, notes, t):
    """Maximum of all active Note On envelopes, independent of playback order.

    As every note has the same peak, only the latest note to reach its
    plateau and the earliest note still attacking can produce this maximum.
    """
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


def trigger_amplitude(fx, seconds):
    return event_amplitude(fx, fx.midi_notes, seconds - fx.midi_offset)


def level_source(audio, *, independent=False):
    """Read the active track, or the isolated stem for independent drum layers."""
    db = getattr(audio, "drum_db", None)
    if independent:
        return db if db is not None else getattr(audio, "stem_db", None)
    return db if db is not None else getattr(audio, "rms_db", None)


def _sample(db, pos):
    left = int(pos)
    if left + 1 >= len(db):
        return float(db[left])
    return float(db[left]) + (pos-left)*(float(db[left+1])-float(db[left]))


def meter_db(audio, seconds, *, independent=False):
    db = level_source(audio, independent=independent)
    if db is None:
        return None
    pos = round((seconds - audio.drum_delay)*audio.fps, 9)
    return _sample(db, pos) if 0 <= pos < len(db) else -120.


@lru_cache(maxsize=32)
def _weights(fps, smoothing):
    # A finite tail of six time constants makes random access deterministic.
    tau = fps*smoothing
    weights = np.exp(-np.arange(math.ceil(6*tau)+1)/tau)
    return weights / weights.sum()


def drum_amplitude(audio, fx, seconds, *, independent=False):
    """Map level directly through the drawn curve and smooth the output.

    Audio has no gate-triggered pulse, peak hold, attack or release. The same
    mapping drives the editor meter, layer scaling, shutter and video samples.
    """
    db = level_source(audio, independent=independent)
    if db is None:
        return None
    pos = round((seconds - audio.drum_delay)*audio.fps, 9)
    if not 0 <= pos < len(db):
        return 0.
    if not fx.push_smoothing:
        return float(response(_sample(db, pos), fx.push_threshold, fx.push_curve))
    weights = _weights(audio.fps, fx.push_smoothing)
    def filtered(i):
        levels = db[max(0, i-len(weights)+1):i+1]
        values = response(levels, fx.push_threshold, fx.push_curve)
        # Extend the first sample backwards to avoid fading in a steady tone.
        result = np.dot(values[::-1], weights[:len(values)])
        if len(values) < len(weights):
            result += values[0]*weights[len(values):].sum()
        return float(result)
    i = int(pos)
    current = filtered(i)
    if pos > i and i+1 < len(db):
        current += (pos-i)*(filtered(i+1)-current)
    return current


def camera_amplitude(audio, fx, seconds):
    if fx.camera_mode == "trigger":
        return trigger_amplitude(fx, seconds)
    if fx.camera_mode in ("downbeat", "onset"):
        return event_amplitude(fx, event_times(audio, fx.camera_mode), seconds)
    return drum_amplitude(audio, fx, seconds)
