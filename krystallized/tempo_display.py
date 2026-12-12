"""Seekable tempo readout and hinged split-flap animation for all render paths."""
from __future__ import annotations

from bisect import bisect_right
import math
from typing import NamedTuple

import cv2
import numpy as np


class Reading(NamedTuple):
    value: float
    previous: float
    progress: float

    def label(self, *, previous=False, whole=False):
        bpm = self.previous if previous else self.value
        if not bpm:
            return "AUDIO" if whole else "FREE TEMPO"
        return f"{round(bpm) if whole else bpm:g} BPM"


def detected_sections(times, default):
    """Find sustained tempo steps for display only. Do not retime detected beats.

    A new speed needs six consecutive consistent intervals on *both* sides.
    This keeps the counter steady through timing jitter and single missed hits.
    """
    steady = ((0.,), (default,))
    if times is None or len(times) < 13:
        return steady
    spans = np.diff(np.asarray(times, dtype=np.float64))
    windows = np.lib.stride_tricks.sliding_window_view(spans, 6)
    mean = windows.mean(axis=1)
    stable = ((mean >= 60/320) & (mean <= 60/30)
              & (np.abs(windows - mean[:, None]).max(axis=1) <= .055 * mean))
    left, right = mean[:-6], mean[6:]
    steps = stable[:-6] & stable[6:] & (np.abs(left - right) >= left * .065)
    starts, values = [0.], []
    for index in np.flatnonzero(steps):
        old, new = round(60 / left[index]), round(60 / right[index])
        if not values:
            values.append(old)
        if abs(new - values[-1]) >= .05 * values[-1]:
            starts.append(float(times[index + 6]))
            values.append(new)
    return (tuple(starts), tuple(values)) if values else steady


def reading(audio, seconds):
    """Use song time, including beat offset. Short segments finish flipping early."""
    tempo = audio.tempo_map
    if tempo and tempo.mode == "manual" and tempo.segments:
        parts = tempo.segments
        local = seconds - tempo.offset / 1000
        index = max(0, bisect_right(parts, local, key=lambda p: p.start) - 1)
        value = parts[index].bpm
        while index and value == parts[index-1].bpm:
            index -= 1
        if not index:
            return Reading(value, value, 1.)
        previous = parts[index-1].bpm
        elapsed = local - parts[index].start
        length = .32
        if index + 1 < len(parts):
            length = min(length, parts[index+1].start - parts[index].start)
    else:
        starts, values = getattr(audio, "tempo_sections", ((0.,), (audio.bpm,)))
        index = max(0, bisect_right(starts, seconds)-1)
        value = values[index]
        if not index:
            return Reading(value, value, 1.)
        previous = values[index-1]
        elapsed = seconds - starts[index]
        length = .32
    return Reading(value, previous, min(1., max(0., elapsed / length)))


def flip(old, new, progress):
    """Rotate the old upper flap towards the viewer, then land the new lower flap.

    Accept a glyph mask or premultiplied RGBA. Keep unchanged columns static.
    """
    if progress <= 0:
        return old
    if progress >= 1:
        return new
    h, w = new.shape[:2]
    changed = np.flatnonzero(np.any(old != new, axis=(0, 2) if new.ndim == 3 else 0))
    if h < 4 or w < 2 or not len(changed):
        return new if progress >= .5 else old
    start, end = max(0, changed[0]-1), min(w, changed[-1]+2)
    mid = h // 2
    # During the flip, the new top and old bottom are visible behind the flap.
    frame = new.copy()
    frame[mid:] = old[mid:]
    face = math.cos(progress * math.pi)
    top = face > 0
    panel = old[:mid, start:end] if top else new[mid:, start:end]
    height = round(abs(face) * len(panel))
    if height:
        width = end-start
        overhang = round(.065 * h * math.sin(math.pi * progress))
        flap = cv2.resize(panel, (width, height), interpolation=cv2.INTER_AREA)
        if overhang and height >= 2:
            # The free edge appears wider than the hinged edge.
            hinge, edge = (height-1, 0) if top else (0, height-1)
            src = np.float32([[0, hinge], [width-1, hinge], [0, edge], [width-1, edge]])
            dst = src.copy()
            dst[2, 0] -= overhang
            dst[3, 0] += overhang
            flap = cv2.warpPerspective(flap, cv2.getPerspectiveTransform(src, dst), (width, height))
        y = mid-height if top else mid
        frame[y:y+height, start:end] = cv2.convertScaleAbs(flap, alpha=.52+.48*abs(face))
    crease = frame[mid:mid+max(1, h//48), start:end]
    crease[:] = cv2.convertScaleAbs(crease, alpha=1-.78*math.sin(math.pi*progress))
    return frame
