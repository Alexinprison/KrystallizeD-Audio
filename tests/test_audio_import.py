"""Opening audio decodes it immediately, including metadata and automatic onsets."""
from __future__ import annotations

from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
import wave

import numpy as np
from PIL import Image

from krystallized import media
from krystallized.project import Project


class AudioImportTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "银河 伴奏.wav"
        data = np.zeros(48000, dtype="<i2")
        t = np.arange(3600)/24000
        for index in (6000, 18000, 30000, 42000):
            data[index:index+len(t)] = 27000*np.sin(2*np.pi*440*t)*np.exp(-30*t)
        with wave.open(str(self.path), "wb") as wav:
            wav.setparams((1, 2, 24000, 0, "NONE", ""))
            wav.writeframes(data.tobytes())

    def test_automatic_analysis_preserves_tags_and_attached_image(self):
        try:
            ffmpeg = media.find_ffmpeg()
        except FileNotFoundError as exc:
            self.skipTest(str(exc))
        cover = self.path.with_suffix(".png")
        Image.new("RGB", (56, 62), "#57cafe").save(cover)
        song = self.path.with_suffix(".flac")
        subprocess.run([
            ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin",
            "-i", str(self.path), "-i", str(cover), "-map", "0:a:0", "-map", "1:v:0",
            "-c:a", "flac", "-c:v", "copy", "-disposition:v", "attached_pic",
            "-metadata", "title=星云", "-metadata", "artist=夜色", str(song),
        ], check=True, creationflags=media._NO_WINDOW)
        progress = []
        project = Project.open(song, progress=progress.append)
        self.assertEqual(project.path, song)
        self.assertEqual(project.ffmpeg, ffmpeg)
        self.assertEqual((project.track.title, project.track.artist), ("星云", "夜色"))
        self.assertEqual(project.track.cover.size, (56, 62))
        self.assertEqual(project.track.cover.getpixel((0, 0)), (87, 202, 254))
        self.assertEqual((progress[0], progress[-1]), (0., 1.))
        self.assertEqual(progress, sorted(progress))
        raw = project.analysis
        self.assertEqual((raw.duration, raw.fps), (2., 60))
        self.assertEqual(raw.wave.shape, (120, 64))
        self.assertEqual(raw.spectrum.shape, (120, 64))
        self.assertEqual(raw.chroma.shape, (120, 12))
        self.assertTrue(raw.spectrum.any())
        self.assertTrue(raw.rms.any())
        self.assertEqual(raw.beat.dtype, np.bool_)
        np.testing.assert_allclose(raw.onset_times, [.25, .75, 1.25, 1.75], atol=1/raw.fps)
        np.testing.assert_array_equal(raw.onset_times, np.flatnonzero(raw.onset)/raw.fps)

    def test_pcm_fallback_preanalyses_only_the_requested_duration(self):
        with patch("krystallized.project.find_ffmpeg", side_effect=FileNotFoundError):
            project = Project.open(self.path, seconds=1.)
        self.assertIsNone(project.ffmpeg)
        self.assertEqual(project.track, media.Track(self.path.stem, "未知艺术家", None))
        self.assertEqual(project.analysis.duration, 1.)
        np.testing.assert_allclose(project.analysis.onset_times, [.25, .75], atol=1/60)

    def test_cancel_and_reject_corrupt_input(self):
        stop = threading.Event()
        with patch("krystallized.project.find_ffmpeg", side_effect=FileNotFoundError):
            with self.assertRaises(InterruptedError):
                Project.open(self.path, progress=lambda value: stop.set() if value else None, cancel=stop)
            self.path.write_bytes(b"invalid")
            with self.assertRaises(ValueError):
                Project.open(self.path)


if __name__ == "__main__":
    unittest.main()
