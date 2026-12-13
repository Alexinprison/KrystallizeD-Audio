"""Headless 5.0 commands use the same song grid and events as the editor."""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from krystallized.__main__ import _parser, _run
from krystallized.analysis import empty_analysis
from krystallized.camera_curve import events, level_source
from krystallized.layout import save_layout, theme_preset
from krystallized.media import Track
from krystallized.project import Project


class CommandLineTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.args = ["preview", "song.wav", str(self.root / "frame.png")]
        self.parser = _parser()
        self.midi = self.root / "旋律.mid"
        # 96 PPQ, one quarter rest, D2 at velocity 51 for half a quarter.
        self.midi.write_bytes(bytes.fromhex(
            "4D546864 00000006 0000 0001 0060 4D54726B 0000000C 60902633 30802600 00FF2F00"))

    def preview(self, *flags):
        audio = replace(empty_analysis(4), rms_db=np.full(240, -45.))
        song = Project(Path("song.wav"), Track("Title", "Artist", None), audio, "ffmpeg")
        args = self.parser.parse_args([*self.args, *map(str, flags)])
        with patch.object(Project, "open", return_value=song), patch("krystallized.__main__.Renderer") as view, \
                redirect_stdout(StringIO()):
            _run(args)
        return song.analysis, view.call_args.args[2].fx

    def test_manual_tempo_keeps_default_auto_and_sync_uses_denominator(self):
        _, fx = self.preview("--bpm", 120)
        self.assertEqual(fx.beat_source, "auto")
        audio, fx = self.preview("--bpm", 120, "--beats-per-bar", 6, "--beat-unit", 8,
                                 "--beat-source", "sync", "--sync-division", "bar")
        np.testing.assert_allclose(events(audio, fx)[0], [0., 1.5, 3.])

    def test_midi_follows_final_grid_and_preserves_velocity(self):
        audio, fx = self.preview("--midi", self.midi, "--midi-follow", "--midi-offset", -25,
                                 "--bpm", 60, "--first-beat", .1, "--beat-offset", 50)
        self.assertEqual(fx.beat_source, "trigger")
        self.assertEqual(fx.midi_name, self.midi.name)
        np.testing.assert_allclose(fx.midi_events, [[1.15, 38, 51, .5]])
        np.testing.assert_allclose(events(audio, fx), [[1.125], [51/127]])
        _, fx = self.preview("--camera-midi", self.midi, "--bpm", 60)
        np.testing.assert_allclose(fx.midi_events, [[.5, 38, 51, .25]])

    def test_legacy_sketch_becomes_notes_without_synthesis_and_midi_takes_priority(self):
        tempo = self.root / "old.json"
        tempo.write_text(json.dumps(dict(mode="auto", drums=True, drum_offset=15, offset=-5,
                                         hits=[[.5, "hat", .6]])), encoding="utf-8")
        audio, fx = self.preview("--tempo-map", tempo)
        self.assertIsNone(audio.stem_db)
        self.assertEqual(fx.beat_source, "trigger")
        np.testing.assert_allclose(fx.midi_events, [[.51, 42, 76, .08]])
        _, fx = self.preview("--tempo-map", tempo, "--midi", self.midi)
        np.testing.assert_allclose(fx.midi_events, [[.5, 38, 51, .25]])

    def test_stem_does_not_replace_song_and_mode_override_is_local(self):
        scene = theme_preset()
        scene.fx.scene_keys = {"beat_source": [[0., "trigger"]], "push": [[0., .8]]}
        template = self.root / "keys.json"
        save_layout(scene, template)
        stem = replace(empty_analysis(4), rms_db=np.full(240, -21.))
        with patch("krystallized.drums.prepare_stem") as align, \
                patch("krystallized.analysis.analyze_stem", return_value=stem):
            audio, fx = self.preview("--template", template, "--drum-track", "stem.wav",
                                     "--drum-offset", 10, "--beat-source", "audio", "--audio-source", "mix")
        self.assertEqual(align.call_args.args[-1], 10)
        self.assertIs(level_source(audio), stem.rms_db)
        np.testing.assert_allclose(level_source(audio, source=fx.audio_source), -45.)
        self.assertEqual(fx.beat_source, "audio")
        self.assertEqual(fx.scene_keys, {"push": [[0., .8]]})

    def test_medley_inherits_explicit_response_and_mode(self):
        scene = theme_preset()
        scene.fx.scene_keys = {"response": [[0., .1]]}
        template = self.root / "keys.json"
        save_layout(scene, template)
        args = self.parser.parse_args([*self.args, "--medley", "--template", str(template),
                                       "--response", "1.5", "--beat-source", "sync"])
        song = Project(Path("song.wav"), Track("Title", "", None), empty_analysis(4), None)
        with patch.object(Project, "open", return_value=song), patch("krystallized.medley.Medley") as medley, \
                redirect_stdout(StringIO()):
            _run(args)
        self.assertEqual(medley.call_args.kwargs["response"], 1.5)
        settings = medley.call_args.kwargs["camera"]
        self.assertEqual(settings.beat_source, "sync")
        self.assertNotIn("response", settings.scene_keys)
        with self.assertRaises(ValueError):
            self.preview("--response", "nan")

    def test_removed_options_and_missing_midi(self):
        for flag in ("--separate-drums", "--camera-mode", "--drum-model"):
            with self.subTest(flag=flag), self.assertRaises(SystemExit), redirect_stderr(StringIO()):
                self.parser.parse_args([*self.args, flag, "fast"])
        with self.assertRaisesRegex(ValueError, "--midi"):
            self.preview("--midi-follow")


if __name__ == "__main__":
    unittest.main()
