"""左侧图层列表。"""
from __future__ import annotations

import tkinter as tk
from typing import Callable

from . import theme
from .widgets import IconButton, PillButton, ScrollFrame, Tooltip, mix_color, round_rect

KIND_GLYPHS = {
    "spectrum": "≋", "wave": "∿", "lens": "◎", "cover": "▣", "text": "T",
    "image": "▧", "progress": "▭", "shape": "◇", "particles": "✦",
    "light": "☀", "background": "▤",
}


class LayerRow(tk.Frame):
    def __init__(self, master, app, entry: dict, selected: bool,
                 on_select: Callable[[str], None],
                 on_toggle: Callable[[str, str], None]):
        super().__init__(master, bg=theme.ACCENT_DARK if selected else theme.PANEL,
                         height=54, cursor="hand2")
        self.pack_propagate(False)
        self.app = app
        self.uid = entry["uid"]
        self.entry = entry
        self.selected = selected
        bg = theme.ACCENT_DARK if selected else theme.PANEL
        if selected:
            tk.Frame(self, bg=theme.ACCENT, width=3).pack(side="left", fill="y")
        # 图标
        self.icon = tk.Canvas(self, width=34, height=34, bg=bg, highlightthickness=0,
                              bd=0, cursor="hand2")
        self.icon.pack(side="left", padx=(10, 8), pady=10)
        color = theme.kind_color(entry["kind"])
        round_rect(self.icon, 1, 1, 33, 33, 8, fill=mix_color(color, theme.BG, .72),
                   outline=mix_color(color, theme.BG, .45))
        self.icon.create_text(17, 17, text=KIND_GLYPHS.get(entry["kind"], "◆"),
                              fill=color, font=(theme.UI_FAMILY, 13, "bold"))
        # 文字
        text = tk.Frame(self, bg=bg, cursor="hand2")
        text.pack(side="left", fill="both", expand=True, pady=(8, 6))
        name = entry["name"] if len(entry["name"]) <= 14 else entry["name"][:13] + "…"
        self.name_label = tk.Label(text, text=name, bg=bg,
                                   fg=theme.TEXT if entry["visible"] else theme.DIM,
                                   font=(theme.UI_FAMILY, 10, "bold" if selected else "normal"),
                                   anchor="w", cursor="hand2")
        self.name_label.pack(fill="x")
        style = app.engine.styles.get(entry["kind"], {}).get(entry["style"], entry["style"])
        bits = [style]
        if entry["native"]:
            bits.append("原生")
        if entry["keys"]:
            bits.append(f"{entry['keys']} 关键帧")
        subtitle = " · ".join(bits)
        self.sub_label = tk.Label(text, text=subtitle, bg=bg, fg=theme.MUTED if entry["visible"] else theme.DIM,
                                  font=(theme.UI_FAMILY, 8), anchor="w", cursor="hand2")
        self.sub_label.pack(fill="x")
        # 右侧按钮
        self.eye = IconButton(self, "●" if entry["visible"] else "○",
                              lambda: on_toggle(self.uid, "visible"), size=22,
                              color=theme.ACCENT if entry["visible"] else theme.DIM,
                              bg=bg, tooltip="显示 / 隐藏")
        self.eye.pack(side="right", padx=(0, 2))
        self.lock = IconButton(self, "■" if entry["locked"] else "□",
                               lambda: on_toggle(self.uid, "locked"), size=22,
                               color=theme.WARN if entry["locked"] else theme.DIM,
                               bg=bg, tooltip="锁定 / 解锁")
        self.lock.pack(side="right", padx=(0, 2))
        for widget in (self, text, self.name_label, self.sub_label, self.icon):
            widget.bind("<Button-1>", lambda _e, uid=self.uid: on_select(uid))
        if selected:
            tk.Frame(self, bg=theme.ACCENT_DARK, height=1).pack(side="bottom", fill="x")


class LayerPanel(tk.Frame):
    def __init__(self, master, app, *, on_add, on_select, on_toggle, on_move, on_duplicate,
                 on_delete, on_focus):
        super().__init__(master, bg=theme.PANEL, width=292)
        self.pack_propagate(False)
        self.app = app
        self.on_add = on_add
        self.on_select_cb = on_select
        self.on_toggle = on_toggle
        self.on_move = on_move
        self.on_duplicate = on_duplicate
        self.on_delete = on_delete
        self.on_focus = on_focus
        header = tk.Frame(self, bg=theme.PANEL, height=46)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(header, text="图层", bg=theme.PANEL, fg=theme.TEXT,
                 font=(theme.UI_FAMILY, 12, "bold")).pack(side="left", padx=16, pady=12)
        self.count_label = tk.Label(header, text="", bg=theme.PANEL, fg=theme.DIM,
                                    font=(theme.MONO_FAMILY, 8))
        self.count_label.pack(side="right", padx=16)
        tk.Frame(self, bg=theme.BORDER, height=1).pack(fill="x")
        self.add_button = PillButton(self, "＋  添加图层", self.on_add, kind="soft",
                                     height=34, font=(theme.UI_FAMILY, 10, "bold"))
        self.add_button.pack(fill="x", padx=14, pady=(12, 10))
        self.scroll = ScrollFrame(self, bg=theme.PANEL)
        self.scroll.pack(fill="both", expand=True)
        tk.Frame(self, bg=theme.BORDER, height=1).pack(fill="x")
        footer = tk.Frame(self, bg=theme.PANEL, height=40)
        footer.pack(fill="x")
        footer.pack_propagate(False)
        self.up = IconButton(footer, "↑", lambda: self.on_move(1), size=26,
                             bg=theme.PANEL, tooltip="上移一层")
        self.down = IconButton(footer, "↓", lambda: self.on_move(-1), size=26,
                               bg=theme.PANEL, tooltip="下移一层")
        self.copy = IconButton(footer, "复", lambda: self.on_duplicate(), size=26,
                               bg=theme.PANEL, tooltip="复制图层 (Ctrl+D)")
        self.delete = IconButton(footer, "删", lambda: self.on_delete(), size=26,
                                 bg=theme.PANEL, tooltip="删除图层 (Delete)",
                                 color=theme.DANGER, hover_color=theme.DANGER)
        self.focus = IconButton(footer, "◎", lambda: self.on_focus(), size=26,
                                bg=theme.PANEL, tooltip="定位到画布中心")
        for button in (self.up, self.down, self.copy, self.delete, self.focus):
            button.pack(side="left", padx=(10, 0), pady=7)
        self.empty_label = tk.Label(self.scroll.interior, text="还没有图层\n点击上方按钮开始",
                                    bg=theme.PANEL, fg=theme.DIM, justify="center",
                                    font=(theme.UI_FAMILY, 9))

    def refresh(self) -> None:
        scroll_pos = self.scroll.canvas.yview()
        self.scroll.clear()
        document = self.app.document
        entries = document.outline() if document else []
        self.count_label.configure(text=f"{len(entries)} / {self.app.engine.max_layers}")
        if not entries:
            self.empty_label = tk.Label(self.scroll.interior,
                                        text="还没有图层\n点击上方按钮开始",
                                        bg=theme.PANEL, fg=theme.DIM, justify="center",
                                        font=(theme.UI_FAMILY, 9))
            self.empty_label.pack(pady=40)
        for entry in entries:
            row = LayerRow(self.scroll.interior, self.app, entry,
                           entry["uid"] == document.selection,
                           self.on_select_cb, self.on_toggle)
            row.pack(fill="x", padx=(8, 4), pady=(0, 2))
            row.bind("<Double-Button-1>", lambda _e, uid=entry["uid"]: self.on_focus(uid))
        self.update_idletasks()
        try:
            self.scroll.canvas.yview_moveto(scroll_pos[0])
        except tk.TclError:
            pass

    def select_uid(self, uid: str) -> None:
        self.on_select_cb(uid)

