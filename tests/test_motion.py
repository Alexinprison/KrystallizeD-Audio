"""Exercise the integrated animation pipeline, legacy layouts and frame queue."""
from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageChops

from krystallized.__main__ import main
from krystallized.analysis import analyze_pcm
from krystallized.effects import Effects, RANGES
from krystallized.layout import load_layout, preset, save_layout
from krystallized.media import Track, _ordered_frames
from krystallized.render import Renderer, _history
from krystallized.response import BeatProgram

SAMPLE = Path(__file__).resolve().parents[1] / "examples" / "Afterglow.wav"


class MotionTests(unittest.TestCase):
    def test_sub_band_envelope_and_smooth_release(self):
        t = np.arange(48000) / 24000
        kick = analyze_pcm(np.sin(2*np.pi*85*t) * (t < 1))
        whistle = analyze_pcm(np.sin(2*np.pi*4000*t))
        self.assertGreater(kick.bass[40], .97)
        self.assertLess(whistle.bass[40], .01)
        self.assertGreater(kick.bass[63], kick.bass[83])
        self.assertGreater(kick.beat_strength[0], .5)
        def release(decay):
            fx = Effects(beat_source="trigger", midi_notes=(4/60,), push_attack=.05, decay=decay)
            return BeatProgram(kick, fx).view.pulse
        pulse = release(.32)
        self.assertEqual(pulse[4], 0)
        self.assertGreater(pulse[7], .97)
        self.assertTrue((np.diff(pulse[7:]) <= 0).all())
        self.assertEqual(pulse[27], 0)
        self.assertGreater(release(.72)[23], pulse[23])

    def test_levels_limits_and_zero_switches(self):
        for key, (_, low, high) in RANGES.items():
            fx = Effects()
            for bad in (low-.1, high+.1, float("nan"), True):
                setattr(fx, key, bad)
                with self.assertRaises(ValueError, msg=key):
                    fx.validate()
            if (low, high) == (0, 1):
                setattr(fx, key, 0.)
                self.assertEqual(fx.amount(key), 0)
                setattr(fx, key, .75)
                amounts = []
                for fx.intensity in ("low", "medium", "high"):
                    amounts.append(fx.amount(key))
                self.assertEqual(amounts, sorted(amounts))
                if key != "tracking":
                    self.assertLess(amounts[0], amounts[1])
                    self.assertGreater(amounts[2], amounts[1])
                self.assertLessEqual(max(amounts), 1)
        fx = Effects()
        self.assertFalse(fx.safe_area_debug or fx.grain or fx.blur or fx.typewriter)

    def test_history_hold_and_trail_lengths(self):
        data = np.zeros((90, 64), np.float32)
        data[0, 20] = 1.
        fx = Effects(hold=.25, trail_time=.2)
        current, peaks, trail = _history(data, 9, 60, fx)
        self.assertFalse(current.any())
        self.assertEqual(peaks[20], 1.)
        self.assertTrue(0 < trail[20] < 1)
        self.assertFalse(_history(data, 14, 60, fx)[2].any())
        self.assertTrue(0 < _history(data, 20, 60, fx)[1][20] < 1)
        self.assertFalse(_history(data, 36, 60, fx)[1].any())
        fx.peaks = fx.trails = 0
        self.assertEqual(_history(data, 3, 60, fx)[1:], (None, None))

    def test_visual_contribution_and_reverse_seek(self):
        rng = np.random.default_rng(32)
        aa = analyze_pcm(rng.standard_normal(24000*3)*.12)
        aa.spectrum[:] = .16
        aa.spectrum[55] = 1
        aa.bass[:] = .85
        aa.onset[:] = 0
        aa.onset[57] = 1
        aa.onset_times = np.array([57/60])
        for style in ("bars", "ring"):
            layout = preset(style)
            fx = layout.fx
            fx.shutter, fx.blur, fx.grain = .08, .8, .5
            track = Track("音乐", "Test", None)
            renderer = Renderer(aa, track, layout, (640, 360))
            ref = renderer.frame(1.)
            for name in ("trails", "peaks", "cover_motion", "bass_scale", "grid", "particles",
                         "shake", "push", "bloom", "grain", "blur", "flash", "hue"):
                saved = getattr(fx, name)
                setattr(fx, name, 0.)
                self.assertIsNotNone(ImageChops.difference(ref, renderer.frame(1.)).getbbox(), name)
                setattr(fx, name, saved)
            renderer.frame(2.55)
            self.assertEqual(ref.tobytes(), renderer.frame(1.).tobytes())
            fx.text_scale = fx.text_rise = fx.intro = fx.outro = 0
            for name, layer in layout.layers.items():
                layer.visible = name == "title"
            fx.flash = fx.grain = fx.hue = fx.bloom = 0
            self.assertEqual(renderer.frame(1.).tobytes(), renderer.frame(2.4).tobytes())

    def test_migration_and_relative_background_file(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            target = folder / "theme.json"
            save_layout(preset(), target)
            data = json.loads(target.read_text("utf8"))
            data["version"] = 1
            data.pop("fx")
            data["layers"]["title"]["y"] = 181/720
            data["layers"]["progress"]["y"] = 608/720
            data["layers"]["artist"]["x"] = .122
            target.write_text(json.dumps(data))
            scene = load_layout(target)
            self.assertEqual(scene.layers["title"], preset().layers["title"])
            self.assertEqual(scene.layers["progress"], preset().layers["progress"])
            scene.set_align("center")
            self.assertEqual(scene.layers["title"].x, .5)
            self.assertEqual(scene.layers["artist"].x, .122)
            theme = folder / "主题"
            theme.mkdir()
            source = theme / "风景.png"
            Image.new("RGB", (24, 12), "green").save(source)
            scene.fx.background, scene.fx.image = "image", str(source)
            scene.fx.hold = .8
            save_layout(scene, target)
            self.assertEqual(json.loads(target.read_text("utf8"))["fx"]["image"], "主题/风景.png")
            self.assertEqual(load_layout(target), scene)
            source.unlink()
            with self.assertRaisesRegex(ValueError, "背景图片"):
                load_layout(target)

    def test_cli_safe_area_and_old_command(self):
        with tempfile.TemporaryDirectory() as root:
            plain, guides = [Path(root) / name for name in ("plain.png", "guides.png")]
            args = ["krystallized", "preview", str(SAMPLE)]
            for out, flags in [(plain, []), (guides, ["--layout", "left", "--bloom", ".38",
                    "--intensity", "medium", "--safe-area-debug", "--hold", ".24"])]:
                with patch.object(sys, "argv", args + [str(out), "--at", "3", *flags]), \
                     contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(main(), 0)
            with Image.open(plain) as a, Image.open(guides) as b:
                self.assertEqual(a.getpixel((12,12)), b.getpixel((12,12)))
                self.assertNotEqual(a.getpixel((640,360)), b.getpixel((640,360)))
                self.assertNotEqual(a.getpixel((100, int(.08*720))), b.getpixel((100, int(.08*720))))

    def test_parallel_export_stays_bounded_ordered_and_cancellable(self):
        started = []
        cancelled = False
        def check():
            if cancelled:
                raise InterruptedError
        def render(t):
            i = round(t*60)
            started.append(i)
            if i % 3 == 0:
                time.sleep(.001)
            return i
        frames = _ordered_frames((render,)*3, 36000, 60, check)
        for i in range(50):
            self.assertEqual(next(frames), i)
            self.assertLessEqual(max(started), i + 3)
        cancelled = True
        with self.assertRaises(InterruptedError):
            next(frames)
        self.assertLessEqual(len(started), 53)
        self.assertEqual(list(_ordered_frames((render,)*3, 2, 60, lambda: None)), [0, 1])
