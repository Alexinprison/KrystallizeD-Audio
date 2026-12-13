"""Composition and layer ordering for concert scenes."""
from __future__ import annotations

import math

import cv2
import numpy as np

from .artwork import theme_art
from .atmosphere import Atmosphere, Score
from .lens import Lens
from .signal_art import arc, meters
from .stage_accents import EXTRA_COLORS, candy_sleeve, noir_sleeve
from .tempo_display import reading
from .stage_type import overture, titles


def _jacket(rgb, box, c, fx, primary):
    if fx.theme == "sugar":
        return candy_sleeve(rgb, box, c, primary)
    if fx.theme == "noir":
        return noir_sleeve(rgb, box, c, primary)
    l,t,r,b = box
    u = (r-l)/354
    outer = max(2,round(13*u))
    ink = (236,247,255)
    pen = max(1,round(u))
    if fx.theme == "prism":
        cv2.rectangle(rgb,(l-outer,t-outer),(r+outer,b+outer),(98,112,145),pen,cv2.LINE_AA)
        for x,dx in ((l-outer,1),(r+outer,-1)):
            for y,dy in ((t-outer,1),(b+outer,-1)):
                d = round(30*u)
                cv2.line(rgb,(x+dx*d,y),(x,y),ink,2*pen,cv2.LINE_AA)
                cv2.line(rgb,(x,y),(x,y+dy*d),ink,2*pen,cv2.LINE_AA)
        for j in range(51):
            y = round(t+(b-t)*j/50)
            x = r+2*outer
            cv2.line(rgb,(x,y),(x+round((12 if j%5==0 else 4)*u),y),
                     ink if j%5==0 else (131,163,197),pen,cv2.LINE_AA)
        y = round(t+(b-t)*(.5+.49*math.sin(c.travel*1.34)))
        cv2.circle(rgb,(r+2*outer,y),max(1,round(4*u)),primary,-1,cv2.LINE_AA)
    else:
        for k in (-1,1):
            if fx.theme == "voltage":
                x = l-outer if k<0 else r+outer
                y = int((b+t)/2+k*(b-t)*.28*math.sin(c.travel*1.43))
                d = round((b-t)*(.16+.24*c.contact))
                cv2.line(rgb,(x,y-d),(x,y+d),ink,2*pen,cv2.LINE_AA)
                cv2.line(rgb,(x,y-d),(x,y-d+round(18*u)),primary,4*pen,cv2.LINE_AA)
            else:
                y = b+outer if k>0 else t-outer
                x = r if k>0 else l
                cv2.line(rgb,(x,y),(x-k*round(98*u),y),ink,pen*2,cv2.LINE_AA)


class Stage:
    def __init__(self, aa, size):
        self.score = Score(aa)
        self.background = Atmosphere(size)
        self.lens = Lens()

    def frame(self, renderer, boxes, palette, t, i, bass, pulse):
        layout = renderer.layout
        fx = layout.fx
        ring = layout.mode == "ring"
        aa = renderer.audio
        track = renderer.track
        primary,accent = palette[2:]
        c = self.score.sample(aa,i,t,bass,pulse,fx,layout.response)
        rgb = self.background.draw(boxes,track,fx,palette,c,ring)
        self.instruments(renderer, rgb, boxes, palette, c, i)
        img = renderer.scene.finish(rgb,fx,t,bass,pulse,renderer._envelope)
        bpm = reading(aa, t)
        end = min(fx.opener,renderer.duration*.25)
        if t < end and ("title" in boxes or "artist" in boxes):
            plate = img
            if t > end*.79:
                img = titles(img.copy(),boxes,track,c,renderer.duration,fx,primary,accent,ring,bpm)
            return overture(img,boxes,track,c,renderer.duration,fx,primary,accent,plate)
        return titles(img,boxes,track,c,renderer.duration,fx,primary,accent,ring,bpm)

    def instruments(self, renderer, rgb, boxes, palette, c, i, stretch=False):
        layout = renderer.layout
        fx = layout.fx
        ring = layout.mode == "ring"
        aa,track = renderer.audio, renderer.track
        t, bass, pulse = c.t, c.bass, c.pulse
        primary,accent = palette[2:]
        if "wave" in boxes:
            if not ring and fx.theme == "eclipse":
                self.lens.draw(rgb,boxes["wave"],t,aa.wave[i],aa.spectrum[i],bass,pulse,fx)
            else:
                tinted = layout.palette in EXTRA_COLORS or fx.theme in ("sugar", "noir")
                tint = primary if tinted or fx.theme=="voltage" else (56,206,255)
                arc(rgb,boxes["wave"],aa,i,c,fx,layout.response,tint,accent if tinted else None)
        if "cover" in boxes:
            art = track.cover or theme_art(fx.theme)
            renderer._cover(rgb,boxes["cover"],t,pulse,art,stretch)
            if not ring:
                _jacket(rgb,boxes["cover"],c,fx,primary)
        if "spectrum" in boxes:
            if ring:
                l,top,r,b = boxes["spectrum"]
                center = ((l+r)//2,(top+b)//2)
                radius = round((r-l)*.325)
                ry = round((b-top)*.325) if stretch else radius
                if stretch:
                    cv2.ellipse(rgb,center,(radius,ry),0,0,360,primary,max(1,round(radius*.01)),cv2.LINE_AA)
                else:
                    cv2.circle(rgb,center,radius,primary,max(1,round(radius*.01)),cv2.LINE_AA)
                for k in range(3):
                    start = 120*k+c.travel*35
                    cv2.ellipse(rgb,center,(radius+5,ry+5),0,start,start+31+60*pulse,
                                (252,254,255),max(1,round(radius*.017)),cv2.LINE_AA)
                renderer._spectrum(rgb,boxes["spectrum"],i,stretch)
            else:
                meters(rgb,boxes["spectrum"],aa,i,c,fx,layout.response,self.score.reference,palette)
