"""Seekable material layers for the free compositor.

RGB layers are rendered independently of their eventual placement and blend
mode. Procedural materials share a small immutable noise atlas. The only
mutable cache belongs to a renderer and contains resized still artwork.
"""
from __future__ import annotations

from functools import lru_cache
import math

import cv2
import numpy as np

from .background import frame_media, framing
from .composition import Element


@lru_cache(maxsize=1)
def _atlas():
    rng = np.random.default_rng(37541)
    cloud = np.zeros((768, 768), np.float32)
    for power in range(8):
        n = 5*2**power
        knots = rng.standard_normal((n, n), dtype=np.float32)
        cloud += cv2.resize(knots, (768, 768), interpolation=cv2.INTER_CUBIC)*(.71**power)
    grain = rng.random(cloud.shape, dtype=np.float32)
    stars = np.maximum(0., (grain-.995)*200)**5
    cloud = .5 + .5*np.tanh(cloud*.43)
    # A periodic luminance texture for directional scatter in air.
    comb = np.zeros((1, 4096), np.float32)
    for n in (31, 119, 419, 1301):
        sample = rng.random((1, n), dtype=np.float32)
        comb += cv2.resize(sample, (4096, 1), interpolation=cv2.INTER_CUBIC)*.25
    comb = np.clip(comb, 0., 1.)**2
    return cloud, stars, comb


@lru_cache(maxsize=8)
def _coords(w, h):
    x = np.linspace(-1, 1, w, dtype=np.float32)[None, :]
    y = np.linspace(-1, 1, h, dtype=np.float32)[:, None]
    r = np.hypot(x, y)
    angle = np.arctan2(y, x)
    edge = np.clip(6*(1-x*x)*(1-y*y), 0., 1.)
    edge = edge*edge*(3-2*edge)
    return x, y, r, angle, edge


@lru_cache(maxsize=1)
def _origins():
    return np.random.default_rng(442).random((180, 8)).T


def _color(text):
    return np.asarray(tuple(bytes.fromhex(text[1:])), dtype=np.float32)


def _paint(a, b, colors, amount, shine=None):
    """Linear combination on two scalar light fields plus a neutral hot core."""
    m = np.stack(colors, axis=-1)
    layers = (a, b)
    if shine is not None:
        m = np.column_stack((m, np.full(3, 255, np.float32)))
        layers += (shine,)
    rgb = cv2.transform(cv2.merge(layers), m*amount)
    return cv2.convertScaleAbs(np.maximum(rgb, 0.))


def _bell(v):
    # Values smaller than a quantum of the final 8-bit output can be
    # clamped. This also avoids denormal slowdowns on narrow flares.
    return np.exp(-np.minimum(v*v, 28.))


def _remap(a, u, v):
    return cv2.remap(a, u.astype(np.float32, copy=False), v.astype(np.float32, copy=False),
                     cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)


def _scatter(phase):
    return _remap(_atlas()[2], phase, np.zeros_like(phase))


def _resize(frame, size):
    if frame.shape[:2] == size[::-1]:
        return frame
    return cv2.resize(frame, size)


def _working_size(size, limit):
    w, h = size
    s = min(1., limit/max(size))
    return max(32, round(w*s)), max(20, round(h*s))


def _sky(style, size, time, colors, power, softness, glow, hit):
    """Two-colour skies rendered at reduced resolution for interactive playback."""
    w, h = _working_size(size, 512)
    x, y, radius, angle, _ = _coords(w, h)
    phase = time*.33
    hot = stars = None
    if style == "gradient":
        v = np.clip(.5 + .33*x + .24*y + .08*math.sin(phase), 0., 1.)
        u = (1-v)
        arc = _bell((x-.6*math.sin(phase))*1.35)*_bell((y+.45)*1.1)
        a, b = u*(1+.52*glow*arc), v*(1+.42*glow*(1-arc))
        power *= 1 - softness*.16
    elif style == "aurora":
        # Follow a folded curtain with short vertical curtains of finer detail.
        s = x + .135*y + .1*math.sin(phase)
        crest = .23*np.sin(3.4*s+phase) + .065*np.sin(8*s-phase) - .06
        delta = y-crest
        strands = _scatter(405*s + 17*time + 21*np.sin(6*s-phase))
        veil = _bell(delta*1.9) * np.clip(.58-7*delta, 0., 1.)
        veil *= .22 + 1.5*strands
        other = _bell((y+.21+.38*np.cos(2.7*s+phase*.61))*5)
        a = .028 + veil + .36*_bell(delta*7) + glow*.17*_bell(delta*2.)
        b = .079 + other*(.25 + strands*.33) + glow*.46*_bell((delta+.54)*1.8)
        hot = .31*_bell(delta*37)*(.5+strands)
    elif style == "silk":
        # Stretched specular crests interlace with broad translucent folds.
        f = .91*y + .23*x + .26*np.sin(2.8*x-.67*phase+y)
        v = f + .10*np.sin(7*f + 4.3*x + .7*phase)
        u = np.sin(5.2*v - .85*phase + 1.8*x)
        fold = np.cos(3*f + .79*phase - 1.3*x)
        grain = .5+.5*np.sin(70*v + 8*x - 2.1*phase)
        a = .042 + (.69+.12*grain)*_bell(3*u)*(.61+.34*fold)
        a += glow*.21*_bell(u)
        b = .048 + (.5+.22*glow)*_bell(2*fold) + .16*_bell(4*(u+.23))
        hot = .27*_bell(u*13)*_bell(fold-.56) + .18*_bell(fold*10)
    elif style == "cosmos":
        # Independent, slowly drifting dust and emission layers. Only the gas
        # moves through the star field, keeping the distant stars stable.
        atlas, stars, _ = _atlas()
        sx = x*258 + 368 + 13*np.sin(4*y+phase)
        sy = y*148 + 384 + 20*np.cos(2*x+.35*phase)
        cloud = _remap(atlas, sx + 5*time, sy + 2*time)
        dust = _remap(atlas, sy*1.13-time*5, sx*.74+time*1.5)
        belt = _bell((y+.55*x+cloud*.38-.2)*2.1)
        gas = (.1 + belt)*cloud**2 * (.25+1.44*dust)
        stars = cv2.resize(stars[:404, :], (w,h), interpolation=cv2.INTER_AREA)
        a = .018 + gas*(1.1-x*.85) + .13*glow*belt
        b = .058 + gas*(.9+x*.75) + .55*glow*_bell((y+.6*x+.48)*2)*dust
        hot = .52*gas**3
    elif style == "horizon":
        # Striped sun above a perspective grid. Fade out subpixel lines at infinity.
        sx = x * w/h
        horizon = y - .08
        r = np.hypot(sx, y + .27)
        slits = np.clip(10*(np.sin((y+.27)*59) + .22 - 2.5*y), 0, 1)
        sun = np.clip((.44-r)*128, 0, 1) * slits * (horizon < 0)
        z = np.maximum(horizon, .026)
        across = np.abs(np.sin(5*sx/z))
        along = np.abs(np.sin(4/z + 1.72*time))
        grid = (_bell(across*15*z) + _bell(along*18*z*z))*np.clip(1.42*z-.09, 0, 1)
        dusk = _bell(3*horizon)
        a = .06 + .84*sun + glow*(.72*dusk + .46*_bell(2*r))
        b = .14 + 1.50*grid + .26*_bell(horizon*1.8)
        hot = .94*sun*np.clip(-y, 0, 1) + .24*grid + glow*.38*_bell(horizon*81)
    elif style == "dunes":
        # Five ridges with increasing parallax and a moving rim of light.
        sun = np.hypot((x-.47)*w/h, y+.41)
        haze = _bell((y+.1)*2.1)
        a = .12 + .92*haze + glow*.54*_bell(sun*2)
        b = .23 + .62*_bell((y+.93)*1.55) + .34*haze
        hot = np.clip((.17-sun)*108, 0, 1)*.88 + glow*.31*_bell(sun*3.1)
        for j in range(5):
            u = x + time*(.009 + .005*j*j)
            ridge = (.19*j-.22 + .114*np.sin(3.6*u+2.1*j) + .092*np.cos(7.7*u+3*j)
                     + .026*np.sin(23*u+j) + .014*np.sin(42*u-j))
            distance = y-ridge
            veil = np.clip(117*distance, 0, 1)
            a = a*(1-veil) + veil*(.061 + (.56-.125*j)*_bell(5*distance))
            b = b*(1-veil) + veil*(.88-.158*j + .1*np.cos(7*u))
            hot = hot*(1-veil)+.085*glow*_bell(117*distance)
    elif style == "contours":
        altitude = (.27*np.sin(4*x+phase) + .27*np.sin(3*y-1.2*phase)
                    + .14*np.cos(6*x+4*y+.75*phase) + .15*np.sin(7*y-2*x))
        rings = _bell(min(4., w/130)*np.sin(38*altitude+.48*phase))
        index = _bell(min(10., w/50)*np.sin((38*altitude+.48*phase)/5))
        light = .55 + .45*np.cos(3*x - 2*y - phase)
        a = .052 + (.17+.95*light)*rings + .37*glow*index
        b = .09 + (.38 + .62*glow)*(.58-altitude*.61) + (1-light)*rings
        hot = .27*light*index
    elif style == "tide":
        # Interference of warped wave fronts, refracting into narrow caustics.
        u = 5.8*x*w/h + .56*np.cos(4*y+phase) + .43*np.sin(7*x+2*y)
        v = 5.8*y + .71*np.sin(4*x-3*y-phase) + .29*np.sin(8*y+2*x)
        for j in range(3):
            u, v = (u+.88*np.sin(v+time*.54+j), v+.88*np.cos(u-time*.43-j))
        slope = np.cos(u+phase) + np.sin(v-phase)
        sparkle = _bell(3.1*slope)
        shafts = _bell(1.36*(x+.39*y+.46 + .12*np.sin(3*u+phase)))
        depth = np.clip(.74-.52*y, .16, 1.)
        a = depth*(.12 + .39*shafts + .64*sparkle + .18*np.cos(u)**2)
        b = .32 + depth*(.68 + .28*np.sin(v+phase))
        hot = glow*depth*(.28*sparkle + .46*_bell(14*slope)*shafts)
    elif style == "prism":
        # A bank of glass louvers cuts three moving ribbons into refracted facets.
        u = x*w/h+.42*y
        v = y-.42*x
        shard = 9*u+phase*.52
        facet = shard-np.floor(shard)
        light = _bell(2.35*(v+.27*np.sin(3*u-phase)+.28*facet-.23))
        glow_line = _bell(14*(v-.42*facet+.37*np.sin(2*u+phase)))
        edge = _bell(24*(facet-.94))
        a = .08+(.22+facet**3)*light+.21*glow_line
        b = .18+.78*(1-facet)**2+.19*np.sin(5*v-phase)+.75*glow_line
        hot = glow*edge*(.18+light) + .21*glow_line*light
    elif style == "eclipse":
        u, v = x*w/h-.42*np.sin(.42*phase), y+.12*np.cos(.6*phase)
        distance = np.hypot(u,v) - .46 - .012*hit
        azimuth = np.arctan2(v,u)
        rays = _scatter(azimuth*(4096/math.tau)+21*time+18*np.sin(13*distance+phase))
        outside = np.clip(120*distance, 0, 1)
        flare = .5+.5*np.cos(azimuth*3-phase)
        rim = _bell(67*distance)
        corona = _bell(4.6*distance)*outside*(.41+1.42*rays)
        a = .018+1.22*rim + corona*(.5+.74*flare)
        b = .11+glow*.69*_bell(1.9*distance)*outside + corona*(.96-.42*flare)
        hot = .76*rim + glow*.81*_bell(18*distance)*flare**6
    else:  # Radiating chromatic background
        d = angle*(4096/math.tau) + 25*time + 32*np.sin(radius*3-phase)
        shafts = _scatter(d)
        f = np.sin(3*angle + .81*phase + radius*2)
        beam = (.4+1.3*radius)*shafts + .45*_scatter(d*2 + time*22)
        beam *= .31 + .43*radius + .15*np.sin(11*radius-4.5*phase)
        a = .028 + beam*(.7+.44*f) + .11*glow
        b = .055 + beam*(.78-.48*f) + .24*glow*radius
        hot = .4*beam**3
    if style != "gradient":
        falloff = np.clip(1.06-.31*radius**2, .42, 1.)*(1+.34*hit)
        a, b = a*falloff, b*falloff
        hot *= falloff
    frame = _paint(a, b, colors, power, hot)
    if softness > .03:
        frame = cv2.GaussianBlur(frame, (0,0), .26 + softness**2*w*.014)
    if stars is not None:
        specks = cv2.convertScaleAbs(stars, alpha=power*(1-softness*.72)*520.)
        cv2.add(frame, cv2.cvtColor(specks, cv2.COLOR_GRAY2RGB), dst=frame)
    return _resize(frame, size)


def _light(style, size, time, colors, width, softness, glow, hit):
    """Iso-intensity fields for coloured optical overlays on a black plate."""
    limit = {"streak": 512, "rays": 528, "curtain": 488, "sweep": 480}.get(style, 368)
    w, h = _working_size(size, limit)
    x, y, r, angle, edge = _coords(w,h)
    soft = .13+.87*softness
    width = .24 + 1.65*width
    phase = .81*time
    if style == "halo":
        z = r/(width*(.43+.21*soft)*(1+.08*math.sin(phase)))
        a, b = _bell(z*1.29), .47*_bell(z*.72)
        hot = .19*_bell(1.9*z)
    elif style == "streak":
        # Anamorphic lens: two slit reflections, a spherical core and a pair of
        # decentered ghosts following a moving light source.
        d = x - .2*math.sin(phase)
        u = np.sqrt(d*d + .4096*y*y)
        flare = _bell(y/(width*.076)) * np.exp(-abs(d)*2.9)
        line = _bell(y/(width*.011)) * np.exp(-abs(d)*1.6)
        offset = .48 + .13*math.sin(phase)
        ghost = np.sqrt((x+offset)**2 + .2601*y*y)
        a = .93*line + .45*flare + .83*_bell(u*12/width)
        b = soft*(.65*_bell(u*5/width) + .55*flare)
        b += .15*_bell((ghost-.097)*80) + .21*_bell(ghost*10)
        b += .24*_bell((x-offset*.6)*39)*_bell(y*13.65)
        hot = .61*line + .84*_bell(u*30/width)
    elif style == "rays":
        shafts = _scatter(angle*(4096/math.tau)+time*24)
        spoke = np.cos(angle*7-.3*phase)
        spoke = spoke*spoke
        spoke = spoke*spoke
        sparks = spoke*spoke
        sparks = sparks*sparks*spoke
        q = r/(width*.66)
        a = (1.3*shafts + .41*sparks)*np.exp(-q)
        b = .87*_bell(q*1.23)*(.26+shafts)
        hot = .56*_bell(q*6)
    elif style == "beam":
        v = y+1.19
        axis = (x-.18*np.sin(phase)*v)/v
        t = axis/width
        fabric = .42 + 1.7*_scatter(268*axis+14*time)
        a = _bell((t+.08)/(.105+.12*soft))*fabric
        b = .74*_bell((t-.15)/(.09+.13*soft))*fabric
        hot = _bell(t*3)*np.exp(-v*4)
        a, b = a/(.76+v), b/(.76+v)
    elif style == "curtain":
        # A moving bank of vertical shafts rising from two folded ribbons.
        u = x + .11*y + .06*np.sin(2*y + phase)
        v = y + .19*np.sin(4*u - phase) + .08*np.sin(9*u + .7*phase)
        fabric = .28 + .78*_scatter(610*u + time*29)
        a = fabric*_bell((v+.19)/(width*(.16+.16*soft)))
        b = .74*fabric*_bell((v-.08)/(width*(.12+.32*soft)))
        hot = .49*fabric*_bell((v+.025)/(width*.032))
    else:  # Diagonal sweep
        d = x+.29*y-.92*math.sin(.68*phase)
        a = .52*_bell(d/(width*.14)) + .32*_bell((d-.13)/(width*.029))
        b = .53*_bell((d+.05)/(width*(.08+.29*soft)))
        hot = .53*_bell(d/(width*.027))
    power = (1.13+.63*hit)*glow
    frame = _paint(a*edge, b*edge, colors, power, hot*edge)
    if softness > .05:
        frame = cv2.GaussianBlur(frame, (0,0), .24+min(w,h)*.009*softness**2)
    return _resize(frame, size)


def _particles(style, size, time, colors, thickness, softness, glow, hit, count):
    """Evaluate each particle at the song time, including respawn and twinkle."""
    w,h = _working_size(size, 768 if style == "bokeh" else 1440)
    unit = min(w, h*1.65)/1230
    seeds = _origins()[:, :count]
    x0,y0,z,m,p,tint,drift,twinkle = seeds
    speed = (.37+.86*z)
    theta = time*speed + math.tau*p
    flicker = .78+.22*np.sin(theta*3.08+twinkle)
    size_factor = (.27+thickness*1.76)*(1+.27*hit)
    pen = (.73 + 1.85*m*m)*size_factor*unit
    power = (.49 + z*.45) * flicker * (1.+.52*hit)
    # Coordinates here are relative to the layer. Fade through a particle's
    # lifetime rather than giving it a frame-history trail.
    if style == "warp":
        age = (z+.19*time)%1
        fade = np.minimum(1.,age/.20)*np.minimum(1.,(1-age)/.16)
        a = x0*math.tau+.06*time
        radius = (.064+.81*age**2)*(.82+.55*drift)
        dx,dy = radius*np.cos(a),radius*np.sin(a)
        x,y = .5+dx,.5+dy
        dist = (1.7-.83*m)*(.023+.19*age**1.5+.066*hit)
        u,v = x-dx*dist,y-dy*dist
        pen *= .56+2*age
        power *= fade
    else:
        if style == "rain":
            age = (y0 + .43*speed*time)%1
            x = (x0-.41*age)%1.4-.08
            y = -.09+1.31*age
            dist = .023+.13*m
            u,v = x+dist*.31,y-dist
        elif style == "embers":
            age = (y0+.18*speed*time)%1
            x = x0 + .051*np.sin(theta*3)+age*.07*(drift-.5)
            y = 1.08-age
            u,v = x-.008*(drift-.42),y+.019*m
            power *= np.minimum(1.,(1-age)*2)
        elif style == "snow":
            age = (y0 + .12*speed*time)%1
            x = x0 + .041*np.sin(theta*1.6)
            y = 1.12*age-.06
            pen *= 2.24
        else:
            x = x0+.037*np.sin(theta)
            y = y0+.059*np.sin(theta*.72+drift)
    frame = np.zeros((h,w,3),np.uint8)
    tones = (1.-tint[:,None])*colors[0]+tint[:,None]*colors[1]
    tones = (tones*.84+41)*power[:,None]
    positions = np.rint(np.column_stack((x*w,y*h))*16).astype(int).tolist()
    radii = np.maximum(1,np.rint(pen)).astype(int).tolist()
    if style in ("warp", "embers", "rain"):
        tails = np.rint(np.column_stack((u*w,v*h))*16).astype(int).tolist()
        for tip,tail,c,r in zip(positions,tails,tones.tolist(),radii):
            mid = ((tip[0]+tail[0])//2,(tip[1]+tail[1])//2)
            if style == "embers":
                cv2.line(frame,tail,tip,c,r,cv2.LINE_AA,4)
            else:
                # Taper toward the vanishing point and add an exposed tip.
                end = ((tip[0]+mid[0])//2,(tip[1]+mid[1])//2)
                cv2.line(frame,tail,mid,tuple(.24*i for i in c),max(1,r//2),cv2.LINE_AA,4)
                cv2.line(frame,mid,tip,tuple(.61*i for i in c),max(1,r-1),cv2.LINE_AA,4)
                cv2.line(frame,end,tip,c,r,cv2.LINE_AA,4)
            cv2.circle(frame,tip,r*10,tuple(i*1.6 for i in c),-1,cv2.LINE_AA,4)
    elif style == "bokeh":
        for pos,c,r in zip(positions,tones.tolist(),pen):
            radius = max(6,round(r*220))
            body = tuple(i*.37 for i in c)
            cv2.circle(frame,pos,radius,body,-1,cv2.LINE_AA,4)
            cv2.circle(frame,pos,radius,c,max(1,round(r)),cv2.LINE_AA,4)
    else:
        for (i,j),c,rad in zip(positions,tones.tolist(),pen):
            if style=="stars" and rad > unit*1.8:
                d = round(16*rad*3.7)
                glint = tuple(i*.75 for i in c)
                cv2.line(frame,(i-d,j),(i+d,j),glint,1,cv2.LINE_AA,4)
                cv2.line(frame,(i,j-d),(i,j+d),glint,1,cv2.LINE_AA,4)
            cv2.circle(frame,(i,j),max(5,int(rad*12)),c,-1,cv2.LINE_AA,4)
    if glow > 0.:
        small = cv2.resize(frame, (max(1,w//3),max(1,h//3)), interpolation=cv2.INTER_AREA)
        bloom = cv2.GaussianBlur(small,(0,0),.65+unit*1.3)
        cv2.addWeighted(frame,1.,cv2.resize(bloom,(w,h)),glow*(1.2 if style=="bokeh" else 4.9),0,dst=frame)
    blur = unit*softness**2*(10 if style=="bokeh" else 2.6)
    if blur > .23:
        frame = cv2.GaussianBlur(frame,(0,0),blur)
    return _resize(frame,size)


class FieldArt:
    """Render a background, particle or light component to an independent RGB tile."""
    def __init__(self):
        self._plates = {}

    def _photo(self, layer, artwork, size, time, colors, power, softness, glow, hit):
        style = layer.style
        w,h = _working_size(size, 672 if softness > .17 else 2048)
        if artwork is None:
            from .artwork import theme_art
            artwork = theme_art("prism")
        crop = framing(layer) if style != "album" else {}
        key = id(artwork),w,h,softness,tuple(crop.values())
        if key not in self._plates:
            # Keep a reference with the image so recycled Python ids cannot
            # accidentally select a previously imported photograph.
            img = frame_media(artwork, (w,h), **crop)
            pixels = np.asarray(img)
            if softness:
                pixels = cv2.GaussianBlur(pixels,(0,0),max(.2, softness**1.5*min(w,h)*.067))
            if len(self._plates)>=3:
                self._plates.pop(next(iter(self._plates)))
            self._plates[key] = artwork,pixels
        pixels = self._plates[key][1]
        if time:
            zoom = 1 + .042*(1-math.cos(time*.48))
            if style == "album":
                zoom += .042*hit
            matrix = cv2.getRotationMatrix2D((w*.5,h*.5),0,zoom)
            matrix[:,2] += (.32*(zoom-1)*w*math.sin(.47*time),.27*(zoom-1)*h*math.cos(.34*time))
            pixels = cv2.warpAffine(pixels,matrix,(w,h),borderMode=cv2.BORDER_REFLECT_101)
        frame = cv2.convertScaleAbs(pixels,alpha=power*(1+.25*hit if style=="album" else 1.))
        if glow:
            x,y,_,_,_ = _coords(144,87)
            light = _paint(_bell((x+.6)*1.26)*_bell((y-.2)*1.22),
                           _bell((x-.58)*1.31)*_bell((y+.27)*1.43),
                           colors, glow*.79*power)
            cv2.add(frame,cv2.resize(light,(w,h)),dst=frame)
        return _resize(frame,size)

    def draw(self, layer: Element, size, seconds, travel, bass, pulse, artwork=None):
        colors = (_color(layer.color), _color(layer.color2))
        size = tuple(map(int,size))
        time = (.6*float(seconds)+.4*float(travel))*float(layer.gain)
        hit = .38*float(bass)+.62*float(pulse)
        style = layer.style
        width, softness, glow = map(float, (layer.thickness,layer.smooth,layer.glow))
        if layer.kind == "background":
            if style == "solid":
                frame = np.empty((size[1],size[0],3), np.uint8)
                return cv2.rectangle(frame, (0,0), size, tuple(map(float,colors[0]*width)), -1)
            if style in ("album","image","video"):
                return self._photo(layer,artwork,size,time,colors,width,softness,glow,hit)
            return _sky(style,size,time,colors,width,softness,glow,hit)
        if layer.kind == "particles":
            return _particles(style,size,time,colors,width,softness,glow,hit,layer.count)
        if layer.kind == "light":
            return _light(style,size,time,colors,width,softness,glow,hit)
        raise ValueError(f"不支持的场景组件 {layer.kind}")
