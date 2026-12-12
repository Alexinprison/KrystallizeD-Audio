"""Reproducibility and pixel-level checks for the background and lens passes."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from krystallized.effects import Effects
from krystallized.layout import preset
from krystallized.media import Track
from krystallized.scene import Scene, _camera

COLORS = ((14, 12, 34), (64, 32, 81), (142, 131, 255), (255, 159, 188))
SIZE = (640, 360)
CLEAN = Effects(shake=0, push=0, flash=0, hue=0, bloom=0)


class SceneTests(unittest.TestCase):
    def setUp(self):
        self.scene = Scene(SIZE)
        self.track = Track("Track", "Artist", None)
        layout = preset()
        self.boxes = {k: layout.bounds(k, SIZE) for k in ("background", "glow")}

    def bg(self, fx, t=1., drift=0., bass=0., pulse=0.):
        return self.scene.background(self.boxes, COLORS, self.track, fx,
                                     t, drift, bass, pulse, .4, [.5]*12)

    def test_drift_at_silence_and_bass_integration(self):
        fx = Effects()
        base = self.bg(fx)
        self.assertNotEqual(base.tobytes(), self.bg(fx, t=2.).tobytes())
        self.assertNotEqual(base.tobytes(), self.bg(fx, drift=1.).tobytes())
        frozen = replace(fx, drift=0)
        self.assertEqual(self.bg(frozen).tobytes(), self.bg(frozen, t=6., drift=2.).tobytes())
        for kwargs in ({"bass": 1}, {"pulse": 1}):
            self.assertGreater(np.asarray(self.bg(fx, **kwargs)).mean(), np.asarray(base).mean())
        fx.lights = 0
        self.assertEqual(self.bg(fx).tobytes(), self.bg(fx, t=4, bass=1, pulse=1).tobytes())
        edge = sum(self.bg(fx).getpixel((0, 0)))
        fx.vignette = 0
        self.assertGreater(sum(self.bg(fx).getpixel((0, 0))), edge)

    def test_image_and_cover_sources_are_framed_and_muted(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "夜色 全景.png"
            self.track.cover = Image.new("RGB", (45, 1024), "red")
            self.track.cover.save(path)
            fx = Effects(background="image", image=str(path), lights=0)
            external = self.bg(fx)
            self.assertEqual(external.size, SIZE)
            self.assertEqual(external.tobytes(), self.bg(replace(fx, background="cover")).tobytes())
            r, g, b = external.getpixel((320, 180))
            self.assertTrue(max(g, b) < r < 150)
            self.track.cover = Image.new("RGB", (19, 19), "blue")
            self.assertNotEqual(external.tobytes(), self.bg(replace(fx, background="cover")).tobytes())
            with self.assertRaisesRegex(ValueError, "背景图片"):
                self.bg(replace(fx, image=str(path.with_suffix(".missing"))))

    def test_smooth_bounded_motion_and_no_black_edges(self):
        fx = replace(CLEAN, shake=1, push=1)
        self.assertEqual(_camera(SIZE, fx, 1., 0, 0), (0., 0., 1.))
        for bass, pulse in ((1, 0), (0, 1), (1, 1)):
            x, y, zoom = _camera(SIZE, fx, 1., bass, pulse)
            self.assertLessEqual(abs(x), SIZE[0] * .004)
            self.assertLessEqual(abs(y), SIZE[1] * .005)
            self.assertTrue(1 < zoom <= 1.035)
        # At each random knot both one-sided slopes must approach zero.
        uniform = Image.new("RGB", SIZE, "#99deca")
        for i in range(1, 9):
            t = i * fx.shake_period
            before = np.array(_camera(SIZE, fx, t - 1e-5, 1., 1.))
            after = np.array(_camera(SIZE, fx, t + 1e-5, 1., 1.))
            self.assertLess(np.max(np.abs(after - before)), 1e-6)
            shifted = self.scene.finish(uniform, replace(fx, push=0), t, 1, 1)
            self.assertEqual(shifted.tobytes(), uniform.tobytes())

    def test_bloom_threshold_tint_and_flash_cap(self):
        mid = Image.new("RGB", SIZE, (100, 100, 100))
        finish = self.scene.finish
        self.assertEqual(finish(mid, CLEAN, 1, 1, 1).tobytes(), mid.tobytes())
        bloom = replace(CLEAN, bloom=1)
        self.assertEqual(finish(mid, bloom, 1, 1, 1).tobytes(), mid.tobytes())
        dark = Image.new("RGB", SIZE)
        ImageDraw.Draw(dark).rectangle((256, 128, 383, 255), fill="white")
        lit = finish(dark, bloom, 1, 0, 0)
        self.assertGreater(lit.getpixel((254, 172))[0], 0)
        self.assertEqual(lit.getpixel((40, 172)), (0, 0, 0))
        flash = finish(dark, replace(CLEAN, flash=1), 1, 0, 1)
        self.assertTrue(0 < flash.getpixel((0, 0))[0] <= 13)
        hue = replace(CLEAN, hue=1)
        self.assertEqual(finish(mid, hue, 1, 1, 1).tobytes(), mid.tobytes())
        red = Image.new("RGB", SIZE, "red")
        self.assertNotEqual(finish(red, hue, 1, 1, 1).tobytes(), red.tobytes())

    def test_grain_interval_blur_shutter_and_seek(self):
        mid = Image.new("RGB", SIZE, "#777777")
        finish = self.scene.finish
        grain = replace(CLEAN, grain=.75, grain_period=.1)
        sample = finish(mid, grain, .91, 0, 0)
        self.assertEqual(sample.tobytes(), finish(mid, grain, .99, 0, 0).tobytes())
        self.assertNotEqual(sample.tobytes(), finish(mid, grain, 1.04, 0, 0).tobytes())
        self.assertTrue(1 < np.asarray(sample).std() < 5)
        draw = ImageDraw.Draw(mid)
        for i in range(0, SIZE[0], 7):
            draw.line((i, 0, i, SIZE[1]), fill="white")
        fx = replace(CLEAN, shake=1., blur=1., shutter=.08)
        frame = finish(mid, fx, .55, 1, 1)
        self.assertNotEqual(frame.tobytes(), finish(mid, replace(fx, blur=0), .55, 1, 1).tobytes())
        self.assertNotEqual(frame.tobytes(), finish(mid, replace(fx, shutter=.01), .55, 1, 1).tobytes())
        finish(mid, fx, 181., .1, .8)
        self.assertEqual(frame.tobytes(), finish(mid, fx, .55, 1, 1).tobytes())

    def test_motion_blur_uses_both_envelope_samples_for_push_in(self):
        fx = replace(CLEAN, push=1, blur=1, shutter=.08)
        stripes = Image.new("RGB", SIZE, "black")
        draw = ImageDraw.Draw(stripes)
        for x in range(0, SIZE[0], 12):
            draw.line((x, 0, x, SIZE[1]), fill="white", width=3)
        sampled = []

        def levels(t):
            sampled.append(t)
            return .5, .5 + 10 * (t - 1)

        static = self.scene.finish(stripes, replace(fx, blur=0), 1, .5, .5)
        blurred = self.scene.finish(stripes, fx, 1, .5, .5, levels)
        self.assertEqual(sampled, [.96, 1.04])
        self.assertNotEqual(static.tobytes(), blurred.tobytes())
        self.assertLess(np.asarray(blurred).std(), np.asarray(static).std())
