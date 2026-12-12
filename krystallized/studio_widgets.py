"""Visual vocabulary and custom controls for the Qt desktop studio."""
from __future__ import annotations

import math
from functools import lru_cache
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QSize, QRectF, QPointF, Signal
from PySide6.QtGui import (
    QColor, QFont, QFontDatabase, QIcon, QImage, QLinearGradient, QPainter,
    QPainterPath, QPen, QPixmap, QPolygonF,
)
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFrame, QHBoxLayout, QLabel,
    QPushButton, QSlider, QVBoxLayout, QWidget,
)

PACKAGE = Path(__file__).parent
ASSETS = PACKAGE / "assets"
INK, TEXT, MUTED = "#eef3fa", "#c3cbdb", "#8491a8"
BG, PANEL, DECK, FIELD, RULE = "#0b0e14", "#11151e", "#151b26", "#1b2230", "#242c3b"
ACCENT = "#65f2d6"
MONO, FACE = "IBM Plex Mono", "Space Grotesk"


def font(px=13, weight=500, name=None, tracking=0):
    f = QFont(name) if name else QFont(QApplication.font())
    f.setPixelSize(px)
    f.setWeight(QFont.Weight(weight))
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    if tracking:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, tracking)
    return f


def setup(app):
    if app.property("kd_theme"):
        return
    app.setProperty("kd_theme", True)
    app.setStyle("Fusion")
    if hasattr(app.styleHints(), "setColorScheme"):
        app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    for file in ("NotoSansSC-Variable", "IBMPlexMono-Medium", "SpaceGrotesk-Variable"):
        QFontDatabase.addApplicationFont(str(PACKAGE / "fonts" / (file + ".ttf")))
    app.setFont(font(name="Noto Sans SC"))
    app.setStyleSheet("""
    QMainWindow, QDialog, QMenu, QAbstractItemView, QMessageBox { background: #11151e; }
    QWidget { color: #eef3fa; }
    QScrollArea, QScrollArea > QWidget > QWidget, QScrollArea > QWidget, QStackedWidget { border: none; background: transparent; }
    QMenu, QAbstractItemView { outline: none; padding: 5px; border: 1px solid #2e3746; border-radius: 7px; }
    QMenu::item, QAbstractItemView::item { padding: 7px 12px; border-radius: 4px; }
    QMenu::item:selected, QAbstractItemView::item:selected { background: #20343c; color: #65f2d6; }
    QMenu::separator { height: 1px; background: #2a3342; margin: 4px 8px; }
    QToolTip { color: #e7eef5; background: #202736; border: 1px solid #354154; padding: 6px; }
    QScrollBar:vertical { width: 6px; margin: 2px 0px; background: transparent; }
    QScrollBar::handle:vertical { background: #303a4b; min-height: 36px; border-radius: 3px; }
    QScrollBar::handle:vertical:hover { background: #53657b; }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }
    QPushButton { background: transparent; color: #c3cbdb; border: 1px solid transparent; border-radius: 7px; padding: 0px 8px; }
    QPushButton:hover, QPushButton:focus { background: #202837; color: #ffffff; }
    QPushButton:pressed, QPushButton:checked { background: #1a3439; color: #65f2d6; }
    QPushButton#quiet { background: #1a2130; border: 1px solid #2b3546; color:#e0e7ef; padding: 0px 12px; }
    QPushButton#quiet:hover { background:#273244; border-color:#47596e; }
    QPushButton#primary { color:#071d1c; background:#65f2d6; padding:0px 18px; font-weight:700; }
    QPushButton#primary:hover { background:#9ff8e6; }
    QPushButton#primary:pressed { background:#39c6b2; }
    QPushButton#icon { padding:0px; }
    QPushButton:disabled, QPushButton#primary:disabled, QPushButton#quiet:disabled { color: #4d586a; background: transparent; }
    QPushButton::menu-indicator { width: 0px; }
    QLineEdit, QComboBox { color:#dce5f0; background:#1b2230; border:1px solid #2b3546; border-radius:6px; padding: 0px 10px; selection-color: #091920; selection-background-color:#65f2d6; }
    QLineEdit:focus, QComboBox:focus { border-color: #49b3a6; }
    QComboBox::drop-down {border: none; width: 24px;}
    QComboBox::down-arrow {image:none;}
    QComboBox:hover, QLineEdit:hover { border-color:#40516a; }
    QProgressBar { color:#65f2d6; height:4px; background:#303a4b; border:none; border-radius:2px; }
    QProgressBar::chunk { background:#65f2d6; border-radius:2px; }
    QMessageBox QPushButton { min-width: 78px; min-height: 30px; background: #202837; }
    QMessageBox QPushButton:hover { background: #354155; }
    """)
    app.setWindowIcon(QIcon(str(ASSETS / "app.ico")))


def layout(parent=None, *, horizontal=False, pad=0, gap=0):
    box = (QHBoxLayout if horizontal else QVBoxLayout)(parent)
    box.setSpacing(gap)
    box.setContentsMargins(*((pad,)*4 if isinstance(pad, int) else pad))
    return box


def row(parent=None, pad=0, gap=0):
    return layout(parent, horizontal=True, pad=pad, gap=gap)


def panel(color=PANEL):
    widget = QFrame()
    widget.setObjectName("panel")
    widget.setStyleSheet("QFrame#panel {background:" + color + ";border:0;}")
    return widget


def rule(vertical=False):
    widget = panel(RULE)
    if vertical:
        widget.setFixedWidth(1)
    else:
        widget.setFixedHeight(1)
    return widget


def label(value, color=INK, px=13, weight=500, family=None, tracking=0):
    item = QLabel(value)
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setFont(font(px, weight, family, tracking))
    item.setStyleSheet("color:" + color)
    return item


def pil_image(pil):
    image = pil.convert("RGB") if pil.mode != "RGB" else pil
    w, h = image.size
    return QImage(image.tobytes(), w, h, w*3, QImage.Format.Format_RGB888).copy()


def draw_symbol(p, name, x, y, size, color):
    """Scale vector icons to the requested device-independent size."""
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(x, y)
    p.scale(size/24, size/24)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(color), 1.75, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))

    def line(*coords):
        p.drawPolyline(QPolygonF([QPointF(*pt) for pt in zip(coords[::2], coords[1::2])]))

    def circle(cx, cy, radius):
        p.drawEllipse(QPointF(cx, cy), radius, radius)

    def rect(x, y, w, h, r=2):
        p.drawRoundedRect(QRectF(x, y, w, h), r, r)

    if name == "import":
        line(5, 20, 3, 20, 3, 5, 10, 5, 12, 8, 21, 8, 21, 20, 19, 20)
        line(8, 15, 12, 11, 16, 15)
        line(12, 11, 12, 21)
    elif name == "export":
        line(3, 13, 3, 20, 21, 20, 21, 13)
        line(12, 15, 12, 3)
        line(7, 8, 12, 3, 17, 8)
    elif name in ("undo", "redo"):
        if name == "redo":
            p.translate(24, 0)
            p.scale(-1, 1)
        line(9, 4, 4, 9, 9, 14)
        path = QPainterPath(QPointF(4, 9))
        path.lineTo(14, 9)
        path.cubicTo(23, 9, 23, 20, 14, 20)
        path.lineTo(8, 20)
        p.drawPath(path)
    elif name in ("play", "pause", "next", "prev"):
        p.setBrush(QColor(color))
        if name == "pause":
            rect(6, 5, 3, 14, 1)
            rect(15, 5, 3, 14, 1)
        else:
            if name == "prev":
                p.translate(24, 0)
                p.scale(-1, 1)
            if name != "play":
                line(19, 5, 19, 19)
                p.translate(-1, 0)
            p.drawPolygon(QPolygonF([QPointF(6, 4), QPointF(19, 12), QPointF(6, 20)]))
    elif name in ("key", "keyed"):
        if name == "keyed":
            p.setBrush(QColor(color))
        p.drawPolygon(QPolygonF([QPointF(2, 12), QPointF(12, 2), QPointF(22, 12), QPointF(12, 22)]))
    elif name == "template":
        for a in (3, 14):
            for b in (3, 14):
                rect(a, b, 7, 7, 1.5)
    elif name == "save":
        line(4, 3, 16, 3, 21, 8, 21, 21, 3, 21, 3, 3, 4, 3)
        line(8, 3, 8, 9, 15, 9, 15, 3)
        line(8, 21, 8, 14, 16, 14, 16, 21)
    elif name == "layers":
        line(2, 8, 12, 3, 22, 8, 12, 13, 2, 8)
        line(3, 12, 12, 17, 21, 12)
        line(3, 16, 12, 21, 21, 16)
    elif name in ("eye", "hidden"):
        path = QPainterPath(QPointF(2, 12))
        path.cubicTo(7, 3, 17, 3, 22, 12)
        path.cubicTo(17, 21, 7, 21, 2, 12)
        p.drawPath(path)
        circle(12, 12, 3)
        if name == "hidden":
            line(4, 4, 20, 20)
    elif name in ("cover", "background"):
        rect(3, 3, 18, 18, 3)
        if name == "background":
            circle(9, 9, 2)
            line(4, 18, 10, 13, 12, 15, 17, 10, 21, 14)
        else:
            circle(12, 12, 5.8)
            circle(12, 12, .8)
    elif name == "spectrum":
        for i, h in enumerate((4, 12, 18, 8, 14)):
            line(4+i*4, 12-h/2, 4+i*4, 12+h/2)
    elif name == "wave":
        line(2, 12, 6, 12, 9, 4, 13, 20, 16, 8, 18, 12, 22, 12)
    elif name == "progress":
        line(2, 12, 12, 12)
        circle(15, 12, 3)
        line(18, 12, 22, 12)
    elif name == "title":
        line(4, 8, 4, 5, 20, 5, 20, 8)
        line(12, 5, 12, 20)
        line(9, 20, 15, 20)
    elif name == "artist":
        line(3, 6, 21, 6)
        line(3, 12, 20, 12)
        line(3, 18, 14, 18)
    elif name == "particles":
        line(10, 4, 12, 11, 19, 13, 12, 15, 10, 22, 8, 15, 2, 13, 8, 11, 10, 4)
        line(16, 5, 22, 5)
        line(19, 2, 19, 8)
    elif name == "grid":
        rect(3, 3, 18, 18)
        for i in (9, 15):
            line(3, i, 21, i)
            line(i, 3, i, 21)
    elif name == "glow":
        circle(12, 12, 4)
        for i in range(8):
            u, v = math.cos(i*math.pi/4), math.sin(i*math.pi/4)
            line(12+7*u, 12+7*v, 12+10*u, 12+10*v)
    elif name in ("expand", "safe", "collapse"):
        if name == "safe":
            rect(7, 8, 10, 8, 1)
        for _ in range(4):
            if name == "collapse":
                line(3, 9, 9, 9, 9, 3)
            else:
                line(3, 9, 3, 3, 9, 3)
            p.translate(24, 0)
            p.rotate(90)
    elif name == "reset":
        line(3, 3, 3, 9, 9, 9)
        p.drawArc(QRectF(3, 3, 18, 18), 159*16, -306*16)
    elif name == "repeat":
        line(3, 12, 3, 6, 20, 6, 16, 2)
        line(21, 12, 21, 18, 4, 18, 8, 22)
    elif name == "down":
        line(6, 9, 12, 15, 18, 9)
    elif name == "check":
        line(4, 12, 10, 18, 20, 6)
    elif name == "keyboard":
        rect(2, 5, 20, 14)
        for y in (9, 12):
            for x in (6, 10, 14, 18):
                line(x, y, x+.5, y)
        line(9, 15.5, 15, 15.5)
    elif name == "pencil":
        line(4, 16, 16, 4, 20, 8, 8, 20, 3, 21, 4, 16)
        line(13, 7, 17, 11)
    elif name == "meter":
        line(4, 19, 9, 4, 15, 4, 20, 19, 4, 19)
        line(10, 15, 19, 5)
    elif name == "sliders":
        for y, x in ((5, 16), (12, 8), (19, 14)):
            line(3, y, x-2, y)
            circle(x, y, 2.2)
            line(x+2, y, 21, y)
    p.restore()


@lru_cache(maxsize=120)
def icon(name, color=TEXT, size=18):
    side = size*3
    item = QIcon()
    for mode, ink in ((QIcon.Mode.Normal, color), (QIcon.Mode.Disabled, "#465267")):
        pm = QPixmap(side, side)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        draw_symbol(p, name, 0, 0, side, ink)
        p.end()
        pm.setDevicePixelRatio(3)
        item.addPixmap(pm, mode)
    return item


def button(text, fn, symbol="", tip="", kind="", color=TEXT, height=34, size=18):
    b = QPushButton(" "+text if text and symbol else text)
    b.setObjectName(kind or ("icon" if not text else ""))
    if symbol:
        b.setIcon(icon(symbol, color, size))
        b.setIconSize(QSize(size, size))
    b.setFixedHeight(height)
    if not text:
        b.setFixedWidth(height)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setToolTip(tip or text)
    b.setAutoDefault(False)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    if fn:
        b.clicked.connect(lambda: fn())
    return b


class Choice(QComboBox):
    def __init__(self, options, fn):
        super().__init__()
        for key, text in options.items():
            self.addItem(text, key)
        self.setFixedHeight(32)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.activated.connect(lambda *_: fn(self.currentData()))

    def select(self, value):
        self.setCurrentIndex(self.findData(value))

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        draw_symbol(p, "down", self.width()-24, (self.height()-16)/2, 16, MUTED)
        p.end()

    def wheelEvent(self, event):
        event.ignore()


class Trackbar(QSlider):
    """Direct manipulation, filled centre rail and double-click default."""
    reset = Signal()

    def __init__(self, maximum):
        super().__init__(Qt.Orientation.Horizontal)
        self.setRange(0, maximum)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(20)
        self.setMinimumWidth(46)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        x = 6+(self.width()-12)*(self.value()-self.minimum())/max(1, self.maximum()-self.minimum())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#303b4c"))
        p.drawRoundedRect(QRectF(5, 8.5, self.width()-10, 3), 1.5, 1.5)
        p.setBrush(QColor(ACCENT))
        p.drawRoundedRect(QRectF(5, 8.5, x-4, 3), 1.5, 1.5)
        p.setPen(QPen(QColor("#0b1119"), 1.2))
        p.setBrush(QColor(ACCENT if self.underMouse() or self.isSliderDown() else "#dbe5ed"))
        p.drawEllipse(QPointF(x, 10), 6, 6)
        p.end()

    def _set(self, event):
        t = (event.position().x()-6) / max(1, self.width()-12)
        self.setValue(round(self.minimum()+t*(self.maximum()-self.minimum())))

    def mousePressEvent(self, event):
        self.setSliderDown(True)
        self._set(event)

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            self._set(event)

    def mouseReleaseEvent(self, event):
        self.setSliderDown(False)

    def wheelEvent(self, event):
        event.ignore()

    def mouseDoubleClickEvent(self, event):
        self.reset.emit()


class Segments(QWidget):
    def __init__(self, choices, fn):
        super().__init__()
        box = row(self, pad=3, gap=3)
        self.buttons = {}
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("""
        Segments {background:#0c1018; border:1px solid #222a38; border-radius:8px;}
        Segments QPushButton {border:none; font-size:12px; border-radius:5px; padding:0px 3px; color:#8e9ab1;}
        Segments QPushButton:checked {background:#253743; color:#74f1da; font-weight:600;}
        """)
        for key, name in choices.items():
            b = button(name, lambda k=key: fn(k), height=27)
            b.setCheckable(True)
            b.setAutoExclusive(True)
            self.buttons[key] = b
            box.addWidget(b, 1)

    def select(self, value):
        if value in self.buttons:
            self.buttons[value].setChecked(True)


class KeyTimeline(QWidget):
    """Click a marker to jump to the precise key time for a layer or a scene parameter."""
    def __init__(self, host, positions):
        super().__init__()
        self.host = host
        self.positions = positions
        self.setFixedHeight(32)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("拖动定位，点击菱形跳转到该关键帧")

    def marks(self):
        return [(9+at*(self.width()-18), at*self.host.duration) for at in self.positions()]

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#1a2231"))
        p.drawRoundedRect(QRectF(self.rect()), 5, 5)
        x = 9+self.host.position/max(.001, self.host.duration)*(self.width()-18)
        p.fillRect(QRectF(9, 15, self.width()-18, 2), QColor("#3d4e63"))
        p.fillRect(QRectF(9, 15, x-9, 2), QColor("#499887"))
        p.setPen(QPen(QColor(ACCENT), 1.4))
        p.drawLine(QPointF(x, 4), QPointF(x, 28))
        for pos, time in self.marks():
            on_key = abs(time-self.host.position) <= .5/60
            p.setPen(QPen(QColor(BG), 1))
            p.setBrush(QColor(ACCENT if on_key else "#c7d6eb"))
            p.drawPolygon(QPolygonF([QPointF(pos-6, 16), QPointF(pos, 10),
                                     QPointF(pos+6, 16), QPointF(pos, 22)]))
        p.end()

    def _seek(self, event):
        x = event.position().x()
        point = min(self.marks(), key=lambda m: abs(m[0]-x), default=None)
        if point and abs(point[0]-x) < 7:
            self.host.jump(point[1])
        else:
            at = max(0., min(1., (x-9)/max(1, self.width()-18)))
            self.host.jump(at*self.host.duration)

    def mousePressEvent(self, event):
        self.host.pause()
        self._seek(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._seek(event)


class Timeline(QWidget):
    scrub = Signal(float)
    started = Signal()
    finished = Signal()

    def __init__(self):
        super().__init__()
        self.audio = None
        self.position = 0.
        self.cached = None
        self.setMinimumWidth(100)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("拖动定位  ·  按住 Shift 吸附至最近的节拍")

    def load(self, analysis):
        self.audio = analysis
        self.beats = (analysis.beat_times if analysis.beat_times is not None else np.flatnonzero(analysis.beat)/analysis.fps)
        self.cached = None
        self.update()

    def _paint_track(self, w, h):
        margin = 10
        dpr = self.devicePixelRatioF()
        image = QPixmap(round(w*dpr), round(h*dpr))
        image.setDevicePixelRatio(dpr)
        image.fill(Qt.GlobalColor.transparent)
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = w-2*margin
        self.labels = []
        duration = self.audio.duration
        step = next((v for v in (.1, .2, .5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600)
                     if v * width >= 76 * duration), max(1, math.ceil(duration*76/width)))
        for i in range(math.floor(duration*5/step)+1):
            x = margin + width*i*step/(duration*5)
            p.setPen(QColor("#3e4a5f" if i % 5 == 0 else "#293241"))
            p.drawLine(QPointF(x, 24 if i%5 == 0 else 28), QPointF(x, 31))
            if i % 5 == 0 and x <= w-37:
                time = i*step/5
                t = f"{int(time//60):02}:{int(time%60):02}" if step >= 1 else f"{time:.1f}s"
                self.labels.append((x, t))
        sky = QLinearGradient(0, 32, 0, h)
        sky.setColorAt(0, QColor("#152330"))
        sky.setColorAt(1, QColor("#15212f"))
        p.setPen(QPen(QColor("#233445"), 1))
        p.setBrush(sky)
        p.drawRoundedRect(QRectF(margin, 33, width, h-39), 5, 5)
        if len(self.beats) and width/len(self.beats) > 8:
            p.setPen(QColor("#273b4c"))
            for t in self.beats:
                x = margin + width * t/duration
                p.drawLine(QPointF(x, 34), QPointF(x, h-7))
                p.fillRect(QRectF(x-1, 33, 2, 3), QColor("#53778e"))
        if self.audio.tempo_map is not None:
            for part in self.audio.tempo_map.segments:
                start=part.start+self.audio.tempo_map.offset/1000
                if 0<=start<duration:
                    x=margin+width*start/duration
                    p.setPen(QPen(QColor("#f0be79"),1.3))
                    p.drawLine(QPointF(x,30),QPointF(x,h-5))
                    p.setFont(font(10,600,name=MONO))
                    p.drawText(QPointF(x+3,30),f"{part.bpm:g}")
        # Preserve transients when displaying a ten-minute song in one row.
        count = max(1, (width-10)//3)
        samples = (np.zeros(1) if self.audio.wave.strides[0]==0 else
                   np.maximum(self.audio.rms,np.abs(self.audio.wave).max(axis=1)*.72))
        if count < len(samples):
            levels = np.maximum.reduceat(samples, np.linspace(0, len(samples), count, endpoint=False).astype(int))
        else:
            levels = np.interp(np.linspace(0, len(samples)-1, count), np.arange(len(samples)), samples)
        levels /= max(float(levels.max()), .001)
        p.setPen(Qt.PenStyle.NoPen)
        wave = QLinearGradient(0, 0, w, 0)
        wave.setColorAt(0, QColor("#49cfbd"))
        wave.setColorAt(.48, QColor("#60c9ea"))
        wave.setColorAt(1, QColor("#9694ec"))
        p.setBrush(wave)
        mid = 33+(h-39)/2
        for j, level in enumerate(levels):
            amp = max(1., ((h-39)/2-4)*float(level))
            p.drawRoundedRect(QRectF(margin+5+j*3, mid-amp, 1.9, amp*2), .94, .94)
        p.end()
        return image

    def paintEvent(self, event):
        if self.audio is None or self.height() < 52:
            return
        key = (self.width(), self.height(), self.devicePixelRatioF())
        if self.cached is None or self.cache_key != key:
            self.cached = self._paint_track(*key[:2])
            self.cache_key = key
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.drawPixmap(0, 0, self.cached)
        x = 10 + (self.width()-20)*self.position/self.audio.duration
        p.setFont(font(10, name=MONO))
        p.setPen(QColor(MUTED))
        for pos, text in self.labels:
            if x < pos-9 or x > pos+39:
                p.drawText(QPointF(pos, 17), text)
        p.fillRect(QRectF(10, 33, x-10, self.height()-39), QColor(49, 231, 199, 29))
        p.setPen(QPen(QColor(ACCENT), 1.6))
        p.drawLine(QPointF(x, 13), QPointF(x, self.height()-4))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(ACCENT))
        p.drawPolygon(QPolygonF([QPointF(x-6, 4), QPointF(x+6, 4), QPointF(x+6, 14),
                                QPointF(x, 20), QPointF(x-6, 14)]))
        p.end()

    def _seek(self, event):
        time = max(0., min(1., (event.position().x()-10)/(self.width()-20))) * self.audio.duration
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier and len(self.beats):
            time = self.beats[np.argmin(np.abs(self.beats-time))]
        self.scrub.emit(float(time))

    def mousePressEvent(self, event):
        self.started.emit()
        self._seek(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._seek(event)

    def mouseReleaseEvent(self, event):
        self.finished.emit()
