"""生成内置示例模板包。

示例只使用 KrystallizeD 的公开组件，素材由 Pillow 现场绘制，
不包含任何第三方图片或音乐。
"""
from __future__ import annotations

import math
import random
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from .compat import load_engine
from .config import APP_VERSION
from .model import TemplateDocument
from . import pack as pack_mod


def samples_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "samples"


def _landscape(path: Path, size: tuple[int, int] = (1600, 1000)) -> Path:
    width, height = size
    image = Image.new("RGB", size)
    draw = ImageDraw.Draw(image)
    for y in range(height):
        t = y / max(1, height - 1)
        color = (
            int(8 + 52 * t),
            int(14 + 26 * t),
            int(38 + 52 * t),
        )
        draw.line((0, y, width, y), fill=color)
    rng = random.Random(21)
    for _ in range(260):
        x, y = rng.randrange(width), rng.randrange(height * 2 // 3)
        radius = rng.choice((0, 0, 1, 1, 2))
        shade = rng.randint(150, 255)
        draw.ellipse((x, y, x + radius, y + radius), fill=(shade, shade, 255))
    # 月亮
    draw.ellipse((width * .68, height * .13, width * .68 + 150, height * .13 + 150),
                 fill=(246, 238, 209))
    draw.ellipse((width * .68 + 46, height * .13 - 12, width * .68 + 196, height * .13 + 138),
                 fill=(18, 20, 44))
    # 三层山脊
    layers = [
        ((20, 46, 82), .58, .42, 1),
        ((14, 31, 61), .67, .55, 2),
        ((7, 16, 36), .78, .68, 3),
    ]
    for color, base, roughness, seed in layers:
        rng = random.Random(seed)
        points = [(0, height)]
        step = width // 14
        for x in range(0, width + step, step):
            y = height * base + math.sin(x / width * math.pi * 2 + seed) * height * .06
            y += rng.uniform(-height * .06, height * .06) * roughness
            points.append((x, y))
        points.extend([(width, height), (0, height)])
        draw.polygon(points, fill=color)
    # 雾
    fog = Image.new("RGBA", size, (0, 0, 0, 0))
    fdraw = ImageDraw.Draw(fog)
    for i in range(26):
        y = int(height * .55 + i * 10)
        alpha = max(0, 60 - i * 2)
        fdraw.rectangle((0, y, width, y + 24), fill=(180, 200, 235, alpha))
    fog = fog.filter(ImageFilter.GaussianBlur(14))
    image = Image.alpha_composite(image.convert("RGBA"), fog).convert("RGB")
    image.save(path, "JPEG", quality=90)
    return path


def _reposition(element, x, y, w, h, **kwargs):
    element.x, element.y = x, y
    element.width, element.height = w, h
    for key, value in kwargs.items():
        setattr(element, key, value)
    return element


def _neon_document(engine) -> TemplateDocument:
    doc = TemplateDocument.blank(engine)
    doc.name = "霓虹脉冲"
    comp = doc.composition
    comp.clear()
    background = _reposition(
        engine.make("background", "gradient", locked=True, name="深空底色",
                    color="#070A18", color2="#2A1350", glow=.15, smooth=.32),
        .5, .5, 1.0, 1.0, driver="none")
    rays = _reposition(
        engine.make("light", "rays", name="极光射线"),
        .5, .42, 1.35, 1.35, opacity=.42, color="#7B5CFF", color2="#2BF5FF",
        thickness=.32, glow=.7)
    particles = _reposition(
        engine.make("particles", "stars", name="星尘"),
        .5, .5, 1.0, 1.0, opacity=.5, count=150, thickness=.3, glow=.55)
    grid = _reposition(
        engine.make("shape", "ticks", name="刻度环"),
        .5, .45, .58, 1.03, opacity=.16, count=96, thickness=.05, color="#8FE9FF")
    spectrum = _reposition(
        engine.make("spectrum", "bars", name="霓虹音柱"),
        .5, .69, .76, .18, count=72, thickness=.62, glow=.66,
        color="#5EF2FF", color2="#C77DFF", driver="kick", target="gain", amount=.18)
    wave = _reposition(
        engine.make("wave", "electric", name="电弧波形"),
        .5, .56, .78, .09, smooth=.24, glow=.78, color="#FF7AD9", color2="#6FE9FF")
    title = _reposition(
        engine.make("text", "title", name="主标题", font="prism"),
        .5, .31, .66, .12, color="#FFFFFF", color2="#A7F3FF", glow=.42)
    artist = _reposition(
        engine.make("text", "artist", name="艺术家", font="modern"),
        .5, .38, .42, .05, color="#D6C8FF", color2="#8FE9FF")
    progress = _reposition(
        engine.make("progress", "clock", name="播放进度"),
        .5, .87, .7, .05, thickness=.24, glow=.35, color="#FFFFFF", color2="#7BDFFF")
    comp.extend([background, rays, particles, grid, spectrum, wave, title, artist, progress])
    # 标题淡入关键帧：前 18% 时从透明、略小推到全亮。
    pose = {name: getattr(title, name) for name in engine.composition_mod.POSE}
    title.keys = [
        engine.Keyframe(at=0.0, **{**pose, "opacity": 0.0, "scale": 0.94}),
        engine.Keyframe(at=0.18, **{**pose, "opacity": 1.0, "scale": 1.0}),
    ]
    doc.layout.palette = "dusk"
    doc.layout.response = 1.0
    doc.touch()
    return doc


def _valley_document(engine, image_path: Path) -> TemplateDocument:
    doc = TemplateDocument.blank(engine)
    doc.name = "雾谷来信"
    comp = doc.composition
    comp.clear()
    background = _reposition(
        engine.make("background", "image", name="山谷底图", locked=True,
                    image=str(image_path), media_fit="fill", media_x=.5, media_y=.42,
                    media_zoom=1.02, glow=0., thickness=1.),
        .5, .5, 1.0, 1.0, driver="none")
    haze = _reposition(
        engine.make("light", "curtain", name="薄雾光幕"),
        .5, .58, 1.25, .5, opacity=.34, color="#C9E6FF", color2="#7E9BE6",
        thickness=.3, glow=.7)
    spectrum = _reposition(
        engine.make("spectrum", "mountains", name="远山频谱"),
        .5, .72, .72, .16, count=44, smooth=.72, glow=.34,
        color="#BCE7FF", color2="#6C8BFF", driver="energy", target="scale", amount=.08)
    wave = _reposition(
        engine.make("wave", "ribbon", name="溪流波形"),
        .5, .63, .68, .07, smooth=.68, thickness=.5, glow=.42,
        color="#D8F4FF", color2="#8AB4FF")
    title = _reposition(
        engine.make("text", "custom", name="题记", font="classic",
                    text="雾 谷 来 信", align="center"),
        .5, .34, .56, .10, color="#F6F1E4", color2="#D9C7A1", glow=.36,
        smooth=.1)
    subtitle = _reposition(
        engine.make("text", "custom", name="副题", font="script",
                    text="Letters from the Valley", align="center"),
        .5, .42, .46, .05, color="#DCE9FF", color2="#9BB8FF", glow=.3, smooth=.3)
    artist = _reposition(
        engine.make("text", "artist", name="艺术家", font="modern"),
        .5, .47, .36, .045, color="#C8D8F2", color2="#8FA9D8")
    progress = _reposition(
        engine.make("progress", "line", name="播放进度"),
        .5, .88, .62, .04, thickness=.16, glow=.22, color="#F2F6FF", color2="#9DB6E8")
    comp.extend([background, haze, spectrum, wave, title, subtitle, artist, progress])
    doc.layout.palette = "lagoon"
    doc.layout.response = .9
    doc.touch()
    return doc


def generate_samples(force: bool = False) -> list[Path]:
    folder = samples_dir()
    folder.mkdir(parents=True, exist_ok=True)
    engine = load_engine()
    outputs: list[Path] = []

    image_path = folder / "雾谷底图.jpg"
    if force or not image_path.is_file():
        _landscape(image_path)

    neon = _neon_document(engine)
    neon_pack = folder / "霓虹脉冲.krystpack.zip"
    pack_mod.export_pack(
        neon.layout, neon_pack, engine, name="霓虹脉冲", author="KrysForge",
        description="深空底色、极光射线与霓虹音柱，适合电子与合成器流行。",
        tags=["电子", "霓虹", "频谱"], version=APP_VERSION, preview_time=3.8,
        demo_title="霓虹脉冲", demo_artist="KrysForge")
    outputs.append(neon_pack)

    valley = _valley_document(engine, image_path)
    valley_pack = folder / "雾谷来信.krystpack.zip"
    pack_mod.export_pack(
        valley.layout, valley_pack, engine, name="雾谷来信", author="KrysForge",
        description="山谷薄雾与丝带波形，适合民谣、氛围与钢琴曲。",
        tags=["氛围", "山谷", "文字"], version=APP_VERSION, preview_time=4.2,
        demo_title="雾谷来信", demo_artist="KrysForge Sessions")
    outputs.append(valley_pack)

    # 普通 ZIP：没有 manifest，用来演示兼容导入。
    legacy = folder / "普通压缩包示例.zip"
    with zipfile.ZipFile(neon_pack) as source, zipfile.ZipFile(legacy, "w",
                                                              zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            if info.filename == pack_mod.MANIFEST_NAME:
                continue
            target.writestr(info, source.read(info.filename))
    outputs.append(legacy)

    # 同时输出直接可打开的 JSON，方便在原版编辑器里“从文件加载模板”。
    template_json = folder / "霓虹脉冲.json"
    engine.save_layout(neon.layout, template_json)
    outputs.append(template_json)
    return outputs

