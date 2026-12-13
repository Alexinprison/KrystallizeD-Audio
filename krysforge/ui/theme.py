"""深色主题配色与 ttk 样式。"""
from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

BG = "#0A0D14"
PANEL = "#10141D"
PANEL_ALT = "#151A25"
CARD = "#161C28"
CARD_HOVER = "#1C2331"
BORDER = "#222A39"
BORDER_SOFT = "#1A2130"
BORDER_LIGHT = "#2E394D"
TEXT = "#E9EEF8"
MUTED = "#8C97AB"
DIM = "#5C687D"
ACCENT = "#5EEAD4"
ACCENT_DIM = "#2A6A66"
ACCENT_DARK = "#123B39"
ACCENT_INK = "#062A28"
PURPLE = "#B78CFF"
PINK = "#FF7AB6"
BLUE = "#7DB8FF"
DANGER = "#FF6B81"
WARN = "#FFC46B"
OK = "#7EE2B8"

UI_FAMILY = "Microsoft YaHei UI"
MONO_FAMILY = "Cascadia Mono"

KIND_COLORS = {
    "spectrum": "#4DD9C8",
    "wave": "#6FA8FF",
    "lens": "#B78CFF",
    "cover": "#FFB86B",
    "text": "#FF8FC4",
    "image": "#7BD3FF",
    "progress": "#9BE37A",
    "shape": "#C6A8FF",
    "particles": "#FFD479",
    "light": "#FF9E7A",
    "background": "#7F8CA6",
}


def pick_font(root: tk.Misc, candidates: tuple[str, ...], fallback: str) -> str:
    try:
        available = set(tkfont.families(root))
    except tk.TclError:
        return fallback
    for name in candidates:
        if name in available:
            return name
    return fallback


class Fonts:
    def __init__(self, root: tk.Misc):
        family = pick_font(root, (UI_FAMILY, "Microsoft YaHei", "Segoe UI", "Arial"), "TkDefaultFont")
        mono = pick_font(root, (MONO_FAMILY, "Consolas", "Courier New"), "TkFixedFont")
        self.family = family
        self.mono_family = mono
        self.body = (family, 10)
        self.small = (family, 9)
        self.tiny = (family, 8)
        self.bold = (family, 10, "bold")
        self.section = (family, 10, "bold")
        self.title = (family, 15, "bold")
        self.brand = (family, 17, "bold")
        self.mono = (mono, 9)
        self.mono_big = (mono, 11)
        self.icon = (family, 12, "bold")


def setup(root: tk.Misc) -> Fonts:
    fonts = Fonts(root)
    root.option_add("*Font", fonts.body)
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass
    style.configure(".", background=PANEL, foreground=TEXT, fieldbackground=CARD,
                    bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER,
                    troughcolor=BG, font=fonts.body)
    style.configure("TFrame", background=PANEL)
    style.configure("TLabel", background=PANEL, foreground=TEXT)
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Small.TLabel", foreground=MUTED, font=fonts.small)
    style.configure("TButton", background=CARD, foreground=TEXT, borderwidth=0,
                    focusthickness=0, padding=(10, 5))
    style.map("TButton",
              background=[("active", CARD_HOVER), ("pressed", ACCENT_DARK), ("disabled", PANEL_ALT)],
              foreground=[("disabled", DIM), ("active", TEXT)])
    style.configure("Accent.TButton", background=ACCENT, foreground=ACCENT_INK,
                    borderwidth=0, padding=(14, 6))
    style.map("Accent.TButton",
              background=[("active", "#7CF2DF"), ("pressed", "#49CDBA")],
              foreground=[("active", ACCENT_INK)])
    style.configure("Ghost.TButton", background=PANEL, foreground=MUTED,
                    borderwidth=0, padding=(8, 4))
    style.map("Ghost.TButton", background=[("active", CARD)],
              foreground=[("active", TEXT)])
    style.configure("TEntry", fieldbackground=CARD, foreground=TEXT,
                    insertcolor=TEXT, bordercolor=BORDER, padding=(6, 4))
    style.map("TEntry", bordercolor=[("focus", ACCENT_DIM)])
    style.configure("TCombobox", fieldbackground=CARD, background=CARD, foreground=TEXT,
                    arrowcolor=MUTED, bordercolor=BORDER, padding=(6, 4))
    style.map("TCombobox",
              fieldbackground=[("readonly", CARD), ("disabled", PANEL_ALT)],
              foreground=[("readonly", TEXT), ("disabled", DIM)],
              bordercolor=[("focus", ACCENT_DIM), ("hover", BORDER)],
              selectbackground=[("readonly", CARD)],
              selectforeground=[("readonly", TEXT)])
    style.configure("TCheckbutton", background=PANEL, foreground=TEXT, indicatorcolor=CARD,
                    indicatorrelief="flat", padding=(2, 2))
    style.map("TCheckbutton",
              background=[("active", PANEL)],
              foreground=[("disabled", DIM)],
              indicatorcolor=[("selected", ACCENT), ("active", ACCENT_DIM)])
    style.configure("TRadiobutton", background=PANEL, foreground=TEXT,
                    indicatorcolor=CARD)
    style.map("TRadiobutton", indicatorcolor=[("selected", ACCENT)],
              background=[("active", PANEL)])
    style.configure("TScale", background=PANEL, troughcolor=BG, bordercolor=BG,
                    lightcolor=ACCENT, darkcolor=ACCENT, sliderrelief="flat",
                    sliderlength=15, gripcount=0)
    style.map("TScale", background=[("active", ACCENT)],
              lightcolor=[("active", "#8CF5E4")], darkcolor=[("active", "#8CF5E4")])
    style.configure("TScrollbar", background=PANEL_ALT, troughcolor=PANEL,
                    bordercolor=PANEL, arrowcolor=MUTED, width=9)
    style.map("TScrollbar", background=[("active", CARD_HOVER)])
    style.configure("TSpinbox", fieldbackground=CARD, foreground=TEXT, background=CARD,
                    arrowcolor=MUTED, bordercolor=BORDER, padding=(5, 3))
    style.configure("TSeparator", background=BORDER_SOFT)
    return fonts


def kind_color(kind: str) -> str:
    return KIND_COLORS.get(kind, ACCENT)
