"""Individual preset recipes. No element relies on the presence of another one."""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict,replace
from pathlib import Path

from .background import MEDIA, framing
from .composition import Element, KINDS, STYLES, POSE, read_element, relative_image, new_id


# Per-family defaults in design pixels on a 1280 x 720 frame.
_DEFAULTS = {
    "spectrum":(740,202,dict(driver="kick",target="gain",amount=.14)),
    "wave":(1010,158,dict(glow=.68)),
    "lens":(396,396,dict(driver="bass",amount=.1)),
    "cover":(310,310,dict(blend="normal",thickness=.09,smooth=.18,glow=.22,driver="kick",amount=.045)),
    "text":(790,88,dict(blend="normal",thickness=.13,smooth=0.,glow=.24)),
    "image":(360,280,dict(blend="normal",thickness=0.,smooth=0.,glow=.15)),
    "progress":(768,48,dict(thickness=.35,glow=.4, count=80)),
    "shape":(320,320,dict(smooth=.12,glow=.28,thickness=.09,count=12)),
    "particles":(1280,720,dict(count=125,thickness=.35,smooth=.31,glow=.45)),
    "light":(1060,640,dict(thickness=.39,glow=.63,driver="kick",target="glow",amount=.33)),
    "background":(1280,720,dict(thickness=.42,smooth=.17,glow=.57,gain=.75,blend="normal")),
}
_C = {
    "ice":("#65F8FF","#608CFF"),"plum":("#9172FF","#FF7FCB"),
    "pearl":("#FFFFFF","#CCEAFF"),"sky":("#8AFBFF","#BF86FF"),
    "amber":("#FFEDAC","#FF7B38"),"rose":("#FC5779","#FFC491"),
    "lagoon":("#20FFE5","#057CBE"),"orchid":("#FF5CED","#6846FF"),
    "mint":("#B4FFCC","#34DFD8"),"gold":("#FFFBDF","#EDBE6F"),
    "ash":("#A0A4B9","#EFF5FF"),"fire":("#FF582C","#FFCA40"),
}
# Each record is a look, including its colour treatment and dynamics.
_LOOKS = {
"spectrum":[
    ("星轨","radial","sky",dict(count=112,thickness=.52)),
    ("霓虹山脉","mountains","lagoon",dict(count=52,smooth=.63,glow=.36)),
    ("钛白音柱","blocks","ice",dict(count=18,thickness=.72,glow=.67)),
    ("黄昏电台","bars","rose",dict(count=93,smooth=.19)),
    ("紫晶点阵","dots","plum",dict(count=72,thickness=.60)),
    ("水面倒影","mirror","mint",dict(count=83,glow=.58)),
    ("恒星风暴","radial","fire",dict(count=168,glow=.84,thickness=.31,driver="bass",target="scale")),
    ("黄金刻度","bars","gold",dict(count=158,glow=.18,smooth=.52,thickness=.27)),
    ("粉雾层叠","mountains","plum",dict(count=31,glow=.69,smooth=.83)),
    ("余烬矩阵","dots","amber",dict(count=38,smooth=.16,glow=.69)),
    ("深海脉动","mirror","ice",dict(count=152,thickness=.23,smooth=.18)),
    ("薄荷灯带","blocks","mint",dict(count=34,glow=.41,thickness=.86))],
"wave":[
    ("潮汐丝带","ribbon","sky",dict(smooth=.63)),
    ("裂空电弧","electric","ice",dict(smooth=.23,glow=.86)),
    ("双生引力","twin","orchid",dict(count=82)),
    ("等离子体","orbit","mint",dict(thickness=.49,glow=.86)),
    ("烈焰心跳","electric","fire",dict(count=124,thickness=.71,smooth=.12)),
    ("金色回声","orbit","gold",dict(smooth=.71,thickness=.2,glow=.25)),
    ("红茶绸缎","ribbon","rose",dict(count=96,thickness=.66,glow=.32)),
    ("白噪音","twin","pearl",dict(count=154,thickness=.2,smooth=.18,glow=.26))],
"lens":[
    ("液态白银","chrome","pearl",dict(glow=.38)),("琉璃冰川","glass","ice",dict(thickness=.24)),
    ("流动霓虹","aura","orchid",dict(glow=.76)),("熔金日冕","solar","fire",dict(thickness=.61)),
    ("双星引力","echo","sky",dict(gain=1.18)),("珍珠珊瑚","glass","rose",dict(thickness=.62,glow=.37)),
    ("极地翡翠","aura","mint",dict(thickness=.24,smooth=.77)),("落日双环","echo","gold",dict(gain=.68))],
"cover":[
    ("留声圆片","disc","pearl",dict()),("铂金唱盘","vinyl","gold",dict(driver="clock",target="angle",amount=.45)),
    ("光学取景器","brackets","mint",dict(thickness=.34)),("鎏金方框","square","gold",dict(smooth=0.,thickness=.30)),
    ("即时胶片","polaroid","pearl",dict()),("晶体切面","diamond","sky",dict(thickness=.36,glow=.68)),
    ("机械舷窗","octagon","ice",dict(thickness=.42)),("无边画册","square","ash",dict(thickness=0.,glow=0.,smooth=.46))],
"text":[
    ("星际标题","title","pearl",dict(font="prism",smooth=.035)),("演出者","artist","ice",dict(font="modern",smooth=.52)),
    ("电影片名","title","gold",dict(font="cinema",glow=.45)),("私人签名","custom","pearl",dict(font="script",text="Your Sound")),
    ("时间码","time","mint",dict(font="mono")),("节拍读数","bpm","amber",dict(font="mono",smooth=.35)),
    ("曲目信息","artist_title","pearl",dict(font="classic",thickness=.07)),
    ("章节编号","custom","sky",dict(font="voltage",text="CHAPTER 01",smooth=.32)),
    ("细字署名","artist","gold",dict(font="cinema",smooth=.18)),
    ("双色大字","title","orchid",dict(font="modern",glow=.59,thickness=.36,driver="kick",amount=.06)),
    ("中文题记","custom","gold",dict(font="classic",text="星 海 未 眠",smooth=.12)),
    ("极简字幕","custom","ash",dict(font="modern",text="音乐现场",glow=0.,thickness=0.))],
"image":[
    ("透明标志","fit","pearl",dict(glow=0.)),("宽幅照片","fill","ash",dict(smooth=.1)),
    ("荧光头像","disc","sky",dict(thickness=.33,glow=.65)),("微光邮票","octagon","gold",dict(thickness=.47)),
    ("自由拉伸","stretch","ash",dict(glow=0.)),("蓝钻徽标","diamond","ice",dict(thickness=.31,glow=.54)),
    ("柔角卡片","fill","rose",dict(smooth=.55,thickness=.21,glow=.29)),
    ("呼吸水印","fit","mint",dict(glow=.32,driver="energy",target="opacity",amount=.55,opacity=.35))],
"progress":[
    ("游标时间轴","clock","pearl",dict()),("刻度尺","ruler","ice",dict(count=106)),
    ("星环倒计时","ring","sky",dict(thickness=.24)),("胶片进度","segments","gold",dict(count=40)),
    ("极简长线","line","ash",dict(thickness=.13,glow=.15)),("珍珠项链","beads","rose",dict(count=56)),
    ("冷光脉冲","segments","lagoon",dict(count=156,glow=.64)),("光子轨道","ring","amber",dict(thickness=.56,glow=.76))],
"shape":[
    ("毛玻璃底板","rect","ash",dict(blend="normal",color="#111B31",color2="#080C1A",opacity=.78,glow=0.,smooth=.26)),
    ("渐变光盘","disc","orchid",dict()),("取景框","frame","ice",dict()),
    ("圆形细线","ring","pearl",dict(thickness=.05)),("切面宝石","polygon","mint",dict(count=8)),
    ("轨道刻度","ticks","gold",dict(count=100,driver="clock",target="angle",amount=.6)),
    ("斜纹光栅","lines","ash",dict(count=32,thickness=.27)),
    ("星芒","star","amber",dict(count=12,glow=.73)),
    ("霓虹边线","frame","plum",dict(thickness=.24,smooth=.65,glow=.66)),
    ("日食","disc","gold",dict(color="#0A1122",color2="#160B24",blend="normal"))],
"particles":[
    ("浮光星尘","stars","pearl",dict(count=152)),("超越光速","warp","sky",dict(count=144,gain=1.34)),
    ("北境飘雪","snow","ice",dict(count=90)),("飞散火星","embers","fire",dict(count=135,glow=.74)),
    ("梦幻散景","bokeh","plum",dict(count=55,thickness=.77,smooth=.67)),
    ("流星雨","rain","ice",dict(count=88,gain=1.31)),("金粉","stars","amber",dict(count=180,thickness=.26)),
    ("萤火森林","bokeh","mint",dict(count=92,thickness=.21,smooth=.42))],
"light":[
    ("深海柔光","halo","ice",dict()),("水平炫光","streak","sky",dict(thickness=.24,glow=.76)),
    ("金色放射","rays","amber",dict(thickness=.47)),("舞台光束","beam","plum",dict()),
    ("极地光幕","curtain","lagoon",dict(gain=.76)),("激光扫描","sweep","mint",dict(thickness=.18)),
    ("夕阳余光","halo","rose",dict(glow=.42,smooth=.67)),("红色警戒","streak","fire",dict(gain=1.48))],
"background":[
    ("极光之夜","aurora","lagoon",dict()),("绛紫流体","silk","plum",dict()),
    ("深空星云","cosmos","sky",dict()),("冷光隧道","rays","ice",dict()),
    ("唱片投影","album","sky",dict(smooth=.32)),("自选壁纸","image","pearl",dict(smooth=0.,glow=0.,thickness=1.,gain=0.)),
    ("暮色渐变","gradient","plum",dict(color="#100D26",color2="#64245D")),
    ("纯黑画布","solid","ash",dict(color="#000000",glow=0.,thickness=1.)),
    ("日落余晖","silk","rose",dict(smooth=.23,gain=.54)),("熔金之夜","cosmos","amber",dict()),
    ("冰川之心","gradient","ice",dict(color="#042738",color2="#0D0C22")),
    ("碧海极光","aurora","mint",dict(gain=.7,thickness=.37)),
    ("自选视频","video","pearl",dict(smooth=0.,glow=0.,thickness=1.,gain=0.)),
    ("霓虹公路","horizon","orchid",dict(color="#FF6481",color2="#8343FF",thickness=.68,smooth=.02)),
    ("蓝调时速","horizon","ice",dict(gain=1.48,smooth=.09,glow=.78)),
    ("翡翠山脉","dunes","lagoon",dict(gain=.56,smooth=.1,thickness=.68)),
    ("晚霞山谷","dunes","rose",dict(color="#FFCD87",color2="#A950B4",smooth=.04,thickness=.86)),
    ("海图","contours","mint",dict(color="#2EE2D4",color2="#2467D3",smooth=.04)),
    ("流金地貌","contours","gold",dict(color2="#D94A33",glow=.8,thickness=.49,gain=.46)),
    ("浅海波光","tide","ice",dict(color2="#1769AE",thickness=.56,glow=.75,smooth=.08)),
    ("紫水晶","tide","plum",dict(smooth=.28,gain=.93,glow=.68)),
    ("碎冰","prism","sky",dict(color2="#3552D0",thickness=.69,smooth=.04)),
    ("黑曜石","prism","ash",dict(color="#FA8B5E",color2="#434268",gain=.34,thickness=.55)),
    ("日环食","eclipse","fire",dict(color="#FFF6C3",color2="#EE532C",thickness=.84,smooth=.03)),
    ("引力蓝移","eclipse","ice",dict(color2="#6848E7",glow=.94,thickness=.73,gain=1.13))],
}


def recipes(kind):
    out=[]
    for name,style,palette,values in _LOOKS[kind]:
        w,h,opts = _DEFAULTS[kind]
        if style in ("radial","orbit","ticks","ring"):
            w=h=470
        if style in ("disc","diamond","octagon","star","polygon"):
            w=h=min(w,h)
        if kind=="text" and style in ("artist","time","bpm"):
            h=42
        c1,c2=_C[palette]
        opts = dict(color=c1,color2=c2,**opts) | values
        out.append(Element(kind,style,name,width=w/1280,height=h/720,**opts))
    return out


def make(kind,style=None,number=None,**kwargs):
    options=recipes(kind)
    src=options[number] if number is not None else next((item for item in options if item.style==style), options[0])
    # Match read_element's canonical path when a file is first selected.
    if kwargs.get("image") and Path(kwargs["image"]).is_absolute():
        kwargs["image"] = str(Path(kwargs["image"]).resolve())
    return replace(src,**kwargs)


def restyle(layer, look, resize=False):
    """Preserve identity, the user's media, transform animation and stacking."""
    if look.kind!=layer.kind:
        raise ValueError("请为同类图层选择预设。")
    keep = {k:getattr(layer,k) for k in ("uid","visible","locked","keys",*POSE)}
    if resize:
        keep.pop("width")
        keep.pop("height")
    if layer.image and not look.image:
        keep["image"]=layer.image
        keep.update(framing(layer))
    if layer.kind=="text" and layer.style==look.style=="custom":
        keep["text"]=layer.text
    if layer.name not in {i.name for i in recipes(layer.kind)}:
        keep["name"]=layer.name
    return replace(look,**keep)


def save_look(folder, layer, name):
    folder=Path(folder)
    folder.mkdir(parents=True,exist_ok=True)
    data=asdict(replace(layer,name=name,visible=True,locked=False,uid=new_id(),keys=[],native=""))
    read_element(data,folder)
    d={"version":1,"component":relative_image(data,folder)}
    path=folder/(data["uid"]+".json")
    with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=folder,delete=False) as f:
        json.dump(d,f,ensure_ascii=False,indent=2,allow_nan=False)
    try:
        os.replace(f.name,path)
    finally:
        Path(f.name).unlink(missing_ok=True)
    return path


def load_look(path):
    path=Path(path)
    if path.stat().st_size>100000:
        raise ValueError("组件文件过大。")
    doc=json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(doc,dict) or doc.get("version")!=1 or "component" not in doc:
        raise ValueError("请选择单个组件预设。")
    return read_element(doc["component"],path.parent)


def put(item, x,y,w,h,**params):
    return replace(item,x=x/1280,y=y/720,width=w/1280,height=h/720,**params)


def first_mix():
    """An editable example, made solely with the public component controls."""
    return [
        make("background","cosmos",locked=True),
        make("light","halo",x=.52,y=.44,opacity=.49),
        make("particles","warp",opacity=.58),
        put(make("wave","ribbon"),640,315,1280,219,opacity=.84),
        put(make("shape","ticks"),640,294,492,492,opacity=.54,color="#88CBFF",color2="#C69AEC"),
        put(make("spectrum","radial"),640,294,458,458,count=120,glow=.32,color="#56E8FF",color2="#C478FF"),
        put(make("cover","disc"),640,294,218,218,glow=.33),
        put(make("text","title"),640,558,934,79),
        put(make("text","artist"),640,617,780,36,color="#CDF4FE",color2="#EFF1FF"),
        put(make("progress","clock"),640,670,940,38),
    ]


def separate(layout):
    """Keep the original theme instruments and their exact design-space bounds.

    Ordinary styles describe the fallback when the user replaces a material.
    A native layer has no additional component modulation until the user
    explicitly assigns a driver. The theme itself already responds to audio.
    """
    theme=layout.fx.theme
    ring=layout.mode=="ring"
    variants={
        "voltage":("blocks","electric","square","voltage","ruler"),
        "eclipse":("dots","chrome","brackets","script","ruler"),
        "legacy":("bars","twin","square","modern","line"),
        "prism":("mountains","electric","brackets","prism","clock"),
        "sugar":("bars","ribbon","polaroid","modern","beads"),
        "noir":("blocks","twin","brackets","voltage","segments"),
    }
    spec,wave,cover,face,line=variants[theme]
    if ring:
        spec,wave,cover="radial","electric","disc"
    backdrop={"cover":"album"}.get(layout.fx.background,layout.fx.background)
    parts=[
        ("background",make("background",backdrop,image=layout.fx.image if backdrop in MEDIA else "",locked=True, **framing(layout.fx))),
        ("glow",make("light","halo",opacity=.53)),
        ("grid",make("shape","lines",opacity=.09,count=66)),
        ("particles",make("particles","stars")),
        ("wave",make("lens" if wave=="chrome" else "wave",wave)),
        ("cover",make("cover",cover)),
        ("spectrum",make("spectrum",spec)),
        ("title",make("text","title",font=face,align=layout.fx.align)),
        ("artist",make("text","artist",font=face if face=="script" else "modern",align=layout.fx.align)),
        ("progress",make("progress",line)),
    ]
    if theme=="legacy":
        # Legacy draws the waveform over the album cover and spectrum.
        parts.insert(6,parts.pop(4))
    from .layout import NAMES
    reference=replace(layout,layers={k:replace(v,scale=1.) for k,v in layout.layers.items()})
    result=[]
    for key,item in parts:
        l,t,r,b=reference.bounds(key,(1280,720))
        src=layout.layers[key]
        result.append(replace(item,native=key,name=NAMES[key],x=src.x,y=src.y,
                              width=(r-l)/1280,height=(b-t)/720,scale=src.scale,
                              visible=src.visible,driver="none",opacity=1.))
    return result
