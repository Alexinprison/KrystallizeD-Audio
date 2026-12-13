"""Song-time note grid shared by synchronised responses and the MIDI roll."""
from __future__ import annotations

import math

import numpy as np

from .rhythm import event_times


DIVISIONS = ("1/1", "1/2", "1/4", "1/8", "1/16", "1/32")


class BeatGrid:
    """Piecewise linear mapping between seconds and musical quarter notes.

    In manual mode every section begins a new measure, even when the last
    measure was cut short. In automatic mode the analyser has already applied
    the global offset to its beat timestamps. Never add the offset twice.
    """

    def __init__(self, audio, settings=None):
        settings = settings or getattr(audio, "tempo_map", None)
        self.duration = audio.duration
        self.numerator = getattr(settings, "beats_per_bar", 4)
        self.denominator = getattr(settings, "beat_unit", 4)
        self.bar = 4 * self.numerator / self.denominator
        self.reference = False
        offset = getattr(settings, "offset", 0.) / 1000
        if getattr(settings, "mode", None) == "manual" and settings.segments:
            self.times = np.array([p.start + offset for p in settings.segments])
            self.periods = 60 / np.array([p.bpm for p in settings.segments])
            self.quarters = np.r_[0., np.cumsum(np.diff(self.times) / self.periods[:-1])]
            self.starts = self.quarters
        else:
            self.times = np.unique(np.asarray(event_times(audio, "beat"), dtype=float))
            bpm = getattr(audio, "bpm", 0.)
            if len(self.times) < 2:
                self.reference = not bpm
                if not len(self.times):
                    self.times = np.array([offset])
                self.periods = np.array([60 / bpm if bpm else .5])
            else:
                gaps = np.diff(self.times)
                self.periods = np.r_[gaps, np.median(gaps[-4:])]
            self.quarters = np.arange(len(self.times), dtype=float)
            down = np.asarray(event_times(audio, "downbeat"))
            # Keep the pickup on whole quarter notes even in a 3/8 grid.
            # In default 4/4, re-anchor after a detected missing/extra beat.
            # User-specified meters retain their own regular bar lengths.
            self.starts = np.array([0.])
            if len(down):
                indices = np.unique(np.rint(np.interp(down, self.times, self.quarters)))
                if self.numerator == self.denominator == 4:
                    self.starts = indices[np.r_[True, np.diff(indices) % 4 != 0]]
                else:
                    self.starts = indices[:1]

    def seconds(self, quarters):
        i = np.maximum(0, np.searchsorted(self.quarters, quarters, side="right") - 1)
        return self.times[i] + (quarters - self.quarters[i]) * self.periods[i]

    def quarter(self, seconds):
        i = np.maximum(0, np.searchsorted(self.times, seconds, side="right") - 1)
        return self.quarters[i] + (seconds - self.times[i]) / self.periods[i]

    def bpm(self, seconds):
        i = max(0, np.searchsorted(self.times, seconds, side="right") - 1)
        return 60 / self.periods[i]

    def lines(self, step, begin=0., end=None):
        """Return seconds, section-local indices and measure numbers in [begin, end)."""
        end = self.duration if end is None else end
        lo, hi = self.quarter(begin), self.quarter(end)
        sections = self.starts
        spans = np.r_[sections[1:], hi]
        first_bar = 1 + math.floor(sections[0] / self.bar)
        result = []
        for i, start in enumerate(sections):
            if i and start >= hi:
                break
            stop = min(hi, spans[i])
            if stop > lo:
                first = math.ceil((max(lo, start if i else 0.) - start) / step - 1e-9)
                last = math.ceil((stop - start) / step - 1e-9)
                local = np.arange(first, last)
                if len(local):
                    position = start + local * step
                    result.append((self.seconds(position), local,
                                   first_bar + np.floor(local * step / self.bar + 1e-9).astype(int)))
            first_bar += math.ceil((stop - start) / self.bar - 1e-9)
        if not result:
            return np.array([]), np.array([], dtype=int), np.array([], dtype=int)
        return tuple(np.concatenate(values) for values in zip(*result))

    def division(self, division):
        if division == "bar":
            return self.bar
        if division not in DIVISIONS:
            raise ValueError("无效的同步音符时值。")
        return 4 / int(division[2:])


def sync_times(audio, settings=None, division="1/4"):
    """Return the exact trigger times in seconds. Silent audio has no inferred tempo."""
    grid = BeatGrid(audio, settings)
    step = grid.division(division)
    if grid.reference:
        return np.array([])
    return grid.lines(step)[0]
