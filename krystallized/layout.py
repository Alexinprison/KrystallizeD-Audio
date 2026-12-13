"""Resolution-independent scene layout and versioned JSON templates."""
from __future__ import annotations

import json
import math
import os
import tempfile
from functools import lru_cache
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .background import MEDIA, framing
from .color_grade import compact as compact_grade
from .composition import Element, MAX_LAYERS, read_element, relative_image
from .effects import ALIGNS, THEMES, Effects

WIDTH, HEIGHT = 1280, 720
PALETTES = {"dusk": "暮光紫", "lagoon": "冰川蓝", "ember": "琥珀橙",
            "candy": "蜜桃粉", "crimson": "绯红黑"}
MODES = {"bars": "柱状频谱", "ring": "环形频谱"}
NAMES = {
    "background": "背景", "glow": "光晕", "grid": "曲线网格", "particles": "星尘",
    "cover": "封面", "spectrum": "频谱", "wave": "波形", "title": "曲名",
    "artist": "艺术家", "progress": "进度条",
}
# Positions in an ideal 1280×720 canvas are converted to fractions on disk.
_DIMENSIONS = {
    "background": (1280, 720), "glow": (970, 700), "grid": (1280, 720),
    "particles": (1280, 720), "cover": (392, 392), "spectrum": (604, 202),
    "wave": (604, 49), "title": (604, 80), "artist": (604, 46), "progress": (1072, 86),
}


@dataclass
class Layer:
    x: float
    y: float
    scale: float = 1.0
    visible: bool = True

    def move(self, x: float, y: float) -> None:
        self.x = min(1.0, max(0.0, x))
        self.y = min(1.0, max(0.0, y))

    def zoom(self, scale: float) -> None:
        self.scale = min(2.5, max(0.2, scale))


@dataclass
class Layout:
    layers: dict[str, Layer]
    mode: str = "bars"
    palette: str = "dusk"
    response: float = 1.0
    fx: Effects = field(default_factory=Effects)
    composition: list[Element] | None = None

    def bounds(self, key: str, size: tuple[int, int]) -> tuple[int, int, int, int]:
        layer = self.layers[key]
        w, h = _DIMENSIONS[key]
        if self.fx.theme != "legacy":
            w, h = _geometry(self.fx.theme, self.mode, self.fx.align).get(key, (0, 0, w, h))[2:]
        elif key == "spectrum" and self.mode == "ring":
            w = h = 426
        elif key in ("title", "artist") and self.fx.align == "center":
            w = 840
        width, height = size
        w = max(2, round(w * layer.scale * width / WIDTH))
        h = max(2, round(h * layer.scale * height / HEIGHT))
        x = round(layer.x * width - w / 2)
        y = round(layer.y * height - h / 2)
        return x, y, x + w, y + h

    def hit(self, x: float, y: float, size: tuple[int, int], selected: str | None) -> str | None:
        # Let overlapping background effects be selected explicitly in the inspector.
        for key in reversed(NAMES):
            if key in ("particles", "glow", "grid") and key != selected:
                continue
            if not self.layers[key].visible:
                continue
            x0, y0, x1, y1 = self.bounds(key, size)
            if x0 <= x <= x1 and y0 <= y <= y1:
                if key == "spectrum" and self.mode == "ring":
                    radius = math.hypot(x - (x0 + x1) / 2, y - (y0 + y1) / 2)
                    if not 0.30 < radius / (x1 - x0) < 0.51:
                        continue
                return key
        return None

    def _reflow(self, mode: str, align: str) -> None:
        # Only switch preset positions. A user's manual placement takes priority.
        old = theme_preset(self.fx.theme, self.mode, self.fx.align)
        new = theme_preset(self.fx.theme, mode, align)
        for key, layer in self.layers.items():
            before, after = old.layers[key], new.layers[key]
            if (layer.x, layer.y) == (before.x, before.y):
                layer.move(after.x, after.y)
            if layer.scale == before.scale:
                layer.zoom(after.scale)
        if any(e.native for e in self.composition or ()):
            # Reflow only untouched native coordinates. Keep independent layers,
            # custom dimensions and keyframe motion as the user placed them.
            from .catalog import separate
            old_nodes = {e.native: e for e in separate(old)}
            new_nodes = {e.native: e for e in separate(new)}
            for node in self.composition:
                if not node.native:
                    continue
                before, after = old_nodes[node.native], new_nodes[node.native]
                if (node.x, node.y) == (before.x, before.y):
                    node.x, node.y = after.x, after.y
                for attr in ("width", "height", "scale"):
                    if getattr(node, attr) == getattr(before, attr):
                        setattr(node, attr, getattr(after, attr))
                if node.native != "background":
                    node.kind, node.style, node.align = after.kind, after.style, after.align
        self.mode, self.fx.align = mode, align

    def sync_backdrop(self):
        """Keep the native background's fallback material aligned with the scene."""
        for layer in self.composition or ():
            if layer.native == "background":
                layer.style = {"cover":"album"}.get(self.fx.background, self.fx.background)
                layer.image = self.fx.image if self.fx.background in MEDIA else ""
                for attr, value in framing(self.fx).items():
                    setattr(layer, attr, value)

    def switch_mode(self, mode: str) -> None:
        self._reflow(mode, self.fx.align)

    def set_align(self, align: str) -> None:
        self._reflow(self.mode, align)


def preset(mode: str = "bars", align: str = "left") -> Layout:
    def at(x: int, y: int, scale: float = 1.0) -> Layer:
        return Layer(x / WIDTH, y / HEIGHT, scale)

    if mode not in MODES or align not in ALIGNS:
        raise ValueError("未知频谱模式或排版方式。")
    ring, center = mode == "ring", align == "center"
    tx = 640 if center else 874
    layers = {
        "background": at(640, 360),
        "glow": at(343, 308),
        "grid": at(640, 360),
        "particles": at(640, 360),
        "cover": at(330, 342, .66) if ring else at(300, 326),
        "spectrum": at(330, 342) if ring else at(874, 437),
        "wave": at(874, 376, 1.) if ring else at(874, 272),
        "title": at(tx, 104),
        "artist": at(tx, 169),
        "progress": at(640, 657),
    }
    if center:
        if ring:
            layers.update(cover=at(640, 396, .59), spectrum=at(640, 396, .90),
                          wave=at(640, 608, .56), glow=at(640, 396))
        else:
            layers.update(cover=at(300, 404, .93), spectrum=at(874, 462), wave=at(874, 287))
    return Layout(layers, mode=mode, fx=Effects(align=align))


@lru_cache(maxsize=16)
def _geometry(theme, mode, align):
    """Centre and extent of the movable layers on a 1280 x 720 design grid."""
    if mode == "ring":
        fields = dict(cover=(640, 356, 240, 240), spectrum=(640, 356, 406, 406),
                      wave=(640, 348, 1200, 148), title=(640, 93, 802, 74),
                      artist=(640, 591, 760, 40), progress=(640, 650, 1060, 68))
    elif theme == "eclipse":
        fields = dict(cover=(188, 487, 236, 236), spectrum=(856, 225, 630, 190),
                      wave=(430, 253, 368, 368), title=(778, 473, 640, 97),
                      artist=(778, 560, 640, 52), progress=(856, 368, 630, 80))
    elif theme == "voltage":
        fields = dict(cover=(275, 359, 370, 370), spectrum=(850, 465, 660, 180),
                      wave=(640, 350, 1290, 170), title=(862, 150, 634, 75),
                      artist=(862, 224, 634, 46), progress=(850, 597, 660, 76))
    elif theme == "sugar":
        fields = dict(cover=(300, 356, 360, 360), spectrum=(864, 442, 564, 142),
                      wave=(862, 338, 584, 64), title=(864, 197, 576, 99),
                      artist=(864, 279, 576, 41), progress=(864, 569, 566, 78))
    elif theme == "noir":
        fields = dict(cover=(992, 357, 344, 344), spectrum=(385, 463, 584, 160),
                      wave=(384, 330, 588, 82), title=(381, 185, 586, 96),
                      artist=(385, 262, 586, 41), progress=(385, 604, 584, 84))
    else:
        fields = dict(cover=(258, 360, 354, 354), spectrum=(855, 425, 670, 180),
                      wave=(855, 371, 670, 109), title=(855, 203, 670, 82),
                      artist=(855, 270, 670, 46), progress=(855, 556, 670, 76))
    if align == "center" and theme == "eclipse" and mode != "ring":
        fields.update(title=(854, 466, 624, 97), artist=(854, 552, 624, 52))
    if theme == "noir":
        # The dial begins concentric with the sleeve and remains independently movable.
        size = 428 if mode == "ring" else 690
        fields["grid"] = (*fields["cover"][:2], size, size)
    return fields


def theme_preset(key="prism", mode="bars", align=None):
    """Complete scene preset. Version 1/2 templates retain their original look."""
    if key not in THEMES:
        raise ValueError("未知视觉场景。")
    align = align or ("center" if mode == "ring" and key != "legacy" else "left")
    layout = preset(mode, align)
    if key == "legacy":
        return layout
    layout.fx.theme = key
    layout.fx.background = "cover"
    layout.fx.font = "classic" if key == "eclipse" else "modern"
    layout.fx.text_gradient = .32
    layout.fx.shake = .62
    layout.fx.push = .78
    layout.fx.grain = .18
    layout.fx.intro = .8
    layout.fx.outro = 1.5
    layout.fx.decay = .26
    layout.fx.flash = .40
    layout.palette = {"prism": "dusk", "voltage": "lagoon", "eclipse": "ember",
                      "sugar": "candy", "noir": "crimson"}[key]
    if key == "sugar":
        layout.fx.shake = .22
        layout.fx.edge_style = "shadow"
        layout.fx.text_edge = .86
        layout.fx.text_gradient = .54
        layout.fx.bloom = .20
        layout.fx.flash = .23
        layout.fx.hue = .12
        layout.fx.lights = .39
        layout.fx.dispersion = .13
        layout.fx.vignette = .30
        layout.fx.grain = .08
    elif key == "noir":
        layout.fx.grain = .33
        layout.fx.hue = .09
        layout.fx.vignette = .88
        layout.fx.shake = .74
        layout.fx.text_glow = .23
        layout.fx.text_gradient = .22
        layout.fx.tracking = .88
    for name, (x, y, w, h) in _geometry(key, mode, align).items():
        layout.layers[name].move(x / WIDTH, y / HEIGHT)
        layout.layers[name].scale = 1.
    return layout


def _migrate(layout):
    # Version 1 did not store typography. Recognise the original factory positions
    # without resetting custom layers, visibility, palette or beat sensitivity.
    ring = layout.mode == "ring"
    defaults = {
        "cover": (330, 310, .84) if ring else (300, 323, 1.),
        "spectrum": (330, 310, 1.) if ring else (874, 418, 1.),
        "wave": (902, 407, .90) if ring else (874, 314, 1.),
        "title": (902, 234, .90) if ring else (874, 181, 1.),
        "artist": (902, 300, .90) if ring else (874, 246, 1.),
        "progress": (640, 608, 1.),
    }
    updated = preset(layout.mode)
    for key, (x, y, scale) in defaults.items():
        item = layout.layers[key]
        target = updated.layers[key]
        if (item.x, item.y) == (x/WIDTH, y/HEIGHT):
            item.move(target.x, target.y)
        if item.scale == scale:
            item.scale = target.scale


def save_layout(layout: Layout, path: Path) -> None:
    layout.fx.validate()
    config = asdict(layout)
    fx = config["fx"]
    # 整合版扩展字段为空时不写入，保持与上游 5.0 模板相同的外观。
    for name in ("cover_grade", "background_grade", "motion_grade"):
        value = compact_grade(fx.get(name))
        if value:
            fx[name] = value
        else:
            fx.pop(name, None)
    for name in ("title_font", "artist_font"):
        if not fx.get(name):
            fx.pop(name, None)
    if fx.get("midi_events"):
        # The legacy flat time list is reconstructed from the editable notes.
        fx.pop("midi_notes", None)
    if fx["background"] in MEDIA:
        relative_image(fx, path.parent)
    else:
        fx["image"] = ""
    if layout.composition is None:
        config.pop("composition")
    else:
        for entry in config["composition"]:
            read_element(entry,path.parent)
            relative_image(entry,path.parent)
    # Keep large scores compact, and never overwrite a usable template with
    # a file too large to load through the same editor.
    indent = None if len(fx.get("midi_events", ())) > 20000 else 2
    text = json.dumps({"version": 4 if layout.composition is not None else 3, **config},
                      ensure_ascii=False, indent=indent, allow_nan=False)
    if len(text.encode("utf-8")) + 2 > 8_000_000:
        raise ValueError("模板超过 8 MB，请分开保存 MIDI 或精简关键帧。")
    tmp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    try:
        with tmp:
            tmp.write(text + "\n")
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def load_layout(path: Path) -> Layout:
    def number(value, low: float, high: float) -> float:
        if type(value) not in (int, float) or not low <= value <= high:
            raise ValueError
        return float(value)

    try:
        if path.stat().st_size > 8_000_000:
            raise ValueError
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if (data["version"] not in (1, 2, 3, 4) or data["palette"] not in PALETTES or
                data["mode"] not in MODES or set(data["layers"]) != set(NAMES)):
            raise ValueError
        layout = preset(data["mode"])
        layout.palette = data["palette"]
        layout.response = number(data["response"], 0, 2)
        for key in NAMES:
            item = data["layers"][key]
            if type(item["visible"]) is not bool:
                raise ValueError
            layout.layers[key] = Layer(number(item["x"], 0, 1), number(item["y"], 0, 1),
                                       number(item["scale"], 0.2, 2.5), item["visible"])
        if data["version"]==4:
            src=data["composition"]
            if not isinstance(src,list) or len(src)>MAX_LAYERS:
                raise ValueError
            # Older templates can contain the retired expanding light ring.
            layout.composition=[read_element(e,path.parent) for e in src if not (
                isinstance(e,dict) and e.get("kind")=="light" and e.get("style")=="ripple")]
            if len({e.uid for e in layout.composition})!=len(layout.composition):
                raise ValueError
        if data["version"] == 1:
            _migrate(layout)
        else:
            effects = data["fx"]
            if not isinstance(effects, dict):
                raise ValueError
            effects.pop("shockwave", None)
            # 4.x stored separate camera and scene switches. Preserve explicit
            # MIDI and metrical choices, and use onsets for the former hybrid.
            camera = effects.pop("camera_mode", None)
            source = effects.get("beat_source")
            if camera == "trigger":
                effects["beat_source"] = "trigger"
            elif source in ("beat", "downbeat") or camera == "downbeat":
                effects["beat_source"] = "sync"
                effects["sync_division"] = "1/4" if source == "beat" else "bar"
            elif source in ("hybrid", "onset"):
                effects["beat_source"] = "auto"
            layout.fx = Effects(**effects)
    except (KeyError, ValueError, TypeError, RecursionError) as exc:
        raise ValueError("模板无效，请选择 KrystallizeD Audio 导出的版本 1 至 4 的完整 JSON 模板并检查外部图片或视频。") from exc
    try:
        layout.fx.validate(path.parent)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"模板特效参数错误：{exc}") from exc
    return layout
