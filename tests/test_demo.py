"""Source and portable builds must play and analyze the same paired audio."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import wave

import numpy as np

from krystallized import demo


class DemoTests(unittest.TestCase):
    def test_aligned_levels_match_the_monitored_wav(self):
        with TemporaryDirectory() as directory:
            project, path, stem, settings = demo.load_demo(Path(directory))
            self.assertAlmostEqual(project.analysis.duration, stem.duration)
            self.assertAlmostEqual(settings.grid(stem.duration)[0], .027)
            with wave.open(str(path), "rb") as stream:
                hop = stream.getframerate() // stem.fps
                pcm = np.frombuffer(stream.readframes(stream.getnframes()), "<i2") / 32768.
                width = stream.getnchannels() * hop
                pcm = np.pad(pcm, (0, -len(pcm) % width)).reshape(-1, width)
            expected = 10*np.log10(np.maximum(1e-12, np.mean(pcm**2, axis=1)))
            np.testing.assert_allclose(stem.rms_db, expected, atol=.001)
            self.assertGreater(np.std(expected), 1.)

    def test_portable_cache_and_invalidation(self):
        features = demo.demo_features()
        for track in features:
            self.assertTrue(track.tempo_sections)
        self.addCleanup(demo._features.cache_clear)
        with TemporaryDirectory() as directory, patch.object(demo, "_analyze_demo", return_value=features) as analyze:
            target = Path(directory) / "preview.npz"
            demo.write_demo_cache(target)
            with np.load(target, allow_pickle=False) as data:
                self.assertNotIn("mix_tempo_sections", data.files)
                self.assertNotIn("drum_tempo_sections", data.files)
            analyze.reset_mock()
            demo._features.cache_clear()
            with patch.object(demo, "_CACHE", target):
                mix, stem = demo.demo_features()
                analyze.assert_not_called()
                np.testing.assert_array_equal(mix.spectrum, features[0].spectrum)
                np.testing.assert_array_equal(stem.rms_db, features[1].rms_db)
                self.assertEqual(mix.duration, features[0].duration)
                changed = Path(directory) / "replacement.mp3"
                changed.write_bytes(b"new input")
                for key in ("MUSIC", "DRUMS"):
                    with patch.object(demo, key, changed):
                        demo.demo_features()
                        analyze.assert_called_once()
                        analyze.reset_mock()
