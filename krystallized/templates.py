"""Template defaults and the editable instance share the same canvas and renderer."""
from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import Qt, QStandardPaths
from PySide6.QtWidgets import QFileDialog, QMessageBox

from .catalog import first_mix, separate
from .landscapes import LANDSCAPES, landscape
from .layout import Layout, THEMES, load_layout, save_layout, theme_preset

TEMPLATES = "KrystallizeD 模板 (*.json)"
MIX = "星轨合奏"


@dataclass(frozen=True)
class Template:
    # Never edit this snapshot directly. Undo entries can safely share it.
    name: str
    defaults: Layout


def editable(scene):
    """Promote v1–3 layouts once, without changing their global settings."""
    if scene.composition is None:
        scene.composition = separate(scene)
    return scene


def builtin(key):
    if key in LANDSCAPES:
        return Template(LANDSCAPES[key], landscape(key))
    if key == "mix":
        layout = theme_preset()
        layout.composition = first_mix()
        return Template(MIX, layout)
    return Template(THEMES[key], editable(theme_preset(key)))


@dataclass
class Workspace:
    scene: Layout
    template: Template
    selected: str
    past: list
    future: list


class TemplateCommands:
    def setup_template(self, key):
        self.template = builtin(key)
        self.scene = copy.deepcopy(self.template.defaults)
        self._workspace = None
        self.selected = ""

    @property
    def editing(self):
        return self._workspace is not None

    @property
    def templates_folder(self):
        root = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
        return Path(root) / "templates"

    def show_editor(self):
        if self.pages.currentIndex():
            self.library.generation += 1
            self.pages.setCurrentIndex(0)
            for shortcut in self.editor_shortcuts:
                shortcut.setEnabled(True)
            self.canvas.setFocus()

    def template_menu(self, mine=False):
        if self.busy:
            return
        self.pause()
        if not hasattr(self, "library"):
            from .template_library import TemplateLibrary
            self.library = TemplateLibrary(self)
            self.pages.addWidget(self.library)
        self.pages.setCurrentWidget(self.library)
        for shortcut in self.editor_shortcuts:
            shortcut.setEnabled(False)
        self.library.show_group(mine)
        self.library.cards.setFocus()

    def import_pack(self, source=None):
        from .pack_dialog import PackDialog, run_io
        from .template_pack import inspect_pack, install_pack
        if self.busy:
            return
        self.pause()
        if source is None:
            name, _ = QFileDialog.getOpenFileName(self, "导入 ZIP 模板包", "", "模板包 (*.zip)")
            if not name:
                return
            source = Path(name)
        try:
            info = run_io(self, "正在检查模板和素材…", lambda: inspect_pack(source))
            dialog = PackDialog(self, info=info)
            try:
                if not dialog.exec():
                    return
            finally:
                dialog.deleteLater()
            folder = self.templates_folder
            installed = run_io(self, "正在安装模板…", lambda: install_pack(source, folder))
            self.template_menu(mine=True)
            self.library.highlight(installed)
        except (ValueError, OSError, RuntimeError) as exc:
            QMessageBox.warning(self, "导入失败", str(exc))

    def share_template(self):
        from .pack_dialog import PackDialog, run_io
        from .studio import save_as
        from .template_library import frame_at
        from .template_pack import export_pack
        if self.busy:
            return
        self.pause()
        dialog = PackDialog(self)
        try:
            if not dialog.exec():
                return
            name = dialog.name.text().strip()
            author = dialog.author.text().strip()
            snapshot = dialog.snapshot.isChecked()
        finally:
            dialog.deleteLater()
        stem = "".join("_" if c in '<>:"/\\|?*' else c for c in name)
        path = save_as(self, "导出模板包", stem+".krystpack", ".zip", "模板包 (*.zip)")
        if not path:
            return
        scene, track = self.snapshot()
        scene.fx.safe_area_debug = False
        analysis, at = self.song.analysis, self.position

        def write():
            preview = frame_at(analysis, track, scene, at, (640, 360)) if snapshot else None
            export_pack(scene, path, name=name, author=author, preview=preview)

        try:
            run_io(self, "正在打包模板和素材…", write)
            if self.pages.currentIndex():
                self.library.hint.setText("已导出  " + path.name)
                self.library.hint.setToolTip(str(path))
            else:
                self.notify(f"已导出模板包  {path.name}")
        except (ValueError, OSError, RuntimeError) as exc:
            QMessageBox.warning(self, "导出失败", str(exc))

    def use_template(self, template):
        self.pause()
        self.remember()
        guides = self.scene.fx.safe_area_debug
        self.template = template
        self.scene = copy.deepcopy(template.defaults)
        self.scene.fx.safe_area_debug = guides
        self.selected = ""
        self.handles = False
        self.sync()

    def set_theme(self, key):
        self.use_template(builtin(key))

    def begin_template(self, blank=False):
        """Edit a private draft. Cancelling restores even the undo/redo stacks."""
        if self.busy:
            return
        self.pause()
        if self.editing:
            if blank:
                self.layer_action("blank")
            return
        self._workspace = Workspace(self.scene, self.template, self.selected, self.past, self.future)
        self.past, self.future, self.merge = [], [], (None, 0)
        if blank:
            self.scene = theme_preset()
            self.scene.fx.safe_area_debug = self._workspace.scene.fx.safe_area_debug
            self.scene.composition = []
            self.template = Template("新模板", self.output_scene())
            self.selected = ""
        else:
            self.scene = copy.deepcopy(self.scene)
        self.handles = False
        self.sync()

    def finish_template(self, apply, name=None):
        if not self.editing or self.busy:
            return
        self.pause()
        draft, selection, title = self.scene, self.selected, self.template.name
        old, self._workspace = self._workspace, None
        self.scene, self.template, self.selected = old.scene, old.template, old.selected
        self.past, self.future, self.merge = old.past, old.future, (None, 0)
        self.scene.fx.safe_area_debug = draft.fx.safe_area_debug
        if apply:
            self.remember()
            self.scene, self.selected = draft, selection
            self.template = Template(name or title, self.output_scene())
            if name is None:
                self.notify("已应用到工作区。可用「保存模板」将初始参数和图层写入文件。")
        self.handles = False
        self.sync()

    def reset_template(self):
        self.use_template(self.template)

    def initial_layer(self, layer):
        return next((n for n in self.template.defaults.composition if n.uid == layer.uid), None)

    def save_template(self):
        from .studio import save_as
        if self.busy:
            return
        try:
            folder = self.templates_folder
            folder.mkdir(parents=True, exist_ok=True)
            stem = str(folder / self.template.name)
            path = save_as(self, "保存模板", stem, ".json", TEMPLATES)
            if not path:
                return
            scene = self.output_scene()
            save_layout(scene, path)
            if self.editing:
                self.finish_template(True, path.stem)
            else:
                self.remember()
                self.template = Template(path.stem, scene)
                self.sync()
            self.notify(f"已保存并使用模板「{path.stem}」")
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "模板保存失败", str(exc))

    def load_template(self):
        name, _ = QFileDialog.getOpenFileName(self, "加载模板", "", TEMPLATES)
        if name:
            self.import_template(Path(name))

    def import_template(self, source):
        try:
            scene = editable(load_layout(source))
            scene.fx.safe_area_debug = False
            self.show_editor()
            self.use_template(Template(source.stem, scene))
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "模板加载失败", str(exc))

    def sync_mode(self):
        layers = self.scene.composition
        if not self.element():
            meter = next((e for e in layers if e.kind == "spectrum"), None)
            self.selected = meter.uid if meter else (layers[-1].uid if layers else "")
        self.template_title.setTextFormat(Qt.TextFormat.PlainText)
        self.template_title.setText(self.template.name)
        self.template_title.setToolTip(self.template.name)
        self.mode_label.setText("模板编辑" if self.editing else "工作区")
        self.edit_template.setVisible(not self.editing)
        self.apply_template.setVisible(self.editing)
        self.cancel_template.setVisible(self.editing)
        self.guides.setChecked(self.scene.fx.safe_area_debug)
        self.arrange()

    def show_scene(self, scene=True):
        self.inspector_tabs.select(scene)
        self.scene_inspector.setVisible(scene)
        self.inspector.setVisible(not scene)
        if scene:
            self.scene_inspector.sync()
            self.handles = False
            self.canvas.update()
