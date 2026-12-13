"""生成/校验 KrystallizeD Audio 原项目的 SHA-256 清单。

用法::

    python tools/verify_original.py
    python tools/verify_original.py --original path/to/KrystallizeD-Audio-5.0.0
    python tools/verify_original.py --write
"""
from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PROJECT = ROOT.parent / "KrystallizeD-Audio-5.0.0"
PROJECT = DEFAULT_PROJECT
BASELINE = ROOT / "docs" / "original.sha256"


def _original(argv: list[str]) -> Path:
    for index, value in enumerate(argv):
        if value == "--original" and index + 1 < len(argv):
            return Path(argv[index + 1]).expanduser().resolve()
        if value.startswith("--original="):
            return Path(value.split("=", 1)[1]).expanduser().resolve()
    env = os.environ.get("KRYS_ORIGINAL")
    return Path(env).expanduser().resolve() if env else DEFAULT_PROJECT


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            value.update(chunk)
    return value.hexdigest()


def _source_files(root: Path):
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if "__pycache__" in path.parts or path.suffix.lower() == ".pyc":
            continue
        yield path


def collect() -> list[str]:
    lines = []
    for path in _source_files(PROJECT):
        relative = path.relative_to(PROJECT).as_posix()
        lines.append(f"{digest(path)}  {relative}")
    return lines


def main(argv: list[str]) -> int:
    global PROJECT
    PROJECT = _original(argv)
    if not PROJECT.is_dir():
        print(f"找不到原项目：{PROJECT}")
        print("请用 --original 指定原版目录，或设置环境变量 KRYS_ORIGINAL。")
        return 2
    lines = collect()
    if "--write" in argv:
        BASELINE.parent.mkdir(parents=True, exist_ok=True)
        BASELINE.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"已写入 {BASELINE}（{len(lines)} 个文件）")
        return 0
    if not BASELINE.is_file():
        print("缺少基线文件，请先运行 python tools/verify_original.py --write")
        return 2
    expected = {}
    for line in BASELINE.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        checksum, relative = line.split("  ", 1)
        expected[relative] = checksum
    current = {}
    for path in _source_files(PROJECT):
        current[path.relative_to(PROJECT).as_posix()] = digest(path)
    changed = [name for name, value in expected.items()
               if name in current and current[name] != value]
    missing = [name for name in expected if name not in current]
    added = [name for name in current if name not in expected]
    if changed or missing or added:
        print("原项目与基线不一致：")
        for name in changed:
            print(f"  修改：{name}")
        for name in missing:
            print(f"  缺失：{name}")
        for name in added:
            print(f"  新增：{name}")
        return 1
    print(f"原项目未被修改（{len(current)} 个文件校验通过）。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
