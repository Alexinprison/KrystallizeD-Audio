"""Seekable, beat-aligned montage of the three concert presets."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import replace
import math

import cv2
import numpy as np
from PIL import Image

from .analysis import Analysis
from .background import MEDIA, framing, set_media
from .camera_curve import camera_decay
from .effects import COLOR_CONTROLS
from .layout import theme_preset
from .media import Track
from .render import Renderer, grade
from .response import BeatProgram
from .scene_keys import sample


_THEMES = ("prism", "voltage", "eclipse")


def _edits(audio, duration):
    """Find an accent or a change in dynamics near each phrase boundary."""
    fps = audio.fps
    length = min(len(audio.rms), math.ceil(fps*duration))
    if duration < 5 or np.max(audio.rms[:length]) < 1e-4:
        return ()

    # Leave a longer first shot for the title. On longer songs aim for four
    # bars per shot, with a slower rhythm when the tempo is unknown.
    beat = 60/audio.bpm if audio.bpm > 0 else .65
    count = (1 if duration < 8 else 2 if duration < 13
             else max(3, round(duration / max(8, 16*beat))-1))
    spacing = duration / (count+1)
    lead = min(spacing*.5, 2.)
    radius = round(.30 * spacing * fps)
    window = max(1, round(fps*min(.85, 2*beat)))
    kick = max(1, round(fps*.13))
    energy = np.cumsum(np.r_[0, audio.rms[:length]], dtype=np.float64)
    sub = np.cumsum(np.r_[0, audio.bass[:length]], dtype=np.float64)

    cuts = []
    for index in range(count):
        target = round(((index+1)*spacing + lead)*fps)
        start = max(target-radius, window)
        end = min(target+radius, length-round(min(1.6, .44*spacing)*fps))
        ix = np.arange(start, end+1)
        if not len(ix):
            continue
        before = (energy[ix] - energy[ix-window]) / window
        after = (energy[ix+window] - energy[ix]) / window
        # Never inject a camera hit into a long silent gap.
        if np.max(before+after) < 1e-4:
            continue
        low_rise = (sub[ix+kick] + sub[ix-kick] - 2*sub[ix]) / kick
        weight = (.79*audio.beat_strength[ix] + .20*audio.pulse[ix]
                  + .78*abs(after-before) + .65*np.maximum(0, low_rise)
                  - .52*((ix-target)/radius)**2)
        # Prefer the actual attack over a neighbouring sample of the swell.
        attacks = audio.beat_strength[ix] > 0.
        if attacks.any():
            weight[~attacks] = -np.inf
        weight[before+after < 1e-4] = -np.inf
        if np.isfinite(weight).any():
            cuts.append(int(ix[weight.argmax()])/fps)
    return tuple(cuts)


def _push(rgb, focus, scale):
    height, width = rgb.shape[:2]
    matrix = cv2.getRotationMatrix2D((width*focus[0], height*focus[1]), 0, scale)
    return cv2.warpAffine(rgb, matrix, (width, height))


def _transition(image, other, focus, speed, before, rest):
    """Carry luminous, defocused rays across a cut without duplicating text."""
    zoom = 1 + (.108 if before else .085)*speed
    rgb = _push(np.asarray(image), focus, zoom)
    small = (384, 216)
    src = cv2.resize(np.asarray(other), small, interpolation=cv2.INTER_AREA)
    src = cv2.GaussianBlur(src, (0, 0), 2)
    streaks = np.zeros_like(src, np.float32)
    for step in range(1, 10):
        streaks += _push(src, focus, 1 + step*.095)
    # Let rests go dark. Screen the reflected light over the incoming image
    # to preserve highlights and keep the lettering legible.
    exposure = 1 - (.78 if rest else .15)*speed
    flare = (.14 if rest else .8)*speed
    glow = cv2.convertScaleAbs(streaks, alpha=flare/9, beta=flare*9)
    inverse = cv2.convertScaleAbs(rgb, alpha=-exposure, beta=255)
    shade = cv2.multiply(inverse, cv2.resize(cv2.bitwise_not(glow), image.size), scale=1/255)
    return Image.fromarray(cv2.bitwise_not(shade))


class Medley:
    """Sample one continuous song clock across scene changes and reverse seeks."""

    def __init__(self, analysis: Analysis, track: Track, size: tuple[int, int],
                 duration: float | None = None, *, camera=None, response=None):
        self.audio = analysis
        self.track = track
        self.size = size
        self.duration = min(duration or analysis.duration, analysis.duration)
        cues = BeatProgram(analysis, camera).view if camera is not None else analysis
        self.cuts = _edits(cues, self.duration)
        self.shots = tuple(_THEMES[i % len(_THEMES)] for i in range(len(self.cuts)+1))
        self.beat = min(.6, 60/analysis.bpm) if analysis.bpm > 0 else .5
        self.renderers = {}
        self.color = camera
        self.focus = {"prism": (.34, .50), "voltage": (.62, .51)}
        for key in dict.fromkeys(self.shots):
            layout = theme_preset(key)
            if camera is not None:
                if camera.background in MEDIA:
                    set_media(layout.fx, camera.background, camera.image, framing(camera))
                layout.fx.scene_keys = {k: points for k, points in camera.scene_keys.items()
                                        if k not in COLOR_CONTROLS}
                # Resolve gain and linked decay before changing themes. Leave
                # each theme's own pulse, shake and lighting presets intact.
                layout.fx.push = camera.amount("push")
                layout.fx.push_decay = camera_decay(camera)
                if response is not None:
                    layout.response = response
                for attr in ("beat_source", "sync_division", "audio_source", "midi_events", "push_smoothing",
                             "midi_notes", "midi_name", "midi_offset",
                             "cover_grade", "background_grade", "title_font", "artist_font",
                             "push_attack", "push_sustain", "push_curve", "push_threshold"):
                    setattr(layout.fx, attr, getattr(camera, attr))
            layout.fx.opener = 3.6 if key == "prism" and self.duration >= 5 else 0.
            if self.duration < 1.:
                layout.fx.intro = layout.fx.outro = 0.
            if key == "eclipse":
                lens = layout.layers["wave"]
                self.focus[key] = lens.x, lens.y
            self.renderers[key] = Renderer(analysis, track, layout, size, self.duration)

    def close(self):
        for renderer in self.renderers.values():
            renderer.close()

    def frame(self, seconds: float) -> Image.Image:
        t = max(0., min(self.duration, seconds))
        img = self._cut_frame(t)
        if self.color is None:
            return img
        # Apply the grade once, after the transition has added its light flare.
        values = {k: sample(self.color.scene_keys[k], t / self.audio.duration)
                  for k in COLOR_CONTROLS if k in self.color.scene_keys}
        return grade(img, replace(self.color, **values) if values else self.color)

    def _cut_frame(self, t):
        shot = bisect_right(self.cuts, t)
        image = self.renderers[self.shots[shot]].frame(t)
        for index in (shot-1, shot):
            if not 0 <= index < len(self.cuts):
                continue
            cut = self.cuts[index]
            delta = t - cut
            before = delta < 0
            span = self.beat * (.5 if before else .75)
            if abs(delta) < span:
                incoming = self.shots[index+1]
                other = self.renderers[incoming if before else self.shots[index]].frame(t)
                # Accelerate for half a beat and ease out for three quarters.
                speed = (1 - abs(delta)/span)**3
                if not self.audio.bpm:
                    speed *= .42
                i = round(cut*self.audio.fps)
                rest = before and self.audio.rms[i-2] < .08
                return _transition(image, other, self.focus[incoming], speed, before, rest)

        fade = min(1., self.duration*.12)
        if self.duration >= 1. and t > self.duration-fade:
            x = max(0., (self.duration-t-.05*fade)/(.95*fade))
            return Image.fromarray(cv2.convertScaleAbs(np.asarray(image), alpha=x*x*(3-2*x)))
        return image
