"""BPM transport button. Animation is driven by the same time as the canvas."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter, QColor
from PySide6.QtWidgets import QPushButton, QStyle, QStyleOptionButton

from .tempo_display import reading, flip


class TempoButton(QPushButton):
    _display = None

    def __init__(self, callback):
        super().__init__("设置 BPM")
        self.clicked.connect(callback)
        self.setObjectName("quiet")
        self.setFixedHeight(29)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("手动输入速度、变速点和时间偏移")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def show_tempo(self, analysis, position):
        display = reading(analysis, position)
        if display == self._display:
            return
        self._display = display
        text = display.label() if display.value else "设置 BPM"
        if self.text() != text:
            self.setText(text)
        self.update()

    def paintEvent(self, event):
        display = self._display
        if not display or display.progress >= 1 or not self.isEnabled():
            super().paintEvent(event)
            return
        option = QStyleOptionButton()
        self.initStyleOption(option)
        option.text = ""
        painter = QPainter(self)
        self.style().drawControl(QStyle.ControlElement.CE_PushButton, option, painter, self)
        ratio = self.devicePixelRatioF()
        w, h = round(self.width()*ratio), round(self.height()*ratio)
        fmt = QImage.Format.Format_RGBA8888_Premultiplied

        def label(text):
            canvas = QImage(w, h, fmt)
            canvas.setDevicePixelRatio(ratio)
            canvas.fill(Qt.GlobalColor.transparent)
            p = QPainter(canvas)
            p.setPen(QColor("#e0e7ef"))
            p.setFont(self.font())
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, text)
            p.end()
            return np.frombuffer(canvas.constBits(), np.uint8).reshape(h, w, 4).copy()

        pixels = flip(label(display.label(previous=True)), label(display.label()), display.progress)
        layer = QImage(pixels.data, w, h, 4*w, fmt)
        layer.setDevicePixelRatio(ratio)
        painter.drawImage(0, 0, layer)
        painter.end()
