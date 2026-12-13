"""Deterministic premultiplied composition, shared by Qt, snapshots and exports."""
from __future__ import annotations

from dataclasses import replace
from functools import lru_cache
from pathlib import Path
import math
import os
import unicodedata

import cv2
import numpy as np
from PIL import Image,ImageDraw,ImageOps

from .artwork import theme_art
from .background import VideoFrames, frame_media, framing
from .color_grade import grade_array, grade_image, key as grade_key
from .composition import RANGES
from .camera_curve import drum_amplitude
from .effects import Effects
from .field_art import FieldArt
from .instruments import Instruments
from .tempo_display import reading, flip
from .lens import Lens
from .typography import _face,_clusters,_measure,_font,_mask,clock

AA=cv2.LINE_AA


def color(code):
    return tuple(bytes.fromhex(code[1:]))


@lru_cache(maxsize=6)
def _picture(path, version):
    with Image.open(path) as img:
        img.thumbnail((2688,2688), Image.Resampling.LANCZOS)
        return ImageOps.exif_transpose(img).convert("RGBA")


def read_picture(path):
    return _picture(path,Path(path).stat().st_mtime_ns)


def modulate(layer,aa,i,t,pulse,fx=None):
    if layer.driver=="none" or not layer.amount:
        return layer
    data=aa.spectrum[i]
    drive=layer.driver
    if drive == "level" or (drive == "drums" and (
            layer.target == "scale" or fx is not None and fx.beat_source == "audio")):
        value = drum_amplitude(aa, fx or Effects(), t, independent=drive=="drums") or 0.
    elif drive in ("downbeat", "onset"):
        events = getattr(aa, drive, None)
        # Keep a short tail so 30 fps output never drops an inter-frame event.
        value = max((float(events[i-j]) * (1-j/4) for j in range(min(i+1, 4))),
                    default=0.) if events is not None else 0.
    elif drive=="drums":
        value=float(aa.drum_pulse[i]) if aa.drum_pulse is not None else 0.
    elif drive=="clock":
        value=.5-.5*math.cos(t*1.07)
    elif drive=="mid":
        value=float(data[12:36].mean())
    elif drive=="high":
        value=float(data[36:].mean())
    elif drive=="kick":
        value=pulse
    else:
        value=float(getattr(aa,{"energy":"rms"}.get(drive,drive))[i])
    key=layer.target
    multiplier={"angle":180.,"x":.5,"y":.5,"gain":2.}.get(key,1.)
    base=getattr(layer,key)
    if key in ("width","height","scale"):
        multiplier=base
    lo,hi=RANGES[key]
    adjusted=max(lo,min(hi,base+multiplier*value*layer.amount))
    return replace(layer,**{key:adjusted})


def _ramp(size,one,two):
    return cv2.resize(np.array([[color(one),color(two)]],np.uint8),size)


def _gray(a):
    return cv2.cvtColor(a,cv2.COLOR_GRAY2RGB)


def _times(rgb,mask):
    return cv2.multiply(rgb,_gray(mask),scale=1/255)


def _haze(rgb,amount):
    if amount<.001:
        return rgb
    h,w=rgb.shape[:2]
    mini=cv2.resize(rgb,(max(1,w//3),max(1,h//3)),interpolation=cv2.INTER_AREA)
    soft=cv2.GaussianBlur(mini,(0,0),max(.7,min(w,h)*.012))
    return cv2.addWeighted(rgb,1,cv2.resize(soft,(w,h)),amount*1.22,0)


def _stamp(size,art,item,grade=None):
    """Crop without painting over transparent pixels of imported marks."""
    w,h=size
    s=min(w,h)
    margin=round(s*.035)
    width=max(1,w-2*margin)
    height=max(1,h-2*margin)
    style=item.style
    frame=round(item.thickness*.045*s)
    mode=Image.Resampling.LANCZOS
    if style=="fit":
        scale=min(width/art.width,height/art.height)
        cut=art.resize((max(1,round(art.width*scale)),max(1,round(art.height*scale))),mode)
        width,height=cut.size
    elif style=="stretch":
        cut=art.resize((width,height),mode)
    elif item.kind == "image" and style == "fill":
        cut = frame_media(art, (width, height), **framing(item), preserve_alpha=True)
    else:
        cut=ImageOps.fit(art,(width,height),mode)
    cut = grade_image(cut, grade)
    x,y=(w-width)//2,(h-height)//2
    gx,gy=x+width-1,y+height-1
    alpha=Image.new("L",size)
    draw=ImageDraw.Draw(alpha)
    a,b=w//2,h//2
    d=max(1,round(.183*s))
    if style in ("disc","vinyl"):
        draw.ellipse((x,y,gx,gy),255)
    elif style=="diamond":
        draw.polygon([(a,y),(gx,b),(a,gy),(x,b)],255)
    elif style=="octagon":
        draw.polygon([(x+d,y),(gx-d,y),(gx,y+d),(gx,gy-d),(gx-d,gy),
                      (x+d,gy),(x,gy-d),(x,y+d)],255)
    else:
        draw.rounded_rectangle((x,y,gx,gy),round(item.smooth*s*.39),255)
    rgba=Image.new("RGBA",size)
    rgba.paste(cut,(x,y))
    mask=cv2.multiply(np.array(alpha),np.asarray(rgba)[:,:,3],scale=1/255)
    rgb=np.array(rgba.convert("RGB"))
    ramp=_ramp(size,item.color,item.color2)
    if style=="vinyl":
        Y,X=np.ogrid[:h,:w]
        radius=np.hypot((X-a)/width,(Y-b)/height)
        grooves=12+np.sin(radius*650)*7+32*np.cos(2*np.arctan2(Y-b,X-a))**12
        select=radius>.286
        rgb[select]=np.clip(grooves[select,None]*np.array([.8,.93,1.2]),0,255).astype(np.uint8)
        cv2.circle(rgb,(a,b),round(s*.023),(5,7,14),-1,AA)
    if frame and style!="fit":
        inside=cv2.erode(mask,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(frame*2+1,)*2))
        rgb[inside<mask]=ramp[inside<mask]
    if style=="polaroid":
        rgb[gy-round(s*.14):gy]=ramp[gy-round(s*.14):gy]
        for side in (x,gx):
            cv2.line(rgb,(side,y),(side,gy),color(item.color),max(1,round(s*.071)),AA)
        cv2.line(rgb,(x,y),(gx,y),color(item.color),max(1,round(s*.071)),AA)
    if style=="brackets":
        for u,sign in ((x-2,1),(gx+2,-1)):
            for v,step in ((y-2,1),(gy+2,-1)):
                pts=np.asarray([(u+sign*d,v),(u,v),(u,v+step)],np.int32)
                cv2.polylines(rgb,[pts],False,color(item.color),max(1,frame),AA)
                cv2.polylines(mask,[pts],False,255,max(1,frame),AA)
    pixels=_times(rgb,mask)
    if item.glow:
        blur=cv2.GaussianBlur(mask,(0,0),max(1,s*.016))
        halo=cv2.convertScaleAbs(cv2.subtract(blur,mask),alpha=item.glow*1.7)
        pixels=cv2.add(pixels,_times(ramp,halo))
        mask=cv2.max(mask,halo)
    return pixels,mask


def _text_value(item,track,aa,t):
    if item.style == "bpm":
        return reading(aa, t).label()
    return {"custom":item.text,"title":track.title,"artist":track.artist,"time":clock(t),
            "artist_title":track.title+"   /   "+track.artist}[item.style]


@lru_cache(maxsize=32)
def _type(size,value,face,align,one,two,tracking,stroke,glow,custom=""):
    w,h=size
    value=unicodedata.normalize("NFC"," ".join(value.split())[:360])
    if not value:
        return np.zeros((h,w,3),np.uint8),np.zeros((h,w),np.uint8)
    family,weight=_face(value,True,face)
    if face=="mono" and value.isascii():
        family,weight="IBMPlexMono",None
    custom=custom or os.environ.get("KRYSTALLIZED_FONT")
    letters=_clusters(value)
    px=min(750,max(5,round(h*.92)))
    for _ in range(4):
        font=_font(family,px,weight,custom)
        gap=tracking*px*.32
        bbox=_measure(font,letters,gap)
        iw,ih=max(1,bbox[2]-bbox[0]),max(1,bbox[3]-bbox[1])
        fit=min(w*.966/iw,h*.84/ih)
        if fit>=1 or px<=5:
            break
        px=max(5,int(px*fit))
    border=round(stroke*px*.06)
    margin=border+1
    line=((family,px,weight,custom),tuple(letters),gap,bbox)
    start={"left":margin,"right":w-iw-margin,"center":(w-iw)//2}[align]
    place=(start-margin,(h-ih)//2-margin)
    def write(pen):
        mask=Image.new("L",size)
        mask.paste(_mask(line,len(letters),margin,pen),place)
        return np.asarray(mask)
    mask=write(0)
    outline=write(border) if border else mask
    pixels=_times(_ramp(size,one,two),mask)
    if glow:
        blurred=cv2.GaussianBlur(mask,(0,0),max(.8,px*.077))
        light=cv2.convertScaleAbs(blurred,alpha=1.48*glow)
        pixels=cv2.add(pixels,_times(_ramp(size,one,two),light))
        outline=cv2.max(outline,light)
    return pixels,outline


def _graphic(size,item,fraction,t,duration):
    w,h=size
    style=item.style
    a,b=w//2,h//2
    s=min(w,h)
    pen=max(1,round(s*item.thickness*(.19 if item.kind=="progress" and style!="ring" else .082)))
    gap=min(s//3,max(pen,round(s*.055)))
    x1,y1=w-gap-1,h-gap-1
    mask=np.zeros((h,w),np.uint8)
    radius=round(max(0,s-2*gap)*.46*item.smooth)
    if item.kind=="shape":
        if style in ("disc","ring"):
            cv2.ellipse(mask,(a,b),(max(1,a-gap),max(1,b-gap)),0,0,360,255,
                        -1 if style=="disc" else pen,AA)
        elif style in ("rect","frame"):
            img=Image.fromarray(mask)
            ImageDraw.Draw(img).rounded_rectangle((gap,gap,x1,y1),radius,
                    255 if style=="rect" else None,outline=255,width=pen)
            mask=np.array(img)
        elif style=="lines":
            for x in np.linspace(0,w+h,item.count):
                cv2.line(mask,(round(x),0),(round(x)-h,h),255,pen,AA)
        else:
            n=item.count
            ang=np.arange(n)*math.tau/n-math.pi/2
            outer=np.array([a-gap,b-gap])
            def points(theta,scale=1):
                return np.rint(np.stack([np.cos(theta),np.sin(theta)],axis=1)*outer*scale+(a,b)).astype(np.int32)
            if style=="ticks":
                for j,(u,v) in enumerate(zip(points(ang),points(ang,.87))):
                    cv2.line(mask,tuple(u),tuple(v),255 if j%5==0 else 134,
                             max(1,round(s*.014*item.thickness)),AA)
            else:
                pts=points(ang)
                if style=="star":
                    pts=np.stack([pts,points(ang+math.pi/n,.18+.66*item.smooth)],axis=1).reshape(-1,2)
                cv2.fillPoly(mask,[pts],255,AA)
    elif style=="ring":
        axes=(max(1,a-gap),max(1,b-gap))
        cv2.ellipse(mask,(a,b),axes,-90,0,360,58,pen,AA)
        cv2.ellipse(mask,(a,b),axes,-90,0,fraction*360,255,pen,AA)
    else:
        left,right=gap,x1
        if style=="clock":
            for direction,second in [(0,t),(1,duration)]:
                txt=clock(second)
                font=_font("IBMPlexMono",max(5,round(h*.54)),None)
                l,top,r,bot=font.getbbox(txt)
                image=Image.fromarray(mask)
                ImageDraw.Draw(image).text((w-r if direction else 0,b-(bot+top)/2),txt,255,font=font)
                mask=np.array(image)
                left=min(w//2,r+gap*2)
                right=max(left,w-left)
        x=round(left+(right-left)*fraction)
        if style in ("segments","beads","ruler"):
            step=(right-left)/max(item.count,1)
            for j in range(item.count):
                xx=round(left+step*(j+.5))
                value=253 if xx<=x else 67
                if style=="beads":
                    cv2.circle(mask,(xx,b),max(1,round(min(step*.38,pen*1.2))),value,-1,AA)
                else:
                    d=round(h*(.39 if style=="segments" or j%5==0 else .20))
                    thickness=max(1,int(step*(.35+.56*item.thickness))) if style=="segments" else max(1,pen//2)
                    cv2.line(mask,(xx,b-d),(xx,b+d),value,thickness,AA)
        else:
            cv2.line(mask,(left,b),(right,b),69,pen,AA)
            cv2.line(mask,(left,b),(x,b),255,pen,AA)
            cv2.circle(mask,(x,b),min(max(1,int(h*.39)),round(pen*(1.35+item.smooth))),255,-1,AA)
    rgb=_haze(_times(_ramp(size,item.color,item.color2),mask),item.glow)
    return rgb,cv2.max(mask,np.max(rgb,axis=2))


def _blend(dst,src,alpha,blend,opacity):
    if blend=="screen":
        out=cv2.bitwise_not(cv2.multiply(cv2.bitwise_not(dst),cv2.bitwise_not(src),scale=1/255))
    elif blend=="add":
        out=cv2.add(dst,src)
    elif blend=="lighten":
        out=cv2.max(dst,src)
    else:
        alpha=alpha if alpha is not None else src.max(axis=2)
        base=_times(dst,cv2.bitwise_not(alpha))
        if blend=="multiply":
            out=cv2.add(base,cv2.multiply(dst,src,scale=1/255))
        elif blend=="difference":
            out=cv2.add(base,cv2.absdiff(_times(dst,alpha),src))
        else:
            out=cv2.add(base,src)
    if opacity>=.9999:
        dst[:]=out
    else:
        cv2.addWeighted(dst,1-opacity,out,opacity,0,dst=dst)


class Compositor:
    def __init__(self,analysis,track,size,duration):
        self.aa,self.track,self.size,self.duration=analysis,track,size,duration
        self.inst=Instruments(analysis)
        self.field=FieldArt()
        self.video=VideoFrames(size)
        self.lens=Lens()
        self.travel=np.cumsum(.4*analysis.rms+.9*analysis.pulse,dtype=np.float64)/analysis.fps
        self.cache={}
        self.fx=None

    def tile(self,e,size,i,t,bass,pulse,cover,under):
        w,h=size
        if e.kind in ("spectrum","wave"):
            return self.inst.draw(e,size,i,t,bass,pulse),None
        if e.kind in ("particles","light","background"):
            art=read_picture(e.image) if e.style=="image" and e.image else cover
            if e.kind == "background" and e.style == "video" and e.image:
                art = self.video.frame(e.image, t)
            pixels=self.field.draw(e,size,t,t*.34+float(self.travel[i]),bass,pulse,art)
            if e.kind == "background" and self.fx:
                pixels = grade_array(pixels, self.fx.background_grade)
            mask=np.full((h,w),255,np.uint8) if e.kind=="background" else None
            return pixels,mask
        if e.kind in ("cover","image"):
            source=read_picture(e.image) if e.kind=="image" and e.image else cover
            grade = self.fx.cover_grade if self.fx and e.kind == "cover" else None
            key=(e.uid,id(source),size,e.style,e.thickness,e.smooth,e.color,e.color2,
                 round(e.glow,2),grade_key(grade),tuple(framing(e).values()))
            entry=self.cache.get(e.uid)
            if entry is None or entry[0]!=key:
                if len(self.cache)>=12:
                    self.cache.pop(next(iter(self.cache)))
                self.cache[e.uid]=key,_stamp(size,source,e,grade),source
            return self.cache[e.uid][1]
        if e.kind=="text":
            style = e.font, e.align, e.color, e.color2, e.smooth, e.thickness, round(e.glow, 2)
            if e.style == "bpm":
                tempo = reading(self.aa, t)
                current = _type(size, tempo.label(), *style)
                if tempo.progress < 1:
                    previous = _type(size, tempo.label(previous=True), *style)
                    tile = flip(np.dstack(previous), np.dstack(current), tempo.progress)
                    return tile[:, :, :3], tile[:, :, 3]
                return current
            custom = ""
            if self.fx and e.style in ("title", "artist"):
                custom = self.fx.title_font if e.style == "title" else self.fx.artist_font
            return _type(size, _text_value(e, self.track, self.aa, t), *style, custom)
        if e.kind=="lens":
            lens=cv2.resize(under,(w,h))
            fx=Effects(theme="eclipse",
                 dispersion=e.thickness,bloom=e.glow,depth=e.smooth,impact=min(e.gain,1.))
            wave=self.aa.wave[i]*e.gain
            bands=self.aa.spectrum[i]*e.gain
            self.lens.draw(lens,(0,0,w,h),t,wave,bands,min(1.,bass*e.gain),pulse,fx)
            if e.style=="echo":
                self.lens.draw(lens,(w//4,h//4,w*3//4,h*3//4),-t,wave,bands,bass,pulse,fx)
            y,x=np.ogrid[-1:1:complex(h),-1:1:complex(w)]
            radius=np.hypot(x,y).astype(np.float32)
            if e.style=="solar":
                ring=np.exp(-((radius-.67)/.087)**2)*(.55+.35*np.cos(np.arctan2(y,x)*43+t*3))
                cv2.add(lens,_gray(np.uint8(214*ring)),dst=lens)
            ramp=_ramp(size,e.color,e.color2)
            tinted=cv2.multiply(lens,ramp,scale=1/255)
            modulation={"chrome":.26,"glass":.75,"aura":.98,"solar":.96,"echo":.66}[e.style]
            lens=cv2.addWeighted(lens,1-modulation,tinted,modulation,0)
            if e.style=="aura":
                lens=_haze(lens,e.glow*1.4)
            if e.style=="glass":
                cv2.ellipse(lens,(w//2,h//2),(round(w*.23),round(h*.23)),0,200,315,
                            color(e.color),max(1,h//100),AA)
            mask=np.uint8(np.clip((1-radius)*6.,0,1)*255)
            return _times(lens,mask),mask
        return _graphic(size,e,t/self.duration,t,self.duration)

    def render(self,items,t,i,bass,pulse,cover,fx=None):
        W,H=self.size
        self.fx = fx
        canvas=np.zeros((H,W,3),np.uint8)
        layers=(modulate(item.pose(t/self.duration),self.aa,i,t,pulse,fx) for item in items if item.visible)
        self.paint(canvas,layers,t,i,bass,pulse,cover)
        return Image.fromarray(canvas)

    def paint(self,canvas,layers,t,i,bass,pulse,cover):
        """Draw evaluated components directly onto an existing RGB frame."""
        W,H=self.size
        for e in layers:
            if e.opacity<=0:
                continue
            l,top,r,b=e.box(self.size)
            dw,dh=r-l,b-top
            # Work in bounded tiles. Giant zooms do not allocate a canvas
            # several times larger than the decoded output.
            shrink=min(1.,2520/max(dw,dh),math.sqrt(2350000/(dw*dh)))
            w,h=max(8,round(dw*shrink)),max(8,round(dh*shrink))
            rad=math.radians(e.angle)
            wc,hc=abs(math.cos(rad)),abs(math.sin(rad))
            dx,dy=round((dw*wc+dh*hc)/2)+1,round((dw*hc+dh*wc)/2)+1
            cx,cy=(l+r)/2,(top+b)/2
            L,T=max(0,int(cx-dx)),max(0,int(cy-dy))
            R,B=min(W,math.ceil(cx+dx)),min(H,math.ceil(cy+dy))
            if R<=L or B<=T:
                continue
            dst=canvas[T:B,L:R]
            pixels,alpha=self.tile(e,(w,h),i,t,bass,pulse,cover,dst)
            if not e.angle and w==dw and h==dh:
                R,B=min(r,W),min(b,H)
                L,T=max(0,l),max(0,top)
                area=np.s_[T-top:B-top,L-l:R-l]
                src=pixels[area]
                mask=None if alpha is None else alpha[area]
                dst=canvas[T:B,L:R]
                if e.kind=="background" and e.opacity==1 and e.blend=="normal":
                    dst[:]=src
                    continue
            else:
                m=cv2.getRotationMatrix2D((0,0),-e.angle,1.)
                m[:,0]*=dw/w
                m[:,1]*=dh/h
                m[:,2]=[cx-L,cy-T]-m[:,:2]@np.array([w/2,h/2])
                src=cv2.warpAffine(pixels,m,(R-L,B-T))
                mask=None if alpha is None else cv2.warpAffine(alpha,m,(R-L,B-T))
            _blend(dst,src,mask,e.blend,e.opacity)

    def thumbnail(self,e):
        if not hasattr(self,"_thumb"):
            # Use the same song for all cards. Quiet imports and direct-open
            # projects still have meaningful previews without reading the song.
            audio = _demo_features()
            self._thumb=Compositor(audio,replace(self.track,title="ToiletCard",
                                       artist="Mameyudoufu"),self.size,audio.duration)
        w,h=self.size
        ratio=(e.width*1280)/(e.height*720)
        width,height=min(.93,.91*h/w*ratio),min(.91,.93*w/h/ratio)
        if e.kind in ("particles","light","background"):
            width=height=1.
        tile=replace(e,x=.5,y=.5,scale=1.,width=width,height=height,keys=[],angle=0.,visible=True)
        try:
            return self._thumb.render([tile],6.05,363,.82,.80,theme_art("voltage"))
        finally:
            # A single preview frame must not keep the original video locked.
            self._thumb.video.close()


def _demo_features():
    from .demo import demo_features
    return demo_features()[0]
