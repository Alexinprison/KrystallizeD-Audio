"""Integration points for reusable layers, timing maps and hand-drawn drums."""
from dataclasses import asdict, replace
import json
import sys
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image

from krystallized.catalog import first_mix, load_look, make, recipes, restyle
from krystallized.composition import KINDS, BLENDS, read_element
from krystallized.compositor import Compositor, _demo_features, modulate
from krystallized.gallery import store_look
from krystallized.layout import load_layout, save_layout, theme_preset
from krystallized.media import Track
from krystallized.preflight import _empty
from krystallized.rhythm import BeatSettings, Segment, settings_from, timed_analysis


class CompositionTests(unittest.TestCase):
    def test_catalog_and_interpolation(self):
        count=0
        for kind in KINDS:
            choices=list(recipes(kind))
            self.assertGreaterEqual(len(choices),8)
            count+=len(choices)
            for layer in choices:
                self.assertEqual(read_element(asdict(layer)),layer)
        self.assertGreaterEqual(count,115)
        item=make("spectrum","bars",x=.24)
        item.record(.2,item)
        item.record(.8,replace(item,x=.64,opacity=.32))
        self.assertAlmostEqual(item.pose(.5).x,.44)
        self.assertEqual(item.pose(.99).opacity,.32)
        other=restyle(item,make("spectrum","dots"),False)
        self.assertEqual(other.uid,item.uid)
        self.assertEqual(other.keys,item.keys)
        self.assertEqual(other.style,"dots")

    def test_layout_and_component_library(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            art=folder/"中文图标.png"
            Image.new('RGBA',(2,513),(47,186,90,200)).save(art)
            item=make("image","fit",image=str(art))
            look=store_look(folder/"library",item,"绿色")
            layout=theme_preset()
            layout.composition=first_mix()+[item]
            layout.composition[3].record(.33,layout.composition[3])
            path=folder/"layout.json"
            save_layout(layout,path)
            self.assertEqual(load_layout(path).composition,layout.composition)
            raw=json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(raw["composition"][-1]["image"],art.name)
            raw["composition"].append(raw["composition"][0])
            path.write_text(json.dumps(raw),encoding="utf-8")
            with self.assertRaises(ValueError):
                load_layout(path)
            art.unlink()
            copied=load_look(look)
            renderer=Compositor(_demo_features(),Track("Demo","Artist",None),(320,180),16.)
            self.assertEqual(renderer.thumbnail(copied).size,(320,180))

    def test_portable_image_paths_through_directory_alias(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "Long directory name"
            folder.mkdir()
            if sys.platform == "win32":
                # TEMP itself can also be an 8.3 alias on Windows runners.
                import ctypes
                buf = ctypes.create_unicode_buffer(32768)
                n = ctypes.windll.kernel32.GetShortPathNameW(str(folder), buf, len(buf))
                self.assertTrue(0 < n < len(buf))
                alias = Path(buf.value)
            else:
                alias = folder.parent / "alias"
                alias.symlink_to(folder, target_is_directory=True)
            art = alias / "背景.png"
            Image.new("RGB", (8, 8), "green").save(art)
            scene = theme_preset()
            scene.fx.background, scene.fx.image = "image", str(art.resolve())
            scene.composition = [make("image", "fit", image=str(art))]
            save_layout(scene, alias/"layout.json")
            raw = json.loads((folder/"layout.json").read_text(encoding="utf-8"))
            self.assertEqual(raw["fx"]["image"], art.name)
            self.assertEqual(raw["composition"][0]["image"], art.name)
            self.assertEqual(load_layout(folder/"layout.json"), scene)
            moved = folder.rename(folder.parent / "moved")
            reloaded = load_layout(moved/"layout.json")
            for image in (reloaded.fx.image, reloaded.composition[0].image):
                self.assertTrue(Path(image).samefile(moved/art.name))

    def test_composite_order_and_clipping(self):
        aa=_demo_features()
        view=Compositor(aa,Track("Song","Artist",None),(160,90),16.)
        layer=make("shape","rect",blend="normal",opacity=1.,color="#FF0000",color2="#FF0000",glow=0.)
        other=replace(layer,color="#00FF00",color2="#00FF00")
        def render(*layers):
            return np.asarray(view.render(layers,1.,60,.2,.2,None))
        self.assertFalse(render().any())
        self.assertEqual(render(layer,other)[45,80].tolist(),[0,255,0])
        self.assertEqual(render(other,layer)[45,80].tolist(),[255,0,0])
        for mode in BLENDS:
            test=replace(other,blend=mode,x=.02,y=.01,angle=37,scale=2.8)
            self.assertEqual(render(layer,test).shape,(90,160,3))
        self.assertFalse(render(replace(layer,visible=False)).any())


class TempoTests(unittest.TestCase):
    def test_long_grid_and_tempo_change(self):
        maps=BeatSettings('manual',-17,[Segment(.217,123.5),Segment(401.417,160.)])
        t=maps.grid(600.)
        self.assertAlmostEqual(t[800],.2+800*60/123.5)
        start=np.argmin(abs(t-401.4))
        self.assertAlmostEqual(t[start],401.4)
        self.assertAlmostEqual(t[start+10],401.4+3.75)
        self.assertEqual(maps.tempo_at(401.45),160.)
        self.assertEqual(maps.tempo_at(401.35),123.5)
        with self.assertRaises(ValueError):
            BeatSettings('manual',0,[Segment(1,120),Segment(1,90)]).validate()

    def test_saved_manual_drums_and_offsets(self):
        raw=_empty(2.)
        settings=BeatSettings("auto",50,[],True,-100,[(.25,"kick",.88),(.25,"hat",.5),(.75,"snare",.33)])
        loaded=settings_from(json.loads(json.dumps(asdict(settings))))
        features=timed_analysis(raw,loaded,raw)
        np.testing.assert_allclose(features.beat_times,[.20,.7])
        self.assertEqual(float(features.drum_pulse[9]), 0.)
        self.assertAlmostEqual(float(features.drum_pulse[12]),.88)
        self.assertAlmostEqual(float(features.beat_strength[12]),.88)
        independent=timed_analysis(raw,replace(settings,drums=False),raw)
        self.assertFalse(independent.beat.any())
        layer=make("cover","disc",driver="drums",target="opacity",opacity=.5,amount=.5)
        self.assertAlmostEqual(modulate(layer,independent,12,.20,0.).opacity,.94)
        # A hand-drawn event without measured PCM should not pulse the zoom.
        self.assertEqual(modulate(replace(layer,target="scale"),independent,12,.20,1.).scale,1.)
        self.assertIsNone(raw.drum_pulse)
        with self.assertRaises(ValueError):
            settings_from({"mode":"auto","hits":[[.1,"unknown",.6]]})
        with self.assertRaises(ValueError):
            settings_from({})
