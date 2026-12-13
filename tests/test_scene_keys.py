"""Scene animation must survive edits, template reloads and out-of-order rendering."""
from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from krystallized.__main__ import _parser, _run
from krystallized.camera_dialog import CameraDialog
from krystallized.catalog import first_mix, separate
from krystallized.effects import SCENE_RANGES, Effects
from krystallized.layout import load_layout, save_layout, theme_preset
from krystallized.media import Track
from krystallized.medley import Medley
from krystallized.analysis import empty_analysis as _empty
from krystallized.project import Project
from krystallized.render import Renderer
from krystallized.scene_keys import record, sample, sample_scene
from krystallized.studio import Studio


class SceneKeyTests(unittest.TestCase):
    def test_independent_tracks_and_frame_tolerance(self):
        scene = theme_preset()
        self.assertIs(sample_scene(scene, .5), scene)
        for t, value in ((6, .9), (2, 0), (6.002, 1)):
            record(scene, "brightness", value, t, 8)
        record(scene, "response", 1.5, 4, 8)
        points = scene.fx.scene_keys["brightness"]
        self.assertEqual(points, [[.25, 0], [.75, 1]])
        self.assertEqual(sample(points, .1), 0)
        self.assertEqual(sample(points, .375), .15625)
        self.assertEqual(sample(points, .99), 1)
        middle = sample_scene(scene, .5)
        self.assertEqual((middle.fx.brightness, middle.response), (.5, 1.5))
        self.assertEqual((scene.fx.brightness, scene.response), (1., 1.))

    def test_template_roundtrip_and_bad_tracks(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scene.json"
            scene = theme_preset()
            scene.composition = separate(scene)
            scene.composition[0].record(.2, scene.composition[0])
            scene.fx.scene_keys = {k: [[0, lo], [1, hi]] for k, (_, lo, hi) in SCENE_RANGES.items()}
            save_layout(scene, path)
            self.assertEqual(load_layout(path), scene)
            raw = json.loads(path.read_text(encoding="utf-8"))
            del raw["fx"]["scene_keys"]
            path.write_text(json.dumps(raw), encoding="utf-8")
            self.assertFalse(load_layout(path).fx.scene_keys)
            for points in ([], [[True, 0]], [[0, "1"]], [[.1, 0], [.1, 1]], [[1, 0], [0, 1]],
                           [[-1, 1]], [[.2, 3]], [[.2, float("nan")]], [[.5]], "invalid"):
                raw["fx"]["scene_keys"] = {"brightness": points}
                path.write_text(json.dumps(raw), encoding="utf-8")
                with self.subTest(points=points), self.assertRaisesRegex(ValueError, "关键帧"):
                    load_layout(path)
            with self.assertRaisesRegex(ValueError, "关键帧"):
                Effects(scene_keys={"theme": [[0, 1]]}).validate()

    def test_seek_and_render_across_layouts(self):
        track, audio, size = Track("Scene", "Editor", None), _empty(8), (320, 180)
        scene = theme_preset()
        scene.fx.scene_keys = {"brightness": [[.25, 0], [.75, 1]], "saturation": [[.5, 0]],
                               "vignette": [[.5, .9]]}
        for layers in (None, separate(scene), first_mix()):
            layout = replace(scene, composition=layers)
            view = Renderer(audio, track, layout, size)
            reference = replace(layout, fx=replace(scene.fx, brightness=.5,
                                                    saturation=0, vignette=.9, scene_keys={}))
            expected = Renderer(audio, track, reference, size).frame(4).tobytes()
            self.assertEqual(view.frame(4).tobytes(), expected)
            self.assertIsNone(view.frame(2).getbbox())
            self.assertIsNotNone(view.frame(6).getbbox())
            self.assertEqual(view.frame(4).tobytes(), expected)
            self.assertIs(view.layout, layout)
        medley = Medley(audio, track, size, camera=scene.fx)
        self.assertIsNone(medley.frame(2).getbbox())
        self.assertIsNotNone(medley.frame(6).getbbox())

    def test_animated_decay_matches_cached_envelope_without_scanning_song(self):
        audio = _empty(30)
        audio.onset = np.random.default_rng(28).random(len(audio.rms), dtype=np.float32)
        layout = theme_preset()
        layout.composition = []
        layout.fx.scene_keys = {"decay": [[0., .08], [1., 1.2]]}
        args = (audio, Track("Test", "", None))
        animated = Renderer(*args, layout, (160, 90))
        for t in (0, .034, 29.994, 3.323, 26.1, 2.14, 30):
            with patch("krystallized.response.BeatProgram._motion_view", side_effect=AssertionError("full scan")):
                animated.frame(t)
            for offset in (-.04, 0, .04):
                at = t+offset
                static = sample_scene(layout, at/audio.duration)
                static.fx.scene_keys = {}
                comparison = Renderer(*args, static, (160, 90))
                self.assertEqual(animated._envelope(at), comparison._envelope(at))

    def test_cli_excerpt_keeps_song_time_and_explicit_override(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            scene = theme_preset()
            scene.composition = first_mix()
            scene.fx.scene_keys = {"brightness": [[0, 0], [1, 1]], "saturation": [[0, 0]]}
            save_layout(scene, root/"keys.json")
            song = Project(root/"song.wav", Track("Test", "", None), _empty(8), "ffmpeg")
            args = _parser().parse_args(["export", str(song.path), str(root/"clip.mp4"),
                                         "--template", str(root/"keys.json"), "--profile", "draft",
                                         "--saturation", "1", "--seconds", "3"])
            with patch.object(Project, "open", return_value=song) as opened, \
                    patch("krystallized.__main__._timing"), patch("krystallized.project.export_video") as mux:
                _run(args)
            self.assertIsNone(opened.call_args.args[1])
            self.assertEqual(mux.call_args.args[3], 3)
            rendered = mux.call_args.args[6](2.)
            scene.fx.scene_keys.clear()
            scene.fx.brightness = .15625  # 2/8 of the song, eased.
            expected = Renderer(song.analysis, song.track, scene, rendered.size).frame(2.)
            self.assertEqual(rendered.tobytes(), expected.tobytes())


class SceneKeyEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        args = ["test", "-platform", "offscreen"] if os.name == "posix" else ["test"]
        cls.app = QApplication.instance() or QApplication(args)

    def setUp(self):
        self.studio = Studio()
        self.studio.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.studio.resize(1150, 750)
        self.studio.show()
        self.studio.inspector_tabs.buttons[True].click()
        self.app.processEvents()

    def tearDown(self):
        self.studio.close()
        self.studio.deleteLater()
        self.app.processEvents()

    def test_free_scene_record_edit_navigate_and_undo(self):
        s = self.studio
        panel = s.scene_inspector
        self.assertTrue(panel.isVisible())
        self.assertTrue(panel.tabs.buttons[1].isHidden())
        brightness = panel.controls["brightness"]
        s.jump(0)
        brightness.diamond.click()
        self.assertEqual(panel.points, [[0., 1.]])
        s.jump(8)
        brightness.slider.setValue(30)
        brightness.slider.setValue(20)
        self.assertEqual(len(panel.points), 2)
        s.jump(4)
        self.assertEqual(brightness.slider.value(), 60)
        panel.frame_buttons["next"].click()
        self.assertAlmostEqual(s.position, 8)
        self.assertEqual(brightness.slider.value(), 20)
        panel.frame_buttons["prev"].click()
        self.assertEqual(s.position, 0)
        x, t = panel.frames.marks()[1]
        QTest.mouseClick(panel.frames, Qt.MouseButton.LeftButton, pos=QPoint(round(x), 16))
        self.assertEqual(s.position, t)
        panel.frame_buttons["delete"].click()
        self.assertEqual(len(panel.points), 1)
        s.undo()
        self.assertEqual(len(panel.points), 2)
        s.redo()
        self.assertEqual(len(panel.points), 1)
        s.undo()
        s.jump(4)
        panel.frame_buttons["clear"].click()
        self.assertFalse(s.scene.fx.scene_keys)
        self.assertAlmostEqual(s.scene.fx.brightness, .6)

    def test_native_and_layer_shortcut_targets_are_independent(self):
        s = self.studio
        s.set_theme("eclipse")
        panel = s.scene_inspector
        panel.select(1)
        self.assertTrue(panel.tabs.buttons[1].isVisible())
        s.jump(2.)
        panel.controls["grain"].slider.setValue(31)
        s.free_shortcut("save")
        self.assertEqual(panel.active_key, "grain")
        self.assertEqual(panel.points, [[2./s.duration, .31]])
        self.assertFalse(s.element().keys)
        s.jump(4.)
        panel.controls["grain"].slider.setValue(0)
        s.show_scene(False)
        s.free_shortcut("save")
        self.assertEqual(len(s.element().keys), 1)
        self.assertEqual(len(s.output_scene().fx.scene_keys["grain"]), 2)
        s.set_theme("mix")
        s.show_scene()
        self.assertEqual(panel.pages.currentIndex(), 0)
        self.assertFalse(panel.points)

    def test_camera_edits_only_the_current_push_key(self):
        s = self.studio
        s.scene.fx.scene_keys = {"push": [[0., .2], [1., .6]]}
        s.jump(.5*s.duration)
        def adjust(dialog):
            self.assertAlmostEqual(dialog.amount.value(), 40.)
            dialog.amount.setValue(72.)
            return 1
        with patch.object(CameraDialog, "exec", adjust):
            s.edit_camera()
        self.assertEqual(s.scene.fx.scene_keys["push"], [[0., .2], [.5, .72], [1., .6]])
        s.undo()
        self.assertEqual(len(s.scene.fx.scene_keys["push"]), 2)
        s.jump(.31*s.duration)
        with patch.object(CameraDialog, "exec", return_value=1):
            s.edit_camera()
        self.assertEqual(len(s.scene.fx.scene_keys["push"]), 2)
