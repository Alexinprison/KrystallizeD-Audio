"""Fetch and verify the pinned ONNX weights before running from source."""
from __future__ import annotations

import argparse
import hashlib
from http.client import HTTPException
from pathlib import Path
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import urlopen


TAG = "models-v1"
BASE_URL = f"https://github.com/Alexinprison/KrystallizeD-Audio/releases/download/{TAG}"
MODEL_DIR = Path(__file__).resolve().parents[1] / "krystallized/models"
# Pin sizes and hashes in source so the download server cannot change the expected values.
MODELS = {
    "beat_this_small0.onnx": (
        10_555_642, "53fda6e96afae7f44d898fa5f020272eda967a92839306bf7a3d0898fb8a0d9a"),
    "logmel.onnx": (
        4_468_830, "f5afa499f5a42b05ea89a214561170cd4b76f92d67d3227f7c9833e8d79bbb43"),
    "htdemucs_ft_drums_fp16weights.onnx": (
        165_612_636, "047764dff888cfb87da917013377d4ec7a134f7419cbe486d9c339aa17975ddd"),
}
BLOCK = 1024 * 1024
ATTEMPTS = 3


def _matches(path: Path) -> bool:
    size, expected = MODELS[path.name]
    if not path.is_file() or path.stat().st_size != size:
        return False
    digest = hashlib.sha256()
    with path.open("rb") as src:
        while chunk := src.read(BLOCK):
            digest.update(chunk)
    return digest.hexdigest() == expected


def check_models(folder: Path = MODEL_DIR) -> None:
    """Validate local files without writing to disk or accessing the network."""
    bad = [name for name in MODELS if not _matches(folder / name)]
    if bad:
        raise ValueError(f"模型缺失或校验失败：{'、'.join(bad)}。请运行 python tools/fetch_models.py。")


def _download(path: Path) -> None:
    size, expected = MODELS[path.name]
    digest = hashlib.sha256()
    received = 0
    last = -1
    # Place the temporary file on the same volume for atomic publication on Windows too.
    temp = tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", suffix=".part",
                                       delete=False)
    pending = Path(temp.name)
    try:
        with temp, urlopen(f"{BASE_URL}/{path.name}", timeout=60) as response:
            while chunk := response.read(BLOCK):
                received += len(chunk)
                if received > size:
                    raise ValueError("下载内容超过预期大小")
                digest.update(chunk)
                temp.write(chunk)
                percent = received * 100 // size
                if percent // 10 != last:
                    print(f"{path.name}  {percent}%", flush=True)
                    last = percent // 10
        if received != size or digest.hexdigest() != expected:
            raise ValueError("下载内容长度或 SHA-256 校验失败")
        pending.chmod(0o644)
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def fetch_models(folder: Path = MODEL_DIR) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name in MODELS:
        path = folder / name
        if _matches(path):
            continue
        for attempt in range(1, ATTEMPTS + 1):
            try:
                _download(path)
                break
            except (OSError, HTTPException, ValueError) as exc:
                if isinstance(exc, HTTPError):
                    exc.close()
                if attempt == ATTEMPTS:
                    raise ValueError(f"无法下载 {name}，请检查网络或手动下载 {BASE_URL}/{name}。"
                                     f"\n{exc}") from exc
                print(f"{name} 第 {attempt} 次下载失败，准备重试。{exc}", file=sys.stderr)
                time.sleep(2 ** (attempt - 1))


def main() -> int:
    parser = argparse.ArgumentParser(description="从 GitHub Releases 下载并校验离线模型。")
    parser.add_argument("--check", action="store_true", help="仅核对本地文件，不联网。")
    args = parser.parse_args()
    try:
        if args.check:
            check_models(MODEL_DIR)
        else:
            fetch_models(MODEL_DIR)
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print("模型 SHA-256 校验通过。")
    return 0


if __name__ == "__main__":
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            if not stream.isatty():
                stream.reconfigure(encoding="utf-8")
    sys.exit(main())
