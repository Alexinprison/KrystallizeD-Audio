"""Exercise mixed beat sources and seekable level-to-camera mappings."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from krystallized.__main__ import _parser, _timing
from krystallized.analysis import analyze_pcm
from krystallized.camera_curve import camera_amplitude, drum_amplitude, meter_db
from krystallized.catalog import make
from krystallized.compositor import modulate
from krystallized.effects import Effects
from krystallized.layout import load_layout, preset, save_layout
from krystallized.media import Track
from krystallized.medley import Medley
from krystallized.project import Project
from krystallized.render import Renderer
from krystallized.rhythm import BeatSettings, Segment, settings_from, timed_analysis
from krystallized.scene import _camera


class AudioResponseTests(unittest.TestCase):
    def test_detection_survives_stationary_bleed_and_rejects_sustained_level(self):
        t = np.arange(8*24000)/24000
        noise = .08*np.random.default_rng(14).normal(size=len(t))
        quiet = analyze_pcm(noise)
        self.assertFalse(quiet.beat.any())
        self.assertFalse(quiet.downbeat.any())
        self.assertFalse(quiet.onset[3:-3].any())
        drums = .75*np.exp(-48*(t % .5))*np.sin(2*np.pi*110*t)
        mixed = analyze_pcm(drums+noise)
        self.assertAlmostEqual(mixed.bpm, 120, delta=1)
        np.testing.assert_allclose(mixed.onset_times, np.arange(16)/2, atol=1/60)
        np.testing.assert_allclose(mixed.downbeat_times, np.arange(4)*2, atol=1/60)
        self.assertTrue(np.all(mixed.beat[mixed.downbeat]))
        self.assertTrue(np.all(np.diff(mixed.downbeat_times) > .75))
        steady = replace(quiet, drum_db=np.zeros(len(quiet.rms)))
        for mode in ("onset", "downbeat"):
            self.assertEqual(camera_amplitude(steady, Effects(camera_mode=mode), 3.), 0.)

    def test_slow_syncopation_keeps_offbeats_but_counts_only_the_grid(self):
        from tools.benchmark_beats import song
        for tempo in (72, 132.3):
            with self.subTest(bpm=tempo):
                signal, grid = song(tempo, .2739, "sync", 41)
                measured = analyze_pcm(signal)
                np.testing.assert_allclose(measured.beat_times, grid, atol=.025)
                self.assertGreater(len(measured.onset_times), len(grid))
                self.assertAlmostEqual(measured.bpm, tempo, delta=.1)

    def test_final_fill_before_a_cut_is_an_onset_not_a_new_quarter(self):
        from unittest.mock import patch
        from tools.benchmark_beats import song
        signal, grid = song(150, .2, "sync", 17)
        # Simulate a tracker predicting an extra quarter on the final fill.
        logits = np.full((round(len(signal)/480), 2), -10.)
        ticks = np.rint(np.r_[grid, grid[-1]+.3] * 50).astype(int)
        logits[ticks, 0] = 1.
        with patch("krystallized.analysis.Network.finish", return_value=logits):
            measured = analyze_pcm(signal)
        np.testing.assert_allclose(measured.beat_times, grid, atol=.025)
        self.assertTrue(np.any(measured.onset_times > grid[-1]+.2))

    def test_quiet_subdivisions_require_consensus_and_a_stable_tempo(self):
        from krystallized.rhythm import _subdivided
        grid = np.arange(0, 800, 50)
        model = np.arange(0, 800, 25)
        rms = np.zeros(800)
        rms[model] = 1.
        self.assertFalse(_subdivided(grid, model, rms))
        rms[model[1::2]] = .28
        self.assertTrue(_subdivided(grid, model, rms))
        self.assertFalse(_subdivided(grid, model+12, rms))
        grid[8:] -= 10
        self.assertFalse(_subdivided(grid, model, rms))

    def test_meter_detection_with_anacrusis_and_no_downbeat_logits(self):
        from unittest.mock import patch
        t = np.arange(8*24000)/24000
        kicks = .75*np.exp(-48*(t % .5))*np.sin(2*np.pi*100*t)
        with patch("krystallized.analysis.Network.finish", return_value=None):
            for meter, lead in ((3, 1), (4, 2)):
                mix = kicks*np.where((t//.5)%meter==lead, 1., .5)
                measured = analyze_pcm(mix)
                expected = np.arange(lead, 16, meter)/2
                np.testing.assert_allclose(measured.downbeat_times, expected, atol=1/60)

    def test_meter_resets_each_segment_and_offsets_do_not_double_shift(self):
        mix = analyze_pcm(np.zeros(24000*6))
        stem = analyze_pcm(np.r_[np.zeros(24000), np.ones(400), np.zeros(24000*4)])
        stem = replace(stem, onset=np.zeros(len(stem.rms), np.float32))
        stem.onset[60] = .9
        cfg = BeatSettings("manual", -30, [Segment(.1, 120), Segment(2.1, 90)],
                           drums=True, drum_offset=175., beats_per_bar=3)
        a = timed_analysis(mix, cfg, stem)
        np.testing.assert_allclose(a.downbeat_times, [.07, 1.57, 2.07, 4.07])
        np.testing.assert_allclose(a.onset_times, [.97])
        self.assertAlmostEqual(a.onset[58], .9)
        self.assertAlmostEqual(meter_db(a, .97), 0.)
        self.assertTrue(a.downbeat[4] and a.downbeat[94] and a.downbeat[124])
        self.assertTrue(a.beat[34] and not a.downbeat[34])
        self.assertGreater(a.beat_strength[4], a.beat_strength[34])
        self.assertGreater(a.beat_strength[58], a.beat_strength[34])
        self.assertFalse(a.downbeat[-1])
        negative = timed_analysis(mix, replace(cfg, offset=-200.), stem)
        self.assertAlmostEqual(negative.downbeat_times[0], 1.4)
        self.assertEqual(settings_from({"mode":"auto"}).beats_per_bar, 4)
        for bad in (1, True, 3.5, 13):
            with self.assertRaises(ValueError):
                replace(cfg, beats_per_bar=bad).validate()

    def test_hand_drawn_velocities_override_manual_grid_accents(self):
        source = analyze_pcm(np.zeros(24000*4))
        hits = [(0., "kick", .3), (.25, "hat", .72), (.5, "snare", .2)]
        timing = BeatSettings("manual", 0, [Segment(0, 120.)], drums=True, hits=hits)
        aa = timed_analysis(source, timing, source)
        np.testing.assert_allclose(aa.beat_strength[[0, 15, 30]], [.3, .72, .2])
        np.testing.assert_allclose(aa.onset[[0, 15, 30]], [.3, .72, .2])
        np.testing.assert_allclose(aa.downbeat_times, [0., 2.])
        self.assertGreater(aa.beat_strength[120], aa.beat_strength[60])

    def test_auto_offsets_shift_both_downbeat_and_onset_without_mutating_mix(self):
        mix = analyze_pcm(np.zeros(24000*2))
        mix.beat[15] = mix.downbeat[15] = True
        mix.beat_times = mix.downbeat_times = np.array([.25])
        mix.onset[30] = .75
        adjusted = timed_analysis(mix, BeatSettings(offset=100))
        self.assertTrue(adjusted.downbeat[21] and not adjusted.downbeat[15])
        self.assertEqual(adjusted.onset[36], .75)
        self.assertTrue(mix.downbeat[15] and not mix.downbeat[21])
        self.assertEqual(mix.onset[30], .75)
        for kind, when in (("onset", .6), ("downbeat", .35)):
            fx = Effects(camera_mode=kind, push=1., push_decay=.1)
            self.assertEqual(camera_amplitude(adjusted, fx, when), 1.)
            self.assertEqual(camera_amplitude(adjusted, fx, when-.01), 0.)
            self.assertEqual(_camera((320,180), fx, when, 0., 0., adjusted)[2], 1.035)

    def test_beat_source_filters_render_response_and_preserves_tempo(self):
        raw = analyze_pcm(np.zeros(24000*3))
        raw.onset[45] = .85
        aa = timed_analysis(raw, BeatSettings("manual", 0, [Segment(0,120)]))
        scene = preset()
        renderer = Renderer(aa, Track("Song", "Artist", None), scene, (320,180))
        for source, indices in [("downbeat", [0,120]), ("onset", [45]),
                                ("beat", [0,30,60,90,120,150])]:
            scene.fx.beat_source = source
            renderer.frame(.5)
            np.testing.assert_array_equal(np.flatnonzero(renderer.audio.beat_strength), indices)
            np.testing.assert_array_equal(renderer.audio.beat_times, aa.beat_times)
        scene.fx.beat_source = "hybrid"
        renderer.frame(.5)
        self.assertIs(renderer.audio, aa)
        for kind, i in (("downbeat",120),("onset",45)):
            layer=make("cover","disc",driver=kind,target="scale",amount=.5)
            self.assertGreater(modulate(layer, aa, i, i/60, 0.).scale, 1.)
            self.assertEqual(modulate(layer, aa, i+5, (i+5)/60, 1.).scale, 1.)

    def test_level_mapping_smooths_curve_output_not_gate_trigger_or_db(self):
        audio = analyze_pcm(np.zeros(24000*2))
        audio.rms_db[30:60] = -12.
        audio.rms_db[60:75] = -24.
        fx = Effects(push=1., push_attack=.2, push_sustain=.6, push_decay=2., push_smoothing=0.)
        for t, expected in ((.5,.60),(.7,.60),(1.,.12),(1.25,0.)):
            self.assertAlmostEqual(camera_amplitude(audio,fx,t), expected)
            self.assertAlmostEqual(_camera((320,180),fx,t,1.,1.,audio)[2], 1+.035*expected)
        smoothed = replace(fx, push_smoothing=.05)
        first = drum_amplitude(audio, smoothed, .5)
        self.assertGreater(first, 0.)
        self.assertLess(first, .6)
        self.assertLess(drum_amplitude(audio, replace(fx,push_smoothing=.2),.5), first)
        self.assertAlmostEqual(drum_amplitude(audio, smoothed, .95), .6)
        self.assertGreater(drum_amplitude(audio, smoothed, 1.), .12)
        self.assertAlmostEqual(drum_amplitude(audio, smoothed, 1.6), 0.)
        self.assertEqual(drum_amplitude(audio, smoothed, .5), first)
        layer = make("cover","disc",driver="level",target="scale",amount=.5)
        self.assertAlmostEqual(modulate(layer, audio, 30, .5, 0., smoothed).scale, 1+.5*first)
        for bad in (-.001, 1.01, float("nan"), True):
            with self.assertRaises(ValueError):
                replace(fx, push_smoothing=bad).validate()

    def test_cli_bar_settings_and_json_medley(self):
        args = _parser().parse_args(["preview","in.wav","test.png","--bpm","120",
                                     "--beats-per-bar","3","--beat-source","onset",
                                     "--camera-mode","downbeat","--push-smoothing",".09"])
        track = Track("Song", "Artist", None)
        song = Project(Path("in.wav"),track,analyze_pcm(np.zeros(24000*4)),None)
        _timing(song,args)
        np.testing.assert_allclose(song.analysis.downbeat_times,[0.,1.5,3.])
        scene = preset()
        scene.fx = replace(scene.fx, camera_mode=args.camera_mode, beat_source=args.beat_source,
                           push_smoothing=args.push_smoothing)
        with TemporaryDirectory() as folder:
            path=Path(folder)/"rhythm.json"
            save_layout(scene,path)
            restored = load_layout(path).fx
        self.assertEqual(restored,scene.fx)
        reel=Medley(song.analysis, track, (320,180), camera=restored)
        for renderer in reel.renderers.values():
            fx = renderer.layout.fx
            self.assertEqual((fx.camera_mode, fx.beat_source, fx.push_smoothing),
                             ("downbeat","onset",.09))

    def test_independent_stem_scale_tracks_aligned_level_while_camera_follows_mix(self):
        mix = analyze_pcm(np.zeros(72000))
        stem = analyze_pcm(np.zeros(48000))
        stem.rms_db[30:90] = -12.
        mix.rms_db[90:] = -24.
        fx = Effects(push=1., push_smoothing=0.)
        layer = make("cover","disc",driver="drums",target="scale",amount=.5)
        settings = BeatSettings(drums=False, offset=100, drum_offset=250)
        aa = timed_analysis(mix, settings, stem)
        self.assertIsNone(aa.drum_db)
        self.assertIs(aa.rms_db, mix.rms_db)
        self.assertFalse(aa.drum_pulse.any())
        for t, drum, camera in ((.5, 0., 0.), (.6, .6, 0.), (1.5, .6, 0.), (2.5, 0., .12)):
            i = round(t*aa.fps)
            self.assertAlmostEqual(modulate(layer, aa, i, t, 1., fx).scale, 1+.5*drum)
            self.assertAlmostEqual(modulate(replace(layer, driver="level"), aa, i, t, 1., fx).scale,
                                   1+.5*camera)
            self.assertAlmostEqual(camera_amplitude(aa, fx, t), camera)
        self.assertEqual(meter_db(aa, .6, independent=True), -12.)
        self.assertLess(meter_db(aa, .6), -100.)
        smoothing = replace(fx, push_smoothing=.1)
        self.assertGreater(modulate(layer, aa, 96, 1.6, 0., smoothing).scale, 1.)
