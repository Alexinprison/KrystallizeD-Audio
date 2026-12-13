"""素材颜色分级：RGB 通道比例、亮度、对比度、饱和度与色相。

调色值以比例保存，空字典表示不处理。模板 JSON 中只保存与默认值不同的
键，因此未使用调色的模板仍与上游 5.0 格式兼容。
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image

DEFAULTS = {
    "r": 1.0, "g": 1.0, "b": 1.0,
    "brightness": 1.0, "contrast": 1.0, "saturation": 1.0,
    "hue": 0.0,
}
RANGES = {
    "r": (0.0, 2.0), "g": (0.0, 2.0), "b": (0.0, 2.0),
    "brightness": (0.0, 2.0), "contrast": (0.0, 2.0),
    "saturation": (0.0, 2.0), "hue": (-180.0, 180.0),
}
CHANNELS = ("r", "g", "b")


def compact(grade: dict | None) -> dict:
    """只保留与默认值不同的键，便于写入模板。"""
    if not grade:
        return {}
    result = {}
    for key in DEFAULTS:
        if key not in grade or type(grade[key]) not in (int, float):
            continue
        value = float(grade[key])
        if abs(value - DEFAULTS[key]) > 1e-6:
            result[key] = round(value, 6)
    return result


def values(grade: dict | None) -> dict:
    result = dict(DEFAULTS)
    if isinstance(grade, dict):
        for key in DEFAULTS:
            value = grade.get(key)
            if type(value) in (int, float):
                result[key] = float(value)
    return result


def key(grade: dict | None) -> tuple:
    return tuple(sorted(compact(grade).items()))


def active(grade: dict | None) -> bool:
    return bool(compact(grade))


def validate_grade(grade, label="调色") -> None:
    if grade is None:
        return
    if not isinstance(grade, dict):
        raise ValueError(f"{label}参数格式无效。")
    for name, value in grade.items():
        if name not in DEFAULTS:
            raise ValueError(f"{label}包含未知参数：{name}")
        if type(value) not in (int, float):
            raise ValueError(f"{label}的 {name} 必须是数字。")
        low, high = RANGES[name]
        if not low <= float(value) <= high:
            raise ValueError(f"{label}的 {name} 应在 {low:g} 到 {high:g} 之间。")


def _hue_matrix(degrees: float) -> np.ndarray:
    angle = math.radians(degrees)
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    # Rec.709 luma is preserved by a standard hue rotation.
    return np.array([
        [0.213 + cos_a * 0.787 - sin_a * 0.213,
         0.715 - cos_a * 0.715 - sin_a * 0.715,
         0.072 - cos_a * 0.072 + sin_a * 0.928],
        [0.213 - cos_a * 0.213 + sin_a * 0.143,
         0.715 + cos_a * 0.285 + sin_a * 0.140,
         0.072 - cos_a * 0.072 - sin_a * 0.283],
        [0.213 - cos_a * 0.213 - sin_a * 0.787,
         0.715 - cos_a * 0.715 + sin_a * 0.715,
         0.072 + cos_a * 0.928 + sin_a * 0.072],
    ], dtype=np.float32)


def grade_array(array: np.ndarray, grade: dict | None) -> np.ndarray:
    """对 RGB/RGBA uint8 数组做调色，返回同形状 uint8。"""
    if not active(grade):
        return array
    settings = values(grade)
    arr = np.asarray(array)
    alpha = None
    if arr.ndim != 3 or arr.shape[2] not in (3, 4):
        return array
    if arr.shape[2] == 4:
        alpha = arr[..., 3].copy()
        rgb = arr[..., :3].astype(np.float32)
    else:
        rgb = arr.astype(np.float32)
    rgb *= np.array([settings["r"], settings["g"], settings["b"]], dtype=np.float32)
    rgb *= settings["brightness"]
    rgb = (rgb - 127.5) * settings["contrast"] + 127.5
    saturation = settings["saturation"]
    if abs(saturation - 1.0) > 1e-6:
        luma = rgb @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
        rgb = luma[..., None] + (rgb - luma[..., None]) * saturation
    if abs(settings["hue"]) > 1e-6:
        rgb = rgb @ _hue_matrix(settings["hue"]).T
    np.clip(rgb, 0, 255, out=rgb)
    result = np.empty(arr.shape, dtype=np.uint8)
    result[..., :3] = rgb.astype(np.uint8)
    if alpha is not None:
        result[..., 3] = alpha
    return result


def grade_image(image: Image.Image, grade: dict | None) -> Image.Image:
    """对 PIL 图片调色；保留透明度。空调色返回原图。"""
    if not active(grade) or image is None:
        return image
    mode = image.mode
    if mode == "RGBA":
        alpha = image.getchannel("A")
        rgb = image.convert("RGB")
        out = Image.fromarray(grade_array(np.asarray(rgb), grade))
        out.putalpha(alpha)
        return out
    return Image.fromarray(grade_array(np.asarray(image.convert("RGB")), grade))
