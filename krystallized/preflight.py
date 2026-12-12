"""Choose the import workflow, including a metadata-only layout preview."""
from __future__ import annotations

import math
from pathlib import Path
import re

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QButtonGroup, QDialog

from .analysis import Analysis, _check_cancel
from .media import Track, _capture, _check_audio, _parse_tags, _read_cover, find_ffmpeg
from .project import Project
from .studio_widgets import ACCENT, BG, DECK, INK, MUTED, TEXT, button, draw_symbol, font, label, layout, row


def _empty(duration: float) -> Analysis:
    # No PCM or FFT buffers are needed to place artwork. The repeated views
    # keep the existing frame-index contract while storing just two scalars.
    n = max(1, math.ceil(60*duration))
    zero = np.array(0., np.float32)
    silence = np.broadcast_to(zero, (n,))
    matrix = np.broadcast_to(zero, (n, 64))
    return Analysis(
        duration=duration, bpm=0., fps=60, wave=matrix, spectrum=matrix,
        rms=silence, onset=silence, beat=np.broadcast_to(False, (n,)),
        pulse=silence, centroid=silence, chroma=np.broadcast_to(zero, (n, 12)),
        bass=silence, beat_strength=silence,
    )


def open_lazy(path, progress=lambda _: None, cancel=None) -> Project:
    """Read tags, duration and cover. Never request a stream of audio samples."""
    _check_cancel(cancel)
    path = Path(path).expanduser().absolute()
    _check_audio(path)
    ffmpeg = find_ffmpeg()
    progress(0.)
    _check_cancel(cancel)
    result = _capture([
        ffmpeg, "-nostdin", "-hide_banner", "-i", str(path),
        "-map_metadata", "0", "-map_metadata", "0:s:a:0",
        "-t", "0", "-f", "ffmetadata", "pipe:1",
    ])
    _check_cancel(cancel)
    if result.returncode or not re.search(rb"^\s*Stream #0:\d+[^\n]*?: Audio:", result.stderr, re.M):
        raise ValueError(f"无法读取音频，请检查文件格式或尝试预分析。\n{path.name}")
    found = re.search(rb"^\s*Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", result.stderr, re.M)
    duration = 0.
    if found:
        hours, minutes, seconds = map(float, found.groups())
        duration = hours*3600 + minutes*60 + seconds
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("无法从文件头读取音频时长。请重新导入并选择「预分析音频」。")
    tags = _parse_tags(result.stdout)
    progress(.65)
    _check_cancel(cancel)
    has_cover = re.search(rb"^\s*Stream #0:\d+[^\n]*?: Video:", result.stderr, re.M)
    track = Track(tags.get("title") or path.stem,
                  tags.get("artist") or tags.get("album_artist") or "未知艺术家",
                  _read_cover(path, ffmpeg) if has_cover else None)
    _check_cancel(cancel)
    project = Project(path, track, _empty(duration), ffmpeg)
    progress(1.)
    return project


_MODES = {
    "analyze": ("预分析音频", "提取节拍、波形和频谱，可直接预览音乐动效。", "wave", ACCENT),
    "drums": ("预分析并分离鼓组", "内置精细模型离线处理，耗时和内存占用较高。", "spectrum", "#baabff"),
    "direct": ("直接打开", "只读时长、标签和封面。导出时再分析。", "layers", "#7acaff"),
}


class _Option(QAbstractButton):
    def __init__(self, mode):
        super().__init__()
        self.title, self.info, self.glyph, self.color = _MODES[mode]
        self.setAccessibleName(self.title)
        self.setAccessibleDescription(self.info)
        self.setToolTip(self.info)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(71)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        active = self.isChecked()
        tint = QColor(self.color)
        background = QColor(DECK if not self.underMouse() else "#1f2939")
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setBrush(background)
        p.setPen(QPen(tint if active else QColor("#44526b" if self.hasFocus() else "#283141"), 1.25))
        p.drawRoundedRect(rect, 9, 9)
        if active:
            wash = QColor(tint)
            wash.setAlpha(15)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(wash)
            p.drawRoundedRect(rect, 9, 9)
        mark = QColor(tint)
        mark.setAlpha(23)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(mark)
        p.drawRoundedRect(QRectF(15, 17, 37, 37), 8, 8)
        draw_symbol(p, self.glyph, 22, 24, 23, self.color)
        p.setPen(tint if active else QColor(INK))
        p.setFont(font(14, 600))
        p.drawText(QRectF(65, 10, self.width()-106, 23), Qt.AlignmentFlag.AlignVCenter, self.title)
        p.setPen(QColor(TEXT if active else "#a8b6cb"))
        p.setFont(font(12))
        width = self.width()-108
        caption = p.fontMetrics().elidedText(self.info, Qt.TextElideMode.ElideRight, width)
        p.drawText(QRectF(65, 35, width, 23), Qt.AlignmentFlag.AlignVCenter, caption)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(tint if active else QColor("#566784"), 1.5))
        dot = QPointF(self.width()-25, 35.5)
        p.drawEllipse(dot, 7.5, 7.5)
        if active:
            p.setBrush(tint)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(dot, 4.5, 4.5)
        p.end()


class Preflight(QDialog):
    """Return a mode only on acceptance. Closing leaves the open song alone."""

    def __init__(self, host, path: Path):
        super().__init__(host)
        self.mode = "analyze"
        self.setWindowTitle("导入音频")
        self.setFixedWidth(min(536, max(405, self.screen().availableGeometry().width()-32)))
        content = layout(self, pad=(22, 18, 22, 18), gap=9)
        content.addWidget(label("是否预分析音频？", INK, 19, 650))
        track = label("", MUTED, 12)
        name = Path(path).name
        track.setText(track.fontMetrics().elidedText(name, Qt.TextElideMode.ElideMiddle, self.width()-48))
        track.setToolTip(name)
        content.addWidget(track)
        content.addSpacing(4)
        self.group = QButtonGroup(self)
        self.buttons = {}
        for key in _MODES:
            choice = _Option(key)
            self.buttons[key] = choice
            self.group.addButton(choice)
            choice.toggled.connect(lambda checked, option=key: self._choose(option) if checked else None)
            content.addWidget(choice)
        tip = label("可以先手填 BPM 排版，也可预分析后在「鼓轨」菜单选择快速分离。", MUTED, 12)
        tip.setWordWrap(True)
        content.addWidget(tip)
        content.addSpacing(3)
        actions = row(gap=10)
        actions.addStretch()
        self.cancel = button("取消", self.reject, kind="quiet")
        actions.addWidget(self.cancel)
        self.confirm = button("开始分析", self.accept, kind="primary", color=BG)
        self.confirm.setDefault(True)
        actions.addWidget(self.confirm)
        content.addLayout(actions)
        self.buttons["analyze"].setChecked(True)
        self.buttons["analyze"].setFocus()

    def _choose(self, key):
        self.mode = key
        self.confirm.setText({"analyze": "开始分析", "drums": "分析并分离", "direct": "直接打开"}[key])

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            delta = 1 if event.key() == Qt.Key.Key_Down else -1
            choices = list(self.buttons)
            active = self.buttons[choices[(choices.index(self.mode)+delta) % len(choices)]]
            active.setFocus()
            active.setChecked(True)
        else:
            super().keyPressEvent(event)
