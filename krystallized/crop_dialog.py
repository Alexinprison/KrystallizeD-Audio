"""Non-destructive, resolution-independent framing for stills and movie clips."""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox, QPushButton, QWidget

from .background import FITS, VIDEO_EXTENSIONS, VideoFrames, frame_media, framing, placement, video_duration
from .compositor import read_picture
from .studio_widgets import ACCENT, BG, INK, MONO, MUTED, TEXT, Segments, Trackbar, button, label, layout, pil_image, row

_IMAGES = "*.png *.jpg *.jpeg *.webp *.bmp"
_VIDEO = " ".join("*" + ext for ext in VIDEO_EXTENSIONS)


def _clamp(x):
    return min(1., max(0., x))


class CropCanvas(QWidget):
    zoom = Signal(int)

    def __init__(self, image, ratio, values, image_layer=False):
        super().__init__()
        self.image, self.ratio, self.values = image, ratio, values
        self.drag = None
        self.grid = True
        self.image_layer = image_layer
        if image_layer:
            tile = QPixmap(20, 20)
            tile.fill(QColor("#303849"))
            brush = QPainter(tile)
            for corner in (0, 10):
                brush.fillRect(corner, corner, 10, 10, QColor("#444e60"))
            brush.end()
            self.checkerboard = QBrush(tile)
        self.setMinimumSize(235, 128)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip("拖动或用方向键移动取景范围。滚轮缩放，双击居中。")

    def frame(self):
        width = max(1, min(self.width()-32, (self.height()-32)*self.ratio))
        height = width / self.ratio
        return QRectF((self.width()-width)/2, (self.height()-height)/2, width, height)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(BG))
        p.drawRoundedRect(self.rect(), 9, 9)
        frame = self.frame()
        size = max(1, round(frame.width())), max(1, round(frame.height()))
        if self.image_layer:
            p.fillRect(frame, self.checkerboard)
            tile = frame_media(self.image, size, **self.values, preserve_alpha=True)
            data = tile.tobytes()
            p.drawImage(frame, QImage(data, *size, size[0]*4, QImage.Format.Format_RGBA8888))
        else:
            p.drawImage(frame, pil_image(frame_media(self.image, size, **self.values)))
        if self.grid:
            p.setPen(QPen(QColor(255,255,255,88), 1.))
            for f in (1/3,2/3):
                x, y = frame.x()+f*frame.width(), frame.y()+f*frame.height()
                p.drawLine(QPointF(x,frame.top()), QPointF(x,frame.bottom()))
                p.drawLine(QPointF(frame.left(),y), QPointF(frame.right(),y))
        p.setPen(QPen(QColor(ACCENT), 2.))
        edge = min(16., frame.width()/5, frame.height()/5)
        for x,dx in ((frame.left(),edge),(frame.right(),-edge)):
            for y,dy in ((frame.top(),edge),(frame.bottom(),-edge)):
                p.drawPolyline([QPointF(x,y+dy), QPointF(x,y), QPointF(x+dx,y)])
        p.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.frame().contains(event.position()):
            self.drag = (event.position(), self.values.copy())
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.drag:
            f = self.frame()
            start, v = self.drag
            delta = event.position() - start
            _, _, dx, dy = placement(self.image.size, (f.width(), f.height()), v["media_fit"], v["media_zoom"])
            for axis, freedom, motion in (("media_x", dx, delta.x()), ("media_y", dy, delta.y())):
                if abs(freedom) >= .5:
                    self.values[axis] = _clamp(v[axis] + motion/freedom)
            self.update()

    def mouseReleaseEvent(self, event):
        self.drag = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mouseDoubleClickEvent(self, event):
        self.values.update(media_x=.5, media_y=.5)
        self.update()

    def wheelEvent(self, event):
        self.zoom.emit(round(100*self.values["media_zoom"]*1.08**(event.angleDelta().y()/120)))
        event.accept()

    def keyPressEvent(self, event):
        moves = {Qt.Key.Key_Left: ("media_x", -1), Qt.Key.Key_Right: ("media_x", 1),
                 Qt.Key.Key_Up: ("media_y", -1), Qt.Key.Key_Down: ("media_y", 1)}
        if event.key() in moves:
            axis, step = moves[event.key()]
            self.values[axis] = _clamp(self.values[axis] + .02*step)
            self.update()
        else:
            super().keyPressEvent(event)


class CropDialog(QDialog):
    def __init__(self, parent, path, kind, ratio=16/9, current=None, position=0.,
                 *, image=None, image_layer=False):
        super().__init__(parent)
        self.path, self.kind = path, kind
        self.values = framing(current) if current else dict(media_fit="fill",media_x=.5,media_y=.5,media_zoom=1.)
        title = "裁切封面" if kind == "cover" else "图片取景" if image_layer else "背景取景"
        self.setWindowTitle(title)
        screen = self.screen().availableGeometry()
        width, height = (580, 652) if kind == "cover" else (800, 672)
        self.resize(min(width, screen.width()-32), min(height, screen.height()-62))
        content = layout(self, pad=(20,16,20,18), gap=9)
        head = row(gap=10)
        head.addWidget(label(title, INK, 19, 650))
        head.addStretch()
        self.fit = Segments(FITS, self.set_fit)
        self.fit.setFixedWidth(232)
        self.fit.select(self.values["media_fit"])
        head.addWidget(self.fit)
        content.addLayout(head)
        self.frames = VideoFrames((500,320))
        if kind == "video":
            self.duration = video_duration(path) / 1e6
            at = position % self.duration
            image = self.frames.frame(path, at)
        elif image is None:
            image = read_picture(path)
        self.preview = CropCanvas(image, ratio, self.values, image_layer)
        content.addWidget(self.preview, 1)
        info = row(gap=10)
        caption = label("", TEXT, 12)
        caption.setText(caption.fontMetrics().elidedText(path.name, Qt.TextElideMode.ElideMiddle, 245))
        caption.setToolTip(str(path))
        info.addWidget(caption)
        info.addStretch()
        dims = "16 : 9" if math.isclose(ratio,16/9) else f"{ratio:.2f} : 1"
        if kind == "cover":
            dims = "1 : 1"
        info.addWidget(label(dims, ACCENT, 12, 600, MONO))
        grid = button("三分线", self.toggle_grid, kind="quiet", height=26)
        grid.setCheckable(True)
        grid.setChecked(True)
        info.addWidget(grid)
        content.addLayout(info)
        zoom = row(gap=12)
        zoom.addWidget(label("缩放", TEXT, 12))
        self.scale = Trackbar(400)
        self.scale.setMinimum(100)
        self.scale.setValue(round(self.values["media_zoom"]*100))
        zoom.addWidget(self.scale, 1)
        self.percent = label("", ACCENT, 13, 600, MONO)
        self.percent.setMinimumWidth(48)
        zoom.addWidget(self.percent)
        self.scale.valueChanged.connect(self.set_zoom)
        self.scale.reset.connect(lambda: self.scale.setValue(100))
        self.preview.zoom.connect(self.scale.setValue)
        self.set_zoom(self.scale.value())
        content.addLayout(zoom)
        if kind == "video":
            playhead = row(gap=12)
            playhead.addWidget(label("选帧", TEXT, 12))
            self.seek = Trackbar(10000)
            self.seek.setValue(round(10000*at/self.duration))
            playhead.addWidget(self.seek, 1)
            self.stamp = label(f"{at:.2f} s", TEXT, 12, family=MONO)
            self.stamp.setMinimumWidth(72)
            playhead.addWidget(self.stamp)
            content.addLayout(playhead)
            self.timer = QTimer(self, singleShot=True, interval=85)
            self.seek.valueChanged.connect(self.queue_frame)
            self.timer.timeout.connect(self.show_frame)
            content.addWidget(label("选帧只影响取景预览。视频从歌曲开头静音循环，导出保留原曲。", MUTED, 12))
        self.hint = label("", TEXT, 12)
        self.hint.setWordWrap(True)
        content.addWidget(self.hint)
        self.show_hint()
        actions = row(gap=8)
        actions.addWidget(button("重置取景", self.reset, "reset", kind="quiet", size=15))
        actions.addStretch()
        actions.addWidget(button("取消", self.reject, kind="quiet"))
        self.confirm = button("应用封面" if kind == "cover" else "应用取景", self.accept, kind="primary")
        self.confirm.setDefault(True)
        actions.addWidget(self.confirm)
        content.addLayout(actions)
        for action in self.findChildren(QPushButton):
            action.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def queue_frame(self, value):
        self.stamp.setText(f"{self.duration*value/10000:.2f} s")
        self.timer.start()

    def show_frame(self):
        try:
            t = min(self.duration-.000001, self.duration*self.seek.value()/10000)
            self.preview.image = self.frames.frame(self.path, t)
            self.preview.update()
        except (ValueError, OSError) as exc:
            self.hint.setText(str(exc))

    def set_fit(self, fit):
        self.values["media_fit"] = fit
        self.fit.select(fit)
        self.reset()
        self.show_hint()

    def show_hint(self):
        mode = "保留全图，空白处以柔焦画面延伸。" if self.values["media_fit"] == "fit" else "等比填满画面，超出边缘的部分会裁掉。"
        if self.preview.image_layer:
            mode = "棋盘格表示透明区域，不会出现在导出画面中。"
        elif self.kind == "cover":
            mode += "原图保持不变。"
        self.hint.setText(mode + "拖动平移，滚轮缩放，双击居中。")

    def set_zoom(self, value):
        self.values["media_zoom"] = value / 100
        self.percent.setText(f"{value}%")
        self.preview.update()

    def reset(self):
        self.values.update(media_x=.5, media_y=.5)
        self.scale.setValue(100)
        self.preview.update()

    def toggle_grid(self):
        self.preview.grid = not self.preview.grid
        self.preview.update()

    def done(self, result):
        if self.kind == "video":
            self.timer.stop()
        self.frames.close()
        super().done(result)


def pick_background(host, kind=None, *, current=None, path=None, ratio=16/9, image_layer=False):
    """No project mutations until the user confirms the non-destructive crop."""
    host.pause()
    image_layer = image_layer or getattr(current, "kind", None) == "image"
    if current:
        path = Path(current.image)
    if not path:
        patterns = {"image": f"图片 ({_IMAGES})", "video": f"视频 ({_VIDEO})",
                    None: f"图片与视频 ({_IMAGES} {_VIDEO});;图片 ({_IMAGES});;视频 ({_VIDEO})"}
        title = "导入图片" if image_layer else "导入背景素材"
        name, _ = QFileDialog.getOpenFileName(host, title, "", patterns[kind])
        if not name:
            return None
        path = Path(name)
    path = path.resolve()
    mode = "video" if path.suffix.lower() in VIDEO_EXTENSIONS else "image"
    try:
        dialog = CropDialog(host, path, mode, ratio, current, host.position, image_layer=image_layer)
        try:
            if dialog.exec():
                return mode, path, dialog.values
        finally:
            dialog.deleteLater()
    except (OSError, ValueError, RuntimeError, Image.DecompressionBombError) as exc:
        QMessageBox.warning(host, "图片无法读取" if image_layer else "背景素材无法读取", str(exc))
    return None
