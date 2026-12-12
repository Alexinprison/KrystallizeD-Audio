"""Use Tk's actual bindings for the style pages and their shared layout."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

from krystallized.demo import write_demo
from krystallized.effects import RANGES
from krystallized.layout import load_layout

try:
    import tkinter as tk
    from krystallized.gui import Studio
except ImportError:
    tk = None


@unittest.skipIf(tk is None, "Tk not installed")
class InspectorTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(self.root.destroy)
        self.failures = []
        self.root.report_callback_exception = lambda *info: self.failures.append(info)
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        song = self.folder / "test.wav"
        write_demo(song, 4)
        self.editor = Studio(self.root, song)
        self.panel = self.editor.inspector
        self.root.update()

    def tearDown(self):
        self.root.update()
        self.assertNotIn("无法预览", self.editor.status.get())
        self.assertFalse(self.failures, self.failures)

    def choose(self, name, value):
        widget, keys = self.panel.choices[name]
        widget.current(keys.index(value))
        widget.event_generate("<<ComboboxSelected>>")
        self.root.update()

    def test_parameters_limits_and_preview_only_guides(self):
        self.assertEqual(set(RANGES), set(self.panel.controls))
        self.choose("intensity", "high")
        self.panel.safe_area.invoke()
        self.panel.book.select(3)
        self.root.update()
        self.choose("font", "classic")
        self.choose("align", "center")
        self.choose("edge_style", "shadow")
        fx = self.editor.layout.fx
        self.assertEqual((fx.font, fx.edge_style, fx.intensity), ("classic", "shadow", "high"))
        self.assertEqual(self.editor.layout.layers["title"].x, .5)
        for name, control in self.panel.controls.items():
            _, low, high = RANGES[name]
            for expected in (high, low):
                control.scale.set(expected * control.units)
                self.assertAlmostEqual(getattr(fx, name), expected, msg=name)
            if low == 0:
                self.assertFalse(control.enabled.get())
                control.enabled.set(True)
                control._toggle()
                self.assertEqual(getattr(fx, name), high)
        fx.validate()
        self.root.update()
        self.assertTrue(fx.safe_area_debug)
        self.assertFalse(self.editor._output_layout().fx.safe_area_debug)
        self.assertTrue(fx.safe_area_debug)

    def test_import_and_template_round_trip(self):
        self.panel.book.select(1)
        self.root.update()
        self.choose("background", "cover")
        with patch("krystallized.inspector.filedialog.askopenfilename", return_value=""):
            self.choose("background", "image")
        self.assertEqual(self.editor.layout.fx.background, "cover")
        photo = self.folder / "背景 色板.png"
        Image.new("RGB", (96, 80), "green").save(photo)
        with patch("krystallized.inspector.filedialog.askopenfilename", return_value=str(photo)):
            self.panel.import_button.invoke()
        self.panel.controls["bloom"].scale.set(31)
        self.panel.safe_area.invoke()
        self.root.update()
        target = self.folder / "模板.json"
        with patch("krystallized.gui.filedialog.asksaveasfilename", return_value=str(target)):
            self.editor.save_template()
        saved = load_layout(target)
        self.assertFalse(saved.fx.safe_area_debug)
        self.assertEqual(saved.fx.background, "image")
        self.assertEqual(Path(saved.fx.image), photo.resolve())
        self.assertAlmostEqual(saved.fx.bloom, .31)
        self.choose("background", "gradient")
        self.panel.controls["bloom"].scale.set(0)
        with patch("krystallized.gui.filedialog.askopenfilename", return_value=str(target)):
            self.editor.load_template()
        self.root.update()
        self.assertEqual(self.panel.filename.cget("text"), photo.name)
        self.assertTrue(self.panel.debug.get())
        self.assertEqual(self.panel.controls["bloom"].scale.get(), 31)
        self.assertEqual(self.editor._output_layout(), saved)

    def test_small_window_switch_tabs_and_play_from_start(self):
        self.root.minsize(760, 430)
        self.root.geometry("760x430")
        for index in range(4):
            self.panel.book.select(index)
            self.root.update()
            self.assertEqual(self.editor.handles, index == 0)
            self.assertTrue(self.editor.export_btn.winfo_ismapped())
            self.assertTrue(self.editor.canvas.winfo_ismapped())
            self.assertTrue(self.panel.safe_area.winfo_ismapped())
            self.assertGreater(self.editor.view.size[0], 100)
        self.assertGreater(self.editor.position, 0)
        self.editor.project.ffmpeg = None  # no audio device required
        self.editor.toggle()
        self.assertLess(self.editor.position, .1)
        self.panel.preview_buttons[1].invoke()
        self.assertAlmostEqual(self.editor.position, 1.5, delta=.1)
        self.panel.preview_buttons[0].invoke()
        self.assertLess(self.editor.position, .1)
        self.editor.pause()
