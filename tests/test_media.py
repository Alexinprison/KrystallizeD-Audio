"""Exercise discovery and streaming locally, and verify real media when FFmpeg is installed."""

import io
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

from krystallized import media


def frame(t):
    return Image.new("RGB", (96, 54), (int(t * 240), 20, 190))


class MediaTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.audio = Path(temp.name) / "我的 音频.wav"
        self.audio.touch()
        self.output = self.audio.with_suffix(".mp4")

    def test_discovery(self):
        with patch.dict(os.environ, KRYSTALLIZED_FFMPEG=sys.executable):
            self.assertTrue(Path(media.find_ffmpeg()).samefile(sys.executable))
        with patch.dict(os.environ, KRYSTALLIZED_FFMPEG=str(self.output)):
            with self.assertRaisesRegex(FileNotFoundError, "KRYSTALLIZED_FFMPEG"):
                media.find_ffmpeg()
        with patch.dict(os.environ, KRYSTALLIZED_FFMPEG=""), \
             patch.dict(sys.modules, imageio_ffmpeg=None), \
             patch("shutil.which", return_value=None):
            with self.assertRaisesRegex(FileNotFoundError, "找不到 FFmpeg"):
                media.find_ffmpeg()

    def test_invalid_files(self):
        with self.assertRaisesRegex(FileNotFoundError, "找不到音频"):
            media.read_track(self.output)
        self.output.touch()
        with self.assertRaisesRegex(ValueError, "不支持"):
            media.read_track(self.output)
        damaged = subprocess.CompletedProcess([], 1, b"", b"Invalid data")
        with patch("subprocess.run", return_value=damaged):
            with self.assertRaisesRegex(ValueError, "无法读取"):
                media.read_track(self.audio, "ffmpeg")

    def test_encoder_removed_after_discovery(self):
        missing = str(self.audio.parent / "missing-ffmpeg.exe")
        with self.assertRaisesRegex(RuntimeError, "无法启动 FFmpeg"):
            media.read_track(self.audio, missing)
        with self.assertRaisesRegex(RuntimeError, "无法启动 FFmpeg"):
            self.export(ffmpeg=missing)
        self.assertEqual(list(self.audio.parent.iterdir()), [self.audio])

    def test_metadata_and_defaults(self):
        log = b"  Stream #0:0[0x1](und): Audio: aac (LC), 44100 Hz, stereo\n"
        result = subprocess.CompletedProcess([], 0, b";FFMETADATA1\n", log)
        with patch("subprocess.run", return_value=result):
            track = media.read_track(self.audio, "ffmpeg")
            self.assertEqual(track, media.Track(self.audio.stem, "未知艺术家", None))

        metadata = ";FFMETADATA1\nTITLE=紫色\\#1\\=夜\nALBUM_ARTIST=月亮\n[CHAPTER]\ntitle=片段\n"
        tagged = subprocess.CompletedProcess(
            [], 0, metadata.encode(), log + b"  Stream #0:1: Video: png, rgb24 (attached pic)\n"
        )
        buf = io.BytesIO()
        Image.new("RGB", (60, 70), "red").save(buf, "PNG")
        for raw in [buf.getvalue(), b"corrupt"]:
            image = subprocess.CompletedProcess([], 0, raw, b"")
            with patch("subprocess.run", side_effect=[tagged, image]):
                track = media.read_track(self.audio, "ffmpeg")
            self.assertEqual((track.title, track.artist), ("紫色#1=夜", "月亮"))
            if raw == b"corrupt":
                self.assertIsNone(track.cover)
            else:
                self.assertEqual(track.cover.size, (60, 70))
                self.assertEqual(track.cover.getpixel((0, 0)), (255, 0, 0))

    def test_multiline_ffmetadata(self):
        log = b"  Stream #0:0: Audio: mp3, 44100 Hz, stereo\n"
        for newline in ("\n", "\r\n"):
            with self.subTest(newline=newline):
                metadata = newline.join([
                    ";FFMETADATA1",
                    "artist=真实歌手\\\\",  # Escaped backslash, no continuation.
                    "comment=Notes\\",
                    "artist=Wrong\\",
                    "[CHAPTER]",  # Part of the comment, not a section header.
                    "title=上篇\\\\\\",  # Literal backslash followed by a newline.
                    "下篇\\#2\r\\",  # A CRLF inside the source tag.
                    "末尾",
                    "[CHAPTER]",
                    "title=片段",
                ])
                result = subprocess.CompletedProcess([], 0, metadata.encode(), log)
                with patch("subprocess.run", return_value=result):
                    track = media.read_track(self.audio, "ffmpeg")
                self.assertEqual(track.title, "上篇\\ 下篇#2 末尾")
                self.assertEqual(track.artist, "真实歌手\\")

    def test_audio_codec_selection(self):
        for codec, expected in [
            ("pcm_s24le", "alac"), ("flac", "alac"), ("mp3", "copy"), ("aac", "copy"),
            ("alac", "copy"), ("opus", "copy"), ("vorbis", "aac"),
            ("pcm_s32le", "copy"), ("pcm_f32le", "copy"),
        ]:
            with patch.object(media, "_probe", return_value=({}, codec, False)):
                self.assertEqual(media._audio_args("auto", self.audio, "ffmpeg")[1], expected)
        with patch.object(media, "_probe", return_value=({}, "flac", False)):
            for bits, expected in [(16, "alac"), (24, "alac"), (32, "copy")]:
                stream_info = ((bits - 1) << 36).to_bytes(8, "big")
                self.audio.write_bytes(b"fLaC" + bytes(14) + stream_info)
                self.assertEqual(media._audio_args("auto", self.audio, "ffmpeg")[1], expected)

    def export(self, render=frame, **kwargs):
        params = dict(path=self.audio, output=self.output, ffmpeg="ffmpeg", duration=0.5,
                      fps=30, size=(96, 54), render=render, progress=lambda p: None,
                      audio_mode="alac")
        media.export_video(**(params | kwargs))

    def test_reject_before_launching_encoder(self):
        for kwargs in ({"duration": 0}, {"duration": float("nan")}, {"fps": -2},
                       {"size": (95, 54)}, {"output": self.audio}, {"audio_mode": "mp4"}):
            with self.assertRaises(ValueError):
                self.export(**kwargs)

    def test_streaming_and_atomic_output(self):
        # A small sink replaces the process, forcing partial writes on every frame.
        # Check each frame has gone down the pipe before requesting the next one.
        self.output.write_bytes(b"old")
        total = 0
        times = []
        updates = []

        def write(data):
            nonlocal total
            count = min(len(data), 10001)
            total += count
            return count

        def render(time):
            self.assertEqual(total, len(times) * 96 * 54 * 3)
            self.assertEqual(self.output.read_bytes(), b"old")
            times.append(time)
            return frame(time)

        with patch("subprocess.Popen") as popen:
            proc = popen.return_value.__enter__.return_value
            proc.stdin.write.side_effect = write
            proc.poll.return_value = proc.returncode = 0

            def write_output():
                Path(popen.call_args.args[0][-1]).write_bytes(b"new")

            proc.stdin.close.side_effect = write_output
            self.export(render, progress=updates.append)
            command = popen.call_args.args[0]
            for part in ("libx264", "yuv420p", "1:a:0", "alac", "pipe:0", "30", "96x54"):
                self.assertIn(part, command)

        self.assertEqual(total, 96 * 54 * 3 * 15)
        self.assertEqual(times, [i / 30 for i in range(15)])
        self.assertEqual(self.output.read_bytes(), b"new")
        self.assertEqual(updates, sorted(updates))
        self.assertEqual((updates[0], updates[-1]), (0, 1))

    def test_cancel_and_errors_preserve_old_output(self):
        self.output.write_bytes(b"old")
        cancel = threading.Event()
        with patch("subprocess.Popen") as popen:
            proc = popen.return_value.__enter__.return_value
            proc.poll.return_value = None
            proc.stdin.write.side_effect = len
            with self.assertRaises(InterruptedError):
                self.export(cancel=cancel, progress=lambda p: cancel.set() if p > 0 else None)
            proc.kill.assert_called_once()
            with self.assertRaisesRegex(ValueError, "RGB"):
                self.export(render=lambda t: frame(t).convert("L"))
            proc.poll.return_value = proc.returncode = 1
            proc.stdin.write.side_effect = BrokenPipeError()
            with self.assertRaisesRegex(RuntimeError, "FFmpeg 编码失败"):
                self.export()
        self.assertEqual(self.output.read_bytes(), b"old")
        self.assertEqual(list(self.output.parent.glob("*.mp4")), [self.output])


class FFmpegIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.ffmpeg = media.find_ffmpeg()
        except FileNotFoundError as exc:
            raise unittest.SkipTest(str(exc)) from exc

    def ff(self, *args):
        proc = subprocess.run([self.ffmpeg, "-hide_banner", "-nostdin", "-y", *args],
                              capture_output=True, timeout=30)
        log = proc.stderr.decode("utf-8", "replace")
        self.assertEqual(proc.returncode, 0, log)
        return proc.stdout, log

    def test_tags_art_codec_duration_and_pcm_round_trip(self):
        from krystallized.analysis import analyze

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "中文 样本.wav"
            cover = Path(folder) / "art.png"
            Image.new("RGB", (80, 60), "blue").save(cover)
            # Deliberately set low bits that would be lost in a 16-bit conversion.
            t = np.arange(48000) / 48000
            samples = (6000000 * np.sin(2 * np.pi * t[:, None] * [330, 440])).astype("<i4")
            pcm = samples.view(np.uint8).reshape(-1, 4)[:, :3].tobytes()
            with wave.open(str(path), "wb") as wav:
                wav.setparams((2, 3, 48000, 0, "NONE", ""))
                wav.writeframes(pcm)
            for suffix, encoder, fps, output_codec in [
                (".wav", None, 30, "alac"),
                (".flac", "flac", 60, "alac"),
                (".mp3", "libmp3lame", 30, "mp3"),
            ]:
                with self.subTest(format=suffix):
                    source = path.with_suffix(suffix)
                    if encoder:
                        self.ff("-i", path, "-i", cover, "-map", "0:a:0", "-map", "1:v:0",
                                "-c:a", encoder, "-c:v", "copy", "-disposition:v", "attached_pic",
                                "-metadata", "title=测试#1", "-metadata", "artist=作者", source)
                    track = media.read_track(source, self.ffmpeg)
                    if encoder:
                        self.assertEqual((track.title, track.artist), ("测试#1", "作者"))
                        self.assertEqual(track.cover.size, (80, 60))
                        self.assertEqual(track.cover.getpixel((0, 0)), (0, 0, 255))
                    else:
                        self.assertEqual(track, media.Track(path.stem, "未知艺术家", None))
                    analysis = analyze(source, self.ffmpeg, seconds=0.5)
                    self.assertAlmostEqual(analysis.duration, 0.5, delta=1 / 24000)
                    self.assertGreater(analysis.rms[10], 0.5)
                    output = Path(folder) / f"视觉 {suffix}.mp4"
                    media.export_video(source, output, self.ffmpeg, 0.5, fps, (96, 54),
                                       frame, lambda _: None)
                    # Inspect the input stream descriptions and decode all video frames.
                    video, log = self.ff("-i", output, "-map", "0:v:0", "-pix_fmt", "rgb24",
                                         "-f", "rawvideo", "pipe:1")
                    self.assertRegex(log, rf"Video: h264.*yuv420p.*96x54.*{fps} fps")
                    self.assertRegex(log, rf"Audio: {output_codec}.*48000 Hz, stereo")
                    self.assertEqual(len(video), (fps // 2) * 96 * 54 * 3)
                    self.assertNotEqual(video[:3], video[-3:])
                    if encoder == "libmp3lame":
                        def packets(audio):
                            return self.ff("-i", audio, "-map", "0:a", "-c:a", "copy",
                                           "-f", "data", "pipe:1")[0]

                        original, copied = packets(source), packets(output)
                        self.assertTrue(original.startswith(copied))
                        self.assertGreater(len(copied), len(original) * 0.40)
                        self.assertLess(len(copied), len(original) * 0.60)
                    else:
                        decoded, _ = self.ff("-i", output, "-map", "0:a:0", "-c:a", "pcm_s24le",
                                             "-f", "s24le", "pipe:1")
                        self.assertEqual(decoded, pcm[:len(pcm) // 2])


if __name__ == "__main__":
    unittest.main()
