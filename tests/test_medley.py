"""The demo and user projects use one continuous, seekable concert timeline."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from krystallized.analysis import analyze_pcm, analyze_wav
from krystallized.demo import write_showcase
from krystallized.media import Track
from krystallized.medley import Medley


class MedleyTests(unittest.TestCase):
    size = (480, 270)
    track = Track("星光", "Guest", None)

    def test_showcase_timing_and_seek(self):
        with TemporaryDirectory() as folder:
            path = Path(folder)/"music.wav"
            write_showcase(path)
            audio = analyze_wav(path)
        # Editing follows the audio even under an unrelated filename and title.
        reel = Medley(audio, self.track, self.size)
        self.assertEqual(reel.duration, 16)
        self.assertEqual(reel.cuts, (6., 10., 14.))
        self.assertEqual(reel.shots, ("prism", "voltage", "eclipse", "prism"))
        self.assertEqual(reel.renderers["prism"].layout.fx.opener, 3.6)
        reference = reel.frame(10.05).tobytes()
        for t in (0., 1.2, 5.95, 6., 9., 11., 13.9, 14., 15.5):
            self.assertEqual(reel.frame(t).size, self.size)
        self.assertIsNone(reel.frame(15.99).getbbox())
        self.assertEqual(reel.frame(10.05).tobytes(), reference)

    def test_rises_falls_and_beat_alignment(self):
        audio = analyze_pcm(np.zeros(16*24000))
        audio.rms[:] = .14
        audio.rms[390:570] = .96
        audio.rms[855:] = .96
        ambient = Medley(audio, self.track, self.size)
        self.assertEqual(ambient.cuts, (6.5, 9.5, 14.25))
        audio.bpm = 120.
        audio.beat[[360, 600, 840]] = True
        audio.beat_strength[audio.beat] = .95
        rhythmic = Medley(audio, self.track, self.size)
        self.assertEqual(rhythmic.cuts, (6., 10., 14.))
        self.assertNotEqual(ambient.frame(10.).tobytes(), rhythmic.frame(10.).tobytes())

    def test_silence_short_clips_and_steady_long_audio(self):
        tiny = Medley(analyze_pcm(np.zeros(1)), self.track, self.size)
        self.assertFalse(tiny.cuts)
        self.assertEqual(tiny.frame(0).mode, "RGB")
        audio = analyze_pcm(np.zeros(48*24000))
        self.assertFalse(Medley(audio, self.track, self.size).cuts)
        audio.rms[:] = .36
        reel = Medley(audio, self.track, self.size)
        self.assertGreater(len(reel.cuts), 3)
        self.assertTrue(all(np.diff(reel.cuts) > 1))
        short = Medley(audio, self.track, self.size, duration=3.5)
        self.assertEqual(short.shots, ("prism",))
        clip = Medley(audio, self.track, self.size, duration=8.)
        self.assertEqual(clip.shots, ("prism", "voltage", "eclipse"))
        self.assertLess(clip.cuts[-1], 7.)
