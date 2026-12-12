"""Audio tags, embedded artwork and frame-at-a-time MP4 output via FFmpeg."""

from __future__ import annotations

import io
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Callable

from PIL import Image, ImageOps


AUDIO_EXTENSIONS = (
    ".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".oga", ".opus",
    ".aiff", ".aif", ".wma", ".wave",
)
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class Track:
    title: str
    artist: str
    cover: Image.Image | None


def find_ffmpeg() -> str:
    override = os.environ.get("KRYSTALLIZED_FFMPEG")
    executable = shutil.which(override or "ffmpeg")
    if executable:
        return executable
    if override:
        raise FileNotFoundError(f"KRYSTALLIZED_FFMPEG 指定的 FFmpeg 不可用：{override}")
    try:
        import imageio_ffmpeg

        executable = shutil.which(imageio_ffmpeg.get_ffmpeg_exe())
    except (ImportError, OSError, RuntimeError):
        executable = None
    if executable:
        return executable
    raise FileNotFoundError(
        "找不到 FFmpeg。请安装 imageio-ffmpeg，或将带 libx264 的 FFmpeg 加入 PATH。"
    )


def _check_audio(path: Path) -> None:
    if not path.is_file():
        raise FileNotFoundError(f"找不到音频文件：{path}")
    if path.suffix.lower() not in AUDIO_EXTENSIONS:
        raise ValueError(f"不支持此音频格式。请选择 {'、'.join(AUDIO_EXTENSIONS)} 文件。")


def _capture(command: list[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, capture_output=True, creationflags=_NO_WINDOW)
    except OSError as exc:
        raise RuntimeError(f"无法启动 FFmpeg，请检查安装和路径：{command[0]}") from exc


def _parse_tags(raw: bytes) -> dict[str, str]:
    """Unfold FFmetadata continuations before checking keys and chapter headers."""
    tags = {}
    parts = []
    for line in raw.decode("utf-8", "replace").split("\n"):
        line = line.removesuffix("\r")
        # Pairs of backslashes are literal. A remaining one escapes the newline.
        if (len(line) - len(line.rstrip("\\"))) % 2:
            parts.append(line[:-1].removesuffix("\r"))
            continue
        parts.append(line)
        line = " ".join(parts)
        parts.clear()
        if line.startswith("["):
            break
        if line.startswith(("#", ";")):
            continue
        key, _, value = line.partition("=")
        if value.strip():
            tags[key.strip().lower()] = re.sub(r"\\(.)", r"\1", value.strip())
    return tags


def _probe(path: Path, ffmpeg: str) -> tuple[dict[str, str], str, bool]:
    # Merge container tags with stream tags (notably Vorbis). The ffmetadata
    # muxer needs no media packets. -t 0 also bounds work on long inputs.
    result = _capture(
        [ffmpeg, "-nostdin", "-hide_banner", "-i", str(path),
         "-map_metadata", "0", "-map_metadata", "0:s:a:0",
         "-t", "0", "-f", "ffmetadata", "pipe:1"]
    )
    log = result.stderr.decode("utf-8", "replace")
    audio = re.search(r"^\s*Stream #0:\d+[^\n]*?: Audio: (\w+)", log, re.M)
    if result.returncode or not audio:
        raise ValueError(f"无法读取音频，文件可能已损坏或格式不受支持：{path.name}\n{log[-500:]}")
    has_cover = bool(re.search(r"^\s*Stream #0:\d+[^\n]*?: Video:", log, re.M))
    return _parse_tags(result.stdout), audio[1], has_cover


def _read_cover(path: Path, ffmpeg: str) -> Image.Image | None:
    result = _capture(
        [ffmpeg, "-nostdin", "-v", "error", "-i", str(path), "-map", "0:v:0",
         "-frames:v", "1", "-c:v", "copy", "-f", "image2pipe", "pipe:1"]
    )
    if result.returncode or not result.stdout:
        return None
    try:
        with Image.open(io.BytesIO(result.stdout)) as image:
            image.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
            return ImageOps.exif_transpose(image).convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError):
        return None  # Damaged cover art must not block the audio.


def read_track(path: Path, ffmpeg: str | None = None) -> Track:
    path = Path(path).absolute()
    _check_audio(path)
    ffmpeg = ffmpeg or find_ffmpeg()
    tags, _, has_cover = _probe(path, ffmpeg)
    return Track(
        tags.get("title") or path.stem,
        tags.get("artist") or tags.get("album_artist") or "未知艺术家",
        _read_cover(path, ffmpeg) if has_cover else None,
    )


def _audio_args(mode: str, path: Path, ffmpeg: str) -> list[str]:
    if mode == "auto":
        _, codec, _ = _probe(path, ffmpeg)
        # The FFmpeg ALAC encoder stores at most 24-bit integers. Keep wider
        # PCM (including floating-point WAV) in MP4's ipcm/fpcm sample entries.
        if codec in {"mp3", "aac", "alac", "opus", "pcm_s32le", "pcm_s32be",
                     "pcm_f32le", "pcm_f32be", "pcm_f64le", "pcm_f64be"}:
            return ["-c:a", "copy"]
        if codec == "flac":
            # Native FLAC STREAMINFO packs bits-per-sample minus one in 5 bits.
            with path.open("rb") as source:
                header = source.read(26)
            if len(header) == 26 and header.startswith(b"fLaC") and header[4] & 127 == 0:
                bits = ((int.from_bytes(header[18:26], "big") >> 36) & 31) + 1
                if bits > 24:
                    return ["-c:a", "copy", "-strict", "-2"]
        mode = "alac" if codec.startswith("pcm_") or codec == "flac" else "aac"
    if mode == "alac":
        return ["-c:a", "alac"]
    if mode == "aac":
        return ["-c:a", "aac", "-b:a", "320k"]
    raise ValueError("音频模式应为 auto、aac 或 alac。")


def _start_encoder(command: list[str], errors: BinaryIO) -> subprocess.Popen:
    try:
        return subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
            stderr=errors, creationflags=_NO_WINDOW, bufsize=0,
        )
    except OSError as exc:
        raise RuntimeError(f"无法启动 FFmpeg，请检查安装和路径：{command[0]}") from exc


def _ordered_frames(renderers, count, fps, check_cancel):
    """Never schedule more than one in-flight frame per independent renderer."""
    if len(renderers) == 1:
        for i in range(count):
            check_cancel()
            yield renderers[0](i / fps)
        return
    with ThreadPoolExecutor(max_workers=len(renderers), thread_name_prefix="frame") as executor:
        pending = deque()
        for i, render in enumerate(renderers[:count]):
            check_cancel()
            pending.append(executor.submit(render, i / fps))
        for index in range(count):
            check_cancel()
            frame = pending.popleft().result()
            check_cancel()
            following = index + len(renderers)
            if following < count:
                render = renderers[index % len(renderers)]
                pending.append(executor.submit(render, following / fps))
            yield frame


def export_video(
    path: Path,
    output: Path,
    ffmpeg: str,
    duration: float,
    fps: int,
    size: tuple[int, int],
    render: Callable[[float], Image.Image],
    progress: Callable[[float], None],
    cancel: threading.Event | None = None,
    audio_mode: str = "auto",
    *, extra_renderers: tuple[Callable[[float], Image.Image], ...] = (),
) -> None:
    """Write RGB frames directly to FFmpeg. Publish only a completed MP4."""
    path = Path(path).absolute()
    output = Path(output).absolute()
    _check_audio(path)
    if output.suffix.lower() != ".mp4" or output.is_dir():
        raise ValueError("请选择有效的 .mp4 输出文件。")
    if output.exists() and output.samefile(path):
        raise ValueError("输出不能覆盖原音频。")
    if not math.isfinite(duration) or duration <= 0 or fps <= 0:
        raise ValueError("视频时长和帧率必须为正数。")
    if any(n <= 0 or n % 2 for n in size):
        raise ValueError("视频宽度和高度必须是正偶数。")

    def check_cancel() -> None:
        if cancel is not None and cancel.is_set():
            raise InterruptedError("已取消导出。")

    check_cancel()
    audio = _audio_args(audio_mode, path, ffmpeg)
    width, height = size
    frame_count = max(1, math.ceil(duration * fps - 1e-9))
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output.parent, suffix=".mp4", delete=False) as tmp:
        temp_path = Path(tmp.name)
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s:v", f"{width}x{height}",
        "-framerate", str(fps), "-i", "pipe:0", "-i", str(path),
        "-map", "0:v:0", "-map", "1:a:0", "-t", f"{duration:.9f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-pix_fmt", "yuv420p", *audio, "-movflags", "+faststart", str(temp_path),
    ]
    try:
        # A regular file drains diagnostics even while the input pipe blocks.
        with tempfile.TemporaryFile() as errors, _start_encoder(command, errors) as process:
            assert process.stdin is not None
            pipe_error = None
            try:
                progress(0.0)
                frames = _ordered_frames((render, *extra_renderers), frame_count, fps, check_cancel)
                with closing(frames):
                    for index, frame in enumerate(frames):
                        if frame.mode != "RGB" or frame.size != size:
                            raise ValueError("渲染帧必须为指定分辨率的 RGB 图像。")
                        data = memoryview(frame.tobytes())
                        try:
                            while data:
                                written = process.stdin.write(data)
                                if not written:
                                    raise BrokenPipeError("FFmpeg 已关闭输入。")
                                data = data[written:]
                        except OSError as exc:
                            # A closed pipe can also be EINVAL on Windows.
                            pipe_error = exc
                            break
                        progress((index + 1) / (frame_count + 1))
                process.stdin.close()
                while process.poll() is None:
                    check_cancel()
                    try:
                        process.wait(timeout=0.25)
                    except subprocess.TimeoutExpired:
                        pass
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
            check_cancel()
            if pipe_error or process.returncode or not temp_path.stat().st_size:
                errors.seek(0)
                detail = errors.read().decode("utf-8", "replace").strip()[-1000:]
                raise RuntimeError(
                    f"FFmpeg 编码失败。请检查 libx264 支持、输出空间和音频模式。\n{detail}"
                ) from pipe_error
        temp_path.replace(output)
        progress(1.0)
    finally:
        temp_path.unlink(missing_ok=True)
