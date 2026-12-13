"""加载 KrystallizeD Audio 的公开数据模型与渲染内核（只读复用）。

原项目的 ``background.py`` 在模块顶层 ``import cv2``，因此即使只读写模板
也需要 OpenCV。这里给出清晰的依赖提示，而不是让用户看到难以理解的
``ModuleNotFoundError``。
"""
from __future__ import annotations

import importlib
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import PROJECT_FOLDER, find_project


class EngineUnavailable(RuntimeError):
    """缺少原项目源码或渲染依赖。"""


@dataclass(frozen=True)
class Engine:
    root: Path
    layout_mod: Any
    catalog_mod: Any
    composition_mod: Any
    effects_mod: Any
    render_mod: Any
    media_mod: Any
    analysis_mod: Any
    artwork_mod: Any
    rhythm_mod: Any
    beat_grid_mod: Any
    cv2_version: str

    # ---- 数据模型 -----------------------------------------------------
    @property
    def Layout(self):
        return self.layout_mod.Layout

    @property
    def Element(self):
        return self.composition_mod.Element

    @property
    def Keyframe(self):
        return self.composition_mod.Keyframe

    @property
    def Effects(self):
        return self.effects_mod.Effects

    @property
    def Track(self):
        return self.media_mod.Track

    @property
    def Analysis(self):
        return self.analysis_mod.Analysis

    @property
    def Renderer(self):
        return self.render_mod.Renderer

    # ---- 读写 ---------------------------------------------------------
    def load_layout(self, path: str | Path):
        return self.layout_mod.load_layout(Path(path))

    def save_layout(self, layout, path: str | Path) -> None:
        self.layout_mod.save_layout(layout, Path(path))

    # ---- 预设库 -------------------------------------------------------
    def theme_preset(self, key: str = "prism", mode: str = "bars", align: str | None = None):
        return self.layout_mod.theme_preset(key, mode, align)

    def separate(self, layout):
        return self.catalog_mod.separate(layout)

    def recipes(self, kind: str):
        return self.catalog_mod.recipes(kind)

    def make(self, kind: str, style: str | None = None, number: int | None = None, **kwargs):
        return self.catalog_mod.make(kind, style, number, **kwargs)

    def first_mix(self):
        return self.catalog_mod.first_mix()

    def theme_art(self, theme: str):
        return self.artwork_mod.theme_art(theme)

    def landscape(self):
        return self.artwork_mod.landscape()

    # ---- 常量 ---------------------------------------------------------
    @property
    def kinds(self) -> dict[str, str]:
        return self.composition_mod.KINDS

    @property
    def styles(self) -> dict[str, dict[str, str]]:
        return self.composition_mod.STYLES

    @property
    def drivers(self) -> dict[str, str]:
        return self.composition_mod.DRIVERS

    @property
    def targets(self) -> dict[str, str]:
        return self.composition_mod.TARGETS

    @property
    def faces(self) -> dict[str, str]:
        return self.composition_mod.FACES

    @property
    def blends(self) -> dict[str, str]:
        return self.composition_mod.BLENDS

    @property
    def aligns(self) -> dict[str, str]:
        return self.composition_mod.ALIGNS

    @property
    def element_ranges(self) -> dict[str, tuple[float, float]]:
        return self.composition_mod.RANGES

    @property
    def layer_names(self) -> dict[str, str]:
        return self.layout_mod.NAMES

    @property
    def themes(self) -> dict[str, str]:
        return self.effects_mod.THEMES

    @property
    def palettes(self) -> dict[str, str]:
        return self.layout_mod.PALETTES

    @property
    def modes(self) -> dict[str, str]:
        return self.layout_mod.MODES

    @property
    def levels(self) -> dict[str, str]:
        return self.effects_mod.LEVELS

    @property
    def backgrounds(self) -> dict[str, str]:
        return self.effects_mod.BACKGROUNDS

    @property
    def effect_ranges(self) -> dict[str, tuple[str, float, float]]:
        return self.effects_mod.RANGES

    @property
    def scene_ranges(self) -> dict[str, tuple[str, float, float]]:
        return self.effects_mod.SCENE_RANGES

    @property
    def beat_sources(self) -> dict[str, str]:
        return self.rhythm_mod.BEAT_SOURCES

    @property
    def audio_sources(self) -> dict[str, str]:
        return self.rhythm_mod.AUDIO_SOURCES

    @property
    def divisions(self) -> tuple[str, ...]:
        return tuple(self.beat_grid_mod.DIVISIONS)

    @property
    def max_layers(self) -> int:
        return self.composition_mod.MAX_LAYERS


_ENGINE: Engine | None = None
_ENGINE_KEY: str | None = None


def _ensure_vendor() -> None:
    """可选：把 ``vendor/`` 中的依赖加入路径（离线部署用）。"""
    vendor = Path(__file__).resolve().parent.parent / "vendor"
    if vendor.is_dir() and str(vendor) not in sys.path:
        sys.path.insert(0, str(vendor))


def _cv2_version() -> str:
    try:
        import cv2  # noqa: F401
    except ImportError as exc:
        raise EngineUnavailable(
            "缺少 OpenCV，预览和模板读写需要它。\n\n"
            "请在项目目录运行：\n"
            "    python -m pip install -r requirements.txt\n"
            "或只安装：\n"
            "    python -m pip install opencv-python-headless\n\n"
            f"详细信息：{exc}"
        ) from exc
    import cv2

    return str(getattr(cv2, "__version__", "?"))


def load_engine(project_dir: str | Path | None = None, *, force: bool = False) -> Engine:
    """导入原项目模块。同一个进程内按目录缓存。"""
    global _ENGINE, _ENGINE_KEY
    root = find_project(project_dir)
    if root is None:
        raise EngineUnavailable(
            "找不到 KrystallizeD Audio 源码目录。\n\n"
            f"默认应位于本工具旁边：../{PROJECT_FOLDER}\n"
            "也可以在“设置”里指定目录，或设置环境变量 KRYSTALLIZED_SRC。"
        )
    key = str(root)
    if _ENGINE is not None and _ENGINE_KEY == key and not force:
        return _ENGINE
    _ensure_vendor()
    version = _cv2_version()
    if key not in sys.path:
        sys.path.insert(0, key)
    try:
        layout_mod = importlib.import_module("krystallized.layout")
        catalog_mod = importlib.import_module("krystallized.catalog")
        composition_mod = importlib.import_module("krystallized.composition")
        effects_mod = importlib.import_module("krystallized.effects")
        render_mod = importlib.import_module("krystallized.render")
        media_mod = importlib.import_module("krystallized.media")
        analysis_mod = importlib.import_module("krystallized.analysis")
        artwork_mod = importlib.import_module("krystallized.artwork")
        rhythm_mod = importlib.import_module("krystallized.rhythm")
        beat_grid_mod = importlib.import_module("krystallized.beat_grid")
    except ImportError as exc:
        raise EngineUnavailable(
            f"加载 KrystallizeD Audio 模块失败：{exc}\n\n"
            "请确认目录里包含完整的 krystallized 包，且已安装 requirements.txt 中的依赖。"
        ) from exc
    _ENGINE = Engine(
        root=root,
        layout_mod=layout_mod,
        catalog_mod=catalog_mod,
        composition_mod=composition_mod,
        effects_mod=effects_mod,
        render_mod=render_mod,
        media_mod=media_mod,
        analysis_mod=analysis_mod,
        artwork_mod=artwork_mod,
        rhythm_mod=rhythm_mod,
        beat_grid_mod=beat_grid_mod,
        cv2_version=version,
    )
    _ENGINE_KEY = key
    return _ENGINE


def probe_environment(project_dir: str | Path | None = None) -> dict[str, object]:
    """设置页与 doctor 命令使用的最小自检。"""
    info: dict[str, object] = {
        "python": sys.version.split()[0],
        "cv2": None,
        "project": None,
        "error": None,
    }
    try:
        import cv2

        info["cv2"] = getattr(cv2, "__version__", "?")
    except ImportError:
        pass
    try:
        engine = load_engine(project_dir)
        info["project"] = str(engine.root)
        info["max_layers"] = engine.max_layers
    except EngineUnavailable as exc:
        info["error"] = str(exc)
    return info
