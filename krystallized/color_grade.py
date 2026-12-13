"""Per-source RGB controls adapted from RtTriangleQwQ's KrysForge (PR #1)."""
from __future__ import annotations

from functools import lru_cache
import math

import cv2
import numpy as np
from PIL import Image

CHANNELS = ("r", "g", "b")
DEFAULTS = dict(r=1., g=1., b=1., brightness=1., contrast=1., saturation=1., hue=0.)
RANGES = {name: (-180., 180.) if name == "hue" else (0., 2.) for name in DEFAULTS}


def validate_grade(grade, label="调色"):
    if not isinstance(grade, dict):
        raise ValueError(f"{label}参数格式无效。")
    for name, value in grade.items():
        if name not in RANGES:
            raise ValueError(f"{label}包含未知参数：{name}")
        low, high = RANGES[name]
        if type(value) not in (float, int) or not low <= value <= high:
            raise ValueError(f"{label}的 {name} 应在 {low:g} 到 {high:g} 之间。")


def values(grade):
    return {**DEFAULTS, **(grade or {})}


def compact(grade):
    return {name: value for name, value in (grade or {}).items() if value != DEFAULTS[name]}


def key(grade):
    return tuple(sorted(compact(grade).items())) if grade else ()


def active(grade):
    return bool(key(grade))


@lru_cache(maxsize=32)
def _matrix(settings, channels):
    """Fold channel gains, brightness, contrast, saturation and hue into one pass."""
    params = values(dict(settings))
    contrast, saturation = params["contrast"], params["saturation"]
    rgb = np.array([params[c] for c in CHANNELS]) * params["brightness"] * contrast
    luma = np.array([.2126, .7152, .0722])
    transform = (saturation * np.eye(3) + (1 - saturation) * luma) * rgb
    if params["hue"]:
        angle = math.radians(params["hue"])
        c, s = math.cos(angle), math.sin(angle)
        hue = np.array([
            [.213+.787*c-.213*s, .715-.715*c-.715*s, .072-.072*c+.928*s],
            [.213-.213*c+.143*s, .715+.285*c+.140*s, .072-.072*c-.283*s],
            [.213-.213*c-.787*s, .715-.715*c+.715*s, .072+.928*c+.072*s],
        ])
        transform = hue @ transform
    # Alpha remains the identity even when contrast adds a large offset.
    matrix = np.eye(channels, channels + 1, dtype=np.float32)
    matrix[:3, :3] = transform
    matrix[:3, -1] = 127.5 * (1 - contrast)
    return matrix


def grade_array(array, grade):
    """Return a new RGB(A) tile if grading is active. Keep cached inputs intact."""
    settings = key(grade)
    if not settings or array.ndim != 3 or array.shape[2] not in (3, 4):
        return array
    return cv2.transform(array, _matrix(settings, array.shape[2]))


def grade_image(image: Image.Image, grade, *, base=None) -> Image.Image:
    """Include the existing keyframed scene grade without an intermediate 8-bit pass."""
    settings = key(grade)
    if image is None or (not settings and base is None):
        return image
    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGB")
    matrix = _matrix(settings, len(image.getbands())) if settings else base
    if settings and base is not None:
        matrix = matrix @ np.vstack((base, np.array([0, 0, 0, 1], np.float32)))
    return Image.fromarray(cv2.transform(np.asarray(image), matrix))
