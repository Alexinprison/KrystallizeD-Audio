"""Rebuild the editable demo examples entirely from standard layers.

Run with the project Python. To render the animated mix, use
python -m krystallized export krystallized/assets/Untitled.mp3 build/Freestyle.mp4 \
    --template examples/Remix.json --drum-track krystallized/assets/drum.mp3 \
    --beat-source auto --drum-offset -1 --bpm 150 --first-beat 0.027 \
    --profile final --audio aac --force
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from krystallized.catalog import first_mix, make, put
from krystallized.layout import save_layout, theme_preset
from krystallized.demo import FIRST_BEAT, BPM


def position(cue):
    """Fit the original 16-count choreography to the demo's phrase changes."""
    beat = 60 / BPM
    anchors = [(0, 0.), (6, FIRST_BEAT + 20*beat), (10, FIRST_BEAT + 36*beat),
               (14, FIRST_BEAT + 64*beat), (16, 28.32)]
    for (a, start), (b, stop) in zip(anchors, anchors[1:]):
        if a <= cue <= b:
            return (start + (stop-start)*(cue-a)/(b-a)) / anchors[-1][1]
    raise ValueError(cue)


def animate(layer, *cues):
    """Each cue carries seconds, centre in 720p design pixels, zoom, alpha and roll."""
    for at, x, y, zoom, alpha, *roll in cues:
        layer.record(position(at), replace(layer, x=x/1280, y=y/720, scale=zoom,
                                     opacity=alpha, angle=roll[0] if roll else 0.))
    return layer


def fade(layer, *cues):
    for at, alpha in cues:
        layer.record(position(at), replace(layer, opacity=alpha))
    return layer


def remix():
    """A rotating star dial opens into a drum-driven stage, then a liquid eclipse."""
    nebula, light, dust, wave, dial, orbit, disc, title, artist, line = first_mix()
    cyan, sapphire = "#53EEFE", "#587BFF"
    ivory, brass, ember = "#FFF4DA", "#FFC977", "#FF612D"
    violet = "#A556FF"
    # Slow parallax and a rotating dial establish the centre.
    nebula = replace(nebula, name="蓝色星云", color="#3789EB", color2="#A457E7",
                     thickness=.41, smooth=.11, gain=1.28)
    solar = make("background", "cosmos", name="日冕星云", locked=True, color=ember,
                 color2="#9A3050", thickness=.45, smooth=.12, gain=1.04)
    fade(solar, (5.84,0), (6.1,.16), (9.7,.18), (10,.94), (13.91,.94), (14.42,0))
    light = put(light, 640,302,960,680, name="鼓组辉光", driver="drums",
                target="glow", amount=.43, color=cyan, color2=sapphire, glow=.46)
    dust = replace(dust, color="#AAEFFF", color2=brass, count=164,
                   thickness=.31, glow=.54, gain=1.25)
    fade(dust, (0,.30),(4,.36),(5.62,.88),(5.84,.05),(6,.58),(6.38,.13),
         (9.5,.16),(10,.82),(10.5,.47),(13.8,.51),(14,.9),(14.56,.22),(15.95,0))
    stars=make("particles","stars",name="静谧星尘",count=138,color=ivory,
               color2=cyan,glow=.62,thickness=.34)
    fade(stars,(5.93,0),(6.11,.67),(9.61,.66),(10.2,0))
    rays = put(make("light","rays"),640,304,1230,880, name="金色衍射",
               driver="drums", target="glow", amount=.37, glow=.62, thickness=.48,
               color=brass, color2=ember, gain=1.24)
    # The same optical assembly changes position at phrase boundaries.
    def assembly(item, alpha, middle, last, spin=0):
        return animate(item,
            (0,640,286,.82,alpha*.63,-25*spin),(.81,640,286,.97,alpha,-20*spin),
            (4,640,286,1,alpha,16*spin),(5.57,640,286,1.13,alpha,40*spin),
            (5.875,640,286,.53,.06,65*spin),(5.94,332,340,.7,0,68*spin),
            (6.06,332,340,1.33,middle,82*spin),(6.42,332,340,1.2,middle,90*spin),
            (9.5,332,340,1.22,middle,128*spin),(9.95,640,392,.84,last*.2,182*spin),
            (10.06,640,392,1.28,last,208*spin),(10.4,640,392,1.09,last,221*spin),
            (13.75,640,392,1.13,last,282*spin),(14.04,640,365,1.41,last,317*spin),
            (14.68,640,365,1.95,0,356*spin))
    assembly(light,.53,.56,.07)
    assembly(rays,.23,.17,.65)
    wave = put(wave,640,286,1370,231,name="双翼丝绸",color=cyan,color2="#C16CFF",
               count=106,glow=.67,gain=1.55,thickness=.5)
    animate(wave,(0,640,286,1,.35),(.67,640,286,1,.87),(4,640,286,1,.87),
            (5.64,640,286,1,.98),(5.85,640,286,.46,0),
            (6,325,340,.53,.16),(9.48,325,340,.53,.17),
            (9.97,640,392,1,.08),(10.08,640,392,1,.64),
            (13.87,640,392,1,.6),(14.33,640,356,1,0))
    dial = put(dial,640,286,495,495,name="轨道刻度",color=ivory,color2=brass,
               driver="none",count=120,thickness=.15,glow=.27)
    assembly(dial,.74,.77,.56,1)
    orbit = put(orbit,640,286,426,426,name="脉冲环谱",color=cyan,color2=violet,
                count=135,thickness=.28,smooth=.37,glow=.47,gain=1.15,
                driver="drums",target="gain",amount=.18)
    assembly(orbit,.91,1.,0,-.5)
    disc = put(disc,640,286,223,223,name="专辑唱片",color=ivory,color2=brass,
               thickness=.16,driver="drums",target="scale",amount=.044)
    assembly(disc,1,1,0)
    # The second drop leaves the dial in place and replaces the cover with a lens.
    lens = put(make("lens","chrome"),640,392,437,437,name="流动星核",
               color=ivory,color2=brass,blend="normal",gain=.96,glow=.26,thickness=.21,
               driver="drums",target="scale",amount=.092)
    animate(lens,(9.83,640,392,.19,0),(10.06,640,392,1.17,1),
            (10.37,640,392,1.,1),(13.85,640,392,1.03,1),
            (14.04,640,365,1.21,.9),(14.39,640,365,.12,0))
    bars = put(make("spectrum","bars"),900,447,587,173,name="冰晶频谱",
               count=101,color=cyan,color2="#FB8CFF",thickness=.38,smooth=.46,
               glow=.39,gain=1.23,driver="drums",target="height",amount=.18)
    animate(bars,(5.92,900,494,.86,0),(6.12,900,447,1.,1),
            (9.55,900,447,1.,1),(9.87,900,504,.7,0))
    # Gold reflection grows vertically at each hit across the second drop.
    reflection = put(make("spectrum","mirror"),640,392,1260,151,
                     name="镜像共振",count=176,thickness=.16,glow=.48,gain=1.07,
                     color=brass,color2=ember,driver="drums",target="height",amount=.31)
    fade(reflection,(9.93,0),(10.08,.89),(13.81,.79),(14.19,0))
    flare = put(make("light","streak"),640,400,1260,258,name="镜头反光",
                driver="none",gain=1.5,glow=.86,thickness=.35,color=ivory,color2=brass)
    animate(flare,(0,640,419,.72,.53),(2.66,640,419,.91,.35),(5.63,640,430,1,.91),
            (5.84,640,286,.54,0),(6.02,332,340,1.28,1),(6.58,332,506,.81,.38),
            (9.52,332,506,.81,.32),(10.04,640,392,1.22,1),(10.53,640,392,1,.21),
            (13.81,640,392,1,.26),(14.05,640,365,1.32,1),(14.54,640,416,1,.35),
            (15.89,640,417,.19,0))
    # Keep the title/artist fields live so the template also works with new music.
    title = put(title,640,550,751,115,font="cinema",smooth=.06,thickness=.055,
                name="曲名",color="#FFFFFE",color2="#FFEBC9",glow=.27)
    artist = put(artist,640,623,692,29,font="modern",smooth=.87,thickness=.05,
                 name="演出者",color=brass,color2=ivory,glow=.16)
    for item, y0, y1, y2, y3, z in ((title,550,222,83,337,1.33),(artist,624,302,153,445,1.2)):
        animate(item,(0,640,y0+20,.84,.12),(.71,640,y0,1,1),(5.51,640,y0,1,1),
                (5.87,640,y0-40,.86,0),(5.95,900,y1+52,.85,0),
                (6.11,900,y1,1.03,1),(9.5,900,y1,1.03,1),
                (9.97,640,y2,.87,1),(13.74,640,y2,.87,1),(14.05,640,y2-32,.7,0),
                (14.14,640,y3,.7,0),(14.51,640,y3,z,1),(15.38,640,y3,z,1),
                (15.97,640,y3,z*1.07,0))
    line=put(line,640,672,1100,29,name="播放时间",thickness=.2,glow=.20,
             color="#D6EFFD",color2=ivory)
    tag=put(make("text","custom"),230,56,280,17,name="片头字标",align="left",
            font="modern",text="FREESTYLE",smooth=1.,glow=0.,thickness=0.,
            color=ivory,color2=brass)
    tempo=put(make("text","bpm"),1050,56,280,18,name="速度",align="right",
              font="mono",smooth=.23,glow=0.,color=ivory,color2=brass)
    for item in (line,tag,tempo):
        fade(item,(0,0),(.63,.90),(13.85,.90),(14.41,0))
    fade(nebula,(0,.62),(.9,1),(5.6,1),(5.85,.23),(6.,1),(15.1,1),(16.,0))
    return [nebula, solar, rays, light, dust, stars, wave, reflection, dial, orbit, disc,
            lens, bars, flare, title, artist, tag, tempo, line]


def main():
    for stem, elements in (("free", first_mix()), ("Remix", remix())):
        layout=theme_preset("prism")
        layout.composition=elements
        for index, item in enumerate(elements):
            item.uid=f"{stem}{index:02}"
        path=ROOT/"examples"/f"{stem}.json"
        save_layout(layout,path)
        print(f"{path.name}   {len(elements)} layers, {sum(len(e.keys) for e in elements)} keyframes")


if __name__=="__main__":
    main()
