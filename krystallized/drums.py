"""Sample-accurate alignment of a user-supplied drum recording."""
from __future__ import annotations

import math
import os
import re
import subprocess
import tempfile
import threading
import wave
from contextlib import contextmanager
from pathlib import Path

import numpy as np

from .media import _NO_WINDOW

RATE = 44100
_BLOCK = 65536


def _check(cancel):
    if cancel is not None and cancel.is_set():
        raise InterruptedError("已取消鼓组处理。")


class _Decoder:
    """Resample only the first audio stream, with one fixed sample clock."""
    def __init__(self, source, ffmpeg, cancel):
        self.cancel = cancel
        self.total = 0
        self.detail = ""
        args = [ffmpeg, "-nostdin", "-hide_banner", "-nostats", "-xerror",
                "-i", str(source.resolve()), "-map", "0:a:0", "-vn", "-ar",
                str(RATE), "-ac", "2", "-f", "f32le", "pipe:1"]
        self.proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     creationflags=_NO_WINDOW)
        self.reader = threading.Thread(target=self._drain, daemon=True)
        self.reader.start()

    def _drain(self):
        # Drain diagnostics even while the caller is processing a block.
        for line in self.proc.stderr:
            match = re.search(rb"Duration: (\d+):(\d+):([\d.]+)", line)
            if match:
                h, m, s = map(float, match.groups())
                self.total = round((h*3600 + m*60 + s)*RATE)
            if line.strip():
                self.detail = line.decode("utf-8", "replace").strip()[:240]

    def read(self, frames):
        _check(self.cancel)
        raw = self.proc.stdout.read(frames*8)
        _check(self.cancel)
        if len(raw) < frames*8:
            code = self.proc.wait()
            self.reader.join()
            if code or len(raw) % 8:
                raise ValueError(f"音频解码失败。{self.detail}")
        x = np.frombuffer(raw, "<f4").reshape(-1, 2)
        return np.clip(np.nan_to_num(x), -1., 1.)

    def close(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait()
        self.reader.join()
        self.proc.stdout.close()
        self.proc.stderr.close()


@contextmanager
def _output(source, output, ffmpeg, progress, cancel):
    """Keep an existing output untouched through cancellation and decode errors."""
    source, output = Path(source), Path(output)
    if not source.is_file():
        raise FileNotFoundError(f"找不到音频文件。{source}")
    if output.exists() and output.samefile(source):
        raise ValueError("鼓轨输出不能覆盖输入音频。")
    _check(cancel)
    progress(0.)
    _check(cancel)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = tempfile.NamedTemporaryFile(dir=output.parent, suffix=".wav", delete=False)
    try:
        with temporary, wave.open(temporary, "wb") as stream:
            stream.setparams((2, 2, RATE, 0, "NONE", ""))
            decoder = _Decoder(source, ffmpeg, cancel)
            try:
                yield decoder, stream
            finally:
                decoder.close()
            if not stream.tell():
                raise ValueError("音频文件中没有可用的采样。")
        _check(cancel)
        os.replace(temporary.name, output)
    finally:
        Path(temporary.name).unlink(missing_ok=True)
    progress(1.)


def _write(stream, pcm):
    # Keep the same gain across chunks. Per-block normalisation would pump
    # quiet passages and fabricate onsets at block boundaries.
    data = np.rint(pcm*32768.).clip(-32768, 32767).astype("<i2")
    stream.writeframesraw(data.tobytes())


def prepare_stem(source: Path, output: Path, ffmpeg: str, duration: float, offset_ms=0.,
                 progress=lambda v: None, cancel=None) -> None:
    """Align a user-provided stem to the song. Positive offsets delay it."""
    if not math.isfinite(duration) or duration <= 0 or not math.isfinite(offset_ms):
        raise ValueError("请检查音频时长与鼓轨偏移。")
    total = max(1, round(duration*RATE))
    offset = round(offset_ms * RATE / 1000)
    with _output(source, output, ffmpeg, progress, cancel) as (decoder, stream):
        data = decoder.read(_BLOCK)
        if not len(data):
            raise ValueError("鼓轨没有可用的采样。")
        # Moving a stem earlier discards audio from its beginning.
        skip = max(0, -offset)
        while skip and len(data):
            take = min(skip, len(data))
            skip -= take
            data = data[take:]
            if not len(data):
                data = decoder.read(_BLOCK)
        delay = max(0, offset)
        while stream.tell() < total:
            _check(cancel)
            n = min(_BLOCK, total-stream.tell())
            if delay:
                k = min(delay,n)
                stream.writeframesraw(bytes(k*4))
                delay -= k
            elif not len(data):
                stream.writeframesraw(bytes(n*4))
            else:
                _write(stream, data[:n])
                if stream.tell() < total:
                    data = decoder.read(_BLOCK)
            progress(.99*stream.tell()/total)
