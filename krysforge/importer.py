"""独立 ZIP 模板包导入器：不打开模板工坊也能安装模板。"""
from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from . import pack as pack_mod
from .compat import EngineUnavailable, load_engine
from .config import APP_TITLE, APP_VERSION, load_settings, save_settings
from .ui import theme
from .ui.widgets import DarkCheck, ModalDialog, PillButton, label


class ImportWindow:
    def __init__(self, root: tk.Tk, settings, engine):
        self.root = root
        self.settings = settings
        self.engine = engine
        self.summary = None
        self._preview = None
        root.title(f"导入 ZIP 模板包 — {APP_TITLE} {APP_VERSION}")
        root.geometry("760x560")
        root.minsize(680, 480)
        root.configure(bg=theme.PANEL)
        theme.setup(root)
        header = tk.Frame(root, bg=theme.PANEL, height=64)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(header, text="导入 ZIP 模板包", bg=theme.PANEL, fg=theme.TEXT,
                 font=(theme.UI_FAMILY, 16, "bold")).pack(side="left", padx=20, pady=16)
        tk.Label(header, text="安装到 KrystallizeD Audio 的“我的模板”",
                 bg=theme.PANEL, fg=theme.MUTED,
                 font=(theme.UI_FAMILY, 9)).pack(side="left", pady=20)
        tk.Frame(root, bg=theme.BORDER, height=1).pack(fill="x")
        body = tk.Frame(root, bg=theme.PANEL)
        body.pack(fill="both", expand=True, padx=20, pady=14)
        row = tk.Frame(body, bg=theme.PANEL)
        row.pack(fill="x")
        self.path_var = tk.StringVar()
        entry = tk.Entry(row, textvariable=self.path_var, bg=theme.CARD, fg=theme.TEXT,
                         insertbackground=theme.TEXT, relief="flat", bd=0,
                         font=(theme.UI_FAMILY, 9), highlightthickness=1,
                         highlightbackground=theme.BORDER)
        entry.pack(side="left", fill="x", expand=True, ipady=5)
        PillButton(row, "浏览…", self._browse, height=30).pack(side="left", padx=(8, 0))
        PillButton(row, "检查", self._inspect, kind="soft", height=30).pack(side="left", padx=(8, 0))
        preview = tk.Frame(body, bg=theme.PANEL)
        preview.pack(fill="both", expand=True, pady=(14, 0))
        self.preview_label = tk.Label(preview, bg=theme.PANEL_ALT, width=40, height=12,
                                      text="选择 ZIP 模板包后点击“检查”", fg=theme.DIM,
                                      font=(theme.UI_FAMILY, 9))
        self.preview_label.pack(side="left", anchor="n", padx=(0, 16))
        self.detail = tk.Frame(preview, bg=theme.PANEL)
        self.detail.pack(side="left", fill="both", expand=True)
        self.message = label(body, "", fg=theme.MUTED, font=(theme.UI_FAMILY, 9),
                             wraplength=680, justify="left")
        self.message.pack(fill="x", pady=(10, 0))
        options = tk.Frame(body, bg=theme.PANEL)
        options.pack(fill="x", pady=(10, 0))
        self.replace_var = tk.BooleanVar(value=False)
        DarkCheck(options, "覆盖同名模板", self.replace_var).pack(side="left")
        self.target = label(body, f"目标：{settings.resolved_templates()}", fg=theme.DIM,
                            font=(theme.UI_FAMILY, 8))
        self.target.pack(fill="x", pady=(6, 0))
        footer = tk.Frame(root, bg=theme.PANEL_ALT, height=58)
        footer.pack(fill="x", side="bottom")
        footer.pack_propagate(False)
        self.install_button = PillButton(footer, "安装模板", self._install, kind="primary")
        self.install_button.pack(side="right", padx=(0, 18), pady=13)
        self.install_button.set_enabled(False)
        PillButton(footer, "关闭", root.destroy, kind="ghost").pack(side="right", padx=8, pady=13)
        PillButton(footer, "打开模板目录", self._open_folder, kind="ghost").pack(
            side="left", padx=18, pady=13)

    def _browse(self):
        path = filedialog.askopenfilename(parent=self.root, title="选择 ZIP 模板包",
                                          filetypes=[("ZIP 模板包", "*.zip"),
                                                     ("所有文件", "*.*")])
        if path:
            self.path_var.set(path)
            self._inspect()

    def _inspect(self):
        path = self.path_var.get().strip()
        if not path:
            return
        self.message.configure(text="正在检查…", fg=theme.MUTED)
        self.root.update_idletasks()
        try:
            summary = pack_mod.inspect_pack(path)
        except Exception as exc:
            self.summary = None
            self.install_button.set_enabled(False)
            self.message.configure(text=f"无法导入：{exc}", fg=theme.DANGER)
            return
        self.summary = summary
        for child in self.detail.winfo_children():
            child.destroy()
        label(self.detail, summary.name, fg=theme.TEXT,
              font=(theme.UI_FAMILY, 15, "bold")).pack(anchor="w")
        meta = f"版本 {summary.version}"
        if summary.author:
            meta += f" · {summary.author}"
        label(self.detail, meta, fg=theme.MUTED, font=(theme.UI_FAMILY, 9)).pack(anchor="w", pady=(2, 8))
        if summary.description:
            label(self.detail, summary.description, fg=theme.TEXT, wraplength=420,
                  justify="left", font=(theme.UI_FAMILY, 9)).pack(anchor="w", pady=(0, 8))
        label(self.detail, f"图层 {summary.layer_count} 个 · 素材 {summary.asset_count} 个",
              fg=theme.MUTED, font=(theme.MONO_FAMILY, 8)).pack(anchor="w")
        for warning in summary.warnings:
            label(self.detail, "提示：" + warning, fg=theme.WARN,
                  font=(theme.UI_FAMILY, 8), wraplength=420,
                  justify="left").pack(anchor="w", pady=(4, 0))
        if summary.preview is not None:
            from PIL import ImageTk
            image = summary.preview.copy()
            image.thumbnail((360, 202))
            self._preview = ImageTk.PhotoImage(image)
            self.preview_label.configure(image=self._preview, text="", width=360, height=202)
        else:
            self.preview_label.configure(image="", text="无预览图", width=40, height=12)
        self.message.configure(text="检查通过，可以安装。", fg=theme.OK)
        self.install_button.set_enabled(True)

    def _install(self):
        if self.summary is None:
            return
        path = Path(self.path_var.get().strip()).expanduser().resolve()
        if path != self.summary.path:
            self._inspect()
            if self.summary is None or self.summary.path != path:
                return
        target = self.settings.resolved_templates()
        self.message.configure(text="正在安装…", fg=theme.MUTED)
        self.root.update_idletasks()
        try:
            result = pack_mod.install_pack(path, target, replace=self.replace_var.get())
        except Exception as exc:
            self.message.configure(text=f"安装失败：{exc}", fg=theme.DANGER)
            return
        self.message.configure(text=f"已安装：{result.json_path}", fg=theme.OK)
        messagebox.showinfo("安装完成",
                            f"已安装「{result.name}」。\n\n模板文件：{result.json_path}\n\n"
                            "打开 KrystallizeD Audio，在“模板库 → 我的模板”中即可看到它。",
                            parent=self.root)

    def _open_folder(self):
        path = self.settings.resolved_templates()
        try:
            path.mkdir(parents=True, exist_ok=True)
            import os
            os.startfile(str(path))  # type: ignore[attr-defined]
        except OSError as exc:
            messagebox.showerror("无法打开目录", str(exc), parent=self.root)


def launch() -> int:
    settings = load_settings()
    try:
        engine = load_engine(settings.project_dir or None)
    except EngineUnavailable as exc:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("运行环境未就绪", str(exc), parent=root)
        root.destroy()
        return 1
    settings.project_dir = str(engine.root)
    save_settings(settings)
    root = tk.Tk()
    ImportWindow(root, settings, engine)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(launch())
