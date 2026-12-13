"""Title optics, timing annotations and a focus pull into the main composition."""
from __future__ import annotations

import math
from dataclasses import replace

import cv2
import numpy as np
from PIL import Image, ImageDraw

from .atmosphere import smooth
from .tempo_display import flip
from .typography import _animation, _info, _label, clock

WHITE = (244,249,255)


def _caption(img, x, y, text, size, color=WHITE, align="left", mono=False):
    mask = _info(text, max(5, round(size)), not mono)
    xx = x - mask.width*{"left":0,"center":.5,"right":1}[align]
    img.paste(color,(round(xx),round(y-mask.height*.5)),mask)


def _timeline(img, box, c, duration, fx, primary, accent):
    l,t,r,b = box
    u = (b-t)/76
    width = r-l
    x = round(l+width*min(1., c.t/duration))
    y = round(t+20*u)
    ink = ImageDraw.Draw(img,"RGBA")
    eclipse = fx.theme == "eclipse"
    pen = max(1,round(1.6*u))
    d = max(2,round(u*(4+c.contact)))
    if fx.theme == "sugar":
        # Soft pearls and a mint diamond at the current time.
        ink.line((l,y,x,y),accent,width=pen)
        for j in range(49):
            xx = round(l+j*width/48)
            radius = max(1,round((3 if j%4==0 else 1.4)*u))
            ink.ellipse((xx-radius,y-radius,xx+radius,y+radius),fill=(*WHITE,228 if xx<x else 117))
        for size, color in ((2.4*d, WHITE), (1.55*d, primary)):
            ink.polygon([(x-size,y),(x,y-size),(x+size,y),(x,y+size)],color)
    elif fx.theme == "noir":
        for j in range(105):
            xx = round(l+j*width/104)
            ink.line((xx-2*u,y+4*u,xx+2*u,y-4*u),primary if xx<=x else (*WHITE,94),pen)
        ink.polygon([(x-d,y-3*d),(x+d,y-3*d),(x,y-d)],WHITE)
    else:
        ink.line((l,y,r,y),(*WHITE,85),width=pen)
        ink.line((l,y,x,y),WHITE if eclipse else primary,width=pen)
        for j in range(101):
            xx = round(l+j*width/100)
            length = 10 if j%10==0 else (5 if j%5==0 else 2)
            off = 4 if eclipse else -4
            ink.line((xx,y+off*u,xx,y+(off+math.copysign(length,off))*u),
                     (*WHITE,158 if j%5==0 else 83),width=max(1,round(u)))
        for q, opacity in [(2.4,32),(1.7,75),(1,255)]:
            radius = max(1,int(q*d))
            ink.ellipse((x-radius,y-radius,x+radius,y+radius),fill=(*WHITE,opacity))
    row = t + (53 if eclipse else 47)*u
    _caption(img,l,row,clock(c.t),17*u,mono=True)
    _caption(img,r,row,clock(duration),17*u,(208,217,233),"right",True)
    cx = (l+r)/2
    if eclipse:
        for j in range(1,5):
            _caption(img,l+width*j/5,row,clock(duration*j/5),11*u,(175,180,195),"center",True)
    else:
        # Compact transport symbols sharing the player's time ruler.
        for sign in (-1,1):
            tip = cx+sign*39*u
            ink.polygon([(tip,row),(tip-sign*8*u,row-5*u),(tip-sign*8*u,row+5*u)],WHITE)
            ink.line((tip+sign*2*u,row-5*u,tip+sign*2*u,row+5*u),WHITE,pen)
        ink.ellipse((cx-12*u,row-12*u,cx+12*u,row+12*u),outline=(*WHITE,207),width=pen)
        ink.polygon([(cx-2*u,row-5*u),(cx+5*u,row),(cx-2*u,row+5*u)],WHITE)


def _annotation(img,box,fx,primary,tag,title,opacity):
    if opacity < .15:
        return
    l,t,r,b = box
    unit = (b-t)/(82 if title else 46)
    draw = ImageDraw.Draw(img,"RGBA")
    mid = (l+r)*.5
    y = t-8*unit
    if fx.align == "center":
        _caption(img,mid,y,tag,12*unit,primary,"center")
        return
    if fx.theme == "eclipse":
        unit *= .84
        y = (t+b)/2
        x = l-25*unit
        _caption(img,x,y,tag,12*unit,WHITE,"right")
        draw.line((x-57*unit,y-11*unit,x,y-11*unit),(*WHITE,190))
        draw.line((x-4*unit,y-15*unit,x,y-11*unit,x-4*unit,y-7*unit),WHITE)
        return
    if not title:
        return
    u = unit
    if fx.theme=="sugar":
        draw.rounded_rectangle((l,y-11*u,l+124*u,y+11*u),radius=11*u,fill=WHITE)
        _caption(img,l+62*u,y,"NOW PLAYING",12*u,(135,49,104),"center")
        for j in range(3):
            radius = (4-j)*u
            x = l+(140+12*j)*u
            draw.ellipse((x-radius,y-radius,x+radius,y+radius),(*WHITE,234-59*j))
        return
    for j in range(3):
        x = l+9*j*u
        draw.polygon([(x,y+6*u),(x+6*u,y-6*u),(x+11*u,y-6*u),(x+5*u,y+6*u)],
                     (*primary,255-j*47))
    _caption(img,l+43*u,y,tag,13*u,WHITE)
    pen = max(1,round(u))
    draw.line((l+112*u,y,r,y),(*WHITE,76),width=pen)
    for j in range(11):
        x = r-6*u*j
        draw.line((x,y-3*u,x-3*u,y+3*u),(*WHITE,190),width=pen)


def titles(img, boxes, track, c, duration, fx, primary, accent, ring, bpm):
    start = min(duration*.25,fx.opener)*.83
    local = max(0.,c.t-start)
    opacity,rise,scale = _animation(local,duration-start,c.pulse,fx)
    length = min((duration-start)*.45,fx.typewriter)
    reveal = min(1., local/length) if length else 1.
    script = fx.theme == "eclipse" and fx.font=="classic"
    if script:
        style = replace(fx,font="script",tracking=0.)
    elif fx.theme != "eclipse" and fx.font == "modern":
        style = replace(fx,font="voltage" if fx.theme=="noir" else fx.theme)
    else:
        style = fx
    for tag,key in (("TRACK","title"),("ARTIST","artist")):
        if key not in boxes or not getattr(track,key):
            continue
        title = key == "title"
        box = boxes[key]
        if not ring:
            _annotation(img,box,fx,primary,tag,title,opacity)
        custom = getattr(fx, "title_font" if title else "artist_font", "")
        _label(img,box,getattr(track,key),title,style,opacity,rise,scale if title else 1.,
               reveal,primary,accent,custom)
    if "progress" in boxes:
        _timeline(img,boxes["progress"],c,duration,fx,primary,accent)
    if "cover" in boxes and not ring:
        l,t,r,b = boxes["cover"]
        u = (r-l)/354
        if fx.theme in ("prism", "sugar", "noir"):
            row = t-(44 if fx.theme=="sugar" else 37)*u
            if fx.theme!="sugar":
                _caption(img,l,row,"A L B U M   A R T",11*u,WHITE)
            size = max(5, round((13 if fx.theme=="prism" else 16)*u))
            mask = _info(bpm.label(whole=True), size)
            if bpm.progress < 1:
                previous = _info(bpm.label(previous=True, whole=True), size)
                w, h = max(mask.width, previous.width), max(mask.height, previous.height)
                def aligned(glyph):
                    board = Image.new("L", (w, h))
                    board.paste(glyph, (w-glyph.width, (h-glyph.height)//2))
                    return np.asarray(board)
                mask = Image.fromarray(flip(aligned(previous), aligned(mask), bpm.progress))
            img.paste(WHITE, (round(r-mask.width), round(row-mask.height*.5)), mask)
        elif fx.theme=="eclipse":
            _caption(img,l,t-25*u,"ARTWORK",15*u,WHITE)
    return img


def overture(img, boxes, track, c, duration, fx, primary, accent, base):
    end = min(fx.opener, duration*.25)
    if c.t >= end or not ("title" in boxes or "artist" in boxes):
        return img
    w,h = img.size
    p = c.t/end
    pull = smooth((p-.79)/.21)
    # Defocus the live background so the motion continues across the edit.
    small = cv2.resize(np.asarray(base),(256,144),interpolation=cv2.INTER_AREA)
    soft = cv2.GaussianBlur(small,(0,0),4.1)
    soft = cv2.addWeighted(soft,.87,small,.11,1.)
    # Hold the glint at the title's centre during the rack focus.
    x,y = np.meshgrid(np.linspace(-1,1,256),np.linspace(-1,1,144))
    glow = np.exp(-3*x*x-5*y*y) + .55*np.exp(-43*x*x-1.7*y*y)
    soft = np.clip(soft*(1.-np.minimum(.81,(x*x+y*y)*.45))[:,:,None]+
                   (glow*(.21+.24*c.contact))[:,:,None]*np.array(primary),0,255).astype(np.uint8)
    plate = cv2.resize(soft,(w,h),interpolation=cv2.INTER_LINEAR)
    if pull:
        plate = cv2.addWeighted(plate,1-pull,np.asarray(img),pull,52*math.sin(pull*math.pi)*fx.amount("impact"))
    canvas = Image.fromarray(plate)
    style = replace(fx,font="cinema",align="center",tracking=.54,text_edge=.17,text_gradient=.22,
                    text_glow=min(1.,fx.text_glow*1.53))
    opacity = smooth(p/.18)*(1.-smooth((p-.76)/.18))
    y = h*.445
    u = h/720
    if opacity > .001:
        ink = ImageDraw.Draw(canvas,"RGBA")
        span = w*.23*smooth(p/.29)*(1.-pull)
        for sign in (-1,1):
            x = w*.5
            ink.line((x+sign*18*u,y,x+sign*span,y),(*WHITE,int(165*opacity)),max(1,round(u)))
            ink.polygon([(x,y-5*u),(x+sign*6*u,y),(x,y+5*u)],(*WHITE,int(255*opacity)))
    for title, key, center, height in ((True,"title",.59,.218),(False,"artist",.36,.093)):
        if key not in boxes:
            continue
        box = (w*.086,int(h*(center-height/2)),w*.914,int(h*(center+height/2)))
        size = .96+.065*p+.36*pull+.017*c.contact
        custom = getattr(fx, "title_font" if title else "artist_font", "")
        _label(canvas,box,getattr(track,key),title,style,opacity,1-smooth(p/.5),size,1.,
               primary,accent,custom)
    return canvas
