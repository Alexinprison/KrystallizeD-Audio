"""Absolute drum metering, adjustable camera response and editor behavior."""
from dataclasses import replace
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox, QWidget

from krystallized.analysis import analyze_pcm, analyze_stem
from krystallized.camera_curve import drum_amplitude, response
from krystallized.camera_dialog import CameraDialog
from krystallized.catalog import first_mix
from krystallized.drums import prepare_stem, separate
from krystallized.effects import Effects
from krystallized.layout import load_layout, preset, save_layout
from krystallized.manual_drums import write_drums
from krystallized.media import Track, find_ffmpeg
from krystallized.render import Renderer
from krystallized.rhythm import BeatSettings, Segment, timed_analysis
from krystallized.scene import _camera
from krystallized.studio_widgets import setup


def drum_track(level=1., offset=0.):
    samples = np.zeros(48000, np.float32)
    samples[24000:24400] = level
    stem = analyze_pcm(samples)
    # A manual grid still carries full strength beats in otherwise silent gaps.
    settings = BeatSettings("manual", offset, [Segment(0., 120.)], True)
    return timed_analysis(stem, settings, stem)


class CameraCurveTests(unittest.TestCase):
    def test_default_and_custom_transfer_and_json(self):
        db = [-120., -36., -24., -12., 0.]
        np.testing.assert_allclose(response(db, -36., []), [0., 0., .12, .60, 1.])
        scene = preset()
        scene.fx.push_threshold = -24.
        scene.fx.push_curve = [[-30., .3], [-12., .8], [0., .6]]
        np.testing.assert_allclose(response(db, -24., scene.fx.push_curve), [0., 0., 0., .8, .6])
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder)/"推进.json"
            save_layout(scene, dest)
            self.assertEqual(load_layout(dest).fx, scene.fx)
        for pts in (None, False, [[-10., 1.]], [[0., True]], [[-16., .6], [-16., .3], [0., .1]],
                    [[0., .6], [-18., .2]], [[0., 1.1]], [[0., float("nan")]], [[0., .2]]*33):
            with self.assertRaises(ValueError, msg=pts):
                Effects(push_curve=pts).validate()
        for gate in (-61., 0., float("nan"), "loud", True):
            with self.assertRaises(ValueError):
                Effects(push_threshold=gate).validate()

    def test_uses_absolute_levels_and_never_injects_grid_hits(self):
        soft, loud = drum_track(.01), drum_track(1.)
        # The visual RMS on either track peaks at 100%. The camera is metered
        # before that normalization and the quiet track should stay still.
        self.assertEqual(soft.rms.max(), loud.rms.max())
        self.assertAlmostEqual(soft.drum_db.max(), -40., places=4)
        fx = Effects(push=1., shake=0., decay=.3, push_smoothing=0.)
        self.assertEqual(drum_amplitude(soft, fx, 1.), 0.)
        self.assertGreater(drum_amplitude(soft, replace(fx, push_threshold=-55.), 1.), 0.)
        self.assertEqual(drum_amplitude(loud, fx, 1.), 1.)
        self.assertEqual(drum_amplitude(loud, fx, 1.15), 0.)
        self.assertEqual(drum_amplitude(loud, fx, 1.31), 0.)
        self.assertTrue(loud.beat[90])
        self.assertEqual(_camera((640, 360), fx, 1.5, 1., 1., loud)[2], 1.)
        self.assertEqual(_camera((640, 360), fx, 1., 0., 0., loud)[2], 1.035)
        first = replace(loud, drum_db=np.roll(loud.drum_db, -60))
        self.assertEqual(_camera((640, 360), fx, 0., 0., 0., first)[2], 1.035)
        # The full mix's dB curve drives zoom when drums are not selected.
        mix = timed_analysis(analyze_pcm(np.zeros(48000)), BeatSettings(), loud)
        self.assertIsNone(mix.drum_db)
        self.assertEqual(_camera((640, 360), fx, 1.5, 1., 1., mix)[2], 1.)

    def test_fractional_offset_different_lengths_and_repeatable_seek(self):
        hit = drum_track(offset=47.)
        fx = Effects(push=1., push_curve=[[0., .7]], push_smoothing=0.)
        self.assertAlmostEqual(drum_amplitude(hit, fx, 1.047), .7)
        self.assertEqual(drum_amplitude(hit, fx, 1.), 0.)
        for n in (31000, 96000):
            raw = analyze_pcm(np.zeros(n))
            adjusted = timed_analysis(raw, BeatSettings(drums=True), hit)
            self.assertEqual(len(adjusted.drum_db), len(raw.rms))
            self.assertEqual(len(adjusted.rms_db), len(raw.rms))
            self.assertLess(adjusted.drum_db[-1], -100.)
        track = Track("Track", "Artist", None)
        for layers in (None, first_mix()):
            layout = preset()
            layout.composition = layers
            layout.fx = replace(fx, blur=.8)
            renderer = Renderer(hit, track, layout, (480, 270))
            source = renderer.frame(1.047).tobytes()
            silent = renderer.frame(1.6).tobytes()
            self.assertEqual(source, renderer.frame(1.047).tobytes())
            layout.fx.push = 0.
            self.assertNotEqual(source, renderer.frame(1.047).tobytes())
            self.assertEqual(silent, renderer.frame(1.6).tobytes())

    def test_aligned_stereo_and_generated_stems(self):
        try:
            ffmpeg = find_ffmpeg()
        except FileNotFoundError:
            self.skipTest("FFmpeg is required for drum stem processing")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"反相.wav"
            aligned = Path(folder)/"鼓组.wav"
            with wave.open(str(path), "wb") as out:
                out.setparams((2, 2, 44100, 0, "NONE", ""))
                pcm = np.zeros((2*44100, 2), "<i2")
                pcm[44100:44100+735] = (16384, -16384)
                out.writeframes(pcm.tobytes())
            prepare_stem(path, aligned, ffmpeg, 2.5, 100.)
            progress = []
            stem = analyze_stem(aligned, ffmpeg, progress.append)
            self.assertEqual(progress, sorted(progress))
            self.assertEqual(progress[-1], 1.)
            self.assertAlmostEqual(stem.rms_db[66], -6.0206, delta=.002)
            self.assertLess(stem.rms_db[60], -100.)
            settings = BeatSettings(drums=True, drum_offset=100.)
            aa = timed_analysis(stem, settings, stem)
            self.assertGreater(drum_amplitude(aa, Effects(push_smoothing=0.), 1.1), .85)
            self.assertEqual(drum_amplitude(aa, Effects(), 1.), 0.)
            hits = [(.3, "kick", .05), (1.1, "kick", 1.)]
            write_drums(hits, 2.5, path)
            settings = BeatSettings(drums=True, hits=hits)
            prepare_stem(path, aligned, ffmpeg, 2.5)
            stem = analyze_stem(aligned, ffmpeg)
            aa = timed_analysis(stem, settings, stem)
            fx = Effects(push_threshold=-20.)
            self.assertEqual(drum_amplitude(aa, fx, .3), 0.)
            self.assertGreater(drum_amplitude(aa, fx, 1.1), .1)
            separate(path, aligned, ffmpeg, method="fast")
            stem = analyze_stem(aligned, ffmpeg)
            self.assertGreater(stem.rms_db.max(), -36.)


class CameraDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        args = ["test", "-platform", "offscreen"] if os.name == "posix" else ["test"]
        cls.app = QApplication.instance() or QApplication(args)
        setup(cls.app)

    def test_live_meter_scrub_and_audition_independent_stem(self):
        host = QWidget()
        host.song = SimpleNamespace(path=Path("song.wav"), ffmpeg="ffmpeg")
        host.drum_path = Path("stem.wav")
        self.addCleanup(host.deleteLater)
        mix = analyze_pcm(np.zeros(48000))
        audio = timed_analysis(mix, BeatSettings(), drum_track())
        d = CameraDialog(host, Effects(), audio, 1.)
        d.smoothing.setValue(0.)
        self.assertIn("原曲", d.readout.text())
        self.assertLess(d.current, -60.)
        with patch.object(d.player, "play") as play, patch.object(d.player, "stop") as stop:
            d.play.click()
            play.assert_called_with(host.song.path, 1., "ffmpeg")
            d.monitor.setCurrentIndex(1)
            d.monitor.activated.emit(1)
            play.assert_called_with(host.drum_path, 1., "ffmpeg")
            self.assertAlmostEqual(d.current, 0.)
            self.assertIn("独立鼓轨", d.readout.text())
            self.assertIn("100.0%", d.readout.text())
            self.assertAlmostEqual(d.graph.histogram[-1], 1.)
            d.smoothing.setValue(100.)
            self.assertNotIn("100.0%", d.readout.text())
            d._scrub_start()
            d.seek.setValue(500)
            self.assertFalse(d.timer.isActive())
            self.assertLess(d.current, -60.)
            d._scrub_end()
            play.assert_called_with(host.drum_path, .5, "ffmpeg")
            with patch("krystallized.camera_dialog.monotonic", return_value=d.start_time+1.):
                d._tick()
            self.assertEqual(d.seek.value(), 1000)
            self.assertAlmostEqual(d.current, 0.)
            d.mode.buttons["onset"].click()
            self.assertFalse(d.independent)
            play.assert_called_with(host.song.path, 1., "ffmpeg")
            d.reject()
            self.assertFalse(d.timer.isActive())
            stop.assert_called()

    def test_drag_insert_delete_presets_and_discard(self):
        fx = Effects()
        d = CameraDialog(None, fx, drum_track(.5), 1.)
        self.addCleanup(d.deleteLater)
        d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        d.show()
        self.app.processEvents()
        self.assertGreater(d.amount.lineEdit().width(), 60)
        self.assertGreater(d.threshold.lineEdit().width(), 60)
        graph = d.graph
        click = Qt.MouseButton.LeftButton
        def pos(db, amp):
            return graph.pos(db, amp).toPoint()
        QTest.mouseClick(graph, click, pos=pos(-30., .6))
        self.assertEqual(d.preset.currentData(), "custom")
        self.assertEqual(len(d.values["push_curve"]), 6)
        QTest.mousePress(graph, click, pos=pos(-30., .6))
        QTest.mouseMove(graph, pos(-27., .4))
        QTest.mouseRelease(graph, click, pos=pos(-27., .4))
        self.assertAlmostEqual(d.points[0][0], -27., delta=.2)
        self.assertAlmostEqual(d.points[0][1], .4, delta=.02)
        QTest.mouseClick(graph, Qt.MouseButton.RightButton, pos=pos(-27., .4))
        self.assertEqual(len(d.points), 5)
        d.choose("strong")
        self.assertEqual(d.threshold.value(), -18.)
        d.choose("linear")
        d.threshold.setValue(-20.)
        d.amount.setValue(50.)
        self.assertEqual(replace(fx, **d.values),
                         Effects(push=.5, push_curve=[[0., 1.]], push_threshold=-20.))
        d.reset()
        self.assertEqual(replace(fx, **d.values), fx)
        d.choose("custom")
        d.accept()
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        replace(fx, **d.values).validate()
        self.assertEqual(fx, Effects())

    def test_midi_import_preview_and_switching_without_drums(self):
        fx = Effects(decay=.26)
        d = CameraDialog(None, fx, analyze_pcm(np.zeros(24000*8)), 1.5)
        self.addCleanup(d.deleteLater)
        d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        d.show()
        self.app.processEvents()
        d.mode.buttons["trigger"].click()
        self.assertFalse(d.confirm.isEnabled())
        d.accept()
        self.assertNotEqual(d.result(), QDialog.DialogCode.Accepted)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "弹跳.midi"
            path.write_bytes(bytes.fromhex(
                "4d546864 00000006 0000 0001 0060 4d54726b 0000000c "
                "00 90 24 40 60 90 26 55 00 ff 2f 00"))
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
                d.pick_midi.click()
            self.assertTrue(d.confirm.isEnabled())
            self.assertEqual(d.values["midi_notes"], (0., .5))
            self.assertEqual(d.values["midi_name"], path.name)
            path.write_bytes(b"broken")
            with patch.object(QMessageBox, "warning") as warning:
                d.load_midi(path)
                warning.assert_called_once()
        # A failed replacement leaves the previous parsed notes intact.
        d.amount.setValue(80)
        d.attack.setValue(64)
        d.sustain.setValue(90)
        self.assertTrue(d.follow.isChecked())
        self.assertEqual(d.decay.value(), 260)
        d.decay.setValue(155)
        self.assertFalse(d.follow.isChecked())
        d.offset.setValue(-73)
        self.app.processEvents()
        self.assertIn("2 个触发点", d.summary.text())
        self.assertIn("2.80%", d.peak.text())
        self.assertLess(d.minimumSizeHint().height(), 640)
        graph = d.trigger_graph
        before = graph.grab().toImage()
        QTest.mouseClick(graph, Qt.MouseButton.LeftButton, pos=graph.strip().center().toPoint())
        self.assertAlmostEqual(d.position, 4., delta=.02)
        self.assertNotEqual(graph.grab().toImage(), before)
        d.mode.buttons["audio"].click()
        self.assertEqual(d.values["camera_mode"], "audio")
        self.assertEqual(d.values["push_decay"], .155)
        d.mode.buttons["trigger"].click()
        expected = replace(fx, camera_mode="trigger", midi_name="弹跳.midi", midi_notes=(0., .5),
                           push=.8, push_attack=.064, push_sustain=.09, push_decay=.155, midi_offset=-.073)
        self.assertEqual(replace(fx, **d.values), expected)
        d.confirm.click()
        self.assertEqual(d.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(fx, Effects(decay=.26))

    def test_clear_and_restore_trigger_settings(self):
        fx = Effects(camera_mode="trigger", midi_notes=(2.,), midi_name="cue.mid",
                     push_decay=.6, midi_offset=.025)
        d = CameraDialog(None, fx)
        self.addCleanup(d.deleteLater)
        self.assertTrue(d.mode.buttons["trigger"].isChecked())
        self.assertFalse(d.follow.isChecked())
        d.follow.click()
        self.assertIsNone(d.values["push_decay"])
        self.assertEqual(d.decay.value(), 340.)
        d.remove_midi.click()
        self.assertFalse(d.confirm.isEnabled())
        self.assertEqual(d.values["midi_notes"], ())
        self.assertEqual(d.values["midi_offset"], 0.)
        d.mode.buttons["audio"].click()
        self.assertTrue(d.confirm.isEnabled())
        d.reset()
        self.assertEqual(replace(fx, **d.values), fx)
        self.assertTrue(d.confirm.isEnabled())
