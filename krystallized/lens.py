"""An audio-deformed silver meniscus with a refracting, mirrored interior."""
from __future__ import annotations

from functools import lru_cache
import math

import cv2
import numpy as np


_SIZE = 304
_ANGLES = 2048
_SCALE = 192


@lru_cache(maxsize=1)
def _optics():
    """Tabulate the glass in polar coordinates, before shaping it to the music.

    A ray crosses the aperture at 0..1, the metal at 1..2 and the
    translucent wake at 2..3. Distance along each ray is retimed per frame.
    """
    pos = (np.arange(_SIZE, dtype=np.float32) + .5) * (2 / _SIZE) - 1
    x, y = np.meshgrid(pos, pos)
    radius = np.hypot(x, y)
    index = np.rint(np.arctan2(y, x) * (_ANGLES / math.tau)).astype(np.int16) % _ANGLES
    lookup = cv2.merge((index, np.zeros_like(index)))

    angle = np.arange(_ANGLES, dtype=np.float32) * (math.tau / _ANGLES)
    a = angle[::4, None]
    r = np.arange(3 * _SCALE + 1, dtype=np.float32)[None, :] / _SCALE
    u = np.clip(r - 1, 0, 1)

    # Reflections from a horizon and broad strip lights wrap across the
    # curved metal. Lateral ripples divide the specular bands into filaments.
    normal = np.arccos(1 - 2*u)
    phase = a + .19*np.sin(a*3 + 4*u) + .09*np.cos(7*a - 3*u)
    horizon = (normal + .45*np.sin(phase*2 + 1.5) + .35*np.sin(phase*3 - 1.2)
               + .12*np.cos(phase*7))

    def glint(d):
        return 1 / (1 + d*d)

    light = (5 + 237 * np.clip((horizon - 1.08)*2, 0, 1)
             + 167*glint((horizon-.44)*17) + 85*glint((horizon-.83)*48)
             - 245*glint((horizon-2.48)*9) - 172*glint((horizon-2.77)*21)
             + 124*glint((u-.07)*35) + 100*glint((u-.94)*23))
    light = np.maximum(light, 0) * np.clip((2.04-r)*15, 0, 1) * np.clip((r-.987)*42, 0, 1)
    light += 160*glint((r-2)*32) + 170*glint((r-.995)*93)

    # Multiple images fold back towards a dark pupil as the ray approaches
    # the edge of the aperture. The background itself supplies the texture.
    k = np.minimum(r, 1)
    curl = k*k*(.22*np.sin(3*a + k*4) + 2.8*k)
    fold = k * (12 + 1.4*np.sin(2*a + k*4)) + 8*k**3
    path = k * (1.02 + .62*np.sin(fold)) + .08*np.sin(k*9)
    ray_x = np.cos(a + curl) * path
    ray_y = np.sin(a + curl) * path
    transmission = (.28 + 1.03*k + .53*np.cos(fold)*k) * np.clip((1.03-r)*14, 0, 1)
    transmission += .13 * np.clip((r-1)*8, 0, 1)
    arcs = glint(6*np.sin(fold-.7)) * (1+np.cos(3*a - 5*k))**2
    light += (arcs*46*k + 82*glint((r-.935)*91)) * np.clip((1-r)*32, 0, 1)
    light += (160*glint((r-2.19-.16*np.cos(a*3)) * 42) * (.5+.5*np.sin(5*a))
              + 80*glint((r-2.27+.11*np.sin(a*7)) * 58) * (.5+.5*np.sin(9*a)))
    table = cv2.merge((ray_x, ray_y, transmission, light))
    return radius, lookup, angle, table, np.clip(12*(.99-radius), 0, 1)


def _smooth_bins(values, width, angle):
    # Circular convolution, so the final frequency band rejoins the first.
    kernel = cv2.getGaussianKernel(2*width+1, width*.46).ravel()
    smooth = np.convolve(np.pad(values, width, mode="wrap"), kernel, mode="valid")
    sample = (angle * (len(values)/math.tau)).astype(np.float32)
    return cv2.remap(smooth[None], sample[None], np.zeros_like(sample[None]),
                     cv2.INTER_CUBIC, borderMode=cv2.BORDER_WRAP)[0]


class Lens:
    def __init__(self):
        self.radius, self.lookup, self.angle, self.table, self.fade = _optics()

    def _surface(self, t, wave, spectrum, bass, hit):
        a = self.angle
        pressure = _smooth_bins(wave, 3, a - t*.33)
        music = _smooth_bins(spectrum, 6, a - t*.33)
        swell = (.47*np.sin(2*a - 1.87*t) + .37*np.cos(3*a + 1.49*t)
                 + .18*np.sin(5*a + 2.7*t) + .11*np.cos(8*a - 2*t))
        inner = .418 + .055*bass + .041*hit + .011*swell + .016*pressure
        rise = .5 + .5*np.tanh(2.5*(.54*swell + .76*music + .31*pressure - .27))
        # A quiet passage shrinks the crests. Preserve room for dispersion
        # and the bloom even if every frequency reaches full scale.
        edge = .046 + .029*hit + .015*bass
        reach = .09 + .32*music + .13*bass + .11*hit
        width = edge + np.minimum(.90 - edge - inner, reach)*rise
        scale = np.stack((inner, 1/width, inner+width, (a+.08*pressure+.14*swell+t*.52)
                          * (_ANGLES/(4*math.tau))), axis=-1).astype(np.float32)
        inner, inverse, outer, azimuth = cv2.split(cv2.remap(
            scale[None], self.lookup, None, cv2.INTER_NEAREST))
        d = self.radius - outer
        r = np.minimum(self.radius/inner, 1) + np.clip((self.radius-inner)*inverse, 0, 1)
        r += np.clip(d * 5, 0, 1)
        rays = cv2.remap(self.table, r*_SCALE, azimuth, cv2.INTER_LINEAR,
                         borderMode=cv2.BORDER_WRAP)
        return cv2.split(rays), d

    def draw(self, rgb, box, t, wave, spectrum, bass, pulse, fx):
        """Refract and blend in place. Keep the optical centre when the box clips."""
        left, top, right, bottom = map(round, box)
        w, h = right-left, bottom-top
        x0, x1 = max(left, 0), min(right, rgb.shape[1])
        y0, y1 = max(top, 0), min(bottom, rgb.shape[0])
        if x0 >= x1 or y0 >= y1:
            return

        t, bass, pulse = float(t), float(bass), float(pulse)
        hit = pulse * fx.amount("impact")
        (dx, dy, gain, light), d = self._surface(t, wave, spectrum, bass, hit)
        depth = .42 + .18*fx.amount("depth") + .09*hit
        rays = cv2.remap(rgb, dx*(w*depth) + left+w*.5, dy*(h*depth) + top+h*.5,
                        cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)
        glass = cv2.multiply(rays, cv2.merge((gain,)*3), dtype=cv2.CV_8U)
        silver = cv2.convertScaleAbs(light, alpha=.95 + .10*bass + .17*hit)
        dispersion = fx.amount("dispersion") * (.024 + .028*bass + .036*hit)

        def split(s):
            if not s:
                return silver
            mat = np.array([[1+s, 0, -.18*_SIZE*s], [0, 1+s, -.43*_SIZE*s]], np.float32)
            return cv2.warpAffine(silver, mat, (_SIZE, _SIZE))

        color = cv2.merge((split(dispersion), silver, split(-dispersion)))
        bloom = fx.amount("bloom")
        if bloom:
            small = cv2.resize(color, (_SIZE//4, _SIZE//4))
            soft = cv2.GaussianBlur(small, (0, 0), 2.8)
            cv2.addWeighted(color, 1, cv2.resize(soft, (_SIZE, _SIZE)), bloom*.90, 0, dst=color)
        cv2.add(glass, color, dst=glass)

        mix = np.clip(1.04 - d*6.5, 0, 1) * self.fade
        effect = cv2.resize(glass, (w, h))[y0-top:y1-top, x0-left:x1-left]
        weight = cv2.resize(mix, (w, h))[y0-top:y1-top, x0-left:x1-left]
        roi = rgb[y0:y1, x0:x1]
        cv2.blendLinear(effect, roi, weight, 1-weight, dst=roi)
