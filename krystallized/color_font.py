"""Qt appearance editor based on RtTriangleQwQ's KrysForge feature set."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from PySide6.QtCore import QSignalBlocker, QStandardPaths, Qt, QTimer
from PySide6.QtGui import QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
    QSizePolicy, QSpinBox, QStackedWidget, QWidget,
)

from .color_grade import CHANNELS, DEFAULTS, RANGES, compact, values
from .effects import local_font_path
from .render import Renderer
from .studio_widgets import (
    ACCENT, BG, INK, MONO, MUTED, TEXT, Segments, Trackbar, button, label, layout,
    pil_image, row, rule,
)

_TARGETS = {"cover": "封面", "background": "背景", "motion": "全画面"}
_HINTS = {
    "cover": "只调整封面图层。封面用作背景时，请在「背景」中调色。",
    "background": "调整背景图层。视频背景的每一帧都会使用相同的设置。",
    "motion": "调整整个画面，包括文字、频谱、封面和背景。",
    "font": "本地模板记录字体路径。换电脑后若找不到文件，将恢复默认字体。",
}
_NAMES = {"r": "红", "g": "绿", "b": "蓝", "brightness": "亮度",
          "contrast": "对比度", "saturation": "饱和度", "hue": "色相"}
_FONTS = {"title_font": "曲名", "artist_font": "艺术家"}
_SUFFIXES = (".ttf", ".otf", ".ttc")


def _fit_dialog(dialog, width, height):
    screen = dialog.screen().availableGeometry()
    dialog.resize(min(width, screen.width()-32), min(height, screen.height()-62))
    for control in dialog.findChildren(QPushButton):
        control.setFocusPolicy(Qt.FocusPolicy.StrongFocus)


def _font_files():
    # Resolve actual files so the portable PIL renderer sees the same face as
    # the picker. Qt family names alone do not identify a portable font path.
    roots = {Path(p) for p in QStandardPaths.standardLocations(QStandardPaths.StandardLocation.FontsLocation)}
    local = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    if local:
        roots.add(Path(local)/"Microsoft/Windows/Fonts")
    roots.add(Path(__file__).with_name("fonts"))
    found = set()
    for folder in roots:
        try:
            found.update(p for p in folder.rglob("*") if p.suffix.lower() in _SUFFIXES and p.is_file())
        except OSError:
            continue
    return sorted(found, key=lambda p: p.name.casefold())


class FontPickerDialog(QDialog):
    def __init__(self, parent, current, sample):
        super().__init__(parent)
        self.setWindowTitle("选择本地字体")
        self.path = ""
        self.sample = " ".join(sample.split())[:48] or "KrystallizeD Audio"
        content = layout(self, pad=16, gap=10)
        head = row(gap=12)
        head.addWidget(label("选择本地字体", INK, 18, 650))
        head.addStretch()
        head.addWidget(label("TTF  /  OTF  /  TTC", MUTED, 12, family=MONO))
        content.addLayout(head)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(30)
        self.search.setPlaceholderText("搜索字体文件名…")
        self.search.textChanged.connect(self.filter_fonts)
        content.addWidget(self.search)
        body = row(gap=14)
        content.addLayout(body, 1)
        self.list = QListWidget()
        self.list.setUniformItemSizes(True)
        self.list.setMinimumWidth(170)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body.addWidget(self.list, 2)
        right = layout(gap=10)
        body.addLayout(right, 3)
        right.addStretch()
        self.family = label("", ACCENT, 14, 600)
        self.family.setWordWrap(True)
        right.addWidget(self.family)
        self.preview = label("", MUTED)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(240, 125)
        self.preview.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.preview.setStyleSheet(f"background:{BG}; border-radius:8px;")
        right.addWidget(self.preview)
        self.filename = label("", TEXT, 12)
        self.filename.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        right.addWidget(self.filename)
        hint = label("若预览出现方框，请选择包含对应字符的字体。", MUTED, 12)
        hint.setWordWrap(True)
        right.addWidget(hint)
        right.addStretch()
        footer = row(gap=8)
        footer.addWidget(button("浏览文件…", self.browse, "import", kind="quiet"))
        footer.addStretch()
        footer.addWidget(button("取消", self.reject, kind="quiet"))
        self.confirm = button("使用字体", self.accept, kind="primary")
        self.confirm.setEnabled(False)
        self.confirm.setDefault(True)
        footer.addWidget(self.confirm)
        content.addLayout(footer)
        files = _font_files()
        if current and Path(current) not in files and Path(current).is_file():
            files.insert(0, Path(current))
        selected = 0
        initial = Path(current) if current else Path(__file__).with_name("fonts") / "NotoSansSC-Variable.ttf"
        for index, path in enumerate(files):
            item = QListWidgetItem(path.name, self.list)
            item.setToolTip(str(path))
            if path == initial:
                selected = index
        _fit_dialog(self, 680, 435)
        self.list.currentItemChanged.connect(lambda item, _: self.pick(item.toolTip() if item else ""))
        self.list.itemDoubleClicked.connect(lambda *_: self.confirm.click())
        self.list.setCurrentRow(selected)
        self.search.setFocus()

    def filter_fonts(self, text):
        def normalized(value):
            return "".join(c for c in value.casefold() if c.isalnum())
        query = normalized(text)
        match = -1
        for i in range(self.list.count()):
            item = self.list.item(i)
            item.setHidden(query not in normalized(item.text()))
            if match < 0 and not item.isHidden():
                match = i
        self.list.setCurrentRow(match)

    def browse(self):
        name, _ = QFileDialog.getOpenFileName(self, "选择本地字体", "", "字体文件 (*.ttf *.otf *.ttc)")
        if name:
            self.search.clear()
            item = QListWidgetItem(Path(name).name)
            item.setToolTip(name)
            self.list.insertItem(0, item)
            self.list.setCurrentItem(item)

    def pick(self, path):
        self.path = ""
        self.confirm.setEnabled(False)
        self.filename.setText(Path(path).name)
        self.filename.setToolTip(path)
        self.family.clear()
        if not path:
            self.preview.setText("没有匹配的字体")
            return
        try:
            if not local_font_path(path):
                raise ValueError
            face = ImageFont.truetype(path, 40)
            self.family.setText("  ".join(face.getname()))
            art = Image.new("RGB", (540, 164), BG)
            draw = ImageDraw.Draw(art)
            draw.text((16, 14), self.sample, fill=INK, font=face, anchor="lt")
            draw.text((16, 91), "Aa 0123  音乐", fill=TEXT, font=face, anchor="lt")
        except (OSError, ValueError, TypeError):
            self.preview.setText("无法读取字体，请选择其他文件。")
            return
        self.preview.setPixmap(QPixmap.fromImage(pil_image(art)).scaledToWidth(
            min(376, max(220, self.preview.width() - 12)), Qt.TransformationMode.SmoothTransformation))
        self.path = path
        self.confirm.setEnabled(True)


class _Frame:
    """One private, seekable view owned by the studio's serial preview worker."""
    def __init__(self, studio):
        self.scene, self.track = studio.snapshot()
        self.scene.fx.safe_area_debug = False
        self.analysis = studio.song.analysis
        self.at = studio.position
        self.renderer = None

    def draw(self, changes):
        for key, value in changes.items():
            setattr(self.scene.fx, key, value)
        if self.renderer is None:
            self.renderer = Renderer(self.analysis, self.track, self.scene, (640, 360))
        return pil_image(self.renderer.frame(self.at))

    def close(self, *_):
        if self.renderer is not None:
            self.renderer.close()


class ColorFontDialog(QDialog):
    """Stage changes in a draft. Only Apply creates a history entry."""
    def __init__(self, studio, target="cover"):
        super().__init__(studio)
        self.setWindowTitle("调色与字体")
        self.host = studio
        self.frame = _Frame(studio)
        self.grades = {k: values(getattr(studio.scene.fx, k+"_grade")) for k in _TARGETS}
        self.fonts = {k: getattr(studio.scene.fx, k) for k in _FONTS}
        self.original = self.changes()
        self.target = target
        self.before = self.after = self.pending = self.future = None
        self.timer = QTimer(self, interval=24)
        self.timer.timeout.connect(self.poll)
        content = layout(self, pad=(18, 14, 18, 16), gap=10)
        header = row(gap=10)
        content.addLayout(header)
        header.addWidget(label("调色与字体", INK, 19, 650))
        header.addStretch()
        self.targets = Segments({**_TARGETS, "font": "字体"}, self.select_target)
        self.targets.setFixedWidth(336)
        header.addWidget(self.targets)
        content.addWidget(rule())
        body = row(gap=16)
        content.addLayout(body, 1)
        left = layout(gap=10)
        body.addLayout(left, 3)
        caption = row(gap=8)
        caption.addWidget(label("当前画面", TEXT, 13, 600))
        caption.addStretch()
        caption.addWidget(label(f"{self.frame.at:.2f} s", ACCENT, 12, 600, MONO))
        left.addLayout(caption)
        self.preview = label("正在渲染…", MUTED)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setWordWrap(True)
        self.preview.setMinimumSize(225, 126)
        self.preview.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.preview.setStyleSheet(f"background:{BG}; border-radius:8px;")
        left.addWidget(self.preview, 1)
        self.hint = label("", TEXT, 12)
        self.hint.setWordWrap(True)
        self.hint.setMinimumHeight(38)
        left.addWidget(self.hint)
        self.stack = QStackedWidget()
        body.addWidget(self.stack, 2)
        self.stack.addWidget(self.color_controls())
        self.stack.addWidget(self.font_controls())
        content.addWidget(rule())
        footer = row(gap=8)
        content.addLayout(footer)
        self.compare = button("按住对比", None, "eye", "按住查看调整前的画面", "quiet")
        self.compare.setEnabled(False)
        self.compare.pressed.connect(self.show_preview)
        self.compare.released.connect(self.show_preview)
        footer.addWidget(self.compare)
        footer.addStretch()
        footer.addWidget(button("取消", self.reject, kind="quiet"))
        self.confirm = button("应用", self.apply, tip="应用所有调整  Ctrl+Enter", kind="primary")
        QShortcut(QKeySequence("Ctrl+Return"), self, self.confirm.click)
        footer.addWidget(self.confirm)
        _fit_dialog(self, 940, 516)
        self.select_target(target)
        self.request_preview()

    def color_controls(self):
        page = QWidget()
        box = layout(page, gap=6)
        self.sliders, self.numbers = {}, {}
        for key, name in _NAMES.items():
            line = row(gap=6)
            box.addLayout(line)
            caption = label(name, TEXT, 12)
            caption.setFixedWidth(44)
            line.addWidget(caption)
            unit = 1 if key == "hue" else 100
            low, high = (round(n * unit) for n in RANGES[key])
            slider = self.sliders[key] = Trackbar(high)
            slider.setMinimum(low)
            slider.setAccessibleName(name)
            line.addWidget(slider, 1)
            number = self.numbers[key] = QSpinBox()
            number.setRange(low, high)
            number.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
            number.setAlignment(Qt.AlignmentFlag.AlignRight)
            number.setAccessibleName(name)
            number.setFixedSize(62, 26)
            number.setSuffix("°" if key == "hue" else "%")
            number.setKeyboardTracking(False)
            # Custom border/padding collapse the edit field in Qt's NoButtons style.
            number.setStyleSheet(f"QSpinBox {{background:{BG}; color:{ACCENT};}}"
                                 "QSpinBox:focus {background:#20343c;}")
            line.addWidget(number)
            slider.valueChanged.connect(lambda value, k=key: self.change(k, value))
            number.valueChanged.connect(slider.setValue)
            reset = button("", lambda k=key: self.reset_key(k), "reset", "重置"+name,
                           height=24, size=15)
            slider.reset.connect(reset.click)
            line.addWidget(reset)
            if key == "b":
                box.addWidget(rule())
        presets = row(gap=4)
        box.addLayout(presets)
        for key in CHANNELS:
            presets.addWidget(button("仅"+_NAMES[key], lambda k=key: self.isolate(k), height=28))
        presets.addStretch()
        presets.addWidget(button("重置本页", self.reset_grade, kind="quiet", height=28))
        return page

    def font_controls(self):
        page = QWidget()
        box = layout(page, gap=10)
        self.font_names = {}
        for key, name in _FONTS.items():
            if key == "artist_font":
                box.addWidget(rule())
            box.addWidget(label(name+"字体", INK, 14, 600))
            caption = self.font_names[key] = label("", TEXT, 12)
            caption.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            box.addWidget(caption)
            line = row(gap=8)
            line.addWidget(button("选择字体…", lambda k=key: self.choose_font(k), "import", kind="quiet"))
            line.addWidget(button("清除", lambda k=key: self.set_font(k, ""), kind="quiet"))
            line.addStretch()
            box.addLayout(line)
            self.describe_font(key)
        return page

    def describe_font(self, key):
        path = self.fonts[key]
        name = Path(path).name if path else "模板默认字体"
        if path and not Path(path).is_file():
            name = "文件缺失，使用默认字体 · " + name
        caption = self.font_names[key]
        caption.setText(caption.fontMetrics().elidedText(name, Qt.TextElideMode.ElideMiddle, 240))
        caption.setToolTip(path or name)

    def choose_font(self, key):
        sample = getattr(self.frame.track, key.removesuffix("_font"))
        dialog = FontPickerDialog(self, self.fonts[key], sample)
        try:
            if dialog.exec() and dialog.path:
                self.set_font(key, dialog.path)
        finally:
            dialog.deleteLater()

    def set_font(self, key, path):
        self.fonts[key] = path
        self.describe_font(key)
        self.request_preview()

    def select_target(self, target):
        self.target = target
        self.targets.select(target)
        self.hint.setText(_HINTS[target])
        self.stack.setCurrentIndex(1 if target == "font" else 0)
        if target in self.grades:
            for k, value in self.grades[target].items():
                with QSignalBlocker(self.sliders[k]), QSignalBlocker(self.numbers[k]):
                    display = round(value if k == "hue" else value*100)
                    self.sliders[k].setValue(display)
                    self.numbers[k].setValue(display)

    def change(self, key, value):
        self.grades[self.target][key] = value if key == "hue" else value/100
        self.numbers[key].setValue(value)
        self.request_preview()

    def reset_key(self, key):
        self.grades[self.target][key] = DEFAULTS[key]
        self.select_target(self.target)
        self.request_preview()

    def reset_grade(self):
        self.grades[self.target] = dict(DEFAULTS)
        self.select_target(self.target)
        self.request_preview()

    def isolate(self, key):
        self.grades[self.target].update({c: float(c == key) for c in CHANNELS})
        self.select_target(self.target)
        self.request_preview()

    def changes(self):
        return {k+"_grade": compact(v) for k, v in self.grades.items()} | self.fonts

    def request_preview(self):
        # While dragging, retain just the latest request behind the active frame.
        self.pending = self.changes()
        if self.future is None:
            self.poll()

    def poll(self):
        if self.future is not None:
            if not self.future.done():
                return
            try:
                self.after = self.future.result()
                if self.before is None:
                    self.before = self.after
                    self.compare.setEnabled(True)
                self.show_preview()
            except Exception as exc:
                self.preview.setText("预览失败，"+str(exc))
            self.future = None
        if self.pending is not None:
            self.future = self.host.preview_pool.submit(self.frame.draw, self.pending)
            self.pending = None
            self.timer.start()
        else:
            self.timer.stop()

    def show_preview(self):
        image = self.before if self.compare.isDown() else self.after
        if image is not None:
            pixmap = QPixmap.fromImage(image).scaled(
                self.preview.size(), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation)
            self.preview.setPixmap(pixmap)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.show_preview()

    def apply(self):
        focus = self.focusWidget()
        if isinstance(focus, QSpinBox):
            focus.interpretText()
        changes = self.changes()
        if changes != self.original:
            self.host.remember()
            for key, value in changes.items():
                setattr(self.host.scene.fx, key, value)
            self.host.sync()
        self.accept()

    def done(self, result):
        self.timer.stop()
        if self.future is not None:
            self.future.add_done_callback(self.frame.close)
        else:
            self.frame.close()
        super().done(result)


def edit_color_font(studio, target="cover"):
    if studio.busy:
        return
    studio.pause()
    dialog = ColorFontDialog(studio, target)
    try:
        dialog.exec()
    finally:
        dialog.deleteLater()
