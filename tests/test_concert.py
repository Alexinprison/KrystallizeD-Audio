"""Smoke-test concert scenes, including phrase and clipping boundaries."""
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from krystallized.demo import demo_features
from krystallized.atmosphere import Score
from krystallized.layout import load_layout, save_layout, theme_preset
from krystallized.media import Track
from krystallized.render import Renderer

EXAMPLES = Path(__file__).resolve().parents[1]/"examples"
THEMES = ("prism", "voltage", "eclipse", "sugar", "noir")


class ConcertTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.audio = demo_features()[0]

    def setUp(self):
        self.track = Track("ToiletCard", "Mameyudoufu", None)

    def render(self, scene, size=(384,216)):
        return Renderer(self.audio,self.track,scene,size)

    def test_templates_and_samples(self):
        rendered = []
        for key in THEMES:
            layout = load_layout(EXAMPLES/f"{key}.json")
            self.assertEqual(layout, theme_preset(key))
            r = self.render(layout)
            impact = np.asarray(r.frame(6.05))
            self.assertGreater(impact.std(), 26.)
            self.assertGreater(impact.mean(), np.asarray(r.frame(5.98)).mean())
            for t in (0., 1.5, 3.2, 320/60, 6.34, 14.17, self.audio.duration-.02):
                self.assertEqual(r.frame(t).size, r.size)
            np.testing.assert_array_equal(impact, np.asarray(r.frame(6.05)))
            rendered.append(impact)
        self.assertIsNone(self.track.cover)
        self.assertEqual(len(set(a.tobytes() for a in rendered)),len(THEMES))

    def test_cue_types_and_silence(self):
        a = self.audio
        s = Score(a)
        scene = theme_preset()
        for i in range(len(a.rms)):
            c = s.sample(a,i,np.float64(i/60),a.bass[i],a.pulse[i],scene.fx,1.)
            for k in ("contact","drive","age","lift","travel"):
                self.assertIs(type(getattr(c,k)),float,k)
        c = s.sample(a,363,6.05,0.,0.,scene.fx,0.)
        self.assertEqual(c.contact,0.)
        self.assertFalse(hasattr(c, "shock"))

    def test_crop_chinese_and_ring(self):
        self.track.title = "银河电台 · 远方与故乡"
        self.track.artist = "作曲家 / Orchestra"
        cover = Image.new("RGB",(440,312),(207,54,72))
        self.track.cover = cover
        for key in THEMES:
            layout = theme_preset(key)
            layout.switch_mode("ring")
            layout.set_align("center")
            self.assertAlmostEqual(layout.layers["cover"].scale,1.,places=3)
            r = self.render(layout,(320,180))
            r.frame(2.)
            frame = np.asarray(r.frame(5.95))
            self.assertGreater(int(frame[89,160,0]), int(frame[89,160,1])+80)
            layout.switch_mode("bars")
            for val in (.2,2.5):
                for layer in layout.layers.values():
                    layer.zoom(val)
                    layer.move(0.,1.)
                r.frame(6.05)
        self.assertEqual(cover.getpixel((10,10)),(207,54,72))

    def test_opener_and_custom_scene(self):
        with tempfile.TemporaryDirectory() as tmp:
            layout = theme_preset("voltage")
            imgfile = Path(tmp)/"玻璃.png"
            Image.new("RGB",(400,225),(90,15,204)).save(imgfile)
            layout.fx.image = str(imgfile)
            layout.fx.background = "image"
            layout.fx.trails = 0.
            layout.fx.peaks = 0.
            layout.layers["spectrum"].move(.17,.25)
            target = Path(tmp)/"模板.json"
            save_layout(layout, target)
            self.assertEqual(load_layout(target),layout)
            r = self.render(layout)
            intro = r.frame(1.5)
            layout.fx.opener = 0.
            self.assertNotEqual(intro.tobytes(),r.frame(1.5).tobytes())
            layout.layers["title"].visible = layout.layers["artist"].visible = False
            hidden = r.frame(1.5)
            layout.fx.opener = 4.
            self.assertEqual(hidden.tobytes(),r.frame(1.5).tobytes())


if __name__ == "__main__":
    unittest.main()
