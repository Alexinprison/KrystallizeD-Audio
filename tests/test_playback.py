"""Exercise cancellation and PCM callbacks without speakers or a desktop session."""
import io
import sys
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from krystallized import playback


class CallbackStop(Exception):
    pass


class CallbackAbort(Exception):
    pass


class Device:
    def __init__(self, **options):
        self.options = options
        self.started = threading.Event()
        self.closed = threading.Event()

    def start(self):
        self.started.set()

    def close(self):
        self.closed.set()

    def pull(self):
        # Simulate a device calling again after a silent underrun. Test PCM
        # blocks always include nonzero samples.
        for _ in range(100):
            buf = bytearray(self.options["blocksize"] * 4)
            try:
                self.options["callback"](buf, self.options["blocksize"], None, None)
            except (CallbackStop, CallbackAbort):
                self.options["finished_callback"]()
                raise
            if any(buf):
                return bytes(buf)
            time.sleep(0.002)
        raise AssertionError("No PCM produced")


def decoder(data):
    return Mock(stdout=io.BytesIO(data), **{"poll.return_value": 0, "wait.return_value": 0})


class PlaybackTests(unittest.TestCase):
    def setUp(self):
        self.player = playback.Player()
        self.track = Path("我的 录音.wav")
        self.devices = []

        def open_device(**options):
            device = Device(**options)
            self.devices.append(device)
            return device

        self.sd = SimpleNamespace(RawOutputStream=open_device, CallbackStop=CallbackStop,
                                  CallbackAbort=CallbackAbort)
        for mock in (patch.dict(sys.modules, sounddevice=self.sd),
                     patch.object(playback, "time", SimpleNamespace(monotonic=lambda: 100.0))):
            mock.start()
            self.addCleanup(mock.stop)
        self.addCleanup(self.player.stop)

    def until(self, condition):
        deadline = time.monotonic() + 2
        while not condition():
            if time.monotonic() >= deadline:
                self.fail(f"等待超时，播放错误 {self.player.error!r}")
            time.sleep(0.002)

    def test_seek_stereo_and_last_short_buffer(self):
        data = bytes(range(1, 101)) * 20
        proc = decoder(data)
        with patch("subprocess.Popen", return_value=proc) as popen:
            self.player.play(self.track, 3.25, "ffmpeg")
            self.until(lambda: self.devices and self.devices[0].started.is_set())
            args = popen.call_args.args[0]
            self.assertEqual(float(args[args.index("-ss") + 1]), 3.25)
            self.assertLess(args.index("-ss"), args.index("-i"))
            self.assertEqual(args[args.index("-i") + 1], str(self.track.resolve()))
            device = self.devices[0]
            self.assertEqual(device.options["channels"], 2)
            self.assertEqual(device.options["samplerate"], 48000)
            self.assertEqual(device.options["dtype"], "int16")
            self.until(lambda: proc.stdout.tell() == len(data))
            self.assertEqual(device.pull(), data[:1920])
            self.assertEqual(device.pull(), data[1920:].ljust(1920, b"\0"))
            with self.assertRaises(CallbackStop):
                device.pull()
            self.until(lambda: device.closed.is_set() and proc.stdout.closed)
            self.assertIsNone(self.player.error)

    def test_rapid_seek_drops_old_buffers_and_unblocks_pipe(self):
        old = decoder(b"")
        old.poll.return_value = None
        waiting = threading.Event()
        killed = threading.Event()
        old.kill.side_effect = killed.set

        def read(size):
            if not waiting.is_set():
                waiting.set()
                return b"X" * size
            killed.wait(2)
            return b""

        old.stdout = Mock(read=read)
        new = decoder(b"Y" * 1920 * 100)
        with patch("subprocess.Popen", side_effect=[old, new]):
            self.player.play(self.track, 0.0, "ffmpeg")
            self.until(lambda: waiting.is_set() and self.devices[0].started.is_set())
            self.player.play(self.track, 2.0, "ffmpeg")
            self.assertTrue(killed.is_set())
            with self.assertRaises(CallbackAbort):
                self.devices[0].pull()
            self.until(lambda: len(self.devices) == 2 and self.devices[1].started.is_set())
            self.assertTrue(self.devices[0].closed.is_set())
            self.assertEqual(self.devices[1].pull(), b"Y" * 1920)
            self.assertLessEqual(new.stdout.tell(), 8 * 1920)
            self.player.stop()
            self.player.stop()
            with self.assertRaises(CallbackAbort):
                self.devices[1].pull()
            self.until(lambda: self.devices[1].closed.is_set() and new.stdout.closed)
            self.assertIsNone(self.player.error)

    def test_delayed_device_start_skips_elapsed_blocks(self):
        # The GUI clock has advanced by 25 ms before playback starts.
        now = iter([100.0])
        playback.time.monotonic = lambda: next(now, 100.025)
        proc = decoder(b"A" * 1920 + b"B" * 1920 + b"C" * 1920)
        with patch("subprocess.Popen", return_value=proc):
            self.player.play(self.track, 0.0, "ffmpeg")
            self.until(lambda: self.devices and self.devices[0].started.is_set())
            self.assertEqual(self.devices[0].pull(), b"C" * 1920)
            with self.assertRaises(CallbackStop):
                self.devices[0].pull()
            self.until(lambda: proc.stdout.closed)

    def test_missing_dependencies_and_device_error_are_nonfatal(self):
        with patch.dict(sys.modules, sounddevice=None):
            self.player.play(self.track, 0.0, "ffmpeg")
            self.until(lambda: self.player.error)
            self.assertIn("sounddevice", self.player.error)

        proc = decoder(b"")
        proc.poll.return_value = None
        self.sd.RawOutputStream = Mock(side_effect=RuntimeError("设备断开"))
        with patch("subprocess.Popen", return_value=proc):
            self.player.play(self.track, 0.0, "ffmpeg")
            self.until(lambda: self.player.error)
            self.assertIn("设备断开", self.player.error)
            self.assertTrue(proc.stdout.closed)
            proc.kill.assert_called_once()


if __name__ == "__main__":
    unittest.main()
