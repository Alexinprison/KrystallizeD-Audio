"""Import and output operations used by the desktop and command line interfaces."""
from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

from .artwork import theme_art
from .background import protect_media
from .analysis import Analysis, analyze, analyze_wav
from .layout import Layout
from .media import AUDIO_EXTENSIONS, Track, export_video, find_ffmpeg, read_track
from .render import Renderer

PROFILES = {"draft": ((1280, 720), 30), "final": ((1920, 1080), 60)}
AUDIO_MODES = {"auto": "自动保真", "aac": "AAC 兼容", "alac": "ALAC 无损"}


def clip_duration(seconds: float | None, duration: float) -> float:
    if seconds is None:
        return duration
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("请填写大于零的截取秒数，或留空导出整首。")
    return min(seconds, duration)


def load_cover(path: Path) -> Image.Image:
    try:
        with Image.open(path) as image:
            image.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
            return ImageOps.exif_transpose(image).convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError(f"封面无法读取，请检查图片文件和路径：{path}") from exc


@dataclass
class Project:
    path: Path
    track: Track
    analysis: Analysis
    ffmpeg: str | None

    @classmethod
    def open(cls, path: Path, seconds=None, progress=lambda _: None, cancel=None):
        path = path.expanduser().absolute()
        if not path.is_file():
            raise FileNotFoundError(f"找不到音频文件：{path}")
        if path.suffix.lower() not in AUDIO_EXTENSIONS:
            raise ValueError(f"不支持此格式。请选择 {'、'.join(AUDIO_EXTENSIONS)}。")
        try:
            ffmpeg = find_ffmpeg()
        except FileNotFoundError:
            if path.suffix.lower() not in (".wav", ".wave"):
                raise
            return cls(path, Track(path.stem, "未知艺术家", None),
                       analyze_wav(path, seconds, progress, cancel), None)
        return cls(path, read_track(path, ffmpeg),
                   analyze(path, ffmpeg, seconds, progress, cancel), ffmpeg)

    def export(self, output: Path, layout: Layout, profile: str = "draft", seconds=None,
               audio_mode: str = "auto", progress=lambda _: None, cancel=None, medley: bool = False) -> None:
        protect_media(layout, output)
        duration = clip_duration(seconds, self.analysis.duration)
        size, fps = PROFILES[profile]
        ffmpeg = self.ffmpeg or find_ffmpeg()
        if not self.track.cover and (layout.layers["cover"].visible or layout.fx.background == "cover"):
            theme_art(layout.fx.theme)  # Warm shared procedural artwork before starting render threads.
        # Share the immutable audio features, keep mutable image caches private.
        # Large custom layers need scratch buffers, so limit concurrency there.
        cores = os.cpu_count() or 1
        workers = 3 if cores >= 10 else (2 if cores >= 5 else 1)
        videos = {e.image for e in layout.composition or () if e.style == "video" and e.visible}
        if layout.fx.background == "video":
            videos.add(layout.fx.image)
        if (layout.layers["cover"].scale > 1.6 or len(layout.composition or ()) > 20
                or len(videos) > 1 or (medley and videos)):
            workers = 1
        if medley:
            from .medley import Medley
            if not self.track.cover:
                for key in ("prism", "voltage", "eclipse"):
                    theme_art(key)
            views = [Medley(self.analysis, self.track, size, duration, camera=layout.fx, response=layout.response) for _ in range(workers)]
        else:
            views = [Renderer(self.analysis, self.track, layout, size, duration) for _ in range(workers)]
        try:
            export_video(self.path, output, ffmpeg, duration, fps, size, views[0].frame,
                         progress, cancel, audio_mode, extra_renderers=tuple(v.frame for v in views[1:]))
        finally:
            for view in views:
                view.close()
