"""Verify seekable flip timing and the editable landscape templates."""
from dataclasses import replace
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from krystallized.catalog import recipes, make
from krystallized.compositor import Compositor
from krystallized.demo import demo_features
from krystallized.field_art import FieldArt
from krystallized.landscapes import LANDSCAPES
from krystallized.layout import save_layout, load_layout
from krystallized.media import Track
from krystallized.render import Renderer
from krystallized.rhythm import BeatSettings, Segment
from krystallized.tempo_button import TempoButton
from krystallized.tempo_display import detected_sections, flip, reading
from krystallized.templates import builtin


class DisplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.audio = demo_features()[0]
        cls.track = Track("Sky", "Artist", None)
        cls.steps = replace(cls.audio, tempo_map=BeatSettings(mode="manual", offset=100,
                            segments=[Segment(0, 120), Segment(1, 98.5), Segment(2, 108),
                                      Segment(2.15, 126), Segment(3, 126)]))

    def test_offsets_short_and_repeated_sections(self):
        self.assertEqual(reading(self.steps, 1.09).value, 120)
        t = reading(self.steps, 1.26)
        self.assertEqual(t.previous, 120)
        self.assertEqual(t.label(), "98.5 BPM")
        self.assertAlmostEqual(t.progress, .5)
        self.assertAlmostEqual(reading(self.steps, 2.175).progress, .5)
        self.assertEqual(reading(self.steps, 3.13).progress, 1.)
        self.assertEqual(reading(self.steps, 0).previous, 120)

    def test_auto_readout_requires_stable_steps(self):
        times = np.cumsum([0] + [.5]*9 + [.4]*9)
        original = times.copy()
        audio = replace(self.audio, tempo_map=None, beat_times=times, bpm=120)
        self.assertEqual(reading(audio, 4.38).value, 120)
        self.assertEqual(reading(audio, 4.56).value, 150)
        np.testing.assert_array_equal(original, times)
        missing = np.delete(np.arange(24)*.5, 12)
        self.assertEqual(detected_sections(missing, 120), ((0.,), (120,)))

    def test_hinge_and_seek_order(self):
        left = np.ones((40, 36), dtype=np.uint8)*60
        right = np.ones_like(left)*185
        half = flip(left, right, .5)
        self.assertEqual(half[0, 1], 185)
        self.assertEqual(half[-1, 1], 60)
        self.assertLess(half[20, 3], 60)
        item = make("text", "bpm")
        comp = Compositor(self.steps, self.track, (384, 216), 6.)
        def sample(t):
            return comp.render([item], t, int(t*60), 0., 0., None)
        first = sample(1.26)
        self.assertFalse(np.array_equal(first, sample(1.06)))
        self.assertFalse(np.array_equal(first, sample(1.55)))
        np.testing.assert_array_equal(first, sample(1.26))

    def test_transport_button_remains_clickable_mid_flip(self):
        args = ["test", "-platform", "offscreen"] if os.name == "posix" else ["test"]
        app = QApplication.instance() or QApplication(args)
        callback = Mock()
        button = TempoButton(callback)
        button.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        button.show()
        button.show_tempo(self.steps, 1.25)
        app.processEvents()
        self.assertFalse(button.grab().isNull())
        self.assertEqual(button.text(), "98.5 BPM")
        button.click()
        callback.assert_called_once()
        button.close()

    def test_landscapes_and_full_templates(self):
        styles = {"dunes", "horizon", "contours", "prism", "eclipse", "tide"}
        art = FieldArt()
        materials = [e for e in recipes("background") if e.style in styles]
        self.assertEqual(len(materials), 12)
        for layer in materials:
            a = art.draw(layer, (236, 140), 2., 1., .1, .4)
            b = art.draw(layer, (236, 140), 5., 2., .32, .6)
            self.assertGreater(a.std(), 9., layer.name)
            self.assertFalse(np.array_equal(a, b), layer.name)
            np.testing.assert_array_equal(a, art.draw(layer, (236, 140), 2., 1., .1, .4))
        with tempfile.TemporaryDirectory() as d:
            for key in LANDSCAPES:
                scene = builtin(key).defaults
                self.assertTrue(scene.fx.scene_keys)
                path = Path(d) / (key+'.json')
                save_layout(scene, path)
                self.assertEqual(load_layout(path), scene)
                r = Renderer(self.steps, self.track, scene, (384,216))
                frame = r.frame(1.24).tobytes()
                self.assertNotEqual(r.frame(2.84).tobytes(), frame)
                self.assertEqual(r.frame(1.24).tobytes(), frame)
