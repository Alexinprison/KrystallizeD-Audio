"""素材颜色与本地字体编辑。

颜色目标：
- 封面：cover_grade；
- 背景图片/视频：background_grade；
- 画面/动效：motion_grade（最终画面后处理）。

字体目标：
- 曲名：title_font；
- 曲师/艺术家：artist_font。
"""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase, QImage, QPixmap
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QStackedWidget, QWidget,
)

from krystallized.color_grade import (
    DEFAULTS, active, compact, grade_image, values,
)
from krystallized.artwork import theme_art
from krystallized.compositor import read_picture
from krystallized.studio_widgets import (
    ACCENT, BG, INK, MONO, MUTED, TEXT, Segments, Trackbar, button, label,
    layout, pil_image, row, rule,
)

GRADE_LABELS = {
    "r": "红色通道", "g": "绿色通道", "b": "蓝色通道",
    "brightness": "亮度", "contrast": "对比度",
    "saturation": "饱和度", "hue": "色相偏移",
}
GRADE_TARGETS = {"cover": "封面", "background": "背景", "motion": "画面 / 动效"}
FONT_KEYS = {"title_font": "曲名字体", "artist_font": "曲师 / 艺术家字体"}
FONT_FILTER = "字体文件 (*.ttf *.otf *.ttc);;所有文件 (*.*)"


def _font_dirs() -> list[Path]:
    dirs = [
        Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts",
        Path.home() / "AppData" / "Local" / "Microsoft" / "Windows" / "Fonts",
        Path.home() / ".fonts",
        Path.home() / ".local" / "share" / "fonts",
        Path("/usr/share/fonts"),
        Path("/usr/local/share/fonts"),
        Path.home() / "Library" / "Fonts",
        Path("/Library/Fonts"),
        Path("/System/Library/Fonts"),
    ]
    return [path for path in dirs if path.is_dir()]


def _font_files() -> list[Path]:
    found: list[Path] = []
    seen: set[str] = set()
    for folder in _font_dirs():
        try:
            for path in folder.rglob("*"):
                if path.suffix.lower() not in (".ttf", ".otf", ".ttc") or not path.is_file():
                    continue
                key = str(path).casefold()
                if key not in seen:
                    seen.add(key)
                    found.append(path)
        except OSError:
            continue
    return sorted(found, key=lambda p: p.stem.casefold())


def _snapshot(host) -> Image.Image | None:
    try:
        image = host.canvas.grab().toImage().convertToFormat(QImage.Format.Format_RGBA8888)
        width, height = image.width(), image.height()
        arr = np.frombuffer(image.bits(), np.uint8, count=image.sizeInBytes())
        arr = arr.reshape(height, image.bytesPerLine())[:, :width * 4].reshape(height, width, 4)
        return Image.fromarray(arr[..., :3].copy())
    except Exception:
        return None


def _preview_plate(source: Image.Image | None, grade: dict) -> QPixmap:
    canvas = Image.new("RGB", (440, 248), "#0B0F16")
    if source is not None:
        source = grade_image(source, grade)
        thumb = ImageOps.contain(source.convert("RGB"), (424, 232), Image.Resampling.LANCZOS)
        canvas.paste(thumb, ((440 - thumb.width) // 2, (248 - thumb.height) // 2))
        return QPixmap.fromImage(pil_image(canvas))
    draw = ImageDraw.Draw(canvas)
    draw.text((24, 110), "当前目标没有可用素材", fill="#8C97AB")
    return QPixmap.fromImage(pil_image(canvas))


class FontPickerDialog(QDialog):
    def __init__(self, parent, current: str = ""):
        super().__init__(parent)
        self.setWindowTitle("选择本地字体")
        self.resize(720, 560)
        self.path = ""
        self.current = current
        self.font_files = _font_files()
        content = layout(self, pad=(18, 14, 18, 14), gap=8)
        head = row(gap=8)
        head.addWidget(label("选择电脑本地字体", INK, 17, 650))
        head.addStretch()
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索字体名称…")
        self.search.setFixedWidth(220)
        self.search.textEdited.connect(self.filter)
        head.addWidget(self.search)
        content.addLayout(head)
        content.addWidget(label("支持 .ttf / .otf / .ttc；字体文件只保存在模板路径中，不会上传。", MUTED, 12))

        body = row(gap=12)
        content.addLayout(body, 1)
        self.list = QListWidget()
        self.list.setMinimumWidth(270)
        body.addWidget(self.list, 1)
        right = layout(gap=8)
        body.addLayout(right, 1)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumHeight(170)
        self.preview.setStyleSheet("background:#0c1018;border:1px solid #222a38;border-radius:8px;")
        right.addWidget(self.preview)
        self.path_label = label("", MUTED, 11)
        self.path_label.setWordWrap(True)
        right.addWidget(self.path_label)
        right.addWidget(rule())
        right.addWidget(label("曲名预览", MUTED, 11))
        self.title_preview = QLabel("KrystallizeD 曲名")
        self.title_preview.setMinimumHeight(44)
        right.addWidget(self.title_preview)
        right.addWidget(label("曲师预览", MUTED, 11))
        self.artist_preview = QLabel("Artist / 曲师")
        self.artist_preview.setMinimumHeight(36)
        right.addWidget(self.artist_preview)
        right.addStretch()
        browse = row(gap=8)
        browse.addWidget(button("浏览字体文件…", self.browse, "import", kind="quiet", height=30))
        browse.addStretch()
        right.addLayout(browse)

        for path in self.font_files:
            item = QListWidgetItem(path.stem)
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            item.setToolTip(str(path))
            self.list.addItem(item)
        self.list.currentItemChanged.connect(lambda *_: self.pick_current())
        self.list.itemDoubleClicked.connect(lambda *_: self.accept())
        self.filter("")

        footer = row(gap=8)
        content.addLayout(footer)
        footer.addStretch()
        footer.addWidget(button("取消", self.reject, kind="quiet"))
        self.ok = button("使用此字体", self.accept, kind="primary")
        self.ok.setEnabled(False)
        footer.addWidget(self.ok)
        if current:
            for i in range(self.list.count()):
                item = self.list.item(i)
                if item.data(Qt.ItemDataRole.UserRole) == current:
                    self.list.setCurrentRow(i)
                    break

    def filter(self, text: str):
        query = text.strip().casefold()
        for i in range(self.list.count()):
            item = self.list.item(i)
            item.setHidden(bool(query) and query not in item.text().casefold())

    def browse(self):
        name, _ = QFileDialog.getOpenFileName(self, "选择字体文件", "", FONT_FILTER)
        if name:
            self.path = name
            self.accept()

    def pick_current(self):
        item = self.list.currentItem()
        if item is None:
            self.ok.setEnabled(False)
            return
        self.path = item.data(Qt.ItemDataRole.UserRole)
        self.ok.setEnabled(True)
        self.path_label.setText(self.path)
        self.show_preview(self.path)

    def show_preview(self, path: str):
        family = ""
        try:
            idx = QFontDatabase.addApplicationFont(path)
            families = QFontDatabase.applicationFontFamilies(idx) if idx >= 0 else []
            family = families[0] if families else ""
        except Exception:
            family = ""
        if family:
            self.title_preview.setFont(QFont(family, 22, 700))
            self.artist_preview.setFont(QFont(family, 18, 500))
        else:
            self.title_preview.setFont(QFont(self.font().family(), 22, 700))
            self.artist_preview.setFont(QFont(self.font().family(), 18, 500))
        cover = Image.new("RGB", (520, 120), "#0c1018")
        draw = ImageDraw.Draw(cover)
        try:
            font = ImageFont.truetype(path, 34)
            draw.text((12, 20), "KrystallizeD 曲名 Aa", font=font, fill="#E9EEF8")
            draw.text((12, 68), "Artist / 曲师 0123", font=font, fill="#8C97AB")
        except (OSError, ValueError, TypeError) as exc:
            draw.text((12, 40), f"字体预览失败：{exc}", fill="#FF6B81")
        self.preview.setPixmap(QPixmap.fromImage(pil_image(cover)))


class ColorFontDialog(QDialog):
    def __init__(self, host, target: str = "cover"):
        super().__init__(host)
        self.host = host
        self.fx = host.scene.fx
        self.setWindowTitle("颜色与字体")
        self.resize(820, 660)
        self.grades = {
            "cover": values(getattr(self.fx, "cover_grade", {})),
            "background": values(getattr(self.fx, "background_grade", {})),
            "motion": values(getattr(self.fx, "motion_grade", {})),
        }
        self.fonts = {
            "title_font": getattr(self.fx, "title_font", ""),
            "artist_font": getattr(self.fx, "artist_font", ""),
        }
        self.target = target if target in self.grades else "cover"
        self.updating = False
        self.sliders: dict[str, Trackbar] = {}
        self.readouts: dict[str, QLineEdit] = {}

        content = layout(self, pad=(20, 16, 20, 18), gap=9)
        head = row(gap=10)
        head.addWidget(label("颜色与字体", INK, 19, 650))
        head.addStretch()
        self.pages = Segments({"color": "颜色", "font": "字体"}, self.show_page)
        self.pages.setFixedWidth(170)
        head.addWidget(self.pages)
        content.addLayout(head)
        content.addWidget(rule())

        self.stack = QStackedWidget()
        content.addWidget(self.stack, 1)
        self.stack.addWidget(self.build_color_page())
        self.stack.addWidget(self.build_font_page())

        footer = row(gap=8)
        content.addLayout(footer)
        footer.addStretch()
        footer.addWidget(button("取消", self.reject, kind="quiet"))
        footer.addWidget(button("应用", self.apply, kind="primary"))
        self.pages.select("color")
        self.stack.setCurrentIndex(0)
        self.select_target(self.target)

    # ------------------------------------------------------------------
    def build_color_page(self):
        page = QWidget()
        box = layout(page, gap=8)
        head = row(gap=8)
        box.addLayout(head)
        self.targets = Segments(GRADE_TARGETS, self.select_target)
        self.targets.setFixedWidth(250)
        head.addWidget(self.targets)
        self.hint = label("", MUTED, 12)
        self.hint.setWordWrap(True)
        head.addWidget(self.hint, 1)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumHeight(250)
        self.preview.setStyleSheet("background:#0c1018;border:1px solid #222a38;border-radius:8px;")
        box.addWidget(self.preview, 1)

        quick = row(gap=5)
        quick.addWidget(label("通道快捷", MUTED, 11))
        for text, gains in (
            ("仅红", (1., 0., 0.)), ("仅绿", (0., 1., 0.)), ("仅蓝", (0., 0., 1.)),
            ("红+绿", (1., 1., 0.)), ("红+蓝", (1., 0., 1.)), ("绿+蓝", (0., 1., 1.)),
            ("复原通道", (1., 1., 1.)),
        ):
            quick.addWidget(button(text, lambda g=gains: self.quick_channels(g),
                                   kind="quiet", height=26))
        quick.addStretch()
        box.addLayout(quick)

        for key in DEFAULTS:
            self.slider_row(box, key)
        reset = row()
        reset.addStretch()
        reset.addWidget(button("恢复默认调色", self.reset_grade, kind="quiet", height=28))
        box.addLayout(reset)
        return page

    def slider_row(self, box, key):
        line = row(gap=7)
        box.addLayout(line)
        text = GRADE_LABELS[key]
        line.addWidget(label(text, TEXT, 12))
        slider = Trackbar(360 if key == "hue" else 200)
        slider.setMinimumWidth(260)
        line.addWidget(slider, 1)
        readout = QLineEdit()
        readout.setFixedWidth(64)
        readout.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        readout.setToolTip("点击输入数值，按回车或移出焦点应用")
        readout.setStyleSheet(
            "QLineEdit{background:#0c1018;border:1px solid #2a3344;border-radius:5px;"
            f"color:{ACCENT};padding:2px 5px;}}"
        )
        readout.editingFinished.connect(lambda k=key: self.commit_readout(k))
        line.addWidget(readout)
        reset = button("默认", lambda k=key: self.reset_key(k), kind="quiet", height=26)
        reset.setFixedWidth(44)
        reset.setToolTip("只恢复此项默认值")
        line.addWidget(reset)
        slider.valueChanged.connect(lambda value, k=key: self.slider_changed(k, value))
        self.sliders[key] = slider
        self.readouts[key] = readout

    def show_page(self, key):
        self.pages.select(key)
        self.stack.setCurrentIndex(0 if key == "color" else 1)

    def select_target(self, target):
        self.target = target if target in self.grades else "cover"
        self.targets.select(self.target)
        if self.target == "cover":
            self.hint.setText("应用于封面（含主题封面），保存进模板。")
        elif self.target == "background":
            background = getattr(self.fx, "background", "gradient")
            names = {"cover": "封面", "image": "图片", "video": "视频",
                     "gradient": "渐变"}
            self.hint.setText(f"应用于背景素材（当前：{names.get(background, background)}），保存进模板。")
        else:
            self.hint.setText("最终画面调色，会影响所有图层，保存进模板。")
        settings = self.grades[self.target]
        self.updating = True
        for key, slider in self.sliders.items():
            if key == "hue":
                slider.setValue(round(settings[key] + 180))
            else:
                slider.setValue(round(settings[key] * 100))
            self.update_readout(key)
        self.updating = False
        self.update_preview()

    def slider_changed(self, key, value):
        if self.updating:
            return
        self.grades[self.target][key] = (value - 180 if key == "hue" else value / 100)
        self.update_readout(key)
        self.update_preview()

    def update_readout(self, key):
        value = self.grades[self.target][key]
        self.readouts[key].setText(
            f"{value:+.0f}°" if key == "hue" else f"{value * 100:.0f}%")

    def commit_readout(self, key):
        """把右侧文本框里的手动输入应用到当前目标。"""
        raw = (self.readouts[key].text().strip()
               .replace("%", "").replace("°", "").replace("+", "")
               .replace(",", "."))
        try:
            number = float(raw)
        except ValueError:
            self.update_readout(key)
            return
        if key == "hue":
            value = max(-180.0, min(180.0, number))
        else:
            value = max(0.0, min(200.0, number)) / 100
        self.grades[self.target][key] = value
        self.updating = True
        self.sliders[key].setValue(round(value + 180) if key == "hue"
                                   else round(value * 100))
        self.updating = False
        self.update_readout(key)
        self.update_preview()

    def reset_key(self, key):
        """只恢复当前滑条这一项的默认值。"""
        self.grades[self.target][key] = DEFAULTS[key]
        self.updating = True
        self.sliders[key].setValue(180 if key == "hue" else 100)
        self.updating = False
        self.update_readout(key)
        self.update_preview()

    def quick_channels(self, gains):
        self.updating = True
        for key, value in zip(("r", "g", "b"), gains):
            self.grades[self.target][key] = value
            self.sliders[key].setValue(round(value * 100))
            self.update_readout(key)
        self.updating = False
        self.update_preview()

    def reset_grade(self):
        self.grades[self.target] = dict(DEFAULTS)
        self.updating = True
        for key, slider in self.sliders.items():
            slider.setValue(180 if key == "hue" else 100)
            self.update_readout(key)
        self.updating = False
        self.update_preview()

    def source_image(self):
        theme = getattr(self.fx, "theme", "prism")
        if self.target in ("cover", "background"):
            cover = self.host.song.track.cover if getattr(self.host, "song", None) else None
            if self.target == "cover":
                return cover or theme_art(theme)
            background = getattr(self.fx, "background", "gradient")
            if background == "cover":
                return cover or theme_art(theme)
            if background == "image" and self.fx.image:
                try:
                    return read_picture(self.fx.image)
                except Exception:
                    return theme_art(theme)
            if background == "video" and self.fx.image:
                return _snapshot(self.host) or cover or theme_art(theme)
            return theme_art(theme)
        return _snapshot(self.host) or theme_art(theme)

    def update_preview(self):
        self.preview.setPixmap(_preview_plate(self.source_image(), compact(self.grades[self.target])))

    # ------------------------------------------------------------------
    def build_font_page(self):
        page = QWidget()
        box = layout(page, gap=12)
        box.addWidget(label("使用电脑本地字体文件；留空则使用模板主题字体。", MUTED, 12))
        self.font_names = {}
        self.font_previews = {}
        for key, text in FONT_KEYS.items():
            box.addWidget(label(text, INK, 13, 600))
            line = row(gap=8)
            box.addLayout(line)
            name = label("", MUTED, 11)
            name.setWordWrap(True)
            self.font_names[key] = name
            choose = button("选择本地字体…", lambda k=key: self.choose_font(k), "import",
                            kind="quiet", height=30)
            line.addWidget(choose)
            line.addWidget(button("清除", lambda k=key: self.clear_font(k),
                                  kind="quiet", height=30))
            line.addWidget(name, 1)
            preview = QLabel("KrystallizeD 预览 / Preview 0123")
            preview.setMinimumHeight(54)
            preview.setStyleSheet("background:#0c1018;border:1px solid #222a38;"
                                 "border-radius:8px;padding:8px;")
            box.addWidget(preview)
            self.font_previews[key] = preview
            box.addWidget(rule())
        box.addStretch()
        self.refresh_fonts()
        return page

    def refresh_fonts(self):
        for key, path in self.fonts.items():
            self.font_names[key].setText(path or "默认主题字体")
            self.font_names[key].setToolTip(path)
            self.set_font_preview(self.font_previews[key], path)

    def set_font_preview(self, widget, path):
        font = QFont(widget.font())
        font.setPointSize(14)
        if path:
            idx = QFontDatabase.addApplicationFont(path)
            families = QFontDatabase.applicationFontFamilies(idx) if idx >= 0 else []
            if families:
                font = QFont(families[0], 14)
        widget.setFont(font)
        widget.setText("KrystallizeD 曲名 / Artist 0123")

    def choose_font(self, key):
        dialog = FontPickerDialog(self, self.fonts[key])
        try:
            if dialog.exec() and dialog.path:
                self.fonts[key] = dialog.path
                self.refresh_fonts()
        finally:
            dialog.deleteLater()

    def clear_font(self, key):
        self.fonts[key] = ""
        self.refresh_fonts()

    # ------------------------------------------------------------------
    def apply(self):
        cover = compact(self.grades["cover"])
        background = compact(self.grades["background"])
        motion = compact(self.grades["motion"])
        title = self.fonts["title_font"].strip()
        artist = self.fonts["artist_font"].strip()
        changed = (cover != compact(getattr(self.fx, "cover_grade", {}))
                   or background != compact(getattr(self.fx, "background_grade", {}))
                   or motion != compact(getattr(self.fx, "motion_grade", {}))
                   or title != getattr(self.fx, "title_font", "")
                   or artist != getattr(self.fx, "artist_font", ""))
        if changed:
            self.host.remember()
            self.fx.cover_grade = cover
            self.fx.background_grade = background
            self.fx.motion_grade = motion
            self.fx.title_font = title
            self.fx.artist_font = artist
            self.host._render_key = None
            self.host.sync()
        self.accept()


def edit_color_font(host, target: str = "cover") -> None:
    if getattr(host, "busy", False):
        return
    host.pause()
    dialog = ColorFontDialog(host, target)
    try:
        dialog.exec()
    finally:
        dialog.deleteLater()


def pick_font(parent, current: str = "") -> str | None:
    dialog = FontPickerDialog(parent, current)
    try:
        if dialog.exec():
            return dialog.path or None
    finally:
        dialog.deleteLater()
    return None


