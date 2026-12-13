"""Audio-directed backplates, camera-space particles and light refraction."""
from __future__ import annotations

import math
from dataclasses import dataclass

import cv2
import numpy as np

from .artwork import theme_art
from .background import VideoFrames, frame_media, framing
from .color_grade import active as grade_active, grade_array, key as grade_key
from .scene import _load_image
from .stage_accents import EXTRA_COLORS, confetti, halo_grid, plate as tinted_plate

# Work at half 720p. Subpixel filtering, depth of field, light shafts and
# wavelength separation apply to the scenery only, never the small annotations.
W, H = 640, 360
_Y, _X = np.mgrid[:H, :W].astype(np.float32)
_U, _V = (_X-W/2)/H, (_Y-H/2)/H
_RADIUS = np.hypot(_U, _V)
_ANGLE = np.arctan2(_V, _U)
_EDGE = np.maximum(0., _RADIUS-.29)**2
_SOURCES = np.random.default_rng(436).random((270, 6)).T
_FIELD_X = np.linspace(-1.6, 1.6, 100, dtype=np.float32)[None,:]
_FIELD_Z = np.linspace(0., 1., 25, dtype=np.float32)[:,None]


def smooth(x):
    x = np.clip(x, 0., 1.) if isinstance(x, np.ndarray) else max(0., min(1., x))
    return x*x*(3-2*x)


@dataclass
class Cue:
    t: float
    bass: float
    pulse: float
    energy: float
    contact: float
    age: float
    drive: float
    lift: float
    travel: float


class Score:
    """Derive beat phase, accumulated travel and phrase changes from the song."""
    def __init__(self, aa):
        self.fps = aa.fps
        self.period = 60 / aa.bpm if aa.bpm > 0 else .52
        # Compare a short and a long loudness window. This lets the lighting
        # respond to a drop, including on a song without a fixed tempo.
        def mean(seconds):
            k = max(1, int(seconds*aa.fps))
            x = np.pad(aa.rms, (k, 0), mode="edge")
            total = np.cumsum(x, dtype=np.float64)
            return ((total[k:] - total[:-k])/k).astype(np.float32)
        self.short = mean(.27)
        self.lift = np.clip((self.short - mean(3.3)) * 2.2, 0., 1.)
        # Last accent is found by sample index, independent of render order.
        # Match the selected beat source even if a passage has no downbeats.
        strong = aa.beat_strength >= .42
        self.indices = np.maximum.accumulate(np.where(strong, np.arange(len(strong)), -1))
        self.beats = np.cumsum(aa.beat)
        self.travel = np.cumsum(.34*aa.bass+.26*aa.rms+.76*aa.pulse, dtype=np.float64)/aa.fps
        # Per-band levels retain dynamics on heavily mastered or quiet material.
        self.reference = np.maximum(.23, np.percentile(aa.spectrum, 98, axis=0)).astype(np.float32)

    def sample(self, aa, i, t, bass, pulse, fx, response):
        i, t, bass, pulse, response = int(i), float(t), float(bass), float(pulse), float(response)
        j = int(self.indices[i])
        age = t-j/self.fps if j >= 0 else 99.
        lift = float(self.lift[i])
        hit = pulse * fx.amount("impact")
        phase = (self.beats[i] if self.beats[i] else int(t/self.period)) // 8
        # Cross-light alternate eight-beat phrases. Smooth over the last hit.
        if aa.bpm > 0:
            window = int(self.period*self.fps*.70)
            prev = int(self.beats[max(0, i-window)]) // 8
            phase = float(phase%2)
            if prev%2 != phase:
                phase = float(prev%2) + (phase-prev%2)*smooth(age/(self.period*.65))
        else:
            phase = .5-.5*math.cos(t*.84)
        drive = fx.amount("director") * min(1., .46*phase + .84*float(self.short[i]) + .6*lift)
        travel = t*.30 + float(self.travel[i])*response
        return Cue(t, bass, pulse, float(aa.rms[i]), hit, age,
                   drive, lift*fx.amount("director"), travel)


def _displace(src, x, y):
    return cv2.remap(src, x, y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101)


class Atmosphere:
    def __init__(self, size):
        self.size = size
        self._key = self._image = self._path = None
        self.video = VideoFrames((W,H))

    def _prepare(self, track, fx, palette, box, seconds):
        if box and fx.background == "image":
            if self._path != fx.image:
                self._image = _load_image(fx.image)
                self._path = fx.image
            src = self._image
        elif box and fx.background == "video":
            src = self.video.frame(fx.image, seconds)
        elif box and fx.background == "cover":
            src = track.cover or theme_art(fx.theme)
        else:
            src = None
        crop = framing(fx) if fx.background in ("image", "video") else {}
        grade = (getattr(fx, "background_grade", {}) if fx.background in ("image", "video", "cover") else {})
        key = (box, fx.theme, palette, id(src), fx.amount("vignette"),
               tuple(crop.values()), grade_key(grade))
        if self._key == key:
            return
        self._key, self._source = key, src
        if src is not None:
            plate = frame_media(src, (W,H), **crop)
            p = np.asarray(plate)
            if grade_active(grade):
                p = grade_array(p, grade)
        else:
            p = np.full((H,W,3), palette[0], np.uint8)
            if box:
                glow = np.exp(-4*((_U+.4)**2 + (_V-.17)**2))
                p = (p+glow[...,None]*np.array(palette[1])).astype(np.uint8)
        if box:
            l,t,r,b = box
            sx,sy = self.size
            p = _displace(p, (_X-l*W/sx)*sx/(r-l), (_Y-t*H/sy)*sy/(b-t))
        if fx.theme == "eclipse":
            grey = cv2.cvtColor(p, cv2.COLOR_RGB2GRAY)
            p = cv2.addWeighted(p, .17, cv2.cvtColor(grey, cv2.COLOR_GRAY2RGB), .83, 0)
        if box and palette in EXTRA_COLORS.values() and fx.background in ("cover", "gradient"):
            p = tinted_plate(p, _U, _V, palette)
        # Multi-scale radial integration of the actual artwork. One cache per
        # composition, unlike a per-frame stack of zoomed full HD frames.
        sums = np.zeros_like(p, np.float32)
        for f in np.linspace(.55, 1., 15).tolist():
            sums += _displace(p, _U*(H*f)+W/2, _V*(H*f)+H/2)
        self.streak = cv2.convertScaleAbs(sums, alpha=1/15)
        self.plate = cv2.GaussianBlur(p, (3,3), .57)
        self.frost = cv2.GaussianBlur(p, (0,0), 8.)
        mask = 1 - np.minimum(.90, _EDGE*1.97*fx.amount("vignette"))
        self.falloff = np.repeat((mask*255).astype(np.uint8)[:,:,None], 3, axis=2)
        self.band = np.repeat((smooth((.356 - abs(_V))/.011)*255).astype(np.uint8)[:,:,None],3,axis=2)

    def draw(self, boxes, track, fx, palette, c, ring):
        self._prepare(track, fx, palette, boxes.get("background"), c.t)
        wh = self.size
        dark, light, primary, accent = palette
        depth = fx.amount("depth")
        hit, power = c.contact, c.drive
        t = c.t
        cycle = math.tau * (t + c.travel * 1.55) / fx.drift_period
        scale = 1.03 + depth*(.07+.057*math.sin(cycle)) + .19*hit + .055*power
        dx = math.sin(cycle*1.31)*24*depth
        dy = math.cos(cycle*1.88)*13*depth
        ax, ay = _U*H, _V*H
        f = 1/scale
        x, y = ax*f+W*.5+dx, ay*f+H*.5+dy
        # Move between recognisable art, directional rays and defocused colour.
        lightness = (.27+.15*power+.29*hit+.12*c.lift)
        if fx.theme == "prism":
            lightness *= 1.73
        elif fx.theme == "eclipse":
            lightness *= .48
        elif fx.theme == "sugar":
            lightness = .52+.12*power+.16*hit
        elif fx.theme == "noir":
            lightness = .48+.21*power+.29*hit
        mix = .09 + .60*hit + .088*power
        scene = cv2.addWeighted(self.plate, (1-mix)*lightness, self.streak, mix*lightness*1.6, 0)
        split = fx.amount("dispersion")*(.003+.042*hit+.008*c.bass)
        if split >= .001:
            red, green, blue = cv2.split(scene)
            bg = cv2.merge((_displace(red,x+ax*split,y+ay*split), _displace(green,x,y),
                            _displace(blue,x-ax*split,y-ay*split)))
        else:
            bg = _displace(scene,x,y)
        if "background" in boxes and not ring:
            if fx.theme == "prism":
                # Frosted glass stretches over the central band. A sliver of the
                # sharp original art remains visible through the changing light.
                glass = cv2.addWeighted(bg,.104, self.frost,.117+.05*hit, 0)
                cv2.add(glass, (7,10,21,0), dst=glass)
                cv2.subtract(bg, cv2.multiply(cv2.subtract(bg,glass), self.band, scale=1/255), dst=bg)
                cv2.add(bg, (2,3,7,0), dst=bg)
            elif fx.theme == "voltage":
                factor = .47+.32*power
                bg = cv2.addWeighted(bg,factor,self.frost,.07,0)
                cv2.add(bg, (1,5,13,0), dst=bg)
            elif fx.theme == "sugar":
                bg = cv2.addWeighted(bg,.55,self.frost,.30+.07*hit,0)
            elif fx.theme == "noir":
                # The moving slit cuts through the smoky red dial.
                slit = _U+.36*_V-.43-.23*math.sin(.34*c.travel)
                halo = np.exp(-860*slit*slit)*(.12+.18*hit)
                cv2.add(bg,cv2.convertScaleAbs(halo[:,:,None]*np.asarray(primary)),dst=bg)
            else:
                # A pair of angled smoked-glass panels catch separate moving
                # streaks of light on their bevels.
                edge = _X+.84*_Y
                offset = 15*math.sin(c.travel*.43)
                panel = ((edge>471+offset)&(edge<770+offset)).astype(np.float32)
                line = np.exp(-((edge-471-offset)/.82)**2)*73
                line += np.exp(-((edge-770-offset)/.96)**2)*48
                line += panel*(12.+6.*power+12.*hit)
                cv2.add(bg,cv2.cvtColor(line.astype(np.uint8),cv2.COLOR_GRAY2RGB),dst=bg)
                cv2.add(bg,(3,4,9,0),dst=bg)
        elif ring:
            bg = cv2.addWeighted(bg,.48,self.frost,.09,0)
        if "glow" in boxes and fx.lights:
            l,t0,r,b = boxes["glow"]
            px = (_X*wh[0]/W-l)/(r-l)
            py = (_Y*wh[1]/H-t0)/(b-t0)
            amp = fx.amount("lights")*(.09+.16*c.bass+.19*hit)
            drift = fx.amount("drift")*.48
            g = np.exp(-6*(px-.5-drift*math.sin(cycle))**2 - 6*(py-.6-drift*math.cos(cycle))**2)
            h = np.exp(-8*(px-1.32+drift*math.cos(cycle))**2 - 10*(py-.58-drift*math.sin(cycle))**2)
            if fx.theme == "eclipse":
                amp *= .46
            matrix = np.array([primary,accent],np.float32).T*amp
            rays = cv2.transform(cv2.merge((g,h)), matrix)
            cv2.add(bg, cv2.convertScaleAbs(rays), dst=bg)
        cv2.multiply(bg,self.falloff,dst=bg,scale=1/255)
        rgb = cv2.resize(bg, wh)
        if "grid" in boxes and fx.grid:
            self._mesh(rgb, boxes["grid"], c, primary, fx)
        if "particles" in boxes and fx.particles:
            self._particles(rgb, boxes["particles"], c, accent, fx)
        return rgb

    def _mesh(self, rgb, box, c, color, fx):
        if fx.theme in ("sugar", "noir"):
            return halo_grid(rgb, box, c, color, fx)
        l,t,r,b = box
        u,z = _FIELD_X,_FIELD_Z
        speed = c.travel*fx.amount("depth")
        x = .5+u*(.35+z*.19)
        crest = .109*np.sin(u*5.4+speed+z*2.3)+.05*np.sin(u*9.6-speed*1.73)
        y = .8+z*.26+crest*(1+c.bass*.34)-.045*c.contact
        xx = (l+x*(r-l)).astype(int)
        yy = (t+y*(b-t)).astype(int)
        alpha = (fx.amount("grid")*(.48+.34*c.bass+.63*c.contact))
        if fx.theme == "prism":
            alpha *= .66
        for side in [1,-1]:
            pos = yy if side==1 else t+b-yy[:,::-1]
            valid = (xx>=0)&(xx<self.size[0])&(pos>=0)&(pos<self.size[1])
            vx,vy = xx[valid],pos[valid]
            base = np.asarray(color,dtype=np.float32)*alpha*.72
            if fx.theme=="eclipse":
                base = base*.45
            val = ((1.-z*.80)*np.ones_like(u))[valid,None]*base
            rgb[vy,vx] = np.minimum(255,rgb[vy,vx]+val).astype(np.uint8)
            if self.size[0] >= 1152:
                rgb[vy, np.minimum(vx+1,self.size[0]-1)] = np.minimum(255, rgb[vy,vx]*.90)

    def _particles(self, rgb, box, c, accent, fx):
        if fx.theme in ("sugar", "noir"):
            return confetti(rgb, box, c, accent, fx)
        # Camera-relative particles with depth-dependent parallax and velocity.
        l,t,r,b = box
        angle, distance, z0, size, phase, hue = _SOURCES
        angle = angle*math.tau + c.travel*.045
        z = .14 + (z0 - c.travel*(.095+.055*phase)*(.25+fx.amount("depth"))) % 1.
        z *= 1-.11*c.contact
        d = (.047 + .48*distance)/z
        dx, dy = np.cos(angle)*d*(b-t), np.sin(angle)*d*(b-t)
        x,y = (l+r)/2+dx,(b+t)/2+dy
        fade = smooth((1.14-z)*8)*smooth((z-.14)*10)
        lum = ((.62+.38*np.sin(phase*24 + c.t*(2+size))) * fade
               * (108+size*105+80*c.contact)*fx.amount("particles"))
        colors = (.42*np.asarray(accent)/255+.58)[None,:]*lum[:,None]
        length = (.004+.078*c.contact**2)*(.22+size)
        visible = (x>=0)&(y>=0)&(x<self.size[0])&(y<self.size[1])&(lum>8)
        coords = np.column_stack((x,y,x+dx*length,y+dy*length))
        xy = np.rint(coords[visible]*16).astype(int).tolist()
        colors = np.minimum(255,colors[visible]+rgb[y[visible].astype(int),x[visible].astype(int)]*.74)
        widths = np.maximum(1,np.rint((r-l)/1400*size[visible]**2/z[visible])).astype(int)
        for (x0,y0,x1,y1), tint, pen in zip(xy, colors.tolist(), widths.tolist()):
            cv2.line(rgb,(x0,y0),(x1,y1),tint,pen,cv2.LINE_AA,4)

