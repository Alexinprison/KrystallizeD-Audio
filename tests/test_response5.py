"""Song-time mode switching, continuous control and migration of dense scores."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from krystallized.analysis import empty_analysis
from krystallized.camera_curve import drum_amplitude, events, level_curve
from krystallized.effects import Effects
from krystallized.layout import load_layout, preset, save_layout
from krystallized.media import Track
from krystallized.midi import MAX_NOTES
from krystallized.render import Renderer
from krystallized.response import BeatProgram
from krystallized.rhythm import BeatSettings, Segment, timed_analysis
from krystallized.scene_keys import sample_scene


class ResponseTests(unittest.TestCase):
    def test_switch_on_the_note_no_phantom_tails_and_no_seek_state(self):
        raw = replace(empty_analysis(100.), rms_db=np.full(6000, -12.))
        aa = timed_analysis(raw, BeatSettings("manual", 0., [Segment(0, 120)],
                                             onset_add=[.5, 11.95]))
        scene = preset()
        scene.response = .8
        fx = scene.fx = Effects(push_decay=.5, midi_events=(
            (6.95, 36, 127, .1), (7., 36, 16, .1), (7., 42, 64, .1), (11.6, 38, 127, .1)),
            scene_keys={"beat_source": [[0, "auto"], [.05, "sync"], [.07, "trigger"],
                                        [.09, "audio"], [.12, "auto"]]})
        renderer = Renderer(aa, Track("", "", None), scene, (160,90))
        expected = [(0., 0.), (.5, 1.), (5., 1.), (6.999999, 0.), (7., 64/127),
                    (9., .60), (11.75, .60), (12., 0.)]
        for t, value in [*expected, *reversed(expected)]:
            bass, response = renderer._envelope(t)
            self.assertAlmostEqual(response, .8*value, places=6)
            self.assertEqual(bass, response)
        self.assertEqual(sample_scene(scene, .07).fx.beat_source, "trigger")
        self.assertAlmostEqual(renderer.audio.pulse[420], 64/127)
        self.assertAlmostEqual(renderer.audio.pulse[540], .6)
        self.assertEqual(renderer.audio.pulse[720], 0.)
        self.assertEqual(renderer.audio.beat_strength[700], 0.)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "modes.json"
            save_layout(scene, path)
            self.assertEqual(load_layout(path).fx, fx)

    def test_midi_offset_removes_out_of_song_events_before_envelopes(self):
        audio = empty_analysis(3.)
        for attrs in (dict(midi_notes=(.025, 1., 3.05)),
                      dict(midi_events=((.025,36,127,.1), (1.,38,127,.1), (3.05,42,127,.1)))):
            fx = Effects(beat_source="trigger", midi_offset=-.05, **attrs)
            program = BeatProgram(audio, fx)
            np.testing.assert_allclose(events(audio, fx)[0], [.95])
            self.assertEqual(program.at(0., fx), 0.)
            self.assertEqual(program.view.pulse[0], 0.)
            self.assertEqual(program.at(.95, fx), 1.)

    def test_onset_edits_preserve_subframe_strengths_and_offsets(self):
        raw = empty_analysis(3.)
        raw.onset = raw.onset.copy()
        raw.onset[60] = .25
        aa = timed_analysis(raw, BeatSettings(offset=15., onset_add=[1.003]))
        times, weights = events(aa, Effects())
        np.testing.assert_allclose(times, [1.015, 1.018])
        np.testing.assert_allclose(weights, [.25, 1.])

    def test_meter_matches_render_even_with_fractional_offset_and_no_hits(self):
        rng = np.random.default_rng(381)
        raw = replace(empty_analysis(4.), rms_db=rng.uniform(-56., -2., 240))
        stem = replace(raw, rms_db=rng.uniform(-24., -1., 240))
        for offset in (-40., 38.):
            aa = timed_analysis(raw, BeatSettings(offset=offset), stem)
            for source in ("mix", "drums"):
                for tau in (0., .08):
                    fx = Effects(beat_source="audio", audio_source=source, push_smoothing=tau,
                                 push_attack=2., push_decay=3., push_curve=[[-18., .15], [0., .82]])
                    expected = [drum_amplitude(aa, fx, i/60) for i in range(240)]
                    np.testing.assert_allclose(level_curve(aa, fx), expected, atol=1.e-6)
                    np.testing.assert_allclose(BeatProgram(aa, fx).view.pulse, expected, atol=1.e-6)

    def test_largest_supported_midi_score_reopens_without_the_source_file(self):
        scene = preset()
        scene.fx.beat_source = "trigger"
        scene.fx.midi_events = tuple((i/480, 36, 112, .08) for i in range(MAX_NOTES))
        with TemporaryDirectory() as folder:
            path = Path(folder) / "long.json"
            save_layout(scene, path)
            self.assertLess(path.stat().st_size, 8_000_000)
            restored = load_layout(path)
            self.assertEqual(restored.fx.midi_events, scene.fx.midi_events)
            self.assertEqual(restored.fx.midi_notes, scene.fx.midi_notes)

    def test_legacy_midi_and_meter_and_invalid_modes(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "legacy.json"
            save_layout(preset(), path)
            doc = json.loads(path.read_text(encoding="utf8"))
            for old, camera, mode, division in (("downbeat","audio","sync","bar"),
                                                ("beat","audio","sync","1/4"),
                                                ("hybrid","trigger","trigger","1/4"),
                                                ("onset","audio","auto","1/4")):
                doc["fx"].update(beat_source=old, camera_mode=camera, midi_notes=[.1])
                path.write_text(json.dumps(doc), encoding="utf8")
                fx = load_layout(path).fx
                self.assertEqual((fx.beat_source, fx.sync_division), (mode, division))
        for value in ("onset", 1, None, []):
            with self.assertRaises(ValueError):
                Effects(scene_keys={"beat_source":[[.1, value]]}).validate()
