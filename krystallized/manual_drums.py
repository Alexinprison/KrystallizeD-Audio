"""Hand-drawn percussion on the current song grid and an offline PCM synthesizer."""
from __future__ import annotations

from bisect import bisect_left
import math
import os
from pathlib import Path
import tempfile
import wave

import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QDialog, QLineEdit, QWidget

from .analysis import _check_cancel
from .studio_widgets import ACCENT, INK, MONO, MUTED, TEXT, Choice, Trackbar, button, font, label, layout, row, rule
from .tempo_dialog import _SongStrip, _field, _read, _time

_NAMES = {"kick":"底鼓", "snare":"军鼓", "hat":"踩镲"}
_VOICES = tuple(_NAMES)
_COLORS = (ACCENT, "#ffad76", "#a99aff")
_RATE = 44100


def _kit():
    # Exponentially falling pitch, resonant snare shell, short metallic noise.
    t = np.arange(int(.5*_RATE))/_RATE
    rng = np.random.default_rng(167)
    phase = 2*np.pi*(49*t + 4.2*(1-np.exp(-t*48)))
    kick = 1.18*np.sin(phase)*np.exp(-t*10) + .2*np.sin(2*phase)*np.exp(-t*32)
    kick += .32*rng.normal(size=len(t))*np.exp(-t*410)
    noise = rng.normal(size=len(t))
    snare = .53*np.sin(2*np.pi*(175*t+.65*(1-np.exp(-t*51))))*np.exp(-t*24)
    snare += .42*(noise-np.roll(noise, 3)*.58)*np.exp(-t*17)
    hat = np.diff(rng.normal(size=len(t)+1))*.22
    for freq in (4771, 7283, 10237):
        hat += .094*np.sin(2*np.pi*t*freq)
    hat *= np.exp(-t*49)
    edge = np.minimum(1, t*3600)*np.minimum(1, (.5-t)*120)
    return {name:(signal*edge).astype(np.float32)
            for name,signal in zip(_VOICES,(kick,snare,hat))}


def write_drums(hits, duration, path, progress=lambda _:None, cancel=None):
    """Mix one second plus voice tails at a time. Preserve old files on cancellation."""
    _check_cancel(cancel)
    total = round(duration*_RATE)
    if not 0 < total < 2**31-32:
        raise ValueError("鼓轨长度超出 PCM WAV 支持范围。")
    notes = sorted(hits)
    kit = _kit()
    target = Path(path)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        scratch = Path(tmp.name)
    try:
        with wave.open(str(scratch), "wb") as output:
            output.setparams((1, 2, _RATE, total, "NONE", "not compressed"))
            mix = np.zeros(_RATE+len(kit["kick"]), np.float32)
            index = 0
            for start in range(0, total, _RATE):
                _check_cancel(cancel)
                size = min(_RATE, total-start)
                while index < len(notes):
                    at, voice, velocity = notes[index]
                    offset = round(at*_RATE)-start
                    if offset >= size:
                        break
                    if offset < 0 or voice not in kit or not 0 <= velocity <= 1:
                        raise ValueError("无效的鼓点参数。")
                    signal = kit[voice]
                    mix[offset:offset+len(signal)] += signal*velocity
                    index += 1
                pcm = np.tanh(mix[:size]*1.3)*32500
                output.writeframesraw(pcm.astype("<i2").tobytes())
                mix[:len(mix)-_RATE] = mix[_RATE:]
                mix[len(mix)-_RATE:] = 0
                progress((start+size)/total)
        _check_cancel(cancel)
        os.replace(scratch,target)
    finally:
        scratch.unlink(missing_ok=True)


class _Roll(QWidget):
    left = 78
    top = 26

    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.setMinimumHeight(152)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.drag = self.preview = None
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

    def x(self, at):
        d = self.editor
        return self.left+(at-d.begin)*(self.width()-self.left-8)/d.span

    def at(self, x):
        d = self.editor
        return d.begin+max(0., min(1., (x-self.left)/(self.width()-self.left-8)))*d.span

    def lane(self):
        return (self.height()-self.top)/3

    def paintEvent(self, event):
        d = self.editor
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(font(11, name=MONO))
        step = 10**math.floor(math.log10(d.span/5))
        while d.span/step>8:
            step *= 2
        for t in np.arange(math.ceil(d.begin/step)*step,d.begin+d.span,step):
            if self.x(t)+28 > self.width():
                continue
            p.setPen(QColor(MUTED))
            p.drawText(QRectF(self.x(t)-31,0,62,21), Qt.AlignmentFlag.AlignCenter, f"{t:g}s")
        for i,voice in enumerate(_VOICES):
            y = self.top+i*self.lane()
            p.fillRect(QRectF(0,y,self.width(),self.lane()-2),QColor("#182431" if i%2==0 else "#151f2c"))
            p.fillRect(QRectF(0,y,3,self.lane()-2),QColor(_COLORS[i]))
            p.setPen(QColor(_COLORS[i]))
            p.setFont(font(13,600))
            p.drawText(QRectF(14,y,60,self.lane()-2), Qt.AlignmentFlag.AlignVCenter,_NAMES[voice])
        for t,major in d.lines():
            p.fillRect(QRectF(self.x(t),self.top,1,self.height()-self.top),QColor("#405265" if major else "#263545"))
        for at,voice,velocity in d.visible():
            i = _VOICES.index(voice)
            height = (self.lane()-15)*velocity+5
            y = self.top+(i+1)*self.lane()-6-height
            p.setBrush(QColor(_COLORS[i]))
            p.setPen(QPen(QColor(INK),2) if d.selected==(at,voice) else Qt.PenStyle.NoPen)
            shown = self.preview if self.preview is not None and self.drag==(at,voice) else at
            p.drawRoundedRect(QRectF(self.x(shown)-5,y,10,height),3,3)
        p.fillRect(QRectF(self.x(d.strip.position),self.top-4,1,self.height()),QColor("#aaffffff"))
        p.end()

    def mousePressEvent(self, event):
        d = self.editor
        x,y = event.position().toTuple()
        lane = int((y-self.top)//self.lane())
        if not 0 <= lane < 3 or x < self.left-6:
            return
        voice = _VOICES[lane]
        close = [(abs(x-self.x(t)),t) for t,v,_ in d.visible() if v==voice and abs(x-self.x(t))<=7]
        if close:
            key = (min(close)[1],voice)
            d.pick(key)
            if event.button()==Qt.MouseButton.RightButton:
                d.remove()
            else:
                self.drag = key
        elif event.button()==Qt.MouseButton.LeftButton:
            d.put(d.snap(self.at(x)),voice)

    def mouseMoveEvent(self, event):
        if self.drag:
            self.preview = self.editor.snap(self.at(event.position().x()))
            self.update()

    def mouseReleaseEvent(self, event):
        if self.drag:
            x,y = event.position().toTuple()
            if abs(x-self.x(self.drag[0]))>3:
                self.editor.put(self.editor.snap(self.at(x)),self.drag[1],self.drag)
            self.drag = self.preview = None
            self.update()

    def wheelEvent(self,event):
        self.editor.zoom(.5 if event.angleDelta().y()>0 else 2, self.at(event.position().x()))


class DrumEditor(QDialog):
    def __init__(self, host):
        super().__init__(host)
        self.setWindowTitle("手绘鼓点")
        self.duration = host.duration
        self.hits = []
        self.notes = {(t,v):a for t,v,a in (host.manual_hits or []) if 0<=t<host.duration and v in _NAMES}
        self.selected = None
        self.history = []
        self.span = min(8.,host.duration)
        aa = host.song.analysis
        # In free time, edits should still snap to the song's beats, not to
        # the arbitrary pattern drawn in the previous editing pass.
        if self.notes and getattr(getattr(host,"beats",None),"mode","")=="auto":
            aa=host.raw_analysis
        points = aa.beat_times
        if points is None:
            points = np.flatnonzero(aa.beat)/aa.fps
        self.beats = np.asarray(points)
        self.resize(min(858,self.screen().availableGeometry().width()-50),
                    min(546,self.screen().availableGeometry().height()-85))
        body = layout(self,pad=18,gap=10)
        title = row(gap=8)
        body.addLayout(title)
        title.addWidget(label("手绘鼓点",INK,18,700))
        self.count = label("",ACCENT,12)
        title.addWidget(self.count)
        title.addStretch()
        self.undo = button("撤销",self.revert,"undo",height=30)
        title.addWidget(self.undo)
        title.addWidget(button("回到播放头",lambda:self.strip.seek(host.position),"reset",height=30))
        self.strip = _SongStrip(host)
        self.strip.moved.connect(self.center)
        body.addWidget(self.strip)
        tools = row(gap=6)
        body.addLayout(tools)
        tools.addWidget(label("吸附",MUTED,12))
        self.grid = Choice({0:"自由",1:"每拍",2:"二等分",3:"三连音",4:"四等分"},self.divide)
        self.grid.setFixedWidth(112)
        tools.addWidget(self.grid)
        self.fill = button("铺满当前窗口",self.populate,kind="quiet",height=30)
        self.fill.setToolTip("按所选音色及力度在可见网格补齐鼓点，保留已有鼓点")
        tools.addWidget(self.fill)
        tools.addStretch()
        self.range = label("",TEXT,11,family=MONO)
        tools.addWidget(self.range)
        for text,fn in (("‹",lambda:self.shift(-1)),("−",lambda:self.zoom(2)),("＋",lambda:self.zoom(.5)),("›",lambda:self.shift(1))):
            tools.addWidget(button(text,fn,height=28))
        self.roll = _Roll(self)
        body.addWidget(self.roll,1)
        body.addWidget(label("点击空白加鼓点，拖动改时间，右键删除。点选鼓点调力度。滚轮缩放，上方波形定位。",MUTED,12))
        body.addWidget(rule())
        controls = row(gap=7)
        body.addLayout(controls)
        self.voice = Choice(_NAMES,lambda _:None)
        controls.addWidget(self.voice)
        self.time = _field(host.position,92,"秒，精确输入不吸附")
        controls.addWidget(self.time)
        controls.addWidget(label("秒",MUTED,12))
        controls.addSpacing(6)
        controls.addWidget(label("力度",TEXT,12))
        self.strength = Trackbar(100)
        self.strength.setValue(85)
        self.power = label("85%",ACCENT,12,family=MONO)
        self.power.setFixedWidth(39)
        self.strength.valueChanged.connect(self.velocity)
        self.strength.sliderPressed.connect(lambda: self.remember() if self.selected else None)
        self.strength.sliderReleased.connect(self.refresh)
        controls.addWidget(self.strength,1)
        controls.addWidget(self.power)
        controls.addWidget(button("添加",lambda:self.exact(False),kind="quiet",height=32))
        self.change = button("修改",lambda:self.exact(True),kind="quiet",height=32)
        self.delete = button("删除",self.remove,height=32)
        controls.addWidget(self.change)
        controls.addWidget(self.delete)
        end = row(gap=7)
        body.addLayout(end)
        self.tip = label("",MUTED,12)
        self.tip.setWordWrap(True)
        end.addWidget(self.tip,1)
        end.addWidget(button("取消",self.reject))
        self.apply = button("生成鼓轨",self.accept,kind="primary")
        end.addWidget(self.apply)
        self.grid.setEnabled(bool(len(self.beats)))
        self.grid.select(2 if len(self.beats) else 0)
        self.divide()
        self.center(host.position)
        self.refresh()

    def divide(self,*_):
        self.division = self.grid.currentData()
        self.fill.setEnabled(bool(self.division and len(self.beats)))
        self.tip.setText("单独生成鼓轨供动画和试听使用，视频保留原曲。" if len(self.beats) else
                         "暂无节拍，使用自由落点。可先设置 BPM 开启吸附。")
        self.roll.update()

    def center(self,value):
        self.begin = max(0.,min(self.duration-self.span,value-self.span/2))
        self.range.setText(_time(self.begin)+"  –  "+_time(self.begin+self.span))
        self.time.setText(f"{min(value,self.duration-.000001):.6f}".rstrip("0").rstrip("."))
        self.roll.update()

    def zoom(self,factor,at=None):
        middle = self.begin+self.span/2 if at is None else at
        self.span = min(self.duration,max(.25,min(64.,self.span*factor)))
        self.center(middle)

    def shift(self,direction):
        self.strip.seek(self.begin+self.span*(.5+direction))

    def lines(self):
        i = max(0,bisect_left(self.beats,self.begin)-1)
        for j in range(i,len(self.beats)):
            t = self.beats[j]
            if t>self.begin+self.span:
                break
            step = self.beats[j+1]-t if j+1<len(self.beats) else t-self.beats[j-1] if j else 0
            n = max(1,self.division) if step>0 else 1
            for k in range(n):
                pos = float(t+step*k/n)
                if self.begin<=pos<=self.begin+self.span and pos<self.duration:
                    yield pos,k==0

    def snap(self,time):
        if self.division:
            time = min((t for t,_ in self.lines()),key=lambda t:abs(t-time),default=time)
        return min(self.duration-.000001,max(0.,round(time,6)))

    def visible(self):
        return [(t,v,a) for (t,v),a in self.notes.items() if self.begin<=t<=self.begin+self.span]

    def remember(self):
        self.history.append(self.notes.copy())
        if len(self.history)>24:
            self.history.pop(0)

    def revert(self):
        if self.history:
            self.notes = self.history.pop()
            self.selected = None
            self.refresh()

    def refresh(self):
        self.count.setText(f"  {len(self.notes)} 个鼓点")
        self.apply.setEnabled(bool(self.notes))
        self.undo.setEnabled(bool(self.history))
        self.change.setEnabled(self.selected is not None)
        self.delete.setEnabled(self.selected is not None)
        # At overview scale, draw at most one mark per few pixels.
        buckets = {int(300*t/self.duration): t for t,v in self.notes}
        self.strip.marks = list(buckets.values())
        self.strip.update()
        self.roll.update()

    def pick(self,key):
        self.selected = key
        self.voice.select(key[1])
        self.time.setText(f"{key[0]:.6f}".rstrip("0").rstrip("."))
        self.strength.blockSignals(True)
        self.strength.setValue(round(self.notes[key]*100))
        self.strength.blockSignals(False)
        self.power.setText(f"{self.strength.value()}%")
        self.refresh()

    def velocity(self,value):
        self.power.setText(f"{value}%")
        if self.selected:
            if not self.strength.isSliderDown():
                self.remember()
                self.undo.setEnabled(True)
            self.notes[self.selected] = value/100
            self.roll.update()

    def put(self,time,voice,replace=None):
        self.remember()
        if replace:
            self.notes.pop(replace,None)
        self.notes[time,voice] = self.strength.value()/100
        if not self.begin<=time<=self.begin+self.span:
            self.strip.seek(time)
        self.pick((time,voice))

    def exact(self,change):
        t = _read(self.time)
        if t is None or not 0<=t<self.duration:
            self.tip.setText("时间需在曲目范围内。")
            return
        self.put(t,self.voice.currentData(),self.selected if change else None)
        self.divide()

    def populate(self):
        self.remember()
        for t,_ in self.lines():
            self.notes.setdefault((round(t,6),self.voice.currentData()),self.strength.value()/100)
        self.refresh()

    def remove(self):
        if self.selected:
            self.remember()
            self.notes.pop(self.selected)
            self.selected = None
            self.refresh()

    def keyPressEvent(self,event):
        if not isinstance(self.focusWidget(),QLineEdit):
            if event.key()==Qt.Key.Key_Delete:
                self.remove()
                return
            if event.key()==Qt.Key.Key_Z and event.modifiers()==Qt.KeyboardModifier.ControlModifier:
                self.revert()
                return
        super().keyPressEvent(event)

    def accept(self):
        if self.notes:
            self.hits = sorted((t,v,a) for (t,v),a in self.notes.items())
            super().accept()
