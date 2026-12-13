"""可选扩展：在 KrystallizeD Audio 的模板库菜单里加入“从 ZIP 模板包导入…”。

不修改原项目文件。启动时在内存里包装 ``TemplateCommands.template_menu``，
菜单弹出后再追加一个动作；导入逻辑复用 :mod:`krysforge.pack`。
需要 PySide6（原版编辑器本身也需要）。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from . import pack as pack_mod
from .compat import EngineUnavailable, load_engine
from .config import load_settings


def _pyside():
    try:
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import (QApplication, QFileDialog, QMenu,
                                       QMessageBox)
    except ImportError as exc:
        raise RuntimeError(
            "这个扩展需要在安装了 PySide6 的 Python 中运行。\n"
            "请先安装：python -m pip install PySide6-Essentials\n"
            f"详细信息：{exc}") from exc
    return QTimer, QApplication, QFileDialog, QMenu, QMessageBox


def _active_menu(QApplication, QMenu):
    menu = QApplication.activePopupWidget()
    if isinstance(menu, QMenu):
        return menu
    for widget in QApplication.topLevelWidgets():
        if isinstance(widget, QMenu) and widget.isVisible():
            return widget
    return None


def _import_dialog(commands):
    _timer, QApplication, QFileDialog, QMenu, QMessageBox = _pyside()
    path, _ = QFileDialog.getOpenFileName(
        commands, "导入 ZIP 模板包", "",
        "KrystallizeD 模板包 (*.zip);;所有文件 (*.*)")
    if not path:
        return
    try:
        summary = pack_mod.inspect_pack(path)
    except Exception as exc:
        QMessageBox.critical(commands, "无法读取模板包", str(exc))
        return
    details = [f"名称：{summary.name}",
               f"图层：{summary.layer_count} 个"]
    if summary.author:
        details.append(f"作者：{summary.author}")
    if summary.asset_count:
        details.append(f"素材：{summary.asset_count} 个")
    if summary.description:
        details.append("")
        details.append(summary.description[:500])
    target = Path(getattr(commands, "templates_folder", None)
                  or load_settings().resolved_templates())
    details.append("")
    details.append(f"将安装到：{target}")
    answer = QMessageBox.question(
        commands, "导入 ZIP 模板包", "\n".join(details) + "\n\n现在安装吗？",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.Yes)
    if answer != QMessageBox.StandardButton.Yes:
        return
    try:
        result = pack_mod.install_pack(path, target, replace=False)
    except Exception as exc:
        QMessageBox.critical(commands, "安装失败", str(exc))
        return
    message = (f"已安装「{result.name}」。\n\n"
               f"模板文件：{result.json_path}\n\n"
               "下次打开“模板库 → 我的模板”即可看到它。")
    QMessageBox.information(commands, "导入完成", message)
    reply = QMessageBox.question(
        commands, "在工坊中编辑", "要现在用 KrysForge 模板工坊打开这个模板吗？",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No)
    if reply == QMessageBox.StandardButton.Yes:
        _open_studio(result.json_path)


def _open_studio(path: Path) -> None:
    root = Path(__file__).resolve().parent.parent
    try:
        subprocess.Popen([sys.executable, "-m", "krysforge", "studio", str(path)],
                         cwd=str(root))
    except OSError:
        pass


def import_dialog(commands) -> None:
    """供整合版或外部启动器复用的 ZIP 导入对话框。"""
    _import_dialog(commands)


def _augment_menu(commands) -> None:
    _timer, QApplication, QFileDialog, QMenu, QMessageBox = _pyside()
    menu = _active_menu(QApplication, QMenu)
    if menu is None or menu.property("krysforgeZipAction"):
        return
    menu.addSeparator()
    action = menu.addAction("从 ZIP 模板包导入…")
    action.triggered.connect(lambda: _import_dialog(commands))
    menu.setProperty("krysforgeZipAction", True)
    try:
        menu.adjustSize()
    except Exception:
        pass


def patch_template_menu(commands_class= None) -> None:
    """在内存中包装原版的模板菜单。重复调用安全。"""
    if commands_class is None:
        from krystallized.templates import TemplateCommands as commands_class
    if getattr(commands_class, "_krysforge_zip_patched", False):
        return
    original = commands_class.template_menu

    def template_menu(self):
        result = original(self)
        try:
            QTimer, *_ = _pyside()
            QTimer.singleShot(0, lambda: _augment_menu(self))
        except RuntimeError:
            pass
        return result

    commands_class.template_menu = template_menu
    commands_class._krysforge_zip_patched = True


def launch(template: str | Path | None = None) -> int:
    """启动原版编辑器，并启用 ZIP 导入菜单。"""
    QTimer, QApplication, QFileDialog, QMenu, QMessageBox = _pyside()
    settings = load_settings()
    try:
        load_engine(settings.project_dir or None)
    except EngineUnavailable as exc:
        app = QApplication.instance() or QApplication(sys.argv)
        QMessageBox.critical(None, "找不到 KrystallizeD Audio", str(exc))
        return 1
    from krystallized import templates as templates_mod

    patch_template_menu(templates_mod.TemplateCommands)
    from krystallized.studio import launch as studio_launch

    studio_launch(template)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    template = Path(args[0]) if args and not args[0].startswith("-") else None
    try:
        return launch(template)
    except RuntimeError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
