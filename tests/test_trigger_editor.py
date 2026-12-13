"""The sync driver, trigger roll and MIDI imports must use the same song grid."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from krystallized.analysis import empty_analysis
from krystallized.beat_grid import BeatGrid, sync_times
from krystallized.effects import Effects
from krystallized.midi import read_events, write_events
from krystallized.rhythm import BeatSettings, Segment, timed_analysis
from krystallized.studio_widgets import setup
from krystallized.trigger_editor import TriggerEditor


class BeatGridTests(unittest.TestCase):
    def test_manual_sections_reset_phase_and_respect_offset(self):
        settings = BeatSettings("manual", 125., [Segment(.25, 120.), Segment(2.5, 60.)],
                                beats_per_bar=6, beat_unit=8)
        song = timed_analysis(empty_analysis(6.), settings)
        np.testing.assert_allclose(sync_times(song), song.beat_times)
        np.testing.assert_allclose(sync_times(song, division="bar"), song.downbeat_times)
        np.testing.assert_allclose(sync_times(song, division="1/2"),
                                   [.375, 1.375, 2.375, 2.625, 4.625])
        np.testing.assert_allclose(sync_times(song, division="1/1"), [.375, 2.375, 2.625])
        grid = BeatGrid(song)
        times, _, bars = grid.lines(grid.bar, 1., 5.)
        np.testing.assert_allclose(times, [1.875, 2.625])
        np.testing.assert_array_equal(bars, [2, 3])
        for seconds in (.1, .375, 2.625, 6., 900.):
            self.assertAlmostEqual(grid.seconds(grid.quarter(seconds)), seconds)

    def test_detected_beats_pickup_and_variable_spacing(self):
        song = empty_analysis(3.25)
        song.beat_times = np.array([.125, .625, 1.125, 1.75, 2.25, 2.625, 3.125])
        song.downbeat_times = song.beat_times[[1, 5]]
        song.tempo_map = BeatSettings(offset=125.)  # already applied to these analysis fields
        np.testing.assert_allclose(sync_times(song), song.beat_times)
        np.testing.assert_allclose(sync_times(song, division="1/1"), song.downbeat_times)
        np.testing.assert_allclose(sync_times(song, division="1/2"), [.625, 1.75, 2.625])
        np.testing.assert_allclose(sync_times(song, division="1/8")[1::2],
                                   (song.beat_times[:-1] + song.beat_times[1:])/2)
        grid = BeatGrid(song)
        self.assertAlmostEqual(grid.bpm(2.25), 160.)
        np.testing.assert_allclose(grid.lines(.5, 1.1, 1.75)[0], [1.125, 1.4375])

    def test_silence_has_only_an_editor_reference(self):
        song = empty_analysis(3.)
        self.assertFalse(len(sync_times(song)))
        grid = BeatGrid(song)
        self.assertTrue(grid.reference)
        self.assertEqual(grid.bpm(0), 120.)
        np.testing.assert_allclose(grid.lines(1.)[0], np.arange(0, 3., .5))

    def test_recover_bar_phase_without_moving_quarters_in_odd_meter(self):
        song = empty_analysis(5.)
        song.beat_times = np.arange(0., 5., .5)
        song.downbeat_times = song.beat_times[[2, 5, 9]]
        np.testing.assert_allclose(sync_times(song, division="bar"), song.downbeat_times)
        odd = BeatSettings(beats_per_bar=3, beat_unit=8)
        np.testing.assert_allclose(sync_times(song, odd, "1/4"), song.beat_times)
        np.testing.assert_allclose(sync_times(song, odd, "bar"), np.arange(.25, 5., .75))


class TriggerEditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        args = ["test", "-platform", "offscreen"] if os.name == "posix" else ["test"]
        cls.app = QApplication.instance() or QApplication(args)
        setup(cls.app)

    def setUp(self):
        self.settings = BeatSettings("manual", 0., [Segment(0., 120.), Segment(4., 60.)])
        self.song = timed_analysis(empty_analysis(12.), self.settings)
        self.fx = Effects()
        self.dialog = TriggerEditor(None, self.fx, self.song, self.settings)
        self.dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.dialog.resize(790, 480)
        self.dialog.show()
        self.app.processEvents()

    def tearDown(self):
        self.dialog.close()
        self.dialog.deleteLater()
        self.app.processEvents()

    def point(self, seconds, pitch=36):
        r = self.dialog.roll
        y = r.top + (r.lanes().index(pitch)+.5)*r.height_per_row
        return QPoint(round(r.tx(seconds)), round(y))

    def drag(self, start, end):
        roll = self.dialog.roll
        QTest.mousePress(roll, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(roll, end)
        QTest.mouseRelease(roll, Qt.MouseButton.LeftButton, pos=end)

    def test_hand_draw_notes_drag_resize_velocity_and_undo(self):
        d = self.dialog
        self.assertEqual(d.roll.lanes(), [42, 38, 36])
        self.assertEqual(d.snap(.241), .25)
        self.assertEqual(d.snap(4.2), 4.25)
        QTest.mouseClick(d.roll, Qt.MouseButton.LeftButton, pos=self.point(.51))
        self.assertEqual(d.events, ((.5, 36, 106, .1),))
        self.drag(self.point(.51), self.point(1.01, 38))
        self.assertEqual(d.events, ((1., 38, 106, .1),))
        d.length.setValue(.5)
        self.drag(self.point(1.49, 38), self.point(1.76, 38))
        self.assertEqual(d.selected[3], .75)
        x = self.point(1.).x()
        self.drag(QPoint(x, round(d.roll.power_y(106))), QPoint(x, round(d.roll.power_y(30))))
        self.assertLessEqual(abs(d.selected[2]-30), 2)
        d.power.setValue(64)
        self.assertEqual(d.selected, (1., 38, 64, .75))
        QTest.mouseClick(d.roll, Qt.MouseButton.RightButton, pos=self.point(1., 38))
        self.assertFalse(d.events)
        QTest.keyClick(d.roll, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(d.events, ((1., 38, 64, .75),))
        QTest.keyClick(d.roll, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
        self.assertFalse(d.events)

    def test_meter_window_fill_chords_and_offset_are_local(self):
        d = self.dialog
        d.numerator.select(6)
        d.unit.select(8)
        d.snap_mode.select("bar")
        d.set_meter()
        np.testing.assert_allclose(d.grid_bars, [0, 1.5, 3., 4., 7.])
        d.timeline.set_window(3., 5.)
        d.fill.click()
        d.choose_pitch(42)
        d.power.setValue(37)
        d.fill.click()
        self.assertEqual(len(d.events), 6)
        self.assertEqual(d.values["midi_notes"], (3., 4., 7.))
        self.assertEqual(d.events[1][1:3], (42, 37))
        d.delay.setValue(81)
        np.testing.assert_allclose(d.timeline.events, np.array([3., 4., 7.])+.081)
        self.assertEqual(d.values["midi_offset"], .081)
        d.seek(4.5)
        self.assertIn("60.0", d.tempo.text())
        d.snap_mode.select("free")
        d.regrid()
        self.assertFalse(d.fill.isEnabled())
        self.assertEqual(d.snap(4.126), 4.126)
        d.clear.click()
        self.assertFalse(d.values["midi_events"])
        d.undo.click()
        self.assertEqual(len(d.values["midi_events"]), 6)
        d.reject()
        self.assertEqual(self.settings.beats_per_bar, 4)
        self.assertFalse(self.fx.midi_events)

    def test_import_edit_export_and_failed_import_preserve_trigger_track(self):
        d = self.dialog
        with TemporaryDirectory() as folder:
            source = Path(folder) / "音符.mid"
            dest = Path(folder) / "编辑.midi"
            write_events(source, ((.5, 42, 25, .1), (.5, 55, 113, .25)), self.song)
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(source), "")):
                d.load.click()
                self.assertEqual(d.name, source.name)
                self.assertEqual(d.events[1], (.5, 55, 113, .25))
                self.assertEqual(d.selected, d.events[0])
                d.edit_pitch(127)
                d.time.setValue(.375)
                d.power.setValue(1)
                d.delay.setValue(-250)
                np.testing.assert_allclose(d.events[0], (.375, 127, 1, .1))
                before = d.values
                source.write_bytes(b"invalid")
                d.load.click()
                self.assertIn("MIDI", d.tip.text())
                self.assertEqual(d.values, before)
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(dest), "")):
                d.save.click()
                np.testing.assert_allclose(read_events(dest), d.events)
            self.assertFalse(list(dest.parent.glob("*.wav")))

    def test_follow_import_rescales_duration_and_keeps_edits_in_seconds(self):
        d = self.dialog
        with TemporaryDirectory() as folder:
            source = Path(folder) / "drums.mid"
            write_events(source, ((4.5, 38, 87, .25),), empty_analysis(8.))
            d.follow.select("song")
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(source), "")):
                d.load.click()
            self.assertEqual(d.events, ((5., 38, 87, .5),))
            d.zoom(.5, 5.)
            self.assertAlmostEqual(d.roll.at(d.roll.tx(5.)), 5.)
            d.edit_pitch(36)
            d.power.setValue(18)
            self.assertEqual(read_events(source), ((4.5, 38, 87, .25),))
            # An automatically appended extension was not covered by Qt's
            # native overwrite confirmation.
            name = str(source.with_suffix(""))
            with patch.object(QFileDialog, "getSaveFileName", return_value=(name, "")):
                d.save.click()
            self.assertIn("已存在", d.tip.text())
            self.assertEqual(read_events(source), ((4.5, 38, 87, .25),))
        Effects(**d.values).validate()
        self.assertEqual(d.events, ((5., 36, 18, .5),))
