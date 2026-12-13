"""In-window template browser. Preview cards use the editor's own song and renderer."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, QRectF, QSize, Signal, Slot
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QImage
from PySide6.QtWidgets import (
    QListView, QListWidget, QListWidgetItem, QLineEdit, QSizePolicy, QStyle,
    QStyledItemDelegate, QWidget,
)

from .render import Renderer
from .studio_widgets import (
    ACCENT, DECK, INK, MUTED, RULE, TEXT, Segments, button, draw_symbol,
    font, label, layout, pil_image, row, rule,
)
from .templates import LANDSCAPES, MIX, THEMES, builtin

_SOURCE = Qt.ItemDataRole.UserRole
_IMAGE = _SOURCE + 1
_DETAIL = _SOURCE + 2


def frame_at(analysis, track, scene, seconds, size=(480, 270)):
    renderer = Renderer(analysis, track, scene, size)
    try:
        return renderer.frame(seconds)
    finally:
        renderer.close()


class _Card(QStyledItemDelegate):
    def paint(self, p, option, index):
        box = QRectF(option.rect).adjusted(7, 7, -7, -7)
        hover = option.state & (QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Selected)
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(box, 10, 10)
        p.setClipPath(path)
        p.fillPath(path, QColor("#1b2b36" if hover else DECK))
        area = box.adjusted(0, 0, 0, -44)
        photo = index.data(_IMAGE)
        if photo is not None:
            p.drawImage(area, photo)
        else:
            draw_symbol(p, "template", area.center().x()-15, area.center().y()-15, 30, MUTED)
        line = QRectF(box.left()+13, area.bottom(), box.width()-26, 44)
        p.setPen(QColor(MUTED))
        p.setFont(font(11))
        detail = index.data(_DETAIL)
        p.drawText(line, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, detail)
        line.setRight(line.right() - p.fontMetrics().horizontalAdvance(detail) - 10)
        p.setPen(QColor(ACCENT if hover else INK))
        p.setFont(font(14, 600))
        title = p.fontMetrics().elidedText(index.data(), Qt.TextElideMode.ElideRight, int(line.width()))
        p.drawText(line, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, title)
        p.setClipping(False)
        p.setPen(QPen(QColor(ACCENT if hover else RULE), 2 if hover else 1))
        p.drawPath(path)
        p.restore()


class _Grid(QListWidget):
    def __init__(self):
        super().__init__()
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setMovement(QListView.Movement.Static)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setMouseTracking(True)
        self.setItemDelegate(_Card(self))
        self.setStyleSheet("QListWidget{background:transparent; padding:0; border:0;}")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_cards()

    def fit_cards(self):
        width = self.viewport().width()
        cols = max(1, min(5, width // 235))
        w = max(100, (width-1) // cols)
        size = QSize(w, round((w-14)*9/16)+58)
        if size != self.gridSize():
            self.setGridSize(size)
        for i in range(self.count()):
            if self.item(i).sizeHint() != size:
                self.item(i).setSizeHint(size)
        self.doItemsLayout()


class TemplateLibrary(QWidget):
    """Only queue one thumbnail at a time so returning to the canvas stays fast."""
    ready = Signal(int, int, object)

    def __init__(self, host):
        super().__init__()
        self.host = host
        self.setObjectName("templateLibrary")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("QWidget#templateLibrary {background:#0b0e14;}")
        self.generation = 0
        # A completed future can run its callback on the GUI thread. Yield
        # between cards so a large local library never recurses through them.
        self.ready.connect(self._receive, Qt.ConnectionType.QueuedConnection)
        body = layout(self, pad=(22, 17, 18, 12), gap=11)
        header = row(gap=9)
        header.addWidget(button("返回编辑器", host.show_editor, tip="返回编辑器  Esc", kind="quiet"))
        header.addSpacing(6)
        header.addWidget(label("模板库", INK, 21, 700))
        header.addStretch()
        header.addWidget(button("从文件加载模板…", host.load_template, "import", size=15))
        header.addWidget(button("导入 ZIP", host.import_pack, "template", "安装模板包  Ctrl+Shift+I", size=15))
        header.addWidget(button("导出模板包", host.share_template, "export", "分享当前画布  Ctrl+Shift+E", size=15))
        header.addWidget(button("新建空白模板", self.blank, kind="primary"))
        body.addLayout(header)
        body.addWidget(rule())
        controls = row(gap=14)
        self.tabs = Segments({False:"内置模板", True:"我的模板"}, self.show_group)
        self.tabs.setFixedWidth(212)
        controls.addWidget(self.tabs)
        self.hint = label("", TEXT, 12)
        self.hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        controls.addWidget(self.hint, 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索模板")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedSize(196, 33)
        self.search.textChanged.connect(self.filter_cards)
        controls.addWidget(self.search)
        body.addLayout(controls)
        self.cards = _Grid()
        self.cards.itemClicked.connect(self.pick)
        self.cards.itemActivated.connect(self.pick)
        body.addWidget(self.cards, 1)
        self.empty = label("", MUTED, 14)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.addWidget(self.empty, 1)
        self.mine = False

    def blank(self):
        self.host.show_editor()
        self.host.begin_template(blank=True)

    def show_group(self, mine):
        self.generation += 1
        self.mine = mine
        self.tabs.select(mine)
        self.cards.clear()
        self.search.clear()
        song = self.host.song
        if mine:
            folder = self.host.templates_folder
            files = sorted(folder.glob("*.json"), key=lambda f: f.name.casefold())
            entries = [(f, f.stem, "本地") for f in files]
            self.hint.setText(f"共 {len(files)} 个模板  ·  选中后应用到当前歌曲")
            self.hint.setToolTip(str(folder))
        else:
            entries = [("mix", MIX, "自由组合")]
            entries += [(k, v, "景观") for k, v in LANDSCAPES.items()]
            entries += [(k, v, "主题") for k, v in THEMES.items()]
            t = self.host.position
            if t < 1.5 or t > self.host.duration-1:
                t = min(6.05, self.host.duration*.5)
            self.at = t
            caption = f"预览  {int(t)//60:02}:{int(t)%60:02}   ·   {song.track.title}"
            self.hint.setText(self.hint.fontMetrics().elidedText(caption, Qt.TextElideMode.ElideRight, 314))
            self.hint.setToolTip(caption)
        for source, name, kind in entries:
            item = QListWidgetItem(name)
            item.setData(_SOURCE, source)
            item.setData(_DETAIL, kind)
            item.setToolTip(name)
            self.cards.addItem(item)
        self.filter_cards()
        self.cards.fit_cards()
        self.cards.scrollToTop()
        self._request(0)

    def filter_cards(self):
        query = self.search.text().strip().casefold()
        count = 0
        for i in range(self.cards.count()):
            item = self.cards.item(i)
            hide = query not in item.text().casefold()
            item.setHidden(hide)
            count += not hide
        self.cards.setVisible(bool(count))
        self.cards.doItemsLayout()
        self.empty.setVisible(not count)
        self.empty.setText("没有匹配的模板" if query else "按 Ctrl+S 保存到默认目录，或导入 ZIP 模板包。")

    def pick(self, item):
        if not self.isVisible():
            return
        source = item.data(_SOURCE)
        if isinstance(source, Path):
            self.host.import_template(source)
        else:
            self.host.show_editor()
            self.host.set_theme(source)

    def _request(self, index):
        if self.host.closing or index >= self.cards.count():
            return
        generation = self.generation
        source = self.cards.item(index).data(_SOURCE)
        song = self.host.song
        analysis, track = song.analysis, replace(song.track)
        at = getattr(self, "at", 0.)

        def draw():
            if isinstance(source, Path):
                # Do not open external template media just to list local files.
                preview = source.with_suffix(".preview.png")
                if preview.is_file() and preview.stat().st_size <= 4*1024*1024:
                    photo = QImage(str(preview), "PNG")
                    if not photo.isNull():
                        return photo
                return None
            return pil_image(frame_at(analysis, track, builtin(source).defaults, at))

        def deliver(job):
            if not job.cancelled():
                try:
                    self.ready.emit(generation, index, None if job.exception() else job.result())
                except RuntimeError:
                    pass  # Qt has already closed the window.

        self.host.preview_pool.submit(draw).add_done_callback(deliver)

    @Slot(int, int, object)
    def _receive(self, generation, index, image):
        if generation != self.generation or self.host.closing:
            return
        if image is not None:
            self.cards.item(index).setData(_IMAGE, image)
        self._request(index+1)

    def highlight(self, installed):
        for i in range(self.cards.count()):
            item = self.cards.item(i)
            if item.data(_SOURCE) == installed:
                self.cards.setCurrentItem(item)
                self.cards.scrollToItem(item)
                break
        text = f"已安装  {installed.stem}  ·  点击使用"
        self.hint.setToolTip(text)
        self.hint.setText(self.hint.fontMetrics().elidedText(text, Qt.TextElideMode.ElideMiddle, 315))
