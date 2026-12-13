"""封面图片裁切。

复用原项目的非破坏式取景画布（CropCanvas）和 frame_media：
用户拖动、缩放、选择铺满/完整显示，确认后生成 1:1 的封面位图。
不写入原图文件，也不修改模板 JSON。
"""
from __future__ import annotations

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog

from krystallized.background import FITS, frame_media
from krystallized.crop_dialog import CropCanvas
from krystallized.studio_widgets import (
    ACCENT, INK, MONO, MUTED, TEXT, Segments, Trackbar, button, label, layout, row,
)

OUTPUT_SIZE = 1024


class CoverCropDialog(QDialog):
    """把任意图片裁成正方形封面。"""

    def __init__(self, parent, image: Image.Image, source: str = ""):
        super().__init__(parent)
        self.setWindowTitle("裁切封面")
        self.image = image.convert("RGB")
        self.values = dict(media_fit="fill", media_x=.5, media_y=.5, media_zoom=1.)
        screen = self.screen().availableGeometry()
        self.resize(min(780, screen.width() - 32), min(660, screen.height() - 62))

        content = layout(self, pad=(20, 16, 20, 18), gap=9)
        head = row(gap=10)
        head.addWidget(label("裁切封面", INK, 19, 650))
        head.addStretch()
        self.fit = Segments(FITS, self.set_fit)
        self.fit.setFixedWidth(220)
        self.fit.select(self.values["media_fit"])
        head.addWidget(self.fit)
        content.addLayout(head)

        content.addWidget(label(
            "拖动图片调整构图，滚轮缩放，双击居中。封面固定输出为 1:1。",
            MUTED, 12))

        self.preview = CropCanvas(self.image, 1.0, self.values)
        content.addWidget(self.preview, 1)

        info = row(gap=10)
        caption = label("", TEXT, 12)
        caption.setText(caption.fontMetrics().elidedText(
            source or "当前封面", Qt.TextElideMode.ElideMiddle, 330))
        caption.setToolTip(source)
        info.addWidget(caption)
        info.addStretch()
        info.addWidget(label(f"{OUTPUT_SIZE} × {OUTPUT_SIZE}", ACCENT, 12, 600, MONO))
        grid = button("三分线", self.toggle_grid, kind="quiet", height=26)
        grid.setCheckable(True)
        grid.setChecked(True)
        info.addWidget(grid)
        content.addLayout(info)

        zoom = row(gap=12)
        zoom.addWidget(label("缩放", TEXT, 12))
        self.scale = Trackbar(400)
        self.scale.setMinimum(100)
        self.scale.setValue(round(self.values["media_zoom"] * 100))
        zoom.addWidget(self.scale, 1)
        self.percent = label("", ACCENT, 13, 600, MONO)
        self.percent.setMinimumWidth(48)
        zoom.addWidget(self.percent)
        self.scale.valueChanged.connect(self.set_zoom)
        self.scale.reset.connect(lambda: self.scale.setValue(100))
        self.preview.zoom.connect(self.scale.setValue)
        self.set_zoom(self.scale.value())
        content.addLayout(zoom)

        hint = label(
            "裁切只影响当前工程中的封面显示，不会覆盖或删除原图。"
            "点击“应用封面”可随时撤销回原封面。",
            MUTED, 12)
        hint.setWordWrap(True)
        content.addWidget(hint)

        actions = row(gap=8)
        actions.addWidget(button("重置取景", self.reset, "reset", kind="quiet", size=15))
        actions.addStretch()
        actions.addWidget(button("取消", self.reject, kind="quiet"))
        self.confirm = button("应用封面", self.accept, kind="primary")
        self.confirm.setDefault(True)
        actions.addWidget(self.confirm)
        content.addLayout(actions)

    def set_fit(self, fit):
        self.values["media_fit"] = fit
        self.fit.select(fit)
        self.reset()

    def set_zoom(self, value):
        self.values["media_zoom"] = max(1.0, min(4.0, value / 100))
        self.percent.setText(f"{value}%")
        self.preview.update()

    def reset(self):
        self.values.update(media_x=.5, media_y=.5)
        self.scale.setValue(100)
        self.preview.update()

    def toggle_grid(self):
        self.preview.grid = not self.preview.grid
        self.preview.update()

    def cropped(self, size: int = OUTPUT_SIZE) -> Image.Image:
        return frame_media(self.image, (size, size), **self.values)


def crop_cover(parent, image: Image.Image, source: str = "") -> Image.Image | None:
    """显示裁切对话框；用户确认时返回裁切后的 PIL 图片，否则返回 None。"""
    dialog = CoverCropDialog(parent, image, source)
    try:
        if dialog.exec():
            return dialog.cropped()
    finally:
        dialog.deleteLater()
    return None
