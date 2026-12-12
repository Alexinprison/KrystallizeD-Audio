"""Build a portable Windows x64 application folder from a source checkout.

The executable contains only the Win32 launcher. The application, interpreter,
audio models and other resources remain regular files next to it.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from krystallized import __version__

PRODUCT = "KrystallizeD Audio"
EXE = PRODUCT + ".exe"
VERSION = __version__.removesuffix(".0")
DEFAULT = ROOT / "dist" / f"{PRODUCT} {VERSION}"
TOOLS = ROOT / "tools"
EXAMPLES = ("Camera.mid", "Remix.json", "free.json", "DrumSketch.json")
SCREENSHOTS = (
    "gallery.png", "manual.png", "tempo.png", "studio4.png",
    "preflight.png", "camera.png", "trigger.png", "template-editor.png",
)
VIDEO = "Freestyle.mp4"
QUICKSTART = "快速上手.md"
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".DS_Store")


def windows_guide() -> str:
    """Map source links to the flat examples folder in the Windows distribution."""
    body = (ROOT / "docs/windows.md").read_text(encoding="utf-8")
    if not body.startswith(f"# {PRODUCT} {VERSION} ") or EXE not in body:
        raise ValueError(f"请同步更新 docs/windows.md 的 Windows 使用说明，当前版本为 {VERSION}。")
    return (body.replace("](../examples/README.md)", f"](examples/{QUICKSTART})")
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
    for item in ("app/launch.py", "app/krystallized/studio.py", "README.md",
                 "app/krystallized/assets/preview.npz",
                 "runtime/Qt-LGPL-3.txt", "runtime/FFmpeg-GPL-3.txt", "runtime/NOTICE.md"):
        if not (folder / item).is_file():
            raise FileNotFoundError(item)
    for asset in ("assets", "models", "fonts"):
        for src in (ROOT / "krystallized" / asset).rglob("*"):
            if src.is_file() and "__pycache__" not in src.parts:
                copy = folder / "app" / src.relative_to(ROOT)
                if copy.stat().st_size != src.stat().st_size:
                    raise ValueError(f"文件不完整 {copy}")
    for name in (*EXAMPLES, *SCREENSHOTS, VIDEO, QUICKSTART):
        if not (folder / "examples" / name).is_file():
            raise FileNotFoundError(name)


def check_models() -> None:
    """Reject missing LFS objects before downloading a toolchain or rendering."""
    folder = ROOT / "krystallized/models"
    for name in ("beat_this_small0.onnx", "logmel.onnx", "htdemucs_ft_drums_fp16weights.onnx"):
        path = folder / name
        if not path.is_file() or path.stat().st_size < 1024:
            raise ValueError(f"模型 {name} 缺失或只有指针。请在仓库根目录运行 git lfs pull。")


def prepare_examples(folder: Path, sample_video: Path | None) -> None:
    folder.mkdir()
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

        shutil.copytree(ROOT / "krystallized", stage / "app/krystallized", ignore=IGNORE)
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
    args = parser.parse_args()
    print(build(**vars(args)))


if __name__ == "__main__":
    main()
