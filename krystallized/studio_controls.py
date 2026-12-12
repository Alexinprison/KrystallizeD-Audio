"""Studio inspector. Parameters and ranges come from the same schema as the CLI."""
from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QLineEdit, QScrollArea,
    QStackedWidget, QWidget,
)

from .layout import MODES, PALETTES
from .effects import RANGES, Effects, ALIGNS, BACKGROUNDS, EDGE_STYLES, FONTS, LEVELS
from .studio_widgets import (
    INK, MONO, MUTED, TEXT, Choice, Segments,
    Trackbar, button, font, label, layout, row, rule,
)


def scroll():
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    child = QWidget()
    area.setWidget(child)
    return area, layout(child, pad=(16, 2, 16, 12), gap=7)


class Readout(QLineEdit):
    """Use the entire field for text. Qt 6.11 clips buttonless spin boxes on Windows."""
    valueChanged = Signal(float)

    def __init__(self, lo, hi, unit, timing):
        super().__init__()
        self.factor = (1000 if unit == 1000 else 1) if timing else 100
        self.low, self.high = lo*self.factor, hi*self.factor
        self.step = self.factor/unit
        self.suffix = ("ms" if unit == 1000 else "s") if timing else "%"
        self.number = self.low
        self.select_on_click = False
        self.setFont(font(11, name=MONO))
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedSize(51, 23)
        self.setAcceptDrops(False)
        self.setMaxLength(14)
        self.setToolTip(f"点击输入数值，↑ ↓ 微调（{self.low:g}–{self.high:g}{self.suffix}）")
        self.setStyleSheet("""
            QLineEdit { background:#1c2432; border:1px solid transparent;
                        border-radius:4px; color:#c6d3e3; padding:0px; }
            QLineEdit:focus { border-color:#65f2d6; }
            QLineEdit:hover { background:#253145; }
        """)
        self.editingFinished.connect(self.commit)

    def setValue(self, value):
        self.number = value
        self.setText(f"{round(value/self.step)*self.step:g}{self.suffix}")

    def commit(self, delta=0):
        try:
            value = float(self.text().strip().removesuffix(self.suffix).replace(",", "."))
        except ValueError:
            value = self.number
        if not math.isfinite(value):
            value = self.number
        value = max(self.low, min(self.high, value + delta))
        value = round(value/self.step)*self.step
        self.setValue(value)
        self.valueChanged.emit(value)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.select_on_click = event.reason() == Qt.FocusReason.MouseFocusReason
        self.selectAll()

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        if self.select_on_click:
            self.selectAll()
            self.select_on_click = False

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.commit(self.step if event.key() == Qt.Key.Key_Up else -self.step)
            self.selectAll()
        else:
            super().keyPressEvent(event)

    def wheelEvent(self, event):
        event.ignore()


class Control:
    def __init__(self, studio, box, key):
        self.host = studio
        self.key = key
        attrs = {"response": ("节拍响应", 0., 2.)}
        name, lo, hi = (attrs | RANGES)[key]
        self.timing = key in ("intro", "outro", "typewriter", "decay", "hold", "trail_time",
                              "drift_period", "shake_period", "grain_period", "shutter", "opener")
        self.unit = 1000 if hi <= .5 else 10 if hi > 10 else 100
        strip = row(gap=8)
        box.addLayout(strip)
        self.switchable = lo == 0 and key in RANGES
        self.previous = getattr(Effects(), key, 0.) or (.75 if self.timing else .3)
        if self.switchable:
            self.desc = button(name, self.toggle, tip="关闭或恢复此效果", height=23)
            self.desc.setCheckable(True)
            self.desc.setStyleSheet("""
                QPushButton { text-align:left; padding:0px; border:0px; font-size:12px;
                              background:transparent; color:#727f97; }
                QPushButton:checked { color:#c3cbdb; }
                QPushButton:hover { color:#65f2d6; }
            """)
        else:
            self.desc = label(name, TEXT, 12)
        self.desc.setFixedWidth(68)
        self.slider = Trackbar(round(hi*self.unit))
        self.slider.setMinimum(round(lo*self.unit))
        self.slider.setToolTip("拖动调节，双击恢复默认值")
        self.text = Readout(lo, hi, self.unit, self.timing)
        self.text.valueChanged.connect(lambda v: self.slider.setValue(round(v*self.unit/self.text.factor)))
        strip.addWidget(self.desc)
        strip.addWidget(self.slider, 1)
        strip.addWidget(self.text)
        self.slider.valueChanged.connect(self.edit)
        self.slider.reset.connect(self.reset)

    def edit(self, value):
        self.host.set_value(self.key, value/self.unit, coalesce=True)
        self.display(value/self.unit)

    def toggle(self):
        value = self.previous if self.desc.isChecked() else 0.
        self.host.set_value(self.key, value)

    def reset(self):
        self.host.reset_controls([self.key])

    def display(self, value):
        self.slider.blockSignals(True)
        self.slider.setValue(round(value*self.unit))
        self.slider.blockSignals(False)
        self.text.blockSignals(True)
        self.text.setValue(value*self.text.factor)
        self.text.blockSignals(False)
        if self.switchable:
            self.desc.setChecked(value > 0)
            if value > 0:
                self.previous = value


class SceneInspector(QFrame):
    def __init__(self, host):
        super().__init__()
        self.host = host
        self.controls, self.choices = {}, {}
        box = layout(self)
        self.tabs = Segments({0: "风格", 1: "画面", 2: "动效", 3: "文字"}, self.select)
        wrap = row(pad=(14, 12, 14, 5))
        wrap.addWidget(self.tabs)
        box.addLayout(wrap)
        self.pages = QStackedWidget()
        box.addWidget(self.pages, 1)
        page = self.page()
        self.section(page, "整体强度")
        self.choice(page, "intensity", LEVELS, segments=True)
        self.group(page, "节拍冲击", ["response", "impact", "dispersion", "director", "depth"])
        self.section(page, "频谱样式")
        self.choice(page, "mode", MODES, segments=True)
        self.choice(page, "palette", PALETTES, "色彩方案")
        self.group(page, "片头", ["opener"])
        page.addStretch()
        page = self.page()
        self.section(page, "背景来源")
        self.choice(page, "background", BACKGROUNDS)
        page.addWidget(button("导入背景图片", host.change_background, "background", kind="quiet", height=31))
        self.source = label("", MUTED, 12)
        page.addWidget(self.source)
        self.group(page, "氛围光", ["lights", "drift", "vignette", "grid", "particles", "drift_period"])
        self.group(page, "质感", ["bloom", "hue", "flash", "grain", "grain_period"])
        page.addStretch()
        page = self.page()
        self.group(page, "镜头运动", ["shake", "push", "blur", "shake_period", "shutter"])
        page.addWidget(button("鼓轨 · 镜头推进曲线", host.edit_camera, kind="quiet", height=31))
        self.group(page, "音乐响应", ["cover_motion", "bass_scale", "peaks", "trails",
                                     "decay", "hold", "trail_time"])
        page.addStretch()
        page = self.page()
        self.section(page, "曲目信息")
        self.title, self.artist = QLineEdit(), QLineEdit()
        for key, widget, name in (("title", self.title, "曲名"), ("artist", self.artist, "艺术家")):
            widget.setFixedHeight(32)
            widget.setAcceptDrops(False)
            widget.setPlaceholderText(name)
            widget.textEdited.connect(lambda value, k=key: host.set_text(k, value))
            page.addWidget(widget)
        page.addWidget(button("更换封面", host.change_cover, "cover", kind="quiet", height=31))
        self.section(page, "排版")
        self.choice(page, "font", FONTS, "标题字体")
        self.choice(page, "align", ALIGNS, "文字对齐")
        self.choice(page, "edge_style", EDGE_STYLES, "边缘样式")
        self.group(page, "字形与间距", ["text_edge", "text_gradient", "text_glow", "tracking"])
        self.group(page, "文字动画", ["text_rise", "text_scale", "intro", "outro", "typewriter"])
        line = row(gap=8)
        page.addLayout(line)
        for outro, text in enumerate(("从头播放", "预览片尾")):
            line.addWidget(button(text, lambda flag=outro: host.transition(flag), kind="quiet", height=32), 1)
        page.addStretch()
        self.select(0)

    def page(self):
        area, box = scroll()
        self.pages.addWidget(area)
        return box

    def select(self, index):
        self.tabs.select(index)
        self.pages.setCurrentIndex(index)
        if hasattr(self.host, "canvas"):
            self.host.canvas.update()

    def section(self, page, title, keys=()):
        if page.count():
            page.addSpacing(4)
            page.addWidget(rule())
        line = row()
        line.setContentsMargins(0, 4, 0, 0)
        head = label(title, INK, 13, 600)
        head.setMinimumHeight(24)
        line.addWidget(head)
        line.addStretch()
        if keys:
            line.addWidget(button("", lambda: self.host.reset_controls(keys), "reset", "重置本组", height=24,
                                  size=15, color=MUTED))
        page.addLayout(line)
        return head

    def group_controls(self, page, keys):
        for key in keys:
            self.controls[key] = Control(self.host, page, key)

    def group(self, page, title, keys):
        self.section(page, title, keys)
        self.group_controls(page, keys)

    def choice(self, page, key, values, text="", segments=False):
        field = (Segments if segments else Choice)(values, lambda v: self.host.set_value(key, v))
        if text:
            line = row(gap=8)
            line.addWidget(label(text, TEXT, 12))
            line.addWidget(field, 1)
            page.addLayout(line)
        else:
            page.addWidget(field)
        self.choices[key] = field

    def sync(self):
        scene = self.host.scene
        path = scene.fx.image if scene.fx.background == "image" else ""
        self.source.setVisible(bool(path))
        self.source.setToolTip(path)
        self.source.setText(self.source.fontMetrics().elidedText(Path(path).name, Qt.TextElideMode.ElideMiddle, 205))
        for key, field in self.choices.items():
            field.select(getattr(scene if key in ("mode", "palette") else scene.fx, key))
        for key, control in self.controls.items():
            control.display(scene.response if key == "response" else getattr(scene.fx, key))
        for key in ("title", "artist"):
            widget = getattr(self, key)
            value = getattr(self.host.song.track, key)
            if widget.text() != value:
                widget.setText(value)
