"""Vector details for the two concert sleeves. All motion follows the song clock."""
from __future__ import annotations

import math

import cv2
import numpy as np

from .artwork import HEART, SPARK

AA = cv2.LINE_AA
EXTRA_COLORS = {
    "candy": ((50, 21, 79), (156, 61, 133), (255, 112, 178), (109, 255, 228)),
    "crimson": ((6, 2, 6), (91, 3, 13), (255, 27, 51), (218, 6, 23)),
}
_DUST = np.random.default_rng(318).random((82, 5))


def plate(image, u, v, palette):
    """Light the cover artwork in the chosen tint, leaving room for lettering."""
    dark, light, primary, accent = palette
    candy = palette == EXTRA_COLORS["candy"]
    contrast = np.asarray(primary, np.float32)/255
    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    surface = gray[:,:,None]*contrast*(.35 if candy else .86)
    if candy:
        surface += np.asarray(dark) + .60*np.asarray(light)
        petals = np.exp(-4*(u+.56)**2 - 8*(v+.25)**2)
        surface += petals[:,:,None]*np.asarray(primary)*.62
        corner = np.exp(-6*(u-.74)**2 - 12*(v-.58)**2)
        surface += corner[:,:,None]*np.asarray(accent)*.71
        surface *= (1-.18*np.exp(-7*(u-.12)**2 - 4*v*v))[:,:,None]
    else:
        radius = np.hypot(u-.48,v)
        ring = np.exp(-18*(radius-.35)**2)
        light = np.exp(-9*(u-.63)**2 - 4*(v+.21)**2)
        surface *= (.10+.82*light)[:,:,None]
        surface += np.asarray(dark) + (.48*ring+.29*light)[:,:,None]*np.asarray(primary)
    return np.clip(surface,0,255).astype(np.uint8)


def _sticker(rgb, poly, x, y, radius, ink, border=0):
    path = np.rint((poly*radius+(x,y))*16).astype(np.int32)
    if border:
        cv2.polylines(rgb, [path], True, (255,249,252), border, AA, 4)
    cv2.fillPoly(rgb, [path], ink, AA, 4)


def _rounded(rgb, box, radius, ink, pen):
    l,t,r,b = box
    d = max(1, min(radius, (r-l)//2, (b-t)//2))
    for x in (l,r):
        cv2.line(rgb, (x,t+d), (x,b-d), ink, pen, AA)
    for y in (t,b):
        cv2.line(rgb, (l+d,y), (r-d,y), ink, pen, AA)
    for x,y,a in ((l+d,t+d,180),(r-d,t+d,270),(r-d,b-d,0),(l+d,b-d,90)):
        cv2.ellipse(rgb,(x,y),(d,d),0,a,a+90,ink,pen,AA)


def candy_sleeve(rgb, box, c, tint):
    """Photo with a scalloped border, a foil heart and a peeking mascot."""
    l,t,r,b = box
    u = min(r-l,b-t)/360
    d = max(2,round(13*u))
    pen = max(1,round(2*u))
    white, pink, shadow = (255,247,243), (255,87,150), (92,33,87)
    frame = (l-d,t-d,r+d,b+d)
    for x in np.linspace(l+4,r-4,21):
        for y in (t-d,b+d):
            cv2.circle(rgb,(round(x),y),d,white,-1,AA)
    for y in np.linspace(t+4,b-4,21):
        for x in (l-d,r+d):
            cv2.circle(rgb,(x,round(y)),d,white,-1,AA)
    _rounded(rgb,frame,d,white,d+max(1,round(4*u)))
    _rounded(rgb,frame,d,tint,pen)
    _sticker(rgb,HEART,r-6*u,b+2*u,(35+5*c.pulse)*u,pink,pen*5)
    _sticker(rgb,SPARK,r-19*u,b-8*u,8*u,white)
    # A pair of pink-lined ears and a small face bounce above the corner.
    x,y = l+46*u, t-u*(17+9*c.contact+2*math.sin(c.t*2.5))
    def oval(dx,dy,rx,ry,col,angle=0):
        cv2.ellipse(rgb,(round(x+dx*u),round(y+dy*u)),(max(1,round(rx*u)),max(1,round(ry*u))),
                    angle,0,360,col,-1,AA)
    for side in (-1,1):
        oval(side*22,-27,12,29,white,side*18)
        oval(side*22,-27,6,20,tint,side*18)
    oval(0,0,38,29,white)
    for side in (-1,1):
        oval(side*22,6,7,4,tint)
        oval(side*13,-2,3,4,shadow)
    oval(0,3,3,2,pink)
    for off in (-5,5):
        cv2.ellipse(rgb,(round(x+off*u),round(y+4*u)),(max(1,round(5*u)),max(1,round(5*u))),
                    0,0,180,shadow,pen,AA)


def noir_sleeve(rgb, box, c, tint):
    """Moving red registration lines on a black lacquer jacket."""
    l,t,r,b = box
    u = min(r-l,b-t)/344
    pen = max(1,round(1.8*u))
    d = max(2,round(13*u))
    cv2.rectangle(rgb,(l-d,t-d),(r+d,b+d),tint,pen,AA)
    for x,dx in ((l-d,1),(r+d,-1)):
        for y,dy in ((t-d,1),(b+d,-1)):
            k = max(2,round(u*(31+c.contact*26)))
            cv2.polylines(rgb,[np.int32([(x+dx*k,y),(x,y),(x,y+dy*k)])],False,
                          (255,242,242),pen*2,AA)
    scan = round(l+(r-l)*(.5+.48*math.sin(c.travel*1.08)))
    for j in range(45):
        x = round(l+(r-l)*j/44)
        n = max(1,round(u*(13 if j%4==0 else 5)))
        cv2.line(rgb,(x,b+2*d),(x,b+2*d+n),tint,pen,AA)
    arrow = np.int32([(scan-d,b+4*d),(scan,b+3*d),(scan+d,b+4*d)])
    cv2.fillConvexPoly(rgb,arrow,(255,244,233),AA)


def confetti(rgb, box, c, tint, fx):
    """Use local compositing so dim stars never punch holes in a bright plate."""
    l,t,r,b = box
    u = (b-t)/720
    sugar = fx.theme == "sugar"
    power = fx.amount("particles")
    speed = .021*c.travel*(.45+fx.amount("depth"))
    for k,(x0,y0,z,phase,scale) in enumerate(_DUST):
        x = round(l+(r-l)*((x0+(.014*math.sin(c.t+phase*10) if sugar else speed*z*.31))%1.))
        y = round(t+(b-t)*((y0-speed*(.43+z))%1.))
        if not 0 <= x < rgb.shape[1] or not 0 <= y < rgb.shape[0]:
            continue
        shine = .5+.5*math.cos(c.t*(1.1+z)+phase*24)
        # Keep sparkles at the margins bright. Drift gently through the type
        # and the meter so the level markers remain distinct from the dust.
        edge = max(abs((x-l)/(r-l)-.5), abs((y-t)/(b-t)-.5))
        veil = .35+.65*min(1.,max(0.,(edge-.265)*9.))
        a = min(1.,power*(.44+.80*shine+.29*c.contact))*veil
        size = u*(3+z*scale*15)*(1+.46*c.contact)
        ink = (255,249,207) if sugar and k%3 else tint
        col = tuple(int(ch+(v-ch)*a) for ch,v in zip(rgb[y,x].tolist(),ink))
        if sugar:
            _sticker(rgb,HEART if k%4==0 else SPARK,x,y,size*(.6+.5*shine),col)
        else:
            length = max(1,round(size*(.45+.94*c.contact)))
            cv2.line(rgb,(x,y),(x+round(length*.34),y-length),col,max(1,round(1.6*u*z)),AA)


def halo_grid(rgb, box, c, primary, fx):
    """A diffraction grating in the corners, or a rotating mechanical dial."""
    l,t,r,b = box
    x0,y0 = (r+l)/2, (b+t)/2
    w,h = r-l,b-t
    u = h/720
    angle = c.travel*fx.amount('depth')
    light = fx.amount('grid')*(.46+.5*c.contact+.18*c.bass)
    ink = tuple(int(channel*light) for channel in primary)
    lines = np.zeros_like(rgb)
    if fx.theme == "sugar":
        for sign in (-1,1):
            x = np.linspace(l,r,190)
            phase = (x-l)/w*math.tau
            for j in range(9):
                edge = .428+.016*j + .044*np.sin(phase*2+angle*.46+j*.13)
                edge += .046*np.cos(phase+angle*.72-j*.15)
                y = y0+sign*h*edge
                pts = np.rint(np.column_stack((x,y))*16).astype(np.int32)
                cv2.polylines(lines,[pts],False,ink,max(1,round(u)),AA,4)
    else:
        center = (round(x0),round(y0))
        for radius,weight,speed in ((282,1,1),(334,1,-1),(356,2,1)):
            rad = (round(w*radius/720),round(u*radius))
            cv2.ellipse(lines,center,rad,0,0,360,ink,max(1,round(weight*u)),AA)
            for j in range(4):
                start = 18*angle*speed+90*j
                cv2.ellipse(lines,center,rad,0,start,start+12+24*c.pulse,
                            tuple(min(255,v*2) for v in ink),max(1,round(3*u)),AA)
        theta = np.arange(120)*math.tau/120+angle*.092
        unit = np.column_stack((np.cos(theta)*w/720,np.sin(theta)*u))
        ticks = np.where(np.arange(120)%5,307,321)
        starts = np.rint(unit*301+center).astype(int).tolist()
        ends = np.rint(unit*ticks[:,None]+center).astype(int).tolist()
        for a,z in zip(starts,ends):
            cv2.line(lines,a,z,ink,max(1,round(1.8*u)),AA)
    cv2.add(rgb,lines,dst=rgb)
