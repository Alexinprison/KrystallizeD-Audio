"""Generate an original, deterministic, 120 BPM stereo demo without downloads."""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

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


def write_showcase(path: Path) -> None:
    """Write Supernova with standard RIFF INFO title and artist tags."""
    from .score import supernova

    def chunk(name: bytes, data: bytes) -> bytes:
        return name + len(data).to_bytes(4, "little") + data + b"\0" * (len(data) % 2)

    data = supernova(RATE)
    tags = chunk(b"INAM", b"Supernova\0") + chunk(b"IART", b"KrystallizeD Audio\0")
    with Path(path).open("wb") as stream:
        with wave.open(stream, "wb") as out:
            out.setparams((2, 2, RATE, len(data), "NONE", ""))
            out.writeframes(data.tobytes())
        stream.write(chunk(b"LIST", b"INFO" + tags))
        length = stream.tell() - 8
        stream.seek(4)
        stream.write(length.to_bytes(4, "little"))
