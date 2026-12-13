"""Build the private Windows x64 runtime used by the folder distribution.

From Linux or Windows run: python tools/portable_runtime.py build/win-runtime
Only the build machine needs uv and network access.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PYTHON = "3.12.13"
TARGET = f"cpython-{PYTHON}-windows-x86_64-none"
SITE = Path("Lib/site-packages")

# The editor uses a raster QWidget canvas. It does not use QML, WebEngine,
# Qt Designer or OpenGL. Keep QtTest and qoffscreen for desktop smoke tests.
_QT_MODULES = {"Core", "Gui", "Widgets", "Test", "Svg"}
_QT_FILES = (
    {f"Qt{name}.pyd" for name in _QT_MODULES}
    | {f"Qt6{name}.dll" for name in _QT_MODULES}
    | {"pyside6.abi3.dll", "qwindows.dll", "qoffscreen.dll", "qminimal.dll",
       "qtbase_zh_CN.qm", "qtbase_zh_TW.qm", "qsvgicon.dll"}
)


def _include_library(path: Path) -> bool:
    root, *rest = path.parts
    filename = path.name
    if root.endswith(".dist-info") or filename.lower().startswith(("license", "copying", "notice")):
        return True
    if root in {"Scripts", "bin", ".lock"} or path.suffix in {".pyi", ".pyc", ".pyo"}:
        return False
    if any(part in {"__pycache__", "tests", ".github"} for part in path.parts):
        return False
    if root == "PySide6":
        return (filename in _QT_FILES or
                (len(rest) == 1 and path.suffix == ".py") or
                rest[:2] == ["plugins", "styles"] or
                (rest[:2] == ["plugins", "imageformats"] and filename != "qpdf.dll"))
    if root == "cv2":
        # Video I/O uses the application's own FFmpeg. No cv2.VideoCapture
        # plug-in or Haar cascades are needed by the pixel renderer.
        return not (filename.startswith("opencv_videoio_ffmpeg") or rest[:1] == ["data"])
    if root == "_sounddevice_data" and path.suffix in {".dll", ".dylib"}:
        return filename.startswith("libportaudio64bit")
    if root == "onnxruntime":
        return len(rest) == 1 or rest[:1] == ["capi"]
    if root == "numpy":
        return "include" not in rest
    return True


def _include_python(path: Path) -> bool:
    if path.name.endswith((".pyc", ".pyo")) or "__pycache__" in path.parts:
        return False
    if len(path.parts) == 1:
        return path.name in {"python.exe", "pythonw.exe", "BUILD", "LICENSE.txt"} or path.suffix == ".dll"
    folder, name, *_ = path.parts
    if folder == "tcl":
        # Tcl/Tk scripts required by the embedded KrysForge workshop.
        return True
    if folder == "Lib":
        return name not in {"site-packages", "ensurepip", "venv", "idlelib", "test",
                            "turtledemo", "lib2to3"}
    return folder == "DLLs" and not name.startswith(("_test", "_ctypes_test"))


def _copy_tree(source: Path, dest: Path, include) -> None:
    for item in source.rglob("*"):
        rel = item.relative_to(source)
        if item.is_file() and not item.is_symlink() and include(rel):
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(item, target)


def verify_runtime(runtime: Path) -> None:
    for name in ["python.exe", "pythonw.exe", "python312.dll", "python312._pth",
                 "Lib/encodings/__init__.py", "Lib/tkinter/__init__.py",
                 "DLLs/_ctypes.pyd", "DLLs/_tkinter.pyd", "DLLs/tk86t.dll",
                 "DLLs/tcl86t.dll", "tcl/tk8.6/tk.tcl", "tcl/tcl8.6/init.tcl",
                 "msvcp140.dll", "msvcp140_1.dll"]:
        if not (runtime / name).is_file():
            raise RuntimeError(f"Missing Python runtime file {name}")
    libs = runtime / SITE
    for pattern in ("PySide6/plugins/platforms/qwindows.dll", "PySide6/QtWidgets.pyd",
                    "PySide6/Qt6Widgets.dll", "shiboken6/Shiboken.pyd", "cv2/cv2*.pyd",
                    "onnxruntime/capi/onnxruntime_pybind11_state*.pyd", "onnxruntime/capi/onnxruntime.dll",
                    "numpy/_core/_multiarray_umath*.pyd", "PIL/_imaging*.pyd",
                    "imageio_ffmpeg/binaries/ffmpeg*.exe", "_sounddevice_data/*/libportaudio64bit.dll"):
        if not any(libs.glob(pattern)):
            raise RuntimeError(f"Missing packaged dependency {pattern}")


def _assemble(runtime: Path, python: Path, wheels: Path) -> None:
    _copy_tree(python, runtime, _include_python)
    _copy_tree(wheels, runtime / SITE, _include_library)
    # A CLI render can load ONNX before Qt. Make the C++ runtimes shipped
    # with the wheels available to every extension, even without system VC++.
    for pattern in ("msvcp140*.dll", "concrt140.dll"):
        for dll in (wheels / "shiboken6").glob(pattern):
            shutil.copyfile(dll, runtime / dll.name)
    (runtime / "python312._pth").write_text(
        ".\nDLLs\nLib\nLib/site-packages\n..\\app\n", encoding="ascii")
    for license_name in ("Qt-LGPL-3.txt", "FFmpeg-GPL-3.txt"):
        shutil.copyfile(ROOT / "tools" / license_name, runtime / license_name)
    (runtime / "NOTICE.md").write_text(
        "# Runtime components\n\n"
        f"- [CPython {PYTHON}](https://github.com/astral-sh/python-build-standalone) · [License](LICENSE.txt)\n"
        "- Python packages, versions and license notices in `Lib/site-packages/*.dist-info/`\n"
        "- [Qt for Python](https://code.qt.io/cgit/pyside/pyside-setup.git/) · [LGPLv3](Qt-LGPL-3.txt)\n"
        "- [FFmpeg](https://ffmpeg.org/download.html) supplied by "
        "[imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) · [GPLv3](FFmpeg-GPL-3.txt)\n"
        "- [ONNX Runtime notices](Lib/site-packages/onnxruntime/ThirdPartyNotices.txt)\n",
        encoding="utf-8")
    verify_runtime(runtime)


def build_runtime(output: Path) -> None:
    """Create an isolated distribution in a new or empty directory."""
    output = Path(output).resolve()
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise FileExistsError(f"Runtime destination is not empty: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".runtime-") as scratch:
        folder = Path(scratch)
        python, wheels, runtime = (folder / name for name in ("python", "wheels", "runtime"))
        env = dict(os.environ, TMP=str(folder), TEMP=str(folder), TMPDIR=str(folder))
        env.setdefault("UV_CACHE_DIR", str(folder / "cache"))

        def uv(*args):
            subprocess.run(["uv", "--no-config", "--no-progress", *args], env=env, cwd=ROOT, check=True)

        uv("python", "install", "--no-bin", "--no-registry", "--install-dir", python, TARGET)
        uv("pip", "install", "--target", wheels, "--link-mode", "copy",
           "--python-platform", "x86_64-pc-windows-msvc", "--python-version", PYTHON,
           "--only-binary", ":all:", "-r", ROOT / "requirements.txt")
        _assemble(runtime, python / TARGET, wheels)
        if output.exists():
            output.rmdir()
        runtime.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runtime", type=Path)
    args = parser.parse_args()
    build_runtime(args.runtime)
    print(args.runtime.resolve())

