"""把 KrysForge 与素材裁切接进 KrystallizeD Audio 整合版。

只在这个整合副本里工作，原始源码目录不会被修改。
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import QMenu, QMessageBox, QStackedWidget

from krystallized.background import MEDIA
from krystallized.studio_widgets import button

APP_TITLE = "KrysForge 模板工坊"


def integration_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _python_env(root: Path) -> dict:
    env = os.environ.copy()
    env["KRYSTALLIZED_SRC"] = str(root)
    env.setdefault("PYTHONUTF8", "1")
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(root) + (os.pathsep + existing if existing else "")
    return env


def _check_tkinter() -> tuple[bool, str]:
    try:
        import tkinter  # noqa: F401
        return True, ""
    except Exception as exc:
        return False, str(exc)


def open_studio(studio, with_current: bool = False) -> None:
    root = integration_root()
    if not (root / "krysforge").is_dir():
        QMessageBox.warning(studio, APP_TITLE,
                            f"找不到 KrysForge 程序包：\n{root / 'krysforge'}")
        return
    ok, detail = _check_tkinter()
    if not ok:
        QMessageBox.warning(
            studio, APP_TITLE,
            "当前 Python 没有 Tkinter，模板工坊无法启动。\n\n"
            "请使用带 Tcl/Tk 的 Python 3.10+（源码版通常已包含），"
            "或安装 Python 时勾选 tcl/tk。\n\n"
            f"详细信息：{detail}")
        return
    template_path = None
    if with_current and getattr(studio, "scene", None) is not None:
        try:
            template_path = _save_current_template(studio)
        except Exception as exc:
            traceback.print_exc()
            QMessageBox.warning(
                studio, APP_TITLE,
                "当前模板无法导出为临时副本，已改为打开空白工坊。\n\n"
                f"{exc}")
    embedded = getattr(studio, "workshop_panel", None)
    if embedded is not None and hasattr(studio, "show_workshop"):
        studio.show_workshop(blank=template_path is None, template=template_path)
        if template_path is not None:
            studio.notify(f"已在模板工坊打开当前模板副本：{template_path.name}")
        else:
            studio.notify("已在新模板工坊页中打开空白画布。")
        return
    command = [sys.executable, "-m", "krysforge", "studio"]
    if template_path is not None:
        command.append(str(template_path))
    try:
        subprocess.Popen(command, cwd=str(root), env=_python_env(root))
    except OSError as exc:
        QMessageBox.warning(studio, APP_TITLE, f"无法启动模板工坊：\n{exc}")
        return
    if template_path is not None:
        studio.notify(f"已在模板工坊打开当前模板副本：{template_path.name}")
    else:
        studio.notify("正在打开 KrysForge 模板工坊…")


def _save_current_template(studio) -> Path:
    """把当前场景保存为工坊可读的 v4 模板副本，不改原模板文件。"""
    from krysforge.config import app_home
    from krysforge.pack import safe_slug
    from krystallized.layout import save_layout

    scene = studio.output_scene()
    name = "当前模板"
    template = getattr(studio, "template", None)
    if template is not None and getattr(template, "name", ""):
        name = template.name
    folder = app_home() / "bridge"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{safe_slug(name)}-{time.strftime('%Y%m%d-%H%M%S')}.json"
    save_layout(scene, path)
    return path


def open_zip_import(studio) -> None:
    if getattr(studio, "busy", False):
        return
    try:
        from krysforge.bridge import import_dialog

        import_dialog(studio)
    except Exception as exc:
        traceback.print_exc()
        QMessageBox.warning(studio, APP_TITLE, f"ZIP 导入器无法启动：\n{exc}")


def open_color_font(studio, target: str = "cover") -> None:
    if getattr(studio, "busy", False):
        return
    try:
        from .color_font import edit_color_font

        edit_color_font(studio, target)
    except Exception as exc:
        traceback.print_exc()
        QMessageBox.warning(studio, APP_TITLE, f"颜色/字体编辑器无法启动：\n{exc}")


def _crop_image_layer(studio, item, reframe: bool) -> None:
    """普通图片图层的取景。原版 set_media 会改 style，这里只写取景字段。"""
    from krystallized.crop_dialog import pick_background

    ratio = 16 * item.width / max(9 * item.height, 1e-6)
    info = pick_background(studio, "image",
                           current=item if reframe and item.image else None,
                           ratio=ratio)
    if not info:
        return
    _mode, path, values = info
    if _mode != "image":
        QMessageBox.warning(studio, APP_TITLE, "图片图层只能使用图片素材。")
        return
    studio.remember()
    item.image = str(path)
    for key, value in values.items():
        setattr(item, key, value)
    studio.sync()
    studio.notify("图片取景已更新")


def crop_background(studio, *, reframe: bool | None = None) -> None:
    """裁切场景背景或当前背景/图片图层。"""
    if getattr(studio, "busy", False):
        return
    item = None
    try:
        item = studio.element()
    except Exception:
        item = None
    if item is not None and not item.locked and item.kind == "background":
        if reframe is False:
            studio.choose_image(reframe=False)
        else:
            studio.choose_image(reframe=bool(getattr(item, "image", "")))
        studio.notify("背景取景已更新" if getattr(item, "image", "") else "已导入背景素材")
        return
    if item is not None and not item.locked and item.kind == "image":
        _crop_image_layer(studio, item, reframe is not False)
        return
    fx = studio.scene.fx
    current = fx.image if fx.background in MEDIA else ""
    if reframe is False:
        studio.change_background()
    elif current:
        studio.change_background(fx.background, reframe=True)
    else:
        studio.change_background()
    studio.notify("背景裁切已更新" if current else "已导入背景素材")


def crop_cover(studio, *, reframe: bool | None = None) -> None:
    """裁切当前封面或选择新封面再裁切。"""
    if getattr(studio, "busy", False):
        return
    if getattr(studio, "song", None) is None:
        QMessageBox.information(studio, APP_TITLE, "请先导入一首歌曲或模板。")
        return
    if reframe is None:
        reframe = studio.song.track.cover is not None
    studio.change_cover(reframe=bool(reframe))


def open_templates_folder(studio) -> None:
    try:
        folder = Path(studio.templates_folder)
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
    except Exception as exc:
        QMessageBox.warning(studio, APP_TITLE, f"无法打开模板目录：\n{exc}")


def show_about(studio) -> None:
    QMessageBox.information(
        studio, "关于整合版",
        "KrystallizeD Audio × KrysForge 整合版\n\n"
        "在原版 5.0.0 副本上加入：\n"
        "· 主编辑器内的模板库页：新建空白模板直接打开内嵌工坊\n"
        "· 模板工坊内嵌在主窗口，不再新开独立窗口\n"
        "· 工坊菜单：模板制作、ZIP 模板包导入\n"
        "· 背景图片/视频的非破坏式裁切\n"
        "· 封面图片的拖动/缩放裁切\n\n"
        f"程序目录：{integration_root()}\n"
        "原始项目目录未被修改。模板工坊需要带 Tkinter 的 Python。",
    )


def _build_menu(studio, parent) -> QMenu:
    menu = QMenu(parent)
    act = menu.addAction("打开模板工坊")
    act.triggered.connect(lambda _=False: open_studio(studio))
    act = menu.addAction("在工坊中编辑当前模板")
    act.triggered.connect(lambda _=False: open_studio(studio, with_current=True))
    menu.addSeparator()
    act = menu.addAction("从 ZIP 模板包导入…")
    act.triggered.connect(lambda _=False: open_zip_import(studio))
    menu.addAction("颜色与本地字体…").triggered.connect(
        lambda _=False: open_color_font(studio, "cover"))
    menu.addSeparator()
    crop = menu.addMenu("素材裁切")
    act = crop.addAction("裁切当前背景图…")
    act.triggered.connect(lambda _=False: crop_background(studio, reframe=True))
    act = crop.addAction("更换并裁切背景图…")
    act.triggered.connect(lambda _=False: crop_background(studio, reframe=False))
    crop.addSeparator()
    act = crop.addAction("裁切 / 更换封面图…")
    act.triggered.connect(lambda _=False: crop_cover(studio))
    act = crop.addAction("裁切当前封面…")
    act.triggered.connect(lambda _=False: crop_cover(studio, reframe=True))
    menu.addSeparator()
    menu.addAction("打开模板目录").triggered.connect(
        lambda _=False: open_templates_folder(studio))
    menu.addAction("关于整合版").triggered.connect(lambda _=False: show_about(studio))
    return menu


def _build_crop_menu(studio, parent) -> QMenu:
    menu = QMenu(parent)
    act = menu.addAction("裁切当前背景图…")
    act.triggered.connect(lambda _=False: crop_background(studio, reframe=True))
    menu.addAction("更换并裁切背景图…").triggered.connect(
        lambda _=False: crop_background(studio, reframe=False))
    menu.addSeparator()
    act = menu.addAction("裁切 / 更换封面图…")
    act.triggered.connect(lambda _=False: crop_cover(studio))
    menu.addAction("裁切当前封面…").triggered.connect(
        lambda _=False: crop_cover(studio, reframe=True))
    menu.addSeparator()
    menu.addAction("颜色与本地字体…").triggered.connect(
        lambda _=False: open_color_font(studio, "cover"))
    menu.addSeparator()
    menu.addAction("打开模板工坊").triggered.connect(lambda _=False: open_studio(studio))
    return menu


def _install_pages(studio) -> None:
    """把编辑器、模板库页和内嵌工坊页放进同一个主窗口。"""
    from .library_panel import LibraryPanel
    from .workshop_panel import WorkshopPanel

    shell = studio.takeCentralWidget()
    if shell is None:
        return
    stack = QStackedWidget(studio)
    stack.setStyleSheet("QStackedWidget{background:#0b0f16;}")
    stack.addWidget(shell)
    library = LibraryPanel(studio)
    workshop = WorkshopPanel(studio)
    stack.addWidget(library)
    stack.addWidget(workshop)
    studio.setCentralWidget(stack)
    studio.editor_shell = shell
    studio.main_stack = stack
    studio.library_panel = library
    studio.workshop_panel = workshop


def install(studio) -> None:
    """由 Studio.__init__ 末尾调用。失败只打印日志，不影响原版启动。"""
    if getattr(studio, "_krys_integrated", False):
        return
    studio._krys_integrated = True
    try:
        workshop = button("工坊", None, "template",
                          "KrysForge 模板工坊、ZIP 导入与素材裁切  Ctrl+Shift+T",
                          "quiet", height=34, size=16)
        crop_button = button("裁切", None, "cover",
                             "裁切背景图 / 封面图  Ctrl+Shift+B / C",
                             "quiet", height=34, size=16)
        layout = studio.header.layout()
        index = layout.indexOf(studio.export_button)
        if index < 0:
            index = layout.count()
        layout.insertWidget(index, workshop)
        layout.insertWidget(index + 1, crop_button)

        workshop.setMenu(_build_menu(studio, workshop))
        crop_button.setMenu(_build_crop_menu(studio, crop_button))
        studio.krys_workshop_button = workshop
        studio.krys_crop_button = crop_button
        studio.krys_workshop_menu = workshop.menu()
        studio.krys_crop_menu = crop_button.menu()
        _install_pages(studio)

        for sequence, action in (
            ("Ctrl+Shift+T", lambda: open_studio(studio)),
            ("Ctrl+Shift+I", lambda: open_zip_import(studio)),
            ("Ctrl+Shift+B", lambda: crop_background(studio, reframe=True)),
            ("Ctrl+Shift+C", lambda: crop_cover(studio)),
            ("Ctrl+Shift+K", lambda: open_color_font(studio, "cover")),
        ):
            shortcut = QShortcut(QKeySequence(sequence), studio)
            shortcut.activated.connect(action)
        studio.notify("KrysForge 已整合：模板库、内嵌工坊、裁切和调色已就绪。")
    except Exception:
        traceback.print_exc()




