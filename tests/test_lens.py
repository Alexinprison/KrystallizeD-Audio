"""Test the Eclipse lens at arbitrary seek times on a monochrome scene."""
import unittest

import numpy as np

from krystallized.effects import Effects
from krystallized.lens import Lens


class LensTests(unittest.TestCase):
    def setUp(self):
        self.lens = Lens()
        self.wave = np.sin(np.arange(64) * .36).astype(np.float32)
        self.spectrum = np.linspace(.8, 0, 64, dtype=np.float32)
        self.box = 60, 20, 260, 220
        self.base = np.full((240, 320, 3), 30, np.uint8)

    def render(self, **kwargs):
        rgb = self.base.copy()
        args = dict(box=self.box, t=6.05, wave=self.wave, spectrum=self.spectrum,
                    bass=.85, pulse=.91, fx=Effects(theme="eclipse"))
        self.lens.draw(rgb, **(args | kwargs))
        return rgb

    def test_sound_response_and_reverse_seek(self):
        peak = self.render()
        for key in ("wave", "spectrum", "bass", "pulse", "t"):
            zero = np.zeros(64) if key in ("wave", "spectrum") else 0.
            quiet = self.render(**{key: zero})
            self.assertGreater(np.count_nonzero(quiet != peak), 1000, key)
        self.assertGreater((peak > 220).sum(), (self.render(pulse=0) > 220).sum())
        np.testing.assert_array_equal(peak, self.render())

    def test_refraction_color_and_bloom(self):
        mono = self.render(fx=Effects(dispersion=0))
        np.testing.assert_array_equal(mono[:, :, 0], mono[:, :, 2])
        peak = self.render()
        self.assertGreater(np.count_nonzero(peak[:, :, 0] != peak[:, :, 2]), 1000)
        self.assertGreater(peak.sum(), self.render(fx=Effects(bloom=0)).sum())
        # Rays should carry light into the dark interior from outside it.
        self.base[:, :100] = 220
        self.assertFalse(np.array_equal(peak[90:150, 130:190], self.render()[90:150, 130:190]))

    def test_feather_and_clipped_boxes(self):
        peak = self.render(spectrum=np.ones(64), bass=1., pulse=1., fx=Effects(intensity="high"))
        margin = peak.copy()
        margin[21:219, 61:259] = 30
        np.testing.assert_array_equal(margin, self.base)
        clipped = self.render(box=(-100, -100, 100, 100))
        np.testing.assert_array_equal(clipped[:100, :100], self.render()[120:220, 160:260])
        np.testing.assert_array_equal(clipped[100:], self.base[100:])
        np.testing.assert_array_equal(clipped[:, 100:], self.base[:, 100:])
        np.testing.assert_array_equal(self.render(box=(321, 250, 440, 320)), self.base)
