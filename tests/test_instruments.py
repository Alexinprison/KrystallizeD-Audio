"""Shape, musical and seek invariants for the freely composable instruments."""
from dataclasses import replace
import unittest

import numpy as np

from krystallized.analysis import analyze_pcm
from krystallized.composition import Element, STYLES
from krystallized.instruments import Instruments


class InstrumentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        t = np.arange(24000, dtype=np.float32)/24000
        rng = np.random.default_rng(2703)
        tone = .4*np.sin(2*np.pi*t*(120+440*t))+.23*np.cos(2*np.pi*213*t)
        pcm = (tone+rng.normal(0, .10, len(t)))*(t < .49)
        cls.audio = analyze_pcm(pcm)
        cls.instruments = Instruments(cls.audio)
        cls.parts = [Element(kind, style) for kind in ('wave', 'spectrum') for style in STYLES[kind]]

    def render(self, layer, i=13, size=(360, 132)):
        return self.instruments.draw(layer, size, i, i/60, self.audio.bass[i], self.audio.pulse[i])

    def test_all_styles_are_distinct_seekable_and_music_driven(self):
        frames = set()
        for layer in self.parts:
            with self.subTest(style=layer.style):
                before = self.render(layer)
                frames.add(before.tobytes())
                self.assertEqual(before.shape, (132, 360, 3))
                self.assertEqual(before.dtype, np.uint8)
                self.assertGreater(before.max(), 80)
                # A rotated local layer should not show a hard border.
                self.assertFalse(before[[0, -1]].any() or before[:, [0, -1]].any())
                after = self.render(layer, 57)
                self.assertFalse(np.array_equal(before, after))
                np.testing.assert_array_equal(before, self.render(layer))
        self.assertEqual(len(frames), len(self.parts))

    def test_controls_drive_every_instrument(self):
        for layer in self.parts:
            before = self.render(layer)
            for key, new in (('thickness', .95), ('count', 21), ('smooth', .94), ('glow', 0),
                             ('gain', .19), ('color', '#dd3311'), ('color2', '#aa3410')):
                with self.subTest(style=layer.style, key=key):
                    frame = self.render(replace(layer, **{key: new}))
                    self.assertFalse(np.array_equal(before, frame))
                    if key == 'glow':
                        self.assertLess(frame.sum(), before.sum())
            dark = self.render(replace(layer, color='#000000', color2='#000000'))
            self.assertFalse(dark.any())

    def test_first_last_frame_and_narrow_layers(self):
        for layer in self.parts:
            for i, size, n in ((0, (1, 1), 180), (0, (12, 218), 8), (-1, (222, 6), 8),
                               (59, (13, 13), 180), (0, (219, 104), 180)):
                with self.subTest(style=layer.style, size=size):
                    part = replace(layer, count=n, thickness=1., smooth=1., gain=3.)
                    result = self.render(part, i, size)
                    self.assertEqual(result.shape, (size[1], size[0], 3))

    def test_radial_instruments_leave_an_aperture(self):
        for kind, name in (('spectrum', 'radial'), ('wave', 'orbit')):
            layer = Element(kind, name, gain=3., glow=0.)
            img = self.render(layer, size=(300, 300))
            self.assertFalse(img[118:182, 118:182].any())
            self.assertTrue(img.max() > 190)
