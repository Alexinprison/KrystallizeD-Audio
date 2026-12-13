"""Exercise the Qt editing controls independently of export and audio I/O."""
from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from krystallized.demo import demo_features
from krystallized.catalog import recipes
from krystallized.composition import KINDS, STYLES
from krystallized.free_widgets import LayerInspector, LayerStack
from krystallized.rhythm import BeatSettings, Segment, timed_analysis
from krystallized.studio_widgets import row, setup
from krystallized.tempo_dialog import TempoDialog


class CustomPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        args = ["test", "-platform", "offscreen"] if os.name == "posix" else ["test"]
        cls.app = QApplication.instance() or QApplication(args)
        setup(cls.app)
        cls.audio = demo_features()[0]

    def setUp(self):
        host = self.host = QWidget()
        host.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        host.duration, host.position = self.audio.duration, 6.05
        host.beats, host.raw_analysis = BeatSettings(), self.audio
        host.drum_name, host.drum_path = "", None
        host.song = SimpleNamespace(analysis=self.audio)

    def tearDown(self):
        self.host.close()
        self.host.deleteLater()
        self.app.processEvents()

    def panels(self):
        host = self.host
        for name in ("select", "reorder", "add_element", "layer_action", "set_property",
                     "set_colors", "save_component", "open_library", "edit_info",
                     "change_cover", "choose_image", "keyframe", "jump"):
            setattr(host, name, Mock())
        items = [recipes(k)[0] for k in ("background", "wave", "spectrum", "cover", "text")]
        host.scene = SimpleNamespace(composition=items)
        host.selected = items[2].uid
        host.element = lambda: next((e for e in items if e.uid == host.selected), None)
        host.current_pose = lambda: host.element().pose(host.position/host.duration)
        stack, editor = LayerStack(host), LayerInspector(host)
        strip = row(host)
        strip.addWidget(stack)
        strip.addWidget(editor)
        stack.setFixedWidth(170)
        editor.setFixedWidth(290)
        host.resize(460, 610)
        stack.sync()
        editor.sync()
        host.show()
        self.app.processEvents()
        return stack, editor

    def test_stack_order_and_layer_actions(self):
        host = self.host
        stack, _ = self.panels()
        listing = stack.layers
        viewport = listing.viewport()
        left = Qt.MouseButton.LeftButton
        top = listing.visualItemRect(listing.item(0)).center()
        middle = listing.visualItemRect(listing.item(2)).center()
        QTest.mouseClick(viewport, left, pos=top)
        host.select.assert_called_with(host.scene.composition[-1].uid)
        for edge, command in ((35, "lock"), (14, "visibility")):
            QTest.mouseClick(viewport, left, pos=QPoint(viewport.width()-edge, middle.y()))
            host.layer_action.assert_called_with(command, host.selected)
        QTest.mousePress(viewport, left, pos=middle)
        dest = top-QPoint(0, 10)
        QTest.mouseMove(viewport, dest)
        QTest.mouseRelease(viewport, left, pos=dest)
        host.reorder.assert_called_once_with(host.selected, len(host.scene.composition)-1)
        host.selected = host.scene.composition[-1].uid
        stack.sync()
        self.assertFalse(stack.actions["up"].isEnabled())
        for command in ("rename", "duplicate", "down", "delete"):
            stack.actions[command].click()
            host.layer_action.assert_called_with(command)
        stack.blank.click()
        host.layer_action.assert_called_with("blank")
        host.scene.composition.clear()
        stack.sync()
        self.assertTrue(stack.empty.isVisible())
        self.assertFalse(stack.actions["delete"].isEnabled())

    def test_presets_transforms_colors_and_keys(self):
        host = self.host
        _, editor = self.panels()
        layer = host.element()
        editor.presets.click()
        editor.save.click()
        host.open_library.assert_called_once()
        host.save_component.assert_called_once()
        for key, raw, number, tab in (("count", "81", 81, 0), ("x", "32.5", .325, 1),
                                      ("amount", "-45", -.45, 2)):
            editor.select(tab)
            field = editor.controls[key].readout
            field.selectAll()
            QTest.keyClicks(field, raw)
            QTest.keyClick(field, Qt.Key.Key_Return)
            host.set_property.assert_called_with(key, number, True)
        editor.select(0)
        color = editor.colors[0].field
        color.selectAll()
        QTest.keyClicks(color, "52a3Ef")
        QTest.keyClick(color, Qt.Key.Key_Return)
        host.set_property.assert_called_with("color", "#52A3EF")
        editor.select(1)
        editor.frame_buttons["save"].click()
        host.keyframe.assert_called_with("save")
        layer.record(host.position/host.duration, layer)
        editor.sync_values()
        self.assertTrue(editor.frame_buttons["delete"].isEnabled())
        host.position = 10.
        editor.sync_values()
        self.assertFalse(editor.frame_buttons["delete"].isEnabled())
        self.assertTrue(editor.frame_buttons["prev"].isEnabled())
        layer.locked = True
        editor.sync()
        self.assertFalse(editor.pages.isEnabled())
        editor.unlock.click()
        host.layer_action.assert_called_with("lock")

    def test_component_specific_fields(self):
        host = self.host
        _, editor = self.panels()
        for kind in KINDS:
            layer = recipes(kind)[0]
            host.scene.composition[:] = [layer]
            host.selected = layer.uid
            for style in STYLES[kind]:
                layer.style = style
                editor.sync()
                self.assertEqual(editor.choices["style"].currentData(), style)
                self.assertEqual(editor.text.isVisible(), kind == "text" and style == "custom")
                self.assertEqual(editor.file.isVisible(), kind in ("background", "image"))
        layer.driver = "drums"
        editor.select(2)
        editor.sync()
        self.assertEqual(editor.choices["driver"].currentData(), "drums")
        self.assertTrue(editor.controls["amount"].isVisible())
        host.selected = ""
        editor.sync()
        self.assertTrue(editor.empty.isVisible())

    def test_tempo_map_tap_offsets_and_import(self):
        d = TempoDialog(self.host)
        d.modes.buttons["manual"].click()
        self.assertEqual(d.meter.currentData(), 4)
        self.assertEqual(d.beat_unit.currentData(), 4)
        d.meter.select(3)
        d.beat_unit.select(8)
        d.rows[0].start.setText("0.144")
        with patch("krystallized.tempo_dialog.monotonic", side_effect=(0., .5, 1., 1.5, 2.)):
            for _ in range(5):
                d.rows[0].tap.click()
        for t, bpm in ((14., 92.), (7., 150.), (11., 120.)):
            d.strip.seek(t)
            d.add_at_cursor()
            d.rows[-1].bpm.setText(str(bpm))
        self.app.processEvents()
        d.rows[-1].remove.click()
        d.shift.setValue(-31)
        d.drum_offset.setText("2.321")
        self.assertFalse(d.drums.isEnabled())
        d.actions["import"].click()
        self.assertEqual(d.result(), d.DialogCode.Accepted)
        self.assertEqual(d.action, "import")
        self.assertFalse(d.settings.drums)
        self.assertEqual(d.settings.beats_per_bar, 3)
        self.assertEqual(d.settings.beat_unit, 8)
        self.assertEqual(d.settings.drum_offset, 2321)
        self.assertEqual(d.settings.segments, [Segment(.144, 120), Segment(7, 150), Segment(14, 92)])
        adjusted = timed_analysis(self.audio, d.settings)
        self.assertAlmostEqual(adjusted.beat_times[0], .113)
        self.assertAlmostEqual(adjusted.beat_times[1], .613)
        self.assertEqual(adjusted.tempo_map.tempo_at(7.), 150)
        self.assertEqual(self.host.beats, BeatSettings())

    def test_tempo_meter_and_onset_edits_survive_mode_changes(self):
        self.host.beats = BeatSettings(beats_per_bar=6, beat_unit=8, onset_add=[3.5],
                                       onset_remove=[1.1], hits=[(.25, "kick", 1.)])
        d = TempoDialog(self.host)
        d.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        d.show()
        self.app.processEvents()
        self.assertTrue(d.meter.isVisible() and d.beat_unit.isVisible())
        self.assertEqual((d.meter.currentData(), d.beat_unit.currentData()), (6, 8))
        self.assertEqual(d.strip.mode, "sync")
        d.meter.select(5)
        d.beat_unit.select(16)
        d.strip.set_window(5., 4.)
        d.select("manual")
        self.assertTrue(d.meter.isVisible() and d.beat_unit.isVisible())
        self.assertEqual(d.strip.mode, "tempo")
        d.strip.seek(6.25)
        d.add_at_cursor()
        self.assertIn(6.25, d.strip.events)
        d.select("auto")
        self.assertEqual((d.strip.start, d.strip.end), (5., 9.))
        d.accept()
        self.assertEqual((d.settings.beats_per_bar, d.settings.beat_unit), (5, 16))
        self.assertEqual(d.settings.onset_add, [3.5])
        self.assertEqual(d.settings.onset_remove, [1.1])
        self.assertEqual(d.settings.hits, [])
        self.assertTrue(self.host.beats.hits)

    def test_tempo_validation_and_drum_commands(self):
        d = TempoDialog(self.host)
        d.select("manual")
        d.rows[0].capture()
        d.add_at_cursor()
        self.assertEqual(len(d.rows), 1)
        d.rows[0].bpm.setText("nan")
        d.accept()
        self.assertFalse(d.result())
        d.rows[0].bpm.setText("64")
        d.rows[0].multiply(2)
        self.assertEqual(float(d.rows[0].bpm.text()), 128.)
        d.drum_offset.setText("-601")
        d.accept()
        self.assertFalse(d.result())
        d.drum_offset.setText("-0.020")
        self.assertEqual(set(d.actions), {"import"})
        self.assertFalse(d.drums.isEnabled())
        d.accept()
        self.assertFalse(d.settings.drums)
        self.assertEqual(d.settings.drum_offset, -20)
        self.host.drum_path, self.host.drum_name = Path("鼓轨.wav"), "鼓轨"
        for command in ("original", "listen", "export"):
            d = TempoDialog(self.host)
            self.assertEqual(set(d.actions), {"import", "listen", "original", "export"})
            self.assertTrue(d.drums.isEnabled())
            d.drums.click()
            d.actions[command].click()
            self.assertEqual(d.result(), d.DialogCode.Accepted)
            self.assertEqual(d.action, command)
            self.assertTrue(d.settings.drums)


if __name__ == "__main__":
    unittest.main()
