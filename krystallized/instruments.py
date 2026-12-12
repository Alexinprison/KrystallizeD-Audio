"""Freely composable audio instruments.

Each draw returns a premultiplied light field in the layer's local coordinates.
Dark pixels carry no light. No layout, camera, or previous draw is required.
"""
from __future__ import annotations

import math
from functools import lru_cache

import cv2
import numpy as np

from .analysis import Analysis

AA = cv2.LINE_AA
SHIFT = 4


def _samples(v, count, sigma=0.):
    """Smooth in source bins, integrate when shrinking, interpolate when growing."""
    row = np.asarray(v, np.float32).reshape(1, -1)
    if sigma > .12:
        row = cv2.GaussianBlur(row, (0, 1), sigma)
    if count == row.size:
        return row[0]
    mode = cv2.INTER_AREA if count < row.size else cv2.INTER_CUBIC
    return cv2.resize(row, (count, 1), interpolation=mode)[0]


def _path(x, y):
    return np.rint(np.column_stack((x, y))*16).astype(np.int32)


def _line(channel, points, level, pen, closed=False):
    cv2.polylines(channel, [points], closed, level, pen, AA, SHIFT)


@lru_cache(maxsize=32)
def _gradient(width, left, right):
    endpoints = np.frombuffer(bytes.fromhex(left[1:] + right[1:]), np.uint8).reshape(2, 3)
    return np.rint(np.linspace(endpoints[0], endpoints[1], width, dtype=np.float32)).astype(np.uint8)


@lru_cache(maxsize=24)
def _fade(length):
    z = np.linspace(0., 1., length, dtype=np.float32)
    return np.rint(255*z*z*(3.-2*z)).astype(np.uint8)


def _feather(rgb):
    """Dissolve scattered light at the local frame, including after rotation."""
    h, w = rgb.shape[:2]
    if min(h, w) < 4:
        return
    dx, dy = max(1, round(w*.024)), max(1, round(h*.065))
    edges = ((rgb[:dy, :], _fade(dy)[:, None]), (rgb[-dy:, :], _fade(dy)[::-1, None]),
             (rgb[:, :dx], _fade(dx)[None, :]), (rgb[:, -dx:], _fade(dx)[None, ::-1]))
    for edge, alpha in edges:
        mask = cv2.resize(alpha, (edge.shape[1], edge.shape[0]), interpolation=cv2.INTER_NEAREST)
        cv2.multiply(edge, cv2.cvtColor(mask, cv2.COLOR_GRAY2RGB), dst=edge, scale=1/255)


def _light(material, core, layer, pulse, halo):
    """Dye the geometry before adding two scales of coloured halation."""
    h, w = material.shape
    colors = _gradient(w, layer.color, layer.color2)
    rgb = cv2.cvtColor(material, cv2.COLOR_GRAY2RGB)
    cv2.multiply(rgb, cv2.resize(colors[None], (w, h), interpolation=cv2.INTER_NEAREST),
                 dst=rgb, scale=1/255)
    if layer.glow:
        half = (max(1, w//3), max(1, h//3))
        small = cv2.resize(rgb, half, interpolation=cv2.INTER_AREA)
        near = cv2.GaussianBlur(small, (0, 0), max(.57, halo/4))
        broad = cv2.resize(near, (max(1, w//10), max(1, h//10)), interpolation=cv2.INTER_AREA)
        broad = cv2.GaussianBlur(broad, (0, 0), max(.72, halo/3))
        glow = cv2.addWeighted(near, .69, cv2.resize(broad, half), 1.3, 0)
        strength = layer.glow * (1+.23*pulse)
        cv2.addWeighted(rgb, 1., cv2.resize(glow, (w, h)), strength, 0, dst=rgb)
    # The luminous centre is neutral. Keep deliberately dark tints dark.
    bright = colors.max(axis=1)
    cv2.multiply(core, cv2.resize(bright[None], (w, h), interpolation=cv2.INTER_NEAREST),
                 dst=core, scale=1/255)
    cv2.add(rgb, cv2.cvtColor(core, cv2.COLOR_GRAY2RGB), dst=rgb)
    _feather(rgb)
    return rgb


def _stems(material, core, live, tail, peak, style, thickness):
    """Capsules with peak indicators, wide ceramic blocks or mirrored stems."""
    h, w = material.shape
    mirror, block = style == 'mirror', style == 'blocks'
    step = w*.95 / len(live)
    half = step*(.16+.30*thickness if block else .046+.33*thickness)
    pen = max(1, round(min(2*half, h*.17)))
    pad = 0 if block else min(.15*h, pen*.55)
    base = (h-1)*(.5 if mirror else .92)- (0 if mirror or block else pad)
    reach = max(1., base-h*.075-pad)
    heights = np.rint(live*reach*16).astype(int).tolist()
    echoes = np.rint(tail*reach*16).astype(int).tolist()
    tops = np.rint(peak*reach*16).astype(int).tolist()
    mid = int(base*16)
    span = max(3, round(half*16) if block else pen*8)
    cap = max(1, round(h/122))
    for j, (a, b, p) in enumerate(zip(heights, echoes, tops)):
        x = round((w*.025+(j+.5)*step-.5)*16)
        if block:
            y = mid-a
            x0, x1 = x-span, x+span
            if b > a:
                cv2.rectangle(material, (x0, mid-b), (x1, y), 39, -1, AA, SHIFT)
            cv2.rectangle(material, (x0, y), (x1, mid), 202, -1, AA, SHIFT)
            cv2.line(core, (x0, y), (x1, y), 154, cap*2, AA, SHIFT)
            if p > a+cap*60:
                cv2.line(material, (x0, mid-p), (x1, mid-p), 181, cap, AA, SHIFT)
        else:
            bottom = mid+(a if mirror else 0)
            if b > a:
                cv2.line(material, (x, mid-b), (x, mid+(b if mirror else 0)), 42, pen, AA, SHIFT)
            cv2.line(material, (x, mid-a), (x, bottom), 214, pen, AA, SHIFT)
            if mirror:
                cv2.line(core, (x, mid-a//4), (x, mid+a//4), 92, pen, AA, SHIFT)
            elif p > a+pen*27:
                cv2.circle(material, (x, mid-p), max(7, round(span*.62)), 215, -1, AA, SHIFT)
                cv2.circle(core, (x, mid-p), max(6, round(span*.41)), 128, -1, AA, SHIFT)
    if block:
        # Vertical falloff makes the bright, bevelled caps legible, even at
        # full scale. Modulate each stem with a thin longitudinal highlight.
        x = (np.arange(w)-w*.025+.5)/step
        facet = 1.-.19*(x%1)+.20*np.exp(-((x%1-.5+half/step)*step/1.3)**2)
        fall = np.linspace(1.18, .62, h, dtype=np.float32)
        shade = (fall[:, None]*facet.astype(np.float32)[None, :]).astype(np.float32, copy=False)
        cv2.multiply(material, shade, dst=material, dtype=cv2.CV_8U)


def _dots(material, core, live, tail, peak, thickness):
    """LED envelopes rasterised in one pass for the entire panel."""
    h, w = material.shape
    cols = len(live)
    rows = max(7, min(86, round(.89*h*cols/max(w, 1))))
    x = np.arange(rows)[:, None]
    heights = np.rint(live*(rows-1))
    top = np.rint(peak*(rows-1))
    echo = np.rint(tail*(rows-1))
    lit = np.where(x <= heights, 149+95*x/np.maximum(1., heights), np.where(x <= echo, 45, 0))
    lit[x == top] = 234
    shine = np.where(x == top, 126, 0)
    # A tent filter preserves subpixel points at low resolution.
    d = (np.arange(7)-3)/7
    kernel = np.clip((.16+.31*thickness-np.hypot(d[:, None], d[None, :]))*7+.5, 0, 1)
    render_w, render_h = max(1, round(.95*w)), max(1, round(.86*h))
    l, t = (w-render_w)//2, (h-render_h)//2
    for values, out in ((lit, material), (shine, core)):
        cells = (values[::-1, None, :, None]*kernel[None, :, None, :]).astype(np.uint8)
        sample = cells.reshape(rows*7, cols*7)
        mode = cv2.INTER_AREA if sample.shape[1] >= render_w else cv2.INTER_LINEAR
        out[t:t+render_h, l:l+render_w] = cv2.resize(sample, (render_w, render_h), interpolation=mode)


def _ridges(material, core, live, tail, peak, thickness, smooth, seconds):
    """Three levels of silk-like terrain using current and delayed energy."""
    h, w = material.shape
    n = max(96, min(w, 920))
    u = np.linspace(0., 1., n, dtype=np.float32)
    x = u*(w*.95-1)+.025*w
    baseline = h*.92
    fade = np.maximum(0., np.sin(np.pi*u))**.37
    phase = seconds*.92
    pen = max(1, round((.003+.024*thickness)*h))
    # The three profiles use different harmonic weightings of the true
    # spectrum. All movement settles back to the baseline in silence.
    for j, (bins, strength, freq, phase_offset) in enumerate((
            (peak, .94, 2.12, phase), (tail, .90, 2.81, -phase*.71),
            (live, .97, 1.64, phase*.79+1.9))):
        sigma = max(.5, len(bins)*(.015+.029*smooth))
        scale = _samples(bins, n, sigma)
        swell = .26+.74*np.sin(math.pi*freq*u+phase_offset)**2
        depth = np.clip(scale*fade*swell*strength, 0, 1)
        ridge = _path(x, baseline-depth*h*.84)
        cells = np.vstack((ridge, [[ridge[-1, 0], round(baseline*16)],
                                   [ridge[0, 0], round(baseline*16)]])).astype(np.int32)
        surface = np.zeros_like(material)
        cv2.fillPoly(surface, [cells], (38, 51, 82)[j], AA, SHIFT)
        _line(surface, ridge, 118+j*39, pen)
        cv2.add(material, surface, dst=material)
        _line(core, ridge, 45+j*27, max(1, pen//2))
        if j == 2:
            for f in (.92, .80, .63, .42):
                _line(material, _path(x, baseline-depth*h*.84*f), 202, max(1, pen//3))
    fade = np.linspace(1., .33, h, dtype=np.float32)
    cv2.multiply(material, cv2.resize(fade[:, None], (w, h)), dst=material, dtype=cv2.CV_8U)


def _radial(material, core, live, tail, peak, thickness):
    h, w = material.shape
    count = len(live)
    unit = min(h, w)
    angle = (np.arange(count)+.5)*(math.tau/count)-math.pi/2
    normal = np.column_stack((np.cos(angle)*w, np.sin(angle)*h))
    origin = np.array((w-1, h-1))*.5
    pen = max(1, round(min(unit*.034, unit/count*(.17+1.65*thickness))))

    def pts(radius):
        return np.rint((origin + normal*radius)*16).astype(int).tolist()

    root = pts(.277)
    tips = pts(.283+.149*live[:, None])
    echoes = pts(.283+.149*tail[:, None])
    glints = pts(.304+.147*peak[:, None])
    _line(material, np.asarray(pts(.258), np.int32), 145, max(1, pen//4), True)
    for start, end, echo, point in zip(root, tips, echoes, glints):
        cv2.line(material, start, echo, 54, pen, AA, SHIFT)
        cv2.line(material, start, end, 210, pen, AA, SHIFT)
        cv2.circle(material, point, max(6, round(pen*5.2)), 187, -1, AA, SHIFT)
        cv2.circle(core, end, max(5, round(pen*7.4)), 113, -1, AA, SHIFT)


def _smoothed_wave(rows, count, smooth, size):
    """A scale-controlled spline of a short, phase-continuous PCM window."""
    n = max(8, round(count))
    oversample = min(1., (n-8)/156)
    span = int(64*(1+2*oversample))
    raw = rows.ravel()[-span:]
    signal = _samples(raw, n, smooth*smooth*4.8)
    return _samples(signal, size)


def _traces(material, core, samples, layer, seconds):
    h, w = material.shape
    orbit = layer.style == 'orbit'
    ribbon = layer.style == 'ribbon'
    n = max(128, min(1200, round(math.pi*min(h, w)) if orbit else w))
    u = np.linspace(0., 1., n, dtype=np.float32, endpoint=not orbit)
    x = .025*w+(w*.95-1)*u
    unit = .60*min(h, w) if orbit else h
    pen = max(1, round((.003+.021*layer.thickness)*unit))
    smooth = layer.smooth
    if orbit or ribbon:
        # Ease between overlapping sections of the waveform. Angular profiles
        # remain stable at 30 fps and jump to a beat without a stored frame.
        span = 1+round(smooth*6)
        weights = np.arange(span, 0, -1, dtype=np.float32)
        weights /= weights.sum()
        size = min(n, 192)
        history = np.asarray([_smoothed_wave(samples[:len(samples)-j], layer.count, smooth, size)
                              for j in range(span*2)])
        # Low-pass before expanding a short profile to hundreds of samples.
        history = cv2.GaussianBlur(history, (0, 1), size*(.012+.042*smooth))
        a = _samples(weights @ history[:span], n)
        b = _samples(weights @ history[span:], n)
    else:
        a = _smoothed_wave(samples, layer.count, smooth, n)
        b = _smoothed_wave(samples[:-1], layer.count, smooth, n)
    gain = layer.gain
    if orbit:
        theta = u*math.tau - math.pi*.5
        normal = np.column_stack((np.cos(theta)*w, np.sin(theta)*h))
        center = np.array((w-1, h-1))*.5
        # Crossfade the last and first few samples to hide the polar seam.
        wrap = np.sin(u*math.pi)**2
        a = a*wrap + np.roll(a, n//2)*(1.-wrap)
        b = b*wrap + np.roll(b, n//2)*(1.-wrap)

    def stroke(shape, light, weight, hot=0):
        if orbit:
            radii = .333+.126*shape
            path = np.rint((center + normal*radii[:, None])*16).astype(np.int32)
        else:
            path = _path(x, (h-1)*.5-h*.392*shape)
        _line(material, path, light, weight, orbit)
        if hot:
            _line(core, path, hot, max(1, round(.54*weight)), orbit)

    if ribbon or orbit:
        # Parameterised strands bend through two neighbouring waveform windows.
        # Envelope and surface curvature both go to zero on silent material.
        density = 8+layer.count//10
        a = np.tanh(a*2.15*gain)
        b = np.tanh(b*2.15*gain)
        phase = u*math.tau*(3 if orbit else 2.5)+seconds*1.66
        bend = np.sin(phase)*np.minimum(1., np.hypot(a, b))
        for j in range(1, density):
            f = j/density
            shape = (1-f)*a + f*b + .32*math.sin(math.pi*f)*bend
            stroke(np.clip(shape, -1., 1.), 74+int(76*abs(1-2*f)), max(1, pen//3))
        stroke(b, 166, max(1, round(.57*pen)), 47)
        stroke(a, 228, pen, 110)
    elif layer.style == 'twin':
        stroke(np.tanh(b*1.6*gain), 179, pen, 74)
        stroke(np.tanh(a*1.6*gain), 236, pen, 131)
    else:
        details = _samples(samples[-4:].ravel(), n, smooth*2.5)
        trace = a + (details-a)*(.26-.17*smooth)
        stroke(np.tanh((trace*.77-.19*b)*1.67*gain), 81, max(1, pen//2))
        stroke(np.tanh(trace*1.72*gain), 238, pen, 150)


class Instruments:
    """Seekable spectral and oscillographic layers, shared across a composition."""

    def __init__(self, analysis: Analysis):
        self.audio = analysis
        # Preserve the song's broadband balance while giving quiet upper
        # harmonics enough reach. Limit amplification on empty bands.
        reference = np.percentile(analysis.spectrum, 98, axis=0)
        self.reference = np.maximum(.26, reference*.86+.14).astype(np.float32)

    def _bands(self, i, layer):
        history = self.audio.spectrum[max(0, i-round(self.audio.fps*.31)):i+1][::-1]
        rows = history/self.reference
        age = np.arange(len(rows), dtype=np.float32)[:, None]/self.audio.fps
        smooth, n = layer.smooth, layer.count
        live = rows[0]*(1-smooth*.87)+rows[:1+round(smooth*9)].mean(axis=0)*smooth*.87
        tail = np.maximum(live, (rows*(1.-age/.19)).max(axis=0))
        peaks = np.maximum(tail, (rows-np.maximum(0., age-.105)*4.8).max(axis=0))
        if layer.style in ('radial', 'mirror'):
            u = np.abs(np.linspace(-1., 1., n))
            if layer.style == 'radial':
                u = 1.-u
            position = np.arange(64)/63
        for row in (live, tail, peaks):
            values = _samples(row, 64, smooth*1.82)
            if layer.style in ('radial', 'mirror'):
                values = np.interp(u, position, values)
            else:
                values = _samples(values, n)
            raw = np.maximum(0., values)**1.47
            # A soft knee avoids flat plateaus at the upper end of the gain dial.
            yield np.tanh(raw*layer.gain*1.54)

    def draw(self, layer, size, index, seconds, bass, pulse):
        """Render a single RGB light layer. Size is (width, height) in pixels."""
        w, h = map(int, size)
        if w < 1 or h < 1:
            return np.zeros((max(h, 0), max(w, 0), 3), np.uint8)
        material = np.zeros((h, w), np.uint8)
        core = np.zeros_like(material)
        i = max(0, min(len(self.audio.wave)-1, int(index)))
        t = float(seconds)
        if layer.kind == 'wave':
            samples = self.audio.wave[np.maximum(0, i+np.arange(-16, 1))]
            _traces(material, core, samples, layer, t)
            radius = .022*min(h, w) if layer.style == 'orbit' else .044*h
        else:
            levels = self._bands(i, layer)
            if layer.style == 'dots':
                _dots(material, core, *levels, layer.thickness)
            elif layer.style == 'radial':
                _radial(material, core, *levels, layer.thickness)
            elif layer.style == 'mountains':
                _ridges(material, core, *levels, layer.thickness, layer.smooth, t)
            else:
                _stems(material, core, *levels, layer.style, layer.thickness)
            radius = min(h, w)*(.017 if layer.style == 'radial' else .032)
        return _light(material, core, layer, float(pulse), radius*(1.+.16*float(bass)))
