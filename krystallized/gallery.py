"""Browse one family of reusable layers without changing the open composition."""
from __future__ import annotations

from dataclasses import replace
import os
from pathlib import Path
import re
import shutil
from uuid import uuid4

from PIL import Image
from PySide6.QtCore import Qt, QSize, QRectF, QPointF, QTimer
from PySide6.QtGui import QColor, QPen, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFileDialog, QLineEdit, QListWidget, QListWidgetItem,
    QMessageBox, QStackedWidget, QStyle, QStyledItemDelegate,
)

from .background import VIDEO_EXTENSIONS, video_duration
from .catalog import load_look, recipes, save_look
from .composition import KINDS, STYLES
from .studio_widgets import (
    ACCENT, BG, DECK, INK, MUTED, Segments, button, font, icon,
    label, layout, panel, pil_image, row, rule,
)

_FILTER = "组件预设 (*.json)"
_SQUARE = {"radial", "orbit", "disc", "ring", "ticks", "star", "polygon", "diamond", "octagon"}
_INVALID = (ValueError, OSError, RecursionError, Image.DecompressionBombError)


def store_look(folder, layer, name, *, _assets="assets") -> Path:
    """Keep a private copy of each image or video when moving the preset tree."""
    folder = Path(folder)
    copy = None
    if layer.image:
        source = Path(layer.image).expanduser()
        suffix = source.suffix.lower()
        if layer.kind == "background" and layer.style != "image" and suffix in VIDEO_EXTENSIONS:
            video_duration(source)
        else:
            with Image.open(source) as img:
                suffix = {"JPEG": ".jpg", "WEBP": ".webp", "PNG": ".png",
                          "BMP": ".bmp", "GIF": ".gif", "TIFF": ".tif"}.get(img.format, ".img")
                img.verify()
        dest = folder/_assets
        dest.mkdir(exist_ok=True, parents=True)
        if dest.is_symlink():
            raise ValueError("请选择不含链接的资源目录。")
        path = dest/(uuid4().hex+suffix)
        with source.open("rb") as src, path.open("xb") as out:
            try:
                shutil.copyfileobj(src, out)
            except BaseException:
                out.close()
                path.unlink(missing_ok=True)
                raise
        copy = path
        layer = replace(layer, image=str(path.resolve()))
    try:
        return save_look(folder, layer, name)
    except BaseException:
        if copy:
            copy.unlink(missing_ok=True)
        raise


def _export(path, layer):
    """Write a JSON package and optional sibling asset folder using relative paths."""
    if path.suffix.lower() != ".json":
        raise ValueError("请使用 .json 扩展名。")
    if layer.image and path.exists() and path.samefile(layer.image):
        raise ValueError("不能覆盖预设使用的素材。")
    temp = store_look(path.parent, layer, layer.name, _assets=path.stem+".assets")
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


class _DimensionBox(QCheckBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        if self.isChecked():
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(QColor(BG), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            y = self.height()*.5
            p.drawLine(QPointF(4, y), QPointF(7, y+3))
            p.drawLine(QPointF(7, y+3), QPointF(13, y-3))
            p.end()


class _Cards(QListWidget):
    def __init__(self):
        super().__init__()
        self.setViewMode(self.ViewMode.IconMode)
        self.setMovement(self.Movement.Static)
        self.setResizeMode(self.ResizeMode.Adjust)
        self.setSelectionMode(self.SelectionMode.SingleSelection)
        self.setVerticalScrollMode(self.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("QListWidget{border:0; background:transparent; padding:0;}")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Reserve the scrollbar gutter even before Qt has laid out the grid.
        # Otherwise showing the bar can change the column count recursively.
        width = max(1, self.width()-9)
        cols = max(2, min(6, width//179))
        w = width//cols
        self.setGridSize(QSize(w, round((w-12)*9/16)+52))


class _Delegate(QStyledItemDelegate):
    def __init__(self, dialog):
        super().__init__(dialog.cards)
        self.gallery = dialog

    def sizeHint(self, option, index):
        return self.gallery.cards.gridSize()

    def paint(self, p, option, index):
        dialog = self.gallery
        row_id = index.data(Qt.ItemDataRole.UserRole)
        layer, path = dialog.entries[row_id]
        image = dialog.images.get(layer.uid)
        chosen = option.state & QStyle.StateFlag.State_Selected
        hover = option.state & QStyle.StateFlag.State_MouseOver
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        card = QRectF(option.rect).adjusted(6, 6, -6, -6)
        w = card.width()
        p.translate(card.topLeft())
        card.moveTopLeft(QPointF(0, 0))
        preview = QRectF(0, 0, w, card.height()-40)
        clip = QPainterPath()
        clip.addRoundedRect(card, 9, 9)
        p.setClipPath(clip)
        p.fillRect(card, QColor("#183339" if chosen else "#1e2838" if hover else DECK))
        p.fillRect(preview, QColor(BG))
        if image is not None:
            p.drawImage(preview, image)
        else:
            p.setFont(font(12))
            p.setPen(QColor(MUTED))
            tip = "素材不可用" if layer.uid in dialog.errors else "···"
            p.drawText(preview, Qt.AlignmentFlag.AlignCenter, tip)
        p.setPen(Qt.PenStyle.NoPen)
        if chosen:
            p.setBrush(QColor(ACCENT))
            p.drawEllipse(QPointF(w-19, 19), 10, 10)
            p.setPen(QPen(QColor(BG), 2., Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(w-23, 19), QPointF(w-20, 22))
            p.drawLine(QPointF(w-20, 22), QPointF(w-15, 16))
        p.setPen(QColor(ACCENT if chosen else INK))
        p.setFont(font(13, 600))
        title = p.fontMetrics().elidedText(layer.name, Qt.TextElideMode.ElideRight, int(w-60))
        p.drawText(QRectF(12, preview.bottom(), w-58, 40),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, title)
        # Reflect both editable endpoints, including on monochromatic artwork.
        p.setPen(QPen(QColor("#2d394b"), 1))
        for offset, color in ((31, layer.color), (17, layer.color2)):
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(w-offset, preview.bottom()+20), 5.5, 5.5)
        p.setClipping(False)
        color = ACCENT if chosen else "#50617b" if hover else "#263043"
        p.setPen(QPen(QColor(color), 1.65 if chosen else 1.))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(card, 9, 9)
        p.restore()


class Gallery(QDialog):
    """Select a component or replace the appearance of an existing layer."""

    def __init__(self, host, kind, current=None, folder=Path.home()/".krystallized"/"looks"):
        super().__init__(host)
        self.host, self.kind, self.current = host, kind, current
        self.folder = Path(folder)
        self.choice = None
        self.resize_to_fit = self.is_user = False
        self.builtins = [(look, None) for look in recipes(kind)]
        self.entries = self.builtins.copy()
        self.images, self.errors = {}, set()
        self.renderer = None
        self.pending = QTimer(self)
        self.pending.setSingleShot(True)
        self.pending.timeout.connect(self._next)
        self.setWindowTitle(KINDS[kind]+"预设")
        self.setMinimumSize(620, 330)
        available = host.screen().availableGeometry()
        w = min(888, available.width()-52)
        rows = (len(self.builtins)-1)//max(2, (w-35)//179)+1
        self.resize(w, min(152+168*rows, available.height()-75))
        outer = layout(self)
        top = row(pad=(23, 16, 19, 15), gap=8)
        outer.addLayout(top)
        mark = label("")
        mark.setPixmap(icon("template", ACCENT, 21).pixmap(QSize(21, 21), self.devicePixelRatioF()))
        top.addWidget(mark)
        top.addWidget(label(KINDS[kind]+"预设", INK, 17, 650))
        top.addSpacing(10)
        self.tabs = Segments({False: "内置", True: "我的预设"}, self._switch)
        self.tabs.setFixedWidth(205)
        top.addWidget(self.tabs)
        top.addStretch()
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索名称或样式")
        self.search.setFixedSize(140, 32)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._refresh)
        top.addWidget(self.search)
        top.addWidget(button("导入", self._import_file, "import", "导入单个组件预设", height=32, size=16))
        self.export_btn = button("导出", self._export_file, "export", "导出单个组件预设", height=32, size=16)
        top.addWidget(self.export_btn)
        outer.addWidget(rule())
        middle = panel(BG)
        outer.addWidget(middle, 1)
        self.deck = QStackedWidget()
        layout(middle, pad=(13, 11, 13, 11)).addWidget(self.deck)
        self.cards = _Cards()
        self.cards.setItemDelegate(_Delegate(self))
        self.cards.currentRowChanged.connect(self._select)
        self.cards.itemDoubleClicked.connect(self._pick)
        self.deck.addWidget(self.cards)
        self.empty = label("", MUTED, 13)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        self.deck.addWidget(self.empty)
        outer.addWidget(rule())
        foot = row(pad=(23, 14, 20, 14), gap=10)
        outer.addLayout(foot)
        self.note = label("", MUTED, 12)
        self.note.setMinimumWidth(40)
        self.note.setWordWrap(True)
        foot.addWidget(self.note, 1)
        self.delete_btn = button("删除", self._delete, tip="从我的预设中删除", height=31)
        self.delete_btn.setStyleSheet("QPushButton {color:#ff998b;} QPushButton:disabled {color:#505867;}")
        foot.addWidget(self.delete_btn)
        self.resize_box = _DimensionBox("使用预设尺寸")
        self.resize_box.setCursor(Qt.CursorShape.PointingHandCursor)
        self.resize_box.setVisible(current is not None)
        self.resize_box.setToolTip("使用预设的宽高，保留图层位置、旋转和缩放")
        self.resize_box.setFont(font(12))
        self.resize_box.setStyleSheet("""
            QCheckBox {spacing:7px; color:#dae7f4;}
            QCheckBox:disabled {color:#586479;}
            QCheckBox::indicator {border:1px solid #506078; background:#11151e;
                                  border-radius:4px; width:15px; height:15px;}
            QCheckBox::indicator:hover {border-color:#65f2d6;}
            QCheckBox::indicator:checked {background:#65f2d6; border-color:#65f2d6;}
        """)
        self.resize_box.toggled.connect(self._dimensions)
        foot.addWidget(self.resize_box)
        foot.addSpacing(8)
        foot.addWidget(button("取消", self.reject, kind="quiet"))
        self.confirm = button("应用预设" if current else "添加图层", self._pick, kind="primary")
        self.confirm.setDefault(True)
        foot.addWidget(self.confirm)
        self._load()
        self._switch(False)
        self.cards.setFocus()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.search.setVisible(self.width() >= 750)
        if self.search.isHidden():
            self.search.clear()

    def done(self, result):
        self.pending.stop()
        # A modal dialog can remain owned by its parent after exec().
        self.renderer = None
        self.images.clear()
        super().done(result)

    def _load(self):
        self.entries = self.builtins.copy()
        self.unavailable = False
        try:
            for path in self.folder.glob("*.json"):
                if path.is_symlink():
                    continue
                try:
                    layer = load_look(path)
                except _INVALID:
                    self.unavailable = True
                    continue
                if layer.kind == self.kind:
                    self.entries.append((layer, path))
        except OSError:
            self.unavailable = True
        self.tabs.buttons[False].setText(f"内置   {len(self.builtins)}")
        self.tabs.buttons[True].setText(f"我的预设   {len(self.entries)-len(self.builtins)}")

    def _switch(self, mine):
        self.tabs.select(mine)
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self._refresh()

    def _refresh(self, *_args, preferred=None):
        self.pending.stop()
        query = self.search.text().strip().casefold()
        self.cards.blockSignals(True)
        self.cards.clear()
        mine = self.tabs.buttons[True].isChecked()
        self.delete_btn.setVisible(mine)
        initial = 0
        for index, (item, path) in enumerate(self.entries):
            if mine != bool(path):
                continue
            desc = STYLES[self.kind][item.style]
            if query and query not in (item.name+" "+desc).casefold():
                continue
            if ((preferred and path == preferred) or
                    (not preferred and self.current and item.name == self.current.name)):
                initial = self.cards.count()
            card = QListWidgetItem(item.name)
            card.setData(Qt.ItemDataRole.UserRole, index)
            card.setToolTip(f"{item.name}   ·   {desc}\n双击应用")
            self.cards.addItem(card)
        self.cards.blockSignals(False)
        if self.cards.count():
            self.deck.setCurrentWidget(self.cards)
            self.cards.setCurrentRow(initial)
            self.cards.scrollToItem(self.cards.currentItem())
            self.pending.start(0)
        else:
            if query:
                empty = "没有匹配的"+KINDS[self.kind]+"预设"
            elif self.unavailable:
                empty = "未找到可用的预设，请检查文件及关联素材。"
            else:
                empty = "还没有保存的"+KINDS[self.kind]+"预设。\n在属性面板保存单个组件，或从本地导入。"
            self.empty.setText(empty)
            self.deck.setCurrentWidget(self.empty)
            self._select(-1)

    def _next(self):
        """Render one thumbnail per tick, in view order. Yield to navigation."""
        for row_id in range(self.cards.count()):
            card = self.cards.item(row_id)
            layer, path = self.entries[card.data(Qt.ItemDataRole.UserRole)]
            uid = layer.uid
            if uid in self.images or uid in self.errors:
                continue
            if self.current and self.current.image and not path and layer.kind == "image":
                layer = replace(layer, image=self.current.image)
            try:
                if self.renderer is None:
                    from .compositor import Compositor
                    self.renderer = Compositor(self.host.song.analysis, self.host.song.track,
                                               (320, 180), self.host.duration)
                self.images[uid] = pil_image(self.renderer.thumbnail(layer))
            except (OSError, ValueError, RuntimeError, Image.DecompressionBombError) as exc:
                self.errors.add(uid)
                card.setToolTip(str(exc))
            self.cards.viewport().update(self.cards.visualItemRect(card))
            self.pending.start(3)
            return

    def _select(self, row_id):
        selected = self.cards.item(row_id) if row_id >= 0 else None
        self.confirm.setEnabled(bool(selected))
        self.export_btn.setEnabled(bool(selected))
        self.delete_btn.setEnabled(bool(selected))
        self.resize_box.setEnabled(bool(selected))
        if not selected:
            self.choice, self.is_user = None, False
            self.resize_box.setChecked(False)
            self.note.setText("")
            return
        self.choice, path = self.entries[selected.data(Qt.ItemDataRole.UserRole)]
        self.is_user = path is not None
        if self.current:
            # Preserve a deliberately stretched layer unless moving between
            # a strip and a circular shape. Users can override this suggestion.
            crossing = (self.choice.style in _SQUARE) != (self.current.style in _SQUARE)
            self.resize_box.setChecked(crossing)
        self._dimensions()

    def _dimensions(self):
        if self.choice is None:
            return
        self.resize_to_fit = self.resize_box.isChecked()
        desc = STYLES[self.kind][self.choice.style]
        mode = "双击添加" if not self.current else "保留现有尺寸"
        if self.current and self.resize_to_fit:
            mode = "使用新尺寸"
        self.note.setText(desc+"   ·   "+mode)

    def _pick(self, *_args):
        if self.choice is not None:
            self.accept()

    def _import_file(self):
        name, _ = QFileDialog.getOpenFileName(self, "导入组件预设", "", _FILTER)
        if not name:
            return
        try:
            layer = load_look(Path(name))
            if layer.kind != self.kind:
                raise ValueError(f"这是{KINDS[layer.kind]}预设，请打开相应的预设库导入。")
            path = store_look(self.folder, layer, layer.name)
        except _INVALID as exc:
            QMessageBox.warning(self, "无法导入预设", str(exc))
            return
        self._load()
        self.tabs.select(True)
        self.search.clear()
        self._refresh(preferred=path)

    def _export_file(self):
        if self.choice is None:
            return
        title = re.sub(r'[<>:"/\\|?*\x00-\x1F]', '_', self.choice.name)[:60] or "组件"
        name, _ = QFileDialog.getSaveFileName(self, "导出组件预设", title+".json", _FILTER)
        if not name:
            return
        path = Path(name)
        if not path.suffix:
            path = path.with_suffix(".json")
            if path.exists() and QMessageBox.question(self, "导出预设", f"覆盖已有文件 {path.name}？") != QMessageBox.StandardButton.Yes:
                return
        try:
            _export(path, self.choice)
        except _INVALID as exc:
            QMessageBox.warning(self, "无法导出预设", str(exc))
            return
        self.note.setText("已导出。分享时请附上同名 .assets 文件夹。" if self.choice.image else "已导出预设")

    def _delete(self):
        card = self.cards.currentItem()
        if not card:
            return
        item, path = self.entries[card.data(Qt.ItemDataRole.UserRole)]
        if not path:
            return
        prompt = QMessageBox(self)
        prompt.setWindowTitle("删除预设")
        prompt.setTextFormat(Qt.TextFormat.PlainText)
        prompt.setText("删除我的预设「"+item.name+"」？")
        prompt.setInformativeText("已添加到画布中的图层会保留。")
        prompt.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        prompt.setDefaultButton(QMessageBox.StandardButton.No)
        if prompt.exec() != QMessageBox.StandardButton.Yes:
            return
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            QMessageBox.warning(self, "无法删除预设", str(exc))
            return
        self._load()
        self._refresh()
