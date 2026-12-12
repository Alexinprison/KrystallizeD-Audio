"""Render movable theme instruments and regular components in the same stack."""
from __future__ import annotations

import math

import cv2
import numpy as np
from PIL import Image

from .artwork import theme_art
from .compositor import modulate
from .tempo_display import reading
from .stage_type import overture, titles
from .typography import draw_type

_BACK = ("background", "glow", "grid", "particles")
_TEXT = ("title", "artist", "progress")


class NativeStack:
    """A single frame, with the same scene-space and screen-space passes as 3.x."""

    def __init__(self, renderer, palette, t, index, bass, pulse):
        self.r = renderer
        self.t, self.i, self.bass, self.pulse = t, index, bass, pulse
        self.palette = palette
        self.primary, self.accent = palette[2:]
        self.fx = renderer.layout.fx
        self.ring = renderer.layout.mode == "ring"
        self.stage = renderer._stage if self.fx.theme != "legacy" else None
        if self.stage:
            self.cue = self.stage.score.sample(renderer.audio, index, t, bass, pulse,
                                                self.fx, renderer.layout.response)
        self.cover = renderer.track.cover or theme_art(self.fx.theme)
        self.amplitudes = {}
        self.layers = []
        for item in renderer.layout.composition:
            if not item.visible:
                continue
            pose = item.pose(t / renderer.audio.duration)
            layer = modulate(pose, renderer.audio, index, t, pulse, self.fx)
            if layer.opacity <= 0:
                continue
            # Theme instruments already encode their optical response. Extra
            # component modulation adjusts only the contribution of this layer.
            self.amplitudes[layer.uid] = layer.opacity * max(
                0., 1. + (layer.gain-pose.gain) + (layer.glow-pose.glow))
            self.layers.append(layer)

    def _back(self, boxes):
        r = self.r
        if self.stage:
            return self.stage.background.draw(boxes, r.track, self.fx, self.palette, self.cue, self.ring)
        drift = float(r._drift[self.i]) * r.layout.response
        return r.scene.background(boxes, self.palette, r.track, self.fx, self.t, drift, self.bass,
                                  self.pulse, float(r.audio.rms[self.i]), r.audio.chroma[self.i], array=True)

    def _plain(self, layer):
        return not layer.angle and self.amplitudes[layer.uid] == 1.

    def _base(self):
        # The light pass and plate share a low-resolution buffer in the theme.
        # Batch a consecutive, ordered run to preserve its subpixel rounding.
        # A native plate fills the viewport (pan and scale change the crop).
        # Layers moved behind that opaque plate cannot contribute any pixels.
        for j in range(len(self.layers)-1, -1, -1):
            layer = self.layers[j]
            if layer.native == "background" and self._plain(layer):
                del self.layers[:j]
                break
        boxes = {}
        rank = -1
        for layer in self.layers:
            if layer.native not in _BACK or not self._plain(layer):
                break
            index = _BACK.index(layer.native)
            if index <= rank:
                break
            rank = index
            boxes[layer.native] = layer.box(self.r.size)
        del self.layers[:len(boxes)]
        self.plate = {"background": boxes["background"]} if "background" in boxes else {}
        return self._back(boxes)

    def _titles(self, img, boxes):
        r = self.r
        if self.stage:
            aa = r.audio
            bpm = reading(aa, self.t)
            titles(img, boxes, r.track, self.cue, r.duration, self.fx,
                   self.primary, self.accent, self.ring, bpm)
        else:
            draw_type(img, boxes, r.track, self.t, r.duration, self.pulse, self.fx,
                      self.primary, self.accent, r.layout.palette)

    def _paint(self, rgb, layer, caption):
        r, role = self.r, layer.native
        box = layer.box(r.size)
        if caption or role in _TEXT:
            img = Image.fromarray(rgb)
            self._titles(img, {role: box})
            rgb[:] = np.asarray(img)
        elif not role:
            r._mix.paint(rgb, [layer], self.t, self.i, self.bass, self.pulse, self.cover)
        elif role == "background":
            self.plate = {role: box}
            rgb[:] = self._back(self.plate)
        elif role == "glow":
            light = cv2.subtract(self._back({**self.plate, role: box}), self._back(self.plate))
            cv2.add(rgb, light, dst=rgb)
        elif role == "grid":
            if self.stage and self.fx.grid:
                self.stage.background._mesh(rgb, box, self.cue, self.primary, self.fx)
            elif self.fx.grid:
                r.scene._grid(rgb, box, self.accent, self.t, self.fx.amount("grid"),
                              float(r.audio.rms[self.i]), self.pulse)
        elif role == "particles":
            if self.stage and self.fx.particles:
                self.stage.background._particles(rgb, box, self.cue, self.accent, self.fx)
            elif self.fx.particles:
                r.scene._dust(rgb, box, self.primary, self.t, self.fx.amount("particles"),
                              r.audio.chroma[self.i], self.pulse)
        else:
            stretch = not math.isclose(layer.width*1280, layer.height*720)
            if self.stage:
                self.stage.instruments(r, rgb, {role: box}, self.palette, self.cue, self.i, stretch)
            else:
                r._instruments(rgb, {role: box}, self.palette, self.t, self.i, self.bass,
                               self.pulse, stretch)

    def _apply(self, rgb, layer, caption=False):
        if not layer.native or self._plain(layer):
            self._paint(rgb, layer, caption)
            return
        # Rotate the affected pixels only. Rendering on an inverse-rotated
        # destination keeps refracted glass and transparent cover edges intact.
        amount = self.amplitudes[layer.uid]
        if not layer.angle:
            changed = rgb.copy()
            self._paint(changed, layer, caption)
            cv2.addWeighted(rgb, 1.-amount, changed, amount, 0., dst=rgb)
            return
        size = self.r.size
        center = (layer.x*size[0], layer.y*size[1])
        m = cv2.getRotationMatrix2D(center, layer.angle, 1.)
        base = cv2.warpAffine(rgb, m, size, borderMode=cv2.BORDER_REFLECT_101)
        changed = base.copy()
        self._paint(changed, layer, caption)
        delta = cv2.subtract(changed, base, dtype=cv2.CV_16S)
        delta = cv2.warpAffine(delta, cv2.invertAffineTransform(m), size)
        cv2.addWeighted(rgb, 1., delta, amount, 0., dst=rgb, dtype=cv2.CV_8U)

    def _overlay(self, img, layer, caption=False):
        if (caption or layer.native in _TEXT) and self._plain(layer):
            self._titles(img, {layer.native: layer.box(self.r.size)})
            return img
        rgb = np.array(img)
        self._apply(rgb, layer, caption)
        return Image.fromarray(rgb)

    def render(self):
        r = self.r
        rgb = self._base()
        # Captions are normally above the camera. Moving an instrument above
        # them in the editor also moves it into that screen-space pass.
        first = next((j for j,e in enumerate(self.layers) if e.native in _TEXT), len(self.layers))
        covers = []
        for layer in self.layers[:first]:
            self._apply(rgb, layer)
            if layer.native == "cover":
                covers.append(layer)
        img = r.scene.finish(rgb, self.fx, self.t, self.bass, self.pulse, r._envelope)
        last = max((j+1 for j,e in enumerate(self.layers) if e.native in _TEXT), default=first)
        labels = self.layers[first:last]
        end = min(self.fx.opener, r.duration*.25)
        boxes = {e.native: e.box(r.size) for e in labels if e.native in _TEXT}
        intro = self.stage and self.t < end and ("title" in boxes or "artist" in boxes)
        if not intro or self.t > end*.79:
            plate = img.copy() if intro else img
            for layer in labels:
                img = self._overlay(img, layer)
            if self.stage and not self.ring:
                for layer in covers:
                    img = self._overlay(img, layer, caption=True)
        else:
            plate = img
        if intro:
            img = overture(img, boxes, r.track, self.cue, r.duration, self.fx,
                           self.primary, self.accent, plate)
        # Keep the user's topmost logos and notes visible during the opener.
        if last < len(self.layers):
            rgb = np.array(img)
            for layer in self.layers[last:]:
                self._apply(rgb, layer)
            img = Image.fromarray(rgb)
        return img
