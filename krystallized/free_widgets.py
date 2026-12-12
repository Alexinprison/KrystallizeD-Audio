"""Layer stack and property editors for the free composition workspace."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QApplication, QColorDialog, QFrame, QLineEdit,
    QListWidget, QListWidgetItem, QMenu, QSizePolicy, QStackedWidget,
    QStyledItemDelegate, QStyle, QWidget,
)

from .effects import THEMES
from .composition import ALIGNS, BLENDS, DRIVERS, FACES, KINDS, RANGES, STYLES, TARGETS, Element
from .studio_controls import Readout, scroll
from .studio_widgets import (
    ACCENT, BG, INK, MONO, MUTED, TEXT, Choice, Segments, Trackbar, button,
    draw_symbol, font, label, layout, row, rule,
)

_GLYPHS = {"image": "background", "text": "title", "light": "glow", "lens": "cover",
           "shape": "template"}
_TINT = {
    "background": "#b6a2ff", "image": "#9faeff", "cover": "#ecb993",
    "spectrum": "#65f2d6", "wave": "#63cafa", "lens": "#d29df6",
    "light": "#ffd479", "shape": "#92bcff", "particles": "#efb1d7",
    "text": "#becfe8", "progress": "#8bdbc1",
}


def _draw(p, name, x, y, size, color):
    if name not in {"add", "lock", "unlock", "duplicate", "delete", "up", "swap", "key"}:
        draw_symbol(p, _GLYPHS.get(name, name), x, y, size, color)
        return
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(x, y)
    p.scale(size/24, size/24)
    p.setPen(QPen(QColor(color), 1.7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                  Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)

    def path(*coords):
        p.drawPolyline(QPolygonF([QPointF(*pt) for pt in zip(coords[::2], coords[1::2])]))

    if name == "add":
        path(4, 12, 20, 12)
        path(12, 4, 12, 20)
    elif name in ("lock", "unlock"):
        p.drawRoundedRect(QRectF(4, 10, 16, 11), 3, 3)
        p.drawArc(QRectF(7, 2, 10, 10), 0, 180*16)
        path(7, 7, 7, 10)
        if name == "lock":
            path(17, 7, 17, 10)
        path(12, 14, 12, 17)
    elif name == "duplicate":
        p.drawRoundedRect(QRectF(8, 8, 13, 13), 2, 2)
        path(15, 5, 15, 3, 3, 3, 3, 15, 5, 15)
    elif name == "delete":
        path(3, 6, 21, 6)
        path(8, 6, 9, 3, 15, 3, 16, 6)
        path(5, 6, 6, 21, 18, 21, 19, 6)
        path(10, 10, 10, 17)
        path(14, 10, 14, 17)
    elif name == "swap":
        path(3, 8, 21, 8, 17, 4)
        path(21, 16, 3, 16, 7, 20)
    elif name == "key":
        path(2, 12, 12, 2, 22, 12, 12, 22, 2, 12)
    else:
        path(6, 15, 12, 9, 18, 15)
    p.restore()


@lru_cache(maxsize=64)
def _icon(name, tint=TEXT):
    result = QIcon()
    for mode, color in ((QIcon.Mode.Normal, tint), (QIcon.Mode.Disabled, "#475366")):
        pix = QPixmap(60, 60)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        _draw(p, name, 0, 0, 60, color)
        p.end()
        pix.setDevicePixelRatio(3)
        result.addPixmap(pix, mode)
    return result


def _tool(name, tip, callback, height=29, color=TEXT):
    b = button("", callback, tip=tip, height=height)
    b.setIcon(_icon(name, color))
    b.setIconSize(QSize(17, 17))
    b.setAccessibleName(tip)
    return b


def _elide(p, text, box):
    if box.width() > 0:
        text = p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(box.width()))
        p.drawText(box, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)


class _Row(QStyledItemDelegate):
    def paint(self, p, opt, index):
        uid, kind, name, desc, shown, locked, keyed = index.data(Qt.ItemDataRole.UserRole)
        active = self.parent().active == uid
        hover = opt.state & QStyle.StateFlag.State_MouseOver
        p.save()
        p.translate(opt.rect.topLeft())
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = opt.rect.width(), opt.rect.height()
        mid = h/2
        p.setPen(Qt.PenStyle.NoPen)
        if active or hover:
            p.setBrush(QColor("#18353b" if active else "#1d2532"))
            p.drawRoundedRect(QRectF(0, 1, w, h-2), 7, 7)
        if not shown:
            p.setOpacity(.48)
        tint = _TINT.get(kind, ACCENT)
        chip = QColor(tint)
        chip.setAlpha(24)
        p.setBrush(chip)
        p.drawRoundedRect(QRectF(7, mid-13, 26, 26), 6, 6)
        _draw(p, kind, 12, mid-8, 16, tint)
        p.setPen(QColor(ACCENT if active else INK))
        p.setFont(font(12, 600 if active else 500))
        _elide(p, name, QRectF(41, mid-17, w-89, 18))
        p.setFont(font(10))
        p.setPen(QColor("#94c8c5" if active else MUTED))
        if keyed:
            _draw(p, "key", 41, mid+4, 11, ACCENT)
        dx = 14 if keyed else 0
        _elide(p, desc, QRectF(41+dx, mid, w-89-dx, 16))
        p.setOpacity(1.)
        _draw(p, "lock" if locked else "unlock", w-43, mid-7, 14,
              "#ffcd8a" if locked else MUTED if hover else "#4c5a70")
        _draw(p, "eye" if shown else "hidden", w-23, mid-8, 16, ACCENT if active else MUTED)
        p.restore()


class _LayerList(QListWidget):
    """Map the top-first list to a bottom-first scene, committing each drag once."""

    def __init__(self, host):
        super().__init__()
        self.host = host
        self.active = ""
        self.press = self.slot = None
        self.setSelectionMode(self.SelectionMode.NoSelection)
        self.setItemDelegate(_Row(self))
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setVerticalScrollMode(self.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setStyleSheet("QListWidget {background:transparent; padding:0; border:none;}")
        self.setMinimumSize(0, 0)

    def sync(self, elements):
        selected = self.host.selected
        focus_changed = self.active != selected
        self.active = selected
        while self.count() > len(elements):
            self.takeItem(self.count()-1)
        for i, layer in enumerate(reversed(elements)):
            if i == self.count():
                item = QListWidgetItem(self)
                item.setSizeHint(QSize(1, 46))
            item = self.item(i)
            desc = (THEMES[self.host.scene.fx.theme] + " · 原样" if layer.native
                    else STYLES[layer.kind].get(layer.style, KINDS[layer.kind]))
            item.setData(Qt.ItemDataRole.UserRole, (
                layer.uid, layer.kind, layer.name, desc, layer.visible, layer.locked, bool(layer.keys)))
            tip = "拖动排序，双击重命名。" if getattr(self.host, "editing", True) else "点击调整参数。"
            item.setToolTip(f"{layer.name}  ·  {desc}\n{tip}右侧可锁定或隐藏。")
            if focus_changed and selected == layer.uid:
                self.scrollToItem(item)
        self.viewport().update()

    def mousePressEvent(self, event):
        self.press = self.slot = None
        pos = event.position().toPoint()
        item = self.itemAt(pos)
        if not item:
            return
        uid = item.data(Qt.ItemDataRole.UserRole)[0]
        if event.button() == Qt.MouseButton.RightButton:
            menu = QMenu(self)
            for key, title in (("rename", "重命名"), ("duplicate", "复制图层"),
                               ("visibility", "显示 / 隐藏"), ("lock", "锁定 / 解锁"),
                               ("delete", "删除图层")):
                if key not in ("lock","visibility") and not getattr(self.host,"editing",True):
                    continue
                menu.addAction(title, lambda checked=False, k=key: self.host.layer_action(k, uid))
            menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            menu.popup(event.globalPosition().toPoint())
        elif event.button() == Qt.MouseButton.LeftButton:
            edge = self.viewport().width() - pos.x()
            if edge <= 47:
                self.host.layer_action("lock" if edge > 25 else "visibility", uid)
            else:
                self.press = (uid, self.row(item), pos)

    def mouseDoubleClickEvent(self, event):
        if self.press and getattr(self.host,"editing",True):
            uid = self.press[0]
            self.press = None
            self.host.layer_action("rename", uid)

    def mouseMoveEvent(self, event):
        if not getattr(self.host,"editing",True) or not self.press or not event.buttons() & Qt.MouseButton.LeftButton:
            super().mouseMoveEvent(event)
            return
        pos = event.position().toPoint()
        if (pos-self.press[2]).manhattanLength() < QApplication.startDragDistance() and self.slot is None:
            return
        y = pos.y()
        bar = self.verticalScrollBar()
        if y < 15 or y > self.viewport().height()-15:
            bar.setValue(bar.value()+(-13 if y < 15 else 13))
        self.slot = self.count()
        for i in range(self.count()):
            if y < self.visualItemRect(self.item(i)).center().y():
                self.slot = i
                break
        self.setCursor(Qt.CursorShape.ClosedHandCursor)
        self.viewport().update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.slot is not None and self.count():
            p = QPainter(self.viewport())
            row = self.visualItemRect(self.item(min(self.slot, self.count()-1)))
            y = row.top() if self.slot < self.count() else row.bottom()-1
            p.fillRect(2, y, self.viewport().width()-4, 2, QColor(ACCENT))
            p.end()

    def mouseReleaseEvent(self, event):
        if not self.press:
            return
        uid, source, _ = self.press
        slot = self.slot
        self.press = self.slot = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.viewport().update()
        if slot is None:
            self.host.select(uid)
        else:
            dest = slot - int(slot > source)
            if source != dest:
                self.host.reorder(uid, self.count()-1-dest)


class LayerStack(QFrame):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        outer = layout(self)
        head = row(pad=(16, 13, 15, 10))
        head.addWidget(label("图层", INK, 14, 600))
        head.addStretch()
        self.count = label("", MUTED, 11, family=MONO)
        head.addWidget(self.count)
        outer.addLayout(head)
        actions = row(pad=(12, 0, 12, 10))
        self.add = button("添加图层", self.add_menu, tip="添加图层  Ctrl+L", kind="quiet", height=32)
        self.add.setIcon(_icon("add", ACCENT))
        self.add.setIconSize(QSize(16, 16))
        actions.addWidget(self.add)
        self.reset = button("还原模板参数", lambda: host.reset_template(), "reset",
                            "恢复当前模板的初始设置，保留曲目与鼓轨", kind="quiet", height=32, size=15)
        actions.addWidget(self.reset)
        outer.addLayout(actions)
        outer.addWidget(rule())
        middle = layout(pad=(8, 6, 6, 5))
        outer.addLayout(middle, 1)
        self.layers = _LayerList(host)
        middle.addWidget(self.layers, 1)
        self.empty = label("画布为空\n点击上方按钮添加第一层", MUTED, 12)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        middle.addWidget(self.empty, 1)
        outer.addWidget(rule())
        strip = row(pad=(6, 7, 6, 4))
        self.actions = {}
        for key, text in (("up", "向上移一层  Alt+↑"), ("down", "向下移一层  Alt+↓"),
                          ("duplicate", "复制图层  Ctrl+D"), ("rename", "重命名  F2"),
                          ("delete", "删除图层  Delete")):
            btn = _tool("pencil" if key == "rename" else key, text,
                        lambda k=key: host.layer_action(k), height=27)
            self.actions[key] = btn
            strip.addWidget(btn)
        outer.addLayout(strip)
        self.blank = button("新建空白画布", lambda: host.layer_action("blank"),
                            "reset", "清空图层，重新开始", height=34, size=15, color=MUTED)
        outer.addWidget(self.blank)

    def add_menu(self):
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.setMinimumWidth(max(176, self.add.width()))
        for i, key in enumerate(("spectrum", "wave", "lens", "particles", "light",
                                  "progress", "text", "shape", "image", "cover", "background")):
            if i in (5, 8):
                menu.addSeparator()
            menu.addAction(_icon(key, _TINT[key]), KINDS[key], lambda checked=False, k=key: self.host.add_element(k))
        menu.popup(self.add.mapToGlobal(self.add.rect().bottomLeft()))

    def sync(self):
        editing = getattr(self.host, "editing", True)
        self.add.setVisible(editing)
        self.blank.setVisible(editing)
        self.reset.setVisible(not editing)
        items = self.host.scene.composition or []
        self.empty.setText("画布为空\n点击上方按钮添加第一层" if editing else "点击「编辑模板」添加图层")
        count = len(items)
        node = self.host.element() if items else None
        self.count.setText(f"可见 {sum(x.visible for x in items)} / {count}")
        self.layers.setVisible(bool(items))
        self.empty.setVisible(not items)
        self.layers.sync(items)
        for key, b in self.actions.items():
            b.setVisible(editing)
            allowed = editing and node is not None
            if allowed and key in ("up", "down"):
                allowed = (items[-1 if key == "up" else 0].uid != node.uid)
            b.setEnabled(allowed)
        self.blank.setEnabled(bool(items))


class _Field(QWidget):
    """One labelled row that can be shown or hidden for a particular layer."""
    def __init__(self, title, control):
        super().__init__()
        line = row(self, gap=8)
        self.caption = label(title, TEXT, 12)
        self.caption.setFixedWidth(62)
        line.addWidget(self.caption)
        line.addWidget(control, 1)


class _Number(_Field):
    def __init__(self, host, key, title):
        lo, hi = RANGES[key]
        integral = key in ("angle", "count")
        self.unit = 1 if integral else 1000 if key in ("x", "y", "width", "height") else 100
        self.factor = 1 if integral else 100
        suffix = {"angle": "°", "count": ""}.get(key, "%")
        wrap = QWidget()
        super().__init__(title, wrap)
        line = row(wrap, gap=8)
        self.host, self.key = host, key
        self.slider = Trackbar(round(hi*self.unit))
        self.slider.setMinimum(round(lo*self.unit))
        self.slider.setToolTip("拖动调节，双击恢复默认值")
        self.slider.valueChanged.connect(self.changed)
        self.slider.reset.connect(self.reset)
        self.readout = Readout(lo, hi, 1, True)
        self.readout.setFixedWidth(58)
        self.readout.low, self.readout.high = lo*self.factor, hi*self.factor
        self.readout.suffix, self.readout.step = suffix, self.factor/self.unit
        self.readout.setToolTip(f"可直接输入 {lo*self.factor:g}–{hi*self.factor:g}{suffix}，↑ ↓ 微调")
        self.readout.valueChanged.connect(lambda v: self.slider.setValue(round(v*self.unit/self.factor)))
        line.addWidget(self.slider, 1)
        line.addWidget(self.readout)

    def reset(self):
        layer = self.host.element()
        if layer:
            initial = getattr(self.host, "initial_layer", lambda _: None)(layer)
            default = initial or Element(layer.kind)
            value = getattr(default.pose(self.host.position/self.host.duration), self.key)
            self.host.set_property(self.key, value)
            self.sync(self.host.current_pose())

    def changed(self, tick):
        value = tick if self.key == "count" else tick / self.unit
        self.readout.setValue(value*self.factor)
        self.host.set_property(self.key, value, True)

    def sync(self, node):
        value = getattr(node, self.key)
        self.slider.blockSignals(True)
        self.slider.setValue(round(value*self.unit))
        self.slider.blockSignals(False)
        if not (self.readout.hasFocus() and self.readout.isModified()):
            self.readout.setValue(value*self.factor)


class _Color(QWidget):
    def __init__(self, host, key):
        super().__init__()
        self.host, self.key = host, key
        self.value = None
        line = row(self, gap=0)
        self.chip = button("", self.choose, tip="打开调色板", height=29)
        self.field = QLineEdit()
        self.field.setMaxLength(7)
        self.field.setAcceptDrops(False)
        self.field.setFont(font(11, name=MONO))
        self.field.setStyleSheet("QLineEdit { padding:0 3px; border-top-left-radius:0; border-bottom-left-radius:0; }")
        self.field.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.field.setFixedHeight(29)
        self.field.setMinimumWidth(56)
        self.field.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.field.setToolTip("输入六位十六进制色值")
        self.field.editingFinished.connect(self.commit)
        line.addWidget(self.chip)
        line.addWidget(self.field, 1)

    def choose(self):
        color = QColorDialog.getColor(QColor(self.value), self, "选择颜色")
        if color.isValid():
            self.apply(color.name().upper())

    def commit(self):
        value = "#"+self.field.text().strip().removeprefix("#").upper()
        if len(value) == 7 and QColor.isValidColorName(value):
            self.apply(value)
        self.field.setText(self.value)

    def apply(self, value):
        if value != self.value:
            self.host.set_property(self.key, value)
            self.sync(value)

    def sync(self, value):
        if self.value != value:
            self.value = value
            self.field.setText(value)
            self.chip.setStyleSheet("QPushButton {border:3px solid #1b2230; border-radius:6px;"
                                    "border-top-right-radius:0; border-bottom-right-radius:0;"
                                    f"background:{value};}} QPushButton:hover {{border-color:#63738a;}}")


_PALETTES = (
    ("极光", "#30F3D1", "#7181FF"), ("冰河", "#ACF9FF", "#077CFF"),
    ("霓虹", "#963AFF", "#FF77C5"), ("珊瑚", "#FF6188", "#FFCA71"),
    ("晨曦", "#FFF9E2", "#EBAB6B"), ("银白", "#FFFFFF", "#9EADC9"),
)


def _colors(host, box):
    line = row(gap=4)
    box.addLayout(line)
    fields = [_Color(host, "color"), _Color(host, "color2")]
    line.addWidget(fields[0], 1)
    line.addWidget(_tool("swap", "交换两种颜色", lambda: host.set_colors(fields[1].value, fields[0].value), 24))
    line.addWidget(fields[1], 1)
    palettes = row(gap=6)
    box.addLayout(palettes)
    for title, a, b in _PALETTES:
        swatch = button("", lambda x=a, y=b: host.set_colors(x, y), tip=title, height=19)
        swatch.setMinimumWidth(10)
        swatch.setMaximumWidth(999)
        swatch.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        swatch.setStyleSheet("QPushButton { border:1px solid #30374a; border-radius:5px;"
                             f"background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {a},stop:1 {b});}}"
                             "QPushButton:hover { border:1px solid #fff; }")
        palettes.addWidget(swatch, 1)
    return fields


class _Frames(QWidget):
    """Compact per-layer timeline. Click a diamond to land on its exact pose."""
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.setFixedHeight(32)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("拖动定位，点击菱形跳转到该关键帧")

    def marks(self):
        item = self.host.element()
        if not item:
            return []
        return [(9+k.at*(self.width()-18), k.at*self.host.duration) for k in item.keys]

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
        self._seek(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._seek(event)


class _Levels(QWidget):
    """Small live meter showing actual song levels at the current playhead."""
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.setFixedHeight(112)
        self.setToolTip("当前时间的低频、中频、高频和整体响度")

    def paintEvent(self, event):
        aa = self.host.song.analysis
        i = min(len(aa.rms)-1, max(0, int(self.host.position*aa.fps)))
        spectrum = aa.spectrum[i]
        p = QPainter(self)
        p.setFont(font(11, 500))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#151d29"))
        p.drawRoundedRect(QRectF(self.rect()), 7, 7)
        node = self.host.element()
        for j, (driver, value) in enumerate((("bass", aa.bass[i]), ("mid", spectrum[12:36].mean()),
                                              ("high", spectrum[36:].mean()), ("energy", aa.rms[i]))):
            y = 8+j*24
            active = node and node.driver == driver
            p.setPen(QColor(ACCENT if active else TEXT))
            p.drawText(QRectF(12, y, 53, 23), Qt.AlignmentFlag.AlignVCenter, DRIVERS[driver])
            width = (self.width()-80) / 28
            for k in range(28):
                val = k < round(min(1., float(value))*28)
                tint = ACCENT if active else "#748db4"
                p.fillRect(QRectF(67+width*k, y+6, width-1.5, 11),
                           QColor(tint if val else "#2c3649"))
        p.end()


# Labels are specific to the active renderer. Omit parameters it doesn't read.
_APPEARANCE = {
    "background": ("", "明亮度", "柔化", "氛围光", "流速"),
    "image": ("", "画框宽", "圆角", "外发光", ""),
    "cover": ("", "画框宽", "圆角", "外发光", ""),
    "spectrum": ("数量", "粗细", "平滑", "发光", "波幅"),
    "wave": ("数量", "粗细", "平滑", "发光", "波幅"),
    "lens": ("", "厚度", "柔化", "发光", "形变"),
    "particles": ("数量", "大小", "柔化", "发光", "流速"),
    "light": ("", "光束宽", "扩散", "亮度", "流速"),
    "text": ("", "描边", "字距", "辉光", ""),
    "progress": ("数量", "粗细", "圆角", "发光", ""),
    "shape": ("数量", "粗细", "圆角", "发光", ""),
}
_PARAMETERS = ("count", "thickness", "smooth", "glow", "gain")
_TRANSFORM = {"x":"水平位置", "y":"垂直位置", "width":"宽度", "height":"高度",
              "scale":"缩放", "angle":"旋转", "opacity":"不透明度"}


def _hint(text):
    note = label(text, MUTED, 12)
    note.setWordWrap(True)
    return note


class LayerInspector(QFrame):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.controls = {}
        self.choices = {}
        self.kind = None
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        shell = layout(self)
        self.empty = QWidget()
        info = layout(self.empty, pad=22, gap=14)
        info.addStretch()
        head = label("空白模板", INK, 16, 600)
        head.setAlignment(Qt.AlignmentFlag.AlignCenter)
        info.addWidget(head)
        info.addWidget(_hint("在模板编辑中添加图层，选中图层可挑选预设、调整样式并连接音乐。"))
        self.start_edit = button("编辑模板", lambda: host.begin_template(), "pencil", kind="quiet")
        info.addWidget(self.start_edit)
        self.empty_actions = QWidget()
        empty_buttons = layout(self.empty_actions, gap=8)
        info.addWidget(self.empty_actions)
        empty_buttons.addWidget(button("添加频谱", lambda: host.add_element("spectrum"), "spectrum", kind="quiet"))
        empty_buttons.addWidget(button("添加背景", lambda: host.add_element("background"), "background", kind="quiet"))
        info.addStretch()
        shell.addWidget(self.empty, 1)
        self.content = QWidget()
        shell.addWidget(self.content, 1)
        box = layout(self.content)
        header = layout(pad=(15, 12, 15, 12), gap=10)
        box.addLayout(header)
        title = row(gap=6)
        self.name = label("", INK, 14, 600)
        self.name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.glyph = label("")
        self.glyph.setFixedSize(22, 22)
        title.addWidget(self.glyph)
        title.addWidget(self.name, 1)
        self.rename = _tool("pencil", "图层重命名  F2", lambda: host.layer_action("rename"), 26, MUTED)
        title.addWidget(self.rename)
        self.reset = _tool("reset", "重置这一个图层", lambda: host.layer_action("reset"), 26, MUTED)
        title.addWidget(self.reset)
        header.addLayout(title)
        actions = row(gap=7)
        self.presets = button("组件预设", host.open_library, "template", "浏览此组件的预设",
                              "quiet", ACCENT, 33, 16)
        self.presets.setStyleSheet("QPushButton#quiet {background:#19383c; border-color:#2d5657; color:#79f6de;} QPushButton#quiet:hover { background:#244c50; } QPushButton#quiet:disabled {background:#18262a; color:#5e7f81;}")
        actions.addWidget(self.presets, 1)
        self.save = button("存为预设", host.save_component, "save", "保存到我的组件预设",
                           "quiet", TEXT, 33, 15)
        actions.addWidget(self.save, 1)
        header.addLayout(actions)
        self.tabs = Segments({0: "外观", 1: "变换", 2: "音乐"}, self.select)
        header.addWidget(self.tabs)
        box.addWidget(rule())
        self.unlock = button("已锁定，点击解锁", lambda: host.layer_action("lock"), kind="quiet")
        box.addWidget(self.unlock)
        self.pages = QStackedWidget()
        box.addWidget(self.pages, 1)
        self._style()
        self._transform()
        self._music()
        self.select(0)

    def select(self, index):
        self.tabs.select(index)
        self.pages.setCurrentIndex(index)
        self.sync_values()

    def _page(self):
        area, page = scroll()
        area.setMinimumSize(0, 0)
        self.pages.addWidget(area)
        page.setSpacing(8)
        page.setContentsMargins(15, 10, 15, 16)
        return page

    def _choice(self, page, key, title, options):
        control = Choice(options, lambda value: self.host.set_property(key, value))
        control.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.choices[key] = control
        container = _Field(title, control)
        page.addWidget(container)
        return container

    def _slider(self, page, key, caption):
        item = _Number(self.host, key, caption)
        self.controls[key] = item
        page.addWidget(item)

    def _style(self):
        page = self._page()
        self.native_controls = QWidget()
        page.addWidget(self.native_controls)
        native = layout(self.native_controls, gap=9)
        self.native_title = label("", INK, 13, 600)
        native.addWidget(self.native_title)
        native.addWidget(_hint("保留模板的材质和动画。「变换」可调位置和尺寸，「音乐」可叠加运动。"))
        native.addWidget(button("调整场景参数", lambda: self.host.show_scene(), kind="quiet"))
        self.convert = button("切换为通用样式", lambda: self.host.layer_action("convert"), kind="quiet")
        native.addWidget(self.convert)
        self.convert_hint = _hint("切换或更换预设会改变这一层的外观，保留位置与关键帧。")
        native.addWidget(self.convert_hint)
        self.material = QWidget()
        page.addWidget(self.material)
        page.addStretch()
        page = layout(self.material, gap=8)
        self.style_field = self._choice(page, "style", "样式", {})
        self.text = QLineEdit()
        self.text.setMaxLength(2048)
        self.text.setPlaceholderText("输入文字")
        self.text.setAcceptDrops(False)
        self.text.setFixedHeight(33)
        self.text.textEdited.connect(lambda value: self.host.set_property("text", value, True))
        page.addWidget(self.text)
        self.info = button("编辑曲目信息", self.host.edit_info, "pencil", kind="quiet", size=15)
        page.addWidget(self.info)
        self.file = button("选择图片", self.host.choose_image, "import", kind="quiet", size=15)
        page.addWidget(self.file)
        self.file_name = label("", MUTED, 11)
        self.file_name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        page.addWidget(self.file_name)
        self.cover = button("更换曲目封面", self.host.change_cover, "cover", kind="quiet", size=15)
        page.addWidget(self.cover)
        self.font_field = self._choice(page, "font", "字体", FACES)
        self.align_field = self._choice(page, "align", "对齐", ALIGNS)
        self._choice(page, "blend", "混合模式", BLENDS)
        page.addSpacing(4)
        page.addWidget(rule())
        page.addWidget(label("图层配色", INK, 13, 600))
        self.colors = _colors(self.host, page)
        page.addSpacing(5)
        page.addWidget(rule())
        self.params_title = label("", INK, 13, 600)
        page.addWidget(self.params_title)
        for key in _PARAMETERS:
            self._slider(page, key, "")
        page.addStretch()

    def _transform(self):
        page = self._page()
        page.addWidget(label("位置与尺寸", INK, 13, 600))
        for key, title in _TRANSFORM.items():
            self._slider(page, key, title)
        page.addSpacing(5)
        page.addWidget(rule())
        head = row()
        page.addLayout(head)
        head.addWidget(label("关键帧", INK, 13, 600))
        self.at = label("", ACCENT, 11, family=MONO)
        head.addStretch()
        head.addWidget(self.at)
        self.frames = _Frames(self.host)
        page.addWidget(self.frames)
        strip = row(gap=4)
        page.addLayout(strip)
        self.frame_buttons = {}
        for key, text, glyph, tip in [
            ("prev", "", "prev", "上一个关键帧"), ("save", "添加", "key", "保存关键帧  Ctrl+K"),
            ("next", "", "next", "下一个关键帧"), ("delete", "", "delete", "删除当前关键帧"),
            ("clear", "", "reset", "清空此图层的关键帧"),
        ]:
            fn = lambda k=key: self.host.keyframe(k)
            if text:
                btn = button(text, fn, tip=tip, height=30, kind="quiet")
                btn.setIcon(_icon(glyph, ACCENT))
                btn.setIconSize(QSize(14, 14))
            else:
                btn = _tool(glyph, tip, fn, 27)
            self.frame_buttons[key] = btn
            strip.addWidget(btn, int(bool(text)))
        page.addWidget(_hint("在不同时间设置位置、尺寸或不透明度并保存关键帧。点击菱形可跳转。"))
        page.addStretch()

    def _music(self):
        page = self._page()
        page.addWidget(label("音频驱动", INK, 13, 600))
        self._choice(page, "driver", "信号来源", DRIVERS)
        self.target_field = self._choice(page, "target", "控制属性", TARGETS)
        self._slider(page, "amount", "影响强度")
        self.audio_hint = _hint("")
        page.addWidget(self.audio_hint)
        page.addSpacing(5)
        page.addWidget(rule())
        page.addWidget(button("鼓轨 · 镜头推进曲线", lambda: self.host.edit_camera(), kind="quiet"))
        page.addWidget(label("实时能量", INK, 13, 600))
        self.levels = _Levels(self.host)
        page.addWidget(self.levels)
        page.addStretch()

    def sync_values(self):
        if self.host.scene.composition is None:
            return
        item = self.host.element()
        if not item:
            return
        page = self.pages.currentIndex()
        if page == 2:
            self.levels.update()
        elif page == 1:
            pose = self.host.current_pose()
            for key in _TRANSFORM:
                self.controls[key].sync(pose)
            t, length = self.host.position, self.host.duration
            times = [k.at*length for k in item.keys]
            before = any(s < t-.5/60 for s in times)
            after = any(s > t+.5/60 for s in times)
            on_key = any(abs(s-t) <= .5/60 for s in times)
            self.frame_buttons["save"].setText("更新" if on_key else "添加")
            self.frame_buttons["delete"].setEnabled(on_key)
            self.frame_buttons["clear"].setEnabled(bool(times))
            self.frame_buttons["prev"].setEnabled(before)
            self.frame_buttons["next"].setEnabled(after)
            self.at.setText(f"{int(t//60):02}:{t%60:05.2f}   /   {len(times):02}")
            self.frames.update()

    def sync(self):
        item = self.host.element()
        editing = getattr(self.host, "editing", True)
        self.empty_actions.setVisible(editing)
        self.start_edit.setVisible(not editing)
        self.empty.setVisible(item is None)
        self.content.setVisible(item is not None)
        if not item:
            return
        kind = item.kind
        native = bool(item.native)
        self.rename.setVisible(editing)
        self.presets.setVisible(editing)
        self.save.setVisible(editing and not native)
        self.material.setVisible(not native)
        self.native_controls.setVisible(native)
        if native:
            self.native_title.setText(THEMES[self.host.scene.fx.theme] + "  ·  " + KINDS[kind])
            self.convert.setVisible(editing)
            self.convert_hint.setVisible(editing)
        self.style_field.setVisible(editing)
        self.name.setText(item.name)
        self.name.setToolTip(item.name)
        self.glyph.setPixmap(_icon(kind, _TINT[kind]).pixmap(QSize(20, 20)))
        self.pages.setEnabled(not item.locked)
        self.unlock.setVisible(item.locked)
        self.reset.setEnabled(not item.locked)
        self.presets.setEnabled(not item.locked)
        if kind != self.kind:
            self.kind = kind
            field = self.choices["style"]
            field.clear()
            for key, title in STYLES[kind].items():
                field.addItem(title, key)
            self.style_field.caption.setText("文字来源" if kind == "text" else "样式")
            self.font_field.setVisible(kind == "text")
            self.align_field.setVisible(kind == "text")
            self.cover.setVisible(kind == "cover")
            self.file.setVisible(kind in ("image", "background"))
            self.params_title.setText(KINDS[kind] + "参数")
            for key, caption in zip(_PARAMETERS, _APPEARANCE[kind]):
                self.controls[key].setVisible(bool(caption))
                self.controls[key].caption.setText(caption)
            self.pages.widget(0).verticalScrollBar().setValue(0)
        self.file_name.setVisible(bool(item.image) and kind in ("image","background"))
        self.file_name.setText(self.file_name.fontMetrics().elidedText(
            Path(item.image).name, Qt.TextElideMode.ElideMiddle, 210))
        self.file_name.setToolTip(item.image)
        self.info.setVisible(kind == "text" and item.style in ("title","artist","artist_title"))
        self.text.setVisible(kind == "text" and item.style == "custom")
        if self.text.text() != item.text:
            self.text.setText(item.text)
        self.target_field.setVisible(item.driver != "none")
        self.controls["amount"].setVisible(item.driver != "none")
        if item.driver == "none":
            hint = "选择信号来源，让图层随音乐变化。例如用低频控制缩放，或让高频点亮辉光。"
        elif item.driver == "drums" and not getattr(self.host, "drum_path", None):
            hint = "点击下方「鼓轨」导入已有鼓轨，或从原曲中分离鼓组。"
        else:
            hint = "正值随信号增强，负值反向变化。"
        self.audio_hint.setText(hint)
        for key, field in self.choices.items():
            field.select(getattr(item, key))
        for key in (*_PARAMETERS, "amount"):
            self.controls[key].sync(item)
        self.colors[0].sync(item.color)
        self.colors[1].sync(item.color2)
        self.sync_values()
