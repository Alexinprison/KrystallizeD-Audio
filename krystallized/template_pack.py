"""Single-template ZIP exchange, compatible with RtTriangleQwQ's KrysForge format 1."""
from __future__ import annotations

from contextlib import ExitStack
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import stat
import tempfile
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
import zlib

from PIL import Image

from .background import MEDIA, VIDEO_EXTENSIONS, protect_media
from .composition import MAX_LAYERS
from .layout import Layout, load_layout, save_layout

_FORMAT = "krystallized.template.pack"
_MIB = 1024 * 1024
_ZIP_LIMIT, _TOTAL_LIMIT, _FILE_LIMIT = 128 * _MIB, 256 * _MIB, 64 * _MIB
_IMAGE = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")
_FONTS = ("title_font", "artist_font")
_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_DEVICE = re.compile(r"(?i)^(con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³]) *(\.|$)")


@dataclass(frozen=True)
class PackInfo:
    name: str
    author: str
    assets: int
    preview: bytes | None
    fonts_omitted: bool


def _label(text):
    # Some third-party templates use a full filename as their display name.
    text = text.strip()
    path = PureWindowsPath(text)
    if path.anchor or text.startswith(("~/", "~\\", "../", "..\\", "./", ".\\")) or text.lower().startswith("file:"):
        return path.name
    return text


def _stem(name):
    # Reserve room for a numeric suffix and .preview.png on byte-limited disks.
    short = _label(name)[:70].encode("utf-8")[:210].decode("utf-8", "ignore")
    value = _INVALID.sub("_", short).strip(" .") or "新模板"
    if _DEVICE.match(value) or value.startswith("~"):
        value = "_" + value
    return value


def _available(folder, name):
    taken = {p.name.casefold() for p in folder.iterdir()}
    stem, number = name, 1
    while any((stem + ext).casefold() in taken for ext in (".json", ".assets", ".preview.png")):
        number += 1
        stem = f"{name} ({number})"
    return stem


def _key(name):
    """Archive paths are lookup keys only. Never pass one to the filesystem."""
    if not isinstance(name, str) or not name or len(name) > 4096:
        raise ValueError("模板包路径无效。")
    name = name.replace("\\", "/")
    for part in name.split("/"):
        if (not part or part.endswith((".", " ")) or _DEVICE.match(part)
                or _INVALID.search(part) or part.startswith("~")):
            raise ValueError("模板包仅允许包内的相对路径，请检查文件名和素材引用。")
    return name.casefold()


def _members(archive):
    entries = archive.infolist()
    if len(entries) > 400 or sum(x.file_size for x in entries) > _TOTAL_LIMIT:
        raise ValueError("模板包最多含 400 项，展开后不能超过 256 MiB。")
    files = {}
    seen = set()
    for item in entries:
        if item.file_size > _FILE_LIMIT:
            raise ValueError("模板包内每个文件不能超过 64 MiB。")
        directory = item.is_dir()
        key = _key(item.orig_filename.removesuffix("/") if directory else item.orig_filename)
        kind = stat.S_IFMT(item.external_attr >> 16)
        if (kind and kind != (stat.S_IFDIR if directory else stat.S_IFREG)
                or item.external_attr & 0x400 or item.flag_bits & 1
                or item.compress_type not in (ZIP_STORED, ZIP_DEFLATED)):
            raise ValueError("不支持链接、加密文件或非常规 ZIP 条目。")
        if key in seen:
            raise ValueError("模板包中有重名条目。")
        seen.add(key)
        if directory or key.startswith("__macosx/") or key.rsplit("/", 1)[-1] == ".ds_store":
            continue
        if not key.endswith((".json", ".txt", ".md") + _IMAGE + VIDEO_EXTENSIONS):
            raise ValueError("模板包内只允许模板、说明、图片和视频文件。")
        files[key] = item
    return files


def _object(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("模板包 JSON 中有重复字段。")
    return value


def _json(archive, item, limit=8_000_000, checksum=None):
    if item.file_size > limit:
        raise ValueError("模板 JSON 或清单过大。")
    data = archive.read(item)
    if checksum is not None and hashlib.sha256(data).hexdigest() != checksum:
        raise ValueError("模板 JSON 校验失败，请重新获取模板包。")
    value = json.loads(data.decode("utf-8-sig"), object_pairs_hook=_object)
    if not isinstance(value, dict):
        raise ValueError("模板或清单格式错误。")
    return value


def _thumbnail(image):
    thumb = image.copy()
    thumb.thumbnail((640, 360), Image.Resampling.LANCZOS)
    png = io.BytesIO()
    thumb = thumb.convert("RGB")
    thumb.info.clear()
    thumb.save(png, "PNG")
    return png.getvalue()


def _image(source, preview=False):
    try:
        with Image.open(source, formats=("PNG", "JPEG", "WEBP", "BMP", "GIF")) as image:
            if image.width * image.height > (16_000_000 if preview else 40_000_000):
                raise ValueError("模板包图片分辨率过高，请缩小后重试。")
            if preview:
                return _thumbnail(image)
            image.load()
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("无法读取模板包图片，请检查格式和尺寸。") from exc


def _read(archive, path, stage, folder):
    files = _members(archive)
    manifests = [k for k in files if PurePosixPath(k).name == "manifest.json"]
    candidates = [k for k in files if k.endswith(".json") and k not in manifests]
    if len(manifests) > 1 or len(candidates) != 1:
        raise ValueError("一个 ZIP 只能包含一份模板 JSON 和可选的 manifest.json。")
    template = candidates[0]
    parent = PurePosixPath(manifests[0] if manifests else template).parent
    manifest, checksum = {}, None
    if manifests:
        manifest = _json(archive, files[manifests[0]], _MIB)
        version = manifest.get("format_version", 1)
        if manifest.get("format", _FORMAT) != _FORMAT or type(version) is not int or version != 1:
            raise ValueError("不支持的模板包格式或版本。")
        target = manifest.get("template")
        if str(parent / _key(target)) != template:
            raise ValueError("清单中指定的模板不存在。")
        declared_assets = manifest.get("assets", [])
        if not isinstance(declared_assets, list) or any(
                str(parent / _key(k)) not in files for k in declared_assets):
            raise ValueError("清单中的素材路径无效或文件缺失。")
        hashes = manifest.get("checksums", {})
        if not isinstance(hashes, dict):
            raise ValueError("模板包校验清单无效。")
        checksum = hashes.get(target)
    name = PurePosixPath(files[template].filename).stem
    if name.casefold() in ("template", "layout"):
        name = path.stem.removesuffix(".krystpack")
    name, author = manifest.get("name") or name, manifest.get("author", "")
    if not isinstance(name, str) or not isinstance(author, str):
        raise ValueError("模板名称和作者必须是文字。")
    name = _stem(name)
    if folder is not None:
        name = _available(folder, name)

    # Rewrite *all* externally resolved fields before calling the normal loader:
    # it opens media, expands user paths and validates fonts during parsing.
    data = _json(archive, files[template], checksum=checksum)
    fx, layers = data.get("fx", {}), data.get("composition", [])
    if not isinstance(fx, dict) or not isinstance(layers, list) or len(layers) > MAX_LAYERS:
        raise ValueError("模板包中的场景或图层格式无效。")
    omitted = bool(manifest.get("fonts_omitted") or any(fx.get(k) for k in _FONTS))
    for key in _FONTS:
        fx.pop(key, None)
    media = {}
    for node in (fx, *layers):
        if not isinstance(node, dict):
            raise ValueError("模板包图层无效。")
        raw = node.get("image", "")
        if raw == "":
            continue
        key = str(PurePosixPath(template).parent / _key(raw))
        ext = PurePosixPath(key).suffix
        if key not in files or ext not in _IMAGE + VIDEO_EXTENSIONS:
            raise ValueError("模板引用的图片或视频不在包内，或格式不受支持。")
        if ext in VIDEO_EXTENSIONS and not (
                node is fx and fx.get("background") == "video"
                or node is not fx and node.get("kind") == "background" and node.get("style") != "image"):
            raise ValueError("只有视频背景可以使用视频素材。")
        node["image"] = media.setdefault(key, f"{name}.assets/{len(media)+1:03}{ext}")

    preview = None
    declared = manifest.get("preview")
    thumb = str(parent / (_key(declared) if declared else "preview.png"))
    if declared or thumb in files:
        if thumb not in files or not thumb.endswith(_IMAGE) or files[thumb].file_size > 8 * _MIB:
            raise ValueError("模板包预览图无效或超过 8 MiB。")
        preview = _image(io.BytesIO(archive.read(files[thumb])), preview=True)
    for key, relative in media.items():
        target = stage / relative
        target.parent.mkdir(exist_ok=True)
        with archive.open(files[key]) as source, target.open("xb") as output:
            shutil.copyfileobj(source, output)
        if target.suffix in _IMAGE:
            _image(target)

    document = stage / "template.json"
    document.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
                        encoding="utf-8")
    # Normalize through the editor before publishing. This also verifies the
    # final size after replacing the archive's short paths with library paths.
    save_layout(load_layout(document), document)
    if document.stat().st_size > 8_000_000:
        raise ValueError("安装后的模板超过 8 MB，请精简后重新导出。")
    return PackInfo(name, _label(author)[:100], len(media), preview, omitted)


def _unpack(path, stage, folder=None):
    if path.stat().st_size > _ZIP_LIMIT:
        raise ValueError("ZIP 模板包不能超过 128 MiB。")
    try:
        with ZipFile(path) as archive:
            return _read(archive, path, stage, folder)
    except (BadZipFile, zlib.error, EOFError, RecursionError, OverflowError,
            Image.DecompressionBombError, NotImplementedError) as exc:
        raise ValueError("无法读取模板包，请检查文件是否完整及素材大小。") from exc


def inspect_pack(path: Path) -> PackInfo:
    """Validate without creating any files in the template library."""
    with tempfile.TemporaryDirectory() as stage:
        return _unpack(path, Path(stage))


def _publish(source, target):
    # Both paths share a filesystem. Neither operation can replace an existing
    # file, even if another instance installed the same name during validation.
    if os.name == "nt":
        source.rename(target)
    else:
        os.link(source, target)


def install_pack(path: Path, folder: Path) -> Path:
    """Publish the JSON last. Roll back only assets owned by this installation."""
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp, ExitStack() as rollback:
        stage = Path(tmp)
        info = _unpack(path, stage, folder)
        document = stage / "template.json"
        if info.assets:
            assets = folder / (info.name + ".assets")
            assets.mkdir()
            rollback.callback(shutil.rmtree, assets)
            for file in (stage / assets.name).iterdir():
                _publish(file, assets / file.name)
        if info.preview:
            preview = folder / (info.name + ".preview.png")
            (stage / "preview.png").write_bytes(info.preview)
            _publish(stage / "preview.png", preview)
            rollback.callback(preview.unlink)
        destination = folder / (info.name + ".json")
        _publish(document, destination)
        rollback.pop_all()
        return destination


def export_pack(layout: Layout, path: Path, *, name: str, author: str = "",
                preview: Image.Image | None = None) -> None:
    """Package a snapshot. Never distribute local font files or font paths."""
    if path.suffix.lower() != ".zip":
        raise ValueError("请将模板包保存为 .zip 文件。")
    scene = deepcopy(layout)
    omitted = any(getattr(scene.fx, key, "") for key in _FONTS)
    for key in _FONTS:
        setattr(scene.fx, key, "")
    scene.fx.midi_name = ""  # Keep events, not the original filename.
    if scene.fx.background not in MEDIA:
        scene.fx.image = ""
    for node in scene.composition or ():
        # Switching a layer to a procedural style keeps its old media in
        # memory for convenience. Do not share that dormant source.
        if node.kind != "image" and not (node.kind == "background" and node.style in MEDIA):
            node.image = ""
    protect_media(scene, path)

    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        stage = Path(tmp).resolve()
        (stage / "assets").mkdir()
        sources, total = {}, 0
        for node in (scene.fx, *(scene.composition or ())):
            if not node.image:
                continue
            source = Path(node.image).expanduser().resolve()
            if source not in sources:
                ext = source.suffix.lower()
                if ext not in _IMAGE + VIDEO_EXTENSIONS or not source.is_file():
                    raise ValueError(f"无法打包素材，请检查格式和路径。{source.name}")
                size = source.stat().st_size
                total += size
                if size > _FILE_LIMIT or total > _TOTAL_LIMIT:
                    raise ValueError("单个素材上限为 64 MiB，全部文件展开后不能超过 256 MiB。")
                target = stage / "assets" / f"{len(sources)+1:03}{ext}"
                shutil.copyfile(source, target)
                if ext in _IMAGE:
                    _image(target)
                sources[source] = target
            node.image = str(sources[source])
        document = stage / "template.json"
        save_layout(scene, document)
        manifest = {
            "format": _FORMAT, "format_version": 1, "name": _stem(name),
            "author": _label(author)[:100], "template": document.name,
            "preview": "preview.png" if preview is not None else "",
            "assets": [p.relative_to(stage).as_posix() for p in sources.values()],
            "app": {"name": "KrystallizeD Audio", "minimum": "5.1.0",
                    "schema": 4 if scene.composition is not None else 3},
            "fonts_omitted": omitted,
            "checksums": {document.name: hashlib.sha256(document.read_bytes()).hexdigest()},
        }
        output = stage / "pack.zip"
        with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            archive.write(document, document.name)
            if preview is not None:
                archive.writestr("preview.png", _thumbnail(preview))
            for asset in manifest["assets"]:
                archive.write(stage / asset, asset)
        # Exercise the real reader on the finished ZIP before replacing a
        # previous export. Reuse the workspace to bound temporary disk usage.
        shutil.rmtree(stage / "assets")
        _unpack(output, stage)
        os.replace(output, path)
