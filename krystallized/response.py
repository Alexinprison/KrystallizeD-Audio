"""A time-addressable response track shared by frame and motion-blur samples."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import replace

import numpy as np

from .camera_curve import camera_decay, drum_amplitude, event_amplitude, events, level_curve


class BeatProgram:
    def __init__(self, audio, fx):
        self.audio = audio
        # Hold the first key before it, as for scalar scene controls. Repeated
        # keys of the same type must not chop off an envelope in progress.
        points = fx.scene_keys.get("beat_source") or [(0, fx.beat_source)]
        self.starts = [-float("inf")]
        self.modes = [points[0][1]]
        for at, mode in points[1:]:
            if mode != self.modes[-1]:
                self.starts.append(at * audio.duration)
                self.modes.append(mode)
        self.tracks = {mode: events(audio, fx, mode) for mode in set(self.modes) if mode != "audio"}
        self.view = self._motion_view(fx)

    def at(self, t, fx):
        """Sample at full precision, even between two adjacent analysis frames."""
        section = bisect_right(self.starts, t + 1e-10)
        mode = self.modes[section-1]
        if mode == "audio":
            return drum_amplitude(self.audio, fx, t) or 0.
        notes, weights = self.tracks[mode]
        return event_amplitude(fx, notes, t, weights, self.starts[section-1])

    def _motion_view(self, fx):
        """Precompute only what cumulative particle travel and phrase lighting use."""
        aa = self.audio
        n = len(aa.rms)
        seconds = np.arange(n) / aa.fps
        strengths = np.zeros(n, np.float32)
        pulse = np.zeros_like(strengths)
        curve = level_curve(aa, fx) if "audio" in self.modes else None
        decay = camera_decay(fx)
        attack, hold = fx.push_attack, fx.push_sustain
        for start, end, mode in zip(self.starts, self.starts[1:] + [np.inf], self.modes):
            # Multiplying a fractional key time back by song duration can
            # put its first event one ulp before the start of the new mode.
            edges = (start - 1e-10, end - 1e-10)
            lo, hi = np.searchsorted(seconds, edges)
            if mode == "audio":
                pulse[lo:hi] = curve[lo:hi]
                continue
            times, weights = self.tracks[mode]
            a, b = np.searchsorted(times, edges)
            times, weights = times[a:b], weights[a:b]
            frames = np.searchsorted(seconds, times - 1e-10)
            valid = (times >= 0) & (frames < hi)
            np.maximum.at(strengths, frames[valid], weights[valid])
            # Limit each update to the support of a single event.
            for when, frame, weight in zip(times, frames, weights):
                last = min(hi, frame + int(np.ceil((attack + hold + decay)*aa.fps)) + 1)
                if frame >= last:
                    continue
                age = np.maximum(0., seconds[frame:last] - when)
                phase = np.clip((age-attack-hold)/decay, 0, 1)
                if attack:
                    phase = np.maximum(phase, 1-age/attack)
                values = weight * (.5+.5*np.cos(np.pi*phase))
                np.maximum(pulse[frame:last], values, out=pulse[frame:last])
        return replace(aa, pulse=pulse, beat_strength=strengths)
