"""Offline drum isolation and alignment. Process bounded stereo blocks, not whole songs."""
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

import cv2
import numpy as np

from .media import _NO_WINDOW

RATE = 44100
DRUM_MODEL_ENV = "KRYSTALLIZED_DRUM_MODEL"
_SEGMENT = 343980
_OVERLAP = _SEGMENT // 4
_STRIDE = _SEGMENT - _OVERLAP
_FFT = 1024
_HOP = _FFT // 4
_TIME_RADIUS = 14
_GUARD = _FFT + _TIME_RADIUS * _HOP
_BLOCK = 256 * _HOP
_WINDOW = np.hanning(_FFT + 1)[:-1].astype(np.float32)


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
        # Keep stderr flowing even while inference is busy with a previous block.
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


def _isolate(block, frames):
    """Harmonic/percussive separation using stereo-linked median masks."""
    # Include both past and future context around the requested waveform.
    # Each block begins on an integer hop so chunk boundaries are inaudible.
    windows = np.lib.stride_tricks.sliding_window_view(block, _FFT, axis=0)[::_HOP]
    stft = np.fft.rfft(windows * _WINDOW, axis=-1).astype(np.complex64, copy=False)
    mag = np.abs(stft[:, 0]) + np.abs(stft[:, 1])
    horizontal = np.lib.stride_tricks.sliding_window_view(mag, 2*_TIME_RADIUS+1, axis=0)
    harmonic = np.median(horizontal, axis=-1)
    core = slice(_TIME_RADIUS, -_TIME_RADIUS)
    transient = mag[core]
    vertical = np.lib.stride_tricks.sliding_window_view(
        np.pad(transient, ((0, 0), (4, 4)), mode="reflect"), 9, axis=1)
    percussion = np.median(vertical, axis=-1)
    # A kick can occupy just the bottom few bins. Preserve low-frequency
    # attacks that a broad frequency median would otherwise remove.
    lift = np.maximum(0., transient[:, :6] - harmonic[:, :6])
    percussion[:, :6] = np.maximum(percussion[:, :6], .94*lift)
    # A soft Wiener-like mask leaves both channels' phase relationship intact.
    p = percussion**3
    mask = p / (p + (1.32*harmonic)**3 + 1e-10)
    # A quiet stationary harmonic can leak through neighbouring noisy bins.
    # Require a local rise for full gain, keeping a floor for snare tails.
    mask *= .18 + .82*np.clip((transient-.87*harmonic)/(1.12*harmonic+1.e-6), 0., 1.)
    mask = cv2.GaussianBlur(mask, (3, 3), .56)
    recovered = np.fft.irfft(stft[core] * mask[:, None, :], axis=-1)
    recovered *= _WINDOW / 1.5  # squared periodic Hann sums to 1.5 at 75% overlap
    n = math.ceil(frames / _HOP)
    result = np.zeros((n, 2, _HOP), np.float32)
    for j in range(4):
        result += recovered[4-j:4-j+n, :, j*_HOP:(j+1)*_HOP]
    return result.transpose(0, 2, 1).reshape(-1, 2)[:frames]


def _fast(decoder):
    pending = np.pad(decoder.read(_BLOCK + _GUARD), ((_GUARD, 0), (0, 0)))
    while len(pending) > _GUARD:
        frames = min(_BLOCK, len(pending)-_GUARD)
        padding = math.ceil(frames/_HOP)*_HOP + 2*_GUARD - len(pending)
        block = np.pad(pending, ((0, padding), (0, 0))) if padding else pending
        yield _isolate(block, frames)
        if frames < _BLOCK:
            break
        pending = np.concatenate((pending[_BLOCK:], decoder.read(_BLOCK)))


def drum_model_path(model_path=None) -> Path:
    """Only an explicitly selected, user-supplied model can enable studio mode."""
    model_path = model_path or os.environ.get(DRUM_MODEL_ENV)
    if not model_path:
        raise FileNotFoundError(
            f"精细分离需自备有权使用的 ONNX 模型。请用 --drum-model 或 {DRUM_MODEL_ENV} "
            "指定本地文件，或改用 --separate-drums fast。")
    path = Path(model_path).expanduser()
    if path.suffix.lower() != ".onnx" or not path.is_file():
        raise FileNotFoundError(f"请指定可用的本地 .onnx 文件，或选择快速分离。当前路径为 {path}")
    return path


def _load_model(model_path):
    # Local HT-Demucs FT drum specialist. The graph contains the STFT, so
    # onnxruntime accepts raw stereo channels and returns four stereo stems.
    try:
        import onnxruntime as ort
    except (ImportError, OSError) as exc:
        raise RuntimeError("无法加载 ONNX Runtime。可选择快速分离。") from exc
    options = ort.SessionOptions()
    # Folding the graph's large STFT constants at startup costs several GB.
    # Keep the compact weights and release temporary tensors between chunks.
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
    options.enable_mem_pattern = False
    options.enable_cpu_mem_arena = False
    options.intra_op_num_threads = min(6, os.cpu_count() or 1)
    options.inter_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    try:
        session = ort.InferenceSession(str(model_path), sess_options=options,
                                       providers=["CPUExecutionProvider"])
    except Exception as exc:
        raise ValueError("无法加载自备鼓组模型，请检查 ONNX 文件或改用快速分离。") from exc
    return session, ort.RunOptions()


def _studio(decoder, cancel, model_path):
    block = decoder.read(_SEGMENT)
    if not len(block):
        return
    session, run = _load_model(model_path)
    _check(cancel)
    finished = threading.Event()

    def interrupt():
        # ONNX Runtime can abort a long inference between operators.
        while not finished.wait(.08):
            if cancel.is_set():
                run.terminate = True
                return

    if cancel is not None:
        threading.Thread(target=interrupt, daemon=True).start()
    try:
        fade = np.linspace(0., 1., _OVERLAP, dtype=np.float32)[:, None]
        previous = None
        while True:
            _check(cancel)
            mix = np.zeros((1,2,_SEGMENT), np.float32)
            mix[0,:,:len(block)] = block.T
            try:
                stems = session.run(["stems"], {"mix":mix}, run)[0]
            except Exception as exc:
                _check(cancel)
                raise RuntimeError("精细分离失败。请使用兼容 HT-Demucs FT 鼓组的 ONNX 模型，或改用快速分离。") from exc
            _check(cancel)
            if getattr(stems, "shape", None) != (1, 4, 2, _SEGMENT) or stems.dtype != np.float32:
                raise ValueError("模型应输出 float32 的 stems [1, 4, 2, 343980]，第一轨为鼓组。")
            drums = stems[0, 0].T
            if not np.isfinite(drums).all():
                raise RuntimeError("鼓轨模型返回无效音频，请使用快速分离。")
            if previous is not None:
                drums[:_OVERLAP] = previous*(1-fade) + drums[:_OVERLAP]*fade
            if len(block) < _SEGMENT:
                yield drums[:len(block)]
                break
            yield drums[:_STRIDE]
            fresh = decoder.read(_STRIDE)
            if not len(fresh):
                yield drums[_STRIDE:]
                break
            previous = drums[_STRIDE:].copy()
            block = np.concatenate((block[_STRIDE:],fresh))
    finally:
        finished.set()


def separate(source: Path, output: Path, ffmpeg: str, progress=lambda v: None,
             cancel=None, method="fast", *, model_path=None) -> None:
    """Create a sample-aligned, stereo 44.1 kHz, signed 16-bit drums WAV."""
    if method not in ("fast", "studio"):
        raise ValueError("未知的鼓组分离模式。")
    if method == "studio":
        model_path = drum_model_path(model_path)
        if Path(output).exists() and Path(output).samefile(model_path):
            raise ValueError("鼓轨输出不能覆盖模型文件。")
    with _output(source, output, ffmpeg, progress, cancel) as (decoder, stream):
        chunks = _fast(decoder) if method == "fast" else _studio(decoder, cancel, model_path)
        progress(.01)
        _check(cancel)
        try:
            for chunk in chunks:
                _check(cancel)
                _write(stream, chunk)
                done = stream.tell()
                total = decoder.total or (done+30*RATE)
                progress(.01 + .98*min(1., done/total))
                _check(cancel)
        finally:
            chunks.close()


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
