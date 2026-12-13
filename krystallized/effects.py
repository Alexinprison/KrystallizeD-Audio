"""One parameter specification for the renderer, inspector, CLI and templates."""
from __future__ import annotations

from dataclasses import dataclass, field, fields
import math
from pathlib import Path

from PIL import Image

from .background import MEDIA, validate_framing, video_duration
from .color_grade import validate_grade
from .beat_grid import DIVISIONS
from .camera_curve import DEFAULT_THRESHOLD, validate_curve
from .rhythm import BEAT_SOURCES, AUDIO_SOURCES
from .midi import MAX_NOTES
from .scene_keys import validate_tracks

THEMES = {"prism": "棱镜", "voltage": "电弧", "eclipse": "月蚀",
          "sugar": "糖心", "noir": "赤夜", "legacy": "经典"}
LEVELS = {"low": "低", "medium": "中", "high": "高"}
ALIGNS = {"left": "左对齐", "center": "居中"}
FONTS = {"modern": "现代无衬线", "classic": "经典衬线"}
EDGE_STYLES = {"outline": "描边", "shadow": "阴影"}
BACKGROUNDS = {"gradient": "渐变", "cover": "封面", "image": "自选图片", "video": "自选视频"}
_GAIN = {"low": .52, "medium": 1., "high": 1.48}


def _control(name, default, lo=0., hi=1.):
    return field(default=default, metadata={"range": (name, lo, hi)})


def local_font_path(value):
    path = Path(value)
    # A source checkout itself can be a mounted folder (e.g. Windows via WSL).
    bundled = path.parent == Path(__file__).with_name("fonts")
    return (path.suffix.lower() in (".ttf", ".otf", ".ttc")
            and (bundled or not value.replace("\\", "/").startswith("//")))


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
    media_fit: str = "fill"
    media_x: float = .5
    media_y: float = .5
    media_zoom: float = 1.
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
    push_smoothing: float = .05
    beat_source: str = "auto"
    sync_division: str = "1/4"
    audio_source: str = "drums"
    push_attack: float = 0.
    push_sustain: float = 0.
    push_decay: float | None = None
    # Store absolute note times with the template. They never depend on a
    # local MIDI file, transport state or the song's tempo analysis.
    midi_notes: tuple[float, ...] = ()
    midi_events: tuple[tuple[float, int, int, float], ...] = ()
    midi_name: str = ""
    midi_offset: float = 0.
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
    brightness: float = _control("亮度", 1., 0., 2.)
    contrast: float = _control("对比度", 1., 0., 2.)
    saturation: float = _control("饱和度", 1., 0., 2.)
    scene_keys: dict[str, list[list[float | str]]] = field(default_factory=dict)
    cover_grade: dict[str, float] = field(default_factory=dict)
    background_grade: dict[str, float] = field(default_factory=dict)
    motion_grade: dict[str, float] = field(default_factory=dict)
    title_font: str = ""
    artist_font: str = ""

    def amount(self, name: str) -> float:
        # Letter spacing is a typographic metric, independent of the motion preset.
        gain = 1. if name == "tracking" else _GAIN[self.intensity]
        return max(0., min(1., getattr(self, name) * gain))

    def _validate_camera(self):
        validate_curve(self.push_threshold, self.push_curve)
        if not isinstance(self.audio_source, str) or self.audio_source not in AUDIO_SOURCES:
            raise ValueError("请选择鼓轨优先或原曲。")
        if self.sync_division not in (*DIVISIONS, "bar"):
            raise ValueError("无效的同步时值。")
        if not isinstance(self.beat_source, str) or self.beat_source not in BEAT_SOURCES:
            raise ValueError("请选择有效的节拍判定方式。")
        for value, name, low, high in (
            (self.push_smoothing, "响度平滑度", 0., 1.),
            (self.push_attack, "节拍起势", 0., 2.),
            (self.push_sustain, "峰值保持时间", 0., 3.),
            (self.decay if self.push_decay is None else self.push_decay, "节拍回落", .02, 5.),
            (self.midi_offset, "MIDI 偏移", -60., 60.),
        ):
            if type(value) not in (float, int) or not low <= value <= high:
                raise ValueError(f"{name}应在 {low:g} 到 {high:g} 秒之间。")
        if not isinstance(self.midi_name, str) or len(self.midi_name) > 255:
            raise ValueError("无效的 MIDI 文件名。")
        if not isinstance(self.midi_notes, (tuple, list)) or len(self.midi_notes) > MAX_NOTES:
            raise ValueError(f"最多支持 {MAX_NOTES} 个 MIDI 触发时间。")
        prev = -1.
        for t in self.midi_notes:
            if type(t) not in (float, int) or not 0 <= t < math.inf or t <= prev:
                raise ValueError("MIDI 触发时间应非负且严格递增。")
            prev = t
        self.midi_notes = tuple(self.midi_notes)
        if not isinstance(self.midi_events, (list, tuple)) or len(self.midi_events) > MAX_NOTES:
            raise ValueError("无效的 MIDI 音符列表。")
        prev = -1.
        for event in self.midi_events:
            if not isinstance(event, (tuple, list)) or len(event) != 4:
                raise ValueError("每个 MIDI 音符应包括起点、音高、力度和时长。")
            t, pitch, velocity, duration = event
            if (type(t) not in (int, float) or not 0 <= t < math.inf or t < prev
                    or type(pitch) is not int or not 0 <= pitch <= 127
                    or type(velocity) is not int or not 1 <= velocity <= 127
                    or type(duration) not in (int, float) or not 0 < duration < math.inf):
                raise ValueError("请检查音符顺序、音高、力度与时长。")
            prev = t
        self.midi_events = tuple(tuple(e) for e in self.midi_events)
        if self.midi_events:
            self.midi_notes = tuple(dict.fromkeys(e[0] for e in self.midi_events))

    def validate(self, directory: Path | None = None) -> None:
        if (self.theme not in THEMES or self.intensity not in LEVELS or self.align not in ALIGNS or self.font not in FONTS
                or self.edge_style not in EDGE_STYLES
                or self.background not in BACKGROUNDS or type(self.safe_area_debug) is not bool
                or type(self.image) is not str):
            raise ValueError("无效的特效、排版或背景选项。")
        self._validate_camera()
        validate_tracks(self.scene_keys, SCENE_RANGES)
        validate_grade(self.cover_grade, "封面调色")
        validate_grade(self.background_grade, "背景调色")
        validate_grade(self.motion_grade, "画面调色")
        for name in ("title_font", "artist_font"):
            value = getattr(self, name)
            if not isinstance(value, str) or len(value) > 4096 or "\0" in value:
                raise ValueError("无效的本地字体路径。")
            if not value:
                continue
            path = Path(value)
            if not local_font_path(value):
                raise ValueError("请选择本地 TTF、OTF 或 TTC 字体文件。")
            # A missing font must not prevent loading the rest of a template.
            if directory and not path.is_absolute():
                setattr(self, name, str(directory.absolute() / path))
        for key, (label, lo, hi) in RANGES.items():
            value = getattr(self, key)
            if type(value) not in (float, int) or not lo <= value <= hi:
                raise ValueError(f"{label}应在 {lo:g} 到 {hi:g} 之间。")
        validate_framing(self)
        if self.background in MEDIA:
            if not self.image:
                raise ValueError(f"请选择背景素材，或使用 --background-{self.background} 指定文件。")
            path = Path(self.image).expanduser()
            if directory and not path.is_absolute():
                path = directory / path
            if self.background == "video":
                video_duration(path)
                self.image = str(path.resolve())
                return
            try:
                with Image.open(path) as image:
                    image.thumbnail((128, 128))
                    image.load()
            except (OSError, ValueError, Image.DecompressionBombError) as exc:
                raise ValueError(f"无法读取背景图片，请检查文件及路径：{path}") from exc
            self.image = str(path.resolve())


RANGES = {f.name: f.metadata["range"] for f in fields(Effects) if "range" in f.metadata}
SCENE_RANGES = {"response": ("节拍响应", 0., 2.), **RANGES}
COLOR_CONTROLS = ("brightness", "contrast", "saturation")
