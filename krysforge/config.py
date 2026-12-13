"""KrysForge 配置、路径发现与运行环境检查。

本模块不修改 KrystallizeD Audio 原项目，只在运行时把它的源码目录加入
``sys.path``，复用其公开的数据模型与渲染内核。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

APP_NAME = "KrysForge"
APP_TITLE = "KrysForge 模板工坊"
APP_VERSION = "1.0.0"
PACK_FORMAT = "krystallized.template.pack"
PACK_FORMAT_VERSION = 1
PACK_SUFFIX = ".krystpack.zip"
PROJECT_FOLDER = "KrystallizeD-Audio-5.0.0"


def app_home() -> Path:
    """KrysForge 自己的配置目录（不写入原项目）。"""
    override = os.environ.get("KYSFORGE_HOME")
    if override:
        return Path(override).expanduser()
    base = os.environ.get("APPDATA")
    if base:
        return Path(base) / APP_NAME
    return Path.home() / ".krysforge"


def config_path() -> Path:
    return app_home() / "config.json"


def work_dir() -> Path:
    """应用临时目录。默认放在自己的配置目录下，避免受系统 %TEMP% 限制。"""
    override = os.environ.get("KYSFORGE_TEMP")
    root = Path(override).expanduser() if override else app_home() / "tmp"
    try:
        root.mkdir(parents=True, exist_ok=True)
        return root
    except OSError:
        return Path(tempfile.gettempdir())


@contextmanager
def temp_workspace(prefix: str = "krysforge-"):
    """创建应用内临时目录。

    不使用 ``tempfile.mkdtemp``：在部分 Windows 安全策略/沙箱环境中，
    以 0700 创建的目录不允许再创建子目录；这里用普通 mkdir 继承权限。
    """
    root = work_dir()
    path = None
    for _ in range(20):
        candidate = root / f"{prefix}{os.getpid()}-{uuid.uuid4().hex[:10]}"
        try:
            candidate.mkdir()
            path = candidate
            break
        except FileExistsError:
            continue
    if path is None:
        raise OSError("无法创建临时目录。")
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def make_temp_dir(prefix: str = "krysforge-") -> Path:
    root = work_dir()
    path = root / f"{prefix}{os.getpid()}-{uuid.uuid4().hex[:10]}"
    path.mkdir()
    return path


def user_templates_dir() -> Path:
    """KrystallizeD Audio 的“我的模板”目录。

    Qt 的 ``QStandardPaths.AppDataLocation`` 在 Windows 上为
    ``%APPDATA%/<应用名>``；原程序设置了 ``KrystallizeD Audio`` 作为应用名。
    """
    override = os.environ.get("KRYSTALLIZED_TEMPLATES")
    if override:
        return Path(override).expanduser()
    base = os.environ.get("APPDATA")
    if base:
        return Path(base) / "KrystallizeD Audio" / "templates"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "KrystallizeD Audio" / "templates"
    return Path.home() / ".local" / "share" / "KrystallizeD Audio" / "templates"


def _is_project(path: Path) -> bool:
    try:
        return (path / "krystallized" / "layout.py").is_file()
    except OSError:
        return False


def find_project(configured: str | Path | None = None) -> Path | None:
    """按优先级寻找 KrystallizeD Audio 源码目录。"""
    candidates: list[Path] = []
    explicit = os.environ.get("KRYSTALLIZED_SRC")
    if explicit:
        candidates.append(Path(explicit))
    if configured:
        candidates.append(Path(configured))
    here = Path(__file__).resolve()
    for parent in here.parents:
        # 整合版把 krysforge 放在原项目根目录里；优先识别当前目录本身。
        candidates.append(parent)
        candidates.append(parent / PROJECT_FOLDER)
        candidates.append(parent.parent / PROJECT_FOLDER)
    # 常见便携版目录（app/krystallized）
    local = os.environ.get("LOCALAPPDATA")
    if local:
        for name in ("KrystallizeD Audio", "KrystallizeD Audio 5.0"):
            candidates.append(Path(local) / "Programs" / name / "app")
            candidates.append(Path(local) / "Programs" / name)
    seen: set[Path] = set()
    for item in candidates:
        try:
            item = item.expanduser().resolve()
        except OSError:
            continue
        if item in seen:
            continue
        seen.add(item)
        if _is_project(item):
            return item
    return None


@dataclass
class Settings:
    project_dir: str = ""
    templates_dir: str = ""
    preview_width: int = 960
    preview_height: int = 540
    preview_fps: int = 15
    bpm: float = 120.0
    duration: float = 12.0
    last_dir: str = ""
    last_author: str = ""
    recent: list[str] = field(default_factory=list)

    def resolved_project(self) -> Path | None:
        return find_project(self.project_dir or None)

    def resolved_templates(self) -> Path:
        if self.templates_dir:
            return Path(self.templates_dir).expanduser()
        return user_templates_dir()


def load_settings() -> Settings:
    path = config_path()
    data: dict = {}
    try:
        if path.is_file():
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                data = raw
    except (OSError, ValueError):
        data = {}
    settings = Settings()
    for key in settings.__dataclass_fields__:
        if key in data and type(data[key]) is type(getattr(settings, key)):
            setattr(settings, key, data[key])
    if not isinstance(settings.recent, list):
        settings.recent = []
    settings.recent = [str(p) for p in settings.recent if isinstance(p, str)][:12]
    return settings


def save_settings(settings: Settings) -> bool:
    """保存配置。无权限时返回 False，不打断编辑。"""
    path = config_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {key: getattr(settings, key) for key in settings.__dataclass_fields__}
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def add_recent(settings: Settings, path: str | Path) -> None:
    value = str(Path(path).resolve())
    settings.recent = [value] + [p for p in settings.recent if p != value]
    del settings.recent[12:]


def resource_path(*parts: str) -> Path:
    return Path(__file__).resolve().parent.joinpath("assets", *parts)


def friendly_path(path: Path | None) -> str:
    return str(path) if path else "（未找到）"


def python_ok() -> bool:
    return sys.version_info >= (3, 10)
