"""Bounded-window audio analysis. The mono PCM stream is never used for export."""
from __future__ import annotations

import io
import math
import re
import subprocess
import threading
import wave
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import BinaryIO, Callable

import numpy as np

from .rhythm import Network, accents, align_beats, align_onsets, bar_starts, pulse_curve


@dataclass
class Analysis:
    """Row i covers time [i/fps, (i+1)/fps). Chroma is in C, C#, ..., B order."""

    duration: float
    bpm: float
    wave: np.ndarray
    spectrum: np.ndarray
    rms: np.ndarray
    onset: np.ndarray
    beat: np.ndarray
    pulse: np.ndarray
    centroid: np.ndarray
    chroma: np.ndarray
    bass: np.ndarray
    beat_strength: np.ndarray
    fps: int = 60
    beat_times: np.ndarray | None = None
    downbeat: np.ndarray | None = None
    drum_pulse: np.ndarray | None = None
    tempo_map: object | None = None
    # The existing rms feature is normalized per song. These absolute levels
    # keep an identical dBFS threshold meaningful between different stems.
    rms_db: np.ndarray | None = None
    drum_db: np.ndarray | None = None
    drum_delay: float = 0.
    downbeat_times: np.ndarray | None = None
    onset_times: np.ndarray | None = None
    # Independent drum layers can listen to the stem even while the rest of
    # the scene uses the mix. This aliases drum_db when following drums.
    stem_db: np.ndarray | None = None
    mix_db: np.ndarray | None = None
    onset_values: np.ndarray | None = None

    @cached_property
    def tempo_sections(self):
        from .tempo_display import detected_sections
        return detected_sections(self.beat_times, self.bpm)


def empty_analysis(duration: float) -> Analysis:
    # No PCM or FFT buffers are needed to place artwork. The repeated views
    # keep the existing frame-index contract while storing just two scalars.
    n = max(1, math.ceil(60*duration))
    zero = np.array(0., np.float32)
    silence = np.broadcast_to(zero, (n,))
    matrix = np.broadcast_to(zero, (n, 64))
    return Analysis(
        duration=duration, bpm=0., fps=60, wave=matrix, spectrum=matrix,
        rms=silence, onset=silence, beat=np.broadcast_to(False, (n,)),
        pulse=silence, centroid=silence, chroma=np.broadcast_to(zero, (n, 12)),
        bass=silence, beat_strength=silence,
    )


_RATE = 24000
_HOP = _RATE // 60
_FFT = 2048
_MARGIN = (_FFT - _HOP) // 2
_WINDOW = np.hanning(_FFT).astype(np.float32)
_HZ = np.fft.rfftfreq(_FFT, 1 / _RATE).astype(np.float32)
# At least one bin per bar, with progressively wider frequency bands.
_BANDS = np.arange(65) + np.geomspace(1, len(_HZ) - 64, 65).round().astype(int)
_NOTES = np.flatnonzero((_HZ >= 55) & (_HZ <= 5000))
_PITCH = np.rint(69 + 12 * np.log2(_HZ[_NOTES] / 440)).astype(int) % 12
_CLASSES = [_NOTES[_PITCH == i] for i in range(12)]
_WAVE_INDICES = np.linspace(0, _HOP, 64, endpoint=False).astype(int)


def _scaled(values: np.ndarray, reference: np.ndarray) -> np.ndarray:
    scale = max(float(np.percentile(reference, 99.5)), 1e-6)
    return np.clip(values / scale, 0, 1)


def _rhythm(flux: np.ndarray, rms: np.ndarray, low=None) -> tuple[float, np.ndarray, np.ndarray]:
    """Peak-pick spectral flux, estimate tempo, then trace a flexible beat grid."""
    n = len(flux)
    local = np.convolve(np.pad(flux, 10), np.full(21, 1 / 21, np.float32), "valid")
    novelty = np.maximum(flux - 1.25 * local, 0)
    left, right = np.pad(novelty, (1, 0))[:-1], np.pad(novelty, (0, 1))[1:]
    peaks = np.flatnonzero((novelty > left) & (novelty >= right) & (novelty > 1e-4))
    onset = np.zeros(n, np.float32)
    if peaks.size:
        # A centred FFT sees transients one or two hops early. Snap each peak
        # to a nearby attack, excluding false attacks from end padding.
        rise = np.diff(rms, prepend=0)
        candidates = np.minimum(peaks[:, None] + np.arange(3), n - 1)
        attacks = rise[candidates]
        times = candidates[np.arange(len(peaks)), attacks.argmax(axis=1)]
        valid = (peaks < n - 3) | (peaks == 0) | (attacks.max(axis=1) > 0.10 * rms.max())
        peaks = peaks[valid]
        if peaks.size:
            np.maximum.at(onset, times[valid], _scaled(novelty[peaks], novelty[peaks]))
    if low is not None and n > 4:
        # Sustained bleed can mask quiet kicks in the full-band flux. Detect
        # a sharp low-band rise relative to its own pre-attack floor instead.
        change = low - np.pad(low[:-2], (2, 0))
        rising = ((change > np.maximum(.28*rms, .46*low)) & (change > 1e-5)
                  & (change > np.r_[0., change[:-1]]) & (change >= np.r_[change[1:], 0.]))
        ix = np.flatnonzero(rising)
        if ix.size:
            peaks = np.clip(ix[:, None] + np.arange(-2, 3), 0, n-1)
            # Merge near-coincident broadband attacks to avoid double hits.
            existing = onset[peaks]
            slot = np.where(existing.max(axis=1) > .06, peaks[np.arange(len(ix)),
                            existing.argmax(axis=1)], ix)
            np.maximum.at(onset, slot, _scaled(change[ix], change[ix]))
    beat = np.zeros(n, dtype=bool)
    bpm = 0.0
    if np.count_nonzero(onset > 0.1) >= 4:
        # Autocorrelation with a weak preference for tempos near 120 BPM.
        env = np.convolve(onset, np.array([0.5, 1, 0.5], np.float32), "same")
        lags = np.arange(18, 61)  # 60–200 BPM
        corr = np.array([env[k:] @ env[:-k] for k in lags]) / (env @ env)
        best = int(np.argmax(corr / (1 + 0.1 * np.log2(lags / 30) ** 2 + lags / 600)))
        if corr[best] >= 0.18:
            period = int(lags[best])
            bpm = 3600.0 / period
            # Maximise accumulated onset strength, penalising tempo changes.
            # Missing beats may bridge a gap, but never flash during silence.
            gaps = np.arange(round(0.75 * period), round(1.25 * period) + 1)
            cost = 16 * np.log(gaps / period) ** 2
            previous = np.full(n, -1, dtype=int)
            score = onset.astype(float)
            for i in range(int(gaps[0]), n):
                count = min(len(gaps), i - int(gaps[0]) + 1)
                candidates = score[i - gaps[:count]] - cost[:count]
                j = int(candidates.argmax())
                if candidates[j] > 0:
                    previous[i] = i - gaps[j]
                    score[i] += candidates[j]
            current = int(score.argmax())
            while current >= 0:
                beat[current] = onset[current] > 0.1
                current = previous[current]

    return bpm, onset, beat


def _low_envelope(low: np.ndarray, rms: np.ndarray) -> np.ndarray:
    # Normalize against both the track and its sub-band. A high flute note
    # should not amplify spectral leakage into a full-scale bass response.
    scale = max(float(np.percentile(low, 99.5)), float(np.percentile(rms, 99.5)) * .25, 1e-5)
    target = np.clip(low / scale, 0, 1)
    result = np.empty_like(target)
    current = 0.
    for i, value in enumerate(target.tolist()):
        current += (value-current) * (.52 if value > current else .125)
        result[i] = current
    return result


def _check_cancel(cancel: threading.Event | None) -> None:
    if cancel is not None and cancel.is_set():
        raise InterruptedError("已取消音频分析。")


class _WaveStream:
    """Adapt integer PCM WAV blocks to the same mono f32le stream as FFmpeg."""

    def __init__(self, source: wave.Wave_read, seconds: float | None):
        self.source = source
        self.rate = source.getframerate()
        self.channels = source.getnchannels()
        self.width = source.getsampwidth()
        if self.rate <= 0 or self.width not in (1, 2, 3, 4):
            raise ValueError("WAV 采样率或位深无效。仅支持 8、16、24、32 位整数 PCM 预览。")
        self.frames = source.getnframes()
        if seconds is not None and seconds < self.frames / self.rate:
            self.frames = max(1, round(seconds * self.rate))
        self.length = max(1, round(self.frames * _RATE / self.rate)) if self.frames else 0
        self.position = 0
        # Leave headroom below the output Nyquist frequency. Reading extra
        # samples at both edges keeps the FIR continuous across blocks.
        self.margin = 0
        if self.rate > _RATE:
            self.margin = min(256, math.ceil(16 * self.rate / _RATE))
            cutoff = 0.90 * _RATE / self.rate
            taps = np.sinc(cutoff * np.arange(-self.margin, self.margin + 1))
            taps *= np.hanning(len(taps))
            self.filter = (taps / taps.sum()).astype(np.float32)

    def read(self, size: int) -> bytes:
        # A corrupt header can claim huge sample rates or channel counts.
        block = max(1, (1 << 20) * _RATE // (self.channels * self.rate))
        end = min(self.length, self.position + min(block, size // 4))
        if end == self.position:
            return b""
        positions = np.arange(self.position, end) * (self.rate / _RATE)
        start = max(0, int(positions[0]) - self.margin)
        stop = min(self.frames, int(positions[-1]) + 2 + self.margin)
        self.source.setpos(start)
        raw = self.source.readframes(stop - start)
        if len(raw) != (stop - start) * self.width * self.channels:
            raise ValueError("WAV 文件不完整，采样数据比文件头声明的短。")
        if self.width == 1:
            samples = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128
        elif self.width == 3:
            # Left-align the little-endian 24-bit word in a signed 32-bit one.
            octets = np.frombuffer(raw, np.uint8).reshape(-1, 3)
            words = octets @ np.array([256, 65536, 16777216], dtype=np.int32)
            samples = words.astype(np.float32) / 2147483648.0
        else:
            samples = np.frombuffer(raw, f"<i{self.width}").astype(np.float32)
            samples /= float(1 << (8 * self.width - 1))
        mono = samples.reshape(-1, self.channels).mean(axis=1)
        if self.margin:
            mono = np.convolve(np.pad(mono, self.margin), self.filter, mode="valid")
        self.position = end
        resampled = np.interp(positions - start, np.arange(len(mono)), mono)
        return resampled.astype("<f4").tobytes()


def _extract(
    stream: BinaryIO | _WaveStream,
    report: Callable[[float], None],
    cancel: threading.Event | None,
) -> Analysis | None:
    # Discard PCM after each block, retaining only the overlap for the next FFT.
    pending = np.zeros(_MARGIN, np.float32)
    samples = 0
    previous = np.zeros((1, len(_HZ)), np.float32)
    blocks = []
    fine=[]
    network=Network()
    while True:
        _check_cancel(cancel)
        raw = stream.read(120 * _HOP * 4)
        if raw:
            chunk = np.frombuffer(raw, dtype="<f4")
            samples += len(chunk)
            pending = np.concatenate((pending, np.clip(np.nan_to_num(chunk), -1, 1)))
            count = (len(pending) - 2 * _MARGIN) // _HOP
            if count < 1:
                continue
        else:
            count = math.ceil((len(pending) - _MARGIN) / _HOP)
            if count < 1:
                break
            pending = np.pad(pending, (0, count * _HOP + 2 * _MARGIN - len(pending)))

        pcm = pending[_MARGIN : _MARGIN + count * _HOP].reshape(count, _HOP)
        fine.append(np.sqrt(np.mean(pcm.reshape(-1,100)**2,axis=1)))
        network.feed(pcm.ravel())
        wave = pcm[:, _WAVE_INDICES]
        rms = np.sqrt(np.mean(pcm ** 2, axis=1))
        windows = np.lib.stride_tricks.sliding_window_view(pending, _FFT)[::_HOP]
        mag = np.abs(np.fft.rfft(windows * _WINDOW, axis=1)).astype(np.float32)
        mag *= 2 / _WINDOW.sum()
        centroid = (mag * _HZ).sum(axis=1) / np.maximum(mag.sum(axis=1), 1e-8)
        power = mag ** 2
        chroma = np.stack([power[:, bins].sum(axis=1) for bins in _CLASSES], axis=1)
        chroma /= np.maximum(chroma.max(axis=1, keepdims=True), 1e-12)
        compressed = np.log1p(80 * mag)
        bars = np.maximum.reduceat(compressed, _BANDS[:-1], axis=1)
        delta = np.diff(compressed, axis=0, prepend=previous)
        flux = np.maximum(delta, 0).mean(axis=1)
        previous = compressed[-1:].copy()
        # One-sided Hann-windowed RMS, approximately 30–160 Hz.
        low = np.sqrt(power[:, 3:14].sum(axis=1) / 3)
        blocks.append((wave, rms, centroid, chroma, bars, flux, low))
        report(samples / _RATE)
        if not raw:
            break
        pending = pending[count * _HOP :]

    if not samples:
        return None
    _check_cancel(cancel)
    wave, rms, centroid, chroma, bars, flux, low = (np.concatenate(parts) for parts in zip(*blocks))
    base = _rhythm(flux, rms, low)
    logits=network.finish() if np.count_nonzero(base[1]>.085)>=4 else None
    fine=np.concatenate(fine)
    bpm, onset, beat, times, down = align_beats(base, logits, fine, rms)
    onset=align_onsets(onset,fine)
    # Ignore low-confidence residuals. Within a 50 ms attack, keep only the
    # strongest peak rather than reporting the same onset on adjacent hops.
    peaks = np.flatnonzero(onset >= .10)
    selected = []
    for i in peaks:
        if selected and i - selected[-1] <= 2:
            if onset[i] > onset[selected[-1]]:
                selected[-1] = i
        else:
            selected.append(i)
    gated = np.zeros_like(onset)
    gated[selected] = onset[selected]
    onset = gated
    down_times, down = bar_starts(times, down, onset, low, 60)
    _check_cancel(cancel)
    bass = _low_envelope(low, rms)
    strength = accents(beat, down, onset)
    return Analysis(
        duration=samples / _RATE, bpm=bpm, wave=wave, spectrum=_scaled(bars, bars.max(axis=1)),
        rms=_scaled(rms, rms), rms_db=20*np.log10(np.maximum(rms, 1e-6)),
        onset=onset, beat=beat, pulse=pulse_curve(strength, 60), centroid=centroid,
        chroma=chroma, bass=bass, beat_strength=strength, beat_times=times,downbeat=down,
        downbeat_times=down_times, onset_times=np.flatnonzero(onset)/60,
    )


def analyze_pcm(samples: np.ndarray) -> Analysis:
    """Analyze a 24 kHz mono float signal already in memory."""
    samples = np.asarray(samples, dtype="<f4")
    if samples.ndim != 1 or not samples.size:
        raise ValueError("请提供非空的 24 kHz 单声道音频数组。")
    return _extract(io.BytesIO(samples.tobytes()), lambda _: None, None)


def _validate(path: Path, seconds: float | None, cancel: threading.Event | None) -> Path:
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"找不到音频文件：{path}")
    if seconds is not None and (not math.isfinite(seconds) or seconds <= 0):
        raise ValueError("截取时长必须为正数。")
    _check_cancel(cancel)
    return path


def analyze_wav(
    path: Path,
    seconds: float | None = None,
    progress: Callable[[float], None] = lambda _: None,
    cancel: threading.Event | None = None,
) -> Analysis:
    """Preview uncompressed integer PCM WAV when FFmpeg is unavailable."""
    path = _validate(path, seconds, cancel)
    progress(0.0)
    try:
        with wave.open(str(path), "rb") as source:
            stream = _WaveStream(source, seconds)
            if not stream.length:
                raise ValueError("WAV 文件中没有音频采样。")

            def report(decoded: float) -> None:
                progress(min(0.98, 0.98 * decoded * _RATE / stream.length))

            result = _extract(stream, report, cancel)
    except (wave.Error, EOFError) as exc:
        raise ValueError("无法读取 WAV。未安装 FFmpeg 时只能预览整数 PCM WAV 文件。") from exc
    _check_cancel(cancel)
    if result is None:
        raise ValueError("WAV 文件中没有音频采样。")
    progress(1.0)
    return result


def analyze(
    path: Path,
    ffmpeg: str,
    seconds: float | None = None,
    progress: Callable[[float], None] = lambda _: None,
    cancel: threading.Event | None = None,
) -> Analysis:
    """Decode the first audio stream and return 60 Hz visual features."""
    path = _validate(path, seconds, cancel)
    progress(0.0)
    args = [ffmpeg, "-nostdin", "-hide_banner", "-nostats", "-i", str(path.resolve()),
            "-map", "0:a:0", "-vn"]
    if seconds is not None:
        args.extend(["-t", f"{seconds:.9f}"])
    args.extend(["-ar", str(_RATE), "-ac", "1", "-f", "f32le", "pipe:1"])
    try:
        process = subprocess.Popen(
            args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except OSError as exc:
        raise RuntimeError(f"无法启动 FFmpeg，请检查安装和路径：{ffmpeg}") from exc

    # Drain diagnostics concurrently so a noisy decoder cannot block the PCM pipe.
    duration = seconds
    detail = ""

    def read_log() -> None:
        nonlocal duration, detail
        for line in process.stderr:
            match = re.search(rb"Duration: (\d+):(\d+):([\d.]+)", line)
            if match:
                h, m, s = map(float, match.groups())
                length = h * 3600 + m * 60 + s
                if length > 0:
                    duration = min(length, seconds) if seconds else length
            if line.strip():
                detail = line.decode("utf-8", errors="replace").strip()[:300]

    last = 0.0

    def report(decoded: float) -> None:
        nonlocal last
        total = duration or (decoded + 30)
        value = min(0.98, decoded / total * 0.98)
        if value > last:
            progress(value)
            last = value

    with process:
        log_reader = threading.Thread(target=read_log, daemon=True)
        log_reader.start()
        try:
            result = _extract(process.stdout, report, cancel)
            code = process.wait()
        finally:
            if process.poll() is None:
                process.kill()
            log_reader.join()
    _check_cancel(cancel)
    if code or result is None:
        raise ValueError(f"无法解码音频，文件可能为空、已损坏或格式不支持。{detail}")
    progress(1.0)
    return result


def analyze_stem(
    path: Path,
    ffmpeg: str,
    progress: Callable[[float], None] = lambda _: None,
    cancel: threading.Event | None = None,
) -> Analysis:
    """Analyze prepare_stem's aligned PCM WAV, keeping stereo RMS in dBFS.

    Beat and spectrum analysis uses a mono mix. Meter the original channels
    before downmixing so a wide stereo drum hit cannot cancel itself out.
    """
    result = analyze(path, ffmpeg, progress=lambda p: progress(p*.97), cancel=cancel)
    with wave.open(str(path), "rb") as stream:
        rate, channels = stream.getframerate(), stream.getnchannels()
        hop = rate // result.fps
        if stream.getsampwidth() != 2 or not hop or rate % result.fps:
            raise ValueError("请使用已对齐的 44.1 kHz、16 位 PCM 鼓轨。")
        n = len(result.rms)
        levels = np.full(n, -120., np.float32)
        for start in range(0, n, 120):
            _check_cancel(cancel)
            count = min(120, n - start)
            block = np.frombuffer(stream.readframes(count*hop), "<i2").astype(np.float32)
            if not block.size:
                break
            # Only the last, partial frame can need padding.
            if len(block) < count*hop*channels:
                block = np.pad(block, (0, count*hop*channels - len(block)))
            samples = block.reshape(count, hop*channels) / 32768.
            power = np.mean(samples**2, axis=1)
            levels[start:start+count] = 10*np.log10(np.maximum(power, 1e-12))
            progress(.97 + .03*(start + count)/n)
    _check_cancel(cancel)
    result.rms_db = levels
    progress(1.)
    return result
