"""MIDI timing, manual camera parameters, templates and real renderer paths."""
from dataclasses import replace
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from krystallized.__main__ import _parser, _run
from krystallized.analysis import analyze_pcm
from krystallized.camera_curve import camera_amplitude, drum_amplitude, trigger_amplitude
from krystallized.catalog import first_mix, separate
from krystallized.effects import Effects
from krystallized.layout import load_layout, save_layout, theme_preset
from krystallized.media import Track
from krystallized.medley import Medley
from krystallized.midi import read_midi
from krystallized.render import Renderer
from krystallized.scene import _camera


MIDI = Path(__file__).resolve().parents[1] / "examples/Camera.mid"


class TriggerTests(unittest.TestCase):
    def test_audio_is_independent_of_midi_envelope_and_scene_decay(self):
        fx = Effects(push=1., push_attack=.1, push_sustain=.15, push_decay=.2,
                     decay=.9, midi_notes=(1.,), midi_offset=.017)
        db = np.full(120, -120.)
        db[60] = 0.
        aa = SimpleNamespace(drum_db=db, fps=60, drum_delay=.017)
        for t, expected in ((.9, 0), (1., 0), (1.05, .5), (1.1, 1), (1.2, 1),
                            (1.25, 1), (1.35, .5), (1.45, 0), (1.6, 0)):
            self.assertEqual(drum_amplitude(aa, replace(fx, push_smoothing=0.), t+.017), float(t==1.))
            self.assertAlmostEqual(trigger_amplitude(fx, t+.017), expected)
        self.assertEqual(fx.decay, .9)
        self.assertEqual(trigger_amplitude(replace(fx, push_attack=0., midi_offset=-.1), .9), 1.)
        self.assertEqual(trigger_amplitude(replace(fx, push_attack=0.), 1.01699), 0.)

    def test_dense_notes_match_max_of_individual_hits_for_arbitrary_seeks(self):
        rng = np.random.default_rng(440)
        notes = tuple(sorted(rng.uniform(.15, 2., 53).tolist()))
        for attack in (0., .17):
            fx = Effects(beat_source="trigger", midi_notes=notes, midi_offset=-.071,
                         push_attack=attack, push_sustain=.013, decay=.08)
            def one(age):
                if age < 0:
                    return 0.
                if age < attack:
                    return .5 - .5*math.cos(math.pi*age/attack)
                elapsed = max(0., age - attack - .013)
                return .5 + .5*math.cos(math.pi*min(1., elapsed/.08))
            for t in rng.uniform(0., 2.5, 400):
                expected = max(one(t+.071-note) for note in notes)
                self.assertAlmostEqual(trigger_amplitude(fx, t), expected)

    def test_midi_overrides_mix_and_drum_even_at_first_frame(self):
        aa = SimpleNamespace(drum_db=np.zeros(140), fps=60, drum_delay=0.)
        fx = Effects(beat_source="trigger", midi_notes=(0., 1.2), shake=0., push=1.)
        def zoom(t, settings):
            value = camera_amplitude(aa, settings, t)
            return _camera((320,180), settings, t, value, value)[2]
        self.assertEqual(zoom(0., fx), 1.035)
        self.assertEqual(zoom(1., fx), 1.)
        self.assertEqual(zoom(1.2, fx), 1.035)
        self.assertEqual(zoom(1., replace(fx, beat_source="audio")), 1.035)

    def test_all_layouts_and_medley_honor_trigger_without_stem(self):
        audio = analyze_pcm(np.zeros(24000*8))
        track = Track("Key", "Player", None)
        size = (320, 180)
        layout = theme_preset("prism")
        layout.fx = replace(layout.fx, beat_source="trigger", midi_notes=(4.,),
                            push=1., push_sustain=.04, push_decay=.2, intensity="low")
        for layers in (None, separate(layout), first_mix()):
            scene = replace(layout, composition=layers)
            on = Renderer(audio, track, scene, size)
            off = Renderer(audio, track, replace(scene, fx=replace(scene.fx, push=0.)), size)
            hit = on.frame(4.).tobytes()
            self.assertNotEqual(hit, off.frame(4.).tobytes())
            for t in (4.35, 3.98):
                self.assertEqual(on.frame(t).tobytes(), off.frame(t).tobytes())
            self.assertEqual(hit, on.frame(4.).tobytes())
        audio.rms[:] = .5
        reel = Medley(audio, track, size, camera=layout.fx)
        self.assertGreater(len(reel.renderers), 1)
        for view in reel.renderers.values():
            fx = view.layout.fx
            self.assertEqual(fx.beat_source, "trigger")
            self.assertAlmostEqual(fx.amount("push"), .52)
            self.assertAlmostEqual(trigger_amplitude(fx, 4.14), .5)

    def test_cli_and_json_preserve_timing_without_source_file(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            source = root/"打击乐.mid"
            source.write_bytes(MIDI.read_bytes())
            args = _parser().parse_args(["preview", "input.wav", str(root/"frame.png"),
                                         "--camera-midi", str(source), "--midi-offset", "-27",
                                         "--push-attack", ".12", "--push-sustain", ".021",
                                         "--push-decay", ".3", "--push", ".92"])
            with patch("krystallized.__main__.Project.open"), patch("krystallized.__main__._timing"), \
                    patch("krystallized.__main__.Renderer") as renderer:
                _run(args)
                scene = renderer.call_args.args[2]
            source.unlink()
            path = root/"模板.json"
            save_layout(scene, path)
            self.assertNotIn(str(root), path.read_text(encoding="utf-8"))
            fx = load_layout(path).fx
            self.assertEqual(scene.fx, fx)
            self.assertEqual(fx.beat_source, "trigger")
            self.assertEqual(fx.midi_notes, read_midi(MIDI))
            self.assertEqual(len(fx.midi_notes), 40)
            self.assertEqual(fx.midi_name, source.name)
            self.assertEqual(fx.push, .92)
            self.assertAlmostEqual(trigger_amplitude(fx, .06), .5*112/127)
            self.assertAlmostEqual(trigger_amplitude(fx, .291), .5*112/127)
            raw = json.loads(path.read_text(encoding="utf-8"))
            raw["fx"]["midi_notes"] = [3, 2]
            path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "MIDI"):
                load_layout(path)

    def test_invalid_template_and_missing_midi(self):
        for bad in ({"beat_source":"other"}, {"midi_events":[(.1,36,128,1.)]}, {"midi_notes":[True]},
                    {"midi_notes":[float("inf")]}, {"midi_notes":[-1.]}, {"midi_notes":[.1,.1]},
                    {"midi_name":42}, {"midi_offset":-61}, {"push_attack":2.01}, {"push_decay":0},
                    {"push_sustain":float("nan")}, {"push_sustain":-1}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                Effects(**bad).validate()
        args = _parser().parse_args(["preview", "song.wav", "unused.png", "--midi", "missing.mid"])
        with patch("krystallized.__main__.Project.open"), patch("krystallized.__main__._timing"), \
                self.assertRaisesRegex(ValueError, "MIDI"):
            _run(args)
