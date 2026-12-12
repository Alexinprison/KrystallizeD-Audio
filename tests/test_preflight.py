"""Opening an editor for layout should never require decoding the song."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
import wave

import numpy as np
from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QWidget

from krystallized import media, preflight
from krystallized.rhythm import BeatSettings, Segment, timed_analysis


class LazyImportTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "银河 伴奏.wav"
        self.path.touch()

    def test_read_tags_and_attached_image(self):
        try:
            ffmpeg = media.find_ffmpeg()
        except FileNotFoundError as exc:
            self.skipTest(str(exc))
        with wave.open(str(self.path), "wb") as wav:
            wav.setparams((2, 2, 24000, 0, "NONE", ""))
            wav.writeframes(bytes(24000 * 4 * 2))
        cover = self.path.with_suffix(".png")
        Image.new("RGB", (56, 62), "#57cafe").save(cover)
        song = self.path.with_suffix(".flac")
        subprocess.run([
            ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
            "-i", str(self.path), "-i", str(cover), "-map", "0:a:0", "-map", "1:v:0",
            "-c:a", "flac", "-c:v", "copy", "-disposition:v", "attached_pic",
            "-metadata", "title=星云", "-metadata", "artist=夜色", str(song),
        ], check=True, creationflags=media._NO_WINDOW)
        progress = []
        with patch("krystallized.project.analyze", side_effect=AssertionError("unexpected analysis")):
            project = preflight.open_lazy(song, progress.append)
        self.assertEqual(project.path, song)
        self.assertEqual(project.ffmpeg, ffmpeg)
        self.assertEqual((project.track.title, project.track.artist), ("星云", "夜色"))
        self.assertEqual(project.track.cover.size, (56, 62))
        self.assertEqual(project.track.cover.getpixel((0, 0)), (87, 202, 254))
        self.assertEqual((progress[0], progress[-1]), (0., 1.))
        raw = project.analysis
        self.assertEqual((raw.duration, raw.fps, raw.bpm), (2., 60, 0.))
        self.assertEqual(raw.wave.shape, (120, 64))
        self.assertEqual(raw.spectrum.shape, (120, 64))
        self.assertEqual(raw.chroma.shape, (120, 12))
        self.assertEqual(raw.beat.dtype, np.bool_)
        for values in vars(raw).values():
            if isinstance(values, np.ndarray):
                self.assertFalse(values.any())
                self.assertEqual(values.strides[0], 0)
                self.assertFalse(values.flags.writeable)
        adjusted = timed_analysis(raw, BeatSettings(mode="manual", segments=[Segment(0., 120.)]))
        np.testing.assert_array_equal(np.flatnonzero(adjusted.beat), [0, 30, 60, 90])
        self.assertGreater(adjusted.pulse[31], 0)
        self.assertFalse(raw.pulse.any())

    def test_only_probe_even_for_long_recordings(self):
        log = b"  Duration: 14:00:00.01, start: 0\n  Stream #0:0(und): Audio: aac\n"
        found = subprocess.CompletedProcess([], 0, b"", log)
        with patch.object(preflight, "find_ffmpeg", return_value="ffmpeg"), \
                patch.object(preflight, "_capture", return_value=found) as capture:
            project = preflight.open_lazy(self.path)
        capture.assert_called_once()
        cmd = capture.call_args.args[0]
        self.assertEqual(cmd[cmd.index("-t")+1], "0")
        self.assertIn("ffmetadata", cmd)
        self.assertEqual(project.track, media.Track(self.path.stem, "未知艺术家", None))
        self.assertEqual(project.analysis.spectrum.shape, (14*3600*60+1, 64))
        self.assertEqual(project.analysis.spectrum.strides, (0, 0))

    def test_cancel_and_report_invalid_duration(self):
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(InterruptedError):
            preflight.open_lazy(self.path, cancel=cancel)
        with patch.object(preflight, "find_ffmpeg", return_value="ffmpeg"):
            for log in [b"  Duration: N/A\n  Stream #0:0: Audio: aac\n",
                        b"  Duration: 00:00:00\n  Stream #0:0: Audio: aac\n",
                        b"  Duration: 00:30:00\n  Stream #0:0: Video: png\n"]:
                found = subprocess.CompletedProcess([], 0, b"", log)
                with patch.object(preflight, "_capture", return_value=found):
                    with self.assertRaisesRegex(ValueError, "预分析"):
                        preflight.open_lazy(self.path)


class PreflightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        options = ["test", "-platform", "offscreen"] if os.name == "posix" else ["test"]
        cls.app = QApplication.instance() or QApplication(options)

    def setUp(self):
        self.host = QWidget()
        self.addCleanup(self.host.close)
        self.dialog = preflight.Preflight(self.host, Path("银河 伴奏" * 30 + ".flac"))
        self.dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.dialog.show()
        self.addCleanup(self.dialog.close)
        self.app.processEvents()

    def test_analyze_by_default_and_switch_modes(self):
        dialog = self.dialog
        self.assertEqual(dialog.mode, "analyze")
        self.assertTrue(dialog.buttons["analyze"].isChecked())
        self.assertLessEqual(dialog.width(), 536)
        self.assertLess(dialog.height(), 500)
        QTest.mouseClick(dialog.buttons["drums"], Qt.MouseButton.LeftButton)
        self.assertEqual(dialog.mode, "drums")
        self.assertFalse(dialog.buttons["analyze"].isChecked())
        QTest.keyClick(dialog, Qt.Key.Key_Down)
        self.assertEqual(dialog.mode, "direct")
        QTest.keyClick(dialog, Qt.Key.Key_Return)
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)

    def test_cancel(self):
        self.dialog.cancel.click()
        self.assertEqual(self.dialog.result(), QDialog.DialogCode.Rejected)
        self.assertFalse(self.dialog.isVisible())
