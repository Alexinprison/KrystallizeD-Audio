"""Make sure the release checks reject shortened videos and altered samples."""
import tempfile
import unittest
import wave
from pathlib import Path

from scripts.verify import RATE, check_pcm, check_video


class VerificationTests(unittest.TestCase):
    def test_exact_rate_count_and_end_marker(self):
        log = ("Stream #0:0: Video: h264 (High), yuv420p, 1920x1080, 60 fps\r\n"
               "Stream #0:1: Audio: alac, 48000 Hz, stereo, s16p\r\n")
        finished = "frame=7200\r\nprogress=continue\r\nframe=36000\r\nprogress=end\r\n"
        check_video(log, finished, "1920x1080", 60, 600)
        for progress in (finished.replace("36000", "35999"), finished.replace("end", "continue"),
                         finished.replace("progress=end", "frame=36001\nprogress=end")):
            with self.assertRaisesRegex(RuntimeError, "36000"):
                check_video(log, progress, "1920x1080", 60, 600)
        with self.assertRaisesRegex(RuntimeError, "stream"):
            check_video(log.replace("yuv420p", "yuv444p"), finished, "1920x1080", 60, 600)

    def test_verify_trim_and_last_pcm_sample(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "source.wav"
            decoded = source.with_suffix(".s16")
            data = bytes(range(256)) * (RATE * 4 // 256)
            with wave.open(str(source), "wb") as wav:
                wav.setparams((2, 2, RATE, 0, "NONE", ""))
                wav.writeframes(data * 2)
            decoded.write_bytes(data)
            check_pcm(source, decoded, 1)
            for wrong in (data[:-1], data + b"a", data[:-1] + b"a"):
                decoded.write_bytes(wrong)
                with self.assertRaisesRegex(RuntimeError, "audio"):
                    check_pcm(source, decoded, 1)
