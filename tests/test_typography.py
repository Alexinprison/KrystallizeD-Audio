"""Check the rendered foreground separately from moving camera and effects."""
from __future__ import annotations

import os
import unittest
from dataclasses import replace
from unittest.mock import patch

from PIL import Image, ImageChops

from krystallized.effects import Effects
from krystallized.layout import preset
from krystallized.media import Track
from krystallized.typography import _animation, _font, clock, draw_type

PRIMARY, ACCENT = (142, 131, 255), (255, 159, 188)


@patch.dict(os.environ, {"KRYSTALLIZED_FONT": ""})
class TypeTests(unittest.TestCase):
    def render(self, fx, layer="title", at=3., pulse=0., title="Afterglow", size=(1280, 720)):
        scene = preset("bars", fx.align)
        img = Image.new("RGB", size)
        draw_type(img, {layer: scene.bounds(layer, size)}, Track(title, "Mountain Radio", None),
                  at, 8., pulse, fx, PRIMARY, ACCENT, "dusk")
        return img

    def test_bundled_faces_and_monospace_digits(self):
        for family, name in (("SpaceGrotesk", "Space Grotesk"), ("Lora", "Lora"),
                             ("NotoSansSC", "Noto Sans SC"), ("NotoSerifSC", "Noto Serif SC"),
                             ("Manrope", "Manrope")):
            face = _font(family, 40, 600)
            self.assertEqual(face.getname()[0], name)
            if family.startswith("Noto"):
                self.assertNotEqual(bytes(face.getmask("山")), bytes(face.getmask("海")))
        mono = _font("IBMPlexMono", 21, None)
        self.assertEqual(mono.getname()[0], "IBM Plex Mono")
        self.assertEqual(mono.getlength("00:00"), mono.getlength("11:11"))
        self.assertEqual(clock(600.8), "10:00")

    def test_fade_rise_outro_and_bounded_scale(self):
        fx = Effects(text_glow=0, text_edge=0)
        self.assertIsNone(self.render(fx, at=0).getbbox())
        self.assertIsNone(self.render(fx, at=8).getbbox())
        early = self.render(fx, at=.22, size=(1920, 1080))
        middle = self.render(fx, size=early.size)
        self.assertLess(early.getextrema()[0][1], middle.getextrema()[0][1])
        self.assertIn(early.getbbox()[1] - middle.getbbox()[1], range(8, 17))
        self.assertLess(self.render(fx, at=7.5).getextrema()[0][1], 128)
        self.assertGreater(_animation(3, 8, 1., fx)[2], 1.03)
        self.assertLessEqual(_animation(3, 8, 3., replace(fx, intensity="high"))[2], 1.05)
        still = replace(fx, intro=0, outro=0, text_scale=0)
        self.assertIsNone(ImageChops.difference(self.render(still, at=0),
                                                self.render(still, at=8, pulse=1)).getbbox())

    def test_independent_text_effects_and_reveal(self):
        fx = Effects()
        baseline = self.render(fx, at=.6, pulse=.85)
        for name in ("text_rise", "text_scale", "text_gradient", "text_edge", "text_glow"):
            with self.subTest(effect=name):
                adjusted = self.render(replace(fx, **{name: 0}), at=.6, pulse=.85)
                self.assertIsNotNone(ImageChops.difference(baseline, adjusted).getbbox())
        shadow = self.render(replace(fx, edge_style="shadow"), at=.6, pulse=.85)
        self.assertIsNotNone(ImageChops.difference(baseline, shadow).getbbox())
        fx = Effects(align="center", font="classic", typewriter=1.5, intro=0)
        partial = self.render(fx, at=.45, title="青山与飞鸟").getbbox()
        whole = self.render(fx, at=2., title="青山与飞鸟").getbbox()
        self.assertEqual(partial[0], whole[0])
        self.assertLess(partial[2], whole[2])
        self.assertEqual(partial, self.render(fx, at=.45, title="青山与飞鸟").getbbox())

    def test_alignment_tracking_and_progress_safe_area(self):
        for align in ("center", "left"):
            fx = Effects(align=align, text_glow=0)
            l, y, r, bottom = self.render(fx).getbbox()
            x0, top, x1, _ = self.render(fx, "artist").getbbox()
            self.assertIn(y, range(58, 87))
            self.assertGreater(top, bottom)
            if align == "center":
                self.assertAlmostEqual((l+r)/2, 640, delta=4)
                self.assertAlmostEqual((x0+x1)/2, 640, delta=4)
            else:
                self.assertAlmostEqual(l, x0, delta=4)
            x2, _, x3, _ = self.render(replace(fx, tracking=0), "artist").getbbox()
            self.assertLess(x3-x2, x1-x0)
        for w, h in ((1280, 720), (1920, 1080)):
            bar = self.render(fx, "progress", size=(w, h))
            rows = [y for y in range(h) if bar.getpixel((w//4, y)) == ACCENT]
            self.assertIn(len(rows), range(2, 5))
            self.assertTrue(all(.92 <= y/h <= .95 for y in rows))
