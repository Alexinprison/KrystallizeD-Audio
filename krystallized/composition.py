"""Portable independent layers. Space is normalised to the canvas, time to the song."""
from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from uuid import uuid4

from PIL import Image

from .background import VIDEO_EXTENSIONS, validate_framing, video_duration

KINDS = {"spectrum":"频谱","wave":"波形","lens":"液态光环","cover":"曲目封面",
         "text":"文字","image":"图片与标志","progress":"播放进度","shape":"几何图形",
         "particles":"粒子","light":"光效","background":"背景"}
STYLES = {
    "spectrum":dict(bars="细柱",blocks="能量柱",mountains="山峦",dots="点阵",radial="环形",mirror="镜像"),
    "wave":dict(electric="电光",twin="双线",ribbon="丝带",orbit="环波"),
    "lens":dict(chrome="水银",glass="琉璃",aura="极光",solar="日冕",echo="双重折射"),
    "cover":dict(square="方形",disc="圆形",vinyl="黑胶",polaroid="拍立得",octagon="切角",diamond="菱形",brackets="取景框"),
    "text":dict(title="曲名",artist="艺术家",custom="自定义文字",time="时间码",bpm="速度 BPM",artist_title="曲名与艺术家"),
    "image":dict(fit="原图等比",fill="铺满裁切",stretch="拉伸",disc="圆形裁切",diamond="菱形裁切",octagon="切角裁切"),
    "progress":dict(line="细线",ruler="标尺",segments="分段",ring="圆环",beads="珠点",clock="时间轴"),
    "shape":dict(rect="矩形",disc="圆形",frame="线框",ring="圆环",polygon="多边形",ticks="刻度环",lines="平行线",star="星芒"),
    "particles":dict(stars="星尘",warp="穿梭",snow="飘雪",embers="火花",bokeh="散景",rain="流星雨"),
    "light":dict(halo="柔光",streak="镜头光斑",rays="射线",beam="聚光灯",curtain="光幕",sweep="扫光"),
    "background":dict(aurora="极光",silk="流体",cosmos="星云",rays="放射",album="专辑虚化",image="自选图片",video="自选视频",gradient="渐变",solid="纯色",
                      horizon="地平线",contours="等高线",dunes="山峦",tide="水纹",prism="折光",eclipse="日冕"),
}
BLENDS = dict(normal="正常",screen="滤色",add="线性减淡",multiply="正片叠底",lighten="变亮",difference="差值")
FACES = dict(modern="现代",classic="衬线",prism="未来",voltage="机械",cinema="电影",script="手写",mono="等宽")
ALIGNS = dict(left="左对齐",center="居中",right="右对齐")
DRIVERS = dict(none="无", drums="独立鼓组", kick="重拍", downbeat="下拍", onset="起音",
               level="响度曲线", bass="低频", mid="中频", high="高频", energy="整体响度", clock="匀速循环")
TARGETS = dict(scale="缩放",opacity="不透明度",angle="旋转",x="水平位置",y="垂直位置",glow="辉光",gain="增益",width="宽度",height="高度")
POSE = ("x","y","scale","angle","opacity","width","height")
RANGES = {"x":(0,1),"y":(0,1),"width":(.01,2),"height":(.01,2),"angle":(-360,360),
          "scale":(.1,3),"opacity":(0,1),"thickness":(0,1),"smooth":(0,1),"glow":(0,1),
          "count":(8,180),"gain":(0,3),"amount":(-1,1)}
MAX_LAYERS = 96

# Native roles select an instrument from the original, interactive theme.
# A layer may carry the role only while it belongs to that instrument family.
NATIVE_KINDS = {
    "background": ("background",), "glow": ("light",), "grid": ("shape",),
    "particles": ("particles",), "wave": ("wave", "lens"), "cover": ("cover",),
    "spectrum": ("spectrum",), "title": ("text",), "artist": ("text",),
    "progress": ("progress",),
}


def new_id():
    return uuid4().hex[:16]


@dataclass
class Keyframe:
    at: float
    x: float
    y: float
    scale: float
    angle: float
    opacity: float
    width: float
    height: float


@dataclass
class Element:
    kind: str
    style: str = ""
    name: str = ""
    uid: str = field(default_factory=new_id)
    visible: bool = True
    locked: bool = False
    x: float = .5
    y: float = .5
    width: float = .54
    height: float = .26
    scale: float = 1.
    angle: float = 0.
    opacity: float = 1.
    blend: str = "screen"
    color: str = "#52F5EF"
    color2: str = "#9873FF"
    text: str = "YOUR SOUND"
    image: str = ""
    media_fit: str = "fill"
    media_x: float = .5
    media_y: float = .5
    media_zoom: float = 1.
    font: str = "modern"
    align: str = "center"
    count: int = 64
    thickness: float = .45
    smooth: float = .32
    glow: float = .52
    gain: float = 1.
    driver: str = "none"
    target: str = "scale"
    amount: float = .15
    keys: list[Keyframe] = field(default_factory=list)
    native: str = ""

    def __post_init__(self):
        if not self.style:
            self.style = next(iter(STYLES[self.kind]))
        if not self.name:
            self.name = KINDS[self.kind]

    def box(self, size):
        w,h = size
        if self.native:
            # Preserve the rounding order of Layout.bounds at every resolution.
            # e.g. 109 / 720 * 720 reconstructs as 108.99999999999999,
            # enough to move a 1080p waveform edge by one full pixel.
            ww = max(2,round(round(self.width*1280,10)*self.scale*w/1280))
            hh = max(2,round(round(self.height*720,10)*self.scale*h/720))
        else:
            ww,hh = max(2,round(self.width*w*self.scale)),max(2,round(self.height*h*self.scale))
        x,y = round(self.x*w-ww/2),round(self.y*h-hh/2)
        return x,y,x+ww,y+hh

    def pose(self, at):
        if not self.keys:
            return self
        a,b = self.keys[0],self.keys[-1]
        for key in self.keys:
            if key.at >= at:
                b = key
                break
            a = key
        t = max(0.,min(1.,(at-a.at)/(b.at-a.at))) if b.at>a.at else 0.
        t *= t*(3.-2*t)
        return replace(self,**{k:getattr(a,k)+(getattr(b,k)-getattr(a,k))*t for k in POSE})

    def record(self, at, values, tolerance=1e-6):
        self.keys = [key for key in self.keys if abs(key.at-at)>tolerance]
        self.keys.append(Keyframe(at, **{k:getattr(values,k) for k in POSE}))
        self.keys.sort(key=lambda k:k.at)

    def contains(self, x, y, size):
        if not self.visible or self.locked:
            return False
        w,h = size
        dx,dy = x-self.x*w, y-self.y*h
        a = math.radians(self.angle)
        u = (dx*math.cos(a)+dy*math.sin(a))*2/(w*self.width*self.scale)
        v = (dy*math.cos(a)-dx*math.sin(a))*2/(h*self.height*self.scale)
        if max(abs(u),abs(v))>1:
            return False
        if self.style in ("radial","orbit","ring","ticks") or self.kind=="lens":
            return .32 <= math.hypot(u,v) <= 1.03
        if self.style in ("vinyl","disc"):
            return math.hypot(u,v)<=1
        if self.style=="frame" and max(abs(u),abs(v))<.86:
            return False
        return True


def _check(value,lo,hi):
    if type(value) not in (float,int) or not lo<=value<=hi:
        raise ValueError("图层参数超出范围。")


def read_element(data, folder=None):
    if not isinstance(data,dict):
        raise ValueError("图层格式错误。")
    try:
        item = Element(**data)
        validate_framing(item)
        for attr, choices in (("kind",KINDS),("style",STYLES[item.kind]),("blend",BLENDS),
                              ("font",FACES),("align",ALIGNS),("target",TARGETS),("driver",DRIVERS)):
            if getattr(item,attr) not in choices:
                raise ValueError("未知组件或样式。")
        if not isinstance(item.native,str) or (item.native and item.kind not in NATIVE_KINDS[item.native]):
            raise ValueError("主题图层与组件类型不匹配。")
        for name,(lo,hi) in RANGES.items():
            _check(getattr(item,name),lo,hi)
        if type(item.count) != int or type(item.visible)!=bool or type(item.locked)!=bool:
            raise ValueError("图层控制项无效。")
        if not re.fullmatch(r"[0-9A-Za-z_-]{1,64}",item.uid):
            raise ValueError("图层标识无效。")
        for color in (item.color,item.color2):
            if not re.fullmatch(r"#[a-fA-F0-9]{6}",color):
                raise ValueError("颜色值无效。")
        for v,limit in ((item.image,4096),(item.name,128),(item.text,2048)):
            if not isinstance(v,str) or len(v)>limit:
                raise ValueError("文本过长。")
        if not isinstance(item.keys,list) or len(item.keys)>4096:
            raise ValueError("关键帧列表无效。")
        item.keys = [Keyframe(**k) for k in item.keys]
        prev = -1.
        for frame in item.keys:
            _check(frame.at,0,1)
            if frame.at<=prev:
                raise ValueError("关键帧时间需要递增。")
            prev=frame.at
            for k in POSE:
                _check(getattr(frame,k),*RANGES[k])
    except (TypeError,KeyError,AttributeError) as exc:
        raise ValueError("组件参数格式错误。") from exc
    if item.image:
        path = Path(item.image).expanduser()
        if folder and not path.is_absolute():
            path = Path(folder)/path
        if folder:
            try:
                if item.kind == "background" and (item.style == "video" or (
                        item.style != "image" and path.suffix.lower() in VIDEO_EXTENSIONS)):
                    video_duration(path)
                else:
                    with Image.open(path) as pic:
                        pic.verify()
            except (OSError,ValueError,Image.DecompressionBombError) as exc:
                raise ValueError(f"找不到图层「{item.name}」使用的素材或格式无效。请检查 {path}") from exc
            item.image=str(path.resolve())
    return item


def relative_image(data, folder):
    if data["image"]:
        # Windows may return an 8.3 TEMP alias even though the image path
        # has already been expanded. Compare both paths in the same form.
        base = Path(folder).resolve()
        image = (base / Path(data["image"]).expanduser()).resolve()
        try:
            data["image"] = Path(os.path.relpath(image, base)).as_posix()
        except ValueError:
            data["image"] = str(image)  # A different Windows drive.
    return data
