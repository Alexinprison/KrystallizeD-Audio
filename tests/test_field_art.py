"""The stage materials must be safe to stack, scale and scrub independently."""
from dataclasses import replace
import unittest

import numpy as np
from PIL import Image

from krystallized.composition import Element, STYLES
from krystallized.field_art import FieldArt


KINDS = ("background", "light", "particles")


class FieldArtTests(unittest.TestCase):
    def setUp(self):
        self.field = FieldArt()
        # Distinct vertical bands reveal changes in framing and image caching.
        rgb = np.zeros((55,93,4), np.uint8)
        rgb[:,::2,:3] = (21,230,94)
        rgb[:,3::6,:3] = (250,57,99)
        rgb[:,:,3] = 255
        self.art = Image.fromarray(rgb)

    def render(self, layer, size=(271,153), t=3.4, hit=.35):
        return self.field.draw(layer, size, t, .82*t, hit, hit, self.art)

    def test_sizing_and_seek(self):
        for kind in KINDS:
            for style in STYLES[kind]:
                with self.subTest(kind=kind, style=style):
                    layer = Element(kind,style)
                    frame = self.render(layer)
                    self.assertEqual(frame.shape, (153,271,3))
                    self.assertEqual(frame.dtype, np.uint8)
                    self.assertGreater(frame.max(), 0)
                    for size in ((1,1),(2,177),(99,31)):
                        other = self.render(layer,size,t=9.)
                        self.assertEqual(other.shape, (size[1],size[0],3))
                    np.testing.assert_array_equal(self.render(layer),frame)

    def test_colour_motion_and_freeze(self):
        for kind,style in (("background","silk"),("light","beam"),("particles","rain")):
            layer = Element(kind,style)
            initial = self.render(layer)
            for other in (self.render(layer,t=7.), self.render(layer,hit=.96),
                          self.render(replace(layer,color="#F96325")),
                          self.render(replace(layer,color2="#229531"))):
                self.assertFalse(np.array_equal(initial,other))
            frozen = replace(layer,gain=0.)
            np.testing.assert_array_equal(self.render(frozen,t=0.), self.render(frozen,t=18.))

    def test_plates_are_independent(self):
        layer = Element("background","image",thickness=1.,smooth=0.,glow=0.,gain=0.)
        original = np.asarray(self.art)
        restored = self.render(layer,self.art.size)
        np.testing.assert_array_equal(restored,original[:,:,:3])
        restored[:] = 0
        second = Image.new("RGBA",self.art.size,(255,10,24,0))
        other = self.field.draw(layer,self.art.size,0.,0.,0.,0.,second)
        self.assertFalse(other.any())
        np.testing.assert_array_equal(original, np.asarray(self.art))
        np.testing.assert_array_equal(self.render(layer,self.art.size),original[:,:,:3])
        solid = Element("background","solid",color="#254F8A",thickness=1.)
        self.assertTrue((self.render(solid)==(37,79,138)).all())

    def test_independent_controls(self):
        light = Element("light","halo",glow=0.)
        self.assertFalse(self.render(light).any())
        for kind,style in (("particles","snow"),("light","curtain"),("background","aurora")):
            layer = Element(kind,style)
            base = self.render(layer)
            for key in ("thickness","smooth","glow"):
                with self.subTest(style=style, control=key):
                    changed = self.render(replace(layer,**{key:1.}))
                    self.assertFalse(np.array_equal(changed,base))
        layer = Element("particles","stars",count=8)
        self.assertGreater(self.render(replace(layer,count=180)).sum(),self.render(layer).sum())


if __name__ == "__main__":
    unittest.main()
