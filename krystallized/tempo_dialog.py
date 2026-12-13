"""Non-destructive tempo map and drum track controls for the desktop editor."""
from __future__ import annotations

from dataclasses import replace
import math
from statistics import median
from time import monotonic

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QCheckBox, QDialog, QLineEdit, QScrollArea, QWidget

from .rhythm import Segment
from .studio_controls import Readout
from .studio_widgets import (
    ACCENT, INK, MONO, MUTED, TEXT, Choice, Segments, Timeline, Trackbar, button, font,
    label, layout, row, rule,
)


def _time(t):
    minutes, ms = divmod(round(t*1000), 60_000)
    return f"{minutes:02}:{ms/1000:06.3f}"


def _field(value, width, tip):
    field = QLineEdit()
    field.setAcceptDrops(False)
    field.setToolTip(tip)
    field.setFont(font(12, name=MONO))
    field.setAlignment(Qt.AlignmentFlag.AlignCenter)
    field.setText(f"{value:.6f}".rstrip("0").rstrip("."))
    field.setFixedSize(width, 30)
    field.setMaxLength(18)
    field.setStyleSheet("QLineEdit {padding:0 3px;}")
    return field


def _read(field):
    try:
        value = float(field.text().strip().replace(",", "."))
        return value if math.isfinite(value) else None
    except ValueError:
        return None


class _SongStrip(Timeline):
    """Song overview with a local editing cursor. Cancel leaves playback unchanged."""
    moved = Signal(float)

    def __init__(self, host):
        super().__init__()
        self.setFixedHeight(82)
        self.load(host.raw_analysis)
        self.position = host.position
        if hasattr(host, "timeline"):
            self.set_window(host.timeline.start, host.timeline.span)
            self.reveal(self.position)
        self.scrub.connect(self.seek)

    def seek(self, value):
        self.position = max(0., min(self.duration, value))
        self.reveal(self.position)
        self.moved.emit(self.position)


class _SegmentRow(QWidget):
    """In-place editing keeps every segment independent, including the first."""
    def __init__(self, owner, segment):
        super().__init__()
        self.owner = owner
        self.taps = []
        strip = row(self, gap=6)
        self.index = label("", MUTED, 11, family=MONO)
        self.index.setFixedWidth(24)
        strip.addWidget(self.index)
        self.start = _field(segment.start, 89, "本段第一拍的时间，单位为秒")
        self.start.textChanged.connect(owner._mark)
        strip.addWidget(self.start)
        self.take = button("取光标", self.capture, tip="把这一段的第一拍定位到上方光标", kind="quiet", height=30)
        self.take.setFont(font(11))
        strip.addWidget(self.take)
        strip.addSpacing(6)
        self.bpm = _field(segment.bpm, 69, "本段速度，支持 30 到 320 BPM")
        self.bpm.textEdited.connect(self.taps.clear)
        strip.addWidget(self.bpm)
        for factor, text, tip in ((.5, "½", "减半"), (2, "×2", "加倍")):
            btn = button(text, lambda f=factor: self.multiply(f), tip=tip, kind="quiet", height=30)
            btn.setFixedWidth(35)
            btn.setStyleSheet("QPushButton#quiet {padding:0px; font-size:12px;}")
            strip.addWidget(btn)
        self.tap = button("点按测速", self.measure, tip="连续跟拍点击，取最近八个间隔的中位数", kind="quiet", height=30)
        self.tap.setFont(font(11))
        self.tap.setMinimumWidth(73)
        strip.addWidget(self.tap, 1)
        self.remove = button("删除", lambda: owner.remove_segment(self), height=30)
        self.remove.setFont(font(11))
        strip.addWidget(self.remove)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.reset_taps)

    def capture(self):
        self.start.setText(f"{self.owner.cursor_time():.3f}")

    def multiply(self, factor):
        self.reset_taps()
        value = _read(self.bpm)
        if value is not None:
            self.bpm.setText(f"{max(30., min(320., value*factor)):.3f}".rstrip("0").rstrip("."))

    def measure(self):
        now = monotonic()
        if self.taps and now-self.taps[-1] > 2.1:
            self.taps.clear()
        self.taps = self.taps[-8:] + [now]
        if len(self.taps) >= 2:
            interval = median(b-a for a, b in zip(self.taps, self.taps[1:]))
            if interval > 0:
                self.bpm.setText(f"{max(30., min(320., 60/interval)):.2f}")
            self.tap.setText(f"已点 {len(self.taps)} 拍")
        else:
            self.tap.setText("继续点击")
        self.timer.start(2150)

    def reset_taps(self):
        self.taps.clear()
        self.tap.setText("点按测速")


class _DrumSwitch(QCheckBox):
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(.55)
        on = self.isChecked()
        mid = self.height()/2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ACCENT if on else "#39475e"))
        p.drawRoundedRect(QRectF(0, mid-8, 30, 16), 8, 8)
        p.setBrush(QColor("#133940" if on else "#d4dfeb"))
        p.drawEllipse(QPointF(22 if on else 8, mid), 5.8, 5.8)
        p.setPen(QColor(ACCENT if on or self.hasFocus() else INK))
        p.drawText(self.rect().adjusted(39,0,0,0), Qt.AlignmentFlag.AlignVCenter, self.text())
        p.end()

    def hitButton(self, pos):
        return self.rect().contains(pos)


class TempoDialog(QDialog):
    """Collect actions and settings. The main window handles audio I/O."""
    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.action = "apply"
        self.settings = host.beats
        self.rows = []
        self.mode = host.beats.mode
        self.setWindowTitle("节奏与鼓组")
        self.setMinimumWidth(555)
        screen = self.screen().availableGeometry()
        self.resize(610, min(705, max(390, screen.height()-85)))
        root = layout(self, pad=(20, 16, 20, 15), gap=11)
        top = row()
        top.addWidget(label("节奏与鼓组", INK, 18, 700))
        top.addStretch()
        bpm = host.raw_analysis.bpm
        self.guess = bpm if 30 <= bpm <= 320 else 120.
        top.addWidget(label("自动估计", MUTED, 12))
        top.addSpacing(10)
        top.addWidget(label(f"{bpm:.2f} BPM" if bpm else "未识别", ACCENT, 14, 600, MONO))
        root.addLayout(top)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setMinimumHeight(96)
        body = QWidget()
        area.setWidget(body)
        root.addWidget(area, 1)
        box = layout(body, pad=(1, 2, 8, 2), gap=7)
        self.modes = Segments({"auto":"自动分析", "manual":"手动 BPM 与分段变速"}, self.select)
        box.addWidget(self.modes)
        self.strip = _SongStrip(host)
        self.strip.moved.connect(self._cursor)
        box.addWidget(self.strip)
        line = row(gap=8)
        self.clock = label("", ACCENT, 11, family=MONO)
        self._cursor(host.position)
        line.addWidget(self.clock)
        line.addWidget(label("  /   "+_time(host.duration), MUTED, 11, family=MONO))
        line.addStretch()
        line.addWidget(button("回到播放头", lambda: self.strip.seek(host.position), "reset", height=24, size=13))
        box.addLayout(line)
        meter_line = row(gap=6)
        meter_line.addWidget(label("拍号", INK, 13, 600))
        meter_line.addSpacing(4)
        self.meter = Choice({n: str(n) for n in range(2, 13)}, lambda _: None)
        self.meter.select(host.beats.beats_per_bar)
        self.meter.setAccessibleName("每小节拍数")
        self.meter.setToolTip("每小节有几拍")
        self.meter.setFixedSize(58, 27)
        meter_line.addWidget(self.meter)
        meter_line.addWidget(label("/", MUTED, 14))
        self.beat_unit = Choice({n: str(n) for n in (2, 4, 8, 16)}, lambda _: None)
        self.beat_unit.select(host.beats.beat_unit)
        self.beat_unit.setAccessibleName("拍号分母")
        self.beat_unit.setToolTip("一拍的音符时值。例如 6/8 表示每小节有六个八分音符。")
        self.beat_unit.setFixedSize(58, 27)
        meter_line.addWidget(self.beat_unit)
        meter_line.addStretch()
        meter_line.addWidget(label("用于小节划分和 MIDI 网格。BPM 按四分音符计。", MUTED, 11))
        box.addLayout(meter_line)
        self.manual = QWidget()
        detail = layout(self.manual, gap=6)
        fields = row(gap=6)
        fields.addWidget(label("段", MUTED, 11))
        fields.addSpacing(12)
        at = label("首拍时间（秒）", MUTED, 11)
        at.setFixedWidth(160)
        fields.addWidget(at)
        fields.addWidget(label("速度 BPM", MUTED, 11))
        fields.addStretch()
        fields.addWidget(button("＋ 添加变速点", self.add_at_cursor, tip="按上方光标所在时间添加一段", height=25))
        detail.addLayout(fields)
        self.list_area = QScrollArea()
        self.list_area.setWidgetResizable(True)
        self.list_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_body = QWidget()
        self.list_area.setWidget(self.list_body)
        self.lines = layout(self.list_body, gap=6)
        detail.addWidget(self.list_area)
        detail.addWidget(label("点击波形选取时间。每一段从自己的第一拍开始，应用时自动排序。", MUTED, 11))
        box.addWidget(self.manual)
        self.auto_hint = label("根据歌曲自动检测节拍。可切到手动模式输入 BPM、跟拍测速或为歌曲设置多个速度。", MUTED, 12)
        self.auto_hint.setWordWrap(True)
        box.addWidget(self.auto_hint)
        box.addWidget(rule())
        offset = row(gap=8)
        offset.addWidget(label("全局偏移", INK, 13, 600))
        offset.addStretch()
        offset.addWidget(label("负值提前，正值延后", MUTED, 11))
        offset.addWidget(button("", lambda: self.shift.setValue(0), "reset", "归零", height=23, size=14))
        box.addLayout(offset)
        line = row(gap=8)
        self.shift = Trackbar(500)
        self.shift.setMinimum(-500)
        self.shift.setValue(round(host.beats.offset))
        self.offset = Readout(-500, 500, 1, True)
        self.offset.suffix = "ms"
        self.offset.setFixedWidth(69)
        self.offset.setValue(self.shift.value())
        self.offset.setToolTip("在 −500 到 +500 毫秒间微调全曲节拍")
        self.shift.reset.connect(lambda: self.shift.setValue(0))
        self.shift.valueChanged.connect(self.offset.setValue)
        self.offset.valueChanged.connect(lambda value: self.shift.setValue(round(value)))
        line.addWidget(button("−10", lambda: self.shift.setValue(self.shift.value()-10), kind="quiet", height=27))
        line.addWidget(self.shift, 1)
        line.addWidget(button("+10", lambda: self.shift.setValue(self.shift.value()+10), kind="quiet", height=27))
        line.addWidget(self.offset)
        box.addLayout(line)
        box.addSpacing(3)
        box.addWidget(rule())
        drums = row(gap=8)
        ready = host.drum_path is not None
        self.drums = _DrumSwitch("频谱跟随鼓轨")
        self.drums.setEnabled(ready)
        self.drums.setChecked(ready and host.beats.drums)
        self.drums.setFont(font(13, 600))
        self.drums.setFixedSize(137, 22)
        self.drums.setCursor(Qt.CursorShape.PointingHandCursor)
        drums.addWidget(self.drums)
        drums.addStretch()
        source = host.drum_name or ("鼓轨已就绪" if ready else "尚未载入")
        origin = label("", ACCENT if ready else MUTED, 11)
        origin.setText(origin.fontMetrics().elidedText(source, Qt.TextElideMode.ElideMiddle, 306))
        origin.setToolTip(source)
        drums.addWidget(origin)
        box.addLayout(drums)
        hint = ("开启后，频谱和波形跟随鼓轨。音频模式可单独选择响度来源，成片保留原曲。"
                if ready else "导入与原曲对齐的鼓轨后，可单独试听或用于频谱和音频模式。成片保留原曲。")
        self.hint = label(hint, MUTED, 12)
        self.hint.setWordWrap(True)
        box.addWidget(self.hint)
        self.actions = {}
        tray = row(gap=8)
        commands = [("import", "导入已有鼓轨", "import")]
        if ready:
            commands.extend([("listen", "试听鼓轨", "play"), ("original", "试听原曲", "wave"),
                             ("export", "导出鼓轨 WAV", "export")])
        for key, text, glyph in commands:
            cmd = button(text, lambda k=key: self.finish(k), glyph, kind="quiet", height=32, size=15)
            self.actions[key] = cmd
            tray.addWidget(cmd, 1)
        box.addLayout(tray)
        align = row(gap=7)
        align.addWidget(label("鼓轨偏移", INK, 12, 600))
        self.drum_offset = _field(host.beats.drum_offset/1000, 95, "单位为秒，可输入 −600 到 600，精确至 0.001 秒")
        align.addWidget(self.drum_offset)
        align.addWidget(label("秒", TEXT, 12))
        align.addWidget(button("", lambda: self.drum_offset.setText("0"), "reset", "鼓轨偏移归零", height=25, size=14))
        align.addStretch()
        align.addWidget(label("正值延后鼓轨，负值提前", MUTED, 11))
        box.addLayout(align)
        box.addStretch()
        root.addWidget(rule())
        bottom = row(gap=8)
        self.error = label("", "#ffaf98", 11)
        self.error.setWordWrap(True)
        bottom.addWidget(self.error, 1)
        bottom.addWidget(button("取消", self.reject, kind="quiet"))
        bottom.addWidget(button("应用", self.accept, kind="primary"))
        root.addLayout(bottom)
        for point in host.beats.segments or [Segment(0., self.guess)]:
            self.add_segment(point)
        self.select(self.mode)

    def _cursor(self, position):
        self.clock.setText(_time(position))

    def cursor_time(self):
        return max(0., min(round(self.strip.position, 3), math.ceil(self.host.duration*1000)/1000-.001))

    def select(self, mode):
        self.mode = mode
        self.modes.select(mode)
        manual = mode == "manual"
        self.manual.setVisible(manual)
        self.auto_hint.setVisible(not manual)
        self._mark()

    def _mark(self):
        if self.mode == "manual":
            points = [_read(r.start) for r in self.rows]
            self.strip.set_events("tempo", [v for v in points if v is not None and 0 <= v < self.host.duration])
        else:
            self.strip.set_events("sync", self.strip.beats)

    def _refresh(self):
        for i, segment in enumerate(self.rows, 1):
            segment.index.setText(f"{i:02}")
            segment.remove.setEnabled(len(self.rows) > 1)
        self.list_area.setFixedHeight(min(3, len(self.rows))*36)
        self.list_area.verticalScrollBar().setSingleStep(36)
        self._mark()

    def add_segment(self, point):
        entry = _SegmentRow(self, point)
        self.rows.append(entry)
        self.lines.addWidget(entry)
        self._refresh()
        return entry

    def remove_segment(self, entry):
        if len(self.rows) > 1:
            self.rows.remove(entry)
            self.lines.removeWidget(entry)
            entry.hide()
            entry.deleteLater()
            self._refresh()

    def add_at_cursor(self):
        if len(self.rows) >= 1000:
            self.error.setText("最多可设置 1000 段。")
            return
        start = self.cursor_time()
        bpm = self.guess
        prev = -1.
        for r in self.rows:
            stamp = _read(r.start)
            if stamp is None:
                continue
            if abs(start-stamp) < .0005:
                self.error.setText("此处已有变速点，请在波形上选择新的位置。")
                self.list_area.ensureWidgetVisible(r)
                r.start.setFocus()
                r.start.selectAll()
                return
            if prev < stamp < start:
                prev, bpm = stamp, _read(r.bpm) or self.guess
        self.error.clear()
        entry = self.add_segment(Segment(start, bpm))
        entry.bpm.setFocus()
        entry.bpm.selectAll()
        QTimer.singleShot(0, lambda: self.list_area.ensureWidgetVisible(entry))

    def finish(self, action):
        self.action = action
        self.accept()

    def accept(self):
        points = []
        for r in self.rows:
            start, bpm = _read(r.start), _read(r.bpm)
            message, field = "", None
            if start is None or not 0 <= start < self.host.duration:
                message, field = "首拍应在歌曲时长范围内。", r.start
            elif bpm is None or not 30 <= bpm <= 320:
                message, field = "请输入 30 到 320 之间的 BPM。", r.bpm
            elif any(start == s.start for s in points):
                message, field = "不同段落的第一拍时间不能相同。", r.start
            if message:
                if self.mode == "manual":
                    self.action = "apply"
                    self.error.setText(message)
                    self.list_area.ensureWidgetVisible(r)
                    field.setFocus()
                    field.selectAll()
                    return
                continue
            points.append(Segment(start, bpm))
        offset = _read(self.drum_offset)
        if offset is None or not -600 <= offset <= 600:
            self.action = "apply"
            self.error.setText("请输入 −600 至 600 秒之间的鼓轨偏移。")
            self.drum_offset.setFocus()
            self.drum_offset.selectAll()
            return
        points.sort(key=lambda item: item.start)
        self.settings = replace(self.host.beats, mode=self.mode, offset=float(self.shift.value()),
                                beats_per_bar=self.meter.currentData(), beat_unit=self.beat_unit.currentData(),
                                segments=points, drums=self.drums.isEnabled() and self.drums.isChecked(),
                                drum_offset=round(offset*1000), hits=[])
        super().accept()
