"""Time-addressable background, camera and light passes for the RGB scene.

Text is composited after these passes. Every animation samples the project clock,
including shutter samples and grain, so a seek needs no preceding video frames.
"""
from __future__ import annotations

import math
import random
from dataclasses import replace
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageOps

from .artwork import landscape
from .background import VideoFrames, frame_media, framing
from .camera_curve import MAX_ZOOM, camera_amplitude

# The encoder also needs CPU time. Tiny OpenCV filters do poorly with a worker
# per logical processor, particularly on Windows machines with many cores.
cv2.setNumThreads(min(4, cv2.getNumThreads()))

_STARS = np.random.default_rng(8).random((144, 4)).T
_FIELD = (256, 144)
_GRID_X = np.linspace(0, 1, 97)
_GRID_Y = np.linspace(-1, 1, 14)[:, None]


def _smooth(t):
    t = max(0., min(1., t))
    return t * t * (3. - 2. * t)


@lru_cache(maxsize=16)
def _knot(index):
    rng = random.Random(index + 37183)
    return rng.uniform(-1, 1), rng.uniform(-1, 1)


def _noise(t):
    """Seeded two-axis value noise, continuous in value and velocity."""
    i = math.floor(t)
    k = _smooth(t - i)
    x, y = _knot(i)
    u, v = _knot(i + 1)
    return x + (u - x) * k, y + (v - y) * k


def _camera(size, fx, seconds, bass, pulse, audio=None):
    w, h = size
    opening = _smooth(seconds / .12)
    shake = min(1., .28 * bass + .72 * pulse) * fx.amount("shake") * opening
    level = camera_amplitude(audio, fx, seconds)
    if level is None:
        # Standalone Scene callers can supply only an envelope. Metadata-only
        # audio views should wait for measured levels before starting zoom.
        level = min(1., .42 * bass + .58 * pulse) * opening if audio is None else 0.
    # Measured drum hits can start on the very first PCM sample.
    zoom = level * fx.amount("push")
    x, y = _noise(seconds / fx.shake_period)
    return w * .004 * shake * x, h * .005 * shake * y, 1 + MAX_ZOOM * zoom


def _warp(rgb, size, pose):
    dx, dy, zoom = pose
    matrix = np.array([[zoom, 0, dx + .5 * size[0] * (1 - zoom)],
                       [0, zoom, dy + .5 * size[1] * (1 - zoom)]], np.float32)
    # Mirror the few extra edge samples even if push-in is disabled.
    return cv2.warpAffine(rgb, matrix, size, borderMode=cv2.BORDER_REFLECT_101)


def _tint(rgb, angle, flash):
    # Rotate chroma around the neutral RGB axis and mix in ≤ 5% white, in one
    # matrix pass. Unlike an RGB→HSV round trip this leaves neutral grays intact.
    c = math.cos(angle)
    s = math.sin(angle) / math.sqrt(3)
    v = (1 - c) / 3
    a, b, d = (v + c) * (1 - flash), (v - s) * (1 - flash), (v + s) * (1 - flash)
    f = 255 * flash
    return cv2.transform(rgb, np.array([[a, b, d, f], [d, a, b, f], [b, d, a, f]], np.float32))


def _bloom(rgb, size, amount):
    # Two half-size reductions average 4×4 samples, avoiding temporal aliasing
    # of narrow bars. Only bright values feed the coloured Gaussian halo.
    w, h = size
    small = cv2.resize(rgb, (max(1, w // 2), max(1, h // 2)))
    small = cv2.resize(small, (max(1, w // 4), max(1, h // 4)))
    ramp = np.maximum(0, np.arange(256) - 125)
    highlights = cv2.LUT(small, (ramp * (.52 * amount)).astype(np.uint8))
    soft = cv2.GaussianBlur(highlights, (0, 0), max(.8, h / 250))
    cv2.add(rgb, cv2.resize(soft, size), dst=rgb)


def _texture(source, bounds, size, crop):
    """Crop the source to the viewport, then respect background pan and zoom."""
    crop = (frame_media(source, _FIELD, **crop) if crop else
            ImageOps.fit(source, _FIELD, method=Image.Resampling.BILINEAR))
    l, t, r, b = bounds
    sx, sy = _FIELD[0] / size[0], _FIELD[1] / size[1]
    mat = np.array([[(r-l) / size[0], 0, sx * l], [0, (b-t) / size[1], sy * t]], np.float32)
    arr = cv2.warpAffine(np.asarray(crop.convert("RGB")), mat, _FIELD, borderMode=cv2.BORDER_REFLECT_101)
    return cv2.GaussianBlur(arr, (0, 0), 3.6)


def _load_image(path):
    try:
        with Image.open(path) as original:
            original.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
            return ImageOps.exif_transpose(original).convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError(f"背景图片无法读取，请检查文件和路径：{path}") from exc


class Scene:
    """A small cache of static textures and coordinates, independent of length."""

    def __init__(self, size, audio=None):
        self.size = size
        self.audio = audio
        self._x = np.linspace(0, size[0], _FIELD[0], dtype=np.float32)[None, :]
        self._y = np.linspace(0, size[1], _FIELD[1], dtype=np.float32)[:, None]
        self._edge = ((self._x / size[0] - .5)**2 + (self._y / size[1] - .5)**2) * 2
        self._plate_key = self._path = self._source = self._grain = None
        self._image = None
        self.video = VideoFrames(_FIELD)

    def _plate(self, box, palette, track, fx, seconds):
        source = None
        if box and fx.background == "cover":
            source = track.cover or landscape()
        elif box and fx.background == "image":
            if self._path != fx.image:
                self._image = _load_image(fx.image)
                self._path = fx.image
            source = self._image
        elif box and fx.background == "video":
            source = self.video.frame(fx.image, seconds)
        crop = framing(fx) if fx.background in ("image", "video") else {}
        shade = fx.amount("vignette") if box else 0.
        key = (box, palette, shade, tuple(crop.values()))
        if self._plate_key == key and source is self._source:
            return

        base = np.asarray(palette[0], dtype=np.float32)
        field = np.full((*_FIELD[::-1], 3), base, dtype=np.float32)
        if box:
            l, t, r, b = box
            u, v = (self._x - l) / (r-l), (self._y - t) / (b-t)
            light = .78 * np.exp(-8 * (u - .81)**2 - 5 * (v - .08)**2)
            light += .38 * np.exp(-10 * (u - .12)**2 - 4 * (v - .92)**2)
            field += light[..., None] * (np.asarray(palette[1], dtype=np.float32) - base)
            if source is not None:
                # Muted enough to keep white text readable on nearly white art.
                field = field * .63 + .30 * _texture(source, box, self.size, crop)
        self._vignette = 1 - .8 * shade * self._edge
        self._static = field * self._vignette[..., None]
        self._plate_key, self._source = key, source

    def _lights(self, box, colors, fx, seconds, drift, bass, pulse):
        l, t, r, b = box
        u, v = (self._x - l) / (r-l), (self._y - t) / (b-t)
        # Integrate bass over time, rather than multiplying the elapsed time by
        # the instantaneous energy (that would jump whenever a kick arrives).
        angle = math.tau * (seconds + 1.4 * drift) / fx.drift_period
        radius = fx.amount("drift")
        level = fx.amount("lights") * (.40 + .17 * bass + .28 * pulse)
        a = .48 + .31 * radius * math.sin(angle)
        b = .53 + .27 * radius * math.cos(.83 * angle)
        c = 1.04 + .30 * radius * math.cos(1.19 * angle)
        d = .60 + .42 * radius * math.sin(angle - .8)
        # Elliptical pools at different depths, on opposite sides of the image.
        left = np.exp(-14 * (u-a)**2 - 8 * (v-b)**2)
        right = np.exp(-12 * (u-c)**2 - 14 * (v-d)**2)
        tint = np.asarray(colors, np.float32).T * [level, .56 * level]
        return cv2.transform(cv2.merge((left * self._vignette, right * self._vignette)),
                             tint.astype(np.float32))

    def background(self, boxes, palette, track, fx, seconds, drift, bass, pulse, energy, chroma,
                   array=False):
        self._plate(boxes.get("background"), palette, track, fx, seconds)
        arr = self._static
        if "glow" in boxes and fx.amount("lights"):
            arr = arr + self._lights(boxes["glow"], palette[2:], fx, seconds, drift, bass, pulse)
        rgb = cv2.resize(cv2.convertScaleAbs(arr), self.size)
        if "grid" in boxes and fx.amount("grid"):
            self._grid(rgb, boxes["grid"], palette[-1], seconds, fx.amount("grid"), energy, pulse)
        if "particles" in boxes and fx.amount("particles"):
            self._dust(rgb, boxes["particles"], palette[2], seconds, fx.amount("particles"), chroma, pulse)
        return rgb if array else Image.fromarray(rgb)

    @staticmethod
    def _grid(rgb, box, color, seconds, amount, energy, pulse):
        l, t, r, b = box
        x, y = _GRID_X, _GRID_Y
        phase = seconds * .24
        crest = (.12 + pulse * .018) * np.sin(6.2 * x + phase + .78 * y)
        z = .69 - .07 * x + .073 * y + crest + .063 * np.cos(4 * x - .51 * phase)
        # Add a thin mesh in its visible strip only. Fixed-point coordinates
        # retain 1/16 px motion even when rendering a small desktop preview.
        ys = t + (b-t) * z
        top = max(0, int(ys.min()) - 2)
        bottom = min(len(rgb), math.ceil(ys.max()) + 3)
        if bottom <= top:
            return
        dest = rgb[top:bottom]
        mesh = np.zeros_like(dest)
        points = np.empty((*z.shape, 2), np.int32)
        points[..., 0] = np.rint(16 * (l + (r-l) * x))
        points[..., 1] = np.rint(16 * (ys - top))
        alpha = amount * (22 + 9 * energy + 9 * pulse) / 255
        tint = tuple(round(c * alpha) for c in color)
        cross = tuple(round(c * .58) for c in tint)
        ribs = points[:, ::4].transpose(1, 0, 2).copy()
        cv2.polylines(mesh, list(ribs), False, cross, 1, cv2.LINE_AA, 4)
        cv2.polylines(mesh, list(points), False, tint, 1, cv2.LINE_AA, 4)
        cv2.add(dest, mesh, dst=dest)

    @staticmethod
    def _dust(rgb, box, color, seconds, amount, chroma, pulse):
        l, t, r, b = box
        u, v, depth, phase = _STARS
        x = l + (r-l) * ((u + .018 * np.sin(seconds * .21 + v * 16)) % 1)
        y = t + (b-t) * ((v - seconds * (.007 + .015 * depth)) % 1)
        twinkle = .5 + .5 * np.sin(seconds * (depth + .75) + phase * math.tau)
        notes = np.tile(chroma, len(u) // 12)
        alpha = amount * (32 + twinkle * (132 + 34 * pulse + 53 * notes)) / 255
        radius = (r-l) / 1280 * (.41 + depth**3 * (1.25 + .55 * pulse))
        # Pre-blend against the local background colour at each star centre.
        bg = rgb[y.astype(int).clip(0, len(rgb)-1), x.astype(int).clip(0, rgb.shape[1]-1)]
        light = np.full(bg.shape, (255, 246, 255), dtype=np.float32)
        light[::3] = color
        colors = np.rint(bg + (light - bg) * alpha[:, None]).astype(int)
        dots = np.rint(np.column_stack((x, y, radius)) * 16).astype(int)
        for (px, py, rad), tint in zip(dots.tolist(), colors.tolist()):
            cv2.circle(rgb, (px, py), rad, tint, -1, cv2.LINE_AA, 4)

    def _noise_layer(self, rgb, amount, index):
        w, h = self.size
        if self._grain is None:
            rng = np.random.default_rng(124)
            self._grain = rng.normal(128, 4.5, (h + 96, w + 96)).astype(np.uint8)
        x, y = _knot(index)
        x, y = round((x + 1) * 48), round((y + 1) * 48)
        crop = self._grain[y:y+h, x:x+w]
        noise = cv2.cvtColor(crop, cv2.COLOR_GRAY2RGB)
        cv2.addWeighted(rgb, 1., noise, amount, -128 * amount, dst=rgb)

    def camera_push(self, img, fx, seconds):
        """Add just the selected camera to a composition with its own light passes."""
        if not fx.push:
            return img
        camera = replace(fx, shake=0., hue=0., flash=0., bloom=0., grain=0.)
        return self.finish(img, camera, seconds, 0., 0.)

    def finish(self, img, fx, seconds, bass, pulse, envelope=None):
        opening = _smooth(seconds / .12)
        pose = _camera(self.size, fx, seconds, bass, pulse, self.audio)
        angle = .09 * fx.amount("hue") * pulse * opening
        flash = .05 * fx.amount("flash") * pulse * opening
        bloom = fx.amount("bloom") * opening
        grain = fx.amount("grain") * opening
        moving = pose != (0., 0., 1.)
        if not (moving or angle or flash or bloom or grain):
            return Image.fromarray(img) if isinstance(img, np.ndarray) else img
        source = img if isinstance(img, np.ndarray) else np.asarray(img)
        rgb = source
        if moving:
            rgb = _warp(source, self.size, pose)
            if blur := fx.amount("blur"):
                # Shutter samples use the same interpolated musical envelopes
                # as the centre of the frame. No previous RGB frame is kept.
                weight = .28 * blur
                for sign, mix in ((-1, weight / (1 - weight)), (1, weight)):
                    sample = max(0., seconds + .5 * sign * fx.shutter)
                    levels = envelope(sample) if envelope else (bass, pulse)
                    shifted = _camera(self.size, fx, sample, *levels, audio=self.audio)
                    other = _warp(source, self.size, shifted)
                    cv2.addWeighted(rgb, 1 - mix, other, mix, 0, dst=rgb)
        if angle or flash:
            rgb = _tint(rgb, angle, flash)
        elif not rgb.flags.writeable:
            rgb = source.copy()  # np.asarray(PIL.Image) is read-only
        if bloom:
            _bloom(rgb, self.size, bloom)
        if grain:
            self._noise_layer(rgb, grain, int(seconds / fx.grain_period))
        return Image.fromarray(rgb)
