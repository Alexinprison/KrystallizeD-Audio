"""Optional low-latency preview. All device and decoder work is off the GUI thread."""
from __future__ import annotations

import queue
import subprocess
import threading
import time
from contextlib import suppress
from pathlib import Path

_RATE = 48000
_FRAMES = 480  # 10 ms of signed 16-bit stereo per callback.
_BYTES = _FRAMES * 4
_SILENCE = bytes(_BYTES)


class _Session:
    def __init__(self):
        self.cancelled = threading.Event()
        self.decoder: subprocess.Popen | None = None
        self.error: str | None = None

    def cancel(self) -> None:
        self.cancelled.set()
        decoder = self.decoder
        if decoder is not None and decoder.poll() is None:
            with suppress(OSError):
                decoder.kill()  # Unblock a pipe read. Only the worker waits for exit.


class Player:
    def __init__(self):
        self._session = _Session()
        self._device = threading.Lock()

    @property
    def error(self) -> str | None:
        return self._session.error

    def play(self, path: Path, seconds: float, ffmpeg: str) -> None:
        self.stop()
        session = self._session = _Session()
        threading.Thread(
            target=self._play, args=(session, path, seconds, ffmpeg, time.monotonic()),
            name="audio-preview", daemon=True,
        ).start()

    def stop(self) -> None:
        self._session.cancel()

    def _play(self, session: _Session, path: Path, seconds: float, ffmpeg: str, start: float):
        try:
            import sounddevice as sd
        except Exception as exc:
            if not session.cancelled.is_set():
                session.error = f"静音预览，无法加载 sounddevice 或 PortAudio。{exc}"
            return

        try:
            # Some drivers allow only one active stream. Cancel superseded seeks
            # before opening the device, even when they were queued behind others.
            with self._device:
                if session.cancelled.is_set():
                    return
                command = [
                    ffmpeg, "-nostdin", "-loglevel", "error",
                    "-ss", f"{seconds:.6f}", "-i", str(path.resolve()),
                    "-map", "0:a:0", "-vn", "-ac", "2", "-ar", str(_RATE),
                    "-f", "s16le", "pipe:1",
                ]
                decoder = session.decoder = subprocess.Popen(
                    command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                try:
                    if not session.cancelled.is_set():
                        self._output(session, sd, decoder.stdout, start)
                    if not session.cancelled.is_set() and decoder.wait(timeout=2):
                        raise RuntimeError("FFmpeg 无法解码此音频。")
                finally:
                    if decoder.poll() is None:
                        with suppress(OSError):
                            decoder.kill()
                    decoder.stdout.close()
                    decoder.wait(timeout=2)
        except Exception as exc:
            if not session.cancelled.is_set():
                session.error = f"静音预览，请检查音频设备和 FFmpeg。{exc}"

    @staticmethod
    def _output(session, sd, pipe, start):
        # The callback never waits for the decoder. Queue at most 60 ms of PCM.
        blocks = queue.Queue(maxsize=6)
        finished = threading.Event()

        def output(buffer, frames, timing, status):
            buffer[:] = _SILENCE
            if session.cancelled.is_set():
                raise sd.CallbackAbort
            try:
                block = blocks.get_nowait()
            except queue.Empty:
                return
            if not block:
                raise sd.CallbackStop
            buffer[:len(block)] = block

        stream = sd.RawOutputStream(
            samplerate=_RATE, channels=2, dtype="int16", blocksize=_FRAMES,
            latency="low", callback=output, finished_callback=finished.set,
        )
        try:
            position = 0
            started = False
            while not session.cancelled.is_set():
                block = pipe.read(_BYTES)
                position += len(block) // 4
                # Skip elapsed blocks on slow device startup or decoder stalls
                # so the sound follows the GUI's monotonic preview clock.
                if block and position < (time.monotonic() - start) * _RATE:
                    continue
                deadline = time.monotonic() + 2
                while not session.cancelled.is_set():
                    try:
                        blocks.put(block, timeout=0.02)
                        break
                    except queue.Full:
                        if finished.is_set() or time.monotonic() > deadline:
                            raise RuntimeError("音频设备没有响应。")
                if session.cancelled.is_set():
                    return
                if not started:
                    stream.start()
                    started = True
                if not block:
                    while not session.cancelled.is_set() and not finished.wait(0.02):
                        if time.monotonic() > deadline:
                            raise RuntimeError("音频设备没有响应。")
                    return
        finally:
            stream.close()  # Discard pending output on cancellation.
