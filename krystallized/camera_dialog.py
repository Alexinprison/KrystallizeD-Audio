"""Camera source, response and envelope editor. All edits stay local until accepted."""
from __future__ import annotations

from bisect import bisect_left
from dataclasses import replace
from pathlib import Path
from time import monotonic

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDoubleSpinBox, QFileDialog, QMessageBox, QStackedWidget, QWidget,
)

from .camera_curve import (
    DEFAULT_THRESHOLD, MAX_POINTS, MAX_THRESHOLD, MAX_ZOOM, MIN_THRESHOLD,
    CAMERA_MODES, camera_decay, default_curve, drum_amplitude, event_amplitude, knots,
    level_source, meter_db, response,
)
from .midi import read_midi
from .playback import Player
from .rhythm import BEAT_SOURCES, event_times
from .studio_widgets import (
    ACCENT, BG, INK, MONO, MUTED, TEXT, Choice, Segments, Trackbar, button, font, label, layout, row, rule,
)


_GATE = "#ffb676"
_STRONG = [[-12., .16], [-6., .68], [0., 1.]]


class _Meter(QWidget):
    """Current RMS level and the transfer curve's input threshold on a fixed scale."""
    def __init__(self, dialog):
        super().__init__()
        self.dialog = dialog
        self.setFixedHeight(18)
        self.setAccessibleName("当前电平 dBFS")
        self.setToolTip("绿条为当前 RMS，橙线为电平阈值。刻度与下方曲线相同。")

    def paintEvent(self, event):
        p = QPainter(self)
        d = self.dialog
        width = self.width() - 74
        current = max(-60., d.current if d.current is not None else -120.)
        p.fillRect(QRectF(52, 4, width, 10), QColor("#202c3b"))
        gradient = QLinearGradient(52, 0, width+52, 0)
        for at, color in ((0., "#338c83"), (.75, ACCENT), (.9, _GATE), (1., "#ff8e8e")):
            gradient.setColorAt(at, QColor(color))
        p.fillRect(QRectF(52, 4, width*(1+current/60), 10), gradient)
        for i in range(1, 60):
            p.fillRect(QRectF(52+width*i/60, 4, 1, 10), QColor(BG))
        p.fillRect(QRectF(51+width*(1+d.threshold.value()/60), 1, 2, 16), QColor(_GATE))
        p.end()


class _Graph(QWidget):
    def __init__(self, dialog, levels):
        super().__init__()
        self.dialog = dialog
        self.drag = None
        self.setMinimumSize(400, 162)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAccessibleName("电平与推进幅度曲线")
        self.set_levels(levels)

    def set_levels(self, levels):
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
            at = self.pos(d.current, response(d.current, gate, d.points))
            p.setPen(QPen(QColor("#c2afff"), 1., Qt.PenStyle.DotLine))
            p.drawLine(QPointF(box.left(), at.y()), at)
            p.setBrush(QColor("#c2afff"))
            p.drawEllipse(at, 4.5, 4.5)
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


class _Triggers(QWidget):
    """Show one detailed window and a scrub strip for the full event track."""

    def __init__(self, dialog, position, duration):
        super().__init__()
        self.dialog = dialog
        self.position = position
        self.duration = duration
        self.center = None
        self.setMinimumSize(400, 162)
        self.setAccessibleName("触发点和镜头推进预览")

    def strip(self):
        return QRectF(56, self.height()-32, self.width()-84, 18)

    def length(self):
        d = self.dialog
        tail = (d.attack.value() + d.sustain.value() + d.decay.value())/1000
        return max(1., self.duration, d.notes[-1] + d.event_offset + max(.5, tail))

    def mousePressEvent(self, event):
        if (len(self.dialog.notes) and event.button() == Qt.MouseButton.LeftButton
                and self.strip().adjusted(-4, -4, 4, 4).contains(event.position())):
            x = (event.position().x() - self.strip().left()) / self.strip().width()
            self.center = self.length() * max(0., min(1., x))
            if self.center < self.duration:
                self.dialog.seek.setValue(round(self.center*1000))
            self.update()

    def paintEvent(self, event):
        d = self.dialog
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor(BG))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(self.rect()), 9, 9)
        mid = Qt.AlignmentFlag.AlignCenter
        if not len(d.notes):
            p.setFont(font(15, 600))
            p.setPen(QColor(INK))
            midi = d.camera_mode == "trigger"
            p.drawText(self.rect().translated(0, -16), mid, "请选择 .mid 或 .midi 文件" if midi else
                       f"当前音频没有可用的{CAMERA_MODES[d.camera_mode]}")
            p.setFont(font(12))
            p.setPen(QColor(MUTED))
            p.drawText(self.rect().translated(0, 14), mid, "每个 Note On 触发一次推进，同时按下的音符合并。" if midi else
                       "请先分析音频，或用手动 BPM 设置小节下拍。")
            p.end()
            return

        fx = replace(d.original, **d.values)
        total = self.length()
        span = min(total, max(4., 1.5*(fx.push_attack + fx.push_sustain + camera_decay(fx))))
        # Initially show a note near the playhead, even on long, sparse files.
        center = self.center
        if center is None:
            j = bisect_left(d.notes, self.position-d.event_offset)
            nearest = min(d.notes[max(0, j-1):j+1], key=lambda t: abs(t+d.event_offset-self.position))
            center = nearest + d.event_offset + span*.25
        left = max(0., min(total-span, center - span*.5))
        strip = self.strip()
        box = QRectF(strip.left(), 16, strip.width(), strip.top()-50)
        p.setFont(font(11, name=MONO))
        for i in range(5):
            x = box.left() + box.width()*i/4
            y = box.bottom() - box.height()*i/4
            p.setPen(QPen(QColor("#242e3f"), 1))
            p.drawLine(QPointF(box.left(), y), QPointF(box.right(), y))
            p.drawLine(QPointF(x, box.top()), QPointF(x, box.bottom()))
            p.setPen(QColor(MUTED))
            p.drawText(QRectF(0, y-9, 52, 18), mid, f"{MAX_ZOOM*i/4:.2%}")
            p.drawText(QRectF(x-38, box.bottom()+6, 76, 18), mid, f"{left+span*i/4:.2f}")
        p.fillRect(strip, QColor("#1b2230"))
        p.fillRect(QRectF(strip.left()+left/total*strip.width(), strip.top(),
                          strip.width()*span/total, strip.height()), QColor("#285350"))
        # Cap paint work at one line per occupied pixel, even for dense scores.
        notes = np.asarray(d.notes) + d.event_offset
        for area, start, length in ((strip, 0., total), (box, left, span)):
            p.setPen(QPen(QColor(_GATE if area == strip else "#825839"), 1.2))
            visible = notes[(notes >= start) & (notes <= start+length)]
            for column in np.unique(np.rint((visible-start) * area.width()/length)):
                x = area.left()+column
                p.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))

        # Sample the exact same seekable envelope as the renderer.
        path = QPainterPath()
        scale = box.height() * fx.amount("push")
        for column in range(int(box.width())+1):
            seconds = left + span*column/box.width()
            y = box.bottom() - scale*event_amplitude(fx, d.notes, seconds-d.event_offset)
            (path.lineTo if column else path.moveTo)(box.left()+column, y)
        p.setPen(QPen(QColor(ACCENT), 2.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.setPen(QPen(QColor("#c2afff"), 1.4))
        for area, start, length in ((strip, 0., total), (box, left, span)):
            if start <= d.position <= start+length:
                x = area.left() + (d.position-start)*area.width()/length
                p.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
        p.end()


class CameraDialog(QDialog):
    """Use the values property after exec() succeeds."""

    def __init__(self, parent, fx, audio=None, position=0.):
        super().__init__(parent)
        self.original = fx
        self.audio = audio
        self.position = position
        self.duration = getattr(audio, "duration", 0.)
        self.stem = getattr(audio, "drum_db", None) is not None
        self.independent = False
        self.source_name = "鼓轨" if self.stem else "原曲"
        song = getattr(parent, "song", None)
        self.drum_path = getattr(parent, "drum_path", None)
        self.mix_path = getattr(song, "path", None)
        self.path = self.drum_path if self.stem else self.mix_path
        self.ffmpeg = getattr(song, "ffmpeg", None)
        self.player = Player()
        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self._tick)
        self.finished.connect(self.stop_preview)
        self.timeline_events = {k: event_times(audio, k) for k in ("downbeat", "onset")}

        self.setWindowTitle("镜头推进")
        screen = self.screen().availableGeometry()
        self.resize(min(740, screen.width()-32), min(700, screen.height()-62))
        content = layout(self, pad=(22, 14, 22, 14), gap=7)
        head = row(gap=12)
        head.addWidget(label("镜头推进", INK, 19, 650))
        head.addStretch()
        self.mode = Segments(CAMERA_MODES, self.set_mode)
        self.mode.setFixedWidth(434)
        head.addWidget(self.mode)
        content.addLayout(head)
        transport = row(gap=8)
        transport.addWidget(label("节拍判定", TEXT, 12))
        self.beat_source = Choice(BEAT_SOURCES, lambda _: None)
        self.beat_source.setAccessibleName("节拍判定")
        self.beat_source.setToolTip("控制场景的节拍响应和图层重拍，独立于上方镜头模式。")
        transport.addWidget(self.beat_source)
        transport.addSpacing(6)
        self.play = button("试听"+self.source_name, self.toggle_preview, kind="quiet", height=30)
        self.play.setEnabled(bool(self.path and self.ffmpeg))
        transport.addWidget(self.play)
        self.seek = Trackbar(round(self.duration*1000))
        self.seek.setAccessibleName("试听位置")
        self.seek.setToolTip("拖动试听位置，双击回到开头。原播放头不会移动。")
        self.seek.setEnabled(self.duration > 0)
        self.seek.setValue(round(position*1000))
        self.seek.valueChanged.connect(self._seek)
        self.seek.sliderPressed.connect(self._scrub_start)
        self.seek.sliderReleased.connect(self._scrub_end)
        self.seek.reset.connect(lambda: self.seek.setValue(0))
        transport.addWidget(self.seek, 1)
        self.clock = label("", ACCENT, 12, family=MONO)
        self.clock.setMinimumWidth(76)
        transport.addWidget(self.clock)
        content.addLayout(transport)
        self.pages = QStackedWidget()
        self.pages.addWidget(self._audio_page(audio, position))
        self.pages.addWidget(self._trigger_page(audio, position))
        content.addWidget(self.pages, 1)
        content.addWidget(rule())
        info = row()
        self.peak = label("", ACCENT, 13, 600)
        info.addWidget(self.peak)
        info.addStretch()
        self.follow = QCheckBox("Decay 跟随节拍回弹")
        self.follow.setToolTip("勾选后沿用场景的节拍回弹时间，单独调整 Decay 会自动解除关联。")
        self.follow.setFont(font(12))
        self.follow.setStyleSheet("""
            QCheckBox { spacing: 7px; color: #c3cbdb; }
            QCheckBox::indicator { width: 12px; height: 12px; border: 1px solid #506078;
                                   border-radius: 4px; background: #1b2230; }
            QCheckBox::indicator:checked { background: #65f2d6; border-color: #65f2d6; }
            QCheckBox::indicator:hover { border-color: #65f2d6; }
        """)
        self.follow.setCursor(Qt.CursorShape.PointingHandCursor)
        info.addWidget(self.follow)
        content.addLayout(info)
        self.amount = self._control(content, "推进峰值", 0., 100., " %")
        self.envelope = QWidget()
        env = layout(self.envelope, gap=6)
        self.attack = self._control(env, "Attack  起势", 0, 2000, " ms")
        self.sustain = self._control(env, "Sustain  保持", 0, 3000, " ms")
        self.decay = self._control(env, "Decay  回落", 20, 5000, " ms")
        content.addWidget(self.envelope)
        self.smooth_line = QWidget()
        self.smoothing = self._control(layout(self.smooth_line), "平滑度", 0, 1000, " ms")
        self.smoothing.setToolTip("先读取电平曲线，再平滑输出。0 ms 即时跟随，时间越长变化越缓。")
        content.addWidget(self.smooth_line)
        self.decay.valueChanged.connect(self._custom_decay)
        self.follow.toggled.connect(self._link_decay)
        actions = row(gap=10)
        actions.addWidget(button("还原", self.reset, kind="quiet"))
        actions.addStretch()
        actions.addWidget(button("取消", self.reject, kind="quiet"))
        self.confirm = button("应用", self.accept, kind="primary")
        self.confirm.setDefault(True)
        actions.addWidget(self.confirm)
        content.addLayout(actions)
        self.reset()

    def _audio_page(self, audio, position):
        page = QWidget()
        content = layout(page, gap=8)
        levels = level_source(audio)
        self.current = None
        self.maximum = float(levels.max()) if levels is not None and len(levels) else -120.
        line = row()
        self.readout = label("", TEXT, 12)
        line.addWidget(self.readout)
        line.addStretch()
        self.preset = Choice({"default":"默认曲线", "linear":"线性", "strong":"突出强拍",
                              "custom":"自定义"}, self.choose)
        self.preset.setMinimumWidth(132)
        line.addWidget(self.preset)
        content.addLayout(line)
        self.meter = _Meter(self)
        content.addWidget(self.meter)
        self.graph = _Graph(self, levels)
        content.addWidget(self.graph, 1)
        hint_row = row()
        self.hint = label("", MUTED, 12)
        hint_row.addWidget(self.hint)
        hint_row.addStretch()
        if not self.stem and level_source(audio, independent=True) is not None:
            self.monitor = Choice({"mix":"原曲 · 镜头", "stem":"鼓轨 · 独立图层"}, self._switch_monitor)
            self.monitor.setAccessibleName("试听与电平表来源")
            self.monitor.setToolTip("仅切换试听和电平显示。镜头跟随原曲，独立鼓组图层使用鼓轨。两者共用曲线。")
            hint_row.addWidget(self.monitor)
        else:
            hint_row.addWidget(label(self.source_name+"电平  ·  dBFS", MUTED, 12))
        content.addLayout(hint_row)
        self.threshold = self._control(content, "电平阈值", MIN_THRESHOLD, MAX_THRESHOLD, " dBFS")
        return page

    def _trigger_page(self, audio, position):
        page = QWidget()
        content = layout(page, gap=8)
        self.midi_row = QWidget()
        source = row(self.midi_row, gap=10)
        self.pick_midi = button("选择 MIDI…", self.load_midi, "import", kind="quiet")
        source.addWidget(self.pick_midi)
        self.file_label = label("", TEXT, 13)
        source.addWidget(self.file_label, 1)
        self.remove_midi = button("移除", self.clear_midi)
        source.addWidget(self.remove_midi)
        content.addWidget(self.midi_row)
        self.trigger_graph = _Triggers(self, position, getattr(audio, "duration", 0.))
        content.addWidget(self.trigger_graph, 1)
        self.summary = label("", MUTED, 12)
        content.addWidget(self.summary)
        self.offset_line = QWidget()
        content.addWidget(self.offset_line)
        self.offset = self._control(layout(self.offset_line), "MIDI 偏移", -60000, 60000, " ms", centered=True)
        self.offset.setToolTip("正值延后，负值提前。只移动 MIDI 触发点。")
        return page

    def _control(self, content, name, low, high, suffix, *, centered=False):
        line = row(gap=12)
        title = label(name, TEXT, 13)
        title.setFixedWidth(100)
        line.addWidget(title)
        scale = 1 if suffix == " ms" else 10
        bar = Trackbar(int(high*scale))
        bar.setRange(int(low*scale), int(high*scale))
        bar.setAccessibleName(name)
        spin = QDoubleSpinBox()
        spin.setAccessibleName(name)
        spin.setRange(low, high)
        spin.setSuffix(suffix)
        spin.setDecimals(0 if scale == 1 else 1)
        spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        spin.setKeyboardTracking(False)
        spin.setFixedSize(110, 29)
        spin.setStyleSheet("QDoubleSpinBox {background:#1b2230; border:1px solid #2b3546;"
                           "border-radius:6px; padding:0 8px;} QDoubleSpinBox:focus {border-color:#49b3a6;}"
                           "QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {width:0; height:0;}")
        def update(value):
            # A cubic slider gives precise adjustments near zero offset.
            # Block feedback so typed values always retain ms precision.
            with QSignalBlocker(bar):
                position = high*np.cbrt(value/high) if centered else value*scale
                bar.setValue(round(position))
            self.refresh()
        spin.valueChanged.connect(update)
        if centered:
            bar.valueChanged.connect(lambda value: spin.setValue(high*(value/high)**3))
            bar.reset.connect(lambda: spin.setValue(0.))
        else:
            bar.valueChanged.connect(lambda value: spin.setValue(value/scale))
        line.addWidget(bar, 1)
        line.addWidget(spin)
        content.addLayout(line)
        return spin

    def set_mode(self, mode):
        self.camera_mode = mode
        if mode != "audio" and self.independent:
            self._switch_monitor("mix")
        self.mode.select(mode)
        self.pages.setCurrentIndex(int(mode != "audio"))
        self.smooth_line.setVisible(mode == "audio")
        self.envelope.setVisible(mode != "audio")
        self.follow.setVisible(mode != "audio")
        self.midi_row.setVisible(mode == "trigger")
        self.offset_line.setVisible(mode == "trigger")
        self.trigger_graph.center = None
        self.trigger_graph.position = self.position
        self.refresh()

    def _switch_monitor(self, source):
        resume = self.timer.isActive()
        self.stop_preview()
        self.monitor.select(source)
        self.independent = source == "stem"
        self.source_name = "独立鼓轨" if self.independent else "原曲"
        self.path = self.drum_path if self.independent else self.mix_path
        self.play.setText("试听"+self.source_name)
        self.play.setEnabled(bool(self.path and self.ffmpeg))
        levels = level_source(self.audio, independent=self.independent)
        self.maximum = float(levels.max()) if levels is not None and len(levels) else -120.
        self.graph.set_levels(levels)
        self._read_time()
        if resume:
            self.toggle_preview()

    def load_midi(self, path=None):
        if path is None:
            name, _ = QFileDialog.getOpenFileName(self, "选择推进触发点", "", "MIDI (*.mid *.midi *.MID *.MIDI)")
            if not name:
                return
            path = name
        path = Path(path)
        try:
            notes = read_midi(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "无法读取 MIDI", str(exc))
            return
        self.midi_name, self.midi_notes = path.name, notes
        self.trigger_graph.center = None
        self.refresh()

    def clear_midi(self):
        self.midi_name, self.midi_notes = "", ()
        self.offset.setValue(0)
        self.refresh()

    def _link_decay(self, checked):
        if checked:
            self.decay.setValue(self.original.decay*1000)

    def _custom_decay(self, value):
        if value != round(self.original.decay*1000):
            self.follow.setChecked(False)

    def reset(self):
        fx = self.original
        self.midi_name, self.midi_notes = fx.midi_name, fx.midi_notes
        self.trigger_graph.center = None
        self.points = [pair.copy() for pair in fx.push_curve]
        self.set_mode(fx.camera_mode)
        self.beat_source.select(fx.beat_source)
        self.smoothing.setValue(fx.push_smoothing*1000)
        self.threshold.setValue(fx.push_threshold)
        self.amount.setValue(fx.push*100)
        self.attack.setValue(fx.push_attack*1000)
        self.sustain.setValue(fx.push_sustain*1000)
        self.decay.setValue(camera_decay(fx)*1000)
        self.follow.setChecked(fx.push_decay is None)
        self.offset.setValue(fx.midi_offset*1000)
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

    @property
    def notes(self):
        if self.camera_mode == "trigger":
            return self.midi_notes
        return self.timeline_events.get(self.camera_mode, ())

    @property
    def event_offset(self):
        return self.offset.value()/1000 if self.camera_mode == "trigger" else 0.

    def _read_time(self):
        mins, secs = divmod(self.position, 60)
        self.clock.setText(f"{int(mins):02}:{secs:06.3f}")
        if self.camera_mode == "audio":
            self.current = meter_db(self.audio, self.position, independent=self.independent)
            if self.current is not None:
                signal = drum_amplitude(self.audio, replace(self.original, **self.values), self.position,
                                        independent=self.independent)
                dest = "独立图层缩放" if self.independent else f"推近 {self.zoom()*signal:.2%}"
                self.readout.setText(f"{self.source_name}  {self.current:.1f} dBFS    ·    最高 {self.maximum:.1f} dBFS"
                                     f"    ·    输出 {signal:.1%}    ·    {dest}")
            else:
                self.readout.setText("请先分析音频。启用「动画跟随鼓组」后使用鼓轨电平。")
            self.meter.update()
            self.graph.update()
        else:
            self.trigger_graph.update()

    def toggle_preview(self):
        if self.timer.isActive():
            self.stop_preview()
            return
        if not self.path or not self.ffmpeg:
            return
        if self.position >= self.duration-.001:
            self.position = 0.
        self.start_time = monotonic()-self.position
        self.player.play(self.path, self.position, self.ffmpeg)
        self.timer.start()
        self.play.setText("暂停试听")

    def stop_preview(self):
        self.timer.stop()
        self.player.stop()
        self.play.setText("试听"+self.source_name)

    def _scrub_start(self):
        self.resume = self.timer.isActive()
        self.stop_preview()

    def _scrub_end(self):
        if getattr(self, "resume", False):
            self.toggle_preview()
        self.resume = False

    def _seek(self, ms):
        resume = self.timer.isActive()
        if resume:
            self.stop_preview()
        self.position = ms / 1000
        self.trigger_graph.center = self.position
        self._read_time()
        if resume:
            self.toggle_preview()

    def _tick(self):
        self.position = min(self.duration, monotonic()-self.start_time)
        with QSignalBlocker(self.seek):
            self.seek.setValue(round(self.position*1000))
        if self.player.error:
            self.play.setToolTip(self.player.error)
            self.play.setText("静音预览")
        self.trigger_graph.center = self.position
        self._read_time()
        if self.position >= self.duration:
            self.stop_preview()

    def refresh(self):
        trigger = self.camera_mode == "trigger"
        self.confirm.setEnabled(not trigger or bool(self.midi_notes))
        self.peak.setText(f"满幅推近 {self.zoom():.2%}")
        self._read_time()
        if trigger:
            self.remove_midi.setVisible(bool(self.midi_notes))
            self.file_label.setToolTip(self.midi_name)
            self.file_label.setText(self.file_label.fontMetrics().elidedText(
                self.midi_name, Qt.TextElideMode.ElideMiddle, 290))
            if self.midi_notes:
                offset = self.offset.value()/1000
                duration = self.trigger_graph.duration
                first = bisect_left(self.midi_notes, -offset)
                outside = duration and (first == len(self.midi_notes) or self.midi_notes[first]+offset >= duration)
                hint = "曲内没有触发点，请调整偏移。" if outside else "橙线标记音符，点击时间条切换预览"
                self.summary.setText(f"{len(self.midi_notes)} 个触发点   ·   "
                                     f"{self.midi_notes[0]+offset:.3f} – {self.midi_notes[-1]+offset:.3f} 秒"
                                     f"   ·   {hint}")
            else:
                self.summary.setText("按文件中的速度变化读取全部音轨。偏移为正时延后，为负时提前。")
            self.trigger_graph.update()
        elif self.camera_mode != "audio":
            kind = "小节第一拍" if self.camera_mode == "downbeat" else "瞬态起点"
            self.summary.setText(f"{len(self.notes)} 个{kind}    ·    橙线标记触发位置，点击时间条切换预览")
        else:
            mode = ("default" if not self.points else "linear" if self.points == [[0., 1.]]
                    else "strong" if self.points == _STRONG and self.threshold.value() == -18.
                    else "custom")
            self.preset.select(mode)
            self.hint.setText("紫点为实时输入。点击加点，拖动调整，右键删除。")
            self.graph.update()

    def accept(self):
        if self.camera_mode == "trigger" and not self.midi_notes:
            return
        super().accept()

    @property
    def values(self):
        return dict(camera_mode=self.camera_mode, beat_source=self.beat_source.currentData(),
                    push_smoothing=self.smoothing.value()/1000,
                    midi_notes=self.midi_notes, midi_name=self.midi_name,
                    midi_offset=self.offset.value()/1000,
                    push=self.amount.value()/100,
                    push_attack=self.attack.value()/1000,
                    push_sustain=self.sustain.value()/1000,
                    push_decay=None if self.follow.isChecked() else self.decay.value()/1000,
                    push_threshold=self.threshold.value(),
                    push_curve=[pair.copy() for pair in self.points])
