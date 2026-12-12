import tempfile
import threading
import unittest
import wave
from pathlib import Path

import numpy as np

from krystallized.analysis import _extract, analyze, analyze_pcm, analyze_wav


def tone(seconds=4, hz=440):
    return np.sin(2 * np.pi * hz * np.arange(int(seconds * 24000)) / 24000)


def write_wav(path, rate, width, channels):
    signal = 0.75 * np.sin(2 * np.pi * 440 * np.arange(3 * rate) / rate)
    words = np.zeros((len(signal), channels), dtype="<i4")
    words[:, 0] = np.rint(signal * (1 << (width * 8 - 1)))
    if width == 1:
        words += 128
    # Pack the low bytes only. The second channel, if present, is silent.
    packed = words.view("u1").reshape(-1, 4)[:, :width].tobytes()
    with wave.open(str(path), "wb") as file:
        file.setparams((channels, width, rate, 0, "NONE", ""))
        file.writeframes(packed)


class FeatureTests(unittest.TestCase):
    def test_tone_and_level(self):
        # Keep the same tone across the two-second decoder block boundary.
        data = tone()
        data[3 * 24000 :] *= 0.25
        result = analyze_pcm(data)
        self.assertEqual(result.fps, 60)
        self.assertEqual(result.duration, 4)
        self.assertEqual(result.wave.shape, (240, 64))
        self.assertEqual(result.spectrum.shape, (240, 64))
        self.assertEqual(result.chroma.shape, (240, 12))
        self.assertGreater(result.wave.max(), 0.95)
        self.assertLess(result.wave.min(), -0.95)
        self.assertAlmostEqual(result.rms[200], 0.25, delta=0.01)
        np.testing.assert_allclose(result.centroid[100:140], 440, atol=1)
        self.assertTrue(np.all(result.chroma[100:140].argmax(axis=1) == 9))  # A
        self.assertFalse(result.onset[100:140].any())
        self.assertEqual(result.bpm, 0)
        higher = analyze_pcm(tone(1, 1760))
        self.assertLess(result.spectrum[60].argmax(), higher.spectrum[30].argmax())
        for name in ("spectrum", "rms", "onset", "pulse", "chroma"):
            values = getattr(result, name)
            self.assertTrue(np.all((0 <= values) & (values <= 1)), name)

    def test_onset_beat_and_pulse_decay(self):
        kick = tone(0.5, 110) * np.exp(-48 * np.arange(12000) / 24000)
        result = analyze_pcm(np.tile(kick, 16))
        self.assertAlmostEqual(result.bpm, 120)
        np.testing.assert_array_equal(np.flatnonzero(result.beat), np.arange(0, 480, 30))
        self.assertGreater(result.onset[30], 0.5)
        self.assertEqual(result.pulse[30], result.beat_strength[30])
        self.assertLess(result.pulse[30], result.pulse[0])
        self.assertEqual(result.pulse[0], 1.)
        self.assertLess(result.pulse[31], result.pulse[30])
        self.assertGreater(result.pulse[31], result.pulse[50])

    def test_short_and_silent(self):
        for size in (1, 399, 400, 401, 48000, 48001):
            result = analyze_pcm(np.zeros(size))
            self.assertEqual(result.duration, size / 24000)
            self.assertEqual(len(result.wave), (size + 399) // 400)
            for feature in ("wave", "spectrum", "rms", "centroid", "chroma", "beat", "onset", "pulse"):
                self.assertFalse(getattr(result, feature).any(), feature)
        for bad in (np.zeros((3, 2)), np.array([])):
            with self.assertRaises(ValueError):
                analyze_pcm(bad)

    def test_ten_minute_stream(self):
        class Signal:
            remaining = 300
            block = tone(2).astype("<f4").tobytes()

            def read(self, size):
                if size != len(self.block):
                    raise AssertionError("Expected a bounded, two-second read")
                if self.remaining == 0:
                    return b""
                self.remaining -= 1
                return self.block

        progress = []
        result = _extract(Signal(), progress.append, None)
        self.assertEqual(result.duration, 600)
        self.assertEqual(result.wave.shape, (36000, 64))
        self.assertAlmostEqual(result.centroid[-10], 440, delta=1)
        self.assertEqual(progress[-1], 600)

    def test_bad_inputs_and_cancel(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "音轨.wav"
            ffmpeg = str(path.with_suffix(".missing"))
            with self.assertRaisesRegex(ValueError, "找不到"):
                analyze(path, ffmpeg)
            path.touch()
            with self.assertRaisesRegex(RuntimeError, "FFmpeg"):
                analyze(path, ffmpeg)
            for invalid in (0, -1, float("nan"), float("inf")):
                with self.assertRaisesRegex(ValueError, "时长"):
                    analyze(path, ffmpeg, invalid)
            cancel = threading.Event()
            cancel.set()
            with self.assertRaises(InterruptedError):
                analyze(path, ffmpeg, cancel=cancel)

    def test_pcm_wav_preview(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "双声道测试.wav"
            for rate, width, channels in ((44100, 2, 2), (48000, 3, 1),
                                          (44100, 3, 2), (24000, 1, 1), (48000, 4, 2)):
                with self.subTest(rate=rate, width=width, channels=channels):
                    write_wav(path, rate, width, channels)
                    progress = []
                    result = analyze_wav(path, 2.25, progress.append)
                    self.assertEqual(result.duration, 2.25)
                    self.assertEqual(len(result.wave), 135)
                    self.assertAlmostEqual(result.wave.max(), 0.75 / channels, delta=0.01)
                    self.assertAlmostEqual(result.wave.min(), -0.75 / channels, delta=0.01)
                    self.assertTrue(np.all(result.chroma[110:126].argmax(axis=1) == 9))
                    # Include the join between two PCM blocks at t=2 s.
                    if width > 1:
                        np.testing.assert_allclose(result.centroid[110:126], 440, atol=4)
                        self.assertFalse(result.onset[110:126].any())
                    self.assertEqual(progress[0], 0)
                    self.assertEqual(progress[-1], 1)
                    self.assertEqual(progress, sorted(progress))

    def test_wav_cancel_and_bad_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "录音.wav"
            write_wav(path, 48000, 2, 1)
            cancel = threading.Event()
            with self.assertRaises(InterruptedError):
                analyze_wav(path, progress=lambda p: cancel.set() if p else None, cancel=cancel)
            good = path.read_bytes()
            for offset, value in ((24, bytes(4)), (34, b"\x28\x00")):
                path.write_bytes(good[:offset] + value + good[offset+len(value):])
                with self.assertRaisesRegex(ValueError, "WAV"):
                    analyze_wav(path)
            path.write_bytes(good)
            path.write_bytes(path.read_bytes()[:50])
            with self.assertRaisesRegex(ValueError, "不完整"):
                analyze_wav(path)
            path.write_bytes(b"not a WAV")
            with self.assertRaisesRegex(ValueError, "FFmpeg"):
                analyze_wav(path)

    def test_ffmpeg_decode_and_trim(self):
        from krystallized.media import find_ffmpeg

        try:
            ffmpeg = find_ffmpeg()
        except FileNotFoundError as exc:
            self.skipTest(str(exc))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "合成 音轨.wav"
            with wave.open(str(path), "wb") as file:
                file.setparams((1, 2, 24000, 0, "NONE", ""))
                file.writeframes((tone() * 30000).astype("<i2").tobytes())
            progress = []
            result = analyze(path, ffmpeg, 2.25, progress.append)
            self.assertAlmostEqual(result.duration, 2.25, delta=1 / 24000)
            self.assertAlmostEqual(result.centroid[60], 440, delta=5)
            self.assertEqual(len(result.wave), 135)
            self.assertEqual(progress[0], 0)
            self.assertEqual(progress[-1], 1)
            self.assertEqual(progress, sorted(progress))
            cancel = threading.Event()
            with self.assertRaises(InterruptedError):
                analyze(path, ffmpeg, progress=lambda p: cancel.set() if p else None, cancel=cancel)
            path.write_bytes(b"not an audio file")
            with self.assertRaisesRegex(ValueError, "无法解码"):
                analyze(path, ffmpeg)


if __name__ == "__main__":
    unittest.main()
