"""主编辑器内嵌的模板库页面。

不再使用弹出菜单/独立窗口；内置模板、我的模板、ZIP 导入和
“新建空白模板 → 内嵌模板工坊”都在主窗口的中央页里完成。
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QGridLayout, QLabel, QScrollArea, QSizePolicy, QWidget,
)

from krystallized.landscapes import LANDSCAPES
from krystallized.layout import THEMES
from krystallized.studio_widgets import (
    ACCENT, BG, INK, MUTED, TEXT, button, label, layout, row, rule,
)
from krystallized.templates import MIX, builtin

TEMPLATE_FILTER = "KrystallizeD 模板 (*.json);;所有文件 (*.*)"


class LibraryPanel(QWidget):
    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.setObjectName("libraryPanel")
        self.setStyleSheet(f"QWidget#libraryPanel{{background:{BG};}}")
        outer = layout(self, pad=(28, 18, 28, 20), gap=10)
        head = row(gap=12)
        outer.addLayout(head)
        mark = label("模板库", INK, 26, 700)
        head.addWidget(mark)
        head.addWidget(label("在主编辑器内选择、导入或工坊新建", MUTED, 12))
        head.addStretch()
        head.addWidget(button("返回编辑器", host.show_editor, "", kind="quiet", height=32))
        outer.addWidget(rule())

        hero = row(gap=10)
        outer.addLayout(hero)
        new_blank = button("＋  新建空白模板", self.new_blank, "",
                           "在编辑器内打开模板工坊，从空白画布开始", kind="primary", height=44)
        new_blank.setMinimumWidth(220)
        hero.addWidget(new_blank)
        load_file = button("从文件加载模板…", self.load_file, "import",
                           kind="quiet", height=44)
        load_file.setMinimumWidth(150)
        hero.addWidget(load_file)
        import_zip = button("从 ZIP 导入模板…", self.import_zip, "layers",
                            kind="quiet", height=44)
        import_zip.setMinimumWidth(150)
        hero.addWidget(import_zip)
        hero.addStretch()
        refresh = button("刷新", self.refresh, "repeat", kind="quiet", height=36)
        refresh.setMinimumWidth(80)
        hero.addWidget(refresh)
        outer.addWidget(label("新建空白模板会直接在当前编辑器内打开模板工坊，不再启动独立窗口。",
                              MUTED, 12))

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body = QWidget()
        self.body.setObjectName("libraryBody")
        self.body.setStyleSheet(f"QWidget#libraryBody{{background:{BG};}}")
        self.box = layout(self.body, pad=(0, 8, 0, 8), gap=10)
        scroll.setWidget(self.body)
        outer.addWidget(scroll, 1)

    # ------------------------------------------------------------------
    def refresh(self):
        while self.box.count():
            item = self.box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            child = item.layout()
            if child is not None:
                while child.count():
                    sub = child.takeAt(0)
                    if sub.widget() is not None:
                        sub.widget().deleteLater()

        self.box.addWidget(self.section("内置模板", "直接载入内置主题或示例"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        names = [("mix", MIX), *LANDSCAPES.items(), *THEMES.items()]
        for index, (key, name) in enumerate(names):
            card = button(name, lambda k=key: self.use_builtin(k), "template",
                          f"载入内置模板：{name}", kind="quiet", height=48)
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            grid.addWidget(card, index // 3, index % 3)
        self.box.addLayout(grid)

        self.box.addWidget(self.section("我的模板", "来自 KrystallizeD 模板目录和 ZIP 导入"))
        files = sorted(self.host.templates_folder.glob("*.json"),
                       key=lambda path: path.name.casefold())
        if files:
            grid = QGridLayout()
            grid.setHorizontalSpacing(8)
            grid.setVerticalSpacing(8)
            for index, path in enumerate(files):
                card = button(path.stem, lambda p=path: self.use_file(p), "template",
                              str(path), kind="quiet", height=46)
                card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                grid.addWidget(card, index // 3, index % 3)
            self.box.addLayout(grid)
        else:
            empty = label("还没有“我的模板”。可以新建空白模板，或从 ZIP 导入。", MUTED, 12)
            empty.setMinimumHeight(54)
            self.box.addWidget(empty)
        self.box.addStretch()

    def section(self, title, hint):
        frame = QFrame()
        line = row(frame, pad=(0, 10, 0, 2), gap=8)
        line.addWidget(label(title, INK, 15, 650))
        line.addWidget(label(hint, MUTED, 11))
        line.addStretch()
        return frame

    # ------------------------------------------------------------------
    def use_builtin(self, key):
        self.host.use_template(builtin(key))
        self.host.show_editor()

    def use_file(self, path: Path):
        self.host.import_template(path)
        self.host.show_editor()

    def new_blank(self):
        self.host.show_workshop(blank=True)

    def load_file(self):
        name, _ = QFileDialog.getOpenFileName(self, "加载模板", "", TEMPLATE_FILTER)
        if name:
            self.use_file(Path(name))

    def import_zip(self):
        from .install import open_zip_import

        open_zip_import(self.host)
        self.refresh()




