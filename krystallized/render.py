"""Seekable music visualizer. Only audio features and static artwork are cached."""
from __future__ import annotations

import math
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

from .analysis import Analysis
from .rhythm import beat_view
from .artwork import landscape, theme_art
from .concert import Stage
from .layout import Layout
from .media import Track
from .scene import Scene
from .scene_keys import sample_scene
from .typography import clock, draw_type  # clock is also used by the desktop transport

# shadow, highlight, left accent, right accent
_COLORS = {
    "dusk": ((14, 12, 34), (64, 32, 81), (142, 131, 255), (255, 159, 188)),
    "lagoon": ((3, 18, 37), (9, 65, 81), (89, 245, 228), (126, 165, 255)),
    "ember": ((28, 14, 26), (88, 33, 46), (255, 119, 143), (255, 202, 122)),
}
_ANGLES = math.pi * (np.arange(128)+.5) / 64 + math.pi/2
_DIRECTIONS = np.stack([np.cos(_ANGLES), np.sin(_ANGLES)], axis=1)


@lru_cache(maxsize=3)
def _gradient(palette):
    _, _, left, right = _COLORS[palette]
    return [tuple(color) for color in np.linspace(left, right, 64).astype(int).tolist()]


def _impulse_curve(fps, decay):
    attack = min(.045, .35 * decay)
    age = np.arange(math.ceil(decay * fps)) / fps
    phase = np.where(age < attack, 1-age/attack, (age-attack)/(decay-attack))
    return .5 + .5 * np.cos(phase * math.pi)


def _impulses(strength, fps, decay):
    """Smooth attack, then a raised cosine release. Overlapping hits never sum."""
    curve = _impulse_curve(fps, decay)
    envelope = np.zeros_like(strength)
    for offset, level in enumerate(curve[:len(strength)]):
        np.maximum(envelope[offset:], strength[:len(strength)-offset] * float(level),
                   out=envelope[offset:])
    return envelope


def _pulse_at(strength, curve, index):
    """Exactly one sample of _impulses, with implicit zero padding at the end."""
    stop = min(index+1, len(strength))
    start = max(0, index+1-len(curve))
    values = strength[start:stop][::-1]
    first = index+1-stop
    return np.max(values * curve[first:first+len(values)], initial=0.)


def _history(spectrum, index, fps, fx):
    """Compute meter states directly from a bounded slice, even on reverse seeks."""
    recent = spectrum[max(0, index-4):index+1]
    current = np.sqrt(.45 * recent[-1] + .55 * recent.mean(axis=0))
    peaks = tails = None
    if fx.peaks:
        n = math.ceil((fx.hold + .32) * fps)
        past = spectrum[max(0, index-n):index+1][::-1]
        age = np.arange(len(past), dtype=np.float32)[:, None] / fps
        drop = np.maximum(0, age - fx.hold) / .32
        peaks = np.maximum(current, (np.sqrt(past) - drop).max(axis=0))
    if fx.trails:
        past = spectrum[max(0, index-round(fx.trail_time*fps)):index+1][::-1]
        falloff = np.arange(len(past), dtype=np.float32)[:, None] / (fps * fx.trail_time)
        tails = np.maximum(current, (np.sqrt(past) * (1 - .56 * falloff)).max(axis=0))
    return current, peaks, tails


def _scale_box(box, scale):
    l, t, r, b = box
    dx, dy = .5*(r-l)*(scale-1), .5*(b-t)*(scale-1)
    return l-dx, t-dy, r+dx, b+dy


def grade(img, fx):
    """Single RGB matrix pass on the complete picture, including titles."""
    if fx.brightness == fx.contrast == fx.saturation == 1.:
        return img
    # Saturation about Rec. 709 luma, contrast about middle grey, then gain.
    matrix = np.empty((3, 4), np.float32)
    luma = np.array([.2126, .7152, .0722])
    matrix[:, :3] = fx.contrast * (fx.saturation * np.eye(3) + (1-fx.saturation) * luma)
    matrix[:, 3] = 127.5 * (1-fx.contrast)
    matrix *= fx.brightness
    return Image.fromarray(cv2.transform(np.asarray(img), matrix))


def _guides(img):
    draw = ImageDraw.Draw(img, "RGBA")
    w, h = img.size
    pen = max(1, round(h/720))
    for x in np.linspace(.08, .92, 13):
        draw.line((w*x, 0, w*x, h), (206, 248, 255, 56), width=pen)
    for y in (.08, .12, .92, .95):
        draw.line((0, y*h, w, y*h), (255, 208, 105, 185), width=pen)
    draw.rectangle((w*.08, h*.08, w*.92, h*.95), outline=(97, 255, 212, 210), width=pen)
    draw.line((0, h*.5, w, h*.5), (97, 255, 212, 118), width=pen)


class Renderer:
    """Shared rendering path for the editor, PNG snapshots and MP4 exports."""

    def __init__(self, analysis: Analysis, track: Track, layout: Layout,
                 size: tuple[int, int], duration: float | None = None):
        self._original_audio = self.audio = analysis
        self._beat_source = "hybrid"
        self.track = track
        self.layout = layout
        self.size = size
        self.duration = min(duration or analysis.duration, analysis.duration)
        self.scene = Scene(size, analysis)
        self._cover_key = self._decay = self._stage = self._mix = None
        self._drift = np.cumsum(analysis.bass, dtype=np.float64) / analysis.fps

    def close(self):
        """Release movie decoders, including when an export is cancelled."""
        self.scene.video.close()
        if self._mix is not None:
            self._mix.video.close()
        if self._stage is not None:
            self._stage.background.video.close()

    def _cover(self, img, box, seconds, pulse, source=None, stretch=False):
        l, t, r, b = box
        dw = r - l
        dh = b-t if stretch else dw
        # A 300% scale and 200% width must not allocate a 6x full-frame
        # jacket. Rasterize a bounded texture and sample just the visible part.
        shrink = min(1., 3072/max(dw, dh), math.sqrt(4_500_000/(dw*dh)))
        width, height = max(2,round(dw*shrink)), max(2,round(dh*shrink))
        ring = self.layout.mode == "ring"
        source = source or self.track.cover or landscape()
        key = (id(source), width, height, ring, stretch, self.layout.fx.theme)
        if self._cover_key != key:
            art = ImageOps.fit(source, (width, height), method=Image.Resampling.LANCZOS)
            mask = Image.new("L", (width*2, height*2))
            draw = ImageDraw.Draw(mask)
            rect = (0, 0, width*2-1, height*2-1)
            if ring and stretch:
                draw.ellipse(rect, fill=255)
            else:
                draw.rounded_rectangle(rect, width if ring else min(width,height)*(
                    .09 if self.layout.fx.theme=="legacy" else .009), fill=255)
            art.putalpha(mask.resize(art.size, Image.Resampling.LANCZOS))
            self._cover_key = key
            # Interpolate premultiplied colours to keep rotated edges clean.
            self._pixels = np.asarray(art.convert("RGBa"))
        strength = self.layout.fx.amount("cover_motion") * pulse
        art = self._pixels
        if shrink < 1.:
            angle = 1.38 * strength * math.sin(seconds * 10.3 + .7)
            matrix = cv2.getRotationMatrix2D((dw/2, dh/2), angle, 1 + .017 * strength)
            matrix[:, 0] *= dw/width
            matrix[:, 1] *= dh/height
            matrix[:, 2] += (l + .0035*dw*strength*math.cos(seconds*22), t)
            art = cv2.warpAffine(art, matrix, self.size)
            l = t = 0
        elif strength > .001:
            # A small transient twist, never a perpetual spin. Pad the source
            # instead of cropping the rotated rounded corners to the old bounds.
            pad = math.ceil(max(width,height) * .03)
            angle = 1.38 * strength * math.sin(seconds * 10.3 + .7)
            matrix = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1 + .017 * strength)
            matrix[:, 2] += pad
            matrix[0, 2] += .0035 * width * strength * math.cos(seconds * 22)
            art = cv2.warpAffine(self._pixels, matrix, (width+2*pad, height+2*pad))
            l, t = l-pad, t-pad
        x0, y0 = max(0, l), max(0, t)
        x1, y1 = min(self.size[0], l+art.shape[1]), min(self.size[1], t+art.shape[0])
        roi = img[y0:y1, x0:x1]
        tile = art[y0-t:y1-t, x0-l:x1-l]
        rgb = cv2.cvtColor(tile, cv2.COLOR_RGBA2RGB)
        alpha = cv2.extractChannel(tile, 3)
        inverse = cv2.cvtColor(cv2.bitwise_not(alpha), cv2.COLOR_GRAY2RGB)
        cv2.multiply(roi, inverse, dst=roi, scale=1/255)
        cv2.add(roi, rgb, dst=roi)

    def _envelope(self, seconds):
        aa = self.audio
        position = min(len(aa.bass)-1, max(0., seconds * aa.fps))
        left = int(position)
        right = min(left + 1, len(aa.bass)-1)
        def lerp(a, b):
            value = a + (b - a) * (position - left)
            return min(1., float(value) * self.layout.response)
        if self._pulse is None:
            a = _pulse_at(aa.beat_strength, self._curve, left + self._shift)
            b = _pulse_at(aa.beat_strength, self._curve, right + self._shift)
        else:
            a, b = self._pulse[left], self._pulse[right]
        return lerp(aa.bass[left], aa.bass[right]), lerp(a, b)

    def frame(self, seconds: float) -> Image.Image:
        seconds = max(0., min(self.duration, seconds))
        # Each render worker owns its renderer, but they share one base layout.
        # Sampling by song time keeps a partial export in sync with the preview.
        original = self.layout
        self.layout = sample_scene(original, seconds / self.audio.duration)
        try:
            img = grade(self._draw_frame(seconds), self.layout.fx)
        finally:
            self.layout = original
        if original.fx.safe_area_debug:
            _guides(img)
        return img

    def _draw_frame(self, seconds: float) -> Image.Image:
        aa, layout = self.audio, self.layout
        fx = layout.fx
        index = min(len(aa.rms)-1, int(seconds * aa.fps + 1e-6))
        if self._beat_source != fx.beat_source:
            self._beat_source = fx.beat_source
            aa = self.audio = beat_view(self._original_audio, fx.beat_source)
            self.close()
            self._decay = self._stage = self._mix = None
        if "decay" in fx.scene_keys:
            # The release time can change every frame. Sample just its local
            # support (at most 72 bins at 60 Hz), including shutter subframes.
            self._pulse = self._decay = None
            self._shift = round(min(.045, fx.decay*.35) * aa.fps)
            self._curve = _impulse_curve(aa.fps, fx.decay).astype(aa.beat_strength.dtype)
        elif fx.decay != self._decay:
            # The old envelope peaked about 45 ms after each hit. Centre its
            # crest on the transient; avoid an end-of-file delay at the tail.
            shift = round(min(.045,fx.decay*.35)*aa.fps)
            padded = np.pad(aa.beat_strength,(0,shift))
            self._pulse = _impulses(padded,aa.fps,fx.decay)[shift:]
            self._decay = fx.decay
        bass, pulse = self._envelope(seconds)
        if layout.composition is not None:
            from .compositor import Compositor
            if self._mix is None:
                self._mix=Compositor(aa,self.track,self.size,self.audio.duration)
            if any(item.native for item in layout.composition):
                from .native import NativeStack
                if fx.theme != "legacy" and self._stage is None:
                    self._stage = Stage(aa,self.size)
                img=NativeStack(self,_COLORS[layout.palette],seconds,index,bass,pulse).render()
            else:
                img=self._mix.render(layout.composition,seconds,index,bass,pulse,
                                     self.track.cover or theme_art(fx.theme), fx=fx)
                img=self.scene.camera_push(img,fx,seconds)
            return img
        drift = float(self._drift[index]) * layout.response
        boxes = {k: layout.bounds(k, self.size) for k, layer in layout.layers.items() if layer.visible}
        palette = _COLORS[layout.palette]
        if fx.theme != "legacy":
            if self._stage is None:
                self._stage = Stage(aa, self.size)
            return self._stage.frame(self, boxes, palette, seconds, index, bass, pulse)
        img = self.scene.background(boxes, palette, self.track, fx, seconds, drift,
                                    bass, pulse, float(aa.rms[index]), aa.chroma[index], array=True)
        self._instruments(img, boxes, palette, seconds, index, bass, pulse)
        img = self.scene.finish(img, fx, seconds, bass, pulse, self._envelope)
        # Camera, grain and motion blur must never soften or shake the text.
        draw_type(img, boxes, self.track, seconds, self.duration, pulse, fx,
                  palette[2], palette[3], layout.palette)
        return img

    def _instruments(self, img, boxes, palette, seconds, index, bass, pulse, stretch=False):
        fx = self.layout.fx
        if "cover" in boxes:
            self._cover(img, boxes["cover"], seconds, pulse, stretch=stretch)
        scale = 1 + fx.amount("bass_scale") * (.042 * bass + .026 * pulse)
        if "spectrum" in boxes:
            self._spectrum(img, _scale_box(boxes["spectrum"], scale), index, stretch)
        if "wave" in boxes:
            self._wave(img, _scale_box(boxes["wave"], scale), index, scale, palette[-1])

    @staticmethod
    def _region(img, box):
        l, t, r, b = box
        x, y = max(0, math.floor(l)-2), max(0, math.floor(t)-2)
        roi = img[y:math.ceil(b)+2, x:math.ceil(r)+2]
        return roi, (l-x, t-y, r-x, b-y)

    def _wave(self, img, box, index, scale, accent):
        canvas, (l, t, r, b) = self._region(img, box)
        fx = self.layout.fx
        x = np.linspace(l, r, 64)
        width = max(1, round((b-t)*.027))

        def trace(i, opacity):
            data = self.audio.wave[i]
            gain = (b-t) * .46 * scale / max(.38, float(np.max(np.abs(data))))
            y = (t+b)/2 - data*gain
            points = np.rint(np.column_stack((x, y))*16).astype(np.int32)
            layer = canvas.copy()
            cv2.polylines(layer, [points], False, accent, width, cv2.LINE_AA, 4)
            cv2.addWeighted(canvas, 1-opacity, layer, opacity, 0, dst=canvas)

        if trails := fx.amount("trails"):
            for k in (3, 2, 1):
                delay = max(1, round(self.audio.fps * fx.trail_time * k/3))
                if index >= delay:
                    trace(index-delay, trails * (.35 - .078*k))
        trace(index, .55 + min(.37, float(self.audio.centroid[index]) / 10200))

    def _spectrum(self, img, box, index, stretch=False):
        canvas, (l, t, r, b) = self._region(img, box)
        fx = self.layout.fx
        values, peaks, tails = _history(self.audio.spectrum, index, self.audio.fps, fx)
        colors = _gradient(self.layout.palette)
        ring = self.layout.mode == "ring"
        w = r - l
        if ring:
            center = np.array([.5*(l+r), .5*(t+b)])
            extent = (w, b-t) if stretch else w
            pen = max(1, round(.0085 * w))
            colors = colors + colors[::-1]

            def points(data):
                radius = np.concatenate((data, data[::-1]))[:, None]
                return np.rint((center + _DIRECTIONS * extent * (.352 + .117 * radius))*16).astype(int).tolist()

            start = np.rint((center + _DIRECTIONS * extent * .343)*16).astype(int).tolist()
        else:
            step = w / len(values)
            pen = max(1, round(.53 * step))
            x = l + (np.arange(len(values))+.5) * step

            def points(data):
                y = b - pen*.5 - (b-t) * .94 * data
                return np.rint(np.column_stack((x, y))*16).astype(int).tolist()

            start = points(np.zeros_like(values))

        end = points(values)
        # Local AA with 1/16 pixel endpoints. Even at maximum scale, allocate
        # scratch space only for the visible portion of the meter.
        if tails is not None:
            layer = canvas.copy()
            for a, z, color in zip(end, points(tails), colors):
                cv2.line(layer, a, z, color, pen, cv2.LINE_AA, 4)
            alpha = .48 * fx.amount("trails")
            cv2.addWeighted(canvas, 1-alpha, layer, alpha, 0, dst=canvas)
        if peaks is not None:
            layer = canvas.copy()
            color = (222, 246, 255)
            for j, pos in enumerate(points(peaks + (.145 if ring else .04))):
                if peaks[min(j, 127-j)] <= .08:
                    continue
                if ring:
                    cv2.circle(layer, pos, max(8, round(.003*w*16)), color, -1, cv2.LINE_AA, 4)
                else:
                    px, py = pos
                    cv2.line(layer, (px-pen*8, py), (px+pen*8, py), color,
                             max(1, round(pen*.17)), cv2.LINE_AA, 4)
            alpha = .85 * fx.amount("peaks")
            cv2.addWeighted(canvas, 1-alpha, layer, alpha, 0, dst=canvas)
        for a, z, color in zip(start, end, colors):
            cv2.line(canvas, a, z, color, pen, cv2.LINE_AA, 4)
