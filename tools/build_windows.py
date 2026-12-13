"""Build a portable Windows x64 application folder from a source checkout.

The executable contains only the Win32 launcher. The application, interpreter,
audio models and other resources remain regular files next to it.
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import unquote
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from krystallized import __version__
from tools.fetch_models import MODELS, check_models as verify_models

PRODUCT = "KrystallizeD Audio"
EXE = PRODUCT + ".exe"
VERSION = __version__.removesuffix(".0")
DEFAULT = ROOT / "dist" / f"{PRODUCT} {VERSION}"
TOOLS = ROOT / "tools"
EXAMPLES = ("Camera.mid", "Remix.json", "free.json", "DrumSketch.json", "sugar.json", "noir.json")
SCREENSHOTS = (
    "library51.png", "color51.png", "cover51.png",
    "gallery.png", "studio5.png", "tempo.png", "camera.png", "trigger.png",
    "crop.png", "keyframes.png", "envelope.png", "shake.png", "template-editor.png",
)
VIDEO = "Freestyle.mp4"
PACK = "Mist.krystpack.zip"
QUICKSTART = "快速上手.md"
ASSETS = (
    "Untitled.mp3", "drum.mp3", "app.ico", "logo.png", "oracle.png", "seraph.png",
    "prism-thumb.jpg", "eclipse-thumb.jpg", "voltage-thumb.jpg", "legacy-thumb.jpg",
)
MODEL_DIR = "app/krystallized/models/"
MODEL_FILES = (*MODELS, "README.md", "beat-this-LICENSE.txt")
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".DS_Store", "*.onnx.*.part")


def app_files():
    """Allow only application modules and known assets, even in a used checkout."""
    package = ROOT / "krystallized"
    yield from package.glob("*.py")
    for pattern in ("*.ttf", "*-OFL.txt", "README.md"):
        yield from (package / "fonts").glob(pattern)
    for name in ASSETS:
        yield package / "assets" / name
    for name in MODEL_FILES:
        yield package / "models" / name


def copy_application(folder: Path) -> None:
    for src in app_files():
        target = folder / "app" / src.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)


def check_model_paths(paths) -> None:
    """Reject stray ONNX files anywhere and all extra files in the model folder."""
    found = [p for p in paths if p.lower().startswith(MODEL_DIR) or p.lower().endswith(".onnx")]
    expected = [MODEL_DIR + name for name in MODEL_FILES]
    if sorted(found) != sorted(expected):
        raise ValueError(f"发行包模型清单不符，可能包含额外模型或缺少许可文件。实际文件为 {found}")


def check_zip(path: Path) -> None:
    """Check the final upload independently of the staging directory."""
    prefix = f"{PRODUCT} {VERSION}/"
    with ZipFile(path) as archive:
        paths = []
        for entry in archive.infolist():
            name = entry.filename
            if not name.startswith(prefix) or "\\" in name or ".." in name.split("/"):
                raise ValueError(f"ZIP 路径不正确 {name}")
            if not entry.is_dir():
                paths.append(name[len(prefix):])
        check_model_paths(paths)
        for name, (size, digest) in MODELS.items():
            entry = archive.getinfo(prefix + MODEL_DIR + name)
            if entry.file_size != size or hashlib.sha256(archive.read(entry)).hexdigest() != digest:
                raise ValueError(f"ZIP 中的模型校验失败 {name}")
        license_file = "beat-this-LICENSE.txt"
        license_text = (ROOT / "krystallized/models" / license_file).read_text(encoding="utf-8")
        if archive.read(prefix + MODEL_DIR + license_file).decode().splitlines() != license_text.splitlines():
            raise ValueError("ZIP 中的节拍模型许可文件不完整。")


def windows_guide() -> str:
    """Map source links to the flat examples folder in the Windows distribution."""
    body = (ROOT / "docs/windows.md").read_text(encoding="utf-8")
    if not body.startswith(f"# {PRODUCT} {VERSION} ") or EXE not in body:
        raise ValueError(f"请同步更新 docs/windows.md 的 Windows 使用说明，当前版本为 {VERSION}。")
    return (body.replace("](../examples/README.md)", f"](examples/{QUICKSTART})")
            .replace("](../LICENSE)", "](LICENSE.md)")
            .replace("](../examples/", "](examples/")
            .replace("](../krystallized/assets/", "](app/krystallized/assets/")
            .replace("](images/", "](examples/")
            .replace("<!-- sample -->", f" · [观看 Freestyle 样片](examples/{VIDEO})"))


def write_guides(folder: Path) -> None:
    """Keep the release Markdown and example links in sync with the project."""
    quickstart = (ROOT / "examples/README.md").read_text(encoding="utf-8")
    pages = {
        Path("README.md"): windows_guide(),
        Path("examples") / QUICKSTART: (
            quickstart.replace("](../docs/windows.md)", "](../README.md)")
            .replace("](../krystallized/assets/", "](../app/krystallized/assets/")
            .replace("<!-- sample -->", f" · [播放 Freestyle 样片]({VIDEO})")
        ),
    }
    if (ROOT / "LICENSE").is_file():
        pages[Path("LICENSE.md")] = (ROOT / "LICENSE").read_text(encoding="utf-8")
    for relative, body in pages.items():
        for url in re.findall(r"\]\(([^)]+)\)", body):
            if "://" in url or url.startswith("#"):
                continue
            dest = (folder / relative.parent / unquote(url.split("#")[0])).resolve()
            if not dest.is_relative_to(folder.resolve()) or (
                    dest.relative_to(folder.resolve()) not in pages and not dest.is_file()):
                raise FileNotFoundError(f"{relative} 中的链接缺少对应文件 {url}")
    for relative, body in pages.items():
        target = folder / relative
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as f:
            temporary = Path(f.name)
        try:
            temporary.write_text(body, encoding="utf-8")
            temporary.chmod(0o644)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)


def check_release(folder: Path) -> None:
    from tools.build_launcher import verify_launcher
    from tools.portable_runtime import verify_runtime
    verify_launcher(folder / EXE, __version__)
    verify_runtime(folder / "runtime")
    check_model_paths(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
    verify_models(folder / "app/krystallized/models")
    for item in ("app/launch.py", "app/krystallized/studio.py", "README.md", "LICENSE.md",
                 "app/krystallized/assets/preview.npz",
                 "runtime/Qt-LGPL-3.txt", "runtime/FFmpeg-GPL-3.txt", "runtime/NOTICE.md"):
        if not (folder / item).is_file():
            raise FileNotFoundError(item)
    for src in app_files():
        copy = folder / "app" / src.relative_to(ROOT)
        if copy.stat().st_size != src.stat().st_size:
            raise ValueError(f"文件不完整 {copy}")
    for name in (*EXAMPLES, *SCREENSHOTS, VIDEO, PACK, QUICKSTART):
        if not (folder / "examples" / name).is_file():
            raise FileNotFoundError(name)


def check_models() -> None:
    """Fail before downloading a toolchain or rendering with incomplete weights."""
    verify_models(ROOT / "krystallized/models")


def sample_pack(target: Path) -> None:
    """Demonstrate separate background and jacket colours with no external media."""
    from krystallized.analysis import analyze_pcm
    from krystallized.demo import loop
    from krystallized.landscapes import landscape
    from krystallized.media import Track
    from krystallized.render import Renderer
    from krystallized.template_pack import export_pack
    layout = landscape("valley")
    layout.fx.background_grade = {"hue": -48, "saturation": .72, "b": 1.28}
    layout.fx.cover_grade = {"saturation": .45, "contrast": 1.08}
    track = Track("Afterglow", "KrystallizeD Audio", None)
    audio = analyze_pcm(loop()[::2].mean(axis=1))
    view = Renderer(audio, track, layout, (640, 360))
    try:
        export_pack(layout, target, name="暮雾", author=PRODUCT, preview=view.frame(3.2))
    finally:
        view.close()


def prepare_examples(folder: Path, sample_video: Path | None) -> None:
    folder.mkdir()
    sample_pack(folder / PACK)
    for name in EXAMPLES:
        shutil.copy2(ROOT / "examples" / name, folder / name)
    for name in SCREENSHOTS:
        shutil.copy2(ROOT / "docs/images" / name, folder / name)
    if sample_video is not None:
        shutil.copyfile(sample_video, folder / VIDEO)
    else:
        from krystallized.demo import BPM, DRUMS, DRUM_OFFSET, FIRST_BEAT, MUSIC
        subprocess.run([
            sys.executable, "-m", "krystallized", "export", MUSIC,
            folder / VIDEO, "--template", folder / "Remix.json",
            "--drum-track", DRUMS, "--drum-offset", str(DRUM_OFFSET),
            "--bpm", str(BPM), "--first-beat", str(FIRST_BEAT), "--profile", "final",
            "--audio", "aac",
        ], cwd=ROOT, check=True)


def build(output: Path, *, runtime: Path | None = None, launcher: Path | None = None,
          sample_video: Path | None = None, readme_only: bool = False) -> Path:
    output = output.resolve()
    if readme_only:
        if not (output / EXE).is_file():
            raise FileNotFoundError(f"请指定包含 {EXE} 的程序目录。")
        write_guides(output)
        return output / "README.md"
    if output.suffix.lower() in (".exe", ".zip"):
        raise ValueError("请指定程序文件夹路径。")
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise FileExistsError("发布目录已有文件，请选择新的目录以保留已有版本。")
    windows_guide()
    check_models()
    if sample_video is not None and (not sample_video.is_file()
                                     or sample_video.suffix.lower() != ".mp4"
                                     or not sample_video.stat().st_size):
        raise ValueError("请为 --sample-video 指定已生成的 Freestyle MP4 文件。")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".build-", dir=output.parent) as work:
        stage = Path(work) / "portable"
        stage.mkdir()
        if launcher is None:
            from tools.build_launcher import build as build_launcher
            build_launcher(stage / EXE)
        else:
            shutil.copy2(launcher, stage / EXE)
        if runtime is None:
            from tools.portable_runtime import build_runtime
            build_runtime(stage / "runtime")
        else:
            shutil.copytree(runtime, stage / "runtime", ignore=IGNORE)

        copy_application(stage)
        from krystallized.demo import write_demo_cache
        write_demo_cache(stage / "app/krystallized/assets/preview.npz")
        shutil.copy2(TOOLS / "windows_app.py", stage / "app/launch.py")
        prepare_examples(stage / "examples", sample_video)
        write_guides(stage)
        check_release(stage)
        if output.exists():
            output.rmdir()  # Never discard existing files, including concurrent additions.
        stage.rename(output)
    return output / EXE


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=DEFAULT, help="完整的程序目录")
    parser.add_argument("--runtime", type=Path, help="复用已经构建的 Windows 运行环境")
    parser.add_argument("--launcher", type=Path, help="复用同版本原生启动器")
    parser.add_argument("--sample-video", type=Path, help="复用已有的 Freestyle.mp4，省去渲染时间")
    parser.add_argument("--readme-only", action="store_true", help="只同步 Markdown 使用说明")
    parser.add_argument("--check-zip", type=Path, help="只核对发布 ZIP 中的模型及授权清单")
    args = parser.parse_args()
    archive = vars(args).pop("check_zip")
    if archive is not None:
        check_zip(archive)
        print(f"ZIP 节拍模型及许可校验通过。{archive}")
        return
    print(build(**vars(args)))


if __name__ == "__main__":
    main()
