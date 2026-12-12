"""Exercise the same Qt widgets, signals and worker threads as the desktop EXE."""
from __future__ import annotations

import os
from pathlib import Path
import tempfile
import time
import unittest
import wave
from unittest.mock import patch

from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from krystallized.demo import MUSIC, DRUMS, write_demo
from krystallized.drums import DRUM_MODEL_ENV
from krystallized.effects import RANGES, THEMES
from krystallized.templates import builtin
from krystallized.layout import load_layout
from krystallized.studio import ExportDialog, Studio


LEFT = Qt.MouseButton.LeftButton
SHIFT = Qt.KeyboardModifier.ShiftModifier


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        options = ["test", "-platform", "offscreen"] if os.name == "posix" else ["test"]
        cls.app = QApplication.instance() or QApplication(options)
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.folder = Path(folder.name)

    def setUp(self):
        self.s = Studio(creative=False)
        self.s.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.s.resize(1280, 740)
        self.s.show()
        warning = patch.object(QMessageBox, "warning")
        self.warning = warning.start()
        self.addCleanup(warning.stop)
        self.app.processEvents()

    def wait_for(self, condition):
        until = time.monotonic() + 30
        while time.monotonic() < until:
            self.app.processEvents()
            if condition():
                return
            time.sleep(.01)
        self.fail(f"Qt worker timed out. {self.s.msg.text()}")

    def tearDown(self):
        if self.s.busy:
            self.s.cancel()
            self.wait_for(lambda: not self.s.busy)
        self.s.close()
        self.s.deleteLater()
        self.app.processEvents()
        self.warning.assert_not_called()

    def test_paired_music_and_drum_monitor(self):
        s = self.s
        self.assertEqual(s.song.path, MUSIC)
        self.assertEqual((s.song.track.title, s.song.track.artist), ("ToiletCard", "Mameyudoufu"))
        self.assertIsNotNone(s.song.track.cover)
        self.assertAlmostEqual(s.duration, 28.32, places=3)
        self.assertEqual(s.song.analysis.bpm, 150.)
        self.assertAlmostEqual(s.song.analysis.beat_times[0], .027)
        self.assertTrue(s.beats.drums)
        self.assertEqual(s.drum_source, DRUMS)
        self.assertEqual(s.beats.drum_offset, -1.)
        self.assertIs(s.song.analysis.drum_db, s.drum_analysis.rms_db)
        self.assertIsNot(s.song.analysis.drum_db, s.raw_analysis.rms_db)
        self.assertGreater(s.song.analysis.drum_db.max(), s.scene.fx.push_threshold)
        aligned = s.drum_path
        with wave.open(str(aligned), "rb") as stream:
            self.assertEqual(stream.getnchannels(), 2)
            self.assertAlmostEqual(stream.getnframes()/stream.getframerate(), s.duration)
        with patch.object(s.player, "play") as play:
            s.toggle()
            play.assert_called_once_with(MUSIC, 0., s.song.ffmpeg)
            s.listen_to(True)
            play.assert_called_with(aligned, 0., s.song.ffmpeg)
            with patch("krystallized.project.export_video") as mux:
                s.song.export(self.folder/"demo.mp4", s.output_scene(), seconds=.1)
            self.assertEqual(mux.call_args.args[0], MUSIC)
            s.listen_to(False)
            play.assert_called_with(MUSIC, 0., s.song.ffmpeg)
        s.forget_drums()
        self.assertFalse(aligned.exists())
        self.assertTrue(DRUMS.is_file())
        self.assertIsNone(s.song.analysis.drum_db)

    def test_preview_and_inspector(self):
        s = self.s
        self.wait_for(lambda: not s.previewing and not s.refresh.isActive())
        self.assertFalse(s.render_failed, s.msg.text())
        self.assertFalse(s.canvas.image.isNull())
        self.assertEqual(s.scene.fx.theme, "prism")
        self.assertAlmostEqual(s.position, 6.05)
        s.inspector_tabs.buttons[True].click()
        editor = s.scene_inspector
        self.assertTrue(editor.isVisible())
        for key in THEMES:
            self.assertEqual(builtin(key).defaults.fx.theme, key)
        self.assertLessEqual(set(RANGES), set(editor.controls))
        s.set_theme("eclipse")
        self.assertEqual(s.scene.fx.theme, "eclipse")
        editor.choices["mode"].buttons["ring"].click()
        self.assertEqual(s.scene.mode, "ring")
        editor.controls["impact"].slider.setValue(25)
        self.assertEqual(s.scene.fx.impact, .25)
        s.undo()
        self.assertNotEqual(s.scene.fx.impact, .25)
        s.redo()
        self.assertEqual(s.scene.fx.impact, .25)
        impact = editor.controls["impact"]
        impact.desc.click()
        self.assertEqual(s.scene.fx.impact, 0)
        impact.desc.click()
        self.assertEqual(s.scene.fx.impact, .25)
        impact.text.selectAll()
        QTest.keyClicks(impact.text, "42")
        QTest.keyClick(impact.text, Qt.Key.Key_Return)
        self.assertEqual(s.scene.fx.impact, .42)
        editor.select(3)
        editor.title.setFocus()
        editor.title.selectAll()
        QTest.keyClicks(editor.title, "Fog Lake")
        self.assertEqual(s.song.track.title, "Fog Lake")
        s.undo()
        self.assertEqual(editor.title.text(), "ToiletCard")
        s.redo()
        s.set_theme("voltage")
        self.assertEqual(s.song.track.title, "Fog Lake")
        s.guides.click()
        self.assertTrue(s.scene.fx.safe_area_debug)
        path = self.folder / "图层.json"
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            s.save_template()
        self.assertFalse(load_layout(path).fx.safe_area_debug)
        self.assertTrue(s.scene.fx.safe_area_debug)
        s.set_theme("legacy")
        s.import_template(path)
        self.assertEqual(s.scene.fx.theme, "voltage")
        self.assertTrue(s.scene.fx.safe_area_debug)

    def test_canvas_transport_and_compact_window(self):
        s = self.s
        listing = s.layer_stack.layers
        cover = next(e for e in s.scene.composition if e.native=="cover")
        row = len(s.scene.composition)-1-s.scene.composition.index(cover)
        rect = listing.visualItemRect(listing.item(row))
        eye = QPoint(listing.viewport().width()-15, rect.center().y())
        QTest.mouseClick(listing.viewport(), LEFT, pos=eye)
        self.assertFalse(cover.visible)
        QTest.mouseClick(listing.viewport(), LEFT, pos=eye)
        self.assertTrue(cover.visible)
        QTest.mouseClick(listing.viewport(), LEFT, pos=rect.center())
        self.assertEqual(s.selected, cover.uid)
        pos = s.canvas.viewport().center().toPoint()
        before = s.element().x
        QTest.mousePress(s.canvas, LEFT, SHIFT, pos)
        QTest.mouseMove(s.canvas, pos+QPoint(70, 9))
        QTest.mouseRelease(s.canvas, LEFT, SHIFT, pos+QPoint(70, 9))
        self.assertGreater(s.element().x, before)
        s.undo()
        self.assertEqual(s.element().x, before)
        wheel = QWheelEvent(pos, pos, QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton,
                            Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
        self.app.sendEvent(s.canvas, wheel)
        self.assertGreater(s.element().scale, 1.)
        QTest.mouseClick(s.timeline, LEFT, pos=s.timeline.rect().center())
        self.assertAlmostEqual(s.position, s.duration*.5, delta=.04)
        with patch.object(s.player, "play"):
            s.play_button.click()
            self.assertTrue(s.playing)
            s.play_button.click()
            self.assertFalse(s.playing)
        s.resize(810, 500)
        self.app.processEvents()
        self.assertTrue(s.left.isHidden())
        s.reveal.click()
        self.assertFalse(s.left.isHidden())
        s.select(next(e.uid for e in s.scene.composition if e.native == "title"))
        self.assertFalse(s.right.isHidden())
        s.enlarge.click()
        self.assertTrue(s.right.isHidden())
        s.escape()
        self.assertFalse(s.right.isHidden())

    def test_preflight_uses_fast_and_cancelling_local_model_preserves_drums(self):
        s = self.s
        audio = self.folder / "快速分离.wav"
        write_demo(audio, .75)
        with patch.dict(os.environ, {DRUM_MODEL_ENV: ""}), \
                patch.object(QFileDialog, "getOpenFileName", return_value=("", "")) as choose, \
                patch("krystallized.drums._load_model") as load:
            s.load_audio(audio, mode="drums")
            self.wait_for(lambda: not s.busy)
            self.assertTrue(s.beats.drums)
            self.assertEqual(s.drum_name, "快速分离")
            self.assertTrue(s.drum_path.is_file())
            choose.assert_not_called()
            original = s.drum_path
            s.process_drums(method="studio")
            choose.assert_called_once()
            self.assertFalse(s.busy)
            self.assertEqual(s.drum_path, original)
            load.assert_not_called()

    def test_audio_drop_export_and_cancel(self):
        s = self.s
        s.set_theme("eclipse")
        audio = self.folder / "音乐 试听.wav"
        write_demo(audio, .75)
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(audio))])
        args = Qt.DropAction.CopyAction, mime, LEFT, Qt.KeyboardModifier.NoModifier
        enter = QDragEnterEvent(QPoint(10, 10), *args)
        self.app.sendEvent(s, enter)
        self.assertTrue(enter.isAccepted())
        with patch("krystallized.preflight.Preflight.exec", return_value=1):
            self.app.sendEvent(s, QDropEvent(QPointF(10, 10), *args))
        self.assertTrue(s.busy)
        self.wait_for(lambda: not s.busy)
        self.assertEqual(s.song.path, audio)
        self.assertIsNone(s.drum_source)
        self.assertIsNone(s.drum_path)
        self.assertFalse(s.beats.drums)
        self.assertEqual(s.beats.mode, "auto")
        self.assertIsNone(s.song.analysis.drum_db)
        self.assertEqual(s.scene.fx.theme, "eclipse")
        self.assertFalse(s.past)
        dialog = ExportDialog(s)
        self.assertIs(dialog.composition.currentData(), False)
        dialog.composition.select(True)
        self.assertIn("混剪", dialog.note.text())
        dialog.seconds.setText("nan")
        dialog.accept()
        self.assertFalse(dialog.result())
        dialog.seconds.setText(".2")
        dialog.accept()
        self.assertTrue(dialog.result())
        if s.song.ffmpeg:
            path = self.folder / "回放.mp4"
            with patch.object(QMessageBox, "exec", return_value=0), \
                    patch("krystallized.studio.ExportDialog", return_value=dialog), \
                    patch.object(dialog, "exec", return_value=1), \
                    patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
                s.export_dialog()
                self.wait_for(lambda: not s.busy)
            self.assertTrue(s.medley)
            self.assertGreater(path.stat().st_size, 1024)

        def work(progress):
            progress(.3)
            s.stop.wait(5)
            raise InterruptedError

        s.task("取消测试", work, lambda _: self.fail("unexpected callback"))
        self.assertFalse(s.export_button.isEnabled())
        s.cancel_button.click()
        self.wait_for(lambda: not s.busy)
        self.assertTrue(s.export_button.isEnabled())
        self.assertEqual(s.msg.text(), "已取消")
