"""Regression coverage for splitting 3.x instruments into editable components."""
from dataclasses import asdict, replace
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image

from krystallized.catalog import make, restyle, separate
from krystallized.composition import STYLES, new_id, read_element
from krystallized.compositor import _demo_features
from krystallized.layout import MODES, NAMES, THEMES, load_layout, save_layout, theme_preset
from krystallized.media import Track
from krystallized.render import Renderer


class FaithfulTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.audio = _demo_features()
        cls.track = Track("ToiletCard", "星际电台", None)

    def renderer(self, layout, size=(384,216)):
        return Renderer(self.audio, self.track, layout, size)

    def check_frames(self, layout, times, size=(384,216)):
        before = self.renderer(layout, size)
        layers = separate(layout)
        self.assertEqual(set(NAMES), {layer.native for layer in layers})
        for layer in layers:
            self.assertEqual(layer.box(size), layout.bounds(layer.native, size))
            self.assertEqual(read_element(asdict(layer)), layer)
        after = self.renderer(replace(layout, composition=layers), size)
        for t in times:
            with self.subTest(theme=layout.fx.theme, mode=layout.mode, t=t, size=size):
                np.testing.assert_array_equal(np.asarray(before.frame(t)), np.asarray(after.frame(t)))

    def test_rounding_at_preview_and_export_sizes(self):
        for theme in THEMES:
            for mode in MODES:
                for align in ("left", "center"):
                    layout = theme_preset(theme, mode, align)
                    for scale in (.2, .47, .74, .85, .99, 1., 1.025, 1.25, 2.33, 2.5):
                        for layer in layout.layers.values():
                            layer.scale = scale
                        for item in separate(layout):
                            for size in ((320,180), (1280,720), (1920,1080), (516,294)):
                                self.assertEqual(item.box(size), layout.bounds(item.native,size))

    def test_intro_transition_song_and_outro(self):
        for theme in THEMES:
            for mode in MODES:
                self.check_frames(theme_preset(theme, mode), (0, 1.54, 3.27, 6.05, self.audio.duration-.3, 5.33))

    def test_manual_layout_and_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            art = Path(tmp) / "玻璃画.png"
            Image.new("RGB", (80,90), (181,24,114)).save(art)
            for theme in THEMES:
                for mode in MODES:
                    layout = theme_preset(theme, mode, "center")
                    layout.response = 1.62
                    layout.palette = "ember"
                    layout.fx.blur = .57
                    layout.fx.drift = .72
                    layout.fx.background = "image"
                    layout.fx.image = str(art)
                    layout.layers["cover"].zoom(.93)
                    layout.layers["wave"].move(.45,.64)
                    layout.layers["spectrum"].zoom(1.55)
                    layout.layers["particles"].visible = False
                    layout.layers["artist"].visible = False
                    self.check_frames(layout, (3.32, 6.05), (514,289))

    def test_stack_editing_and_serialization(self):
        layout = theme_preset("eclipse")
        layout.composition = separate(layout)
        view = self.renderer(layout)
        by_key = {e.native:e for e in layout.composition}
        def frame():
            return view.frame(6.05).tobytes()
        initial = frame()
        for key in NAMES:
            layer = by_key[key]
            with self.subTest(key=key):
                layer.visible = False
                self.assertNotEqual(frame(), initial)
                layer.visible = True
        cover = by_key["cover"]
        cover.x,cover.y,cover.angle = .57,.42,18
        cover.driver,cover.target,cover.amount = "clock","scale",.13
        cover.record(.05,cover)
        cover.record(.65,replace(cover,x=.72,opacity=.35))
        moved = frame()
        self.assertNotEqual(initial,moved)
        layout.composition.append(replace(cover,uid=new_id(),keys=[],angle=-83))
        self.assertNotEqual(moved,frame())
        layout.composition.pop()
        self.assertEqual(moved,frame())
        block = make("shape","rect",width=1.4,height=1.4,opacity=1.)
        layout.composition.insert(0,block)
        self.assertEqual(moved,frame())
        layout.composition.append(layout.composition.pop(0))
        self.assertNotEqual(moved,frame())
        layout.composition.pop()
        layout.composition.remove(cover)
        layer = restyle(cover, make("cover","disc"))
        self.assertFalse(layer.native)
        layout.composition.append(layer)
        self.assertNotEqual(moved, frame())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"模板.json"
            save_layout(layout,path)
            loaded = load_layout(path)
            self.assertEqual(layout.composition,loaded.composition)
            self.assertEqual(frame(),self.renderer(loaded).frame(6.05).tobytes())

    def test_resize_ring_and_overlay_during_opener(self):
        layout = theme_preset("prism", "ring")
        layout.composition = separate(layout)
        items = {e.native: e for e in layout.composition}
        view = self.renderer(layout)
        initial = view.frame(6.05).tobytes()
        for key in ("cover", "spectrum"):
            layer = items[key]
            original = layer.height
            layer.height *= .66
            self.assertNotEqual(initial, view.frame(6.05).tobytes())
            layer.height = original
        self.assertEqual(initial,view.frame(6.05).tobytes())
        layout.composition.append(make("shape", "rect", color="#FF0000",
                                       color2="#FF0000", opacity=1., glow=0.))
        self.assertEqual(view.frame(1.62).getpixel((192,108)), (255,0,0))

    def test_extreme_cover_stays_bounded(self):
        layout = theme_preset("legacy")
        layout.composition = separate(layout)
        cover = next(e for e in layout.composition if e.native=="cover")
        cover.width = cover.height = 2.
        cover.scale = 3.
        view = self.renderer(layout,(640,360))
        self.assertEqual(view.frame(6.05).size,(640,360))
        self.assertLessEqual(view._pixels.shape[0]*view._pixels.shape[1],4_505_000)

    def test_reject_wrong_native_kind(self):
        with self.assertRaises(ValueError):
            read_element(asdict(replace(make("text"),native="grid")))
        self.assertNotIn("ripple",STYLES["light"])


if __name__ == "__main__":
    unittest.main()
