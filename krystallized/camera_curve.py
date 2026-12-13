"""Seekable dynamics shared by camera, scene lighting and layer animation."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from functools import lru_cache
import math

import numpy as np

from .rhythm import event_times

DEFAULT_THRESHOLD = -36.
MIN_THRESHOLD = -60.
MAX_THRESHOLD = -1.
MAX_POINTS = 32
MAX_ZOOM = .035


def validate_curve(threshold, points):
    if type(threshold) not in (float, int) or not MIN_THRESHOLD <= threshold <= MAX_THRESHOLD:
        raise ValueError("响度阈值应在 −60 到 −1 dBFS 之间。")
    if not isinstance(points, list) or len(points) > MAX_POINTS:
        raise ValueError(f"响度响应曲线最多支持 {MAX_POINTS} 个控制点。")
    prev = MIN_THRESHOLD
    for pair in points:
        if (not isinstance(pair, list) or len(pair) != 2
                or type(pair[0]) not in (float, int) or not prev < pair[0] <= 0
                or type(pair[1]) not in (float, int) or not 0 <= pair[1] <= 1):
            raise ValueError("响度响应曲线需按电平递增，幅度应在 0 到 1 之间。")
        prev = pair[0]
    if points and prev != 0:
        raise ValueError("响度响应曲线的最后一点应在 0 dBFS。")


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


def event_amplitude(fx, notes, t, strengths=None, start=-math.inf):
    """Maximum of active, velocity-weighted envelopes at an exact song time."""
    decay = camera_decay(fx)
    first = bisect_left(notes, max(start, t-fx.push_attack-fx.push_sustain-decay)-1e-10)
    last = bisect_right(notes, t+1e-10)
    peak = 0.
    for i in range(last-1, first-1, -1):
        age = max(0., t - notes[i])
        if age < fx.push_attack:
            phase = 1. - age / fx.push_attack
        else:
            phase = min(1., max(0., age-fx.push_attack-fx.push_sustain)/decay)
        strength = 1. if strengths is None else float(strengths[i])
        peak = max(peak, strength * (.5 + .5*math.cos(math.pi*phase)))
        if peak == 1.:
            break
    return peak


def events(audio, fx, mode=None):
    """Share the same unquantised timestamps with both editors and rendering."""
    mode = mode or fx.beat_source
    if mode == "trigger":
        if fx.midi_events:
            notes = np.asarray(fx.midi_events)
            # A simultaneous chord is one visual hit at the strongest velocity.
            times, indices = np.unique(notes[:, 0], return_inverse=True)
            values = np.zeros(len(times))
            np.maximum.at(values, indices, notes[:, 2]/127)
        else:
            times = np.asarray(fx.midi_notes)
            values = np.ones(len(times))
        times = times + fx.midi_offset
        keep = (times >= 0) & (times < getattr(audio, "duration", math.inf))
        return times[keep], values[keep]
    elif mode == "sync" and audio is not None:
        from .beat_grid import sync_times
        times = sync_times(audio, division=fx.sync_division)
    elif mode == "auto" and audio is not None:
        times = np.asarray(event_times(audio, "onset"))
        if getattr(audio, "onset_values", None) is not None:
            return times, audio.onset_values
        indices = np.clip(np.rint(times*audio.fps).astype(int), 0, len(audio.onset)-1)
        return times, audio.onset[indices]
    else:
        times = np.empty(0)
    return times, np.ones(len(times))


def trigger_amplitude(fx, seconds):
    notes, weights = events(None, fx, "trigger")
    return event_amplitude(fx, notes, seconds, weights)


def level_source(audio, *, independent=False, source="drums"):
    """An explicitly drum-driven layer remains silent until a stem is present."""
    stem = getattr(audio, "stem_db", None)
    if stem is None:
        stem = getattr(audio, "drum_db", None)
    if independent or (source == "drums" and stem is not None):
        return stem
    mix = getattr(audio, "mix_db", None)
    return mix if mix is not None else getattr(audio, "rms_db", None)


def _sample(db, pos):
    left = int(pos)
    if left + 1 >= len(db):
        return float(db[left])
    return float(db[left]) + (pos-left)*(float(db[left+1])-float(db[left]))


def meter_db(audio, seconds, *, independent=False, source="drums"):
    db = level_source(audio, independent=independent, source=source)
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
    db = level_source(audio, independent=independent, source=fx.audio_source)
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


def level_curve(audio, fx):
    """Vector equivalent of drum_amplitude for the overview and accumulated motion."""
    db = level_source(audio, source=fx.audio_source)
    if db is None:
        return np.zeros_like(audio.rms)
    x = np.arange(len(db))
    position = np.round(x - audio.drum_delay*audio.fps, 9)
    if fx.push_smoothing:
        y = response(db, fx.push_threshold, fx.push_curve)
        weights = _weights(audio.fps, fx.push_smoothing)
        y = np.convolve(np.pad(y, (len(weights)-1, 0), mode="edge"), weights, mode="valid")
        values = np.interp(position, x, y)
    else:
        values = response(np.interp(position, x, db), fx.push_threshold, fx.push_curve)
    values[(position < 0) | (position >= len(db))] = 0.
    return values


def camera_amplitude(audio, fx, seconds):
    if fx.beat_source == "audio":
        return drum_amplitude(audio, fx, seconds)
    notes, weights = events(audio, fx)
    return event_amplitude(fx, notes, seconds, weights)
