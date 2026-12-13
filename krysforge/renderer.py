"""预览会话：把编辑器里的 Layout 交给原版 Renderer 渲染。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from .compat import Engine, EngineUnavailable
from .demo_audio import make_demo_analysis

_UNSET = object()


class PreviewError(RuntimeError):
    pass


class PreviewSession:
    """维护一个可复用的原版 Renderer。

    结构（主题、图层增删、原生/自由模式）变化时重建 Renderer；
    普通参数变化直接交给渲染器逐帧读取 Layout。
    """

    def __init__(self, engine: Engine, layout, *, size: tuple[int, int] = (960, 540),
                 bpm: float = 120.0, duration: float = 12.0,
                 title: str = "YOUR SOUND", artist: str = "KrysForge",
                 cover_path: str | Path | None = None):
        self.engine = engine
        self.layout = layout
        self.size = size
        self.bpm = bpm
        self.duration = duration
        self.title = title
        self.artist = artist
        self.cover_path = Path(cover_path) if cover_path else None
        self._cover: Image.Image | None = None
        self._cover_key: tuple | None = None
        self._analysis = make_demo_analysis(engine, self.duration, self.bpm, seed=7)
        self._renderer = None
        self._signature: tuple | None = None
        self._last_error: str | None = None
        self._build(force=True)

    # ------------------------------------------------------------------
    def _build(self, force: bool = False) -> None:
        signature = self._structure_signature()
        if force or self._renderer is None or signature != self._signature:
            self._close_renderer()
            track = self.engine.Track(self.title, self.artist, self._cover_image())
            try:
                self._renderer = self.engine.Renderer(
                    self._analysis, track, self.layout, self.size, self.duration)
            except Exception as exc:  # 渲染内核的素材/字体错误统一转成可读信息
                self._renderer = None
                self._last_error = str(exc)
                raise PreviewError(f"预览初始化失败：{exc}") from exc
            self._signature = signature
        elif getattr(self._renderer, "track", None) is not None:
            self._renderer.track.title = self.title
            self._renderer.track.artist = self.artist
            self._renderer.track.cover = self._cover_image()

    def _structure_signature(self) -> tuple:
        layout = self.layout
        composition = layout.composition or ()
        items = tuple((e.uid, e.kind, e.style, e.native) for e in composition)
        return (
            id(layout),
            layout.fx.theme, layout.mode, layout.palette, layout.fx.background,
            str(layout.fx.image), items, self.size,
        )

    def _close_renderer(self) -> None:
        if self._renderer is not None:
            try:
                self._renderer.close()
            except Exception:
                pass
            self._renderer = None

    def close(self) -> None:
        self._close_renderer()

    # ------------------------------------------------------------------
    def _cover_image(self) -> Image.Image | None:
        if self.cover_path:
            key = (str(self.cover_path), self.cover_path.stat().st_mtime_ns
                   if self.cover_path.exists() else 0)
            if self._cover is None or self._cover_key != key:
                try:
                    with Image.open(self.cover_path) as image:
                        image = ImageOps.exif_transpose(image).convert("RGB")
                        image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
                        self._cover = image.copy()
                    self._cover_key = key
                except (OSError, ValueError):
                    self._cover = None
                    self._cover_key = key
            return self._cover
        try:
            return self.engine.theme_art(self.layout.fx.theme)
        except Exception:
            return None

    # ------------------------------------------------------------------
    def set_layout(self, layout) -> None:
        self.layout = layout
        self._build()

    def set_track(self, *, title: str | None = None, artist: str | None = None,
                  cover_path=_UNSET) -> None:
        if title is not None:
            self.title = title
        if artist is not None:
            self.artist = artist
        if cover_path is not _UNSET:
            self.cover_path = Path(cover_path) if cover_path else None
        self._build()

    def set_timing(self, *, bpm: float | None = None, duration: float | None = None) -> None:
        if bpm is not None:
            self.bpm = max(40.0, min(240.0, float(bpm)))
        if duration is not None:
            self.duration = max(2.0, min(120.0, float(duration)))
        self._close_renderer()
        self._analysis = make_demo_analysis(self.engine, self.duration, self.bpm, seed=7)
        self._build(force=True)

    # ------------------------------------------------------------------
    def render(self, seconds: float) -> Image.Image:
        if self._renderer is None:
            self._build()
        try:
            return self._renderer.frame(seconds)
        except Exception as exc:
            raise PreviewError(f"预览渲染失败：{exc}") from exc

    def render_size(self, seconds: float, size: tuple[int, int]) -> Image.Image:
        """按指定尺寸离屏渲染（导出 PNG / ZIP 预览图）。"""
        if self._renderer is None:
            self._build()
        if tuple(size) == tuple(self.size):
            return self.render(seconds)
        temp = None
        try:
            temp = self.engine.Renderer(self._analysis, self._renderer.track, self.layout,
                                        tuple(size), self.duration)
            return temp.frame(seconds)
        finally:
            if temp is not None:
                try:
                    temp.close()
                except Exception:
                    pass

    def thumbnail(self, seconds: float, size: tuple[int, int]) -> Image.Image:
        image = self.render(seconds)
        return ImageOps.fit(image, size, Image.Resampling.LANCZOS)

    @property
    def analysis(self):
        return self._analysis

    @property
    def error(self) -> str | None:
        return self._last_error
