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
from .rhythm import AUDIO_SOURCES, BEAT_SOURCES
from .beat_grid import DIVISIONS
from .effects import COLOR_CONTROLS, SCENE_RANGES, Effects, ALIGNS, BACKGROUNDS, EDGE_STYLES, FONTS, LEVELS
from .scene_keys import locate, record, sample, sample_scene
from .studio_widgets import (
    ACCENT, INK, MONO, MUTED, TEXT, Choice, KeyTimeline, Segments,
    Trackbar, button, font, icon, label, layout, row, rule,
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
    def __init__(self, inspector, box, key):
        self.inspector = inspector
        self.host = inspector.host
        self.key = key
        name, lo, hi = SCENE_RANGES[key]
        self.timing = key in ("intro", "outro", "typewriter", "decay", "hold", "trail_time",
                              "drift_period", "shake_period", "grain_period", "shutter", "opener")
        self.unit = 1000 if hi <= .5 else 10 if hi > 10 else 100
        strip = row(gap=5)
        box.addLayout(strip)
        self.switchable = lo == 0 and key != "response" and key not in COLOR_CONTROLS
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
        self.text.textEdited.connect(lambda _: self.begin_typing())
        self.text.valueChanged.connect(lambda v: self.slider.setValue(round(v*self.unit/self.text.factor)))
        strip.addWidget(self.desc)
        strip.addWidget(self.slider, 1)
        strip.addWidget(self.text)
        self.diamond = button("", lambda: inspector.keyframe("toggle", key), "key",
                              height=23, size=14, color=MUTED)
        self.diamond.setAccessibleName(name + "关键帧")
        self.key_state = None
        strip.addWidget(self.diamond)
        self.slider.sliderPressed.connect(lambda: inspector.focus_key(key))
        self.slider.valueChanged.connect(self.edit)
        self.slider.reset.connect(self.reset)

    def begin_typing(self):
        self.inspector.focus_key(self.key)
        if self.key in self.host.scene.fx.scene_keys:
            self.host.pause()

    def mark(self, animated, current):
        if self.key_state == (animated, current):
            return
        self.key_state = animated, current
        self.diamond.setIcon(icon("keyed" if current else "key", ACCENT if animated else MUTED, 14))
        self.diamond.setToolTip("删除当前关键帧" if current else "在当前位置添加关键帧，之后调节自动记录")

    def edit(self, value):
        self.inspector.focus_key(self.key)
        self.host.set_value(self.key, value/self.unit, coalesce=True)
        self.display(value/self.unit)

    def toggle(self):
        value = self.previous if self.desc.isChecked() else 0.
        self.inspector.focus_key(self.key)
        self.host.set_value(self.key, value)

    def reset(self):
        self.inspector.focus_key(self.key)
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
        self.native_sections = []
        self.active_key = "brightness"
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
        self.build_response(page)
        self.group_controls(page, ["response"])
        self.group(page, "全局调色", COLOR_CONTROLS)
        tip = label("点菱形添加首帧，换个时间调节同一参数即可自动添加关键帧。", MUTED, 11)
        tip.setWordWrap(True)
        page.addWidget(tip)
        page.addWidget(button("调色与字体", lambda: host.open_color_editor("motion"), "sliders",
                              "独立调整封面、背景、全画面与字体  Ctrl+Shift+K", "quiet", height=32))
        native = self.native_section(page)
        self.group(native, "节拍冲击", ["impact", "dispersion", "director", "depth"])
        self.section(native, "频谱样式")
        self.choice(native, "mode", MODES, segments=True)
        self.choice(native, "palette", PALETTES, "色彩方案")
        self.group(native, "片头", ["opener"])
        page.addStretch()
        page = self.page()
        self.backdrop = QWidget()
        page.addWidget(self.backdrop)
        source = layout(self.backdrop, gap=7)
        self.section(source, "背景来源")
        self.choice(source, "background", BACKGROUNDS)
        source.addWidget(button("导入图片或视频", host.change_background, "background", kind="quiet", height=31))
        self.reframe = button("重新裁剪", lambda: host.change_background(reframe=True), kind="quiet", height=31)
        source.addWidget(self.reframe)
        source.addWidget(button("背景调色", lambda: host.open_color_editor("background"), "sliders",
                                kind="quiet", height=31))
        self.source = label("", MUTED, 12)
        source.addWidget(self.source)
        self.free_hint = label("请在背景图层的「外观」中导入图片或视频。", MUTED, 12)
        self.free_hint.setWordWrap(True)
        page.addWidget(self.free_hint)
        self.group(page, "氛围光", ["lights", "drift", "vignette", "grid", "particles", "drift_period"])
        self.group(page, "质感", ["bloom", "hue", "flash", "grain", "grain_period"])
        page.addStretch()
        page = self.page()
        self.group(page, "镜头运动", ["push", "blur", "shutter", "decay"])
        page.addWidget(button("编辑当前节拍响应", host.edit_camera, kind="quiet", height=31))
        self.group(page, "镜头抖动", ["shake", "shake_period"])
        native = self.native_section(page)
        self.group(native, "音乐响应", ["cover_motion", "bass_scale", "peaks", "trails",
                                       "hold", "trail_time"])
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
        line = row(gap=6)
        line.addWidget(button("更换封面", host.change_cover, "cover", kind="quiet", height=31), 1)
        line.addWidget(button("重新裁切", lambda: host.change_cover(reframe=True), kind="quiet", height=31), 1)
        page.addLayout(line)
        page.addWidget(button("封面调色", host.open_color_editor, "sliders", kind="quiet", height=31))
        self.section(page, "排版")
        page.addWidget(button("选择本地字体", lambda: host.open_color_editor("font"), "title",
                              kind="quiet", height=31))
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
        self.build_keys(box)
        self.select(0)

    def build_response(self, page):
        host = self.host
        page.addWidget(rule())
        header = row()
        header.addWidget(label("节拍判定", INK, 13, 600))
        header.addStretch()
        self.mode_diamond = button("", lambda: self.keyframe("toggle", "beat_source"),
                                   "key", height=23, size=14, color=MUTED)
        self.mode_diamond.setAccessibleName("节拍判定关键帧")
        header.addWidget(self.mode_diamond)
        page.addLayout(header)
        self.choices["beat_source"] = Segments(BEAT_SOURCES, self.change_source)
        page.addWidget(self.choices["beat_source"])
        self.sync_row, self.audio_row = QWidget(), QWidget()
        page.addWidget(self.sync_row)
        page.addWidget(self.audio_row)
        sync = layout(self.sync_row, gap=6)
        self.choice(sync, "sync_division", {**{d: d for d in DIVISIONS}, "bar": "每小节"}, "同步时值")
        sync.addWidget(button("设置 BPM 与拍号", host.edit_tempo, kind="quiet", height=28))
        audio = layout(self.audio_row, gap=6)
        self.choice(audio, "audio_source", AUDIO_SOURCES, "响度来源")
        audio.addWidget(button("导入已有鼓轨", host.import_drum_file, kind="quiet", height=28))
        self.mode_hint = label("", MUTED, 11)
        self.mode_hint.setWordWrap(True)
        page.addWidget(self.mode_hint)
        self.edit_midi = button("导入或编辑 MIDI", host.edit_trigger, kind="quiet", height=30)
        page.addWidget(self.edit_midi)
        self.edit_response = button("编辑节拍包络", host.edit_camera, kind="quiet", height=30)
        page.addWidget(self.edit_response)

    def change_source(self, value):
        self.focus_key("beat_source")
        self.host.set_value("beat_source", value)

    def show_response(self, fx):
        host = self.host
        mode = fx.beat_source
        points = fx.scene_keys.get("beat_source", [])
        current = locate(points, host.position, host.duration)[1]
        self.mode_diamond.setIcon(icon("keyed" if current else "key", ACCENT if points else MUTED, 14))
        self.mode_diamond.setToolTip("删除当前关键帧" if current else "添加首帧后，在其他时间切换模式即可自动记录")
        self.choices["beat_source"].select(mode)
        self.sync_row.setVisible(mode == "sync")
        self.audio_row.setVisible(mode == "audio")
        self.edit_midi.setVisible(mode == "trigger")
        self.edit_response.setText("编辑响度响应曲线" if mode == "audio" else "编辑节拍包络")
        self.edit_response.setToolTip(self.edit_response.text())
        if mode == "auto":
            hint = "双击波形添加起音标记，右键点击标记删除。"
        elif mode == "audio":
            source = "原曲" if fx.audio_source == "mix" else ("鼓轨" if host.drum_path else "原曲（未导入鼓轨）")
            hint = f"当前使用{source}，连续映射响度。"
        elif mode == "trigger":
            hint = f"{len(fx.midi_events or fx.midi_notes)} 个音符 · 力度控制响应幅度"
        elif host.song.analysis.bpm:
            hint = "跟随歌曲速度，变速段从段首重新起拍。"
        else:
            hint = "未检测到稳定速度，请手动设置 BPM。"
        self.mode_hint.setText(hint)

    def native_section(self, page):
        widget = QWidget()
        page.addWidget(widget)
        self.native_sections.append(widget)
        return layout(widget, gap=7)

    def page(self):
        area, box = scroll()
        self.pages.addWidget(area)
        return box

    def select(self, index):
        self.tabs.select(index)
        self.pages.setCurrentIndex(index)
        self.sync_keys()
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
            self.controls[key] = Control(self, page, key)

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

    def build_keys(self, box):
        box.addWidget(rule())
        controls = layout(pad=(15, 8, 15, 10), gap=6)
        box.addLayout(controls)
        head = row(gap=6)
        controls.addLayout(head)
        head.addWidget(label("关键帧", INK, 12, 600))
        self.key_choice = Choice({}, self.focus_key)
        self.key_choice.setFixedHeight(27)
        self.key_choice.setToolTip("选择本页要查看的参数。添加第一帧后，在其他时间调节会自动记录。")
        head.addWidget(self.key_choice, 1)
        self.at = label("", ACCENT, 11, family=MONO)
        head.addWidget(self.at)
        self.frames = KeyTimeline(self.host, lambda: (at for at, _ in self.points))
        controls.addWidget(self.frames)
        actions = row(gap=3)
        controls.addLayout(actions)
        self.frame_buttons = {}
        for action, text, glyph, tip in [
            ("prev", "", "prev", "上一个关键帧"),
            ("save", "添加", "key", "保存当前参数的关键帧  Ctrl+K"),
            ("next", "", "next", "下一个关键帧"),
            ("delete", "删除", "", "删除当前关键帧"),
            ("clear", "清空", "", "清空此参数的关键帧，保留当前值"),
        ]:
            btn = button(text, lambda a=action: self.keyframe(a), glyph, tip,
                         height=28, size=14, kind="quiet" if action == "save" else "")
            actions.addWidget(btn, int(action == "save"))
            self.frame_buttons[action] = btn

    @property
    def points(self):
        return self.host.scene.fx.scene_keys.get(self.active_key, [])

    def focus_key(self, key):
        if self.key_choice.findData(key) >= 0:
            self.active_key = key
            self.key_choice.select(key)
            self.sync_timeline()

    def keyframe(self, action, key=None):
        host = self.host
        if host.busy:
            return
        if action == "toggle":
            # Committing a pending number below can itself insert a key.
            points = host.scene.fx.scene_keys.get(key, [])
            action = "delete" if locate(points, host.position, host.duration)[1] else "save"
        focus = host.focusWidget()
        if isinstance(focus, Readout) and self.isAncestorOf(focus):
            focus.clearFocus()  # Commit an entered value before saving or seeking.
        if key is not None:
            self.focus_key(key)
        host.pause()
        key, points = self.active_key, self.points
        t, length = host.position, host.duration
        i, current = locate(points, t, length)
        if action in ("prev", "next"):
            j = i - 1 if action == "prev" else i + int(current)
            if 0 <= j < len(points):
                host.jump(points[j][0] * length)
            return
        if (action == "save" and current or action == "delete" and not current
                or action == "clear" and not points):
            return
        host.remember()
        target = host.scene if key == "response" else host.scene.fx
        value = sample(points, t / length) if points else getattr(target, key)
        if action == "save":
            record(host.scene, key, value, t, length)
        elif action == "clear" or len(points) == 1:
            del host.scene.fx.scene_keys[key]
            setattr(target, key, value)
        else:
            points.pop(i)
        self.sync_keys()
        host.redraw()

    def sync_keys(self):
        page = self.pages.currentWidget()
        visible = [k for k, c in self.controls.items()
                   if page.isAncestorOf(c.slider) and c.slider.isVisibleTo(page)]
        tracks = self.host.scene.fx.scene_keys
        if self.pages.currentIndex() == 0:
            visible.append("beat_source")
        self.key_choice.clear()
        for key in visible:
            self.key_choice.addItem("节拍判定" if key == "beat_source" else SCENE_RANGES[key][0], key)
        if self.active_key not in visible:
            self.active_key = next((k for k in visible if k in tracks), visible[0])
        self.key_choice.select(self.active_key)
        self.sync_values(full=True)

    def sync_timeline(self):
        t, length = self.host.position, self.host.duration
        points = self.points
        i, current = locate(points, t, length)
        self.at.setText(f"{int(t//60):02}:{t%60:05.2f} · {len(points)}")
        self.frame_buttons["prev"].setEnabled(i > 0)
        self.frame_buttons["next"].setEnabled(i + int(current) < len(points))
        self.frame_buttons["delete"].setEnabled(current)
        self.frame_buttons["clear"].setEnabled(bool(points))
        self.frame_buttons["save"].setEnabled(not current)
        self.frames.update()

    def sync_values(self, full=False):
        host = self.host
        tracks = host.scene.fx.scene_keys
        scene = sample_scene(host.scene, host.position / host.duration)
        self.show_response(scene.fx)
        for key in (self.controls if full else tracks):
            if key == "beat_source":
                continue
            control = self.controls[key]
            if not (control.text.hasFocus() and control.text.isModified()):
                control.display(scene.response if key == "response" else getattr(scene.fx, key))
            points = tracks.get(key, [])
            control.mark(bool(points), locate(points, host.position, host.duration)[1])
        self.sync_timeline()

    def sync(self):
        scene = self.host.scene
        native = any(item.native for item in scene.composition or ())
        for widget in self.native_sections:
            widget.setVisible(native)
        for page in (1, 3):
            self.tabs.buttons[page].setVisible(native)
        if not native and self.pages.currentIndex() in (1, 3):
            self.select(0)
        backdrop = scene.composition is None or any(item.native == "background" for item in scene.composition)
        self.backdrop.setVisible(backdrop)
        self.free_hint.setVisible(not backdrop)
        path = scene.fx.image if scene.fx.background in ("image", "video") else ""
        self.reframe.setVisible(bool(path))
        self.source.setVisible(bool(path))
        self.source.setToolTip(path)
        self.source.setText(self.source.fontMetrics().elidedText(Path(path).name, Qt.TextElideMode.ElideMiddle, 205))
        for key, field in self.choices.items():
            field.select(getattr(scene if key in ("mode", "palette") else scene.fx, key))
        self.sync_keys()
        for key in ("title", "artist"):
            widget = getattr(self, key)
            value = getattr(self.host.song.track, key)
            if widget.text() != value:
                widget.setText(value)
