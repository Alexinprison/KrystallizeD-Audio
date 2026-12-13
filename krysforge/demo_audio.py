"""为模板预览生成一段“合成节拍”。

模板编辑器通常还没有导入歌曲。这里生成一套与真实分析结果同构的
60 fps 特征（频谱、波形、低频、起音、拍点等），让原版渲染内核可以
正常驱动所有音乐响应、关键帧和镜头动效。
"""
from __future__ import annotations

import math

import numpy as np


def _decay(t: np.ndarray, times: np.ndarray, tau: float, gain: np.ndarray | None = None) -> np.ndarray:
    """多个打击点的指数衰减包络之和。"""
    out = np.zeros_like(t, dtype=np.float32)
    if gain is None:
        gain = np.ones(len(times), dtype=np.float32)
    for when, value in zip(np.asarray(times, dtype=float), np.asarray(gain, dtype=float)):
        if when > t[-1] + 4 * tau:
            continue
        mask = t >= when
        out[mask] += (value * np.exp(-(t[mask] - when) / tau)).astype(np.float32)
    return np.clip(out, 0, 1.6)


def _spikes(n: int, fps: int, times: np.ndarray, values: np.ndarray) -> np.ndarray:
    out = np.zeros(n, dtype=np.float32)
    frames = np.rint(np.asarray(times) * fps).astype(int)
    keep = (frames >= 0) & (frames < n)
    np.maximum.at(out, frames[keep], np.asarray(values, dtype=np.float32)[keep])
    return out


def make_demo_analysis(engine, duration: float = 12.0, bpm: float = 120.0,
                       fps: int = 60, seed: int = 7, energy: float = 1.0):
    """返回 ``krystallized.analysis.Analysis`` 实例。

    ``engine`` 由 :func:`krysforge.compat.load_engine` 提供；这样做是为了
    使用原项目的同名 dataclass，保证渲染内核拿到完全一致的对象。
    """
    duration = max(2.0, float(duration))
    bpm = max(40.0, min(240.0, float(bpm)))
    n = max(1, int(math.ceil(duration * fps)))
    t = np.arange(n, dtype=np.float32) / fps
    rng = np.random.default_rng(seed)
    beat = 60.0 / bpm
    bar = beat * 4.0

    beat_count = int(duration / beat) + 2
    beat_times = np.arange(beat_count) * beat
    beat_times = beat_times[beat_times < duration]
    downbeats = beat_times[np.isclose(np.mod(beat_times, bar), 0, atol=1e-6)]

    kick_gain = np.where(np.mod(np.arange(len(beat_times)), 4) == 0, 1.0, 0.78)
    kick = _decay(t, beat_times, .13, kick_gain * .95)
    snare_times = beat_times[np.mod(np.arange(len(beat_times)), 4).astype(int) % 4 == 2]
    snare = _decay(t, snare_times, .11, np.full(len(snare_times), .8))
    hat_times = np.arange(0, duration, beat / 2)
    hat = _decay(t, hat_times, .045, np.where(np.mod(np.arange(len(hat_times)), 2) == 0, .55, .38))
    bass_times = beat_times[::2]
    bass = _decay(t, bass_times, .38, np.full(len(bass_times), .62))
    pad = (.30 + .10 * np.sin(2 * np.pi * t / max(bar * 2, 1e-6))).astype(np.float32)
    pad *= .8 + .2 * np.sin(2 * np.pi * t / max(bar, 1e-6) + .7)

    # 频谱：四个频段包络叠加，再随频带做倾斜。
    x = np.linspace(0, 1, 64, endpoint=False).astype(np.float32)
    low = np.clip(1.0 - x * 9.0, 0, 1)
    mid = np.exp(-((x - .34) / .20) ** 2)
    high = np.clip((x - .58) / .42, 0, 1)
    spectrum = (kick[:, None] * low[None, :] * 1.05
                + bass[:, None] * mid[None, :] * .55
                + snare[:, None] * mid[None, :] * .5
                + hat[:, None] * high[None, :] * .55
                + pad[:, None] * (.18 + .22 * mid[None, :]))
    # 轻微时间平滑，模拟 FFT 的连续感。
    padded = np.pad(spectrum, ((1, 1), (0, 0)), mode="edge")
    spectrum = (.2 * padded[:-2] + .6 * padded[1:-1] + .2 * padded[2:]).astype(np.float32)
    spectrum += rng.random((n, 64)).astype(np.float32) * .035
    spectrum = np.clip(spectrum * energy, 0, 1)

    # 波形：64 个采样点，包含低频主体与高频细节。
    sample_t = t[:, None] + np.linspace(0, 1.0 / fps, 64, endpoint=False)[None, :]
    phase = sample_t * 2 * np.pi
    wave = (np.sin(phase * 55.0) * kick[:, None] * .85
            + np.sin(phase * 110.0) * bass[:, None] * .35
            + np.sin(phase * 220.0 + .3) * pad[:, None] * .22
            + np.sin(phase * 330.0 + 1.1) * pad[:, None] * .12
            + np.sin(phase * 880.0) * hat[:, None] * .18)
    wave += rng.normal(0, .05, (n, 64)).astype(np.float32)
    wave = np.clip(wave, -1, 1)

    rms = np.clip(.52 * kick + .25 * snare + .12 * hat + .14 * pad, 0, 1)
    bass_env = np.clip(.85 * kick + .30 * bass, 0, 1)
    centroid = 1300 + 900 * snare + 2400 * hat + 350 * pad
    chord = np.array([0, 3, 7, 10], dtype=int)
    chroma = np.zeros((n, 12), dtype=np.float32)
    for i, note in enumerate(chord):
        chroma[:, note] = (.45 + .55 * (i == 0)) * (.35 + .65 * pad)
    chroma /= np.maximum(chroma.max(axis=1, keepdims=True), 1e-6)

    onset_values = np.concatenate([
        np.full(len(kick_times := beat_times), 1.0),
        np.full(len(snare_times), .72),
        np.full(len(hat_times), .34),
    ])
    onset_time_all = np.concatenate([kick_times, snare_times, hat_times])
    order = np.argsort(onset_time_all, kind="stable")
    onset_time_all = onset_time_all[order]
    onset_values = onset_values[order]
    onset = _spikes(n, fps, onset_time_all, onset_values)

    beat_flags = np.zeros(n, dtype=bool)
    beat_frames = np.rint(beat_times * fps).astype(int)
    beat_flags[beat_frames[beat_frames < n]] = True
    down_flags = np.zeros(n, dtype=bool)
    down_frames = np.rint(downbeats * fps).astype(int)
    down_flags[down_frames[down_frames < n]] = True

    strength = np.zeros(n, dtype=np.float32)
    for i, when in enumerate(beat_times):
        frame = int(round(when * fps))
        if frame < n:
            strength[frame] = 1.0 if i % 4 == 0 else .76

    pulse = np.zeros(n, dtype=np.float32)
    for i, when in enumerate(beat_times):
        start = int(round(when * fps))
        if start >= n:
            break
        stop = min(n, start + int(round(beat * 2 * fps)))
        age = t[start:stop] - when
        pulse[start:stop] = np.maximum(
            pulse[start:stop],
            (np.exp(-age / .20) * (.9 if i % 4 == 0 else .7)).astype(np.float32))

    rms_db = 20 * np.log10(np.maximum(rms * .92, 1e-5)).astype(np.float32)
    drum_db = 20 * np.log10(np.maximum(np.clip(kick * .9 + hat * .3, 0, 1), 1e-5)).astype(np.float32)

    return engine.Analysis(
        duration=duration,
        bpm=bpm,
        wave=wave,
        spectrum=spectrum,
        rms=rms.astype(np.float32),
        onset=onset,
        beat=beat_flags,
        pulse=pulse,
        centroid=centroid.astype(np.float32),
        chroma=chroma,
        bass=bass_env.astype(np.float32),
        beat_strength=strength,
        fps=fps,
        beat_times=beat_times,
        downbeat=down_flags,
        downbeat_times=downbeats,
        onset_times=onset_time_all,
        onset_values=onset_values,
        rms_db=rms_db,
        mix_db=rms_db,
        drum_db=drum_db,
        drum_delay=0.0,
    )


def groove_waveform(analysis, points: int = 320) -> list[float]:
    """时间轴缩略波形（0..1），与预览使用同一套合成音频。"""
    rms = np.asarray(analysis.rms, dtype=float)
    if rms.size == 0:
        return [0.0] * points
    idx = np.linspace(0, rms.size - 1, points).astype(int)
    values = rms[idx]
    peak = max(float(values.max()), 1e-6)
    return [float(v / peak) for v in values]
