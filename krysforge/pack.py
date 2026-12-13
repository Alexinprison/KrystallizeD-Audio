"""KrystallizeD 模板 ZIP 包：读取、校验、安装、导出。

包结构（v1）::

    manifest.json          模板名、作者、说明等元数据
    template.json          KrystallizeD Audio 版本 4 模板
    preview.png            预览图（可选，导入时缺失会自动生成）
    assets/...             图片/视频等素材，模板中以相对路径引用

同时兼容没有 manifest.json 的“普通压缩包”：只要包内有一份可加载的
模板 JSON 和它引用的素材，就会按文件名生成元数据。
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import shutil
import time
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from PIL import Image

from .compat import Engine
from .config import (APP_VERSION, PACK_FORMAT, PACK_FORMAT_VERSION, app_home,
                     make_temp_dir, temp_workspace, work_dir)
from .renderer import PreviewSession

MANIFEST_NAME = "manifest.json"
MAX_PACK_BYTES = 128 * 1024 * 1024
MAX_TOTAL_BYTES = 256 * 1024 * 1024
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_ENTRIES = 400
MAX_TEMPLATE_BYTES = 8 * 1024 * 1024
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")
PREVIEW_SUFFIXES = IMAGE_SUFFIXES
VIDEO_SUFFIXES = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".mpg", ".mpeg")
ASSET_SUFFIXES = IMAGE_SUFFIXES + VIDEO_SUFFIXES
INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
RESERVED_NAMES = {
    "con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}


class PackError(ValueError):
    """ZIP 模板包不合法。"""


@dataclass
class PackSummary:
    path: Path
    name: str
    version: str
    author: str
    description: str
    tags: list[str]
    layer_count: int
    native_count: int
    asset_count: int
    preview: Image.Image | None
    manifest: dict
    warnings: list[str] = field(default_factory=list)
    legacy: bool = False


@dataclass
class InstallResult:
    name: str
    slug: str
    json_path: Path
    assets_dir: Path | None
    preview_path: Path | None
    replaced: bool = False
    warnings: list[str] = field(default_factory=list)
    demo_title: str = ""
    demo_artist: str = ""
    demo_bpm: float = 0.0
    demo_duration: float = 0.0


# ----------------------------------------------------------------------
# 路径与名称
# ----------------------------------------------------------------------
def safe_slug(name: str, fallback: str = "template") -> str:
    value = INVALID_CHARS.sub("_", str(name or ""))
    value = re.sub(r"\s+", " ", value).strip(" .")
    if not value:
        value = fallback
    if value.split(".")[0].lower() in RESERVED_NAMES:
        value = "_" + value
    return value[:64]


def _archive_title(path: Path) -> str:
    name = path.name
    lowered = name.casefold()
    for suffix in (".krystpack.zip", ".zip"):
        if lowered.endswith(suffix):
            name = name[: -len(suffix)]
            break
    return name.strip(" .") or path.stem


def safe_filename(name: str, fallback: str = "asset") -> str:
    stem = Path(str(name)).stem
    suffix = Path(str(name)).suffix.lower()
    if suffix not in ASSET_SUFFIXES:
        suffix = ".bin"
    base = INVALID_CHARS.sub("_", stem).strip(" .")[:80] or fallback
    return f"{base}{suffix}"


def _member_parts(name: str) -> tuple[str, ...]:
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise PackError(f"压缩包内路径不合法：{name}")
    parts = PurePosixPath(normalized).parts
    if any(part in ("..", "") for part in parts):
        raise PackError(f"压缩包内路径试图跳出目录：{name}")
    return tuple(part for part in parts if part != ".")


def _inside(root: Path, path: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (OSError, ValueError):
        return False


# ----------------------------------------------------------------------
# 解压
# ----------------------------------------------------------------------
def _validate_zip(path: Path) -> list[zipfile.ZipInfo]:
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise PackError(f"无法读取文件：{path}") from exc
    if size > MAX_PACK_BYTES:
        raise PackError(f"压缩包超过 {MAX_PACK_BYTES // 1024 // 1024} MB 上限。")
    try:
        with zipfile.ZipFile(path) as zf:
            infos = [i for i in zf.infolist() if not i.is_dir()]
    except (OSError, zipfile.BadZipFile) as exc:
        raise PackError("不是有效的 ZIP 文件，或文件已损坏。") from exc
    if not infos:
        raise PackError("压缩包是空的。")
    if len(infos) > MAX_ENTRIES:
        raise PackError(f"压缩包文件数超过 {MAX_ENTRIES} 个上限。")
    total = 0
    seen: set[str] = set()
    cleaned: list[zipfile.ZipInfo] = []
    for info in infos:
        parts = _member_parts(info.filename)
        if not parts:
            continue
        if info.flag_bits & 0x1:
            raise PackError("不支持加密的 ZIP 模板包。")
        mode = (info.external_attr >> 16) & 0o170000
        if mode == 0o120000:
            raise PackError("压缩包内不允许符号链接。")
        if info.file_size > MAX_FILE_BYTES:
            raise PackError(f"单个文件过大：{info.filename}")
        total += info.file_size
        if total > MAX_TOTAL_BYTES:
            raise PackError("解压后总大小超过上限。")
        key = "/".join(parts).casefold()
        if key in seen:
            raise PackError(f"压缩包内有重复文件：{info.filename}")
        seen.add(key)
        cleaned.append(info)
    return cleaned


def _extract(path: Path, destination: Path, infos: list[zipfile.ZipInfo]) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    root = destination.resolve()
    with zipfile.ZipFile(path) as zf:
        for info in infos:
            parts = _member_parts(info.filename)
            if not parts or parts[0] == "__MACOSX":
                continue
            target = destination.joinpath(*parts)
            if not _inside(root, target):
                raise PackError(f"压缩包内路径不合法：{info.filename}")
            target.parent.mkdir(parents=True, exist_ok=True)
            written = 0
            with zf.open(info) as src, open(target, "wb") as dst:
                while True:
                    chunk = src.read(1 << 20)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > info.file_size + 1:
                        raise PackError(f"文件大小与压缩包头不一致：{info.filename}")
                    dst.write(chunk)
            if written > MAX_FILE_BYTES:
                raise PackError(f"单个文件过大：{info.filename}")


# ----------------------------------------------------------------------
# 读取与校验
# ----------------------------------------------------------------------
def _read_json(path: Path, limit: int = MAX_TEMPLATE_BYTES) -> dict:
    try:
        if path.stat().st_size > limit:
            raise PackError(f"文件过大：{path.name}")
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except PackError:
        raise
    except (OSError, ValueError) as exc:
        raise PackError(f"JSON 无法读取：{path.name}") from exc
    if not isinstance(data, dict):
        raise PackError(f"JSON 顶层必须是对象：{path.name}")
    return data


def _find_preview(folder: Path, manifest: dict) -> Path | None:
    declared = manifest.get("preview")
    if isinstance(declared, str) and declared.strip():
        candidate = folder / declared
        if _inside(folder, candidate) and candidate.is_file():
            return candidate
    preferred = {"preview.png", "thumbnail.png", "cover.png", "preview.jpg", "preview.jpeg"}
    for item in sorted(folder.rglob("*")):
        if item.is_file() and item.name.casefold() in preferred:
            return item
    return None


def _load_preview(path: Path | None) -> Image.Image | None:
    if path is None:
        return None
    try:
        with Image.open(path) as image:
            image = image.convert("RGB")
            image.thumbnail((640, 360), Image.Resampling.LANCZOS)
            return image.copy()
    except (OSError, ValueError):
        return None


def _manifest_of(folder: Path, engine: Engine, archive_name: str = ""
                 ) -> tuple[dict, Path, bool, list[str]]:
    warnings: list[str] = []
    manifest_path = folder / MANIFEST_NAME
    if manifest_path.is_file():
        manifest = _read_json(manifest_path)
        if manifest.get("format") not in (None, PACK_FORMAT):
            raise PackError(f"不支持的模板包类型：{manifest.get('format')}")
        version = manifest.get("format_version", 1)
        if type(version) is not int or version > PACK_FORMAT_VERSION:
            raise PackError("模板包版本过新，请升级 KrysForge。")
        template_rel = manifest.get("template")
        if not isinstance(template_rel, str) or not template_rel.strip():
            raise PackError("manifest.json 缺少 template 字段。")
        template_path = folder / template_rel
        if not _inside(folder, template_path) or not template_path.is_file():
            raise PackError(f"模板文件不存在：{template_rel}")
        if not isinstance(manifest.get("name"), str) or not manifest["name"].strip():
            manifest["name"] = template_path.stem
            warnings.append("manifest 缺少模板名称，已使用文件名。")
        if not isinstance(manifest.get("assets", []), list):
            manifest["assets"] = []
        return manifest, template_path, False, warnings

    # 兼容普通 ZIP：按层级从浅到深寻找第一份能加载的模板 JSON。
    candidates = [p for p in sorted(folder.rglob("*.json"))
                  if p.name.casefold() != MANIFEST_NAME.casefold()]
    candidates.sort(key=lambda p: (len(p.relative_to(folder).parts), str(p).casefold()))
    loaded: tuple[Path, object] | None = None
    errors: list[str] = []
    for candidate in candidates:
        try:
            scene = engine.load_layout(candidate)
        except (OSError, ValueError) as exc:
            errors.append(f"{candidate.name}: {exc}")
            continue
        loaded = (candidate, scene)
        break
    if loaded is None:
        detail = "\n".join(errors[:3])
        raise PackError("压缩包里没有可用的模板 JSON。\n" + detail)
    template_path, _scene = loaded
    warnings.append("未找到 manifest.json，已按普通模板压缩包导入。")
    name = template_path.stem
    if name.casefold() in ("template", "layout", "new template") and archive_name:
        name = archive_name
    manifest = {
        "format": PACK_FORMAT,
        "format_version": PACK_FORMAT_VERSION,
        "name": name,
        "version": "1.0.0",
        "author": "",
        "description": "",
        "tags": [],
        "template": template_path.relative_to(folder).as_posix(),
        "preview": "",
        "assets": [],
        "app": {"name": "KrystallizeD Audio", "schema": 4, "minimum": "5.0.0"},
        "created_with": "未知来源（普通 ZIP）",
    }
    return manifest, template_path, True, warnings


def _resolve_asset(raw: str | Path, folder: Path) -> Path:
    path = Path(raw)
    if not path.is_absolute():
        path = folder / path
    if not _inside(folder, path):
        raise PackError(f"模板引用了压缩包之外的素材：{raw}")
    return path


def _asset_paths(layout) -> list[str]:
    found: list[str] = []
    if layout.fx.image and layout.fx.background in ("image", "video"):
        found.append(layout.fx.image)
    for element in layout.composition or ():
        if element.image:
            found.append(element.image)
    unique: list[str] = []
    seen: set[str] = set()
    for path in found:
        key = os.path.normcase(os.path.abspath(path))
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def _validate_assets(layout, folder: Path) -> None:
    for raw in _asset_paths(layout):
        path = _resolve_asset(raw, folder)
        if not path.is_file():
            raise PackError(f"模板引用的素材不存在：{raw}")
        if path.suffix.lower() not in ASSET_SUFFIXES:
            raise PackError(f"不支持的素材格式：{path.name}")


def _engine_required() -> Engine:
    from .compat import load_engine

    return load_engine()


def _load_layout(engine: Engine, path: Path):
    try:
        return engine.load_layout(path)
    except (OSError, ValueError) as exc:
        raise PackError(f"模板 JSON 无效：{exc}") from exc


@contextmanager
def opened_pack(path: str | Path):
    """解压到临时目录并返回 ``(manifest, template_path, layout, folder, warnings, legacy)``。"""
    path = Path(path).expanduser().resolve()
    infos = _validate_zip(path)
    with temp_workspace("krysforge-pack-") as tmp:
        folder = Path(tmp)
        _extract(path, folder, infos)
        engine = _engine_required()
        manifest, template_path, legacy, warnings = _manifest_of(
            folder, engine, _archive_title(path))
        layout = _load_layout(engine, template_path)
        _validate_assets(layout, folder)
        yield manifest, template_path, layout, folder, warnings, legacy


def inspect_pack(path: str | Path) -> PackSummary:
    """读取并校验模板包，供导入对话框展示。"""
    path = Path(path).expanduser().resolve()
    with opened_pack(path) as (manifest, template_path, layout, folder, warnings, legacy):
        preview = _load_preview(_find_preview(folder, manifest))
        return PackSummary(
            path=path,
            name=str(manifest.get("name") or template_path.stem),
            version=str(manifest.get("version") or "1.0.0"),
            author=str(manifest.get("author") or ""),
            description=str(manifest.get("description") or ""),
            tags=[str(t) for t in manifest.get("tags", []) if isinstance(t, (str, int))],
            layer_count=len(layout.composition or ()),
            native_count=sum(1 for e in layout.composition or () if e.native),
            asset_count=len(_asset_paths(layout)),
            preview=preview,
            manifest=manifest,
            warnings=warnings,
            legacy=legacy,
        )


# ----------------------------------------------------------------------
# 安装到 KrystallizeD Audio
# ----------------------------------------------------------------------
def default_workspace_dir() -> Path:
    return app_home() / "workspace"


def _unique_slug(target_dir: Path, name: str, replace: bool) -> tuple[str, Path]:
    slug = safe_slug(name)
    base = slug
    counter = 2
    json_path = target_dir / f"{slug}.json"
    while json_path.exists() and not replace:
        slug = f"{base} ({counter})"
        json_path = target_dir / f"{slug}.json"
        counter += 1
    return slug, json_path


def _copy_assets(layout, folder: Path, assets_dir: Path) -> dict[str, Path]:
    copied: dict[str, Path] = {}
    used: set[str] = set()
    for raw in _asset_paths(layout):
        source_path = _resolve_asset(raw, folder)
        key = str(source_path.resolve())
        if key in copied:
            continue
        filename = safe_filename(source_path.name)
        stem, suffix = Path(filename).stem, Path(filename).suffix
        index = 2
        while filename.casefold() in used:
            filename = f"{stem}-{index}{suffix}"
            index += 1
        used.add(filename.casefold())
        assets_dir.mkdir(parents=True, exist_ok=True)
        destination = assets_dir / filename
        shutil.copy2(source_path, destination)
        copied[key] = destination
    for element in layout.composition or ():
        if element.image:
            element.image = str(copied[str(_resolve_asset(element.image, folder).resolve())])
    if layout.fx.image and layout.fx.background in ("image", "video"):
        key = str(_resolve_asset(layout.fx.image, folder).resolve())
        if key in copied:
            layout.fx.image = str(copied[key])
    return copied


def install_pack(path: str | Path, target_dir: str | Path, *, replace: bool = False,
                 generate_preview: bool = True) -> InstallResult:
    """解压、校验并安装为 KrystallizeD 可直接读取的模板。"""
    path = Path(path).expanduser().resolve()
    target_dir = Path(target_dir).expanduser()
    target_dir.mkdir(parents=True, exist_ok=True)
    infos = _validate_zip(path)
    engine = _engine_required()
    with temp_workspace("krysforge-install-") as tmp:
        folder = Path(tmp)
        _extract(path, folder, infos)
        manifest, template_path, legacy, warnings = _manifest_of(
            folder, engine, _archive_title(path))
        layout = _load_layout(engine, template_path)
        _validate_assets(layout, folder)
        preview = _find_preview(folder, manifest)
        name = str(manifest.get("name") or template_path.stem)
        slug, json_path = _unique_slug(target_dir, name, replace)
        assets_dir = target_dir / f"{slug}.assets"
        preview_path = target_dir / f"{slug}.preview.png"
        if replace:
            json_path.unlink(missing_ok=True)
            shutil.rmtree(assets_dir, ignore_errors=True)
            preview_path.unlink(missing_ok=True)
        try:
            _copy_assets(layout, folder, assets_dir)
            engine.save_layout(layout, json_path)
            if preview is not None:
                try:
                    with Image.open(preview) as image:
                        image.convert("RGB").save(preview_path, "PNG")
                except (OSError, ValueError):
                    preview = None
            if preview is None and generate_preview:
                _render_preview(engine, layout, preview_path)
            _register_install(name=slug, source=path, json_path=json_path,
                              assets_dir=assets_dir if assets_dir.is_dir() else None,
                              preview_path=preview_path if preview_path.is_file() else None,
                              manifest=manifest, legacy=legacy)
        except Exception:
            for artifact in (json_path, preview_path):
                try:
                    artifact.unlink(missing_ok=True)
                except OSError:
                    pass
            shutil.rmtree(assets_dir, ignore_errors=True)
            raise
        demo = manifest.get("demo") if isinstance(manifest.get("demo"), dict) else {}
        return InstallResult(
            name=slug,
            slug=slug,
            json_path=json_path,
            assets_dir=assets_dir if assets_dir.is_dir() else None,
            preview_path=preview_path if preview_path.is_file() else None,
            replaced=replace,
            warnings=warnings,
            demo_title=str(demo.get("title") or ""),
            demo_artist=str(demo.get("artist") or ""),
            demo_bpm=float(demo.get("bpm") or 0),
            demo_duration=float(demo.get("duration") or 0),
        )


def _render_preview(engine: Engine, layout, destination: Path, *, bpm: float = 120.0,
                    duration: float = 12.0) -> None:
    try:
        session = PreviewSession(engine, layout, size=(960, 540), bpm=bpm, duration=duration,
                                 title="YOUR SOUND", artist="KrysForge")
        try:
            image = session.render_size(max(0.1, duration * 0.35), (1280, 720))
            image.save(destination, "PNG")
        finally:
            session.close()
    except Exception:
        # 预览图不是安装的必要条件。
        pass


def install_template_json(source: str | Path, target_dir: str | Path, *,
                          name: str | None = None, replace: bool = False,
                          generate_preview: bool = True) -> InstallResult:
    """把单个模板 JSON 及其同目录素材安装到模板目录。"""
    source = Path(source).expanduser().resolve()
    target_dir = Path(target_dir).expanduser()
    target_dir.mkdir(parents=True, exist_ok=True)
    engine = _engine_required()
    layout = _load_layout(engine, source)
    title = name or source.stem
    slug, json_path = _unique_slug(target_dir, title, replace)
    assets_dir = target_dir / f"{slug}.assets"
    preview_path = target_dir / f"{slug}.preview.png"
    if replace:
        json_path.unlink(missing_ok=True)
        shutil.rmtree(assets_dir, ignore_errors=True)
        preview_path.unlink(missing_ok=True)
    copied: dict[str, Path] = {}
    used: set[str] = set()
    try:
        for raw in _asset_paths(layout):
            path = Path(raw)
            if not path.is_absolute():
                path = source.parent / path
            key = str(path.resolve())
            if key in copied:
                continue
            filename = safe_filename(path.name)
            stem, suffix = Path(filename).stem, Path(filename).suffix
            index = 2
            while filename.casefold() in used:
                filename = f"{stem}-{index}{suffix}"
                index += 1
            used.add(filename.casefold())
            assets_dir.mkdir(parents=True, exist_ok=True)
            destination = assets_dir / filename
            shutil.copy2(path, destination)
            copied[key] = destination
        for element in layout.composition or ():
            if element.image:
                element.image = str(copied[str(Path(element.image).resolve())])
        if layout.fx.image and layout.fx.background in ("image", "video"):
            layout.fx.image = str(copied[str(Path(layout.fx.image).resolve())])
        engine.save_layout(layout, json_path)
        if generate_preview:
            _render_preview(engine, layout, preview_path)
        _register_install(name=slug, source=source, json_path=json_path,
                          assets_dir=assets_dir if assets_dir.is_dir() else None,
                          preview_path=preview_path if preview_path.is_file() else None,
                          manifest={"name": slug, "author": "", "description": ""},
                          legacy=False)
    except Exception:
        for artifact in (json_path, preview_path):
            try:
                artifact.unlink(missing_ok=True)
            except OSError:
                pass
        shutil.rmtree(assets_dir, ignore_errors=True)
        raise
    return InstallResult(name=slug, slug=slug, json_path=json_path,
                         assets_dir=assets_dir if assets_dir.is_dir() else None,
                         preview_path=preview_path if preview_path.is_file() else None,
                         replaced=replace)


# ----------------------------------------------------------------------
# 已安装登记
# ----------------------------------------------------------------------
def _registry_path() -> Path:
    return app_home() / "installed.json"


def read_registry() -> list[dict]:
    path = _registry_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
    except (OSError, ValueError):
        pass
    return []


def _register_install(*, name: str, source: Path, json_path: Path, assets_dir: Path | None,
                      preview_path: Path | None, manifest: dict, legacy: bool) -> None:
    json_key = str(json_path.resolve()).casefold()
    entries = [item for item in read_registry()
               if str(item.get("json", "")).casefold() != json_key]
    entries.append({
        "name": name,
        "json": str(json_path.resolve()),
        "assets": str(assets_dir.resolve()) if assets_dir else "",
        "preview": str(preview_path.resolve()) if preview_path else "",
        "source": str(source),
        "installed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "version": str(manifest.get("version") or "1.0.0"),
        "author": str(manifest.get("author") or ""),
        "description": str(manifest.get("description") or ""),
        "legacy": bool(legacy),
    })
    path = _registry_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def scan_templates(templates_dir: str | Path) -> list[dict]:
    """扫描模板目录，合并登记信息与预览图。"""
    folder = Path(templates_dir).expanduser().resolve()
    registry = {str(Path(item.get("json", "")).resolve()).casefold(): item
                for item in read_registry() if item.get("json")}
    result: list[dict] = []
    if not folder.is_dir():
        return result
    for json_path in sorted(folder.glob("*.json"), key=lambda p: p.name.casefold()):
        stem = json_path.stem
        preview = folder / f"{stem}.preview.png"
        meta = registry.get(str(json_path.resolve()).casefold(), {})
        result.append({
            "name": stem,
            "json": json_path,
            "preview": preview if preview.is_file() else None,
            "author": meta.get("author", ""),
            "description": meta.get("description", ""),
            "version": meta.get("version", ""),
            "installed": bool(meta),
        })
    return result


def uninstall(slug_or_json: str | Path, templates_dir: str | Path) -> bool:
    folder = Path(templates_dir).expanduser().resolve()
    try:
        json_path = Path(slug_or_json)
        if json_path.suffix != ".json":
            json_path = folder / f"{slug_or_json}.json"
        elif not json_path.is_absolute():
            json_path = folder / json_path
    except (OSError, TypeError):
        return False
    if not _inside(folder, json_path) or not json_path.is_file():
        return False
    stem = json_path.stem
    try:
        json_path.unlink()
    except OSError:
        return False
    for suffix in (".assets", ".preview.png"):
        target = folder / f"{stem}{suffix}"
        if target.is_dir():
            shutil.rmtree(target, ignore_errors=True)
        elif target.is_file():
            target.unlink(missing_ok=True)
    json_key = str(json_path.resolve()).casefold()
    entries = [item for item in read_registry()
               if str(Path(item.get("json", "")).resolve()).casefold() != json_key]
    try:
        _registry_path().write_text(json.dumps(entries, ensure_ascii=False, indent=2),
                                    encoding="utf-8")
    except OSError:
        pass
    return True


# ----------------------------------------------------------------------
# 导出
# ----------------------------------------------------------------------
def export_pack(layout, destination: str | Path, engine: Engine, *, name: str,
                author: str = "", description: str = "", version: str = "1.0.0",
                tags: list[str] | None = None, preview_time: float = 4.0,
                bpm: float = 120.0, duration: float = 12.0,
                demo_title: str = "YOUR SOUND", demo_artist: str = "KrysForge") -> Path:
    """把当前 Layout 打包成可分发的 ZIP。"""
    destination = Path(destination).expanduser()
    if destination.suffix.lower() != ".zip":
        destination = destination.with_suffix(".zip")
    destination.parent.mkdir(parents=True, exist_ok=True)
    work = make_temp_dir("krysforge-export-")
    try:
        assets_dir = work / "assets"
        assets_dir.mkdir()
        scene = copy.deepcopy(layout)
        copied: dict[str, Path] = {}
        used: set[str] = set()

        def copy_asset(raw: str) -> str:
            source = Path(raw)
            key = str(source.resolve())
            if key in copied:
                return str(copied[key])
            filename = safe_filename(source.name)
            stem, suffix = Path(filename).stem, Path(filename).suffix
            index = 2
            while filename.casefold() in used:
                filename = f"{stem}-{index}{suffix}"
                index += 1
            used.add(filename.casefold())
            target = assets_dir / filename
            shutil.copy2(source, target)
            copied[key] = target
            return str(target)

        for element in scene.composition or ():
            if element.image:
                element.image = copy_asset(element.image)
        if scene.fx.image and scene.fx.background in ("image", "video"):
            scene.fx.image = copy_asset(scene.fx.image)
        template_path = work / "template.json"
        engine.save_layout(scene, template_path)
        preview = _render_pack_preview(engine, scene, preview_time, bpm, duration,
                                       demo_title, demo_artist)
        if preview is not None:
            preview.save(work / "preview.png", "PNG")
        manifest = {
            "format": PACK_FORMAT,
            "format_version": PACK_FORMAT_VERSION,
            "name": str(name or "未命名模板")[:80],
            "version": str(version or "1.0.0")[:20],
            "author": str(author or "")[:80],
            "description": str(description or "")[:2000],
            "tags": [str(t)[:24] for t in (tags or [])][:12],
            "created_with": f"KrysForge {APP_VERSION}",
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "template": "template.json",
            "preview": "preview.png" if preview is not None else "",
            "assets": [f"assets/{p.name}" for p in sorted(assets_dir.glob("*"))],
            "app": {"name": "KrystallizeD Audio", "schema": 4, "minimum": "5.0.0"},
            "demo": {"title": demo_title, "artist": demo_artist,
                     "bpm": bpm, "duration": duration},
        }
        manifest["checksums"] = _checksums(work, manifest)
        (work / MANIFEST_NAME).write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
        _write_zip(work, destination, manifest)
        return destination
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _checksums(work: Path, manifest: dict) -> dict[str, str]:
    result = {}
    relative = manifest.get("template", "template.json")
    path = work / relative
    if path.is_file():
        result[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def _write_zip(work: Path, destination: Path, manifest: dict) -> None:
    files = [MANIFEST_NAME]
    if manifest.get("template"):
        files.append(manifest["template"])
    if manifest.get("preview"):
        files.append(manifest["preview"])
    files.extend(manifest.get("assets", []))
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for relative in files:
            path = work / relative
            if not path.is_file():
                continue
            info = zipfile.ZipInfo(relative, date_time=(2024, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            with open(path, "rb") as src:
                zf.writestr(info, src.read())
    if destination.stat().st_size > MAX_PACK_BYTES:
        destination.unlink(missing_ok=True)
        raise PackError("导出的模板包超过 128 MB，请压缩素材或精简关键帧。")


def _render_pack_preview(engine: Engine, layout, at: float, bpm: float, duration: float,
                         title: str, artist: str) -> Image.Image | None:
    try:
        session = PreviewSession(engine, layout, size=(960, 540), bpm=bpm,
                                 duration=duration, title=title, artist=artist)
        try:
            return session.render_size(max(0.1, min(at, duration - .01)), (1280, 720))
        finally:
            session.close()
    except Exception:
        return None


# ----------------------------------------------------------------------
# 便捷函数
# ----------------------------------------------------------------------
def pack_extension_filter() -> str:
    return "KrystallizeD 模板包 (*.zip;*.krystpack.zip)|*.zip;*.krystpack.zip|所有文件 (*.*)|*.*"


def default_pack_name(name: str) -> str:
    return f"{safe_slug(name)}.krystpack.zip"


def pack_fingerprint(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()[:16]
