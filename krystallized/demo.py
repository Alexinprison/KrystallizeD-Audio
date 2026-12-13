"""Paired default music and drums, plus a synthetic WAV for the CLI demo."""
from __future__ import annotations

from dataclasses import fields
from functools import lru_cache
import hashlib
import tempfile
import wave
from pathlib import Path
from zipfile import BadZipFile

import numpy as np

ASSETS = Path(__file__).with_name("assets")
MUSIC = ASSETS / "Untitled.mp3"
DRUMS = ASSETS / "drum.mp3"
_CACHE = ASSETS / "preview.npz"

# Both tracks carry a 150 BPM tag. Their first downbeat is 27 ms into the
# decoded mix, with the matching drum transients about 52 samples later at 48 kHz.
BPM = 150.
FIRST_BEAT = .027
DRUM_OFFSET = -1.  # milliseconds

RATE = 48000


def loop() -> np.ndarray:
    seconds = 8
    audio = np.zeros((seconds * RATE, 2))
    rng = np.random.default_rng(53)
    chords = [(45, 52, 60, 64), (41, 48, 57, 60), (48, 55, 59, 64), (43, 50, 59, 62)]
    for step in range(32):
        t = np.arange(RATE * 2) / RATE
        beat = step * RATE // 4
        chord = chords[step // 8]
        note = chord[[1, 3, 2, 1, 3, 1, 2, 3][step % 8]] + 12
        pan = .3 * np.sin(step * 1.9)
        freq = 440 * 2 ** ((note - 69) / 12)
        phase = 2 * np.pi * t * freq
        lead = (.13 * np.sin(phase) + .04 * np.sin(phase * 2.006) + .025*np.sin(phase*3))
        lead *= np.minimum(1, t*90) * np.exp(-5*t)
        sound = lead[:, None] * [1+pan, 1-pan]
        if step % 8 == 0:
            for midi in chord:
                pitch = 440 * 2 ** ((midi - 69) / 12)
                env = np.minimum(1, t*4) * np.minimum(1, (2-t)*2)
                pad = np.sin(2*np.pi*t[:, None]*pitch*[.998, 1.002])
                sound += pad * (.064 * env[:, None])
        if step % 2 == 0:
            kick = .58*np.sin(2*np.pi*(54*t - 2.3*np.exp(-51*t))) * np.exp(-17*t)
            bass = .17*np.sin(2*np.pi*t*440*2**((chord[0]-81)/12)) * np.exp(-6*t)
            sound += (kick+bass)[:, None]
        noise = rng.normal(size=len(t))
        if step % 4 == 2:
            sound += (.10 * noise * np.exp(-21*t))[:, None]
        hat = np.diff(noise, prepend=0) * (.05 if step % 2 else .017) * np.exp(-55*t)
        sound += hat[:, None]
        stop = min(len(audio), beat + len(t))
        audio[beat:stop] += sound[:stop-beat]
        if stop-beat < len(t):
            audio[:len(t)-(stop-beat)] += sound[stop-beat:]
    return np.tanh(audio * 1.5).astype("float32")


def write_demo(path: Path, duration: float = 8) -> None:
    data = (loop() * 32767).astype("<i2")
    count = round(duration * RATE)
    with wave.open(str(path), "wb") as out:
        out.setparams((2, 2, RATE, count, "NONE", ""))
        while count > 0:
            out.writeframesraw(data[:count].tobytes())
            count -= len(data)


def _signature():
    digest = hashlib.sha256(f"features-v2:{DRUM_OFFSET}".encode())
    for path in (MUSIC, DRUMS):
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _analyze_demo():
    from .analysis import analyze, analyze_stem
    from .drums import prepare_stem
    from .media import find_ffmpeg

    ffmpeg = find_ffmpeg()
    raw = analyze(MUSIC, ffmpeg)
    with tempfile.TemporaryDirectory() as directory:
        aligned = Path(directory) / "drum.wav"
        prepare_stem(DRUMS, aligned, ffmpeg, raw.duration, DRUM_OFFSET)
        return raw, analyze_stem(aligned, ffmpeg)


def write_demo_cache(path: Path) -> None:
    """Precompute numeric features in the portable build. Never cache PCM or paths."""
    arrays = {}
    for prefix, analysis in zip(("mix_", "drum_"), _analyze_demo()):
        # Reading the BPM display may have cached derived data on this instance.
        # Persist only fields accepted by the Analysis constructor.
        for field in fields(analysis):
            value = getattr(analysis, field.name)
            if value is not None:
                arrays[prefix + field.name] = value
    np.savez_compressed(path, signature=_signature(), **arrays)


def _restore(data, prefix):
    from .analysis import Analysis

    fields = {}
    for key in data.files:
        if key.startswith(prefix):
            value = data[key]
            fields[key.removeprefix(prefix)] = value if value.ndim else value.item()
    return Analysis(**fields)


@lru_cache(maxsize=1)
def _features(signature):
    try:
        with np.load(_CACHE, allow_pickle=False) as data:
            if data["signature"].item() == signature:
                return _restore(data, "mix_"), _restore(data, "drum_")
    except (OSError, ValueError, TypeError, KeyError, EOFError, BadZipFile):
        pass  # A source checkout or a stale release can analyze the two files directly.
    return _analyze_demo()


def demo_features():
    """Share features between studio windows and component previews."""
    return _features(_signature())


def load_demo(folder: Path):
    """Keep independent playback and aligned drum sources for the current window."""
    from .drums import prepare_stem
    from .media import find_ffmpeg, read_track
    from .project import Project
    from .rhythm import BeatSettings, Segment

    ffmpeg = find_ffmpeg()
    raw, stem = demo_features()
    project = Project(MUSIC, read_track(MUSIC, ffmpeg), raw, ffmpeg)
    settings = BeatSettings(mode="manual", segments=[Segment(FIRST_BEAT, BPM)],
                            drums=False, drum_offset=DRUM_OFFSET)
    aligned = folder / "demo" / "aligned.wav"
    prepare_stem(DRUMS, aligned, ffmpeg, raw.duration, DRUM_OFFSET)
    return project, aligned, stem, settings
