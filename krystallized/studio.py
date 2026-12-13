"""Qt desktop studio with a bounded asynchronous preview and undoable edits."""
from __future__ import annotations

import copy
import os
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

from PIL import ImageOps
from PySide6.QtCore import Qt, QRectF, QSize, QTimer, Signal, Slot, QUrl
from PySide6.QtGui import (
    QColor, QDesktopServices, QIcon, QKeySequence, QPainter, QPen, QPixmap, QShortcut,
)
from PySide6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QProgressBar, QSizePolicy, QStackedWidget, QWidget,
)

from .free_editor import LayerCanvas,LayerCommands
from .free_widgets import LayerStack,LayerInspector
from .sound_editor import SoundCommands
from .background import MEDIA, VIDEO_EXTENSIONS, protect_media, set_media
from .color_grade import grade_image, key as grade_key
from .cover_crop import crop_cover
from .crop_dialog import pick_background
from .catalog import make
from .compositor import read_picture
from .artwork import theme_art
from .templates import TemplateCommands
from .tempo_button import TempoButton
from .media import AUDIO_EXTENSIONS
from .playback import Player
from .project import AUDIO_MODES, Project, clip_duration, load_cover
from .render import Renderer
from .scene_keys import record, sample_scene
from .studio_controls import SceneInspector
from .studio_widgets import (
    ACCENT, ASSETS, BG, DECK, FACE, INK, MONO, MUTED, TEXT,
    Choice, Segments, Timeline, button, draw_symbol, font, icon, label, layout, panel,
    pil_image, row, rule, setup,
)

PROFILES_UI = {"draft": "草稿   ·   720p  30 fps", "final": "正式   ·   1080p  60 fps"}
COMPOSITIONS = {False: "当前布局", True: "三景自动混剪"}
PICTURES = "图片 (*.png *.jpg *.jpeg *.webp *.bmp)"


def timecode(t):
    minutes, seconds = divmod(int(t*100), 6000)
    return f"{minutes:02}:{seconds//100:02}.{seconds%100:02}"


def save_as(parent, title, stem, extension, file_filter):
    name, _ = QFileDialog.getSaveFileName(parent, title, stem+extension, file_filter)
    if not name:
        return None
    path = Path(name)
    if not path.suffix:
        path = path.with_suffix(extension)
        # Qt may leave off the suffix on Linux, so its overwrite check
        # would apply to a different filename.
        if path.exists() and QMessageBox.question(parent, title, f"覆盖已有文件 {path.name}？") != QMessageBox.StandardButton.Yes:
            return None
    if path.suffix.lower() != extension:
        QMessageBox.warning(parent, title, f"请使用 {extension} 文件名。")
        return None
    return path


class Canvas(LayerCanvas,QWidget):
    def __init__(self, studio):
        super().__init__()
        self.studio = studio
        self.image = self.drag = self.dropping = None
        self.setMouseTracking(True)
        self.setMinimumSize(144, 81)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def viewport(self):
        unit = min(self.width()/16, self.height()/9)
        w, h = unit*16, unit*9
        return QRectF((self.width()-w)*.5, (self.height()-h)*.5, w, h)

    def resizeEvent(self, event):
        self.studio.redraw()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        v, s = self.viewport(), self.studio
        if self.image is None:
            p.setPen(QColor(MUTED))
            p.drawText(v, Qt.AlignmentFlag.AlignCenter, "正在准备预览…")
        else:
            p.drawImage(v, self.image)
        if self.dropping:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.fillRect(v, QColor(7, 15, 25, 218))
            p.setPen(QPen(QColor(ACCENT), 1.2, Qt.PenStyle.DashLine))
            p.drawRoundedRect(v.adjusted(12, 12, -12, -12), 10, 10)
            cx, cy = v.center().x(), v.center().y()
            draw_symbol(p, "import", cx-17, cy-49, 34, ACCENT)
            p.setPen(QColor(INK))
            p.setFont(font(17, 600))
            text = "松开以加载模板" if self.dropping.suffix.lower() == ".json" else "松开以导入音频"
            if self.dropping.suffix.lower() == ".zip":
                text = "松开以检查模板包"
            elif self.dropping.suffix.lower() in VIDEO_EXTENSIONS:
                text = "松开以添加视频背景"
            elif self.dropping.suffix.lower() not in (*AUDIO_EXTENSIONS,".json"):
                text="松开以添加图片图层"
            p.drawText(v.translated(0, 6), Qt.AlignmentFlag.AlignCenter, text)
            p.setFont(font(12))
            p.setPen(QColor(TEXT))
            name = p.fontMetrics().elidedText(self.dropping.name, Qt.TextElideMode.ElideMiddle, int(v.width()-52))
            p.drawText(v.translated(0, 34), Qt.AlignmentFlag.AlignCenter, name)
        elif s.handles and not s.playing:
            self.draw_selection(p,v)
        p.end()

    def mousePressEvent(self, event):
        s = self.studio
        self.setFocus()
        s.pause()
        v = self.viewport()
        if event.button() != Qt.MouseButton.LeftButton or not v.contains(event.position()):
            s.handles = False
            self.update()
            return
        point = event.position()-v.topLeft()
        self.press_free(event,point)

    def mouseMoveEvent(self, event):
        self.move_free(event)

    def mouseReleaseEvent(self, event):
        self.drag = None

    def wheelEvent(self, event):
        s = self.studio
        pose=s.current_pose()
        if pose and not pose.locked:
            s.handles=True
            s.set_property("scale",max(.1,min(3.,pose.scale*1.07**(event.angleDelta().y()/120))),True)

    def mouseDoubleClickEvent(self, event):
        self.drag = None
        s = self.studio
        e = s.element()
        if not e or e.locked:
            return
        if e.kind == "cover":
            s.change_cover()
        elif e.kind == "image":
            s.choose_image()
        elif e.kind == "background":
            s.choose_image(reframe=e.style in MEDIA and bool(e.image))
        elif e.kind == "text" and e.style in ("artist","title","artist_title"):
            s.edit_info()
        elif e.kind == "text" and e.style == "custom":
            s.inspector.select(0)
            s.inspector.text.setFocus()
            s.inspector.text.selectAll()
        elif s.editing:
            s.open_library()
        else:
            s.inspector.select(1)


class ExportDialog(QDialog):
    def __init__(self, host):
        super().__init__(host)
        self.setWindowTitle("导出视频")
        self.setMinimumWidth(436)
        box = layout(self, pad=24, gap=11)
        box.addWidget(label("导出 MP4", INK, 19, 700))
        box.addWidget(label(f"H.264   /   YUV 4:2:0   /   16:9   /   {timecode(host.duration)}", MUTED, 12, family=MONO))
        box.addSpacing(6)
        self.composition = Choice(COMPOSITIONS, lambda _: None)
        self.composition.select(host.medley)
        self.profile = Choice(PROFILES_UI, lambda _: None)
        self.profile.select(host.profile)
        self.audio = Choice(AUDIO_MODES, lambda _: None)
        self.audio.select(host.audio_mode)
        self.seconds = QLineEdit(host.seconds)
        self.seconds.setFixedHeight(33)
        self.seconds.setPlaceholderText("留空导出完整音频")
        for text, field in (("画面", self.composition), ("画质", self.profile),
                            ("音轨", self.audio), ("截取前几秒", self.seconds)):
            strip = row(gap=15)
            box.addLayout(strip)
            caption = label(text, TEXT)
            caption.setFixedWidth(84)
            strip.addWidget(caption)
            strip.addWidget(field, 1)
        self.note = label("", MUTED, 12)
        self.note.setMinimumHeight(38)
        self.note.setWordWrap(True)
        box.addWidget(self.note)
        self.composition.currentIndexChanged.connect(self.explain)
        self.seconds.textEdited.connect(self.explain)
        self.explain()
        box.addSpacing(10)
        strip = row(gap=10)
        box.addLayout(strip)
        strip.addWidget(button("保存当前帧 PNG", lambda: self.done(2), "background",
                               "当前画布 1920×1080  Ctrl+Shift+P", size=15))
        strip.addStretch()
        strip.addWidget(button("取消", self.reject, kind="quiet"))
        strip.addWidget(button("选择保存位置", self.accept, "export", kind="primary", color=BG))

    def explain(self):
        self.note.setStyleSheet("color:"+MUTED)
        if self.composition.currentData():
            self.note.setText("混剪使用内置三套布局，跟随节拍切换，保留曲名、艺术家和封面。")
        else:
            self.note.setText("保留当前布局及特效设置。上传平台或播放器不支持无损音轨时可选 AAC 兼容。")

    def accept(self):
        try:
            val = self.seconds.text().strip()
            clip_duration(float(val) if val else None, self.parent().duration)
        except ValueError:
            self.note.setText("请填写大于 0 的秒数，或留空导出完整音频。")
            self.note.setStyleSheet("color:#ffac9f")
            return
        super().accept()


class Studio(TemplateCommands,LayerCommands,SoundCommands,QMainWindow):
    preview_ready = Signal(object, object)
    progress_changed = Signal(int)
    completed = Signal(object)

    def __init__(self, demo: Path | None = None, creative=True):
        super().__init__()
        setup(QApplication.instance())
        self.setWindowTitle("KrystallizeD Audio")
        self.setAcceptDrops(True)
        self.setMinimumSize(760, 480)
        screen = self.screen().availableGeometry()
        self.resize(min(1520, max(760, screen.width()-48)), min(930, max(480, screen.height()-76)))
        self.song = Project.open(demo) if demo is not None else None
        self.setup_template("mix" if creative else "prism")
        self.audio_reset()
        self.position = min(self.duration*.5, 6.05)
        self.playing, self.cued, self.handles = False, True, False
        self.profile, self.audio_mode, self.seconds, self.medley = "draft", "auto", "", False
        self.past, self.future, self.merge = [], [], (None, 0)
        self.busy = self.closing = self.expanded = self.autoplay = False
        self.previewing = self.pending = self.render_failed = False
        self._render_key = None
        self.player = Player()
        self.stop = threading.Event()
        self._view = None
        self.preview_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="monitor")
        self.preview_ready.connect(self._show_image)
        self.progress_changed.connect(self._progress)
        self.completed.connect(self._finish)
        self.play_timer = QTimer(self)
        self.play_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.play_timer.timeout.connect(self._tick)
        self.refresh = QTimer(self)
        self.refresh.setSingleShot(True)
        self.refresh.timeout.connect(self._render)
        self.build()
        self.bind()
        self.timeline.load(self.song.analysis, reset=True)
        self.sync()

    @property
    def duration(self):
        return self.song.analysis.duration

    def build(self):
        shell = panel(BG)
        self.pages = QStackedWidget()
        self.pages.addWidget(shell)
        self.setCentralWidget(self.pages)
        outer = layout(shell)
        self.header = panel()
        top = row(self.header, (19, 0, 20, 0), 8)
        self.header.setFixedHeight(64)
        outer.addWidget(self.header)
        outer.addWidget(rule())
        mark = QLabel()
        logo = QPixmap(str(ASSETS/"logo.png")).scaled(102, 102, Qt.AspectRatioMode.KeepAspectRatio,
                                                      Qt.TransformationMode.SmoothTransformation)
        logo.setDevicePixelRatio(3)
        mark.setPixmap(logo)
        top.addWidget(mark)
        top.addWidget(label("KrystallizeD", INK, 21, 700, FACE, -.6))
        self.suffix = label("AUDIO", ACCENT, 10, 600, MONO, 1.7)
        top.addWidget(self.suffix)
        top.addSpacing(11)
        divider = rule(True)
        divider.setFixedHeight(24)
        top.addWidget(divider)
        top.addSpacing(9)
        self.open_button = button("导入音频", self.open_dialog, "import", "导入音频  Ctrl+O", "quiet")
        top.addWidget(self.open_button)
        self.library_button = button("模板库", self.template_menu, "template", "浏览模板、导入和分享 ZIP  Ctrl+Shift+T")
        top.addWidget(self.library_button)
        top.addWidget(button("保存模板", self.save_template, "save", "保存模板  Ctrl+S"))
        top.addStretch()
        self.back = button("", self.undo, "undo", "撤销  Ctrl+Z")
        self.forward = button("", self.redo, "redo", "重做  Ctrl+Y")
        self.keys = button("", self.shortcuts, "keyboard", "键盘快捷键")
        for b in (self.back, self.forward, self.keys):
            top.addWidget(b)
        top.addSpacing(6)
        self.export_button = button("导出视频", self.export_dialog, "export", "导出 MP4  Ctrl+E",
                                    "primary", "#092420", 36)
        top.addWidget(self.export_button)

        stage = row()
        outer.addLayout(stage, 1)
        self.left = panel()
        self.left.setFixedWidth(200)
        stage.addWidget(self.left)
        self.left_line = rule(True)
        stage.addWidget(self.left_line)
        self.layer_stack = LayerStack(self)
        layout(self.left).addWidget(self.layer_stack)

        monitor = layout(pad=(18, 0, 18, 0))
        stage.addLayout(monitor, 1)
        bar = row(gap=8)
        bar.setContentsMargins(0, 6, 0, 6)
        monitor.addLayout(bar)
        self.reveal = button("", self.toggle_left, "layers", "显示或收起图层", height=29)
        bar.addWidget(self.reveal)
        self.mode_label = label("", ACCENT, 12, 600)
        bar.addWidget(self.mode_label)
        self.template_title = label("", TEXT, 12)
        self.template_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        bar.addWidget(self.template_title, 6)
        self.color_button = button("", self.open_color_editor, "sliders", "调色与字体  Ctrl+Shift+K", height=29)
        bar.addWidget(self.color_button)
        self.edit_template = button("编辑模板", self.begin_template, "pencil", "编辑当前模板的图层和初始参数", "quiet", height=30, size=15)
        self.apply_template = button("应用", lambda: self.finish_template(True), tip="将当前图层和参数用作工作区初始值", kind="primary", height=30)
        self.cancel_template = button("取消", lambda: self.finish_template(False), tip="放弃草稿，恢复原工作区", height=30)
        for control in (self.edit_template, self.apply_template, self.cancel_template):
            bar.addWidget(control)
        self.guides = button("安全区", self.toggle_guides, "safe", "仅预览，不影响导出  G", height=30, size=16)
        self.guides.setCheckable(True)
        bar.addWidget(self.guides)
        self.enlarge = button("", self.expand, "expand", "专注模式  F", height=30)
        bar.addWidget(self.enlarge)
        self.canvas = Canvas(self)
        monitor.addWidget(self.canvas, 1)
        transport = row(pad=(0, 10, 0, 11), gap=4)
        monitor.addLayout(transport)
        self.clock = label("", ACCENT, 13, family=MONO)
        self.total = label("", MUTED, 12, family=MONO)
        leading = row(gap=7)
        transport.addLayout(leading, 1)
        leading.addWidget(self.clock)
        leading.addWidget(self.total)
        leading.addStretch()
        transport.addWidget(button("", lambda: self.jump(0.), "prev", "回到开头  Home", height=33, size=16))
        self.play_button = button("", self.toggle, "play", "播放或暂停  Space", height=38, color=BG)
        self.play_button.setStyleSheet("QPushButton#icon{background:#65f2d6;border-radius:19px;}"
                                       "QPushButton#icon:hover{background:#a8fff0;}")
        transport.addWidget(self.play_button)
        transport.addWidget(button("", lambda: self.jump(self.duration), "next", "跳至结尾  End",
                                   height=33, size=16))
        trailing = row(gap=4)
        transport.addLayout(trailing, 1)
        trailing.addStretch()
        self.loop = button("", self.switch_loop, "repeat", "循环播放", height=30)
        self.loop.setCheckable(True)
        trailing.addWidget(self.loop)
        self.drums_button=button("鼓轨  ▾",self.drum_menu,tip="节拍图、MIDI、导入和试听鼓轨  ·  Ctrl+M",kind="quiet",height=29)
        trailing.addWidget(self.drums_button)
        self.bpm = TempoButton(self.edit_tempo)
        self.bpm.setFont(font(11,600,name=MONO))
        trailing.addWidget(self.bpm)
        self.right_line = rule(True)
        stage.addWidget(self.right_line)
        self.right = panel()
        stage.addWidget(self.right)
        self.inspector = LayerInspector(self)
        self.scene_inspector = SceneInspector(self)
        right_layout = layout(self.right)
        self.inspector_tabs = Segments({False:"图层参数", True:"场景参数"}, self.show_scene)
        tabs = row(pad=(14, 10, 14, 0))
        tabs.addWidget(self.inspector_tabs)
        right_layout.addLayout(tabs)
        right_layout.addWidget(self.inspector, 1)
        right_layout.addWidget(self.scene_inspector, 1)
        self.show_scene(False)
        outer.addWidget(rule())
        self.footer = panel()
        outer.addWidget(self.footer)
        bottom = row(self.footer, (18, 7, 18, 10), 10)
        self.track_panel = QWidget()
        bottom.addWidget(self.track_panel)
        info = row(self.track_panel, gap=11)
        self.thumb = button("", self.change_cover, tip="更换并裁切封面  Ctrl+Shift+C\n右键重新裁切当前封面", height=48)
        self.thumb.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.thumb.customContextMenuRequested.connect(lambda: self.change_cover(reframe=True))
        self.thumb.setIconSize(QSize(46, 46))
        info.addWidget(self.thumb)
        titles = layout(gap=1)
        info.addLayout(titles, 1)
        titles.addStretch()
        self.track_name = label("", INK, 14, 600)
        self.track_artist = label("", MUTED, 12)
        for widget in (self.track_name, self.track_artist):
            widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            titles.addWidget(widget)
        titles.addStretch()
        info.addWidget(button("", self.edit_info, "pencil", "编辑曲目信息", height=29, size=16, color=MUTED))
        self.timeline = Timeline()
        self.timeline.markerEdited.connect(self.edit_marker)
        self.timeline.started.connect(self.start_drag)
        self.timeline.scrub.connect(self.jump)
        self.timeline.finished.connect(self.end_drag)
        bottom.addWidget(self.timeline, 1)
        self.status = panel(DECK)
        self.status.hide()
        outer.addWidget(self.status)
        progress_row = row(self.status, (18, 6, 18, 6), 15)
        self.msg = label("", TEXT, 12)
        self.loader = QProgressBar()
        self.loader.setRange(0, 1000)
        self.loader.setFixedHeight(4)
        self.loader.setTextVisible(False)
        self.percent = label("", ACCENT, 11, family=MONO)
        self.cancel_button = button("取消", self.cancel, height=28)
        for item in (self.msg, self.loader, self.percent, self.cancel_button):
            progress_row.addWidget(item)
        self.notify_timer = QTimer(self)
        self.notify_timer.setSingleShot(True)
        self.notify_timer.timeout.connect(self.status.hide)
        self.compact = self.hide_layers = False
        self._cover = None
        self.arrange()

    def bind(self):
        self.editor_shortcuts = []
        for key,cmd in (("Ctrl+D","duplicate"),("Delete","delete"),("Ctrl+K","save"),
                        ("Alt+Up","up"),("Alt+Down","down"),("F2","rename"),("Ctrl+L","add")):
            action=QShortcut(QKeySequence(key),self)
            action.activated.connect(lambda k=cmd:self.free_shortcut(k))
            self.editor_shortcuts.append(action)
        for key, fn in [
            ("Ctrl+O", self.open_dialog), ("Ctrl+E", self.export_dialog),
            ("Ctrl+S", self.save_template), ("Ctrl+Z", self.undo), ("Ctrl+Y", self.redo),
            ("Space", self.toggle), ("Home", lambda: self.jump(0.)),
            ("End", lambda: self.jump(self.duration)), ("F", self.expand), ("G", self.toggle_guides),
            ("Left", lambda: self.jump(self.position-1)), ("Right", lambda: self.jump(self.position+1)),
            ("Ctrl+B",self.edit_tempo), ("Ctrl+M",self.drum_menu),
            ("Ctrl+Shift+K", self.open_color_editor), ("Ctrl+Shift+C", self.change_cover),
            ("Ctrl+Shift+B", self.crop_selected), ("Ctrl+Shift+P", self.save_frame),
        ]:
            action = QShortcut(QKeySequence(key), self)
            action.activated.connect(fn)
            self.editor_shortcuts.append(action)
        for key, fn in [("Esc", self.escape), ("Ctrl+Shift+I", self.import_pack),
                        ("Ctrl+Shift+E", self.share_template), ("Ctrl+Shift+T", self.template_menu)]:
            QShortcut(QKeySequence(key), self).activated.connect(fn)

    def shortcuts(self):
        QMessageBox.information(self, "快捷键",
            "Ctrl + O      导入音频\nCtrl + S      保存模板\nCtrl + E      导出视频\n"
            "Ctrl+Shift+T  模板库    Ctrl+Shift+I / E  导入 / 导出 ZIP\n"
            "Ctrl+Shift+K  调色与字体    Ctrl+Shift+C  更换封面\n"
            "Ctrl+Shift+B  图片或背景取景    Ctrl+Shift+P  保存当前帧\n"
            "Ctrl + Z / Y      撤销 / 重做\n\nSpace      播放或暂停\nHome / End      跳到开头 / 结尾\n"
            "← / →      后退 / 前进一秒\nShift + 拖动时间轴      吸附节拍\n\nF      专注模式\n"
            "G      安全区预览\nShift + 拖动画面      移动已选图层\n滚轮      缩放已选图层\n"
            "模板编辑中\nCtrl+D  复制图层    Delete  删除    F2  重命名\n"
            "Ctrl+L  添加图层    Alt+↑/↓  调序\n\nCtrl+K  添加当前图层或场景参数的关键帧\n"
            "Ctrl+B  分段 BPM    Ctrl+M  鼓轨与分析\n"
            "双击滑杆      恢复默认值\n点击效果名称      开关该效果\n点击数值      输入精确值")

    def escape(self):
        if self.pages.currentIndex():
            self.show_editor()
        elif self.busy:
            self.cancel()
        elif self.expanded:
            self.expand()
        else:
            self.pause()
            self.handles = False
            self.canvas.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "hide_layers"):
            self.arrange()

    def arrange(self):
        w, h = self.width(), self.height()
        small = w < 1050
        if small != self.compact:
            self.hide_layers = self.compact = small
        left = not self.hide_layers and not self.expanded
        right = not self.expanded and (not small or not left)
        self.left.setVisible(left)
        self.left_line.setVisible(left)
        self.right.setVisible(right)
        self.right_line.setVisible(right)
        self.suffix.setVisible(w >= 920)
        self.keys.setVisible(w >= 875)
        self.left.setFixedWidth(max(178,min(w//7,224)))
        self.right.setFixedWidth(max(290, min(w//5, 335)))
        self.track_panel.setFixedWidth(max(190, min(w//6, 274)))
        self.footer.setFixedHeight(max(90, min(h//7, 142)))
        self.header.setFixedHeight(64 if h >= 680 else 52)
        self.total.setVisible(w >= 985 or self.expanded)
        self.loop.setVisible(w>=1060 or self.expanded)
        self.bpm.setVisible(True)
        self.drums_button.setVisible(True)
        self.guides.setVisible(w>=962 or self.expanded)
        self.reveal.setVisible(not self.expanded)
        self.track_info()

    def expand(self):
        self.expanded = not self.expanded
        self.enlarge.setIcon(icon("collapse" if self.expanded else "expand"))
        self.arrange()

    def toggle_left(self):
        self.hide_layers = not self.hide_layers
        self.arrange()

    def select(self, key):
        self.selected = key
        self.handles=True
        self.show_scene(False)
        self.inspector.select(0 if self.editing else 1)
        if self.compact and not self.hide_layers:
            self.toggle_left()
        self.sync_layers()
        self.canvas.update()

    def toggle_guides(self):
        self.scene.fx.safe_area_debug = not self.scene.fx.safe_area_debug
        self.guides.setChecked(self.scene.fx.safe_area_debug)
        self.redraw()

    def snapshot(self):
        # MIDI times are immutable. Reuse them across snapshots taken each frame.
        fx = self.scene.fx
        return copy.deepcopy(self.scene, {id(data): data for data in (fx.midi_notes, fx.midi_events)}), replace(self.song.track)

    def history_entry(self):
        # Song edits are immutable lists. Do not revive an obsolete stem path
        # or offset when undoing a template change.
        edits = (self.beats.onset_add, self.beats.onset_remove, self.beats.beats_per_bar, self.beats.beat_unit)
        return (*self.snapshot(), self.template, self.selected, edits)

    def remember(self, key=None):
        previous, at = self.merge
        now = time.monotonic()
        if key is None or key != previous or now-at > .48:
            self.past.append(self.history_entry())
            self.past = self.past[-50:]
        self.merge = (key, now)
        self.future.clear()
        self.history_buttons()

    def history_buttons(self):
        self.back.setEnabled(bool(self.past))
        self.forward.setEnabled(bool(self.future))

    def restore(self, source, target):
        if source:
            target.append(self.history_entry())
            guides = self.scene.fx.safe_area_debug
            self.scene, self.song.track, self.template, self.selected, edits = source.pop()
            added, removed, beats, unit = edits
            restored = replace(self.beats, onset_add=added, onset_remove=removed,
                               beats_per_bar=beats, beat_unit=unit)
            if restored != self.beats:
                self.set_beats(restored)
            self.scene.fx.safe_area_debug = guides
            self.merge = (None, 0)
            self.sync()

    def undo(self):
        self.restore(self.past, self.future)

    def redo(self):
        self.restore(self.future, self.past)

    def set_text(self, key, value):
        self.remember(key)
        setattr(self.song.track, key, value)
        self.track_info()
        self.redraw()

    def set_value(self, key, value, coalesce=False):
        if key in self.scene.fx.scene_keys:
            self.pause()
            self.remember(("scene", key, self.position) if coalesce else None)
            record(self.scene, key, value, self.position, self.duration)
            self.redraw()
            return
        if key == "background" and value in MEDIA:
            file = Path(self.scene.fx.image)
            if not file.is_file() or (file.suffix.lower() in VIDEO_EXTENSIONS) != (value == "video"):
                self.change_background(value)
                return
        self.remember((self.selected, key) if coalesce else None)
        if key == "align":
            self.scene.set_align(value)
        elif key == "mode":
            self.scene.switch_mode(value)
        else:
            target = self.scene if key in ("response", "palette") else self.scene.fx
            setattr(target, key, value)
            if key == "background":
                self.scene.sync_backdrop()
        if not coalesce:
            self.sync()
        else:
            self.redraw()

    def reset_controls(self, keys):
        if any(key in self.scene.fx.scene_keys for key in keys):
            self.pause()
        self.remember()
        preset = sample_scene(self.template.defaults, self.position/self.duration)
        for key in keys:
            if key in self.scene.fx.scene_keys:
                value = preset.response if key == "response" else getattr(preset.fx, key)
                record(self.scene, key, value, self.position, self.duration)
            elif key == "response":
                self.scene.response = preset.response
            else:
                setattr(self.scene.fx, key, getattr(preset.fx, key))
        self.sync()

    def edit_info(self):
        self.metadata()

    def track_info(self):
        track = self.song.track
        width = self.track_panel.width()-110
        for item, text in ((self.track_name, track.title), (self.track_artist, track.artist)):
            item.setText(item.fontMetrics().elidedText(text or "—", Qt.TextElideMode.ElideRight, width))
            item.setToolTip(text)
        grade = self.scene.fx.cover_grade
        key = (id(track.cover), self.scene.fx.theme, grade_key(grade))
        if key != self._cover:
            source = track.cover or theme_art(self.scene.fx.theme)
            thumb = grade_image(ImageOps.fit(source, (100, 100)), grade)
            self.thumb.setIcon(QIcon(QPixmap.fromImage(pil_image(thumb))))
            self._cover = key
        self.tempo_label()

    def sync_layers(self):
        self.layer_stack.sync()
        self.inspector.sync()
        self.scene_inspector.sync()

    def sync(self):
        self.sync_mode()
        self.history_buttons()
        self.sync_layers()
        self.track_info()
        self.total.setText("/  "+timecode(self.duration))
        self.redraw()

    def redraw(self):
        if hasattr(self,"inspector"):
            self.inspector.sync_values()
        if hasattr(self, "scene_inspector") and self.scene_inspector.isVisible():
            self.scene_inspector.sync_values()
        self.sync_response_timeline()
        self.tempo_label()
        self.clock.setText(timecode(self.position))
        self.timeline.position = self.position
        self.timeline.update()
        self.canvas.update()
        if self.previewing:
            self.pending = True
        elif not self.refresh.isActive():
            self.refresh.start(0)

    def _render(self):
        if self.closing:
            return
        v = self.canvas.viewport()
        scale = min(80, max(10, round(v.width()*self.devicePixelRatioF()/16)))
        size = (scale*16, scale*9)
        t = self.position
        scene, track = self.snapshot()
        analysis = self.song.analysis
        self.pending = False
        self.previewing = True

        def draw():
            key = id(analysis), id(track.cover), scene, track.title, track.artist, size
            if self._render_key != key:
                if self._view is not None:
                    self._view.close()
                self._view = Renderer(analysis, track, scene, size)
                self._render_key = key
            return pil_image(self._view.frame(t))

        def done(future):
            if future.cancelled():
                return
            try:
                self.preview_ready.emit(future.exception(), None if future.exception() else future.result())
            except RuntimeError:
                pass  # Window already destroyed.

        self.preview_pool.submit(draw).add_done_callback(done)

    @Slot(object, object)
    def _show_image(self, error, image):
        self.previewing = False
        if error:
            if not self.render_failed:
                self.notify(f"预览失败   {error}")
            self.render_failed = True
        else:
            self.render_failed = False
            self.canvas.image = image
            self.canvas.update()
        if self.pending:
            self.redraw()

    def switch_loop(self):
        self.loop.setIcon(icon("repeat", ACCENT if self.loop.isChecked() else TEXT))

    def start_drag(self):
        self.autoplay = self.playing
        self.pause()

    def end_drag(self):
        if self.autoplay:
            self.toggle()
        self.autoplay = False

    def jump(self, seconds):
        was = self.playing
        self.pause()
        self.position = min(self.duration, max(0., seconds))
        self.timeline.reveal(self.position)
        self.cued = False
        self.redraw()
        if was and self.position < self.duration:
            self.toggle()

    def transition(self, outro):
        self.pause()
        self.jump(self.duration-2.5 if outro else 0.)
        self.toggle()

    def toggle(self):
        if self.busy:
            return
        if self.playing:
            self.pause()
            return
        if self.cued or self.position >= self.duration:
            self.position = 0.
        self.playing, self.cued = True, False
        self.play_button.setIcon(icon("pause", BG))
        self.epoch = time.monotonic()-self.position
        if self.song.ffmpeg:
            audio=self.drum_path if self.monitor_drums and self.drum_path else self.song.path
            self.player.play(audio,self.position,self.song.ffmpeg)
        self.play_timer.start(32)
        self.sound_error = False
        self.redraw()

    def pause(self):
        was_playing = self.playing
        self.playing = False
        self.player.stop()
        self.play_timer.stop()
        self.play_button.setIcon(icon("play", BG))
        if was_playing and not self.closing:
            self.redraw()

    def _tick(self):
        if not self.playing:
            return
        self.position = min(self.duration, time.monotonic()-self.epoch)
        if self.player.error and not self.sound_error:
            self.notify(self.player.error[:72])
            self.sound_error = True
        self.redraw()
        if self.position >= self.duration:
            self.pause()
            if self.loop.isChecked():
                self.toggle()

    def notify(self, text):
        if self.busy:
            return
        self.msg.setText(self.msg.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, self.width()-56))
        self.msg.setToolTip(text)
        self.loader.hide()
        self.percent.hide()
        self.cancel_button.hide()
        self.status.show()
        self.notify_timer.start(4100)

    def change_background(self, kind=None, *, reframe=False):
        fx = self.scene.fx
        info = pick_background(self, kind, current=fx if reframe else None)
        if info:
            self.remember()
            set_media(fx, *info)
            self.scene.sync_backdrop()
            self._render_key = None
        self.sync()

    def open_color_editor(self, target="cover"):
        if not self.busy:
            from .color_font import edit_color_font
            edit_color_font(self, target)

    def crop_selected(self):
        if self.busy:
            return
        item = self.element()
        if item and item.kind in ("background", "image"):
            if item.locked:
                self.notify("请先解锁选中的图层。")
            else:
                self.choose_image(reframe=bool(item.image))
        elif any(layer.native == "background" for layer in self.scene.composition):
            self.change_background(reframe=self.scene.fx.background in MEDIA)
        else:
            self.notify("请先选中要取景的图片或背景图层。")

    def change_cover(self, reframe=False):
        if self.busy:
            return
        self.pause()
        try:
            if reframe and self.song.track.cover is not None:
                name, cover = "当前封面", self.song.track.cover
            else:
                name, _ = QFileDialog.getOpenFileName(self, "更换封面", "", PICTURES)
                if not name:
                    return
                cover = load_cover(Path(name))
            cropped = crop_cover(self, cover, name)
            if cropped is not None:
                self.remember()
                self.song.track.cover = cropped
                self.sync()
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "封面错误", str(exc))

    def output_scene(self):
        scene = copy.deepcopy(self.scene)
        scene.fx.safe_area_debug = False
        return scene

    def open_dialog(self):
        if self.busy:
            return
        self.pause()
        patterns = " ".join("*"+ext for ext in AUDIO_EXTENSIONS)
        name, _ = QFileDialog.getOpenFileName(self, "导入音频", "", f"音频 ({patterns})")
        if name:
            self.open(Path(name))

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if self.busy or not urls or not urls[0].isLocalFile():
            return
        path = Path(urls[0].toLocalFile())
        if path.suffix.lower() in (*AUDIO_EXTENSIONS, ".json", ".zip") or (
                self.editing and path.suffix.lower() in (".png",".jpg",".jpeg",".bmp",".webp",*VIDEO_EXTENSIONS)):
            self.canvas.dropping = path
            self.canvas.update()
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self.canvas.dropping = None
        self.canvas.update()

    def dropEvent(self, event):
        path = self.canvas.dropping
        self.canvas.dropping = None
        self.canvas.update()
        if self.busy or path is None:
            return
        event.acceptProposedAction()
        if path.suffix.lower() == ".zip":
            self.import_pack(path)
        elif path.suffix.lower() == ".json":
            self.import_template(path)
        elif path.suffix.lower() in AUDIO_EXTENSIONS:
            self.open(path)
        elif self.editing and path.suffix.lower() in VIDEO_EXTENSIONS:
            info = pick_background(self, path=path)
            if info:
                layer = make("background", "video", name=path.stem[:64])
                set_media(layer, *info)
                self.insert(layer)
        elif self.editing:
            try:
                read_picture(path)
                self.insert(make("image","fit",image=str(path),name=path.stem[:64]))
            except (OSError,ValueError) as exc:
                self.notify(str(exc))

    def open(self,path):
        self.load_audio(path)

    def save_frame(self):
        from .pack_dialog import run_io
        from .template_library import frame_at
        if self.busy:
            return
        self.pause()
        stem = f"{self.song.path.stem}-{self.position:.2f}s"
        path = save_as(self, "保存当前帧", stem, ".png", "PNG 图片 (*.png)")
        if not path:
            return
        scene, track = self.snapshot()
        scene.fx.safe_area_debug = False
        analysis, at = self.song.analysis, self.position

        def write():
            protect_media(scene, path)
            image = frame_at(analysis, track, scene, at, (1920, 1080))
            with tempfile.TemporaryDirectory(dir=path.parent) as directory:
                temp = Path(directory)/"frame.png"
                image.save(temp)
                os.replace(temp, path)

        try:
            run_io(self, "正在渲染当前帧…", write)
            self.notify(f"已保存 1920 × 1080 画面  {path.name}")
        except (OSError, ValueError, RuntimeError) as exc:
            QMessageBox.warning(self, "画面保存失败", str(exc))

    def export_dialog(self):
        if self.busy:
            return
        self.pause()
        dialog = ExportDialog(self)
        result = dialog.exec()
        dialog.deleteLater()
        if result == 2:
            self.save_frame()
            return
        if not result:
            return
        self.profile, self.audio_mode = dialog.profile.currentData(), dialog.audio.currentData()
        self.seconds = dialog.seconds.text().strip()
        self.medley = dialog.composition.currentData()
        path = save_as(self, "导出视频", self.song.path.stem, ".mp4", "视频 (*.mp4)")
        if path:
            self.export(path)

    def export(self, output):
        scene = self.output_scene()
        song = replace(self.song, track=replace(self.song.track))
        limit = float(self.seconds) if self.seconds else None
        profile, audio, medley = self.profile, self.audio_mode, self.medley
        def finished(_):
            box = QMessageBox(self)
            box.setWindowTitle("导出完成")
            box.setTextFormat(Qt.TextFormat.PlainText)
            box.setText(f"视频已保存至\n{output}")
            folder = box.addButton("打开文件夹", QMessageBox.ButtonRole.ActionRole)
            box.addButton("完成", QMessageBox.ButtonRole.AcceptRole)
            box.exec()
            if box.clickedButton() == folder:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(output.parent)))
        self.task("三景自动混剪" if medley else "视频导出",
                  lambda cb: self.render_export(song,output,scene,profile,limit,audio,cb,medley), finished)

    def task(self, title, work, done):
        if self.busy:
            return
        self.pause()
        self.stop.clear()
        self.busy = True
        self.done = done
        for b in (self.open_button, self.play_button, self.export_button):
            b.setEnabled(False)
        self.notify_timer.stop()
        self.status.show()
        self.msg.setToolTip("")
        self.msg.setText(title)
        self.task_label = title
        self.task_since = time.monotonic()
        self._progress(0)
        self.loader.show()
        self.percent.show()
        self.cancel_button.show()

        def run():
            last = -1
            def report(fraction):
                nonlocal last
                value = round(fraction*1000)
                if value != last:
                    last = value
                    self.progress_changed.emit(value)
            try:
                result = work(report)
            except Exception as exc:
                result = exc
            self.completed.emit(result)
        threading.Thread(target=run, name="studio-io", daemon=True).start()

    def cancel(self):
        self.stop.set()
        self.msg.setText("正在取消…")

    @Slot(int)
    def _progress(self, value):
        self.loader.setValue(value)
        self.percent.setText(f"{value/10:.1f}%")
        elapsed = time.monotonic() - self.task_since
        if not self.stop.is_set() and value > 0 and elapsed > 2:
            minutes, seconds = divmod(round(elapsed*(1000-value)/value), 60)
            self.msg.setText(f"{self.task_label}    ·    预计剩余 {minutes:02}:{seconds:02}")

    @Slot(object)
    def _finish(self, result):
        self.busy = False
        done,self.done=self.done,None
        if self.closing:
            self.close()
            return
        self.status.hide()
        for b in (self.open_button, self.play_button, self.export_button):
            b.setEnabled(True)
        if isinstance(result, InterruptedError):
            self.notify("已取消")
        elif isinstance(result, Exception):
            QMessageBox.warning(self, "处理失败", str(result))
        else:
            done(result)

    def closeEvent(self, event):
        if not self.closing and self.editing and self.past:
            answer = QMessageBox.question(self, "退出模板编辑", "当前模板草稿尚未保存，放弃草稿并退出？",
                                          QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                          QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        if self.busy:
            event.ignore()
            if QMessageBox.question(self, "退出", "任务尚未结束，取消任务并退出？") == QMessageBox.StandardButton.Yes:
                self.closing = True
                self.cancel()
            return
        self.closing = True
        self.pause()
        self.preview_pool.shutdown(wait=True, cancel_futures=True)
        if self._view is not None:
            self._view.close()
            self._view = None
        self.audio_cache.cleanup()
        event.accept()


def launch(path=None):
    app = QApplication.instance() or QApplication([sys.argv[0]])
    app.setApplicationName("KrystallizeD Audio")
    setup(app)
    window = Studio()
    window.show()
    if path:
        source = Path(path)
        opener = {".zip": window.import_pack, ".json": window.import_template}.get(source.suffix.lower(), window.open)
        QTimer.singleShot(0, lambda: opener(source))
    app.exec()
