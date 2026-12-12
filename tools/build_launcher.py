"""Build the portable Win32 launcher, from Linux or Windows.

    python tools/build_launcher.py "dist/KrystallizeD Audio.exe"

Only this build step needs Zig. A matching local compiler takes priority over
installing its wheel into the project's disposable build directory.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import runpy
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tools" / "launcher"
ZIG = "0.14.1"


def _compiler(env: dict[str, str], work: Path) -> Path:
    path = shutil.which("zig")
    if path and subprocess.check_output([path, "version"], env=env, text=True).strip() == ZIG:
        return Path(path).resolve()
    target = work / "compiler"
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "--disable-pip-version-check",
         "--only-binary=:all:", "--no-deps", "--no-cache-dir", "--no-compile",
         "--upgrade", "--target", target, f"ziglang=={ZIG}"],
        env=env, check=True)
    return target / "ziglang" / ("zig.exe" if os.name == "nt" else "zig")


def _digits(version: str) -> tuple[int, ...]:
    numbers = tuple(map(int, version.split(".")))
    return numbers + (0,) * (4 - len(numbers))


def verify_launcher(binary: Path, version: str | None = None) -> None:
    if binary.stat().st_size >= 1024 * 1024:
        raise RuntimeError("启动器超过 1 MiB，请检查编译参数和资源。")
    data = binary.read_bytes()
    pe = int.from_bytes(data[60:64], "little")
    if (data[:2] != b"MZ" or pe < 64 or data[pe:pe+6] != b"PE\0\0\x64\x86"
            or data[pe+24:pe+26] != b"\x0b\x02" or data[pe+92:pe+94] != b"\x02\x00"):
        raise RuntimeError("启动器应为 Windows x64 图形程序。")
    if version is not None:
        # VS_FIXEDFILEINFO begins with a signature, struct version and the
        # file and product versions, each a pair of packed DWORDs.
        major, minor, patch, build_no = _digits(version)
        words = (major << 16 | minor, patch << 16 | build_no)
        if struct.pack("<6I", 0xFEEF04BD, 0x10000, *words, *words) not in data:
            raise RuntimeError(f"请使用与程序版本 {version} 匹配的启动器。")


def build(output: Path) -> Path:
    output = Path(output).resolve()
    if output.suffix.lower() != ".exe":
        raise ValueError("请指定启动器的 .exe 文件名。")
    version = runpy.run_path(str(ROOT / "krystallized" / "__init__.py"))["__version__"]
    parent = ROOT / "build"
    parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent, prefix="launcher-") as directory:
        stage = Path(directory)
        scratch = stage / "tmp"
        scratch.mkdir()
        env = dict(os.environ, TMPDIR=str(scratch), TEMP=str(scratch), TMP=str(scratch),
                   ZIG_GLOBAL_CACHE_DIR=str(stage / "zig-global"),
                   ZIG_LOCAL_CACHE_DIR=str(stage / "zig-local"))
        zig = _compiler(env, stage)
        for src in (SOURCE / "app.rc", SOURCE / "main.c", ROOT / "krystallized" / "assets" / "app.ico"):
            shutil.copyfile(src, stage / src.name)
        (stage / "version.h").write_text(
            f"#define APP_VERSION {','.join(map(str, _digits(version)))}\n"
            f'#define APP_VERSION_TEXT "{version}"\n', encoding="ascii")
        subprocess.run([zig, "rc", "/:target", "x86_64", "/:auto-includes", "none",
                        "--", "app.rc", "app.obj"], cwd=stage, env=env, check=True)
        subprocess.run([zig, "cc", "-target", "x86_64-windows-gnu", "-Wl,--subsystem,windows",
                        "-municode", "-Oz", "-s", "-Wall", "-Wextra", "-Werror",
                        "-o", "launcher.exe", "main.c", "app.obj", "-luser32"],
                       cwd=stage, env=env, check=True)
        launcher = stage / "launcher.exe"
        verify_launcher(launcher, version)
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=output.parent) as publish:
            ready = Path(publish) / output.name
            shutil.copy(launcher, ready)
            os.replace(ready, output)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", default=ROOT / "dist" / "KrystallizeD Audio.exe")
    print(build(parser.parse_args().output))
