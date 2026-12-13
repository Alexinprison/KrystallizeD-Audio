"""5.1 colour controls, local type and transparent photo framing."""
from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from krystallized.background import frame_media
from krystallized.catalog import make, separate
from krystallized.color_grade import DEFAULTS, grade_array, grade_image
from krystallized.compositor import Compositor
from krystallized.demo import demo_features
from krystallized.effects import Effects
from krystallized.layout import load_layout, save_layout, theme_preset
from krystallized.media import Track
from krystallized.medley import Medley
from krystallized.render import Renderer, grade
from krystallized.typography import FONTS

FONT = str(FONTS / "IBMPlexMono-Medium.ttf")


class ColourTests(unittest.TestCase):
    def test_channels_hue_alpha_and_identity(self):
        image = Image.new("RGBA", (3, 2), (80, 40, 20, 75))
        self.assertIs(grade_image(image, DEFAULTS), image)
        self.assertEqual(grade_image(image, {"r": 2, "g": 0}).getpixel((0, 0)), (160, 0, 20, 75))
        gray = grade_image(image, {"hue": -80, "saturation": 0})
        self.assertEqual(gray.getpixel((0, 0)), (47, 47, 47, 75))
        self.assertEqual(grade_image(image, {"brightness": 0}).getpixel((0, 0)), (0, 0, 0, 75))
        self.assertEqual(image.getpixel((0, 0)), (80, 40, 20, 75))
        muted = grade_array(np.asarray(image), {"hue": 130})
        self.assertEqual(muted.dtype, np.uint8)
        self.assertEqual(muted[0, 0, 3], 75)
        self.assertFalse(np.array_equal(muted, np.asarray(image)))

    def test_scene_and_final_grades_compose_before_clipping(self):
        image = Image.new("RGB", (1, 1), (200, 40, 20))
        fx = Effects(brightness=2, motion_grade={"r": .5, "b": .5})
        self.assertEqual(grade(image, fx).getpixel((0, 0)), (200, 80, 20))

    def test_defaults_keep_older_json_and_custom_values_round_trip(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "模板.json"
            scene = theme_preset()
            scene.fx.motion_grade = DEFAULTS.copy()
            save_layout(scene, path)
            config = json.loads(path.read_text(encoding="utf-8"))
            self.assertFalse(set(config["fx"]) & {
                "cover_grade", "background_grade", "motion_grade", "title_font", "artist_font"})
            scene.fx.motion_grade = {"brightness": .57, "contrast": 1., "saturation": 0}
            scene.fx.cover_grade = {"r": 2}
            scene.fx.background_grade = {"hue": -180}
            scene.fx.title_font, scene.fx.artist_font = FONT, str(Path(tmp) / "missing.ttc")
            save_layout(scene, path)
            scene.fx.motion_grade.pop("contrast")
            self.assertEqual(load_layout(path), scene)

    def test_reject_invalid_parameters(self):
        for invalid in (None, [], {"r": False}, {"g": -1}, {"b": 2.1}, {"hue": 181},
                        {"brightness": float("nan")}, {"opacity": 1}, {"r": "1"}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Effects(cover_grade=invalid).validate()
        for invalid in (None, 1, "music.mp3", "x\0.ttf", "//server/font.ttf"):
            with self.subTest(font=invalid), self.assertRaises(ValueError):
                Effects(artist_font=invalid).validate()


@patch.dict(os.environ, {"KRYSTALLIZED_FONT": ""})
class RenderingTests(unittest.TestCase):
    size = (384, 216)

    @classmethod
    def setUpClass(cls):
        cls.audio = demo_features()[0]
        cls.track = Track("Afterglow", "Pink Radio", Image.new("RGB", (100, 100), (202, 117, 52)))

    def renderer(self, layout):
        r = Renderer(self.audio, self.track, layout, self.size)
        self.addCleanup(r.close)
        return r

    def test_foreground_grade_does_not_recolour_album_background(self):
        for theme in ("legacy", "noir", "eclipse"):
            scene = theme_preset(theme)
            scene.fx.background = "cover"
            scene.layers["cover"].visible = False
            r = self.renderer(scene)
            initial = r.frame(6.)
            scene.fx.cover_grade["r"] = 0
            self.assertEqual(r.frame(6.), initial, theme)
            scene.fx.background_grade["r"] = 0
            self.assertNotEqual(r.frame(6.), initial, theme)
            scene.fx.background_grade.clear()
            self.assertEqual(r.frame(6.), initial, theme)
            scene.layers["cover"].visible = True
            tinted = r.frame(6.)
            scene.fx.cover_grade.clear()
            self.assertNotEqual(r.frame(6.), tinted, theme)

    def test_layered_native_and_flat_themes_match_with_grades_and_local_fonts(self):
        scene = theme_preset("prism")
        scene.fx.title_font = FONT
        scene.fx.artist_font = FONT
        scene.fx.background_grade = {"saturation": .2, "brightness": 1.4}
        scene.fx.cover_grade = {"hue": 32}
        scene.fx.motion_grade = {"b": .4}
        flat = self.renderer(scene)
        layered = self.renderer(replace(scene, composition=separate(scene)))
        for at in (1., 6.):
            expected = flat.frame(at)
            self.assertEqual(layered.frame(at), expected)
            scene.fx.title_font = scene.fx.artist_font = ""
            self.assertNotEqual(flat.frame(at), expected)
            scene.fx.title_font = scene.fx.artist_font = FONT

    def test_free_and_mixed_layer_stacks_pick_up_changes_without_reload(self):
        for mixed in (False, True):
            scene = theme_preset("legacy")
            native = [separate(scene)[-1]] if mixed else []
            scene.composition = [make("background", "solid", color="#182D46"), make("cover", "square"),
                                 make("text", "title", y=.2), make("text", "artist", y=.75),
                                 *native]
            r = self.renderer(scene)
            initial = r.frame(6.)
            for name in ("title_font", "artist_font"):
                setattr(scene.fx, name, FONT)
                self.assertNotEqual(initial, r.frame(6.), (mixed, name))
                setattr(scene.fx, name, "missing-5.1.ttf")
                self.assertEqual(initial, r.frame(6.), (mixed, name))
            for controls in (scene.fx.cover_grade, scene.fx.background_grade):
                controls["brightness"] = 0
                self.assertNotEqual(initial, r.frame(6.), mixed)
                controls.clear()
            scene.fx.motion_grade = {"g": .5}
            self.assertEqual(r.frame(6.), grade_image(initial, scene.fx.motion_grade))

    def test_medley_grades_after_transition_only_once(self):
        fx = Effects(background_grade={"r": .75}, cover_grade={"g": .25},
                     motion_grade={"b": .5}, title_font=FONT)
        reel = Medley(self.audio, self.track, self.size, camera=fx)
        self.addCleanup(reel.close)
        for shot in reel.renderers.values():
            self.assertEqual(shot.layout.fx.title_font, FONT)
            self.assertEqual(shot.layout.fx.cover_grade, fx.cover_grade)
            self.assertEqual(shot.layout.fx.background_grade, fx.background_grade)
            self.assertFalse(shot.layout.fx.motion_grade)
        t = reel.cuts[0]
        self.assertEqual(reel.frame(t), grade_image(reel._cut_frame(t), fx.motion_grade))

    def test_photo_framing_keeps_alpha_and_refreshes_cached_tiles(self):
        art = Image.new("RGBA", (400, 100), (240, 10, 10, 127))
        art.paste((10, 10, 240, 255), (200, 0, 400, 100))
        fit = frame_media(art, (100, 100), media_fit="fit", preserve_alpha=True)
        self.assertEqual(fit.getpixel((15, 50))[3], 127)
        self.assertEqual(fit.getpixel((15, 1))[3], 0)
        stack = Compositor(self.audio, self.track, self.size, self.audio.duration)
        self.addCleanup(stack.video.close)
        layer = make("image", "fill", media_x=0., glow=0., media_zoom=2.)
        def sample():
            pixels, mask = stack.tile(layer, (100, 100), 0, 0., 0., 0., art, None)
            return tuple(pixels[50, 50]), mask[50, 50]
        self.assertEqual(sample(), ((120, 5, 5), 127))
        layer.media_x = 1.
        self.assertEqual(sample(), ((10, 10, 240), 255))
