"""KrysForge 主窗口。"""
from __future__ import annotations

import ctypes
import os
import sys
import time
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .. import pack as pack_mod
from ..compat import EngineUnavailable, load_engine
from ..config import (APP_TITLE, APP_VERSION, add_recent, load_settings,
                      save_settings)
from ..model import DocumentError, TemplateDocument
from ..renderer import PreviewError, PreviewSession
from . import theme
from .canvas import PreviewCanvas
from .dialogs import (AddLayerDialog, LibraryDialog, NewTemplateDialog, SettingsDialog,
                      ZipExportDialog, ZipImportDialog, show_about, show_help)
from .inspector import InspectorPanel
from .layers import LayerPanel
from .timeline import Timeline
from .widgets import IconButton, PillButton, PlayButton

PREVIEW_SIZE = (960, 540)
TIMING_FX = {
    "beat_source", "sync_division", "audio_source", "push_threshold",
    "push_curve", "push_smoothing", "push_attack", "push_sustain", "push_decay",
    "decay", "hold", "trail_time",
}


class ForgeApp:
    def __init__(self, root: tk.Tk, settings, engine, embedded: bool = False):
        self.root = root
        self.settings = settings
        self.engine = engine
        self.embedded = embedded
        self.document: TemplateDocument | None = None
        self.session: PreviewSession | None = None
        self.time = 2.0
        self.playing = False
        self.safe_area = False
        self.preview_title = "YOUR SOUND"
        self.preview_artist = "KrysForge"
        self.preview_cover = ""
        self.bpm = float(settings.bpm)
        self.duration = float(settings.duration)
        self._play_after = None
        self._render_after = None
        self._timing_after = None
        self._scene_rebuild_after = None
        self._last_tick = 0.0
        self._edit_pending = False
        self._edit_revision = 0
        self._busy = False
        self._status_after = None
        self._error_shown = False

        root.title(f"{APP_TITLE} {APP_VERSION}")
        root.geometry("1504x944")
        root.minsize(1180, 780)
        root.configure(bg=theme.BG)
        self.fonts = theme.setup(root)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.report_callback_exception = self._callback_error
        self._build_menu()
        self._build()
        self._bind_keys()
        self.load_starter("prism", confirm_dirty=False)
        self.notify("欢迎使用 KrysForge：左侧添加图层，右侧调整参数，Ctrl+S 保存模板。", timeout=6000)

    # ------------------------------------------------------------------
    # 界面
    # ------------------------------------------------------------------
    def _build(self):
        self.root.grid_rowconfigure(1, weight=1)
        self.root.grid_columnconfigure(0, weight=1)
        self.topbar = tk.Frame(self.root, bg=theme.PANEL, height=58)
        self.topbar.grid(row=0, column=0, sticky="ew")
        self.topbar.grid_propagate(False)
        self._build_topbar()
        tk.Frame(self.root, bg=theme.BORDER, height=1).grid(row=0, column=0, sticky="sew")
        body = tk.Frame(self.root, bg=theme.BG)
        body.grid(row=1, column=0, sticky="nsew")
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=1)
        self.body = body
        self.layer_panel = LayerPanel(
            body, self,
            on_add=self.open_add_layer,
            on_select=self.select_element,
            on_toggle=self.toggle_element,
            on_move=self.move_selected,
            on_duplicate=self.duplicate_selected,
            on_delete=self.delete_selected,
            on_focus=self.focus_selected)
        self.layer_panel.grid(row=0, column=0, sticky="nsew")
        self.layer_panel.configure(width=292)
        tk.Frame(body, bg=theme.BORDER, width=1).grid(row=0, column=0, sticky="nse")
        center = tk.Frame(body, bg=theme.BG)
        center.grid(row=0, column=1, sticky="nsew")
        center.grid_rowconfigure(1, weight=1)
        center.grid_columnconfigure(0, weight=1)
        self._build_center_header(center)
        self.canvas = PreviewCanvas(
            center,
            on_select=self.select_element,
            on_transform=self.canvas_transform,
            on_transform_begin=self.begin_edit,
            on_transform_end=self.end_transform,
            on_double_click=self.focus_selected,
            on_context=self.context_menu)
        self.canvas.grid(row=1, column=0, sticky="nsew")
        self._build_transport(center)
        inspector_holder = tk.Frame(body, bg=theme.BG)
        inspector_holder.grid(row=0, column=2, sticky="nsew")
        tk.Frame(body, bg=theme.BORDER, width=1).grid(row=0, column=2, sticky="ns")
        self.inspector = InspectorPanel(inspector_holder, self,
                                        on_structure_change=self.structure_changed)
        self.inspector.pack(fill="both", expand=True)
        self.timeline = Timeline(self.root, on_seek=self.on_seek)
        self.timeline.grid(row=2, column=0, sticky="ew")
        self._build_status()

    def _build_topbar(self):
        left = tk.Frame(self.topbar, bg=theme.PANEL)
        left.pack(side="left", fill="y", padx=(14, 0))
        logo = tk.Canvas(left, width=34, height=34, bg=theme.PANEL,
                         highlightthickness=0, bd=0)
        logo.pack(side="left", pady=12)
        logo.create_polygon(17, 2, 32, 17, 17, 32, 2, 17, fill="", outline=theme.ACCENT, width=2)
        logo.create_polygon(17, 9, 25, 17, 17, 25, 9, 17, fill=theme.ACCENT, outline="")
        brand = tk.Frame(left, bg=theme.PANEL)
        brand.pack(side="left", padx=(9, 0), pady=9)
        tk.Label(brand, text="KrysForge", bg=theme.PANEL, fg=theme.TEXT,
                 font=(theme.UI_FAMILY, 15, "bold")).pack(anchor="w")
        tk.Label(brand, text="KRYSTALLIZED 模板工坊", bg=theme.PANEL, fg=theme.DIM,
                 font=(theme.UI_FAMILY, 7)).pack(anchor="w")
        tk.Frame(left, bg=theme.BORDER, width=1).pack(side="left", fill="y", padx=14, pady=14)
        actions = tk.Frame(left, bg=theme.PANEL)
        actions.pack(side="left", fill="y")
        for text, command, kind in (
            ("新建", self.new_template, "ghost"),
            ("打开", self.open_template, "ghost"),
            ("保存", self.save_template, "ghost"),
        ):
            PillButton(actions, text, command, kind=kind, height=32).pack(side="left", padx=3, pady=13)
        tk.Frame(actions, bg=theme.BORDER, width=1).pack(side="left", fill="y", padx=8, pady=16)
        PillButton(actions, "导入 ZIP", self.import_zip, kind="primary", icon="⇩",
                   height=32).pack(side="left", padx=3, pady=13)
        PillButton(actions, "导出 ZIP", self.export_zip, kind="soft", icon="⇧",
                   height=32).pack(side="left", padx=3, pady=13)
        library = PillButton(actions, "模板库", self.open_template_library, kind="ghost",
                             height=32)
        if not self.embedded:
            library.pack(side="left", padx=(10, 3), pady=13)
        else:
            PillButton(actions, "安装到模板库", self.install_current, kind="soft",
                       height=32).pack(side="left", padx=(10, 3), pady=13)
        right = tk.Frame(self.topbar, bg=theme.PANEL)
        right.pack(side="right", fill="y", padx=(0, 14))
        self.redo_button = IconButton(right, "↷", self.redo, size=28, bg=theme.PANEL,
                                      tooltip="重做 (Ctrl+Y)")
        self.redo_button.pack(side="right", pady=15)
        self.undo_button = IconButton(right, "↶", self.undo, size=28, bg=theme.PANEL,
                                      tooltip="撤销 (Ctrl+Z)")
        self.undo_button.pack(side="right", padx=(0, 8), pady=15)
        tk.Frame(right, bg=theme.BORDER, width=1).pack(side="right", fill="y", padx=10, pady=16)
        PillButton(right, "预览 PNG", self.export_png, kind="ghost", height=32).pack(
            side="right", padx=3, pady=13)
        PillButton(right, "设置", self.open_settings, kind="ghost", height=32).pack(
            side="right", padx=3, pady=13)
        IconButton(right, "?", lambda: show_help(self.root), size=28, bg=theme.PANEL,
                   tooltip="使用手册").pack(side="right", padx=(2, 8), pady=15)

    def _build_center_header(self, parent):
        header = tk.Frame(parent, bg=theme.PANEL, height=52)
        header.grid(row=0, column=0, sticky="ew")
        header.pack_propagate(False)
        left = tk.Frame(header, bg=theme.PANEL)
        left.pack(side="left", fill="y", padx=16)
        self.mode_label = tk.Label(left, text="模板编辑", bg=theme.PANEL, fg=theme.ACCENT,
                                   font=(theme.UI_FAMILY, 9, "bold"))
        self.mode_label.pack(side="left", pady=18)
        self.doc_label = tk.Label(left, text="", bg=theme.PANEL, fg=theme.TEXT,
                                  font=(theme.UI_FAMILY, 11, "bold"))
        self.doc_label.pack(side="left", padx=(10, 0), pady=18)
        self.dirty_label = tk.Label(left, text="", bg=theme.PANEL, fg=theme.WARN,
                                    font=(theme.UI_FAMILY, 9))
        self.dirty_label.pack(side="left", padx=(8, 0), pady=18)
        right = tk.Frame(header, bg=theme.PANEL)
        right.pack(side="right", fill="y", padx=12)
        PillButton(right, "安全区", self.toggle_safe_area, kind="ghost", height=28).pack(
            side="left", pady=12, padx=3)
        PillButton(right, "转为自由图层", self.strip_native, kind="ghost", height=28).pack(
            side="left", pady=12, padx=3)
        PillButton(right, "刷新预览", lambda: self.schedule_render(0), kind="soft", height=28).pack(
            side="left", pady=12, padx=3)

    def _build_transport(self, parent):
        bar = tk.Frame(parent, bg=theme.PANEL, height=64)
        bar.grid(row=2, column=0, sticky="ew")
        bar.pack_propagate(False)
        self.time_label = tk.Label(bar, text="00:00.00 / 00:12.00", bg=theme.PANEL,
                                   fg=theme.MUTED, font=(theme.MONO_FAMILY, 10))
        self.time_label.pack(side="left", padx=18)
        controls = tk.Frame(bar, bg=theme.PANEL)
        controls.pack(side="left", expand=True)
        IconButton(controls, "«", lambda: self.seek_normalized(0), size=28, bg=theme.PANEL,
                   tooltip="回到开头").pack(side="left", padx=4)
        self.play_button = PlayButton(controls, self.toggle_play, size=46, bg=theme.PANEL)
        self.play_button.pack(side="left", padx=8, pady=8)
        IconButton(controls, "»", lambda: self.seek_normalized(1), size=28, bg=theme.PANEL,
                   tooltip="跳到结尾").pack(side="left", padx=4)
        IconButton(controls, "∞", self.toggle_loop, size=28, bg=theme.PANEL,
                   tooltip="循环预览").pack(side="left", padx=(10, 4))
        self.loop = True
        right = tk.Frame(bar, bg=theme.PANEL)
        right.pack(side="right", padx=16)
        tk.Label(right, text="BPM", bg=theme.PANEL, fg=theme.DIM,
                 font=(theme.MONO_FAMILY, 8)).pack(side="left", padx=(0, 4))
        self.bpm_var = tk.StringVar(value=f"{self.bpm:.0f}")
        self.bpm_spin = tk.Spinbox(right, from_=60, to=180, textvariable=self.bpm_var,
                                   width=5, bg=theme.CARD, fg=theme.TEXT, buttonbackground=theme.CARD,
                                   relief="flat", bd=0, font=(theme.MONO_FAMILY, 9),
                                   command=self._bpm_from_spin)
        self.bpm_spin.pack(side="left", ipady=3)
        self.bpm_spin.bind("<Return>", lambda _e: self._bpm_from_spin())
        tk.Label(right, text="秒", bg=theme.PANEL, fg=theme.DIM,
                 font=(theme.MONO_FAMILY, 8)).pack(side="left", padx=(12, 4))
        self.duration_var = tk.StringVar(value=f"{self.duration:.0f}")
        self.duration_spin = tk.Spinbox(right, from_=4, to=30, textvariable=self.duration_var,
                                        width=4, bg=theme.CARD, fg=theme.TEXT,
                                        buttonbackground=theme.CARD, relief="flat", bd=0,
                                        font=(theme.MONO_FAMILY, 9),
                                        command=self._duration_from_spin)
        self.duration_spin.pack(side="left", ipady=3)
        self.duration_spin.bind("<Return>", lambda _e: self._duration_from_spin())

    def _build_status(self):
        bar = tk.Frame(self.root, bg=theme.PANEL_ALT, height=26)
        bar.grid(row=3, column=0, sticky="ew")
        bar.grid_propagate(False)
        self.status_label = tk.Label(bar, text="就绪", bg=theme.PANEL_ALT, fg=theme.MUTED,
                                     font=(theme.UI_FAMILY, 8), anchor="w")
        self.status_label.pack(side="left", padx=14)
        self.engine_label = tk.Label(bar, text="", bg=theme.PANEL_ALT, fg=theme.DIM,
                                     font=(theme.MONO_FAMILY, 8), anchor="e")
        self.engine_label.pack(side="right", padx=14)
        self.engine_label.configure(
            text=f"KrystallizeD 引擎 {self.engine.cv2_version} · 预览 960×540")

    def _build_menu(self):
        menu_font = (theme.UI_FAMILY, 9)
        bar = tk.Menu(self.root, tearoff=0, bg=theme.PANEL, fg=theme.TEXT,
                      activebackground=theme.ACCENT_DARK, activeforeground=theme.TEXT,
                      bd=1, relief="flat", font=menu_font)
        self.menu = bar
        file_menu = tk.Menu(bar, tearoff=0, bg=theme.PANEL, fg=theme.TEXT,
                            activebackground=theme.ACCENT_DARK, activeforeground=theme.TEXT,
                            font=menu_font)
        file_menu.add_command(label="新建模板…", accelerator="Ctrl+N", command=self.new_template)
        file_menu.add_command(label="打开模板…", accelerator="Ctrl+O", command=self.open_template)
        self.recent_menu = tk.Menu(file_menu, tearoff=0, bg=theme.PANEL, fg=theme.TEXT,
                                   activebackground=theme.ACCENT_DARK, font=menu_font)
        file_menu.add_cascade(label="最近打开", menu=self.recent_menu)
        file_menu.add_separator()
        file_menu.add_command(label="保存", accelerator="Ctrl+S", command=self.save_template)
        file_menu.add_command(label="另存为…", accelerator="Ctrl+Shift+S", command=self.save_as)
        file_menu.add_separator()
        file_menu.add_command(label="导入 ZIP 模板包…", accelerator="Ctrl+I", command=self.import_zip)
        file_menu.add_command(label="导出 ZIP 模板包…", accelerator="Ctrl+E", command=self.export_zip)
        file_menu.add_command(label="安装当前模板到 KrystallizeD", command=self.install_current)
        file_menu.add_separator()
        file_menu.add_command(label="打开模板目录", command=self.open_templates_folder)
        file_menu.add_command(label="退出", command=self.on_close)
        bar.add_cascade(label="文件", menu=file_menu)
        self._refresh_recent()

        edit = tk.Menu(bar, tearoff=0, bg=theme.PANEL, fg=theme.TEXT,
                       activebackground=theme.ACCENT_DARK, font=menu_font)
        edit.add_command(label="撤销", accelerator="Ctrl+Z", command=self.undo)
        edit.add_command(label="重做", accelerator="Ctrl+Y", command=self.redo)
        edit.add_separator()
        edit.add_command(label="复制图层", accelerator="Ctrl+D", command=self.duplicate_selected)
        edit.add_command(label="删除图层", accelerator="Delete", command=self.delete_selected)
        edit.add_command(label="取消选择", accelerator="Esc", command=lambda: self.select_element(""))
        bar.add_cascade(label="编辑", menu=edit)

        layer = tk.Menu(bar, tearoff=0, bg=theme.PANEL, fg=theme.TEXT,
                        activebackground=theme.ACCENT_DARK, font=menu_font)
        layer.add_command(label="添加图层…", accelerator="Ctrl+L", command=self.open_add_layer)
        layer.add_command(label="上移一层", command=lambda: self.move_selected(1))
        layer.add_command(label="下移一层", command=lambda: self.move_selected(-1))
        layer.add_separator()
        layer.add_command(label="转为自由图层", command=self.strip_native)
        bar.add_cascade(label="图层", menu=layer)

        view = tk.Menu(bar, tearoff=0, bg=theme.PANEL, fg=theme.TEXT,
                       activebackground=theme.ACCENT_DARK, font=menu_font)
        view.add_command(label="安全区参考线", command=self.toggle_safe_area)
        view.add_command(label="刷新预览", accelerator="F5", command=lambda: self.schedule_render(0))
        view.add_command(label="播放 / 暂停", accelerator="Space", command=self.toggle_play)
        bar.add_cascade(label="视图", menu=view)

        template = tk.Menu(bar, tearoff=0, bg=theme.PANEL, fg=theme.TEXT,
                           activebackground=theme.ACCENT_DARK, font=menu_font)
        template.add_command(label="模板库…", command=self.open_template_library,
                             state=("disabled" if self.embedded else "normal"))
        builtin = tk.Menu(template, tearoff=0, bg=theme.PANEL, fg=theme.TEXT,
                          activebackground=theme.ACCENT_DARK, font=menu_font)
        for key, name in self.engine.themes.items():
            builtin.add_command(label=name, command=lambda k=key: self.load_starter(k))
        builtin.add_separator()
        builtin.add_command(label="星轨合奏", command=lambda: self.load_starter("mix"))
        builtin.add_command(label="空白画布", command=lambda: self.load_starter("blank"))
        template.add_cascade(label="内置主题", menu=builtin)
        template.add_command(label="安装当前模板到 KrystallizeD", command=self.install_current)
        bar.add_cascade(label="模板", menu=template)

        help_menu = tk.Menu(bar, tearoff=0, bg=theme.PANEL, fg=theme.TEXT,
                            activebackground=theme.ACCENT_DARK, font=menu_font)
        help_menu.add_command(label="使用手册", command=lambda: show_help(self.root))
        help_menu.add_command(label="ZIP 模板包格式", command=self.open_zip_docs)
        help_menu.add_command(label="关于", command=lambda: show_about(self.root))
        bar.add_cascade(label="帮助", menu=help_menu)
        self.root.configure(menu=bar)

    # ------------------------------------------------------------------
    # 快捷键
    # ------------------------------------------------------------------
    def _bind_keys(self):
        root = self.root
        root.bind_all("<Control-n>", lambda _e: self._force_shortcut(self.new_template))
        root.bind_all("<Control-o>", lambda _e: self._force_shortcut(self.open_template))
        root.bind_all("<Control-s>", lambda _e: self._force_shortcut(self.save_template))
        root.bind_all("<Control-Shift-S>", lambda _e: self._force_shortcut(self.save_as))
        root.bind_all("<Control-i>", lambda _e: self._force_shortcut(self.import_zip))
        root.bind_all("<Control-e>", lambda _e: self._force_shortcut(self.export_zip))
        root.bind_all("<Control-z>", lambda _e: self._shortcut(self.undo))
        root.bind_all("<Control-y>", lambda _e: self._shortcut(self.redo))
        root.bind_all("<Control-d>", lambda _e: self._shortcut(self.duplicate_selected))
        root.bind_all("<Control-l>", lambda _e: self._shortcut(self.open_add_layer))
        root.bind_all("<F5>", lambda _e: self._force_shortcut(lambda: self.schedule_render(0)))
        root.bind_all("<Delete>", lambda _e: self._shortcut(self.delete_selected))
        root.bind_all("<Escape>", lambda _e: self._shortcut(lambda: self.select_element("")))
        root.bind_all("<space>", self._space)
        for key, dx, dy in (("Left", -1, 0), ("Right", 1, 0), ("Up", 0, -1), ("Down", 0, 1)):
            root.bind_all(f"<{key}>", lambda e, x=dx, y=dy: self._nudge(e, x, y))

    def _text_focus(self):
        widget = self.root.focus_get()
        return isinstance(widget, (tk.Entry, tk.Text, ttk.Entry, ttk.Combobox, tk.Spinbox))

    def _shortcut(self, command):
        if self._text_focus():
            return None
        command()
        return "break"

    def _force_shortcut(self, command):
        command()
        return "break"

    def _space(self, _event):
        if self._text_focus():
            return None
        self.toggle_play()
        return "break"

    def _nudge(self, event, dx, dy):
        if self._text_focus() or self.document is None or not self.document.selection:
            return None
        element = self.document.element()
        if element is None or element.locked:
            return "break"
        step = 0.001 if (event.state & 0x0001) else 0.005
        self.begin_edit()
        self.document.set_element(element.uid, "x", max(0.0, min(1.0, element.x + dx * step)))
        self.document.set_element(element.uid, "y", max(0.0, min(1.0, element.y + dy * step)))
        self.end_edit()
        self.canvas.redraw()
        self.schedule_render(30)
        return "break"

    # ------------------------------------------------------------------
    # 文档
    # ------------------------------------------------------------------
    def use_document(self, document: TemplateDocument):
        for name in ("_timing_after", "_scene_rebuild_after"):
            timer = getattr(self, name)
            if timer is not None:
                try:
                    self.root.after_cancel(timer)
                except tk.TclError:
                    pass
                setattr(self, name, None)
        if self.session is not None:
            self.session.close()
        self.document = document
        if not document.selection and document.composition:
            preferred = next((e for e in document.composition if e.kind == "spectrum"), None)
            if preferred is None:
                preferred = next((e for e in reversed(document.composition) if e.visible), None)
            document.selection = preferred.uid if preferred is not None else ""
        self.bpm = float(self.settings.bpm)
        self.duration = float(self.settings.duration)
        self.bpm_var.set(f"{self.bpm:.0f}")
        self.duration_var.set(f"{self.duration:.0f}")
        try:
            self.session = PreviewSession(
                self.engine, document.layout, size=PREVIEW_SIZE, bpm=self.bpm,
                duration=self.duration, title=self.preview_title,
                artist=self.preview_artist, cover_path=self.preview_cover or None)
        except PreviewError as exc:
            self.session = None
            messagebox.showerror("无法创建预览", str(exc), parent=self.root)
        self.time = min(5.5, max(0.0, self.duration * .45))
        self.playing = False
        self.play_button.set_playing(False)
        self.canvas.set_document(document)
        self.canvas.set_frame(None)
        if self.session is not None:
            self.timeline.set_analysis(self.session.analysis)
        self.timeline.set_document(document)
        self.timeline.set_time(self.time)
        self.layer_panel.refresh()
        self.inspector.rebuild_layer(force=True)
        self.inspector.rebuild_scene(force=True)
        self._update_title()
        self.render_now()
        if document.promoted:
            self.notify("这是一个版本 1–3 的主题模板，已转换为自由图层，可完整编辑。", timeout=6000)

    def load_starter(self, key: str, confirm_dirty: bool = True):
        if confirm_dirty and not self.confirm_discard():
            return
        try:
            document = TemplateDocument.starter(self.engine, key)
        except DocumentError as exc:
            messagebox.showerror("无法新建模板", str(exc), parent=self.root)
            return
        self.use_document(document)

    def open_template_path(self, path, confirm_dirty: bool = True):
        if confirm_dirty and not self.confirm_discard():
            return
        try:
            document = TemplateDocument.open(self.engine, path)
        except DocumentError as exc:
            messagebox.showerror("无法打开模板", str(exc), parent=self.root)
            return
        self.use_document(document)
        add_recent(self.settings, path)
        save_settings(self.settings)
        self._refresh_recent()

    def new_template(self):
        if not self.confirm_discard():
            return
        dialog = NewTemplateDialog(self.root, self)
        dialog.show()
        self.root.wait_window(dialog)
        if dialog.confirmed and dialog.result:
            self.load_starter(dialog.result, confirm_dirty=False)

    def open_template(self):
        path = filedialog.askopenfilename(
            parent=self.root, title="打开 KrystallizeD 模板",
            initialdir=str(self.settings.last_dir or Path.home()),
            filetypes=[("KrystallizeD 模板", "*.json"), ("所有文件", "*.*")])
        if path:
            self.settings.last_dir = str(Path(path).parent)
            save_settings(self.settings)
            self.open_template_path(path)

    def save_template(self) -> bool:
        if self.document is None:
            return False
        if self.document.path is None:
            return self.save_as()
        try:
            self.document.save()
        except DocumentError as exc:
            messagebox.showerror("保存失败", str(exc), parent=self.root)
            return False
        add_recent(self.settings, self.document.path)
        save_settings(self.settings)
        self._refresh_recent()
        self._update_title()
        self.notify(f"已保存：{self.document.path}")
        return True

    def save_as(self) -> bool:
        if self.document is None:
            return False
        initial = self.settings.last_dir or str(Path.home())
        path = filedialog.asksaveasfilename(
            parent=self.root, title="保存模板", defaultextension=".json",
            initialdir=initial, initialfile=f"{pack_mod.safe_slug(self.document.name)}.json",
            filetypes=[("KrystallizeD 模板", "*.json")])
        if not path:
            return False
        try:
            self.document.save(path, name=Path(path).stem)
        except DocumentError as exc:
            messagebox.showerror("保存失败", str(exc), parent=self.root)
            return False
        self.settings.last_dir = str(Path(path).parent)
        add_recent(self.settings, path)
        save_settings(self.settings)
        self._refresh_recent()
        self._update_title()
        self.notify(f"已保存：{path}")
        return True

    def confirm_discard(self) -> bool:
        if self.document is None or not self.document.dirty:
            return True
        answer = messagebox.askyesnocancel(
            "未保存的修改", f"模板「{self.document.name}」有未保存的修改，是否保存？",
            parent=self.root)
        if answer is None:
            return False
        if answer:
            return self.save_template()
        return True

    def _update_title(self):
        if self.document is None:
            return
        name = self.document.name
        dirty = " *" if self.document.dirty else ""
        self.root.title(f"{name}{dirty} — {APP_TITLE}")
        self.doc_label.configure(text=name)
        self.dirty_label.configure(text="未保存" if self.document.dirty else "")
        self.mode_label.configure(text="模板编辑" if self.document.composition else "工作区")

    def _refresh_recent(self):
        menu = self.recent_menu
        menu.delete(0, "end")
        if not self.settings.recent:
            menu.add_command(label="（暂无）", state="disabled")
            return
        for item in self.settings.recent[:8]:
            menu.add_command(label=Path(item).name,
                             command=lambda p=item: self.open_template_path(p))

    # ------------------------------------------------------------------
    # 渲染与播放
    # ------------------------------------------------------------------
    def render_now(self):
        self._render_after = None
        if self.session is None or self.document is None:
            return
        try:
            image = self.session.render(self.time)
        except PreviewError as exc:
            self.pause()
            if not self._error_shown:
                self._error_shown = True
                messagebox.showerror("预览渲染失败", str(exc), parent=self.root)
            return
        self.canvas.set_frame(image)
        self.timeline.set_time(self.time)
        self._update_time_label()
        self._error_shown = False

    def schedule_render(self, delay: int = 45):
        if self._render_after is not None:
            try:
                self.root.after_cancel(self._render_after)
            except tk.TclError:
                pass
        self._render_after = self.root.after(max(0, delay), self.render_now)

    def _update_time_label(self):
        self.time_label.configure(
            text=f"{_clock(self.time)} / {_clock(self.duration)}")

    def toggle_play(self):
        if self.playing:
            self.pause()
        else:
            self.play()

    def play(self):
        if self.session is None:
            return
        if self.time >= self.duration - .01:
            self.time = 0.0
        self.playing = True
        self.play_button.set_playing(True)
        self._last_tick = time.perf_counter()
        self._tick()

    def pause(self):
        self.playing = False
        self.play_button.set_playing(False)
        if self._play_after is not None:
            try:
                self.root.after_cancel(self._play_after)
            except tk.TclError:
                pass
            self._play_after = None

    def _tick(self):
        if not self.playing:
            return
        now = time.perf_counter()
        delta = min(.25, now - self._last_tick)
        self._last_tick = now
        self.time += delta
        if self.time >= self.duration:
            if self.loop:
                self.time %= self.duration
            else:
                self.time = self.duration
                self.pause()
        self.render_now()
        if self.playing:
            delay = max(8, int(1000 / 15 - (time.perf_counter() - now) * 1000))
            self._play_after = self.root.after(delay, self._tick)

    def toggle_loop(self):
        self.loop = not self.loop
        self.notify("循环预览已开启" if self.loop else "循环预览已关闭")

    def on_seek(self, seconds: float):
        self.set_time(seconds)

    def set_time(self, seconds: float, pause: bool = True):
        if pause:
            self.pause()
        self.time = max(0.0, min(self.duration, seconds))
        self.timeline.set_time(self.time)
        self._update_time_label()
        self.schedule_render(20)

    def seek_normalized(self, ratio: float):
        self.on_seek(max(0.0, min(1.0, ratio)) * self.duration)

    def _bpm_from_spin(self):
        try:
            value = float(self.bpm_var.get())
        except ValueError:
            return
        self.set_bpm(value)
        self.bpm_var.set(f"{self.bpm:.0f}")

    def _duration_from_spin(self):
        try:
            value = float(self.duration_var.get())
        except ValueError:
            return
        self.set_duration(value)
        self.duration_var.set(f"{self.duration:.0f}")

    def set_bpm(self, value: float):
        self.bpm = max(60.0, min(180.0, float(value)))
        self.bpm_var.set(f"{self.bpm:.0f}")
        self._schedule_timing()

    def set_duration(self, value: float):
        self.duration = max(4.0, min(30.0, float(value)))
        self.duration_var.set(f"{self.duration:.0f}")
        self._schedule_timing()

    def _schedule_timing(self):
        if self._timing_after is not None:
            try:
                self.root.after_cancel(self._timing_after)
            except tk.TclError:
                pass
        self._timing_after = self.root.after(260, self._apply_timing)

    def _apply_timing(self):
        self._timing_after = None
        if self.session is None:
            return
        self.pause()
        try:
            self.session.set_timing(bpm=self.bpm, duration=self.duration)
        except PreviewError as exc:
            messagebox.showerror("无法重建预览", str(exc), parent=self.root)
            return
        self.duration = self.session.duration
        self.time = min(self.time, self.duration)
        self.bpm_var.set(f"{self.bpm:.0f}")
        self.duration_var.set(f"{self.duration:.0f}")
        self.timeline.set_analysis(self.session.analysis)
        self.render_now()
        self.settings.bpm = self.bpm
        self.settings.duration = self.duration
        save_settings(self.settings)

    # ------------------------------------------------------------------
    # 图层操作
    # ------------------------------------------------------------------
    def select_element(self, uid: str):
        if self.document is None:
            return
        if uid == self.document.selection:
            self.canvas.set_selection(uid)
            return
        self.document.selection = uid
        self.canvas.set_selection(uid)
        self.layer_panel.refresh()
        self.inspector.rebuild_layer(force=True)
        self.timeline.redraw()
        if uid:
            self.inspector.select_tab("layer")

    def begin_edit(self):
        if self.document is None or self._edit_pending:
            return
        self.document.push_undo()
        self._edit_pending = True
        self._edit_revision = self.document.revision

    def end_edit(self):
        if not self._edit_pending:
            return
        self._edit_pending = False
        if self.document is not None and self.document.revision == self._edit_revision:
            if self.document.undo_stack:
                self.document.undo_stack.pop()
        self._update_title()

    def end_transform(self):
        self.end_edit()
        self.layer_panel.refresh()
        self.schedule_render(35)

    def canvas_transform(self, uid: str, changes: dict):
        if self.document is None:
            return
        for attr, value in changes.items():
            self.document.set_element(uid, attr, value)
        self.schedule_render(30)

    def set_element(self, uid: str, attr: str, value):
        if self.document is None:
            return
        self.document.set_element(uid, attr, value)
        if attr in ("name", "visible", "locked", "style", "kind"):
            self.layer_panel.refresh()
        self._update_title()
        self.schedule_render(40)

    def toggle_element(self, uid: str, attr: str):
        element = self.document.element(uid) if self.document else None
        if element is None:
            return
        self.begin_edit()
        self.document.set_element(uid, attr, not bool(getattr(element, attr)))
        self.end_edit()
        self.layer_panel.refresh()
        self.root.after_idle(lambda: self.inspector.rebuild_layer(force=True))
        self.canvas.redraw()
        self.schedule_render(30)

    def add_layer(self, kind: str, preset: int | None = None):
        if self.document is None:
            return
        try:
            element = self.document.add(kind, preset)
        except DocumentError as exc:
            messagebox.showerror("添加图层失败", str(exc), parent=self.root)
            return
        self.canvas.set_document(self.document)
        if self.session is not None:
            self.session.set_layout(self.document.layout)
        self.layer_panel.refresh()
        self.inspector.rebuild_layer(force=True)
        self.inspector.select_tab("layer")
        self._update_title()
        self.render_now()
        self.notify(f"已添加图层：{element.name}")

    def apply_preset_to(self, uid: str, kind: str, preset: int):
        if self.document is None:
            return
        if self.document.apply_preset(uid, kind, preset):
            if self.session is not None:
                self.session.set_layout(self.document.layout)
            self.layer_panel.refresh()
            self.inspector.rebuild_layer(force=True)
            self.canvas.redraw()
            self.render_now()
            self.notify("已替换组件预设（保留图层标识和名称）。")

    def open_add_layer(self):
        if self.document is None:
            return
        dialog = AddLayerDialog(self.root, self)
        dialog.show()

    def delete_selected(self):
        if self.document is None or not self.document.selection:
            return
        element = self.document.element()
        if element is None:
            return
        if not messagebox.askyesno("删除图层", f"删除图层「{element.name}」？", parent=self.root):
            return
        self.document.remove(element.uid)
        if self.session is not None:
            self.session.set_layout(self.document.layout)
        self.canvas.set_document(self.document)
        self.layer_panel.refresh()
        self.inspector.rebuild_layer(force=True)
        self._update_title()
        self.render_now()

    def duplicate_selected(self):
        if self.document is None or not self.document.selection:
            return
        uid = self.document.duplicate(self.document.selection)
        if not uid:
            return
        if self.session is not None:
            self.session.set_layout(self.document.layout)
        self.canvas.set_document(self.document)
        self.layer_panel.refresh()
        self.inspector.rebuild_layer(force=True)
        self._update_title()
        self.render_now()
        self.notify("已复制图层。")

    def move_selected(self, delta: int):
        if self.document is None or not self.document.selection:
            return
        if self.document.move(self.document.selection, delta):
            if self.session is not None:
                self.session.set_layout(self.document.layout)
            self.layer_panel.refresh()
            self.inspector.rebuild_layer(force=True)
            self.canvas.redraw()
            self.render_now()

    def focus_selected(self, uid: str | None = None):
        if uid:
            self.select_element(uid)
        if self.document is None or not self.document.selection:
            return
        self.inspector.select_tab("layer")
        self.canvas.focus_set()
        self.canvas.redraw()

    def strip_native(self):
        if self.document is None:
            return
        if not self.document.native_count:
            self.notify("当前模板没有原生主题图层。")
            return
        if not messagebox.askyesno(
                "转为自由图层",
                "将把主题自带的原生图层转为普通自由图层。\n"
                "位置和大小保持不变，但部分主题专属绘制会变成可编辑组件。是否继续？",
                parent=self.root):
            return
        count = self.document.strip_native()
        if self.session is not None:
            self.session.set_layout(self.document.layout)
        self.layer_panel.refresh()
        self.inspector.rebuild_layer(force=True)
        self.render_now()
        self.notify(f"已将 {count} 个原生图层转为自由图层。")

    def add_keyframe(self, uid: str):
        if self.document is None:
            return
        ratio = self.time / max(self.duration, 1e-6)
        if self.document.add_keyframe(uid, ratio):
            self.inspector.refresh_keys()
            self.layer_panel.refresh()
            self.canvas.redraw()
            self.render_now()
            self.notify(f"已在 {self.time:.2f}s 记录关键帧。")

    def structure_changed(self):
        self.layer_panel.refresh()
        self.schedule_render(40)

    def rebuild_inspector_layer(self):
        self.root.after_idle(lambda: self.inspector.rebuild_layer(force=True))

    def rebuild_inspector_scene(self):
        self.root.after_idle(lambda: self.inspector.rebuild_scene(force=True))

    def refresh_layers(self):
        self.layer_panel.refresh()

    def set_scene(self, attr: str, value):
        if self.document is None:
            return
        self.document.set_scene(attr, value)
        if attr in ("mode", "palette", "background", "theme", "image", "media_fit"):
            if self.session is not None:
                self.session.set_layout(self.document.layout)
        elif attr in TIMING_FX:
            self._schedule_scene_rebuild()
        self._update_title()
        self.schedule_render(40)

    def _schedule_scene_rebuild(self):
        if self._scene_rebuild_after is not None:
            try:
                self.root.after_cancel(self._scene_rebuild_after)
            except tk.TclError:
                pass
        self._scene_rebuild_after = self.root.after(220, self._apply_scene_rebuild)

    def _apply_scene_rebuild(self):
        self._scene_rebuild_after = None
        if self.session is None or self.document is None:
            return
        self.session.set_layout(self.document.layout)
        self.render_now()

    def set_safe_area(self, enabled: bool):
        self.safe_area = bool(enabled)
        self.canvas.set_safe_area(self.safe_area)
        self.notify("安全区参考线已开启" if enabled else "安全区参考线已关闭")

    def toggle_safe_area(self):
        self.set_safe_area(not self.safe_area)

    # ------------------------------------------------------------------
    # 预览信息
    # ------------------------------------------------------------------
    def set_preview_title(self, value: str):
        self.preview_title = value.strip() or "YOUR SOUND"
        if self.session:
            self.session.set_track(title=self.preview_title)
        self.schedule_render(40)

    def set_preview_artist(self, value: str):
        self.preview_artist = value.strip() or "KrysForge"
        if self.session:
            self.session.set_track(artist=self.preview_artist)
        self.schedule_render(40)

    def set_preview_cover(self, path: str):
        self.preview_cover = path
        if self.session:
            self.session.set_track(cover_path=path or None)
        self.schedule_render(40)

    # ------------------------------------------------------------------
    # 撤销 / 重做
    # ------------------------------------------------------------------
    def undo(self):
        if self.document is None or not self.document.undo():
            return
        self._after_history()

    def redo(self):
        if self.document is None or not self.document.redo():
            return
        self._after_history()

    def _after_history(self):
        if self.session:
            self.session.set_layout(self.document.layout)
        self.canvas.set_document(self.document)
        self.layer_panel.refresh()
        self.inspector.rebuild_layer(force=True)
        self.inspector.rebuild_scene(force=True)
        self._update_title()
        self.render_now()

    # ------------------------------------------------------------------
    # ZIP
    # ------------------------------------------------------------------
    def import_zip(self):
        dialog = ZipImportDialog(self.root, self)
        dialog.show()

    def export_zip(self):
        if self.document is None:
            return
        dialog = ZipExportDialog(self.root, self)
        dialog.show()

    def install_current(self):
        if self.document is None:
            return
        if self.document.path is None or self.document.dirty:
            if not self.save_template():
                return
        target = self.settings.resolved_templates()
        try:
            if Path(self.document.path).parent.resolve() == target.resolve():
                self.notify(f"已在模板库：{Path(self.document.path).name}", timeout=6000)
                return
            result = pack_mod.install_template_json(
                self.document.path, target, replace=False)
        except Exception as exc:
            messagebox.showerror("安装失败", str(exc), parent=self.root)
            return
        self.notify(f"已安装到模板库：{result.json_path.name}", timeout=6000)

    def on_zip_imported(self, result, *, install: bool, open_after: bool):
        if result.demo_title:
            self.preview_title = result.demo_title
        if result.demo_artist:
            self.preview_artist = result.demo_artist
        if install:
            self.notify(f"已安装模板「{result.name}」，KrystallizeD 的“我的模板”中可见。",
                        timeout=7000)
        else:
            self.notify(f"已导入模板「{result.name}」到工坊工作区。", timeout=6000)
        if open_after:
            self.open_template_path(result.json_path, confirm_dirty=False)
            if result.demo_bpm:
                self.bpm = max(60.0, min(180.0, result.demo_bpm))
                self.bpm_var.set(f"{self.bpm:.0f}")
            if result.demo_duration:
                self.duration = max(4.0, min(30.0, result.demo_duration))
                self.duration_var.set(f"{self.duration:.0f}")
            if self.session is not None:
                self.session.set_track(title=self.preview_title, artist=self.preview_artist)
            if result.demo_bpm or result.demo_duration:
                self._schedule_timing()

    def open_templates_folder(self):
        path = self.settings.resolved_templates()
        try:
            path.mkdir(parents=True, exist_ok=True)
            os.startfile(str(path))  # type: ignore[attr-defined]
        except OSError as exc:
            messagebox.showerror("无法打开模板目录", str(exc), parent=self.root)

    def open_zip_docs(self):
        path = Path(__file__).resolve().parents[2] / "docs" / "ZIP模板包格式.md"
        if path.is_file():
            try:
                os.startfile(str(path))  # type: ignore[attr-defined]
                return
            except OSError:
                pass
        messagebox.showinfo("ZIP 模板包格式", "包内包含 manifest.json、template.json、"
                            "可选的 preview.png 和 assets/ 素材目录。\n"
                            "没有 manifest 的普通 ZIP 也可以导入。", parent=self.root)

    def export_png(self):
        if self.session is None:
            return
        path = filedialog.asksaveasfilename(
            parent=self.root, title="导出预览图", defaultextension=".png",
            initialdir=self.settings.last_dir or str(Path.home()),
            initialfile=f"{pack_mod.safe_slug(self.document.name if self.document else 'preview')}.png",
            filetypes=[("PNG 图片", "*.png")])
        if not path:
            return
        self.set_busy(True)
        try:
            image = self.session.render_size(self.time, (1920, 1080))
            image.save(path, "PNG")
        except Exception as exc:
            messagebox.showerror("导出失败", str(exc), parent=self.root)
        finally:
            self.set_busy(False)
        self.settings.last_dir = str(Path(path).parent)
        save_settings(self.settings)
        self.notify(f"已导出预览图：{path}")

    def open_settings(self):
        dialog = SettingsDialog(self.root, self)
        dialog.show()
        self.root.wait_window(dialog)
        result = getattr(dialog, "dialog_result", None)
        if not result:
            return
        project, templates = result
        old_project = str(self.settings.resolved_project() or "")
        self.settings.project_dir = project
        self.settings.templates_dir = templates
        save_settings(self.settings)
        if project and project != old_project:
            try:
                self.engine = load_engine(project, force=True)
                if self.document:
                    self.document.engine = self.engine
                if self.session:
                    self.session.close()
                if self.document is not None:
                    self.session = PreviewSession(
                        self.engine, self.document.layout, size=PREVIEW_SIZE, bpm=self.bpm,
                        duration=self.duration, title=self.preview_title,
                        artist=self.preview_artist, cover_path=self.preview_cover or None)
                    self.timeline.set_analysis(self.session.analysis)
                self._build_engine_label()
                self.render_now()
            except (EngineUnavailable, PreviewError) as exc:
                messagebox.showerror("切换源码目录失败", str(exc), parent=self.root)
                return
        self.notify("设置已保存。")
        if self.inspector.scene_view is not None:
            self.inspector.rebuild_scene(force=True)

    def _build_engine_label(self):
        self.engine_label.configure(
            text=f"KrystallizeD 引擎 {self.engine.cv2_version} · 预览 960×540")

    def open_template_library(self):
        if self.embedded:
            self.notify("模板库已整合到主编辑器：请点顶部“模板库”或“返回编辑器”。", timeout=6000)
            return
        dialog = LibraryDialog(self.root, self)
        dialog.show()

    def context_menu(self, uid: str, x_root: int, y_root: int):
        if self.document is None:
            return
        menu = tk.Menu(self.root, tearoff=0, bg=theme.PANEL, fg=theme.TEXT,
                       activebackground=theme.ACCENT_DARK, activeforeground=theme.TEXT,
                       font=(theme.UI_FAMILY, 9))
        menu.add_command(label="复制图层", command=self.duplicate_selected)
        menu.add_command(label="上移一层", command=lambda: self.move_selected(1))
        menu.add_command(label="下移一层", command=lambda: self.move_selected(-1))
        element = self.document.element(uid)
        if element is not None and element.native:
            menu.add_separator()
            menu.add_command(label="转为自由图层", command=self.strip_native)
        menu.add_separator()
        menu.add_command(label="删除图层", command=self.delete_selected)
        try:
            menu.tk_popup(x_root, y_root)
        finally:
            menu.grab_release()

    # ------------------------------------------------------------------
    # 状态 / 忙碌
    # ------------------------------------------------------------------
    def notify(self, message: str, timeout: int = 3500):
        if self._status_after is not None:
            try:
                self.root.after_cancel(self._status_after)
            except tk.TclError:
                pass
        self.status_label.configure(text=message, fg=theme.TEXT)
        self._status_after = self.root.after(timeout, self._reset_status)

    def _reset_status(self):
        self._status_after = None
        if self.document is not None:
            dirty = " · 未保存" if self.document.dirty else ""
            self.status_label.configure(
                text=f"{self.document.name} · {len(self.document.composition)} 个图层{dirty}",
                fg=theme.MUTED)

    def set_busy(self, busy: bool):
        self._busy = busy
        try:
            self.root.configure(cursor="watch" if busy else "")
            self.root.update_idletasks()
        except tk.TclError:
            pass

    def _callback_error(self, exc_type, value, tb):
        detail = "".join(traceback.format_exception(exc_type, value, tb))
        print(detail, file=sys.stderr)
        try:
            messagebox.showerror("操作失败", f"{exc_type.__name__}: {value}\n\n"
                                 "详细信息已输出到控制台。", parent=self.root)
        except tk.TclError:
            pass

    def on_close(self):
        if not self.confirm_discard():
            return
        self.pause()
        if self._render_after is not None:
            try:
                self.root.after_cancel(self._render_after)
            except tk.TclError:
                pass
        if self.session is not None:
            self.session.close()
        save_settings(self.settings)
        self.root.destroy()


def _clock(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    minutes = int(seconds // 60)
    rest = seconds - minutes * 60
    return f"{minutes:02d}:{rest:05.2f}"


def _enable_dpi_awareness() -> None:
    """内嵌到 Qt 主窗口时，让 Tk 使用与主程序一致的物理像素布局。"""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.user32.SetProcessDpiAwarenessContext(-4)
        return
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def launch(template: str | Path | None = None, embed_handle: int = 0,
           starter: str | None = None):
    if embed_handle:
        _enable_dpi_awareness()
    settings = load_settings()
    try:
        engine = load_engine(settings.project_dir or None)
    except EngineUnavailable as exc:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("运行环境未就绪", f"{exc}\n\n"
                             "如果已安装 Python，可在项目目录运行：\n"
                             "    python -m pip install -r requirements.txt", parent=root)
        root.destroy()
        return
    if settings.project_dir:
        found = engine.root
        settings.project_dir = str(found)
    else:
        settings.project_dir = str(engine.root)
    if embed_handle:
        try:
            settings.last_dir = str(settings.resolved_templates())
        except Exception:
            pass
    save_settings(settings)
    root = tk.Tk()
    try:
        app = ForgeApp(root, settings, engine, embedded=bool(embed_handle))
    except Exception:
        messagebox.showerror("启动失败", traceback.format_exc(), parent=root)
        root.destroy()
        return
    if embed_handle:
        from .embed import attach

        try:
            root.minsize(900, 620)
        except Exception:
            pass
        if not attach(root, int(embed_handle)):
            messagebox.showerror("内嵌启动失败", "无法把模板工坊嵌入主编辑器窗口。", parent=root)
            root.destroy()
            return
    if starter:
        root.after(120, lambda: app.load_starter(starter, confirm_dirty=False))
    elif template:
        root.after(120, lambda: app.open_template_path(template, confirm_dirty=False))
    root.mainloop()



