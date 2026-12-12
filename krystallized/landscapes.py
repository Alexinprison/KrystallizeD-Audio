"""Editable scene arrangements built from the same controls as the layer library."""
from __future__ import annotations

from .catalog import make, put
from .layout import theme_preset

LANDSCAPES = {"drive": "霓虹飞驰", "valley": "雾谷来信", "orbit": "蓝色星冕"}


def _text(style, x, y, width, height, color, *, align="left", face="modern", spacing=.1):
    return put(make("text", style), x, y, width, height, font=face, align=align,
               color=color, color2=color, glow=.12, smooth=spacing, thickness=.1)


def landscape(key):
    """Each preset owns its layers, keys and initial settings."""
    scene = theme_preset()
    scene.fx.push = .34
    if key == "drive":
        # A wide title below the horizon. Keep the striped sun unobstructed.
        scene.composition = [
            make("background", "horizon", locked=True, gain=.86),
            make("particles", "stars", opacity=.48, count=135, gain=.31),
            put(make("spectrum", "mirror"), 640, 390, 1296, 135,
                color="#FFA390", color2="#9254FF", glow=.6, thickness=.44, count=142),
            _text("artist", 640, 71, 820, 28, "#FFE6DE", face="voltage", align="center", spacing=.8),
            _text("title", 640, 504, 1056, 108, "#FFF2F9", face="prism", align="center"),
            _text("time", 218, 635, 262, 25, "#FFE5FB", face="mono"),
            _text("bpm", 1062, 635, 262, 25, "#FFE5FB", align="right", face="mono"),
            put(make("progress", "segments"), 640, 635, 735, 23,
                color="#F780CC", color2="#88EBFF", count=96, thickness=.67),
        ]
        scene.fx.scene_keys = {"saturation": [[0., .45], [.14, 1.05], [.82, 1.12], [1., .52]]}
    elif key == "valley":
        # Soft amber sky above a dark foreground reserved for typography.
        scene.composition = [
            make("background", "dunes", locked=True, color="#FFBE8D", color2="#604682",
                 gain=.37, thickness=.68, smooth=.08),
            make("particles", "stars", opacity=.55, count=98, gain=.38, color="#FFD4B3"),
            put(make("light", "streak"), 902, 210, 880, 180, opacity=.38, color="#FFE7B5"),
            put(make("wave", "ribbon"), 640, 361, 1300, 101, glow=.32,
                opacity=.58, color="#FFE8BD", color2="#EE8299"),
            _text("title", 476, 488, 765, 96, "#FFF3DF", face="classic"),
            _text("artist", 474, 560, 760, 30, "#FFD7C0", face="cinema", spacing=.44),
            put(make("cover", "disc"), 1050, 492, 188, 188, glow=.18),
            put(make("spectrum", "radial"), 1050, 492, 302, 302, count=90,
                color="#FFC4A4", color2="#FADCAE", thickness=.33, glow=.16),
            put(make("progress", "line"), 640, 648, 1096, 16, color="#FFDFC4", color2="#EDBC92"),
        ]
        scene.fx.scene_keys = {"brightness": [[0., .62], [.2, 1.], [.67, .9], [1., .54]]}
    elif key == "orbit":
        scene.composition = [
            make("background", "eclipse", color="#85F9FF", color2="#574BFF", gain=.0,
                 locked=True, thickness=.68, glow=.79),
            make("particles", "warp", count=180, opacity=.43, gain=.65),
            put(make("shape", "ticks"), 640, 317, 539, 539, count=126, opacity=.47,
                color="#8FDDFF", color2="#9D85FF"),
            put(make("wave", "orbit"), 640, 317, 474, 474, glow=.44, thickness=.3,
                color="#98FCFF", color2="#9F76FF"),
            put(make("cover", "disc"), 640, 317, 254, 254, glow=.28, thickness=.04),
            _text("time", 203, 316, 224, 27, "#95D9EF", face="mono"),
            _text("bpm", 1077, 316, 224, 27, "#95D9EF", align="right", face="mono"),
            _text("title", 640, 601, 1000, 67, "#E7F9FF", face="modern", align="center"),
            _text("artist", 640, 658, 840, 24, "#BAE8FF", face="prism", align="center", spacing=.47),
            put(make("progress", "ring"), 640, 317, 306, 306, thickness=.27, color="#76F4FF"),
        ]
        scene.fx.scene_keys = {"push": [[0., .12], [.35, .63], [.7, .47], [1., .18]]}
    else:
        raise KeyError(key)
    return scene
