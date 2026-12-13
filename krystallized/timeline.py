"""Horizontal audio navigator, timeline ruler and editable song-time markers."""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QWidget


_ACCENT = "#65f2d6"
_MODES = {
    "auto": ("起音", "#ffbe75"),
    "sync": ("同步", "#8ecaff"),
    "audio": ("曲线输出", "#ffcb7c"),
    "trigger": ("触发", "#c6a4ff"),
    "tempo": ("变速点", "#f4ae7d"),
}
_STEP = (.001, .002, .005, .01, .02, .05, .1, .2, .5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600)


def _clock(t, decimals=0):
    scale = 10**decimals
    minutes, rest = divmod(round(t*scale), 60*scale)
    seconds, fraction = divmod(rest, scale)
    return f"{minutes:02}:{seconds:02}" + (f".{fraction:0{decimals}}" if decimals else "")


def _nearest(points, value):
    index = points.searchsorted(value)
    if index and (index == len(points) or value-points[index-1] <= points[index]-value):
        index -= 1
    return float(points[index])


def _peaks(values, start, length, count):
    """Resample only the visible bins. Max pooling keeps isolated transients visible."""
    if not len(values):
        return np.zeros(count)
    if not values.strides[0]:
        return np.full(count, values[0])
    edges = start + np.arange(count)*(length/count)
    if length < count:
        lo = max(0, int(start))
        hi = min(len(values), math.ceil(start+length)+1)
        if hi <= lo:
            return np.zeros(count)
        return np.interp(edges, np.arange(lo, hi), values[lo:hi])
    # Restrict reduceat's final bin to the viewport, even for a long song.
    indices = np.minimum(edges.astype(int), len(values)-1)
    return np.maximum.reduceat(values[:max(1, math.ceil(start+length))], indices)


class Timeline(QWidget):
    scrub = Signal(float)
    started = Signal()
    finished = Signal()
    windowChanged = Signal(float, float)  # visible start and end in seconds
    markerEdited = Signal(float, bool)  # absolute seconds, True to add

    def __init__(self):
        super().__init__()
        self.audio = None
        self._position = 0.
        self.start, self.end = 0., 1.
        self._previous = None
        self._drag = None
        self._hover = None
        self.mode = "auto"
        self.events = self.beats = np.empty(0)
        self._source = self._envelope = None
        self._rate = 60.
        self.cached = None
        self.setMinimumWidth(100)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setAccessibleName("音频时间轴与全曲导航")
        self._hint("wave")

    @property
    def duration(self):
        return self.audio.duration if self.audio is not None else 1.

    @property
    def span(self):
        return self.end-self.start

    @property
    def position(self):
        return self._position

    @position.setter
    def position(self, seconds):
        # During playback a zoomed view follows by pages. Browsing elsewhere
        # while playing should not snap back on the next 32 ms timer tick.
        if self.start <= self._position <= self.end:
            self.reveal(seconds)
        self._position = seconds
        self.update()

    def load(self, analysis, *, reset=False):
        first = self.audio is None
        new_song = reset or not first and analysis.duration != self.duration
        self.audio = analysis
        self.beats = (np.asarray(analysis.beat_times) if analysis.beat_times is not None
                      else np.flatnonzero(analysis.beat)/analysis.fps)
        # Full-scale samples are common in mastered tracks. Use the energy of
        # the whole window, so a clipped mix still shows its rhythmic contour.
        rms = analysis.rms
        self._levels = rms*(.2+.8*rms) if rms.strides[0] else rms
        if new_song or self.mode == "auto":
            self.set_events("auto", analysis.onset_times if analysis.onset_times is not None
                            else np.flatnonzero(analysis.onset)/analysis.fps)
        if new_song or first:
            self.start, self.end = 0., self.duration
            self.windowChanged.emit(self.start, self.end)
            self._previous = self._drag = self._hover = None
        if new_song:
            self._envelope = None
        self._overview = None
        self.cached = None
        self.update()

    def set_events(self, mode, times):
        """Supply active mode and absolute event times, including template and song offsets."""
        if mode == self.mode and times is self._source and isinstance(times, (np.ndarray, tuple)):
            return
        points = np.asarray(times if times is not None else (), dtype=float)
        if mode != self.mode or not np.array_equal(points, self.events):
            self.mode = mode
            self.events = np.unique(points[(0 <= points) & (points < self.duration)])
            self.cached = None
            self._hint("wave")
            self.update()
        self._source = times

    def set_envelope(self, values, fps=60):
        """Continuous post-curve output, indexed by song time, for Audio mode."""
        if values is self._envelope and fps == self._rate:
            return
        self._envelope = None if values is None else np.asarray(values)
        self._rate = fps
        self.cached = None
        self.update()

    # Waveform and thumbnail share the same horizontal bounds. Their time
    # scales are different, and stay in song seconds across widget resizes.
    @property
    def _width(self):
        return self.width()-20

    @property
    def _nav(self):
        return min(25, max(17, self.height()//5))

    @property
    def _wave_y(self):
        return self._nav + (22 if self.height()<88 else 26)

    def _x(self, time):
        return 10 + (time-self.start)*self._width/self.span

    def _at(self, x, snap=False):
        t = self.start + self.span*max(0., min(1., (x-10)/self._width))
        if snap and len(self.beats):
            t = _nearest(self.beats, t)
        return max(0., min(self.duration, t))

    def _full_time(self, x):
        return self.duration*max(0., min(1., (x-10)/self._width))

    def _thumb(self):
        # Keep both handles and a central pan target usable at maximum zoom.
        width = max(28., self._width*self.span/self.duration)
        travel = self.duration-self.span
        x = 10 + (self._width-width)*self.start/travel if travel > 0 else 10.
        return QRectF(x, 2, width, self._nav-2)

    @property
    def _zoom_box(self):
        return QRectF(self.width()-66, self._nav+2, 56, self._wave_y-self._nav-5)

    def set_window(self, start, span):
        """Set the visible interval using song seconds, without moving the playhead."""
        span = min(self.duration, max(.25, span))
        start = max(0., min(self.duration-span, start))
        end = min(self.duration, start+span)
        if (start, end) == (self.start, self.end):
            return
        self.start, self.end = start, end
        self.windowChanged.emit(start, end)
        self.cached = None
        self.update()

    def reveal(self, time):
        if not self._drag and not self.start <= time <= self.end:
            fraction = .12 if time > self.end else .88
            self.set_window(time-self.span*fraction, self.span)

    def _zoom(self, times, x):
        fraction = max(0., min(1., (x-10)/self._width))
        span = max(.25, self.span/times)
        self.set_window(self._at(x)-span*fraction, span)

    def _toggle_view(self):
        if self.span < self.duration:
            self._previous = self.start, self.span
            self.set_window(0., self.duration)
        elif self._previous:
            self.set_window(*self._previous)
        else:
            self._zoom(4., self._x(self.position))

    def _hint(self, region):
        if region == "nav":
            tip = "拖动两端缩放，拖动中间平移。点击外侧查看该处，双击全览。"
        elif region == "zoom":
            tip = "点击切换全曲和局部视图  ·  Shift + 4"
        else:
            tip = ("左键定位，Shift 吸附节拍。滚轮缩放，Shift + 滚轮或中键平移。\n"
                   "Ctrl + 右键拖选放大，Ctrl + 右击切换全览。")
            if self.mode == "auto":
                tip += "\n双击波形添加起音，右击橙色标记删除。"
            self.setAccessibleDescription("拖动缩略图边缘缩放，中间平移。" + tip)
        if self.toolTip() != tip:
            self.setToolTip(tip)

    def _target(self, point):
        x = point.x()
        if point.y() <= self._nav:
            thumb = self._thumb()
            if abs(x-thumb.left()) <= 7:
                return "left"
            if abs(x-thumb.right()) <= 7:
                return "right"
            return "pan" if thumb.left() < x < thumb.right() else "center"
        return "zoom" if self._zoom_box.contains(point) else "wave"

    def _marker(self, x):
        if len(self.events):
            t = _nearest(self.events, self._at(x))
            if self.start <= t <= self.end and abs(self._x(t)-x) <= 6:
                return t
        return None

    def _seek(self, event):
        pos = event.position()
        snap = event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        marker = self._marker(pos.x()) if self._wave_y <= pos.y() < self._wave_y+7 else None
        self.scrub.emit(marker if marker is not None and not snap else self._at(pos.x(), snap))

    def mousePressEvent(self, event):
        if self.audio is None or self._drag:
            return
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        pos = self._hover = event.position()
        x = self._anchor = pos.x()
        target = self._target(pos)
        if event.button() == Qt.MouseButton.MiddleButton:
            self._drag = "grab"
        elif event.button() == Qt.MouseButton.RightButton:
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self._drag = "select"
                self._select_nav = pos.y() <= self._nav
            elif self.mode == "auto" and pos.y() >= self._wave_y:
                marker = self._marker(x)
                if marker is not None:
                    self.markerEdited.emit(marker, False)
        elif event.button() == Qt.MouseButton.LeftButton:
            if target == "wave":
                self._drag = "seek"
                self.started.emit()
                self._seek(event)
            elif target == "zoom":
                self._toggle_view()
            elif target == "center":
                self.set_window(self._full_time(x)-self.span/2, self.span)
                self._drag = "pan"
            else:
                self._drag = target
        self._origin = self.start, self.end
        if self._drag in ("grab", "pan"):
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self.update()

    def mouseMoveEvent(self, event):
        if self.audio is None:
            return
        self._hover = pos = event.position()
        if self._drag:
            left, right = self._origin
            dx = pos.x()-self._anchor
            dt = dx*self.duration/self._width
            if self._drag == "pan":
                travel = self._width-self._thumb().width()
                if travel > 0:
                    self.set_window(left+dx*(self.duration-(right-left))/travel, right-left)
            elif self._drag == "left":
                t = max(0., min(left+dt, right-.25))
                self.set_window(t, right-t)
            elif self._drag == "right":
                self.set_window(left, min(self.duration-left, right+dt-left))
            elif self._drag == "grab":
                self.set_window(left-dx*(right-left)/self._width, right-left)
            elif self._drag == "seek":
                self._seek(event)
        else:
            target = self._target(pos)
            self._hint(target if target in ("wave", "zoom") else "nav")
            cursor = Qt.CursorShape.PointingHandCursor
            if target in ("left", "right"):
                cursor = Qt.CursorShape.SizeHorCursor
            elif target == "pan":
                cursor = Qt.CursorShape.OpenHandCursor
            elif target == "wave":
                cursor = Qt.CursorShape.CrossCursor
            self.setCursor(cursor)
        self.update()

    def mouseReleaseEvent(self, event):
        if not self._drag:
            return
        drag, self._drag = self._drag, None
        if drag == "seek":
            self.finished.emit()
        elif drag == "select":
            x = event.position().x()
            if abs(x-self._anchor) < 5:
                self._toggle_view()
            else:
                at = self._full_time if self._select_nav else self._at
                a, b = sorted((at(self._anchor), at(x)))
                self.set_window(a, b-a)
        self.mouseMoveEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self.audio is None or event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.position()
        if pos.y() <= self._nav:
            if self.span < self.duration:
                self._toggle_view()
        elif self.mode == "auto" and pos.y() >= self._wave_y:
            # Song edits are stored to seven decimals. Keep end clicks inside
            # that half-open interval even after offset removal and rounding.
            t = min(self._at(pos.x(), event.modifiers() & Qt.KeyboardModifier.ShiftModifier),
                    max(0., self.duration-1e-7))
            if not len(self.events) or abs(_nearest(self.events, t)-t) > 1e-7:
                self.markerEdited.emit(t, True)

    def leaveEvent(self, event):
        self._hover = None
        self.update()

    def wheelEvent(self, event):
        if self.audio is None or self._drag:
            return
        pixel = event.pixelDelta()
        delta = pixel if not pixel.isNull() else event.angleDelta()
        scale = 100 if not pixel.isNull() else 120
        if abs(delta.x()) > abs(delta.y()) or event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            movement = (delta.x() or delta.y())/scale
            self.set_window(self.start - movement*self.span*.14, self.span)
        elif delta.y():
            pos = event.position()
            times = 1.4**max(-20., min(20., delta.y()/scale))
            if pos.y() <= self._nav:
                span = max(.25, self.span/times)
                self.set_window(self._full_time(pos.x())-span/2, span)
            else:
                self._zoom(times, pos.x())
        event.accept()

    def keyPressEvent(self, event):
        if self.audio is not None and event.key() in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
            target = self.position if self.start <= self.position <= self.end else (self.start+self.end)/2
            x = self._hover.x() if self._hover is not None else self._x(target)
            self._zoom(2. if event.key() == Qt.Key.Key_PageUp else .5, x)
        elif event.key() == Qt.Key.Key_4 and event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self._toggle_view()
        else:
            super().keyPressEvent(event)

    def _columns(self, p, levels, top, height, brush):
        center = top+height/2
        step = self._width/len(levels)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(brush)
        for i, level in enumerate(levels):
            amplitude = max(.75, float(level)*(height/2-2))
            p.drawRoundedRect(QRectF(10+(i+.15)*step, center-amplitude, .7*step, 2*amplitude), 1., 1.)

    def _overview_wave(self, p):
        if self._overview is None or self._overview_key != self.cache_key:
            count = max(1, self._width//2)
            self._overview = _peaks(self._levels, 0, len(self._levels), count)
            self._overview_key = self.cache_key
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#101822"))
        p.drawRoundedRect(QRectF(10, 2, self._width, self._nav-2), 4, 4)
        self._columns(p, self._overview, 2, self._nav-2, QColor("#496176"))
        thumb = self._thumb()
        p.save()
        p.setClipRect(thumb)
        p.fillRect(thumb, QColor("#244252"))
        self._columns(p, self._overview, 2, self._nav-2, QColor("#83c6c7"))
        p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor("#5aadaf"), 1.0))
        p.drawRoundedRect(thumb, 3., 3.)
        p.setPen(Qt.PenStyle.NoPen)
        for edge in (thumb.left(), thumb.right()):
            p.setBrush(QColor("#69d6ca"))
            p.drawRoundedRect(QRectF(edge-3.5, 1., 7., self._nav), 2.5, 2.5)
            p.fillRect(QRectF(edge-.7, 5., 1.4, self._nav-8), QColor("#214656"))

    def _ruler(self, p, name, color):
        y = self._wave_y
        text = name if self.mode == "audio" else f"{name}  {len(self.events)}"
        label = QFont(self.font())
        label.setPixelSize(11)
        p.setFont(label)
        p.setPen(color)
        p.drawText(QPointF(10, y-7), text)
        limit = 18 + p.fontMetrics().horizontalAdvance(text)
        p.setBrush(QColor("#202c3b"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(self._zoom_box, 4., 4.)
        p.setPen(QColor("#beccdc"))
        zoom = self.duration/self.span
        p.drawText(self._zoom_box, Qt.AlignmentFlag.AlignCenter,
                   "全曲" if zoom == 1. else f"{zoom:.1f}×" if zoom<100 else f"{zoom:.0f}×")
        p.setFont(self._mono)
        step = next((v for v in _STEP if v*self._width >= 88*self.span),
                    max(1., math.ceil(88*self.span/self._width)))
        for tick in range(math.ceil(self.start*5/step), math.floor(self.end*5/step)+1):
            time = tick*step/5
            x = self._x(time)
            if not tick%5 and limit < x < self._zoom_box.left()-68:
                decimals = max(0, -math.floor(math.log10(step)))
                p.setPen(QColor("#91a1ba"))
                p.drawText(QPointF(x, y-7), _clock(time, decimals))
            p.setPen(QColor("#49576b" if not tick%5 else "#354155"))
            p.drawLine(QPointF(x, y-(5 if not tick%5 else 2)), QPointF(x, y))

    def _waveform(self, p, color):
        top, bottom = self._wave_y, self.height()-3
        height = bottom-top
        p.fillRect(QRectF(10, top, self._width, height), QColor("#141f2e"))
        beats = self.beats[self.beats.searchsorted(self.start):self.beats.searchsorted(self.end)]
        if len(beats)*8 < self._width:
            p.setPen(QColor("#2b3e54"))
            for beat in beats:
                x = self._x(beat)
                p.drawLine(QPointF(x, top), QPointF(x, bottom))
        wave = QLinearGradient(10, 0, self.width()-10, 0)
        for stop, shade in ((0., "#48d0bd"), (.48, "#63ccec"), (1., "#a7a1f4")):
            wave.setColorAt(stop, QColor(shade))
        has_curve = self.mode == "audio" and self._envelope is not None and len(self._envelope)
        count = max(1, self._width//3)
        samples, rate = self._levels, self.audio.fps
        # At close zoom average sub-frame samples to expose the shape of attacks.
        if self.span*rate < count and self.audio.wave.strides[0]:
            size = self.audio.wave.shape[1]
            start = int(self.start*rate)
            samples = self.audio.wave[start:math.ceil(self.end*rate)].ravel()
            origin, length = (self.start*rate-start)*size, self.span*rate*size
            if length < count:
                levels = _peaks(np.abs(samples), origin, length, count)
            else:
                ix = (origin+np.arange(count+1)*(length/count)).astype(int)
                power = np.cumsum(np.r_[0., samples**2], dtype=np.float64)
                levels = np.sqrt(np.maximum(0., np.diff(power[np.minimum(ix, len(samples))])/np.diff(ix)))
        else:
            levels = _peaks(samples, self.start*rate, self.span*rate, count)
        self._columns(p, levels, top+5, height-6, QColor("#415a74") if has_curve else wave)
        if has_curve:
            levels = _peaks(self._envelope, self.start*self._rate, self.span*self._rate, self._width)
            p.setPen(QPen(color, 1.45))
            p.drawPolyline(QPolygonF([QPointF(10+i, bottom-2-(height-5)*v) for i, v in enumerate(levels)]))
        elif self.mode != "audio":
            visible = self.events[self.events.searchsorted(self.start):self.events.searchsorted(self.end, "right")]
            # Rows with thousands of marks need one painted tick per pixel.
            coords = (visible-self.start)*(self._width/self.span)
            if len(coords)*7 > self._width:
                for pos in np.unique(np.rint(coords)):
                    p.fillRect(QRectF(10+pos, top, 1, 5), color)
            else:
                p.setBrush(color)
                p.setPen(Qt.PenStyle.NoPen)
                line = QColor(color)
                line.setAlpha(110)
                for x in coords+10:
                    p.fillRect(QRectF(x-.5, top+4, 1, height-4), line)
                    self._pin(p, x, top)
        tempo = self.audio.tempo_map
        if tempo is not None and tempo.mode == "manual" and self.mode != "tempo":
            p.setFont(self._mono)
            stop = 0.
            for part in tempo.segments:
                t = part.start+tempo.offset/1000
                if self.start <= t < self.end:
                    x = self._x(t)
                    p.fillRect(QRectF(x, top, 1., height), QColor("#f8b290"))
                    if height >= 46 and stop <= x <= self.width()-58:
                        text = f"{part.bpm:g}"
                        size = p.fontMetrics().horizontalAdvance(text)+6
                        p.fillRect(QRectF(x, bottom-15, size, 15), QColor("#192332"))
                        p.setPen(QColor("#ffc2a0"))
                        p.drawText(QPointF(x+3, bottom-4), text)
                        stop = x+size

    @staticmethod
    def _pin(p, x, y):
        p.drawPolygon(QPolygonF([QPointF(x-3.5, y), QPointF(x+3.5, y), QPointF(x, y+6)]))

    def _overlay(self, p, color):
        top = self._wave_y
        bottom = self.height()-3
        x = self._x(self.position)
        p.fillRect(QRectF(10, top, max(0., min(self._width, x-10)), bottom-top), QColor(48, 222, 207, 21))
        p.fillRect(QRectF(9.5+self._width*self.position/self.duration, 2, 1.5, self._nav-2), QColor("white"))
        if self._hover and self._drag == "select":
            a, b = sorted((self._anchor, self._hover.x()))
            area = (QRectF(a, 2, b-a, self._nav) if self._select_nav
                    else QRectF(a, top, b-a, bottom-top))
            p.fillRect(area, QColor(111, 175, 255, 84))
        if self._hover and self._hover.y() >= top and self._drag in (None, "seek"):
            t = self._marker(self._hover.x()) if self.mode != "audio" else None
            at = t if t is not None else self._at(self._hover.x())
            target = self._x(at)
            shade = color if t is not None else QColor("#e1ecf6")
            p.fillRect(QRectF(target-.5, top, 1., bottom-top), shade)
            p.setFont(self._mono)
            p.setPen(shade)
            box = QRectF(max(6., min(target-36., self.width()-78)), top-20, 72, 17)
            p.fillRect(box, QColor("#293949"))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, _clock(at, 3))
        if 10 <= x <= self.width()-10:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(_ACCENT))
            p.fillRect(QRectF(x-.8, top-3, 1.6, bottom-top+4), QColor(_ACCENT))
            self._pin(p, x, top-3)

    def paintEvent(self, event):
        if self.audio is None or self.height() < 52:
            return
        name, shade = _MODES[self.mode]
        color = QColor(shade)
        w, h, dpr = key = self.width(), self.height(), self.devicePixelRatioF()
        if self.cached is None or self.cache_key != key:
            self.cache_key = key
            self._mono = QFont("IBM Plex Mono")
            self._mono.setPixelSize(10)
            self.cached = QPixmap(round(w*dpr), round(h*dpr))
            self.cached.setDevicePixelRatio(dpr)
            self.cached.fill(Qt.GlobalColor.transparent)
            with QPainter(self.cached) as p:
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                self._overview_wave(p)
                self._ruler(p, name, color)
                self._waveform(p, color)
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.drawPixmap(0, 0, self.cached)
            self._overlay(p, color)
