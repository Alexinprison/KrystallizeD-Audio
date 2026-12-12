"""One parameter specification for the renderer, inspector, CLI and templates."""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from pathlib import Path

from PIL import Image

from .camera_curve import DEFAULT_THRESHOLD, validate_curve

THEMES = {"prism": "棱镜", "voltage": "电弧", "eclipse": "月蚀", "legacy": "经典"}
LEVELS = {"low": "低", "medium": "中", "high": "高"}
ALIGNS = {"left": "左对齐", "center": "居中"}
FONTS = {"modern": "现代无衬线", "classic": "经典衬线"}
EDGE_STYLES = {"outline": "描边", "shadow": "阴影"}
BACKGROUNDS = {"gradient": "渐变", "cover": "封面", "image": "自选图片"}
_GAIN = {"low": .52, "medium": 1., "high": 1.48}


def _control(name, default, lo=0., hi=1.):
    return field(default=default, metadata={"range": (name, lo, hi)})


@dataclass
class Effects:
    theme: str = "legacy"
    impact: float = _control("重拍冲击", .78)
    dispersion: float = _control("棱镜色散", .62)
    depth: float = _control("空间纵深", .75)
    director: float = _control("段落变化", .74)
    opener: float = _control("片头时长", 3.6, 0., 5.)
    intensity: str = "medium"
    align: str = "left"
    font: str = "modern"
    edge_style: str = "outline"
    background: str = "gradient"
    image: str = ""
    safe_area_debug: bool = False

    drift: float = _control("光斑漂移", .60)
    lights: float = _control("光斑脉冲", .72)
    vignette: float = _control("暗角", .62)
    grid: float = _control("网格", .48)
    particles: float = _control("星尘", .60)
    shake: float = _control("镜头抖动", .48)
    push: float = _control("镜头推近", .58)
    push_threshold: float = DEFAULT_THRESHOLD
    push_curve: list[list[float]] = field(default_factory=list)
    bloom: float = _control("高光泛光", .38)
    grain: float = _control("颗粒", 0.)
    blur: float = _control("运动模糊", 0.)
    hue: float = _control("色相偏移", .38)
    flash: float = _control("节拍闪光", .28)
    cover_motion: float = _control("封面旋转", .54)
    bass_scale: float = _control("低频缩放", .68)
    peaks: float = _control("峰值保持线", .74)
    trails: float = _control("拖尾", .52)
    text_rise: float = _control("文字上移", .75)
    text_scale: float = _control("标题回弹", .72)
    text_edge: float = _control("文字边缘", .46)
    text_gradient: float = _control("标题渐变", .72)
    text_glow: float = _control("标题辉光", .55)
    tracking: float = _control("副标题字距", .5)

    intro: float = _control("淡入时长", 1.2, 0., 1.5)
    outro: float = _control("淡出时长", 1.75, 0., 2.)
    typewriter: float = _control("逐字时长", 0., 0., 1.5)
    decay: float = _control("节拍回弹", .34, .08, 1.2)
    hold: float = _control("峰值保持", .24, .04, 1.5)
    trail_time: float = _control("拖尾时长", .18, .04, .75)
    drift_period: float = _control("漂移周期", 24., 6., 120.)
    shake_period: float = _control("抖动间隔", .16, .08, .6)
    grain_period: float = _control("颗粒间隔", .05, .016, .5)
    shutter: float = _control("模糊曝光", .022, .001, .08)

    def amount(self, name: str) -> float:
        # Letter spacing is a typographic metric, independent of the motion preset.
        gain = 1. if name == "tracking" else _GAIN[self.intensity]
        return max(0., min(1., getattr(self, name) * gain))

    def validate(self, directory: Path | None = None) -> None:
        if (self.theme not in THEMES or self.intensity not in LEVELS or self.align not in ALIGNS or self.font not in FONTS
                or self.edge_style not in EDGE_STYLES
                or self.background not in BACKGROUNDS or type(self.safe_area_debug) is not bool
                or type(self.image) is not str):
            raise ValueError("无效的特效、排版或背景选项。")
        validate_curve(self.push_threshold, self.push_curve)
        for key, (label, lo, hi) in RANGES.items():
            value = getattr(self, key)
            if type(value) not in (float, int) or not lo <= value <= hi:
                raise ValueError(f"{label}应在 {lo:g} 到 {hi:g} 之间。")
        if self.background == "image":
            if not self.image:
                raise ValueError("请选择背景图片，或使用 --background-image 指定文件。")
            path = Path(self.image).expanduser()
            if directory and not path.is_absolute():
                path = directory / path
            try:
                with Image.open(path) as image:
                    image.thumbnail((128, 128))
                    image.load()
            except (OSError, ValueError, Image.DecompressionBombError) as exc:
                raise ValueError(f"无法读取背景图片，请检查文件及路径：{path}") from exc
            self.image = str(path.resolve())


RANGES = {f.name: f.metadata["range"] for f in fields(Effects) if "range" in f.metadata}
