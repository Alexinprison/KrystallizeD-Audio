"""Manual drum import, sample alignment and cancellation."""
from pathlib import Path
import tempfile
import threading
import unittest
import wave

import numpy as np

from krystallized import drums
from krystallized.media import find_ffmpeg


class DrumTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.ffmpeg = find_ffmpeg()
        except FileNotFoundError:
            raise unittest.SkipTest("FFmpeg is required to test drum import")

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root/"原曲 demo.wav"
        self.output = self.root/"临时 鼓轨"/"鼓组.wav"

    def write(self, data, rate=drums.RATE):
        with wave.open(str(self.source), "wb") as f:
            f.setparams((data.shape[1], 2, rate, 0, "NONE", ""))
            f.writeframes(data.astype("<i2").tobytes())

    def read(self):
        with wave.open(str(self.output), "rb") as f:
            self.assertEqual((f.getnchannels(), f.getsampwidth(), f.getframerate()), (2,2,44100))
            return np.frombuffer(f.readframes(f.getnframes()), "<i2").reshape(-1,2)

    def test_import_preserves_channels_gain_and_short_tail_across_blocks(self):
        n = drums._BLOCK*2 + 13
        pcm = np.random.default_rng(3842).integers(-32768, 32768, (n, 2), dtype=np.int16)
        self.write(pcm)
        progress = []
        drums.prepare_stem(self.source, self.output, self.ffmpeg, n/drums.RATE, progress=progress.append)
        np.testing.assert_array_equal(self.read(), pcm)
        self.assertEqual((progress[0], progress[-1]), (0., 1.))
        self.assertEqual(progress, sorted(progress))

    def test_mono_silence_and_resampling(self):
        self.write(np.zeros((48000, 1)), 48000)
        drums.prepare_stem(self.source, self.output, self.ffmpeg, 1.)
        silence = self.read()
        self.assertEqual(silence.shape, (44100, 2))
        self.assertFalse(silence.any())
        self.write(np.ones((1, 2))*7060)
        drums.prepare_stem(self.source, self.output, self.ffmpeg, 1/drums.RATE)
        np.testing.assert_array_equal(self.read(), [[7060, 7060]])

    def test_import_delays_trims_and_pads_in_samples(self):
        n = 3*drums.RATE
        pcm = np.arange(2*n, dtype=np.int16).reshape(n,2)
        self.write(pcm)
        for ms in (-4298.,-1620.,-50.,-.125,0.,.125,50.,1620.,4298.):
            with self.subTest(ms=ms):
                total = n+31
                offset = round(ms*drums.RATE/1000)
                target = np.zeros((total,2),np.int16)
                length = min(n+min(offset,0),total-max(offset,0))
                if length > 0:
                    pos = max(0,offset)
                    target[pos:pos+length] = pcm[max(0,-offset):max(0,-offset)+length]
                drums.prepare_stem(self.source,self.output,self.ffmpeg,total/drums.RATE,ms)
                np.testing.assert_array_equal(self.read(),target)

    def test_cancel_or_bad_audio_never_replaces_output(self):
        self.write(np.zeros((2*drums.RATE,2)))
        self.output.parent.mkdir()
        self.output.write_bytes(b"old")
        stop = threading.Event()

        def abort(fraction):
            if fraction>.12:
                stop.set()
        with self.assertRaises(InterruptedError):
            drums.prepare_stem(self.source, self.output, self.ffmpeg, 2., progress=abort, cancel=stop)
        with self.assertRaises(ValueError):
            drums.prepare_stem(self.source, self.source, self.ffmpeg, 2.)
        with self.assertRaises(ValueError):
            drums.prepare_stem(self.source,self.output,self.ffmpeg,float("nan"))
        self.source.write_bytes(b"not a WAV")
        with self.assertRaises(ValueError):
            drums.prepare_stem(self.source, self.output, self.ffmpeg, 2.)
        self.assertEqual(self.output.read_bytes(),b"old")
        self.assertEqual(list(self.output.parent.iterdir()),[self.output])


if __name__ == "__main__":
    unittest.main()
