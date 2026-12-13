"""Antialiased signal geometry on small, clipped additive light buffers."""
from __future__ import annotations

import math

import cv2
import numpy as np

from .stage_accents import EXTRA_COLORS

AA = cv2.LINE_AA


def _spread(v, n, sigma=0.):
    row = np.asarray(v, np.float32).reshape(1, -1)
    if sigma:
        row = cv2.GaussianBlur(row, (0,1), sigma)
    return cv2.resize(row, (n,1), interpolation=cv2.INTER_CUBIC)[0]


def _path(heights, left, top, width, amplitude):
    xs = np.linspace(left, left+width, len(heights))
    return np.rint(np.column_stack((xs, top-amplitude*heights))*16).astype(np.int32)


def _ink(img, path, color, weight):
    cv2.polylines(img, [path], False, color, weight, AA, 4)


def _surface(img, box):
    l,t,r,b = box
    h = b-t
    margin = max(4, round(.14*h))
    x, y = max(0, l-margin), max(0, t-margin)
    region = img[y:b+margin, x:r+margin]
    return region, np.zeros_like(region), (l-x,t-y,r-x,b-y)


def _light(roi, tube, brightness, blur, fringe):
    h,w = tube.shape[:2]
    if fringe > .1:
        # Dissociate the red and violet caustics on the rims only.
        r,g,b = cv2.split(tube)
        trans = np.array([[1,0,fringe],[0,1,0]], np.float32)
        r = cv2.warpAffine(r, trans, (w,h))
        trans[0,2] *= -1
        b = cv2.warpAffine(b, trans, (w,h))
        tube = cv2.merge((r,g,b))
    if blur > 0.:
        small = cv2.resize(tube, (max(1,w//4),max(1,h//4)), interpolation=cv2.INTER_AREA)
        glow = cv2.GaussianBlur(small, (0,0), max(.8, h/103))
        cv2.addWeighted(roi,1.,cv2.resize(glow,(w,h)),blur,0,dst=roi)
    cv2.addWeighted(roi,1.,tube,brightness,0,dst=roi)


def arc(rgb, box, aa, i, c, fx, response, color, second=None):
    """Two time-offset voltage traces. One ionised fringe and a hot core."""
    roi, tube, (l,t,r,b) = _surface(rgb, box)
    w,h = r-l,b-t
    u = max(.15, h/(170 if fx.theme=="voltage" else 109))
    n = min(1200, max(128, w))
    x = np.linspace(0.,1.,n)
    pulse = c.contact
    current = aa.wave[i]
    past = aa.wave[max(0,i-1)]
    a = _spread(current,n)
    fine = _spread(np.concatenate((past,current,aa.wave[max(0,i-2)])),n)
    shape = .65*a+.35*fine
    prism = fx.theme == "prism"
    scale = .46*h*(.78+.44*pulse)*(.86+.14*response)*(1+fx.amount("bass_scale")*c.bass*.21)
    if not prism:
        # Keep the two traces close where the voltage crosses zero.
        detail = _spread(np.concatenate([aa.wave[max(0,i-j)] for j in range(6)]),n)
        shape = (.72*shape+.28*detail)*(.82+.29*np.cos(x*math.tau*3+c.travel*4)**2)
    else:
        scale *= .81
    y = (t+b)*.5
    tint = tuple(int(min(255, v*.64+44)) for v in color)
    blur = fx.amount("bloom")
    for layer, line in enumerate((shape, .65*shape-.32*_spread(past,n))):
        line = _path(np.tanh(line*1.35),l,y,w,scale)
        pen = max(1,round(u*(1.25 if layer or prism else 1.95)))
        _ink(tube,line,tint if layer==0 else (second or (65,157,243)),pen)
        if layer == 0:
            core = line
    if fx.trails:
        trail = _path(_spread(aa.wave[max(0,i-round(aa.fps*fx.trail_time))], n),l,y,w,.70*scale)
        _ink(tube,trail,tuple(int(v*fx.amount("trails")*.48) for v in tint),max(1, round(u)))
    small = cv2.GaussianBlur(tube,(0,0),max(.6,u*1.6))
    cv2.addWeighted(tube, .84, small, .51+1.66*blur, 0, dst=tube)
    _light(roi,tube,.94,(2.2 if prism else 5.1)*blur,
           u*fx.amount("dispersion")*(1.5+4*pulse))
    white = (240,255,255) if second is None else tuple(126+v//2 for v in color)
    _ink(roi,core,white,max(1,round(u*(.9 if prism else 1.7))))


def _levels(aa, i, c, fx, response, reference):
    n = round(aa.fps*max(fx.hold+.30, fx.trail_time))
    data = aa.spectrum[max(0,i-n):i+1][::-1]
    history = np.minimum(1., data/(reference*.82+.18)*(.88+.12*response))
    age = np.arange(len(history),dtype=np.float32)[:,None]/aa.fps
    peak = (history-np.maximum(0.,age-fx.hold)/.32).max(axis=0)
    trail = (history*np.maximum(0.,1-age/fx.trail_time)).max(axis=0)
    live = history[0]*.45+history[:4].mean(axis=0)*.55
    return live, trail, peak


def _prism(tube, coords, levels, c, fx, accent):
    l,t,r,b = coords
    w,h = r-l,b-t
    u = h/180
    n = min(640, max(96,w))
    live, trail, peak = levels
    # The three ribbons sample independent frequency envelopes. Integrating
    # across bands leaves a continuous silhouette even on isolated notes.
    x = np.linspace(0.,1.,n)
    edge = np.sin(math.pi*x)**.55
    top = _spread(live,n,1.75)
    delay = _spread(trail,n,1.5)
    power = .82 + fx.amount("bass_scale")*(.33*c.bass+.25*c.contact)
    z = c.travel*.88
    blue = (.23+.77*np.sin(2*math.pi*x+z)**2)*np.maximum(0, top)**1.3
    aqua = (.42+.58*np.cos(2.3*math.pi*x-z)**2)*np.maximum(0, delay)**1.25
    ice = (.16+.84*np.sin(3.05*math.pi*x+.6*z)**2)*np.maximum(0,top)**1.58
    colors = [tuple(int(v*.63) for v in accent), (5,152,197), (163,214,241)]
    for idx, profile in enumerate((blue*.96, aqua*fx.amount("trails")*1.46, ice*.93)):
        ridge = _path(profile*edge*power,l,b,w,h)
        mesh = np.vstack([ridge,[(r*16,b*16),(l*16,b*16)]]).astype(np.int32)
        cv2.fillPoly(tube,[mesh],colors[idx],AA,4)
        _ink(tube,ridge,[(184,166,252),(116,255,255),(255,255,255)][idx],max(1,round(1.35*u)))
    if t>=0 and b<=tube.shape[0] and l>=0 and r<=tube.shape[1]:
        strip = tube[t:b,l:r]
        fade = np.linspace((1.,1.,1.),(.19,.52,.98),h,dtype=np.float32)
        cv2.multiply(strip, np.broadcast_to(fade[:,None,:],strip.shape).copy(), dst=strip, dtype=cv2.CV_8U)
    bars = np.round(live**1.75*h*.49*power).astype(int).tolist()
    points = np.round(peak**1.95*h*.59*power).astype(int).tolist()
    fades = np.linspace((91,166,255),(228,148,255),64).astype(int).tolist()
    for j,(bar,p) in enumerate(zip(bars,points)):
        xx = round(l+(j+.5)*w/64)
        width = max(1,round(w/260))
        cv2.line(tube,(xx,b),(xx,b-bar),fades[j] if j%3 else (189,231,255),width,AA)
        if fx.peaks and p:
            cv2.line(tube,(xx-width,b-p),(xx+width,b-p),
                     (127,194,220+35*fx.amount("peaks")), max(1,round(1.8*u)),AA)
    cv2.line(tube,(l,b),(r,b),(247,255,255),max(1,round(u*2)),AA)


def _voltage(tube, coords, levels, c, fx, accent):
    l,t,r,b = coords
    w,h = r-l,b-t
    live,trail,peak = levels
    n = 17
    power = .74 + fx.amount("bass_scale")*(.28*c.bass+.16*c.contact)
    def bands(values):
        return np.clip(_spread(values,n,.95),0.,1.)**1.86*power
    heights = bands(live)
    peaks = bands(peak)
    tails = bands(trail)
    unit = w/n
    edge = max(1,round(unit*.045))
    # A white ceramic face over a luminous coloured rim.
    for j in range(n):
        x = round(l+(j+.10)*unit)
        x2 = max(x+1,round(l+(j+.90)*unit))
        y = b-max(1,round(h*float(heights[j])))
        y2 = b-round(h*float(peaks[j]))
        if fx.trails:
            cv2.rectangle(tube,(x,b-round(h*float(tails[j]))),(x2,b),
                          tuple(int(a*fx.amount("trails")*.36) for a in accent),-1)
        if fx.peaks and y2 < y-edge*2:
            cv2.line(tube,(x,y2),(x2,y2),tuple(int(a*fx.amount('peaks')) for a in (88,191,255)),edge)
        cv2.rectangle(tube,(x,y),(x2,b),(64,208,255),-1,AA)
        if y+2*edge < b and x2-x > edge*2:
            cv2.rectangle(tube,(x+edge,y+edge),(x2-edge,b-edge),(218,255,255),-1,AA)
        cv2.line(tube,(x,y),(x2,y),(255,255,255),edge,AA)


def _eclipse(tube, coords, levels, c, fx, accent):
    l,t,r,b = coords
    w,h = r-l,b-t
    live,trail,peak = levels
    n = 82
    energy = .84 + fx.amount("bass_scale")*(.30*c.bass+.28*c.contact)
    bars = np.clip(_spread(live,n,.68),0.,1.)**1.72*energy
    cells = np.arange(0,22)[:,None]
    active = cells <= bars*16
    dots = np.where(active, np.minimum(1.,.44+.57*cells/np.maximum(1,bars*16)),.044)
    # Build the whole dot matrix by scaling a grid of tiny luminous cells.
    texture = np.zeros((22*6,n*6),np.uint8)
    texture.reshape(22,6,n,6)[:,1:5,:,1:5] = (dots[::-1]*244).astype(np.uint8)[:,None,:,None]
    panel = cv2.resize(texture,(w,h),interpolation=cv2.INTER_AREA)
    mask = cv2.cvtColor(panel,cv2.COLOR_GRAY2RGB)
    x0,x1 = max(l,0),min(r,tube.shape[1])
    y0,y1 = max(t,0),min(b,tube.shape[0])
    tube[y0:y1,x0:x1] = mask[y0-t:y1-t,x0-l:x1-l]
    for values,scale,amount,tint in [(trail,.63,fx.amount("trails"),(195,189,216)),
                                     (peak,.92,fx.amount("peaks"),(241,249,255))]:
        if not amount:
            continue
        shape = np.clip(_spread(values,18,1.65),0.,1.)**1.55
        path = _path(shape,l,b,w,h*scale*energy)
        color = tuple(int(v*amount) for v in tint)
        _ink(tube,path,color,max(1,round(h/160)))
        for point in path:
            cv2.circle(tube,tuple(point),round(h*.013*16),color,-1,AA,4)


def _candy(tube, coords, levels, c, fx, palette):
    l,t,r,b = coords
    w,h = r-l,b-t
    n = 28
    strength = min(.91, .73+fx.amount("bass_scale")*(.21*c.bass+.12*c.contact))
    live, trail, peak = [np.clip(_spread(a,n,.70),0.,1.)**1.24*strength for a in levels]
    palette = np.linspace(*palette[2:],n)
    width = max(1,round(.54*w/n))
    for j,color in enumerate(palette):
        x = round(l+(j+.5)*w/n)
        y = b-round((.045+live[j])*h)
        if fx.trails:
            end = b-round((.045+trail[j])*h)
            cv2.line(tube,(x,b),(x,end),(color*fx.amount("trails")*.34).tolist(),width,AA)
        cv2.line(tube,(x,b),(x,y),color.tolist(),width,AA)
        if fx.peaks:
            dot = b-round((.085+peak[j])*h)
            cv2.circle(tube,(x,dot),max(1,round(width*.21)),
                       (color*fx.amount("peaks")).tolist(),-1,AA)
        if width >= 4:
            cv2.circle(tube,(x-width//6,y),max(1,width//7),(255,253,255),-1,AA)


def _blades(tube, coords, levels, c, fx, palette):
    l,t,r,b = coords
    w,h = r-l,b-t
    n = 52
    strength = min(.99, .78+fx.amount("bass_scale")*(.23*c.bass+.22*c.contact))
    live, trail, peak = [np.clip(_spread(a,n,.47),0.,1.)**1.52*strength for a in levels]
    primary, accent = np.asarray(palette[2:])
    pen = max(1,round(h/136))
    dx = w/n
    for j,value in enumerate(live):
        x = round(l+(j+.13)*dx)
        x1 = max(x+1,round(l+(j+.83)*dx))
        y = b-max(pen,round(h*value))
        if fx.trails:
            red = (accent*fx.amount("trails")*.43).tolist()
            cv2.rectangle(tube,(x,b-round(h*trail[j])),(x1,b),red,-1)
        edge = min(b,y+max(1,round(dx*.40)))
        blade = np.int32([(x,b),(x,edge),(x1,y),(x1,b)])
        cv2.fillConvexPoly(tube,blade,(primary*(.53+.45*value)).tolist(),AA)
        cv2.line(tube,(x,int(blade[1,1])),(x1,y),(255,161,148),pen,AA)
        if fx.peaks:
            mark = b-round(h*peak[j])
            cv2.line(tube,(x,mark),(x1,mark),(primary*fx.amount("peaks")).tolist(),pen,AA)


def meters(rgb, box, aa, i, c, fx, response, reference, palette):
    roi, tube, coords = _surface(rgb, box)
    levels = _levels(aa,i,c,fx,response,reference)
    if fx.theme == "sugar":
        _candy(tube,coords,levels,c,fx,palette)
        # Knock out the plate below the candy stripes so the mint survives
        # both additive bloom and the brighter pink backgrounds.
        matte = 255 - tube.max(axis=2)
        cv2.multiply(roi, cv2.cvtColor(matte, cv2.COLOR_GRAY2RGB), dst=roi, scale=1/255)
    elif fx.theme == "noir":
        _blades(tube,coords,levels,c,fx,palette)
    else:
        art = {"prism":_prism,"voltage":_voltage,"eclipse":_eclipse}[fx.theme]
        art(tube,coords,levels,c,fx,palette[-1])
        if palette in EXTRA_COLORS.values():
            tint = np.linspace(*palette[2:],tube.shape[1],dtype=np.float32)
            value = tube.max(axis=2,keepdims=True)
            tube[:] = np.clip(value/255*tint + np.maximum(value.astype(np.float32)-220,0)*1.2,0,255)
    strength = fx.amount("dispersion")*(.45+2.4*c.contact)
    if fx.theme == "voltage":
        strength *= 2.55
    _light(roi,tube,.93,(.52 if fx.theme == "prism" else .87)*fx.amount("bloom"),strength*(box[3]-box[1])/180)
