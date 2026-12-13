"""Screen-space typography. All time-dependent values come from the playhead."""
from __future__ import annotations

import math
import os
import unicodedata
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTS = Path(__file__).with_name("fonts")
# Pixel sizes on the 720p reference canvas. Layer scaling also scales the text.
TITLE, ARTIST, CAPTION, TIMECODE = 68, 38, 22, 14


def clock(seconds: float) -> str:
    minutes, secs = divmod(max(0, int(seconds)), 60)
    return f"{minutes:02}:{secs:02}"


def _load_font(family, size, weight, custom):
    if custom:
        try:
            if Path(custom).is_file():
                return ImageFont.truetype(custom, size)
        except (OSError, ValueError):
            pass
    suffix = "-Medium" if family == "IBMPlexMono" else "-Variable"
    suffix = {"GreatVibes": "-Regular", "Rajdhani": "-SemiBold",
              "Cormorant": "-Italic"}.get(family, suffix)
    font = ImageFont.truetype(str(FONTS / (family + suffix + ".ttf")), size)
    if weight:
        font.set_variation_by_axes([weight])
    return font


# A FreeType face may retain a whole 24 MB CJK file on a non-ASCII Windows
# path. Keep only three large faces during repeated editor resizes.
_large_font = lru_cache(maxsize=3)(_load_font)
_small_font = lru_cache(maxsize=12)(_load_font)


def _font(family, size, weight, custom=None):
    load = _large_font if custom or family.startswith("Noto") else _small_font
    return load(family, size, weight, custom)


def _face(text, title, style):
    cjk = any(ord(c) >= 0x2E80 for c in text)
    if style == "cinema":
        return ("NotoSerifSC", 570) if cjk else ("Cormorant", 540)
    if style == "script":
        return ("NotoSerifSC", 470) if cjk else ("GreatVibes", None)
    if style in ("prism", "voltage") and not cjk:
        if not title:
            return ("Rajdhani", None)
        return ("Orbitron", 560 if style == "prism" else 705)
    if not title:
        return ("NotoSansSC", 450) if cjk else ("Manrope", 500)
    if style == "classic":
        return ("NotoSerifSC", 620) if cjk else ("Lora", 600)
    return ("NotoSansSC", 720) if cjk else ("SpaceGrotesk", 700)


def _clusters(text):
    # Keep combining marks on their base letter during tracking and reveal.
    letters = []
    for char in text:
        if letters and (unicodedata.combining(char) or char == "\ufe0f"):
            letters[-1] += char
        else:
            letters.append(char)
    return letters


def _measure(font, letters, gap):
    text = "".join(letters)
    l, t, r, b = font.getbbox(text)
    if gap:
        # Tracked letters are drawn individually, without pair kerning.
        r = math.ceil(sum(font.getlength(c) for c in letters)
                      + gap * (len(letters) - 1) + max(0, r - font.getlength(text)))
    return l, t, r, b


@lru_cache(maxsize=16)
def _line(text, title, style, width, height, tracking, custom):
    """Fit once including ascenders and descenders. Keep a fixed box for reveal."""
    family, weight = _face(text, title, style)
    nominal = round(height * (TITLE / 80 if title else ARTIST / 46))
    width = max(2, math.floor(width / (1.05 if title else 1)))
    letters = _clusters(text)
    for _ in range(2):
        spec = family, max(5, nominal), weight, custom
        font = _font(*spec)
        gap = tracking * font.size * .115
        l, t, r, b = _measure(font, letters, gap)
        length = r - l
        fit = min(width / max(length, 1), height / max(1, b - t))
        if fit >= 1:
            break
        floor = .52 if style in ("script", "cinema", "prism", "voltage") else .74
        nominal = int(nominal * max(floor if title else .58, fit))
    if length > width:
        low, high = 0, len(letters)
        while low < high:
            mid = (low + high + 1) // 2
            start, _, end, _ = _measure(font, letters[:mid] + ["…"], gap)
            if end - start <= width:
                low = mid
            else:
                high = mid - 1
        letters = letters[:low] + ["…"]
        l, t, r, b = _measure(font, letters, gap)
    return spec, tuple(letters), gap, (l, t, r, b)


def _mask(line, visible, margin, stroke=0):
    spec, letters, gap, (l, t, r, b) = line
    font = _font(*spec)
    mask = Image.new("L", (r-l+2*margin, b-t+2*margin))
    draw = ImageDraw.Draw(mask)
    x, y = margin - l, margin - t
    if not gap:
        draw.text((x, y), "".join(letters[:visible]), fill=255, font=font, stroke_width=stroke)
    else:
        for letter in letters[:visible]:
            draw.text((x, y), letter, fill=255, font=font, stroke_width=stroke)
            x += font.getlength(letter) + gap
    return mask


def _opacity(mask, factor):
    return mask.point(lambda value: value * factor)


@lru_cache(maxsize=12)
def _sprite(line, visible, size, title, edge_style, edge, gradient, glow, primary, accent):
    """Rasterize at output resolution. Only the bright title receives a halo."""
    thickness = max(1, round(1.7 * size))
    radius = max(1, size * 5)
    margin = thickness + 2 + (math.ceil(3 * radius) if glow else 0)
    ink = _mask(line, visible, margin)
    tile = Image.new("RGBA", ink.size, (*primary, 0))
    if glow:
        tile.putalpha(_opacity(ink.filter(ImageFilter.GaussianBlur(radius)), glow * .62))
    if edge:
        if edge_style == "outline":
            edge_mask = _mask(line, visible, margin, thickness)
        else:
            edge_mask = Image.new("L", ink.size)
            edge_mask.paste(ink, (0, thickness))
        shade = Image.new("RGBA", ink.size, (6, 6, 21, 255))
        shade.putalpha(_opacity(edge_mask, (.68 if title else .52) * edge))
        tile.alpha_composite(shade)
    if gradient:
        # Keep the highlight readable on dark artwork with any accent palette.
        start = [255 - (255 - c) * .13 * gradient for c in primary]
        end = [255 - (255 - c) * .81 * gradient for c in accent]
        ramp = Image.new("RGB", (2, 1))
        ramp.putdata([tuple(map(round, start)), tuple(map(round, end))])
        face = ramp.resize(ink.size, Image.Resampling.BILINEAR)
    else:
        face = Image.new("RGB", ink.size, (255, 255, 255) if title else (221, 223, 239))
    face.putalpha(ink)
    tile.alpha_composite(face)
    return tile, margin


def _smooth(t):
    t = min(1., max(0., t))
    return t * t * (3 - 2 * t)


def _animation(seconds, duration, pulse, fx):
    # Short clips retain a fully legible interval between the ramps.
    intro = min(.4 * duration, fx.intro)
    outro = min(.4 * duration, fx.outro)
    arrival = _smooth(seconds / intro) if intro else 1.
    departure = _smooth((duration - seconds) / outro) if outro else 1.
    scale = 1 + .05 * fx.amount("text_scale") * min(1., max(0., pulse))
    return arrival * departure, (1 - arrival) * fx.amount("text_rise"), scale


def _label(img, box, text, title, fx, opacity, rise, scale, reveal, primary, accent):
    text = unicodedata.normalize("NFC", " ".join(text.split())[:300])
    if not text or opacity <= 0 or reveal <= 0:
        return
    l, t, r, b = box
    unit = (b - t) / (80 if title else 46)
    custom = fx.title_font if title else fx.artist_font
    line = _line(text, title, fx.font, r-l, b-t, 0 if title else fx.amount("tracking"),
                 custom or os.environ.get("KRYSTALLIZED_FONT"))
    visible = math.ceil(len(line[1]) * reveal)
    tile, margin = _sprite(line, visible, unit, title, fx.edge_style, fx.amount("text_edge"),
                           fx.amount("text_gradient") if title else 0,
                           fx.amount("text_glow") if title else 0, primary, accent)
    target = (round(tile.width * scale), round(tile.height * scale))
    if target != tile.size:
        tile = tile.resize(target, Image.Resampling.BICUBIC)
    x = (l+r-tile.width)/2 if fx.align == "center" else l - margin*scale
    y = (t+b-tile.height)/2 + rise * min(16, img.height / 60)
    mask = tile if opacity >= 1 else _opacity(tile.getchannel("A"), opacity)
    img.paste(tile, (round(x), round(y)), mask)


@lru_cache(maxsize=20)
def _info(text, size, caption=False):
    spec = ("Manrope", size, 700) if caption else ("IBMPlexMono", size, None)
    gap = size * .12 if caption else 0
    line = spec, tuple(text), gap, _measure(_font(*spec), text, gap)
    return _mask(line, len(text), 1)


def _progress(img, box, seconds, duration, accent):
    l, t, r, b = box
    unit = (b-t)/86
    y = round(t + .65*(b-t))
    row = round(t + .35*(b-t))
    x = round(l + (r-l)*min(1., max(0., seconds / duration)))
    draw = ImageDraw.Draw(img, "RGBA")
    weight = min(4, max(1, round(2 * unit)))
    draw.line((l, y, r, y), (239, 234, 255, 76), width=weight)
    draw.line((l, y, x, y), accent, width=weight)
    radius = max(1, round(4 * unit))
    draw.ellipse((x-radius, y-radius, x+radius, y+radius), fill=accent)
    font_size = max(5, round(TIMECODE * unit))
    for value, right in ((seconds, False), (duration, True)):
        mask = _info(clock(value), font_size)
        img.paste((210, 213, 234) if right else (252, 250, 255),
                  (r-mask.width if right else l, row-mask.height//2), mask)
    caption = _info("NOW PLAYING", max(5, round(CAPTION * unit)), True)
    start = round((l+r-caption.width-34*unit)/2)
    for j, height in enumerate((3, 6, 10, 5, 8)):
        x = round(start + j*5*unit)
        half = round(height*unit)
        draw.line((x, row-half, x, row+half), fill=accent, width=max(1, round(2*unit)))
    img.paste((235, 232, 251), (start + round(34*unit), row-caption.height//2), caption)


def draw_type(img, boxes, track, seconds, duration, pulse, fx, primary, accent, palette):
    """Composite sharp titles and transport after all camera and scene effects."""
    opacity, rise, scale = _animation(seconds, duration, pulse, fx)
    length = min(.45 * duration, fx.typewriter)
    reveal = min(1., seconds / length) if length else 1.
    for key in ("title", "artist"):
        if key in boxes:
            title = key == "title"
            _label(img, boxes[key], getattr(track, key), title, fx, opacity, rise,
                   scale if title else 1., reveal, primary, accent)
    if "progress" in boxes:
        _progress(img, boxes["progress"], seconds, duration, accent)
