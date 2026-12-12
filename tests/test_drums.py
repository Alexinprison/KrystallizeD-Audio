"""Sample alignment, separation quality and cancellation of drum processing."""
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import wave

import numpy as np

from krystallized import drums
from krystallized.__main__ import _parser, _run
from krystallized.media import find_ffmpeg


class DrumTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.ffmpeg = find_ffmpeg()
        except FileNotFoundError:
            raise unittest.SkipTest("FFmpeg is required to test drum extraction")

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

    def test_transient_extraction_with_no_shift_between_blocks(self):
        n = drums._BLOCK*2 + 19101
        t = np.arange(n)/drums.RATE
        sustained = 8192*np.sin(2*np.pi*t*454)
        x = np.column_stack((sustained,sustained))
        indices = [drums._BLOCK-1, drums._BLOCK*2]
        for i in indices:
            x[i] += (18560,-18560)
        self.write(x)
        progress = []
        drums.separate(self.source, self.output, self.ffmpeg, progress.append)
        y = self.read()
        self.assertEqual(y.shape,x.shape)
        self.assertEqual(progress[0],0.)
        self.assertEqual(progress[-1],1.)
        self.assertEqual(progress,sorted(progress))
        self.assertLess(np.std(y[8192:32768]), np.std(sustained)*.07)
        for i in indices:
            self.assertEqual(np.argmax(abs(y[i-300:i+300,0])),300)
            self.assertGreater(y[i,0],13000)
            self.assertLess(y[i,1],-13000)

    def test_mono_silence_and_resampling(self):
        self.write(np.zeros((48000,1)),48000)
        drums.separate(self.source,self.output,self.ffmpeg)
        silence = self.read()
        self.assertEqual(silence.shape,(44100,2))
        self.assertFalse(silence.any())
        self.write(np.ones((1,2))*7060)
        drums.separate(self.source,self.output,self.ffmpeg)
        self.assertEqual(self.read().shape,(1,2))

    def test_studio_windows_include_short_tail_and_correct_channel_order(self):
        # Exercise the same overlap-add and WAV writer with an identity model.
        # The other three outputs contain a sentinel to detect stem mixups.
        draws = []
        class Model:
            def run(self,names,inputs,run):
                mix = inputs["mix"]
                draws.append((names,mix.shape))
                return [np.stack([mix, -mix, -mix, -mix], axis=1)]
        n = drums._SEGMENT + drums._STRIDE + 13
        sample = np.random.default_rng(3842).integers(-31769,29342,(n,2),dtype=np.int16)
        self.write(sample)
        model = self.root / "鼓组模型.onnx"
        model.touch()
        with patch.dict(os.environ, {drums.DRUM_MODEL_ENV: str(model)}), \
                patch.object(drums,"_load_model",return_value=(Model(),None)) as load:
            drums.separate(self.source,self.output,self.ffmpeg,method="studio")
        load.assert_called_once_with(model)
        self.assertEqual(draws,[(["stems"],(1,2,343980))]*3)
        np.testing.assert_array_equal(self.read(),sample)

    def test_studio_requires_explicit_model_and_fast_ignores_it(self):
        self.write(np.zeros((1024, 2)))
        with patch.dict(os.environ, {drums.DRUM_MODEL_ENV: ""}), \
                patch.object(drums, "_load_model") as load:
            with self.assertRaisesRegex(FileNotFoundError, drums.DRUM_MODEL_ENV):
                drums.separate(self.source, self.output, self.ffmpeg, method="studio")
            self.assertFalse(self.output.exists())
            os.environ[drums.DRUM_MODEL_ENV] = str(self.root / "missing.onnx")
            drums.separate(self.source, self.output, self.ffmpeg)
            self.assertEqual(self.read().shape, (1024, 2))
            load.assert_not_called()

    def test_cli_validates_model_before_audio_analysis(self):
        parser = _parser()
        cmd = ["preview", str(self.source), str(self.root / "frame.png")]
        model = self.root / "自备.onnx"
        model.touch()
        with patch.dict(os.environ, {drums.DRUM_MODEL_ENV: ""}):
            with self.assertRaisesRegex(FileNotFoundError, "--drum-model"):
                _run(parser.parse_args(cmd + ["--separate-drums", "studio"]))
            with self.assertRaisesRegex(ValueError, "studio"):
                _run(parser.parse_args(cmd + ["--separate-drums", "fast", "--drum-model", str(model)]))

    def test_incompatible_local_model_never_replaces_existing_output(self):
        self.write(np.zeros((1024, 2)))
        self.output.parent.mkdir()
        self.output.write_bytes(b"old")
        model = self.root / "user.onnx"
        model.touch()
        session = Mock()
        session.run.return_value = [np.zeros((1, 1, 2, 10), np.float32)]
        with patch.dict(os.environ, {drums.DRUM_MODEL_ENV: str(self.root / "other.onnx")}), \
                patch.object(drums, "_load_model", return_value=(session, None)) as load:
            with self.assertRaisesRegex(ValueError, "stems"):
                drums.separate(self.source, self.output, self.ffmpeg, method="studio", model_path=model)
            load.assert_called_once_with(model)
        self.assertEqual(self.output.read_bytes(), b"old")

    def test_import_delays_trims_and_pads_in_samples(self):
        n = 3*drums.RATE
        pcm = np.arange(2*n, dtype=np.int16).reshape(n,2)
        self.write(pcm)
        for ms in (-1620.,-50.,0.,50.,1620.,4298.):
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
            drums.separate(self.source,self.output,self.ffmpeg,abort,stop)
        with self.assertRaises(ValueError):
            drums.separate(self.source,self.source,self.ffmpeg)
        with self.assertRaises(ValueError):
            drums.prepare_stem(self.source,self.output,self.ffmpeg,float("nan"))
        self.source.write_bytes(b"not a WAV")
        with self.assertRaises(ValueError):
            drums.separate(self.source,self.output,self.ffmpeg)
        self.assertEqual(self.output.read_bytes(),b"old")
        self.assertEqual(list(self.output.parent.iterdir()),[self.output])


if __name__ == "__main__":
    unittest.main()
