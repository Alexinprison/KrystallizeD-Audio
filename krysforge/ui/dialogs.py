"""对话框：新建模板、组件库、ZIP 导入/导出、设置、模板库与帮助。"""
from __future__ import annotations

import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from .. import pack as pack_mod
from ..compat import EngineUnavailable
from ..config import (APP_TITLE, APP_VERSION, PROJECT_FOLDER, find_project,
                      resource_path, save_settings, user_templates_dir)
from ..model import TemplateDocument
from . import theme
from .widgets import (ChoiceRow, DarkCheck, EntryRow, IconButton, LabeledSlider,
                      ModalDialog, PillButton, ScrollFrame, TextAreaRow, divider, label)

STARTERS = [
    ("prism", "棱镜", "冷色玻璃与山峦频谱", "#5EEAD4"),
    ("voltage", "电弧", "机械刻度与电光波形", "#7DB8FF"),
    ("eclipse", "月蚀", "深色电影感与环形频谱", "#FFB86B"),
    ("sugar", "糖心", "蜜桃粉与拍立得封面", "#FF8FC4"),
    ("noir", "赤夜", "绯红黑与唱片质感", "#FF6B81"),
    ("legacy", "经典", "初代布局，克制简洁", "#B0B8C8"),
    ("mix", "星轨合奏", "用自由图层搭出的示例", "#B78CFF"),
    ("blank", "空白画布", "从一张背景开始创作", "#7F8CA6"),
]

STARTER_DESC = {key: desc for key, _name, desc, _color in STARTERS}


def _thumb_for(key: str, size: tuple[int, int] = (300, 169)) -> Image.Image | None:
    path = resource_path("thumbs", f"{key}.png")
    if path.is_file():
        try:
            with Image.open(path) as image:
                return ImageTk.PhotoImage(image.convert("RGB").resize(size, Image.Resampling.LANCZOS))
        except (OSError, ValueError):
            return None
    return None


def _gradient(size, left="#1B2340", right="#5C3D75") -> Image.Image:
    width, height = size
    image = Image.new("RGB", size)
    from PIL import ImageDraw
    draw = ImageDraw.Draw(image)
    for x in range(width):
        t = x / max(1, width - 1)
        color = _mix(left, right, t)
        draw.line((x, 0, x, height), fill=color)
    return image


class StarterCard(tk.Frame):
    def __init__(self, master, key, name, description, color, command, width=196, height=152):
        super().__init__(master, bg=theme.CARD, highlightthickness=1,
                         highlightbackground=theme.BORDER, cursor="hand2")
        self.key = key
        self.command = command
        self.selected = False
        self.width, self.height = width, height
        self.configure(width=width, height=height)
        self.pack_propagate(False)
        self.canvas = tk.Canvas(self, width=width - 2, height=height - 2, bg=theme.CARD,
                                highlightthickness=0, bd=0, cursor="hand2")
        self.canvas.pack(fill="both", expand=True)
        thumb = _thumb_for(key, (width - 2, 96))
        if thumb is None:
            image = _gradient((width - 2, 96))
            thumb = ImageTk.PhotoImage(image)
        self._thumb = thumb
        self.canvas.create_image(1, 1, anchor="nw", image=thumb)
        self.canvas.create_rectangle(1, 96, width - 1, 96 + 1, fill=theme.BORDER, outline="")
        self.canvas.create_text(12, 110, anchor="w", text=name, fill=theme.TEXT,
                                font=(theme.UI_FAMILY, 11, "bold"))
        self.canvas.create_text(12, 132, anchor="w", text=description, fill=theme.MUTED,
                                font=(theme.UI_FAMILY, 8))
        self.canvas.create_text(width - 12, 110, anchor="e", text="▶", fill=color,
                                font=(theme.UI_FAMILY, 8))
        for widget in (self, self.canvas):
            widget.bind("<Button-1>", lambda _e: self.command(self.key))
            widget.bind("<Double-Button-1>", lambda _e: self.command(self.key, confirm=True))

    def set_selected(self, selected: bool):
        self.selected = selected
        self.configure(highlightbackground=theme.ACCENT if selected else theme.BORDER,
                       highlightthickness=2 if selected else 1)


class NewTemplateDialog(ModalDialog):
    def __init__(self, parent, app):
        super().__init__(parent, "新建模板", width=860, height=560)
        self.app = app
        self.result = None
        self.confirmed = False
        body = tk.Frame(self.body, bg=theme.PANEL)
        body.pack(fill="both", expand=True)
        label(body, "选择一个起点", fg=theme.TEXT,
              font=(theme.UI_FAMILY, 13, "bold")).pack(anchor="w")
        label(body, "内置主题保留原版的主题化渲染；空白画布和星轨合奏使用自由图层。",
              fg=theme.MUTED, font=(theme.UI_FAMILY, 9)).pack(anchor="w", pady=(2, 12))
        grid = tk.Frame(body, bg=theme.PANEL)
        grid.pack(fill="both", expand=True)
        self.cards = {}
        for index, (key, name, desc, color) in enumerate(STARTERS):
            card = StarterCard(grid, key, name, desc, color, self._pick)
            card.grid(row=index // 3, column=index % 3, padx=(0, 12), pady=(0, 12))
            self.cards[key] = card
        self._pick("prism", select_only=True)
        PillButton(self.footer, "创建", self._confirm, kind="primary").pack(side="right", padx=12)
        PillButton(self.footer, "取消", self.close).pack(side="right", padx=(0, 8))
        self.geometry("")
        self.center()

    def _pick(self, key, select_only=False, confirm=False):
        self.result = key
        for name, card in self.cards.items():
            card.set_selected(name == key)
        if confirm:
            self._confirm()

    def _confirm(self):
        if self.result:
            self.confirmed = True
            self.close()


class AddLayerDialog(ModalDialog):
    def __init__(self, parent, app, *, preselect: str | None = None,
                 apply_uid: str | None = None):
        super().__init__(parent, "添加图层" if not apply_uid else "替换组件预设",
                         width=900, height=600, resizable=True)
        self.app = app
        self.engine = app.engine
        self.apply_uid = apply_uid
        self.kind = preselect or "spectrum"
        self.selected_index = 0
        self.presets: list = []
        self.rows: list[tk.Frame] = []
        self._thumbs = []
        body = tk.Frame(self.body, bg=theme.PANEL)
        body.pack(fill="both", expand=True)
        left = tk.Frame(body, bg=theme.PANEL, width=170)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        label(left, "组件类型", fg=theme.MUTED, font=(theme.UI_FAMILY, 9)).pack(anchor="w", pady=(0, 6))
        self.kind_buttons = {}
        for kind, name in self.engine.kinds.items():
            row = tk.Frame(left, bg=theme.PANEL, height=34, cursor="hand2")
            row.pack(fill="x", pady=1)
            row.pack_propagate(False)
            bar = tk.Frame(row, bg=theme.PANEL, width=3)
            bar.pack(side="left", fill="y")
            text = tk.Label(row, text=name, bg=theme.PANEL, fg=theme.MUTED, anchor="w",
                            font=(theme.UI_FAMILY, 9), padx=8)
            text.pack(side="left", fill="both", expand=True)
            for widget in (row, text, bar):
                widget.bind("<Button-1>", lambda _e, k=kind: self._set_kind(k))
            self.kind_buttons[kind] = (row, bar, text)
        right = tk.Frame(body, bg=theme.PANEL)
        right.pack(side="left", fill="both", expand=True, padx=(14, 0))
        top = tk.Frame(right, bg=theme.PANEL)
        top.pack(fill="x")
        label(top, "预设", fg=theme.MUTED, font=(theme.UI_FAMILY, 9)).pack(side="left")
        self.search = tk.StringVar()
        entry = tk.Entry(top, textvariable=self.search, width=22, bg=theme.CARD, fg=theme.TEXT,
                         insertbackground=theme.TEXT, relief="flat", bd=0,
                         font=(theme.UI_FAMILY, 9), highlightthickness=1,
                         highlightbackground=theme.BORDER, highlightcolor=theme.ACCENT_DIM)
        entry.pack(side="right", ipady=4, padx=(0, 4))
        entry.insert(0, "")
        self.search.trace_add("write", lambda *_: self._refresh_presets())
        label(top, "搜索", fg=theme.DIM, font=(theme.UI_FAMILY, 8)).pack(side="right", padx=(0, 6))
        self.scroll = ScrollFrame(right, bg=theme.PANEL)
        self.scroll.pack(fill="both", expand=True, pady=(8, 0))
        self.detail = label(right, "", fg=theme.DIM, font=(theme.UI_FAMILY, 8))
        self.detail.pack(fill="x", pady=(6, 0))
        PillButton(self.footer, "应用" if apply_uid else "添加", self._confirm,
                   kind="primary").pack(side="right", padx=12)
        PillButton(self.footer, "取消", self.close).pack(side="right", padx=(0, 8))
        self._set_kind(self.kind)

    def _set_kind(self, kind: str):
        if self.apply_uid:
            element = self.app.document.element(self.apply_uid)
            if element is not None and kind != element.kind:
                self.detail.configure(text="只能替换同类型组件的预设。")
                return
        self.kind = kind
        for name, (row, bar, text) in self.kind_buttons.items():
            active = name == kind
            bar.configure(bg=theme.ACCENT if active else theme.PANEL)
            text.configure(fg=theme.TEXT if active else theme.MUTED,
                           font=(theme.UI_FAMILY, 9, "bold") if active else (theme.UI_FAMILY, 9))
        self._refresh_presets()

    def _refresh_presets(self):
        self.scroll.clear()
        self.rows = []
        self.visible_indices = []
        self.presets = self.engine.recipes(self.kind)
        query = self.search.get().strip().casefold()
        matched = [i for i, item in enumerate(self.presets)
                   if not query or query in item.name.casefold()
                   or query in item.style.casefold()]
        self.visible_indices = matched
        if self.apply_uid:
            element = self.app.document.element(self.apply_uid)
            if element is not None and element.kind != self.kind:
                self.detail.configure(text="只能替换同类型组件的预设。")
        for index in matched:
            item = self.presets[index]
            row = tk.Frame(self.scroll.interior, bg=theme.CARD, height=44, cursor="hand2")
            row.pack(fill="x", padx=(0, 8), pady=2)
            row.pack_propagate(False)
            swatch = tk.Canvas(row, width=50, height=36, bg=theme.CARD,
                               highlightthickness=0, bd=0, cursor="hand2")
            swatch.pack(side="left", padx=6, pady=4)
            for j in range(50):
                color = _mix(item.color, item.color2, j / 49)
                swatch.create_line(j, 2, j, 34, fill=color)
            swatch.create_rectangle(0, 0, 49, 35, outline=theme.BORDER)
            name = tk.Label(row, text=item.name, bg=theme.CARD, fg=theme.TEXT, anchor="w",
                            font=(theme.UI_FAMILY, 9), cursor="hand2")
            name.pack(side="left", fill="both", expand=True, padx=(6, 0))
            style_name = self.engine.styles.get(self.kind, {}).get(item.style, item.style)
            meta = tk.Label(row, text=f"{style_name} · {item.count} 单元", bg=theme.CARD,
                            fg=theme.DIM, font=(theme.UI_FAMILY, 8), anchor="e",
                            cursor="hand2")
            meta.pack(side="right", padx=8)
            for widget in (row, name, meta, swatch):
                widget.bind("<Button-1>", lambda _e, i=index: self._select(i))
                widget.bind("<Double-Button-1>", lambda _e, i=index: self._confirm(i))
            self.rows.append(row)
        if not matched:
            label(self.scroll.interior, "没有匹配的预设。", fg=theme.DIM).pack(pady=30)
        self._select(matched[0] if matched else -1)

    def _select(self, index: int):
        self.selected_index = index
        for row in self.rows:
            row.configure(bg=theme.CARD)
        if index in self.visible_indices:
            position = self.visible_indices.index(index)
            self.rows[position].configure(bg=theme.ACCENT_DARK)
            item = self.presets[index]
            style_name = self.engine.styles.get(self.kind, {}).get(item.style, item.style)
            self.detail.configure(text=f"{item.name} · {style_name} · 颜色 {item.color} → {item.color2}")
        else:
            self.detail.configure(text="选择一个预设。")

    def _confirm(self, index: int | None = None):
        if index is not None:
            self.selected_index = index
        if self.selected_index < 0 or self.selected_index >= len(self.presets):
            return
        if self.apply_uid:
            self.app.apply_preset_to(self.apply_uid, self.kind, self.selected_index)
        else:
            self.app.add_layer(self.kind, self.selected_index)
        self.close()


def _mix(a: str, b: str, t: float) -> str:
    try:
        pa = tuple(int(a[i:i + 2], 16) for i in (1, 3, 5))
        pb = tuple(int(b[i:i + 2], 16) for i in (1, 3, 5))
    except (ValueError, IndexError):
        return a
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(pa, pb))


class ZipImportDialog(ModalDialog):
    def __init__(self, parent, app):
        super().__init__(parent, "导入 ZIP 模板包", width=780, height=520, resizable=True)
        self.app = app
        self.summary = None
        self._preview_photo = None
        body = self.body
        row = tk.Frame(body, bg=theme.PANEL)
        row.pack(fill="x")
        self.path_var = tk.StringVar()
        entry = tk.Entry(row, textvariable=self.path_var, bg=theme.CARD, fg=theme.TEXT,
                         insertbackground=theme.TEXT, relief="flat", bd=0,
                         font=(theme.UI_FAMILY, 9), highlightthickness=1,
                         highlightbackground=theme.BORDER, highlightcolor=theme.ACCENT_DIM)
        entry.pack(side="left", fill="x", expand=True, ipady=5)
        PillButton(row, "浏览…", self._browse, height=30).pack(side="left", padx=(8, 0))
        PillButton(row, "检查", self._inspect, kind="soft", height=30).pack(side="left", padx=(8, 0))
        self.info_frame = tk.Frame(body, bg=theme.PANEL)
        self.info_frame.pack(fill="both", expand=True, pady=(12, 0))
        self.message = label(body, "", fg=theme.MUTED, font=(theme.UI_FAMILY, 9),
                             wraplength=720, justify="left")
        self.message.pack(fill="x", pady=(8, 0))
        self.preview_label = tk.Label(self.info_frame, bg=theme.PANEL_ALT)
        self.preview_label.pack(side="left", anchor="n", padx=(0, 16))
        self.detail = tk.Frame(self.info_frame, bg=theme.PANEL)
        self.detail.pack(side="left", fill="both", expand=True)
        self.install_var = tk.BooleanVar(value=True)
        self.open_var = tk.BooleanVar(value=False)
        self.replace_var = tk.BooleanVar(value=False)
        self.preview_var = tk.BooleanVar(value=True)
        options = tk.Frame(body, bg=theme.PANEL_ALT)
        options.pack(fill="x", side="bottom", pady=(10, 0), ipady=4)
        for text, var in (("安装到 KrystallizeD Audio", self.install_var),
                          ("完成后在工坊打开", self.open_var),
                          ("覆盖同名模板", self.replace_var),
                          ("自动生成缺失预览图", self.preview_var)):
            DarkCheck(options, text, var).pack(
                side="left", padx=12, pady=6)
        self.target_label = label(body, f"目标：{app.settings.resolved_templates()}",
                                  fg=theme.DIM, font=(theme.UI_FAMILY, 8))
        self.target_label.pack(fill="x", side="bottom")
        PillButton(self.footer, "关闭", self.close).pack(side="right", padx=12)
        self.import_button = PillButton(self.footer, "导入", self._import, kind="primary")
        self.import_button.pack(side="right", padx=(0, 8))
        self.import_button.set_enabled(False)

    def _browse(self):
        path = filedialog.askopenfilename(parent=self, title="选择 ZIP 模板包",
                                          filetypes=[("ZIP 模板包", "*.zip"),
                                                     ("所有文件", "*.*")])
        if path:
            self.path_var.set(path)
            self._inspect()

    def _inspect(self):
        path = self.path_var.get().strip()
        if not path:
            return
        self.app.set_busy(True)
        self.message.configure(text="正在检查模板包…", fg=theme.MUTED)
        self.update_idletasks()
        try:
            summary = pack_mod.inspect_pack(path)
        except Exception as exc:
            self.summary = None
            self.import_button.set_enabled(False)
            self.message.configure(text=f"无法导入：{exc}", fg=theme.DANGER)
            self.preview_label.configure(image="")
            for child in self.detail.winfo_children():
                child.destroy()
            self.app.set_busy(False)
            return
        self.app.set_busy(False)
        self.summary = summary
        for child in self.detail.winfo_children():
            child.destroy()
        label(self.detail, summary.name, fg=theme.TEXT,
              font=(theme.UI_FAMILY, 15, "bold")).pack(anchor="w")
        meta = f"版本 {summary.version}"
        if summary.author:
            meta += f" · {summary.author}"
        if summary.legacy:
            meta += " · 普通 ZIP"
        label(self.detail, meta, fg=theme.MUTED, font=(theme.UI_FAMILY, 9)).pack(anchor="w", pady=(2, 8))
        if summary.description:
            label(self.detail, summary.description, fg=theme.TEXT, wraplength=380,
                  justify="left", font=(theme.UI_FAMILY, 9)).pack(anchor="w", pady=(0, 8))
        stats = f"图层 {summary.layer_count} 个"
        if summary.native_count:
            stats += f"（原生 {summary.native_count}）"
        stats += f" · 素材 {summary.asset_count} 个"
        label(self.detail, stats, fg=theme.MUTED, font=(theme.MONO_FAMILY, 8)).pack(anchor="w")
        if summary.tags:
            label(self.detail, "标签：" + "、".join(summary.tags), fg=theme.DIM,
                  font=(theme.UI_FAMILY, 8)).pack(anchor="w", pady=(4, 0))
        for warning in summary.warnings:
            label(self.detail, "提示：" + warning, fg=theme.WARN,
                  font=(theme.UI_FAMILY, 8), wraplength=380,
                  justify="left").pack(anchor="w", pady=(4, 0))
        if summary.preview is not None:
            image = summary.preview.copy()
            image.thumbnail((320, 180), Image.Resampling.LANCZOS)
            self._preview_photo = ImageTk.PhotoImage(image)
            self.preview_label.configure(image=self._preview_photo)
        else:
            self.preview_label.configure(image="", text="无预览图", width=34, height=12,
                                        fg=theme.DIM, font=(theme.UI_FAMILY, 9))
        self.message.configure(text="检查通过，可以导入。", fg=theme.OK)
        self.import_button.set_enabled(True)

    def _import(self):
        if self.summary is None:
            return
        path = Path(self.path_var.get().strip()).expanduser().resolve()
        if path != self.summary.path:
            self._inspect()
            if self.summary is None or self.summary.path != path:
                return
        install = self.install_var.get()
        target = self.app.settings.resolved_templates() if install else pack_mod.default_workspace_dir()
        self.app.set_busy(True)
        self.message.configure(text="正在导入…", fg=theme.MUTED)
        self.update_idletasks()
        try:
            result = pack_mod.install_pack(
                path, target, replace=self.replace_var.get(),
                generate_preview=self.preview_var.get())
        except Exception as exc:
            self.app.set_busy(False)
            self.message.configure(text=f"导入失败：{exc}", fg=theme.DANGER)
            return
        self.app.set_busy(False)
        self.close()
        self.app.on_zip_imported(result, install=install,
                                 open_after=self.open_var.get())


class ZipExportDialog(ModalDialog):
    def __init__(self, parent, app):
        super().__init__(parent, "导出 ZIP 模板包", width=680, height=690, resizable=True)
        self.app = app
        document = app.document
        body = self.body
        label(body, "导出说明", fg=theme.TEXT,
              font=(theme.UI_FAMILY, 12, "bold")).pack(anchor="w")
        label(body, "模板 JSON、用到的图片/视频素材和预览图会一起打包；"
                    "对方在 KrysForge 或 KrystallizeD 中导入即可使用。",
              fg=theme.MUTED, font=(theme.UI_FAMILY, 9), wraplength=580,
              justify="left").pack(anchor="w", pady=(2, 12))
        self.name = EntryRow(body, "模板名", document.name)
        self.name.pack(fill="x", pady=3)
        self.author = EntryRow(body, "作者", app.settings.last_author)
        self.author.pack(fill="x", pady=3)
        self.version = EntryRow(body, "版本", "1.0.0")
        self.version.pack(fill="x", pady=3)
        self.tags = EntryRow(body, "标签", "模板")
        self.tags.pack(fill="x", pady=3)
        self.desc = TextAreaRow(body, "说明", "", height=4)
        self.desc.pack(fill="x", pady=3)
        self.preview_time = LabeledSlider(body, "预览时间", low=0, high=app.duration,
                                          value=min(4.0, app.duration / 3), formatter=lambda v: f"{v:.1f}s")
        self.preview_time.pack(fill="x", pady=(8, 2))
        out_row = tk.Frame(body, bg=theme.PANEL)
        out_row.pack(fill="x", pady=(8, 2))
        label(out_row, "输出文件", fg=theme.MUTED, width=8, anchor="w").pack(side="left")
        self.out_var = tk.StringVar(value=str(Path(app.settings.last_dir or Path.home()) /
                                              pack_mod.default_pack_name(document.name)))
        entry = tk.Entry(out_row, textvariable=self.out_var, bg=theme.CARD, fg=theme.TEXT,
                         insertbackground=theme.TEXT, relief="flat", bd=0,
                         font=(theme.UI_FAMILY, 9), highlightthickness=1,
                         highlightbackground=theme.BORDER)
        entry.pack(side="left", fill="x", expand=True, ipady=4)
        PillButton(out_row, "…", self._browse, height=28).pack(side="left", padx=(6, 0))
        self.install_var = tk.BooleanVar(value=False)
        DarkCheck(body, "导出后同时安装到 KrystallizeD Audio", self.install_var).pack(anchor="w", pady=(10, 0))
        self.message = label(body, "", fg=theme.MUTED, font=(theme.UI_FAMILY, 9),
                             wraplength=580, justify="left")
        self.message.pack(fill="x", pady=(6, 0))
        PillButton(self.footer, "取消", self.close).pack(side="right", padx=12)
        PillButton(self.footer, "导出", self._export, kind="primary").pack(side="right", padx=(0, 8))

    def _browse(self):
        path = filedialog.asksaveasfilename(parent=self, title="导出模板包",
                                            defaultextension=".zip",
                                            initialfile=Path(self.out_var.get()).name,
                                            filetypes=[("ZIP 模板包", "*.zip")])
        if path:
            self.out_var.set(path)

    def _export(self):
        document = self.app.document
        output = Path(self.out_var.get().strip())
        self.app.set_busy(True)
        self.message.configure(text="正在打包并渲染预览图…", fg=theme.MUTED)
        self.update_idletasks()
        try:
            path = pack_mod.export_pack(
                document.layout, output, self.app.engine,
                name=self.name.get().strip() or document.name,
                author=self.author.get().strip(),
                description=self.desc.text.get("1.0", "end-1c").strip(),
                version=self.version.get().strip() or "1.0.0",
                tags=[t.strip() for t in self.tags.get().replace("，", ",").split(",") if t.strip()],
                preview_time=self.preview_time.get(),
                bpm=self.app.bpm, duration=self.app.duration,
                demo_title=self.app.preview_title, demo_artist=self.app.preview_artist)
            if self.install_var.get():
                pack_mod.install_pack(path, self.app.settings.resolved_templates(),
                                      replace=True, generate_preview=False)
        except Exception as exc:
            self.app.set_busy(False)
            self.message.configure(text=f"导出失败：{exc}", fg=theme.DANGER)
            return
        self.app.set_busy(False)
        self.app.settings.last_dir = str(Path(path).parent)
        self.app.settings.last_author = self.author.get().strip()
        save_settings(self.app.settings)
        self.close()
        self.app.notify(f"已导出模板包：{path}", timeout=6000)


class SettingsDialog(ModalDialog):
    def __init__(self, parent, app):
        super().__init__(parent, "设置与运行环境", width=720, height=560, resizable=True)
        self.app = app
        body = self.body
        label(body, "路径", fg=theme.TEXT, font=(theme.UI_FAMILY, 12, "bold")).pack(anchor="w")
        self.project = EntryRow(body, "源码目录", app.settings.project_dir or str(find_project() or ""),
                                width=40)
        self.project.pack(fill="x", pady=3)
        row = tk.Frame(body, bg=theme.PANEL)
        row.pack(fill="x", pady=(0, 8))
        PillButton(row, "浏览…", self._browse_project, height=26).pack(side="left")
        PillButton(row, "检测", self._check, height=26).pack(side="left", padx=(6, 0))
        PillButton(row, "打开目录", self._open_project, height=26).pack(side="left", padx=(6, 0))
        self.templates = EntryRow(body, "模板目录", str(app.settings.resolved_templates()), width=40)
        self.templates.pack(fill="x", pady=3)
        row = tk.Frame(body, bg=theme.PANEL)
        row.pack(fill="x", pady=(0, 8))
        PillButton(row, "浏览…", self._browse_templates, height=26).pack(side="left")
        PillButton(row, "使用默认", self._default_templates, height=26).pack(side="left", padx=(6, 0))
        PillButton(row, "打开", self._open_templates, height=26).pack(side="left", padx=(6, 0))
        divider(body, pady=10)
        label(body, "运行环境", fg=theme.TEXT, font=(theme.UI_FAMILY, 12, "bold")).pack(anchor="w")
        self.status = label(body, "", fg=theme.MUTED, font=(theme.MONO_FAMILY, 8),
                            justify="left", wraplength=660)
        self.status.pack(fill="x", pady=(4, 8))
        self._check()
        divider(body, pady=8)
        label(body, f"KrysForge {APP_VERSION}", fg=theme.DIM,
              font=(theme.UI_FAMILY, 8)).pack(anchor="w")
        label(body, "本工具不会修改 KrystallizeD Audio 的原项目文件；"
                    "所有配置、缓存和导出内容都保存在独立目录中。",
              fg=theme.DIM, font=(theme.UI_FAMILY, 8), wraplength=660,
              justify="left").pack(anchor="w", pady=(2, 0))
        PillButton(self.footer, "保存", self._save, kind="primary").pack(side="right", padx=12)
        PillButton(self.footer, "取消", self.close).pack(side="right", padx=(0, 8))

    def _browse_project(self):
        path = filedialog.askdirectory(parent=self, title="选择 KrystallizeD Audio 源码目录")
        if path:
            self.project.set(path)

    def _browse_templates(self):
        path = filedialog.askdirectory(parent=self, title="选择模板目录")
        if path:
            self.templates.set(path)

    def _default_templates(self):
        self.templates.set(str(user_templates_dir()))

    def _open_project(self):
        path = Path(self.project.get().strip())
        if path.is_dir():
            _open_folder(path)

    def _open_templates(self):
        path = Path(self.templates.get().strip())
        try:
            path.mkdir(parents=True, exist_ok=True)
            _open_folder(path)
        except OSError as exc:
            messagebox.showerror("无法打开", str(exc), parent=self)

    def _check(self):
        project = find_project(self.project.get().strip() or None)
        if project is None:
            self.status.configure(text="未找到 KrystallizeD Audio 源码目录（需要包含 krystallized/layout.py）。",
                                  fg=theme.DANGER)
            return
        try:
            import cv2
            cv2_version = getattr(cv2, "__version__", "?")
        except ImportError:
            cv2_version = "未安装"
        import sys
        lines = [
            f"源码：{project}",
            f"Python：{sys.version.split()[0]}    OpenCV：{cv2_version}",
            f"模板目录：{self.templates.get().strip()}",
            f"配置文件：{app_config_path()}",
        ]
        if cv2_version == "未安装":
            lines.append("问题：缺少 OpenCV，请运行 pip install -r requirements.txt。")
            self.status.configure(text="\n".join(lines), fg=theme.WARN)
        else:
            lines.append("环境正常。")
            self.status.configure(text="\n".join(lines), fg=theme.OK)

    def _save(self):
        project = self.project.get().strip()
        templates = self.templates.get().strip()
        if project:
            found = find_project(project)
            if found is None:
                messagebox.showerror("路径无效",
                                     f"该目录不是 KrystallizeD Audio 源码目录：\n{project}",
                                     parent=self)
                return
            project = str(found)
        if not templates:
            messagebox.showerror("路径无效", "请填写模板目录。", parent=self)
            return
        self.dialog_result = (project, templates)
        self.close()


def app_config_path() -> str:
    from ..config import config_path

    return str(config_path())


def _open_folder(path: Path):
    try:
        os.startfile(str(path))  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        pass


class LibraryDialog(ModalDialog):
    def __init__(self, parent, app):
        super().__init__(parent, "模板库", width=900, height=640, resizable=True)
        self.app = app
        self._thumbs = []
        body = self.body
        self.tabs = tk.Frame(body, bg=theme.PANEL)
        self.tabs.pack(fill="x")
        self.content = tk.Frame(body, bg=theme.PANEL)
        self.content.pack(fill="both", expand=True, pady=(10, 0))
        self.tab_buttons = {}
        for key, text in (("builtin", "内置主题"), ("installed", "我的模板")):
            button = PillButton(self.tabs, text, lambda k=key: self._show(k),
                                kind="soft", height=30)
            button.pack(side="left", padx=(0, 8))
            self.tab_buttons[key] = button
        self._show("builtin")
        PillButton(self.footer, "关闭", self.close).pack(side="right", padx=12)

    def _clear(self):
        for child in self.content.winfo_children():
            child.destroy()

    def _show(self, key):
        self._clear()
        if key == "builtin":
            scroll = ScrollFrame(self.content, bg=theme.PANEL)
            scroll.pack(fill="both", expand=True)
            grid = tk.Frame(scroll.interior, bg=theme.PANEL)
            grid.pack(fill="both", expand=True)
            for index, (starter, name, desc, color) in enumerate(STARTERS):
                card = StarterCard(grid, starter, name, desc, color, self._load_starter)
                card.grid(row=index // 3, column=index % 3, padx=(0, 12), pady=(0, 12))
        else:
            templates = pack_mod.scan_templates(self.app.settings.resolved_templates())
            top = tk.Frame(self.content, bg=theme.PANEL)
            top.pack(fill="x", pady=(0, 8))
            label(top, f"目录：{self.app.settings.resolved_templates()}", fg=theme.DIM,
                  font=(theme.UI_FAMILY, 8)).pack(side="left")
            PillButton(top, "刷新", lambda: self._show("installed"), height=26).pack(side="right")
            PillButton(top, "打开目录", lambda: _open_folder(self.app.settings.resolved_templates()),
                       height=26).pack(side="right", padx=(0, 6))
            scroll = ScrollFrame(self.content, bg=theme.PANEL)
            scroll.pack(fill="both", expand=True)
            if not templates:
                label(scroll.interior, "还没有安装模板。\n使用“导入 ZIP 模板包”或把 JSON 放进模板目录。",
                      fg=theme.DIM, justify="center").pack(pady=50)
                return
            for item in templates:
                row = tk.Frame(scroll.interior, bg=theme.CARD, height=66, cursor="hand2")
                row.pack(fill="x", pady=2, padx=(0, 8))
                row.pack_propagate(False)
                thumb = self._load_thumb(item["preview"], (96, 54))
                canvas = tk.Canvas(row, width=96, height=54, bg=theme.PANEL_ALT,
                                   highlightthickness=0, bd=0, cursor="hand2")
                canvas.pack(side="left", padx=6, pady=6)
                if thumb:
                    canvas.create_image(0, 0, anchor="nw", image=thumb)
                    self._thumbs.append(thumb)
                else:
                    canvas.create_text(48, 27, text="无预览", fill=theme.DIM,
                                       font=(theme.UI_FAMILY, 8))
                info = tk.Frame(row, bg=theme.CARD, cursor="hand2")
                info.pack(side="left", fill="both", expand=True)
                tk.Label(info, text=item["name"], bg=theme.CARD, fg=theme.TEXT,
                         font=(theme.UI_FAMILY, 10, "bold"), anchor="w").pack(fill="x", pady=(10, 0))
                meta = item["author"] or "本地模板"
                if item["version"]:
                    meta += f" · v{item['version']}"
                tk.Label(info, text=meta, bg=theme.CARD, fg=theme.MUTED,
                         font=(theme.UI_FAMILY, 8), anchor="w").pack(fill="x")
                actions = tk.Frame(row, bg=theme.CARD)
                actions.pack(side="right", padx=8)
                PillButton(actions, "打开", lambda p=item["json"]: self._load_path(p),
                           kind="ghost", height=26).pack(side="left", padx=2)
                PillButton(actions, "卸载", lambda n=item["name"]: self._uninstall(n),
                           kind="danger", height=26).pack(side="left", padx=2)
                for widget in (row, info):
                    widget.bind("<Double-Button-1>", lambda _e, p=item["json"]: self._load_path(p))

    def _load_thumb(self, path, size):
        if not path:
            return None
        try:
            with Image.open(path) as image:
                image = image.convert("RGB")
                image.thumbnail(size, Image.Resampling.LANCZOS)
                return ImageTk.PhotoImage(image)
        except (OSError, ValueError):
            return None

    def _load_starter(self, key, confirm=False):
        self.close()
        self.app.load_starter(key)

    def _load_path(self, path):
        self.close()
        self.app.open_template_path(path)

    def _uninstall(self, name):
        if not messagebox.askyesno("卸载模板", f"从模板目录删除「{name}」及其素材？",
                                   parent=self):
            return
        pack_mod.uninstall(name, self.app.settings.resolved_templates())
        self._show("installed")


def show_help(parent):
    dialog = ModalDialog(parent, "使用手册", width=760, height=640, resizable=True)
    text = tk.Text(dialog.body, bg=theme.CARD, fg=theme.TEXT, insertbackground=theme.TEXT,
                   relief="flat", bd=0, wrap="word", padx=16, pady=12,
                   font=(theme.UI_FAMILY, 9), highlightthickness=0)
    scroll = ttk.Scrollbar(dialog.body, orient="vertical", command=text.yview)
    text.configure(yscrollcommand=scroll.set)
    text.pack(side="left", fill="both", expand=True)
    scroll.pack(side="right", fill="y")
    text.insert("1.0", HELP_TEXT)
    text.configure(state="disabled")
    PillButton(dialog.footer, "关闭", dialog.close, kind="primary").pack(side="right", padx=12)
    dialog.show()


HELP_TEXT = """KrysForge 模板工坊 — 快速上手

一、界面
· 左侧“图层”：显示 / 隐藏、锁定、上移下移、复制、删除。点击图层即可在画布上选中。
· 中间画布：拖动移动，拖动八个手柄缩放，Shift 保持宽高比；Ctrl+滚轮缩放视图。
· 右侧“图层参数”：变换、外观、音乐响应和关键帧。“场景参数”里是主题、节拍、镜头、光效、调色、背景和演示设置。
· 底部时间轴：拖动播放头；青色菱形是当前图层的关键帧。

二、制作模板
1. “文件 → 新建”选择主题或空白画布。
2. 左侧“添加图层”从 11 类组件和 80+ 预设中挑选。
3. 用画布或右侧滑块调整位置与样式；选择驱动信号和作用参数，让图层跟拍。
4. 把播放头移到目标时间，在“关键帧”里点击“在播放头添加 / 更新”，再修改参数即可自动生成动画。
5. 按空格试听合成节拍，确认画面响应。
6. Ctrl+S 保存模板 JSON；保存时素材会保持相对路径。

三、导入 ZIP 模板包
· “文件 → 导入 ZIP 模板包”，选择 ZIP 后会先检查并显示模板信息、图层数与预览图。
· 勾选“安装到 KrystallizeD Audio”后，模板会写入原版“我的模板”目录：
  %APPDATA%\\KrystallizeD Audio\\templates
· 打开 KrystallizeD Audio，在“模板库 → 我的模板”中即可看到新模板。
· 不勾选安装时，会解压到 KrysForge 工作区，仅用于在工坊中查看和编辑。
· 支持没有 manifest.json 的普通压缩包，只要包内有一份可加载的模板 JSON。

四、导出 ZIP 模板包
· “文件 → 导出 ZIP 模板包”，填写名称、作者、说明和标签。
· KrysForge 会把模板 JSON、全部图片/视频素材和预览图一起打包，模板内使用相对路径。
· 对方在 KrysForge 中导入，或解压后把 JSON 放入模板目录即可使用。

五、兼容与安全
· 模板由 KrystallizeD Audio 自己的数据模型读写，版本 1–4 均可加载，保存为版本 4。
· 导入时会拒绝路径穿越、符号链接、加密 ZIP、超大文件和重复条目。
· 视频素材需要系统里有 FFmpeg（与原版要求相同）。

六、快捷键
Ctrl+N 新建   Ctrl+O 打开   Ctrl+S 保存   Ctrl+Shift+S 另存为
Ctrl+Z 撤销   Ctrl+Y 重做   Ctrl+D 复制图层   Delete 删除图层
Space 播放 / 暂停   Esc 取消选择   F5 刷新预览   Ctrl+I 导入 ZIP   Ctrl+E 导出 ZIP

七、常见问题
· 看不到新安装的模板：确认原版已关闭再打开模板库；模板目录可在“设置”中查看。
· 预览很卡：降低“演示时长”或关闭其他程序；预览固定使用 960×540 渲染。
· 视频背景不动：视频需要 FFmpeg，且预览时间轴只取视频对应时间。
· 原生主题图层的部分样式由主题决定；想完全自由控制可选“图层 → 转为自由图层”。
"""


def show_about(parent):
    messagebox.showinfo(
        "关于 KrysForge",
        f"{APP_TITLE} {APP_VERSION}\n\n"
        "KrystallizeD Audio 的模板制作与 ZIP 分发工具。\n"
        "预览由 KrystallizeD Audio 的原版渲染内核生成。\n\n"
        "本项目不修改原项目代码；原项目及其素材遵循各自许可。\n"
        f"源码目录约定：../{PROJECT_FOLDER}",
        parent=parent)


