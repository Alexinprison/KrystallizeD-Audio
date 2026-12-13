"""Velocity-sensitive beat drawing and MIDI editing on the song's own clock."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import replace
from pathlib import Path
from time import monotonic

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QAbstractSpinBox, QDialog, QDoubleSpinBox, QFileDialog, QScrollBar, QSpinBox, QWidget,
)

from .beat_grid import BeatGrid, DIVISIONS
from .midi import MAX_NOTES, read_events, write_events
from .playback import Player
from .studio_widgets import (
    ACCENT, BG, INK, MONO, MUTED, TEXT, Choice, Trackbar, button, font, icon, label, layout, row, rule,
)
from .timeline import Timeline

_KIT = {36: "底鼓", 38: "军鼓", 42: "踩镲"}
_INK = {36: ACCENT, 38: "#ffb27f", 42: "#b9a0ff"}
_SNAP = {**{key: key for key in DIVISIONS}, "triplet": "三连音", "bar": "每小节", "free": "自由"}
_CENTER = Qt.AlignmentFlag.AlignCenter
_LEFT = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
_NO_PEN = Qt.PenStyle.NoPen
_MIDI = "MIDI (*.mid *.midi *.MID *.MIDI)"


def _pitch(n):
    return _KIT.get(n, ("C", "C♯", "D", "D♯", "E", "F", "F♯", "G", "G♯", "A", "A♯", "B")[n%12] + str(n//12-1))


def _color(pitch):
    return QColor(_INK.get(pitch, "#83c3ff"))


def _field(name, low, high, initial, precision, width, suffix=""):
    box = QDoubleSpinBox() if precision else QSpinBox()
    if precision:
        box.setDecimals(precision)
        box.setSingleStep(.01)
    box.setRange(low, high)
    box.setValue(initial)
    box.setAccessibleName(name)
    box.setKeyboardTracking(False)
    box.setAlignment(_CENTER)
    box.setFixedSize(width, 32)
    box.setSuffix(suffix)
    box.setFont(font(12, name=MONO))
    box.setStyleSheet("""
        QAbstractSpinBox {background:#1b2230;border:1px solid #2b3546;border-radius:6px;padding:0 4px;}
        QAbstractSpinBox:focus {border-color:#65f2d6;}
        QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {width:0;height:0;}
    """)
    return box


class _Roll(QWidget):
    """Compact piano roll using one lane per pitch and a shared velocity strip."""

    left, top = 100, 32

    def __init__(self, owner):
        super().__init__()
        self.editor = owner
        self.setMinimumHeight(180)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setAccessibleName("MIDI 音符与力度编辑区")
        self.drag = self.preview = None
        self.scroller = QScrollBar(Qt.Orientation.Vertical, self)
        self.scroller.valueChanged.connect(self.update)

    def arrange(self, pitch=None):
        self.bottom = self.height() - max(60, self.height()//4)
        n = len(self.editor.pitches)
        self.rows = min(n, max(3, (self.bottom-self.top)//34))
        self.height_per_row = (self.bottom-self.top)/self.rows
        self.scroller.setGeometry(self.width()-9, self.top, 9, self.bottom-self.top)
        self.scroller.setRange(0, n-self.rows)
        self.scroller.setPageStep(self.rows)
        self.scroller.setVisible(n > self.rows)
        if pitch is not None:
            index = self.editor.pitches.index(pitch)
            current = self.scroller.value()
            if not current <= index < current+self.rows:
                self.scroller.setValue(index-self.rows//2)
        self.update()

    def resizeEvent(self, event):
        self.arrange()

    def tx(self, t):
        d = self.editor
        return self.left + (t-d.begin)*(self.width()-self.left-10)/d.span

    def at(self, x):
        d = self.editor
        return d.begin+d.span*min(1., max(0., (x-self.left)/(self.width()-self.left-10)))

    def lanes(self):
        start = self.scroller.value()
        return self.editor.pitches[start:start+self.rows]

    def pitch_at(self, y):
        index = int((y-self.top)//self.height_per_row)
        if 0 <= index < self.rows:
            return self.lanes()[index]
        return None

    def box(self, event):
        t, pitch, velocity, length = event
        y = self.top + self.lanes().index(pitch)*self.height_per_row
        h = min(28, self.height_per_row-7)
        start = t + self.editor.offset
        x = self.tx(start)
        return QRectF(x, y+(self.height_per_row-h)/2, max(6, self.tx(start+length)-x), h)

    def power_y(self, velocity):
        return self.height()-8 - (self.height()-self.bottom-21)*velocity/127

    def paintEvent(self, event):
        d = self.editor
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(_NO_PEN)
        p.setBrush(QColor(BG))
        p.drawRoundedRect(QRectF(self.rect()), 8, 8)
        p.setFont(font(11, name=MONO))
        p.setPen(QColor(MUTED))
        p.drawText(QRectF(13, 0, self.left, self.top), _LEFT, "BAR  /  BEAT")
        p.setFont(font(12, 600))
        p.drawText(QRectF(13, self.bottom+4, 80, 24), _LEFT, "力度")
        p.setFont(font(11, name=MONO))
        p.drawText(QRectF(13, self.bottom+25, 80, 22), _LEFT, "1 – 127")
        lanes = self.lanes()
        for i, pitch in enumerate(lanes):
            y = self.top+i*self.height_per_row
            active = pitch == d.voice.currentData()
            fill = "#1c3240" if active else "#172130" if i%2==0 else "#141e2b"
            p.fillRect(QRectF(0, y, self.width(), self.height_per_row-1), QColor(fill))
            c = _color(pitch)
            p.fillRect(QRectF(0, y, 3, self.height_per_row-1), c)
            p.setPen(c)
            p.setFont(font(13, 600))
            p.drawText(QRectF(13, y, 48, self.height_per_row), _LEFT, _pitch(pitch))
            p.setPen(QColor(TEXT if active else MUTED))
            p.setFont(font(11, name=MONO))
            p.drawText(QRectF(57, y, 32, self.height_per_row), _CENTER, str(pitch))
        p.setClipRect(QRectF(self.left, 0, self.width()-self.left-4, self.height()))
        for lines, color in ((d.grid_minor, "#273648"), (d.grid_beats, "#3a4c62"), (d.grid_bars, "#64839b")):
            for x in {int(self.tx(t)) for t in lines}:
                p.fillRect(QRectF(x, self.top-3, 1., self.height()-self.top-3), QColor(color))
        last = self.left-60
        p.setFont(font(11, 600, MONO))
        for t, bar, beat in d.grid_numbers:
            x = self.tx(t)
            if x < last+42:
                continue
            p.setPen(QColor(INK if beat == 1 else MUTED))
            p.drawText(QRectF(x+5, 0, 70, self.top-2), _LEFT, str(bar) if beat == 1 else f"{bar}.{beat}")
            last = x
        p.fillRect(QRectF(self.left, self.bottom, self.width(), 2), QColor("#303f53"))
        notes = [hit for hit in d.visible() if hit != d.selected]
        if d.selected:
            notes.append(self.preview or d.selected)
        for hit in notes:
            if hit[1] not in lanes:
                continue
            selected = hit == d.selected or hit == self.preview
            _, pitch, velocity, _ = hit
            box = self.box(hit)
            color = _color(pitch)
            p.setPen(QPen(QColor(INK), 1.6) if selected else _NO_PEN)
            p.setBrush(color if selected else color.darker(100+round(.66*(127-velocity))))
            p.drawRoundedRect(box.adjusted(1, 0, -1, 0), 3, 3)
            if box.width() >= 35:
                p.setPen(QColor("#0a1522"))
                p.drawText(box, _CENTER, str(velocity))
            x, y = box.left()+1., self.power_y(velocity)
            p.fillRect(QRectF(x-1., y, 3., self.height()-y-7), color)
            p.setPen(QPen(QColor(INK), 1.3) if selected else _NO_PEN)
            p.setBrush(color)
            p.drawEllipse(QPointF(x+.5, y), 4., 4.)
        x = self.tx(d.position)
        p.setPen(_NO_PEN)
        p.setBrush(QColor("#fafbff"))
        p.fillRect(QRectF(x-.65, self.top-6, 1.3, self.height()-self.top+6), QColor("#cef6fbff"))
        p.drawPolygon(QPolygonF([QPointF(x-5, self.top-10), QPointF(x+5, self.top-10),
                                   QPointF(x, self.top-3)]))
        p.end()

    def hit_at(self, x, y):
        d = self.editor
        pitch = self.pitch_at(y)
        if y >= self.bottom:
            candidates = (hit for hit in d.visible() if hit[1] in self.lanes()
                          and abs(self.tx(hit[0]+d.offset)-x) <= 7)
            return min(candidates, key=lambda h: (abs(y-self.power_y(h[2])), h != d.selected), default=None)
        return next((hit for hit in reversed(d.visible()) if pitch == hit[1]
                     and self.box(hit).adjusted(-2, -5, 2, 5).contains(x, y)), None)

    def mousePressEvent(self, event):
        x, y = event.position().toTuple()
        d = self.editor
        pitch = self.pitch_at(y)
        if event.button() == Qt.MouseButton.MiddleButton:
            self.drag = "pan", x, d.begin
            return
        if x < self.left:
            if pitch is not None:
                d.choose_pitch(pitch)
            return
        if y < self.top:
            d.seek(self.at(x))
            return
        hit = self.hit_at(x, y)
        if hit is None:
            if pitch is not None and event.button() == Qt.MouseButton.LeftButton:
                d.add_at(d.snap(self.at(x)), pitch)
            return
        d.pick(hit)
        if event.button() == Qt.MouseButton.RightButton:
            d.remove()
        elif y >= self.bottom:
            self.drag = "velocity", x, 0
            self.mouseMoveEvent(event)
        else:
            box = self.box(hit)
            resize = box.width() >= 9 and x >= box.right()-min(6, box.width()*.32)
            self.drag = ("resize" if resize else "move"), x, self.at(x)-hit[0]-d.offset

    def mouseMoveEvent(self, event):
        x, y = event.position().toTuple()
        d = self.editor
        if not self.drag:
            self.setCursor(Qt.CursorShape.CrossCursor if x >= self.left else Qt.CursorShape.PointingHandCursor)
            return
        mode, origin, delta = self.drag
        if mode == "pan":
            d.pan(delta + (origin-x)*d.span/(self.width()-self.left-10))
            return
        if d.selected is None:
            self.drag = self.preview = None
            return
        t, pitch, velocity, length = d.selected
        if mode == "velocity":
            velocity = min(127, max(1, round((self.height()-8-y)*127/(self.height()-self.bottom-21))))
        elif mode == "resize":
            length = max(.001, d.snap(self.at(x))-t-d.offset)
        else:
            target = self.pitch_at(y)
            if target is not None:
                pitch = target
            if abs(x-origin) >= 2:
                t = max(0., d.snap(self.at(x)-delta)-d.offset)
        self.preview = t, pitch, velocity, length
        d.show_note(self.preview)
        self.update()

    def mouseReleaseEvent(self, event):
        if self.preview is not None and self.preview != self.editor.selected:
            self.editor.put(self.preview, self.editor.selected)
        self.drag = self.preview = None
        self.update()

    def wheelEvent(self, event):
        if self.drag:
            return
        pixel = event.pixelDelta()
        delta, scale = (event.angleDelta(), 120) if pixel.isNull() else (pixel, 100)
        advance = (delta.x() or delta.y()) / scale
        if not advance:
            return
        if event.position().x() < self.left and self.scroller.maximum():
            self.scroller.setValue(self.scroller.value() + (-1 if advance>0 else 1))
        elif abs(delta.x()) > abs(delta.y()) or event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.editor.pan(self.editor.begin - advance*self.editor.span*.14)
        else:
            factor = 1.4**max(-20., min(20., -delta.y()/scale))
            self.editor.zoom(factor, self.at(event.position().x()))


class TriggerEditor(QDialog):
    """A local edit transaction. Playback, undo and uncommitted edits stay in this dialog."""

    def __init__(self, parent, fx, audio, settings, position=0.):
        super().__init__(parent)

        self.setWindowTitle("MIDI 触发编辑器")
        screen = self.screen().availableGeometry()
        self.resize(min(1000, screen.width()-40), min(650, screen.height()-80))
        self.audio, self.settings = audio, replace(settings)
        self.duration = audio.duration
        self.position = min(self.duration, max(0., position))
        self.begin = 0.
        self.span = min(self.duration, 8.)
        self.events = tuple(sorted(fx.midi_events)) or tuple((t, 36, 127, .1) for t in fx.midi_notes)
        self.name = fx.midi_name
        self.offset = fx.midi_offset
        self.selected = None
        self.history, self.future = [], []
        self.player = Player()
        self.song = getattr(parent, "song", None)
        self.timer = QTimer(self)
        self.timer.setInterval(30)
        self.timer.timeout.connect(self.tick)
        self.finished.connect(self.stop)
        self.pitches = sorted(_KIT, reverse=True)
        self.grid = BeatGrid(audio, settings)
        body = layout(self, pad=(18, 12, 18, 14), gap=8)
        header = row(gap=7)
        body.addLayout(header)
        header.addWidget(label("MIDI 触发编辑器", INK, 18, 650))
        self.count = label("", ACCENT, 12)
        header.addWidget(self.count)
        header.addStretch()
        self.undo = button("", self.revert, "undo", "撤销  Ctrl+Z", height=30)
        self.redo = button("", lambda: self.revert(True), "redo", "重做  Ctrl+Y", height=30)
        self.follow = Choice({"file": "原 MIDI 时间", "song": "跟随歌曲 BPM"}, lambda _: None)
        self.follow.setAccessibleName("导入时间基准")
        self.follow.setToolTip("导入前选择。按文件自身速度导入，或将 MIDI 的拍数映射到歌曲的第一拍和变速网格。")
        self.follow.setFixedWidth(151)
        self.load = button("导入 MIDI…", self.load_midi, "import", kind="quiet", height=32)
        self.save = button("导出…", self.export_midi, "export", "导出含力度和歌曲速度的 MIDI 触发音轨", height=32)
        for widget in (self.undo, self.redo, self.follow, self.load, self.save):
            header.addWidget(widget)

        transport = row()
        body.addLayout(transport)
        numbers = layout(gap=3)
        transport.addLayout(numbers)
        self.clock = label("", INK, 12, 600, MONO)
        self.clock.setFixedWidth(_Roll.left-10)
        numbers.addWidget(self.clock)
        self.tempo = label("", ACCENT, 11, 600, MONO)
        numbers.addWidget(self.tempo)
        self.timeline = Timeline()
        self.timeline.setFixedHeight(86)
        self.timeline.load(audio)
        self.timeline.scrub.connect(self.seek)
        self.timeline.started.connect(self.stop)
        self.timeline.windowChanged.connect(self.regrid)
        transport.addWidget(self.timeline, 1)

        tools = row(gap=6)
        body.addLayout(tools)
        self.play = button("试听原曲", self.toggle, "play", "播放或暂停原曲  空格", kind="quiet", height=32)
        self.play.setEnabled(bool(getattr(self.song, "ffmpeg", None)))
        tools.addWidget(self.play)
        tools.addWidget(label("拍号", MUTED, 12))
        self.numerator = Choice({n: str(n) for n in range(2, 13)}, self.set_meter)
        self.numerator.select(settings.beats_per_bar)
        self.unit = Choice({n: str(n) for n in (2, 4, 8, 16)}, self.set_meter)
        self.unit.select(settings.beat_unit)
        self.numerator.setAccessibleName("每小节拍数")
        self.unit.setAccessibleName("拍号分母")
        for item in (self.numerator, self.unit):
            item.setFixedWidth(62)
        tools.addWidget(self.numerator)
        tools.addWidget(label("/", MUTED))
        tools.addWidget(self.unit)
        tools.addWidget(label("吸附", MUTED, 12))
        self.snap_mode = Choice(_SNAP, lambda _: self.regrid())
        self.snap_mode.select("1/16")
        self.snap_mode.setFixedWidth(95)
        self.snap_mode.setAccessibleName("吸附时值")
        tools.addWidget(self.snap_mode)
        tools.addStretch()
        tools.addWidget(label("MIDI 偏移", MUTED, 12))
        self.delay = _field("MIDI 偏移", -60000, 60000, round(self.offset*1000), 0, 97, " ms")
        self.delay.setToolTip("正值延后触发，负值提前。偏移随模板保存，导出 MIDI 使用音符的原始起点。")
        self.delay.valueChanged.connect(self.shift)
        tools.addWidget(self.delay)
        self.fill = button("铺满网格", self.populate, tip="按当前音高、力度补齐可见窗口内的网格", height=32)
        tools.addWidget(self.fill)
        self.clear = button("清空", self.clear_notes, height=32)
        tools.addWidget(self.clear)

        self.roll = _Roll(self)
        body.addWidget(self.roll, 1)
        edit = row(gap=6)
        body.addLayout(edit)
        self.voice = Choice({n: f"{_pitch(n)} · {n}" for n in (*_KIT, *(n for n in range(128) if n not in _KIT))},
                            self.edit_pitch)
        self.voice.setFixedWidth(120)
        self.voice.setAccessibleName("音高")
        self.voice.setToolTip("优先列出底鼓、军鼓、踩镲，也可按 MIDI 音高选取 0–127。")
        edit.addWidget(self.voice)
        edit.addWidget(label("起点", MUTED, 12))
        self.time = _field("音符起点", 0., max(1., self.duration+60), self.position, 4, 98, " s")
        self.time.setToolTip("以秒精确调整原始起点。触发时间还会加上 MIDI 偏移。")
        edit.addWidget(self.time)
        edit.addWidget(label("时长", MUTED, 12))
        self.length = _field("音符时长", .001, max(1., self.duration+60), .1, 4, 92, " s")
        self.length.setToolTip("音符时长写入导出的 MIDI。触发幅度只取音符力度。")
        edit.addWidget(self.length)
        edit.addWidget(label("力度", MUTED, 12))
        self.strength = Trackbar(127)
        self.strength.setMinimum(1)
        self.strength.setValue(106)
        self.strength.setAccessibleName("触发力度")
        edit.addWidget(self.strength, 1)
        self.power = _field("力度", 1, 127, 106, 0, 45)
        edit.addWidget(self.power)
        self.time.valueChanged.connect(lambda value: self.change(0, value))
        self.length.valueChanged.connect(lambda value: self.change(3, value))
        self.power.valueChanged.connect(self.strength.setValue)
        self.strength.valueChanged.connect(self.velocity)
        self.strength.sliderPressed.connect(lambda: self.remember() if self.selected else None)
        edit.addWidget(button("添加", self.insert, "plus", "在输入的起点添加音符", height=32))
        self.delete = button("删除", self.remove, tip="删除选中的音符  Delete", height=32)
        edit.addWidget(self.delete)

        body.addWidget(rule())
        footer = row(gap=8)
        body.addLayout(footer)
        self.tip = label("", MUTED, 12)
        self.tip.setTextFormat(Qt.TextFormat.PlainText)
        self.tip.setWordWrap(True)
        footer.addWidget(self.tip, 1)
        footer.addWidget(button("取消", self.reject))
        self.apply = button("应用", self.accept, kind="primary")
        footer.addWidget(self.apply)
        self.timeline.position = self.position
        self.timeline.set_window(position-self.span/2, self.span)
        self.regrid()
        self.refresh()
        self.roll.setFocus()

    @property
    def values(self):
        return dict(midi_events=self.events, midi_notes=tuple(dict.fromkeys(e[0] for e in self.events)),
                    midi_name=self.name, midi_offset=self.offset)

    def set_meter(self, *_):
        self.settings = replace(self.settings, beats_per_bar=self.numerator.currentData(),
                                beat_unit=self.unit.currentData())
        self.grid = BeatGrid(self.audio, self.settings)
        self.regrid()

    def regrid(self, *_):
        self.begin, self.span = self.timeline.start, self.timeline.span
        end = self.begin+self.span
        mode = self.snap_mode.currentData()
        self.fill.setEnabled(mode != "free")
        step = 1/3 if mode == "triplet" else .25 if mode == "free" else self.grid.division(mode)
        self.grid_minor = self.grid.lines(step, self.begin, end)[0]
        unit = 4/self.grid.denominator
        self.grid_beats, index, numbers = self.grid.lines(unit, self.begin, end)
        self.grid_bars = self.grid_beats[index % self.grid.numerator == 0]
        self.grid_numbers = list(zip(self.grid_beats, numbers, 1+index % self.grid.numerator))
        self.update_clock()
        self.roll.update()

    def update_clock(self):
        m, ms = divmod(round(self.position*1000), 60000)
        self.clock.setText(f"{m:02}:{ms/1000:06.3f}")
        self.tempo.setText("120 BPM *" if self.grid.reference else f"{self.grid.bpm(self.position):.1f} BPM")

    def snap(self, time):
        if self.snap_mode.currentData() != "free" and len(self.grid_minor):
            idx = self.grid_minor.searchsorted(time)
            time = min(self.grid_minor[max(0, idx-1):idx+1], key=lambda t: abs(t-time))
        return min(self.duration-1e-6, max(0., float(time)))

    def visible(self):
        left = self.begin-self.offset
        first = bisect_left(self.tails, left)
        last = bisect_right(self.events, (left+self.span, 128))
        return self.events[first:last]

    def pan(self, begin):
        self.timeline.set_window(begin, self.span)

    def zoom(self, factor, anchor):
        span = max(.25, min(self.duration, self.span*factor))
        self.timeline.set_window(anchor-(anchor-self.begin)*span/self.span, span)

    def seek(self, seconds):
        self.stop()
        self.position = min(self.duration, max(0., seconds))
        self.timeline.position = self.position
        self.update_clock()
        self.pick(None)

    def toggle(self):
        if self.timer.isActive():
            self.stop()
        elif self.play.isEnabled():
            if self.position >= self.duration:
                self.seek(0.)
            self.player.play(self.song.path, self.position, self.song.ffmpeg)
            self.origin = monotonic()-self.position
            self.play.setText(" 暂停试听")
            self.play.setIcon(icon("pause"))
            self.timer.start()

    def tick(self):
        self.position = min(self.duration, monotonic()-self.origin)
        self.timeline.position = self.position
        self.roll.update()
        self.update_clock()
        if self.position >= self.duration or self.player.error:
            self.stop()
            if self.player.error:
                self.tip.setText(self.player.error)

    def stop(self, *_):
        self.timer.stop()
        self.player.stop()
        self.play.setText(" 试听原曲")
        self.play.setIcon(icon("play"))

    def shift(self, ms):
        self.offset = ms/1000
        self.refresh()

    def remember(self):
        self.history.append((self.events, self.name))
        del self.history[:-24]
        self.future.clear()

    def revert(self, redo=False):
        source, target = (self.future, self.history) if redo else (self.history, self.future)
        if source:
            target.append((self.events, self.name))
            self.events, self.name = source.pop()
            self.refresh()

    def refresh(self, selected=None):
        self.selected = selected
        self.count.setText(f"{len(self.events)} 个音符")
        self.count.setToolTip(self.name or "手绘音符")
        self.undo.setEnabled(bool(self.history))
        self.redo.setEnabled(bool(self.future))
        self.save.setEnabled(bool(self.events))
        self.clear.setEnabled(bool(self.events))
        times = np.fromiter((e[0] for e in self.events), dtype=float)+self.offset
        self.timeline.set_events("trigger", times)
        self.tails = np.maximum.accumulate([e[0]+e[3] for e in self.events])
        source = self.tip.fontMetrics().elidedText(self.name or "手绘", Qt.TextElideMode.ElideMiddle, 245)
        inactive = np.count_nonzero((times < 0) | (times >= self.duration))
        extra = f"  ·  曲外 {inactive} 个" if inactive else ""
        if self.grid.reference:
            extra += "  ·  * 暂按 120 BPM 显示，可在节奏设置中指定速度"
        self.tip.setText(f"{source}{extra}\n点击空白加音符，拖动调整位置或尾端。下方拖力度，右键删除。")
        self.pick(selected)

    def show_note(self, hit):
        # Keep exact numeric feedback while dragging, with one undoable edit
        # on release instead of mutating the score on every pointer move.
        if hit is not None:
            self.voice.select(hit[1])
            with QSignalBlocker(self.length), QSignalBlocker(self.strength), QSignalBlocker(self.power):
                self.length.setValue(hit[3])
                self.strength.setValue(hit[2])
                self.power.setValue(hit[2])
        with QSignalBlocker(self.time):
            self.time.setValue(hit[0] if hit else max(0., self.position-self.offset))

    def pick(self, hit):
        self.roll.drag = self.roll.preview = None
        self.selected = hit
        self.delete.setEnabled(hit is not None)
        self.show_note(hit)
        self.pitches = sorted({*_KIT, self.voice.currentData(), *(e[1] for e in self.events)}, reverse=True)
        self.roll.arrange(self.voice.currentData())

    def choose_pitch(self, pitch):
        self.voice.select(pitch)
        self.pick(None)

    def edit_pitch(self, pitch):
        if self.selected:
            self.change(1, pitch)
        else:
            self.choose_pitch(pitch)

    def velocity(self, value):
        with QSignalBlocker(self.power):
            self.power.setValue(value)
        self.change(2, value, remember=not self.strength.isSliderDown())

    def change(self, index, value, *, remember=True):
        if self.selected:
            event = list(self.selected)
            event[index] = value
            self.put(tuple(event), self.selected, remember=remember)
            if index == 0:
                self.timeline.reveal(value+self.offset)

    def put(self, hit, before=None, *, remember=True):
        if hit == before:
            return
        notes = list(self.events)
        if before is not None:
            notes.remove(before)
        i = bisect_left(notes, hit[:2])
        if i < len(notes) and notes[i][:2] == hit[:2]:
            notes[i] = hit
        elif len(notes) >= MAX_NOTES:
            self.tip.setText(f"已达到 {MAX_NOTES} 个音符上限。")
            return
        else:
            notes.insert(i, hit)
        if remember:
            self.remember()
        self.events = tuple(notes)
        self.refresh(hit)

    def add_at(self, seconds, pitch):
        t = max(0., seconds-self.offset)
        self.put((t, pitch, self.strength.value(), self.length.value()))

    def insert(self):
        self.add_at(self.time.value()+self.offset, self.voice.currentData())
        self.timeline.reveal(self.time.value()+self.offset)

    def remove(self):
        if self.selected:
            self.remember()
            i = self.events.index(self.selected)
            self.events = self.events[:i]+self.events[i+1:]
            self.refresh()

    def clear_notes(self):
        if self.events:
            self.remember()
            self.events, self.name = (), ""
            self.refresh()

    def populate(self):
        notes = {e[:2]: e for e in self.events}
        pitch = self.voice.currentData()
        for seconds in self.grid_minor:
            t = float(seconds)-self.offset
            if t >= 0:
                notes.setdefault((t, pitch), (t, pitch, self.strength.value(), self.length.value()))
            if len(notes) > MAX_NOTES:
                self.tip.setText("音符过多，请先放大需要铺满的区域。")
                return
        if len(notes) != len(self.events):
            self.remember()
            self.events = tuple(sorted(notes.values()))
            self.refresh()

    def load_midi(self):
        self.stop()
        name, _ = QFileDialog.getOpenFileName(self, "导入触发音符", "", _MIDI)
        if not name:
            return
        try:
            path = Path(name)
            events = read_events(path, self.audio, self.settings, follow=self.follow.currentData() == "song")
        except ValueError as exc:
            self.tip.setText(str(exc))
            return
        self.remember()
        self.name, self.events = path.name, events
        first = next((hit for hit in events if 0 <= hit[0]+self.offset < self.duration), None)
        if first:
            self.timeline.reveal(first[0]+self.offset)
        self.refresh(first)

    def export_midi(self):
        self.stop()
        name, _ = QFileDialog.getSaveFileName(self, "导出 MIDI 触发音轨", "Triggers.mid", _MIDI)
        if name:
            path = Path(name)
            if path.suffix.lower() not in (".mid", ".midi"):
                path = Path(name + ".mid")
                if path.exists():
                    self.tip.setText(f"{path.name} 已存在。要覆盖，请在导出时选择该文件并确认。")
                    return
            try:
                write_events(path, self.events, self.audio, self.settings)
                self.tip.setText(f"已导出 {len(self.events)} 个音符到 {path.name}，保留原始起点，不含全局 MIDI 偏移。")
            except (ValueError, OSError) as exc:
                self.tip.setText(str(exc))

    def keyPressEvent(self, event):
        if not isinstance(self.focusWidget(), QAbstractSpinBox):
            if event.key() == Qt.Key.Key_Space:
                self.toggle()
                return
            if event.key() == Qt.Key.Key_Delete:
                self.remove()
                return
            if event.modifiers() == Qt.KeyboardModifier.ControlModifier:
                if event.key() in (Qt.Key.Key_Z, Qt.Key.Key_Y):
                    self.revert(event.key() == Qt.Key.Key_Y)
                    return
        super().keyPressEvent(event)
