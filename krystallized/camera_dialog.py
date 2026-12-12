"""Drum-level camera transfer editor. All edits stay local until accepted."""
from __future__ import annotations

from dataclasses import replace

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QDialog, QDoubleSpinBox, QWidget

from .camera_curve import (
    DEFAULT_THRESHOLD, MAX_POINTS, MAX_THRESHOLD, MAX_ZOOM, MIN_THRESHOLD,
    default_curve, knots, response,
)
from .studio_widgets import (
    ACCENT, BG, INK, MONO, MUTED, TEXT, Choice, Trackbar, button, font, label, layout, row,
)


_GATE = "#ffb676"
_STRONG = [[-12., .16], [-6., .68], [0., 1.]]


class _Graph(QWidget):
    def __init__(self, dialog, levels):
        super().__init__()
        self.dialog = dialog
        self.drag = None
        self.setMinimumSize(400, 220)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAccessibleName("鼓轨电平与镜头推进幅度曲线")
        self.histogram = None
        if levels is not None:
            # Show the level distribution to help set the threshold. Exclude
            # silence and use a square-root scale to retain rare transients.
            counts = np.histogram(levels, bins=60, range=(MIN_THRESHOLD, 0.))[0]
            self.histogram = np.sqrt(counts / max(1, counts.max()))

    def plot(self):
        return QRectF(self.rect()).adjusted(52, 18, -22, -36)

    def pos(self, db, amp):
        box = self.plot()
        return QPointF(box.right() - box.width()*db/MIN_THRESHOLD,
                       box.bottom() - box.height()*amp)

    def coords(self, point):
        box = self.plot()
        db = MIN_THRESHOLD * (box.right()-point.x())/box.width()
        amp = (box.bottom()-point.y())/box.height()
        return max(MIN_THRESHOLD, min(0., round(db, 1))), max(0., min(1., round(amp, 2)))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor(BG))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(self.rect()), 9, 9)
        box = self.plot()
        d = self.dialog
        gate = d.threshold.value()
        x0 = self.pos(gate, 0.).x()
        p.fillRect(QRectF(box.left(), box.top(), x0-box.left(), box.height()), QColor("#151923"))
        p.setFont(font(11, name=MONO))
        mid = Qt.AlignmentFlag.AlignCenter
        for amp in (0., .25, .5, .75, 1.):
            y = self.pos(0., amp).y()
            p.setPen(QPen(QColor("#242e3f"), 1))
            p.drawLine(QPointF(box.left(), y), QPointF(box.right(), y))
            p.setPen(QColor(MUTED))
            p.drawText(QRectF(0, y-9, 48, 18), mid, f"{amp:.0%}")
        for db in range(-60, 1, 10):
            x = self.pos(db, 0.).x()
            p.setPen(QPen(QColor("#212938"), 1))
            p.drawLine(QPointF(x, box.top()), QPointF(x, box.bottom()))
            p.setPen(QColor(MUTED))
            p.drawText(QRectF(x-19, box.bottom()+6, 38, 20), mid, str(db))
        if self.histogram is not None:
            width = box.width()/len(self.histogram)
            for j, value in enumerate(self.histogram):
                h = box.height()*value*.5
                r = QRectF(box.left()+j*width, box.bottom()-h, width-1.5, h)
                p.fillRect(r, QColor("#38455f" if r.center().x() > x0 else "#252b37"))
        points = [self.pos(*pt) for pt in knots(gate, d.points)]
        path = QPainterPath(points[0])
        for pt in points[1:]:
            path.lineTo(pt)
        fill = QPainterPath(path)
        fill.lineTo(box.bottomRight())
        fill.closeSubpath()
        gradient = QLinearGradient(box.topLeft(), box.bottomLeft())
        gradient.setColorAt(0., QColor(101, 242, 214, 72))
        gradient.setColorAt(1., QColor(101, 242, 214, 10))
        p.fillPath(fill, gradient)
        p.setPen(QPen(QColor(ACCENT), 2.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.setPen(QPen(QColor(_GATE), 1.2, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(x0, box.top()), points[0])
        if d.current is not None and d.current >= MIN_THRESHOLD:
            x = self.pos(d.current, 0.).x()
            p.setPen(QPen(QColor("#c2afff"), 1.5))
            p.drawLine(QPointF(x, box.top()), QPointF(x, box.bottom()))
        for j, pt in enumerate(points):
            p.setPen(QPen(QColor(BG), 1.7))
            p.setBrush(QColor(_GATE if not j else ACCENT))
            p.drawEllipse(pt, 5.3, 5.3)
        p.end()

    def mousePressEvent(self, event):
        d = self.dialog
        gate = d.threshold.value()
        point = event.position()
        db, amp = self.coords(point)
        if not self.plot().adjusted(-8, -8, 8, 8).contains(point):
            return
        right = event.button() == Qt.MouseButton.RightButton
        if not right and event.button() != Qt.MouseButton.LeftButton:
            return
        for j, (x, y) in enumerate(d.points or default_curve(gate)):
            if x > gate and (point-self.pos(x, y)).manhattanLength() < 12:
                if right:
                    if x < 0.:
                        d.custom()
                        d.points.pop(j)
                        d.refresh()
                else:
                    self.drag = j
                return
        if right:
            return
        if abs(point.x() - self.pos(gate, 0.).x()) < 6:
            self.drag = "gate"
            return
        if db <= gate or db >= 0.:
            return
        d.custom()
        # A vertical click at an existing dB edits that knot, never creates a
        # duplicate dB entry or a nearly vertical accidental segment.
        for j, (x, y) in enumerate(d.points):
            if x > gate and abs(x-db) < .45:
                self.drag = j
                d.points[j][1] = amp
                d.refresh()
                return
        if len(d.points) >= MAX_POINTS:
            d.hint.setText(f"最多 {MAX_POINTS} 个控制点。右键删除后可继续添加。")
            return
        d.points.append([db, amp])
        d.points.sort()
        self.drag = d.points.index([db, amp])
        d.refresh()

    def mouseMoveEvent(self, event):
        d = self.dialog
        db, amp = self.coords(event.position())
        if self.drag == "gate":
            d.threshold.setValue(db)
            return
        if self.drag is not None:
            d.custom()
            j = self.drag
            if j == len(d.points)-1:
                db = 0.
            else:
                left = max(d.threshold.value(), d.points[j-1][0] if j else MIN_THRESHOLD)
                right = d.points[j+1][0]
                if right-left < .2:
                    db = d.points[j][0]
                else:
                    db = min(right-.1, max(left+.1, db))
            d.points[j] = [db, amp]
            d.refresh()
        level = response(db, d.threshold.value(), d.points)
        d.hint.setText(f"{db:.1f} dBFS    →    {level:.0%}    ·    推近 {d.zoom()*level:.2%}")

    def mouseReleaseEvent(self, event):
        self.drag = None
        self.dialog.refresh()

    def leaveEvent(self, event):
        if self.drag is None:
            self.dialog.refresh()


class CameraDialog(QDialog):
    """Use the values property after exec() succeeds."""

    def __init__(self, parent, fx, audio=None, position=0.):
        super().__init__(parent)
        self.original = fx
        self.setWindowTitle("鼓组 · 镜头推进")
        self.resize(min(660, self.screen().availableGeometry().width()-32), 520)
        content = layout(self, pad=(22, 17, 22, 18), gap=10)
        head = row(gap=12)
        head.addWidget(label("镜头推进", INK, 19, 650))
        head.addStretch()
        self.preset = Choice({"default":"默认曲线", "linear":"线性", "strong":"突出强拍",
                              "custom":"自定义"}, self.choose)
        self.preset.setMinimumWidth(132)
        head.addWidget(self.preset)
        content.addLayout(head)
        levels = getattr(audio, "drum_db", None)
        self.current = None
        if levels is not None and len(levels):
            frame = int((position - audio.drum_delay)*audio.fps)
            self.current = float(levels[frame]) if 0 <= frame < len(levels) else -120.
            value = f"{self.current:.1f}" if self.current > -120 else "−∞"
            msg = f"鼓轨电平分布   ·   当前 {value} dBFS   ·   最高 {levels.max():.1f} dBFS"
        else:
            msg = "先设置曲线，添加鼓轨并启用「动画跟随鼓组」后生效。"
        content.addWidget(label(msg, TEXT, 12))
        self.graph = _Graph(self, levels)
        content.addWidget(self.graph, 1)
        hint_row = row()
        self.hint = label("", ACCENT, 12)
        hint_row.addWidget(self.hint)
        hint_row.addStretch()
        hint_row.addWidget(label("鼓轨电平  ·  dBFS", MUTED, 12))
        content.addLayout(hint_row)
        self.threshold = self._control(content, "触发阈值", MIN_THRESHOLD, MAX_THRESHOLD, " dBFS")
        self.amount = self._control(content, "推进幅度", 0., 100., " %")
        note = label("橙线左侧不触发推进。点击加点，拖动调整，右键删除。", MUTED, 12)
        note.setWordWrap(True)
        content.addWidget(note)
        actions = row(gap=10)
        actions.addWidget(button("还原", self.reset, kind="quiet"))
        actions.addStretch()
        actions.addWidget(button("取消", self.reject, kind="quiet"))
        self.confirm = button("应用", self.accept, kind="primary")
        self.confirm.setDefault(True)
        actions.addWidget(self.confirm)
        content.addLayout(actions)
        self.reset()

    def _control(self, content, name, low, high, suffix):
        line = row(gap=12)
        line.addWidget(label(name, TEXT, 13))
        bar = Trackbar(int(high*10))
        bar.setRange(int(low*10), int(high*10))
        bar.setAccessibleName(name)
        spin = QDoubleSpinBox()
        spin.setAccessibleName(name)
        spin.setRange(low, high)
        spin.setSuffix(suffix)
        spin.setDecimals(1)
        spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        spin.setKeyboardTracking(False)
        spin.setFixedSize(106, 29)
        spin.setStyleSheet("QDoubleSpinBox {background:#1b2230; border:1px solid #2b3546;"
                           "border-radius:6px; padding:0 8px;} QDoubleSpinBox:focus {border-color:#49b3a6;}"
                           "QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {width:0; height:0;}")
        def update(value):
            bar.setValue(round(value*10))
            self.refresh()
        spin.valueChanged.connect(update)
        bar.valueChanged.connect(lambda value: spin.setValue(value/10))
        line.addWidget(bar, 1)
        line.addWidget(spin)
        content.addLayout(line)
        return spin

    def reset(self):
        self.points = [pair.copy() for pair in self.original.push_curve]
        self.threshold.setValue(self.original.push_threshold)
        self.amount.setValue(self.original.push*100)
        self.refresh()

    def choose(self, mode):
        if mode == "custom":
            self.custom()
        elif mode == "linear":
            self.points = [[0., 1.]]
        elif mode == "strong":
            self.points = [p.copy() for p in _STRONG]
            self.threshold.setValue(-18.)
        else:
            self.points = []
            self.threshold.setValue(DEFAULT_THRESHOLD)
        self.refresh()

    def custom(self):
        if not self.points:
            self.points = default_curve(self.threshold.value())

    def zoom(self):
        return MAX_ZOOM * replace(self.original, push=self.amount.value()/100).amount("push")

    def refresh(self):
        mode = ("default" if not self.points else "linear" if self.points == [[0., 1.]]
                else "strong" if self.points == _STRONG and self.threshold.value() == -18.
                else "custom")
        self.preset.select(mode)
        self.hint.setText(f"推进幅度  ·  满幅时推近 {self.zoom():.2%}")
        self.graph.update()

    @property
    def values(self):
        return dict(push=self.amount.value()/100,
                    push_threshold=self.threshold.value(),
                    push_curve=[pair.copy() for pair in self.points])
