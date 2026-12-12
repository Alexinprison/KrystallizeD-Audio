"""Supernova. An original 180 BPM, F-sharp minor miniature for the editor.

The score runs on a sixteenth-note grid. Oscillators, drum transients and
ambience are synthesized locally. No input recordings or sound bank are used.
"""
from __future__ import annotations

import math

import numpy as np


def supernova(rate: int) -> np.ndarray:
    """Return exactly sixteen seconds of stereo signed 16-bit PCM."""
    rng = np.random.default_rng(319)
    tick = rate // 12
    length = 16 * rate
    tau = math.tau
    time = np.arange(2 * rate, dtype=np.float32) / rate
    instruments = np.zeros((2, length), np.float32)
    kit = np.zeros_like(instruments)
    duck = np.ones(length, np.float32)

    def hz(key):
        return 440 * 2 ** ((key - 69) / 12)

    def noise(t):
        return rng.standard_normal(t.size, dtype=np.float32)

    def add(bus, start, sound, level=1., pan=0.):
        offset = round(start * tick)
        n = min(sound.shape[-1], length - offset)
        if n <= 0:
            return
        bus[0, offset:offset+n] += level * (1-pan) * sound[:n]
        bus[1, offset:offset+n] += level * (1+pan) * sound[:n]

    def gate(t, attack, release):
        return np.minimum(1, t / attack) * np.minimum(1, t[::-1] / release)

    # Pitched kick with a short hard beater and a rounded 48 Hz tail.
    t = time[:4*tick]
    pitch = tau * (48*t + 2.18 * (1 - np.exp(-55*t)))
    body = np.sin(pitch) + .17 * np.sin(2*pitch - .35) + .18 * noise(t) * np.exp(-350*t)
    kick = np.tanh(1.58 * body) * np.exp(-10.8*t) * gate(t, .0006, .04)
    recovery = 1 - .89 * np.exp(-np.maximum(0, t-.043)*14)

    # A woody shell, a cluster of three near-simultaneous claps and a wire tail.
    t = time[:4*tick]
    shell = np.sin(tau * (191*t - .84 * np.exp(-64*t))) * np.exp(-24*t)
    wire = np.convolve(noise(t), np.array([.2, .4, .2, -.2, -.4, -.2], 'f'), 'same')
    smack = (.56*wire + .15*noise(t)) * np.exp(-61*t)*gate(t, .0005, .03)
    snap = np.exp(-14*t)
    for lag in (.003, .011, .019):
        snap += .68*np.exp(-np.abs(t-lag)*380)
    snare = (.62*shell + .36*wire*snap) * gate(t, .0005, .02)
    t = time[:3*tick]
    metal = np.convolve(noise(t), np.array([.24, .56, 0, -.56, -.24], 'f'), 'same')
    closed = metal * np.exp(-71*t) * gate(t, .001, .01)
    open_hat = metal * np.exp(-19*t) * gate(t, .002, .02)
    t = time[:rate]
    air = np.convolve(noise(t), np.ones(6, 'f') / 2.45, 'same')
    crash = (air + .44 * noise(t)) * np.exp(-4.3*t) * gate(t, .004, .12)

    def impact(at, gain):
        add(kit, at, kick, gain)
        i = at * tick
        if i:
            duck[i-168:i] *= np.linspace(1., .11, 168, dtype=np.float32)
        duck[i:i+len(recovery)] = np.minimum(duck[i:i+len(recovery)], recovery)

    # Open voicings over a mono sub. Detuned partials live above the bass range.
    chords = [
        (38, 54, 57, 61, 64),  # Dmaj9
        (33, 52, 57, 59, 61),  # Aadd9
        (28, 52, 56, 59, 61),  # E6
        (30, 49, 57, 61, 68),  # F#m(add9)
    ]
    sections = [(0, 16, 0), (16, 16, 1), (32, 16, 2), (48, 12, 0), (60, 10, 2)]
    sections += [(72+16*i, 16, key) for i, key in enumerate((3, 0, 1, 2, 0, 2))]
    sections.append((168, 24, 3))
    for start, span, number in sections:
        chord = chords[number]
        t = time[:tick*span]
        drop = 72 <= start < 168
        tail = start >= 168
        env = gate(t, .021 if drop else .18, .13 if not tail else 1.5)
        if drop:
            # Off-beat swells with a second, shorter stab on the last two eighths.
            swell = np.interp(t, [0, .18, .45, .56, .64, .72, .89, 1, 1.08, 1.23, 1.33],
                              [1, .98, .86, .18, .85, 1, .8, .3, .11, .91, .1]).astype('f')
            env *= swell
        for j, note in enumerate(chord[1:]):
            phase = tau * hz(note) * t
            for side in (0, 1):
                detune = (2*side-1) * (.0026+.0007*j) * (-1)**j
                x = phase*(1+detune) + j*1.9
                voice = np.sin(x) + .46 * np.sin(2*x + .42)
                if drop:
                    voice += .26*np.sin(3*x) + .14*np.sin(4*x + .5) + .11*np.sin(5*x)
                instruments[side, start*tick:(start+span)*tick] += voice * env * (.099 if drop else .063)
        phase = tau * hz(chord[0]) * t
        sub = np.sin(phase)
        if drop:
            grit = np.tanh(2.4*np.sin(phase*2 + .64*np.sin(phase*1.004)))
            sub += .47 * grit + .08 * np.sin(phase*5)
        add(instruments, start, sub * env, .38 if drop else .176)

    # Answering glass plucks. A small shared FM transient softens as each note rings.
    def pluck(at, key, gain, pan, held=False):
        t = time[:tick*(13 if held else 8)]
        p = tau * hz(key) * t + .105*np.sin(tau*5.5*t)
        voice = np.sin(p + .68*np.exp(-14*t)*np.sin(2*p))
        voice += .30*np.sin(2.003*p) + .11*np.sin(3.01*p) + .075*np.sin(4.02*p)
        env = gate(t, .008 if held else .003, .08) * np.exp((-3.05 if held else -7.1)*t)
        add(instruments, at, voice * env, gain, pan)

    phrase = [(0, 73), (6, 76), (8, 81), (14, 80), (16, 76), (22, 73), (24, 71), (28, 69),
              (32, 71), (36, 73), (38, 76), (42, 80), (46, 76)]
    for i, (at, key) in enumerate(phrase):
        pluck(at, key, .128, (-1)**i*.2, i % 4 == 0)
    for i, key in enumerate((66, 69, 73, 76, 78, 80, 83, 85)):
        pluck(48 + 2.5*i, key, .074, .38 * math.sin(i*2.1))
    for bar, notes in enumerate(((81, 80, 76, 73), (78, 76, 73, 69), (76, 80, 81, 85),
                                 (83, 80, 76, 71), (78, 81, 85, 81), (80, 76, 73, 71))):
        for i, key in enumerate(notes):
            pluck(72+bar*16+(0, 6, 10, 13)[i], key, (.18, .126, .146, .117)[i],
                  (-1)**(bar+i)*.12, i == 0)
    pluck(168, 78, .19, 0, True)
    pluck(170, 73, .1, -.27, True)
    pluck(172, 69, .075, .27, True)

    # Rising snare subdivisions accelerate into a brief vacuum at 5.83 s.
    for i in (0, 16, 32):
        impact(i, .62)
        add(kit, i, smack, .35)
    for i in range(8, 48, 4):
        add(kit, i+2, closed, .057, (-1)**(i//4)*.35)
    for i in (48, 52, 56, 58, 60, 62, 64, 65, 66, 67, 68, 69):
        add(kit, i, snare, .22 + (i-48)*.015, .12 * math.sin(i))
    t = time[:22*tick]
    u = t / t[-1]
    sweep = np.sin(tau * (80*t + 225*t*t)) * .088 + .19 * noise(t)
    add(kit, 48, sweep * u**2 * gate(t, .01, .10))
    add(kit, 0, crash, .078)
    for bar in range(6):
        start = 72 + 16*bar
        impact(start, 1.10)
        add(kit, start, smack, 1.15 if not bar else .9)
        impact(start+10, .97)
        if bar in (1, 4):
            impact(start+7, .63)
        add(kit, start+4, snare, .98)
        add(kit, start+12, snare, 1)
        add(kit, start+8, snare, .46)
        add(kit, start+8, smack, .51)
        for i in range(16):
            gain = (.10, .033, .118, .049)[i%4]
            add(kit, start+i, open_hat if i in (2, 14) else closed, gain, .27*math.sin(i*2.7))
        if bar in (0, 2, 4):
            add(kit, start, crash, .193 if not bar else .134)
    impact(168, .89)
    add(kit, 168, smack, .64)
    add(kit, 168, crash, .15)

    # A stereo early-reflection network and tempo-matched cross echoes.
    for delay, level in ((.023, .101), (.037, .086), (.059, .078), (.25, .19), (.50, .088)):
        n = round(delay * rate)
        instruments[:, n:] += instruments[::-1, :-n] * level
    instruments *= duck
    mix = kit + instruments
    mix[:, 69*tick:70*tick] *= np.linspace(1, .0, tick, dtype='f')**2
    mix[:, 70*tick:72*tick] = 0
    mix[:, -rate:] *= np.linspace(1, 0, rate, dtype='f')
    # Round off the brightest hi-hat transients and leave headroom for AAC.
    for channel in mix:
        channel[:] = np.convolve(channel, np.array([.11, .78, .11], 'f'), 'same')
    return np.rint(25600 * np.tanh(1.64 * mix.T)).astype('<i2')
