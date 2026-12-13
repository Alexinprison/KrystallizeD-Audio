"""Song-clock navigation, marker editing and continuous audio curves."""
import os
import unittest
from dataclasses import replace

import numpy as np
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from krystallized.analysis import empty_analysis
from krystallized.studio_widgets import Timeline, setup

LEFT, RIGHT, MIDDLE = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton
CTRL, SHIFT = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier


class TimelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(
            ["test", "-platform", "offscreen"] if os.name == "posix" else ["test"])
        setup(cls.app)

    def setUp(self):
        self.audio = replace(empty_analysis(100.), beat_times=np.arange(.1, 99.9, .5),
                             onset_times=np.array([12.32, 15., 15.004, 60.]))
        w = self.w = Timeline()
        w.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        w.resize(1020, 110)
        w.load(self.audio)
        self.edits, self.calls = [], []
        w.markerEdited.connect(lambda t, add: self.edits.append((t, add)))
        w.scrub.connect(self.calls.append)
        w.show()
        self.app.processEvents()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()
        self.app.processEvents()

    def drag(self, start, stop, button=LEFT, mods=Qt.KeyboardModifier.NoModifier):
        QTest.mousePress(self.w, button, mods, QPoint(*start))
        QTest.mouseMove(self.w, QPoint(*stop))
        QTest.mouseRelease(self.w, button, mods, QPoint(*stop))

    def wheel(self, x, y, steps, mods=Qt.KeyboardModifier.NoModifier, horizontal=False):
        pos = QPoint(x, y)
        delta = QPoint(120*steps, 0) if horizontal else QPoint(0, 120*steps)
        event = QWheelEvent(pos, pos, QPoint(), delta, Qt.MouseButton.NoButton, mods,
                            Qt.ScrollPhase.NoScrollPhase, False)
        self.app.sendEvent(self.w, event)
        self.assertTrue(event.isAccepted())

    def test_handles_pan_zoom_and_seek_are_independent(self):
        w = self.w
        intervals = []
        w.windowChanged.connect(lambda a, b: intervals.append((a,b)))
        self.drag((10, 8), (210, 8))
        self.assertEqual(intervals[-1], (20., 100.))
        self.drag((1010, 8), (610, 8))
        self.assertEqual(intervals[-1], (20., 60.))
        self.drag((330, 8), (400, 8))
        self.assertEqual(intervals[-1], (27., 67.))
        QTest.mouseClick(w, LEFT, pos=QPoint(1000, 8))
        self.assertEqual(intervals[-1], (60., 100.))
        self.drag((410, 82), (610, 82), MIDDLE)
        self.assertEqual(intervals[-1], (52., 92.))
        self.assertEqual(self.calls, [])
        self.assertEqual(self.edits, [])
        QTest.mouseClick(w, LEFT, pos=QPoint(260, 72))
        self.assertEqual(self.calls, [62.])
        QTest.mouseClick(w, LEFT, SHIFT, QPoint(260, 72))
        self.assertAlmostEqual(self.calls[-1], 62.1)
        QTest.mouseDClick(w, LEFT, pos=QPoint(500, 8))
        self.assertEqual(intervals[-1], (0., 100.))

    def test_cursor_zoom_wheel_pan_and_shortcuts(self):
        w = self.w
        self.wheel(710, 81, 3, CTRL)
        self.assertLess(w.span, 40.)
        self.assertAlmostEqual(w._at(710), 70.)
        self.wheel(710, 81, -1)
        self.assertAlmostEqual(w._at(710), 70.)
        length, left = w.span, w.start
        self.wheel(710, 81, 1, SHIFT)
        self.assertLess(w.start, left)
        self.wheel(710, 81, -1, horizontal=True)
        self.assertAlmostEqual(w.start, left)
        self.assertAlmostEqual(w.span, length)
        self.wheel(410, 9, 3)
        self.assertAlmostEqual((w.start+w.end)/2, 40.)
        QTest.keyClick(w, Qt.Key.Key_PageUp)
        self.assertAlmostEqual(w.span, length/(2*1.4**3))
        QTest.keyClick(w, Qt.Key.Key_PageDown)
        self.assertAlmostEqual(w.span, length/1.4**3)
        QTest.keyClick(w, Qt.Key.Key_4, SHIFT)
        self.assertEqual(w.span, 100.)
        QTest.mouseClick(w, LEFT, pos=w._zoom_box.center().toPoint())
        self.assertAlmostEqual(w.span, length/1.4**3)

    def test_zoom_selection_and_reversible_full_view(self):
        w = self.w
        self.drag((510, 80), (110, 80), RIGHT, CTRL)
        self.assertEqual((w.start, w.end), (10., 50.))
        self.drag((210, 80), (410, 80), RIGHT, CTRL)
        self.assertEqual((w.start, w.end), (18., 26.))
        QTest.mouseClick(w, RIGHT, CTRL, QPoint(320, 70))
        self.assertEqual((w.start, w.end), (0., 100.))
        QTest.mouseClick(w, RIGHT, CTRL, QPoint(320, 70))
        self.assertEqual((w.start, w.end), (18., 26.))
        self.drag((210, 8), (410, 8), RIGHT, CTRL)
        self.assertEqual((w.start, w.end), (20., 40.))
        self.assertFalse(self.edits)
        self.assertFalse(self.calls)

    def test_marker_edits_use_original_time_and_only_in_auto(self):
        w = self.w
        w.set_window(14.9, .25)
        pos = QPoint(round(w._x(15.004)), 68)
        QTest.mouseClick(w, RIGHT, pos=pos)
        self.assertEqual(self.edits, [(15.004, False)])
        QTest.mouseClick(w, LEFT, pos=QPoint(pos.x()+2, w._wave_y+3))
        self.assertEqual(self.calls, [15.004])
        QTest.mouseDClick(w, LEFT, pos=QPoint(810, 76))
        self.assertEqual(self.edits[-1], (15.1, True))
        QTest.mouseClick(w, RIGHT, pos=QPoint(300, 76))
        for mode in ("sync","trigger","audio"):
            w.set_events(mode, self.audio.onset_times)
            QTest.mouseClick(w, RIGHT, pos=pos)
            QTest.mouseDClick(w, LEFT, pos=QPoint(810, 76))
            self.assertFalse(w.grab().isNull())
        self.assertEqual(len(self.edits), 2)
        self.assertAlmostEqual(w.span, .25)
        w.load(self.audio, reset=True)
        self.assertEqual(w.span, w.duration)

    def test_end_marker_is_inside_song_and_exact_duplicates_are_ignored(self):
        w = self.w
        QTest.mouseDClick(w, LEFT, pos=QPoint(round(w._x(15.)), 78))
        self.assertFalse(self.edits)
        QTest.mouseDClick(w, LEFT, pos=QPoint(round(w._x(w.duration)), 78))
        self.assertEqual(len(self.edits), 1)
        time, add = self.edits[0]
        self.assertTrue(add)
        self.assertLess(round(time, 7), w.duration)
        w.load(replace(self.audio, onset_times=np.array([.55, time])))
        np.testing.assert_array_equal(w.events, [.55, time])
        w.set_events("trigger", [-.12, .55, .55, w.duration, np.nan])
        np.testing.assert_array_equal(w.events, [.55])

    def test_follow_playhead_and_preserve_browsing(self):
        w = self.w
        w.set_window(0., 5.)
        w.position = 4.99
        w.position = 5.01
        self.assertTrue(w.start < w.position < w.end)
        w.set_window(70., 10.)
        w.position = 5.02
        self.assertEqual((w.start, w.end), (70., 80.))
        w.load(replace(self.audio, beat_times=np.arange(100)))
        self.assertEqual((w.start, w.end), (70., 80.))
        w.reveal(100.)
        self.assertEqual((w.start, w.end), (90., 100.))
        w.reveal(0.)
        self.assertEqual((w.start, w.end), (0., 10.))
        w.load(empty_analysis(.05))
        self.assertAlmostEqual(w.span, .05)
        self.wheel(710, 81, 1, CTRL)
        self.assertAlmostEqual(w.span, .05)
        self.assertFalse(w.grab().isNull())

    def test_dense_markers_compact_viewport_and_audio_envelope(self):
        w = self.w
        w.resize(500, 73)
        w.set_events("trigger", np.linspace(0, 100., 100_000))
        self.assertFalse(w.grab().isNull())
        w.set_window(34., .25)
        self.assertGreaterEqual(w._thumb().width(), 28.)
        w.set_events("audio", [])
        w.set_envelope(np.zeros(6000))
        before = w.grab().toImage()
        cache = w.cached
        w.position = 34.1
        w.grab()
        self.assertIs(w.cached, cache)
        w.position = 0.
        w.set_window(34., .25)
        w.set_envelope(np.ones(6000))
        after = w.grab().toImage()
        self.assertNotEqual(before, after)
        w.set_envelope(None)
        self.assertFalse(w.grab().isNull())
