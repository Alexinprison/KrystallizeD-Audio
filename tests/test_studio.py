"""Exercise layout, renderer, CLI, input gestures, and the native Tk editor."""
from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image, ImageChops

from krystallized.__main__ import main
from krystallized.analysis import analyze_pcm
from krystallized.demo import write_demo
from krystallized.layout import NAMES, load_layout, preset, save_layout
from krystallized.media import Track
from krystallized.project import PROFILES, Project, clip_duration, load_cover
from krystallized.render import Renderer

try:
    import tkinter as tk
    from krystallized.gui import Studio, _window_sizes
except ImportError:
    tk = None


def run_cli(*args):
    stream = io.StringIO()
    with patch.object(sys, "argv", ["krystallized", *map(str, args)]), \
            contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
        code = main()
    return code, stream.getvalue()


class VisualTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        signal = np.random.default_rng(8).normal(0, .2, 24000)
        signal[12000:12500] *= 4
        cls.audio = analyze_pcm(signal)
        cls.track = Track("山间   Mist", "Luna", None)

    def test_rendering_and_seek(self):
        for mode in ("bars", "ring"):
            layout = preset(mode)
            renderer = Renderer(self.audio, self.track, layout, (640, 360))
            first = renderer.frame(.21)
            self.assertEqual(first.mode, "RGB")
            self.assertEqual(first.size, (640, 360))
            second = renderer.frame(.53)
            self.assertIsNotNone(ImageChops.difference(first, second).getbbox())
            self.assertEqual(first.tobytes(), renderer.frame(.21).tobytes())
            for key, layer in layout.layers.items():
                layer.visible = False
                self.assertIsNotNone(ImageChops.difference(first, renderer.frame(.21)).getbbox(), key)
                layer.visible = True
            renderer.audio.pulse[12] = 1
            before = renderer.frame(.2)
            layout.response = 0
            self.assertNotEqual(before.tobytes(), renderer.frame(.2).tobytes())

    def test_template_round_trip_and_error(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "测试.json"
            layout = preset()
            layout.palette = "ember"
            layout.layers["cover"].move(.23, .13)
            layout.layers["wave"].visible = False
            layout.switch_mode("ring")
            self.assertEqual(layout.layers["cover"].y, .13)
            for item in layout.layers.values():
                item.zoom(2.23)
            save_layout(layout, path)
            self.assertEqual(load_layout(path), layout)
            self.assertNotIn("title=", path.read_text())
            data = json.loads(path.read_text())
            data["layers"]["glow"]["x"] = float("nan")
            for bad in ("{", "[]", json.dumps(data), '{"version": 2}'):
                path.write_text(bad)
                with self.assertRaisesRegex(ValueError, "模板"):
                    load_layout(path)

    def test_custom_cover_and_limits(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "image.png"
            Image.new("RGB", (13, 19), "red").save(path)
            track = Track("Long title " * 400, "歌手", load_cover(path))
            layout = preset()
            renderer = Renderer(self.audio, track, layout, (640, 360))
            self.assertEqual(renderer.frame(0).getpixel((150, 160)), (255, 0, 0))
            for layer in layout.layers.values():
                layer.move(-30, 3)
                layer.zoom(10)
                self.assertEqual((layer.x, layer.y, layer.scale), (0, 1, 2.5))
            renderer.frame(1)
            with self.assertRaisesRegex(ValueError, "封面"):
                load_cover(path.with_suffix(".bad"))

    def test_export_profiles(self):
        self.assertEqual(PROFILES, {"draft": ((1280, 720), 30), "final": ((1920, 1080), 60)})
        song = Project(Path("song.wav"), self.track, self.audio, "encoder")
        for profile, (size, fps) in PROFILES.items():
            with patch("krystallized.project.export_video") as export:
                song.export(Path("out.mp4"), preset(), profile, .6)
                self.assertEqual(export.call_args.args[3:6], (.6, fps, size))
                self.assertEqual(export.call_args.args[6](.1).size, size)
        for value in (0, -1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                clip_duration(value, 5)
        self.assertEqual(clip_duration(80, 5), 5)

    def test_cli_wav_no_ffmpeg(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(
                "os.environ", {"KRYSTALLIZED_FFMPEG": str(Path(folder)/"missing")}):
            root = Path(folder)
            source = root / "演示.wav"
            target = root / "缩略图.png"
            self.assertEqual(run_cli("demo", source)[0], 0)
            self.assertEqual(run_cli("demo", source)[0], 1)
            code, log = run_cli("preview", source, target, "--at", ".3", "--seconds", "2",
                                "--artist", "歌手", "--mode", "ring")
            self.assertEqual(code, 0, log)
            with Image.open(target) as image:
                self.assertEqual(image.size, (1280, 720))
            dest = root / "out.mp4"
            self.assertIn("找不到音频", run_cli("export", root/"missing.mp3", dest)[1])
            self.assertIn("不支持", run_cli("export", target, dest)[1])
            self.assertIn("FFmpeg", run_cli("export", source, dest)[1])
            self.assertFalse(dest.exists())

    def test_source_launcher_from_other_directory(self):
        launcher = Path(__file__).resolve().parents[1] / "scripts" / "launch.py"
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder) / "音乐 Project"
            work.mkdir()
            source = work / "我的 音乐.wav"
            write_demo(source, .5)
            proc = subprocess.run(
                [sys.executable, str(launcher), "preview", source.name, "截图.png"],
                cwd=work, capture_output=True, timeout=30,
                env={**os.environ, "KRYSTALLIZED_FFMPEG": str(work/"missing")})
            self.assertEqual(proc.returncode, 0, proc.stderr)
            with Image.open(work / "截图.png") as preview:
                self.assertEqual(preview.size, (1280, 720))

    @unittest.skipIf(tk is None, "Tk not installed")
    def test_small_screen_bounds(self):
        self.assertEqual(_window_sizes(1920, 1080), ((900, 600), (1270, 810)))
        for screen in [(960, 540), (800, 600), (1366, 768)]:
            minimum, current = _window_sizes(*screen)
            for low, initial, limit in zip(minimum, current, screen):
                self.assertLessEqual(low, initial)
                self.assertLess(initial, limit)

    @unittest.skipIf(tk is None, "Tk not installed")
    def test_drag_and_scale_each_layer(self):
        # Dispatch the same press, motion, scale handle and wheel events without an X server.
        app = Studio.__new__(Studio)
        app.canvas = Mock()
        app.pause = app.redraw = app._positions = Mock()
        app.select = lambda key: setattr(app, "selected", key)
        app.origin = (8, 14)
        app.view = SimpleNamespace(size=(1280, 720))
        for mode in ("bars", "ring"):
            for key in NAMES:
                app.layout = preset(mode)
                app.selected = key
                app.drag = None
                layer = app.layout.layers[key]
                x, y = round(layer.x*1280) + 8, round(layer.y*720) + 14
                if key in ("grid", "background", "particles", "glow"):
                    x, y = 74, 70
                if key == "spectrum" and mode == "ring":
                    x += 196
                app._press(SimpleNamespace(x=x, y=y, state=0))
                self.assertEqual(app.selected, key)
                old = (layer.x, layer.y)
                app._motion(SimpleNamespace(x=x-20, y=y-20))
                self.assertLess(layer.x, old[0])
                self.assertLess(layer.y, old[1])
                _, _, r, b = app.layout.bounds(key, app.view.size)
                scale = layer.scale
                app._press(SimpleNamespace(x=r+8, y=b+14, state=0))
                app._motion(SimpleNamespace(x=r-18, y=b-6))
                self.assertLess(layer.scale, scale)
                scale = layer.scale
                app._wheel(SimpleNamespace(num=4, delta=0))
                self.assertGreater(layer.scale, scale)
                app._press(SimpleNamespace(x=400, y=300, state=1))
                self.assertEqual(app.selected, key)


@unittest.skipIf(tk is None, "Tk not installed")
class DesktopTests(unittest.TestCase):
    def test_open_edit_seek_save_load_and_export(self):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(root.destroy)
        errors = []
        root.report_callback_exception = lambda *args: errors.append(args)
        with tempfile.TemporaryDirectory() as folder, \
                patch("krystallized.gui.messagebox.showerror") as failed, \
                patch("krystallized.gui.messagebox.showinfo"):
            path = Path(folder) / "双声道 桌面.wav"
            template = path.with_suffix(".json")
            write_demo(path, 1)
            editor = Studio(root, path)
            root.update()
            self.assertTrue(editor.canvas.winfo_ismapped())
            self.assertTrue(editor.cancel_btn.winfo_ismapped())
            self.assertTrue(editor.export_btn.winfo_ismapped())

            def wait_for_task():
                end = time.monotonic() + 30
                while editor.busy and time.monotonic() < end:
                    root.update()
                    time.sleep(.02)
                root.update()
                self.assertFalse(editor.busy)
                failed.assert_not_called()
                self.assertFalse(errors, errors)

            editor.open(path)
            wait_for_task()
            self.assertEqual(editor.title.get(), path.stem)
            editor.set_mode("ring")
            editor.select("cover")
            root.update()
            canvas = editor.canvas
            w, h = editor.view.size
            x = round(w*editor.layout.layers["cover"].x) + editor.origin[0]
            y = round(h*editor.layout.layers["cover"].y) + editor.origin[1]
            canvas.event_generate("<ButtonPress-1>", x=x, y=y)
            canvas.event_generate("<B1-Motion>", x=x+24, y=y)
            canvas.event_generate("<ButtonRelease-1>", x=x+24, y=y)
            root.update()
            self.assertAlmostEqual(editor.layout.layers["cover"].x, 330/1280 + 24/w)
            # Drive real Tk bindings, including obscured effects selected in the panel.
            for key in NAMES:
                editor.layer_buttons[key].invoke()
                layer = editor.layout.layers[key]
                start_x, start_scale = layer.x, layer.scale
                cx, cy = editor.origin[0] + w//2, editor.origin[1] + h//2
                canvas.event_generate("<ButtonPress-1>", x=cx, y=cy, state=1)
                canvas.event_generate("<B1-Motion>", x=cx+12, y=cy)
                canvas.event_generate("<ButtonRelease-1>", x=cx+12, y=cy)
                canvas.event_generate("<MouseWheel>", x=cx, y=cy, delta=120)
                root.update()
                self.assertAlmostEqual(layer.x, start_x + 12/w, msg=key)
                self.assertAlmostEqual(layer.scale, start_scale * 1.08, msg=key)
            editor._seek(SimpleNamespace(x=editor.timeline.winfo_width()/2))
            self.assertAlmostEqual(editor.position, .5)
            with patch("krystallized.gui.filedialog.asksaveasfilename", return_value=str(template)):
                editor.save_template()
            editor.reset()
            with patch("krystallized.gui.filedialog.askopenfilename", return_value=str(template)):
                editor.load_template()
            self.assertEqual(editor.layout, load_layout(template))
            if editor.project.ffmpeg:
                output = path.with_suffix(".mp4")
                editor.duration.set(".3")
                with patch("krystallized.gui.filedialog.asksaveasfilename", return_value=str(output)):
                    editor.export_dialog()
                wait_for_task()
                self.assertGreater(output.stat().st_size, 1000)
            self.assertFalse(errors, errors)
