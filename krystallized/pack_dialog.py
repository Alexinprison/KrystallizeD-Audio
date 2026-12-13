"""Confirm what a template pack shares before reading or writing the library."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QCheckBox, QDialog, QLineEdit, QProgressBar

from .studio_widgets import ACCENT, INK, TEXT, button, label, layout, row


def run_io(host, caption, function):
    """Keep the event loop responsive while a short atomic file operation finishes."""
    wait = QDialog(host)
    wait.setWindowTitle("KrystallizeD Audio")
    wait.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
    wait.setMinimumWidth(340)
    box = layout(wait, pad=20, gap=16)
    box.addWidget(label(caption))
    bar = QProgressBar()
    bar.setRange(0, 0)
    box.addWidget(bar)
    task = host.preview_pool.submit(function)
    timer = QTimer(wait)
    timer.timeout.connect(lambda: wait.accept() if task.done() else None)
    timer.start(50)
    try:
        if not task.done():
            wait.exec()
        return task.result()
    finally:
        timer.stop()
        wait.deleteLater()


class PackDialog(QDialog):
    def __init__(self, host, *, info=None):
        super().__init__(host)
        importing = info is not None
        title = "安装模板包" if importing else "导出模板包"
        self.setWindowTitle(title)
        self.setFixedWidth(472)
        box = layout(self, pad=22, gap=12)
        box.addWidget(label(title, INK, 19, 650))
        if importing:
            if info.preview:
                pixmap = QPixmap()
                if pixmap.loadFromData(info.preview, "PNG"):
                    photo = label("")
                    photo.setPixmap(pixmap.scaled(428, 240, Qt.AspectRatioMode.KeepAspectRatio,
                                                 Qt.TransformationMode.SmoothTransformation))
                    photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    box.addWidget(photo)
            title = label(info.name, ACCENT, 16, 600)
            title.setWordWrap(True)
            box.addWidget(title)
            author = label(f"作者  {info.author or '未署名'}     ·     {info.assets} 个素材", TEXT)
            author.setWordWrap(True)
            box.addWidget(author)
            note = "安装后可在「我的模板」中选用。同名模板将自动编号，当前画布保持不变。"
            if info.fonts_omitted:
                note += " 本地字体已省略，请在「调色与字体」中重新选择。"
        else:
            for key, text, value in (("name", "模板名称", host.template.name), ("author", "作者（可选）", "")):
                edit = QLineEdit(value)
                edit.setMaxLength(70)
                edit.setFixedHeight(34)
                edit.setPlaceholderText(text)
                edit.setAccessibleName(text)
                setattr(self, key, edit)
                box.addWidget(edit)
            self.snapshot = QCheckBox("附上当前画面预览（可能含曲名和封面）")
            box.addWidget(self.snapshot)
            note = ("包含图层、动效和触发音符。图片和视频原样打包，分享前请检查隐藏图层、图片元数据和视频原声。"
                    "不附带歌曲、独立鼓轨、曲目封面原图和本地字体。")
        hint = label(note, TEXT, 12)
        hint.setWordWrap(True)
        box.addWidget(hint)
        actions = row(gap=8)
        actions.addStretch()
        actions.addWidget(button("取消", self.reject, kind="quiet"))
        confirm = button("安装到我的模板" if importing else "选择保存位置", self.accept, kind="primary")
        confirm.setDefault(True)
        if not importing:
            self.name.textChanged.connect(lambda text: confirm.setEnabled(bool(text.strip())))
        actions.addWidget(confirm)
        box.addLayout(actions)
