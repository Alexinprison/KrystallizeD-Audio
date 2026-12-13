"""自绘控件：按钮、滚动区、滑块、颜色选择、折叠面板等。"""
from __future__ import annotations

import math
import tkinter as tk
from tkinter import colorchooser, ttk
from tkinter import font as tkfont
from typing import Callable

from . import theme


def round_rect(canvas: tk.Canvas, x1, y1, x2, y2, radius=8, **kwargs):
    radius = max(0, min(radius, (x2 - x1) / 2, (y2 - y1) / 2))
    points = [
        x1 + radius, y1, x2 - radius, y1, x2, y1, x2, y1 + radius,
        x2, y2 - radius, x2, y2, x2 - radius, y2, x1 + radius, y2,
        x1, y2, x1, y2 - radius, x1, y1 + radius, x1, y1,
    ]
    return canvas.create_polygon(points, smooth=True, splinesteps=12, **kwargs)


class PillButton(tk.Canvas):
    """胶囊按钮，支持主按钮、次按钮和幽灵按钮。"""

    def __init__(self, master, text: str, command: Callable[[], None] | None = None,
                 *, kind: str = "ghost", icon: str = "", width: int | None = None,
                 height: int = 32, pad: int = 16, font=None, bg_parent=None):
        self.text_value = text
        self.kind = kind
        self.icon = icon
        self.command = command
        self.font = font or (theme.UI_FAMILY, 10)
        self._measure = tkfont.Font(root=master, font=self.font)
        content = (f"{icon}  {text}" if icon else text)
        needed = self._measure.measure(content) + pad * 2
        width = width or max(64, needed)
        parent_bg = bg_parent or _bg_of(master)
        super().__init__(master, width=width, height=height, bg=parent_bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self._hover = False
        self._pressed = False
        self.enabled = True
        self._draw()
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Configure>", self._on_configure)

    def _on_configure(self, event=None):
        self._draw()

    def _palette(self):
        if not self.enabled:
            return theme.PANEL_ALT, theme.DIM
        if self.kind == "primary":
            base, hover, press = theme.ACCENT, "#7CF2DF", "#49CDBA"
            fg = theme.ACCENT_INK
        elif self.kind == "danger":
            base, hover, press = "#3A1E28", "#4A2531", "#2A151C"
            fg = theme.DANGER
        elif self.kind == "soft":
            base, hover, press = theme.ACCENT_DARK, "#174D49", "#0E302E"
            fg = theme.ACCENT
        else:
            base, hover, press = theme.CARD, theme.CARD_HOVER, theme.PANEL_ALT
            fg = theme.TEXT if self._hover else theme.MUTED
        if self._pressed:
            base = press
        elif self._hover:
            base = hover
        return base, fg

    def _draw(self):
        self.delete("all")
        bg, fg = self._palette()
        w = max(1, self.winfo_width())
        h = max(1, self.winfo_height())
        if w <= 1:
            w = int(self.cget("width"))
        if h <= 1:
            h = int(self.cget("height"))
        round_rect(self, 1, 1, w - 1, h - 1, 8, fill=bg, outline="")
        content = f"{self.icon}  {self.text_value}" if self.icon else self.text_value
        self.create_text(w / 2, h / 2 + 0.5, text=content, fill=fg, font=self.font)

    def set_text(self, text: str, icon: str | None = None) -> None:
        self.text_value = text
        if icon is not None:
            self.icon = icon
        self._draw()

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = bool(enabled)
        self.configure(cursor="hand2" if enabled else "arrow")
        self._draw()

    def _on_enter(self, _event=None):
        if not self.enabled:
            return
        self._hover = True
        self._draw()

    def _on_leave(self, _event=None):
        self._hover = False
        self._pressed = False
        self._draw()

    def _on_press(self, _event=None):
        if not self.enabled:
            return
        self._pressed = True
        self._draw()

    def _on_release(self, event=None):
        was = self._pressed
        self._pressed = False
        self._draw()
        if was and self.enabled and event is not None and 0 <= event.x <= self.winfo_width() \
                and 0 <= event.y <= self.winfo_height() and self.command:
            self.command()


class PlayButton(tk.Canvas):
    def __init__(self, master, command, *, size=48, bg=theme.PANEL):
        super().__init__(master, width=size, height=size, bg=bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.command = command
        self.size = size
        self.playing = False
        self._hover = False
        self.bind("<Button-1>", lambda _e: self.command())
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.draw()

    def _enter(self, _e=None):
        self._hover = True
        self.draw()

    def _leave(self, _e=None):
        self._hover = False
        self.draw()

    def set_playing(self, playing: bool):
        self.playing = playing
        self.draw()

    def draw(self):
        self.delete("all")
        s = self.size
        fill = "#7CF2DF" if self._hover else theme.ACCENT
        self.create_oval(2, 2, s - 2, s - 2, fill=fill, outline="")
        if self.playing:
            self.create_rectangle(s * .36, s * .32, s * .45, s * .68,
                                  fill=theme.ACCENT_INK, outline="")
            self.create_rectangle(s * .55, s * .32, s * .64, s * .68,
                                  fill=theme.ACCENT_INK, outline="")
        else:
            self.create_polygon(s * .40, s * .30, s * .40, s * .70,
                                s * .70, s * .50, fill=theme.ACCENT_INK, outline="")


class IconButton(tk.Canvas):
    def __init__(self, master, glyph: str, command=None, *, size=24, color=theme.MUTED,
                 hover_color=theme.ACCENT, bg=None, tooltip: str = "", font=None):
        self.glyph = glyph
        self.command = command
        self.color = color
        self.hover_color = hover_color
        self.font = font or (theme.UI_FAMILY, 11)
        super().__init__(master, width=size, height=size, bg=bg or _bg_of(master),
                         highlightthickness=0, bd=0, cursor="hand2")
        self._hover = False
        self._size = size
        self._draw()
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<ButtonRelease-1>", self._click)
        if tooltip:
            Tooltip(self, tooltip)

    def _draw(self):
        self.delete("all")
        self.create_text(self._size / 2, self._size / 2, text=self.glyph,
                         fill=self.hover_color if self._hover else self.color,
                         font=self.font)

    def _enter(self, _e=None):
        self._hover = True
        self._draw()

    def _leave(self, _e=None):
        self._hover = False
        self._draw()

    def _click(self, _e=None):
        if self.command:
            self.command()


class ScrollFrame(tk.Frame):
    """带细滚动条的垂直滚动容器。"""

    def __init__(self, master, *, bg=theme.PANEL, **kwargs):
        super().__init__(master, bg=bg, **kwargs)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.vbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self._on_scroll)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.vbar.pack(side="right", fill="y")
        self.interior = tk.Frame(self.canvas, bg=bg)
        self._window = self.canvas.create_window((0, 0), window=self.interior, anchor="nw")
        self.interior.bind("<Configure>", self._configure)
        self.canvas.bind("<Configure>", self._resize)
        self.canvas.bind("<Enter>", self._bind_wheel)
        self.canvas.bind("<Leave>", self._unbind_wheel)
        self.interior.bind("<Enter>", self._bind_wheel)
        self.interior.bind("<Leave>", self._unbind_wheel)
        self._wheel_bound = False

    def _on_scroll(self, first, last):
        self.vbar.set(first, last)

    def _configure(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _resize(self, event):
        self.canvas.itemconfigure(self._window, width=event.width)

    def _bind_wheel(self, _event=None):
        if not self._wheel_bound:
            self.canvas.bind_all("<MouseWheel>", self._wheel)
            self._wheel_bound = True

    def _unbind_wheel(self, _event=None):
        if self._wheel_bound:
            self.canvas.unbind_all("<MouseWheel>")
            self._wheel_bound = False

    def _wheel(self, event):
        if not self.winfo_ismapped():
            return
        delta = int(-event.delta / 120) if abs(event.delta) >= 120 else (-1 if event.delta > 0 else 1)
        self.canvas.yview_scroll(delta * 3, "units")

    def clear(self):
        for child in self.interior.winfo_children():
            child.destroy()

    def scroll_to_top(self):
        self.canvas.yview_moveto(0)


class Section(tk.Frame):
    def __init__(self, master, title: str, *, expanded=True, bg=theme.PANEL,
                 right_text: str = ""):
        super().__init__(master, bg=bg)
        self.bg = bg
        self._expanded = expanded
        self.header = tk.Frame(self, bg=bg, height=30, cursor="hand2")
        self.header.pack(fill="x")
        self.arrow = tk.Label(self.header, text="▾", bg=bg, fg=theme.MUTED,
                              font=(theme.UI_FAMILY, 9), width=2)
        self.arrow.pack(side="left", padx=(2, 0))
        self.title_label = tk.Label(self.header, text=title, bg=bg, fg=theme.TEXT,
                                    font=(theme.UI_FAMILY, 10, "bold"), anchor="w")
        self.title_label.pack(side="left")
        self.right = tk.Label(self.header, text=right_text, bg=bg, fg=theme.DIM,
                              font=(theme.UI_FAMILY, 8), anchor="e")
        self.right.pack(side="right", padx=(0, 6))
        self.body = tk.Frame(self, bg=bg)
        for widget in (self.header, self.arrow, self.title_label):
            widget.bind("<Button-1>", self.toggle)
        if expanded:
            self.body.pack(fill="x", padx=(14, 6), pady=(0, 8))
        self._expanded = expanded

    def toggle(self, _event=None):
        self._expanded = not self._expanded
        if self._expanded:
            self.body.pack(fill="x", padx=(14, 6), pady=(0, 8))
            self.arrow.configure(text="▾")
        else:
            self.body.pack_forget()
            self.arrow.configure(text="▸")

    def set_right(self, text: str) -> None:
        self.right.configure(text=text)


class LabeledSlider(tk.Frame):
    def __init__(self, master, label: str, *, low=0.0, high=1.0, value=0.0,
                 formatter: Callable[[float], str] | None = None,
                 suffix: str = "", percent: bool = False,
                 on_change: Callable[[float], None] | None = None,
                 on_begin: Callable[[], None] | None = None,
                 on_end: Callable[[], None] | None = None,
                 bg=theme.PANEL, label_width=8, decimals: int = 2):
        super().__init__(master, bg=bg)
        self.low, self.high = float(low), float(high)
        self.formatter = formatter
        self.suffix = suffix
        self.percent = percent
        self.decimals = decimals
        self.on_change = on_change
        self.on_begin = on_begin
        self.on_end = on_end
        self._value = float(value)
        self._setting = False
        top = tk.Frame(self, bg=bg)
        top.pack(fill="x")
        self.label = tk.Label(top, text=label, bg=bg, fg=theme.MUTED, anchor="w",
                              font=(theme.UI_FAMILY, 9), width=label_width)
        self.label.pack(side="left")
        self.entry = tk.Entry(top, width=7, bg=theme.PANEL, fg=theme.TEXT,
                              insertbackground=theme.TEXT, relief="flat", bd=0,
                              justify="right", font=(theme.MONO_FAMILY, 9),
                              highlightthickness=0)
        self.entry.pack(side="right")
        self.entry.bind("<Return>", self._commit_entry)
        self.entry.bind("<FocusOut>", self._commit_entry)
        self.scale = ttk.Scale(self, from_=self.low, to=self.high, orient="horizontal",
                               style="TScale", command=self._on_scale)
        self.scale.pack(fill="x", pady=(3, 2))
        self.scale.bind("<ButtonPress-1>", lambda _e: self._begin())
        self.scale.bind("<ButtonRelease-1>", lambda _e: self._end())
        self.set(value)

    def _format(self, value: float) -> str:
        if self.formatter:
            return self.formatter(value)
        if self.percent:
            return f"{value * 100:.0f}%"
        text = f"{value:.{self.decimals}f}"
        if self.suffix:
            text += self.suffix
        return text

    def _on_scale(self, raw):
        if self._setting:
            return
        value = float(raw)
        self._value = value
        self.entry.delete(0, "end")
        self.entry.insert(0, self._format(value))
        if self.on_change:
            self.on_change(value)

    def _begin(self):
        if self.on_begin:
            self.on_begin()

    def _end(self):
        if self.on_end:
            self.on_end()

    def _commit_entry(self, _event=None):
        text = self.entry.get().strip().replace("%", "")
        try:
            value = float(text)
        except ValueError:
            self.set(self._value)
            return
        if self.percent and value > 1.5:
            value /= 100.0
        value = max(self.low, min(self.high, value))
        self.set(value)
        if self.on_begin:
            self.on_begin()
        if self.on_change:
            self.on_change(value)
        if self.on_end:
            self.on_end()

    def set(self, value: float) -> None:
        self._setting = True
        self._value = max(self.low, min(self.high, float(value)))
        try:
            self.scale.set(self._value)
        except tk.TclError:
            pass
        self.entry.delete(0, "end")
        self.entry.insert(0, self._format(self._value))
        self._setting = False

    def get(self) -> float:
        return self._value


class ChoiceRow(tk.Frame):
    def __init__(self, master, label: str, options: dict[str, str] | list[tuple[str, str]],
                 value: str, *, on_change: Callable[[str], None] | None = None,
                 bg=theme.PANEL, label_width=8, width=16):
        super().__init__(master, bg=bg)
        self.options = list(options.items()) if isinstance(options, dict) else list(options)
        self.labels = [label for _key, label in self.options]
        self.keys = [key for key, _label in self.options]
        self.on_change = on_change
        self._setting = False
        tk.Label(self, text=label, bg=bg, fg=theme.MUTED, anchor="w",
                 font=(theme.UI_FAMILY, 9), width=label_width).pack(side="left")
        self.var = tk.StringVar()
        self.combo = ttk.Combobox(self, textvariable=self.var, values=self.labels,
                                  state="readonly", width=width, font=(theme.UI_FAMILY, 9))
        self.combo.pack(side="right", fill="x", expand=True)
        self.combo.bind("<<ComboboxSelected>>", self._changed)
        self.set(value)

    def _changed(self, _event=None):
        if self._setting:
            return
        index = self.combo.current()
        if index < 0 or index >= len(self.keys):
            return
        if self.on_change:
            self.on_change(self.keys[index])

    def set(self, key: str) -> None:
        self._setting = True
        displayed = key
        if key in self.keys:
            displayed = self.labels[self.keys.index(key)]
        else:
            for index, (candidate, label) in enumerate(self.options):
                if label == key:
                    displayed = label
                    break
        self.var.set(displayed)
        self._setting = False

    def get(self) -> str:
        index = self.combo.current()
        return self.keys[index] if 0 <= index < len(self.keys) else ""


class EntryRow(tk.Frame):
    def __init__(self, master, label: str, value: str = "", *,
                 on_commit: Callable[[str], None] | None = None,
                 bg=theme.PANEL, label_width=8, width=18, show=None):
        super().__init__(master, bg=bg)
        self.on_commit = on_commit
        tk.Label(self, text=label, bg=bg, fg=theme.MUTED, anchor="w",
                 font=(theme.UI_FAMILY, 9), width=label_width).pack(side="left")
        self.var = tk.StringVar(value=value)
        self.entry = tk.Entry(self, textvariable=self.var, width=width, bg=theme.CARD,
                              fg=theme.TEXT, insertbackground=theme.TEXT,
                              relief="flat", bd=0, font=(theme.UI_FAMILY, 9),
                              highlightthickness=1, highlightbackground=theme.BORDER,
                              highlightcolor=theme.ACCENT_DIM, show=show)
        self.entry.pack(side="right", fill="x", expand=True, ipady=4)
        self.entry.bind("<Return>", self._commit)
        self.entry.bind("<FocusOut>", self._commit)

    def _commit(self, _event=None):
        if self.on_commit:
            self.on_commit(self.var.get())

    def set(self, value: str) -> None:
        self.var.set(value)

    def get(self) -> str:
        return self.var.get()


class ColorRow(tk.Frame):
    def __init__(self, master, label: str, value: str, *,
                 on_change: Callable[[str], None] | None = None,
                 bg=theme.PANEL, label_width=8):
        super().__init__(master, bg=bg)
        self.on_change = on_change
        tk.Label(self, text=label, bg=bg, fg=theme.MUTED, anchor="w",
                 font=(theme.UI_FAMILY, 9), width=label_width).pack(side="left")
        self.swatch = tk.Button(self, width=3, bd=0, relief="flat", cursor="hand2",
                                bg=value, activebackground=value, command=self._pick)
        self.swatch.pack(side="left", padx=(0, 6), ipady=6)
        self.var = tk.StringVar(value=value)
        self.entry = tk.Entry(self, textvariable=self.var, width=9, bg=theme.CARD,
                              fg=theme.TEXT, insertbackground=theme.TEXT, relief="flat",
                              bd=0, font=(theme.MONO_FAMILY, 9), justify="center")
        self.entry.pack(side="right", fill="x", expand=True, ipady=4)
        self.entry.bind("<Return>", self._commit)
        self.entry.bind("<FocusOut>", self._commit)

    def _pick(self):
        initial = self.var.get() if self.var.get().startswith("#") else "#ffffff"
        _rgb, value = colorchooser.askcolor(initial, parent=self.winfo_toplevel(),
                                            title="选择颜色")
        if value:
            self.set(value.upper())
            if self.on_change:
                self.on_change(value.upper())

    def _commit(self, _event=None):
        value = self.var.get().strip()
        if len(value) == 6 and not value.startswith("#"):
            value = "#" + value
        if len(value) == 7 and value.startswith("#"):
            value = value.upper()
            self.set(value)
            if self.on_change:
                self.on_change(value)
        else:
            self.set(self.swatch.cget("bg"))

    def set(self, value: str) -> None:
        self.var.set(value)
        try:
            self.swatch.configure(bg=value, activebackground=value)
        except tk.TclError:
            pass

    def get(self) -> str:
        return self.var.get()


class TextAreaRow(tk.Frame):
    def __init__(self, master, label: str, value: str = "", *, height: int = 3,
                 on_commit: Callable[[str], None] | None = None,
                 bg=theme.PANEL, label_width=8):
        super().__init__(master, bg=bg)
        self.on_commit = on_commit
        tk.Label(self, text=label, bg=bg, fg=theme.MUTED, anchor="w",
                 font=(theme.UI_FAMILY, 9), width=label_width).pack(anchor="w")
        self.text = tk.Text(self, height=height, bg=theme.CARD, fg=theme.TEXT,
                            insertbackground=theme.TEXT, relief="flat", bd=0,
                            font=(theme.UI_FAMILY, 9), wrap="word",
                            highlightthickness=1, highlightbackground=theme.BORDER,
                            highlightcolor=theme.ACCENT_DIM, padx=6, pady=5)
        self.text.pack(fill="x", pady=(3, 0))
        self.text.insert("1.0", value)
        self.text.bind("<FocusOut>", self._commit)
        self._last = value

    def _commit(self, _event=None):
        value = self.text.get("1.0", "end-1c")
        self._last = value
        if self.on_commit:
            self.on_commit(value)

    def set(self, value: str) -> None:
        self.text.delete("1.0", "end")
        self.text.insert("1.0", value)
        self._last = value


class ToggleRow(tk.Frame):
    def __init__(self, master, label: str, value: bool, *,
                 on_change: Callable[[bool], None] | None = None,
                 bg=theme.PANEL, label_width=8, text: str = ""):
        super().__init__(master, bg=bg)
        self.on_change = on_change
        self.var = tk.BooleanVar(value=bool(value))
        tk.Label(self, text=label, bg=bg, fg=theme.MUTED, anchor="w",
                 font=(theme.UI_FAMILY, 9), width=label_width).pack(side="left")
        self.check = DarkCheck(self, text, self.var, bg=bg, command=self._changed)
        self.check.pack(side="right")
        self.check.configure(takefocus=False)

    def _changed(self):
        if self.on_change:
            self.on_change(bool(self.var.get()))

    def set(self, value: bool) -> None:
        self.var.set(bool(value))


class DarkCheck(tk.Checkbutton):
    """在深色面板上清晰可见的复选框。"""

    def __init__(self, master, text: str, variable, *, bg=theme.PANEL, **kwargs):
        super().__init__(
            master, text=text, variable=variable, bg=bg, fg=theme.TEXT,
            activebackground=bg, activeforeground=theme.TEXT,
            selectcolor=theme.ACCENT, highlightthickness=0, bd=0,
            font=(theme.UI_FAMILY, 9), anchor="w", cursor="hand2",
            padx=2, pady=2, **kwargs)


class ModalDialog(tk.Toplevel):
    def __init__(self, parent, title: str, *, width: int = 560, height: int = 420,
                 resizable: bool = False):
        super().__init__(parent, bg=theme.PANEL, padx=0, pady=0)
        self.withdraw()
        self.title(title)
        self.transient(parent)
        self.resizable(resizable, resizable)
        self.configure(highlightthickness=1, highlightbackground=theme.BORDER)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda _e: self.close())
        self.header = tk.Frame(self, bg=theme.PANEL, height=52)
        self.header.pack(fill="x")
        tk.Label(self.header, text=title, bg=theme.PANEL, fg=theme.TEXT,
                 font=(theme.UI_FAMILY, 13, "bold")).pack(side="left", padx=18, pady=14)
        IconButton(self.header, "✕", self.close, size=30, bg=theme.PANEL,
                   tooltip="关闭").pack(side="right", padx=10, pady=10)
        tk.Frame(self, bg=theme.BORDER, height=1).pack(fill="x")
        self.footer = tk.Frame(self, bg=theme.PANEL_ALT, height=56)
        self.footer.pack(fill="x", side="bottom")
        self.body = tk.Frame(self, bg=theme.PANEL)
        self.body.pack(fill="both", expand=True, padx=18, pady=14)
        self._width, self._height = width, height
        self._parent = parent

    def center(self):
        self.update_idletasks()
        try:
            px = self._parent.winfo_rootx()
            py = self._parent.winfo_rooty()
            pw = self._parent.winfo_width()
            ph = self._parent.winfo_height()
        except tk.TclError:
            px = py = 0
            pw = ph = 1
        width = max(self._width, self.winfo_reqwidth())
        height = max(self._height, self.winfo_reqheight())
        x = px + max(0, (pw - width) // 2)
        y = py + max(0, (ph - height) // 2)
        self.geometry(f"{width}x{height}+{x}+{y}")

    def add_footer(self, *widgets):
        for widget in reversed(widgets):
            widget.pack(in_=self.footer, side="right", padx=(0, 10), pady=10)
        return widgets

    def show(self):
        self.center()
        self.deiconify()
        self.lift()
        self.grab_set()
        self.focus_force()

    def close(self):
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()


class Tooltip:
    def __init__(self, widget, text: str, delay: int = 450):
        self.widget = widget
        self.text = text
        self.delay = delay
        self._after = None
        self.window = None
        widget.bind("<Enter>", self._enter, add="+")
        widget.bind("<Leave>", self._leave, add="+")
        widget.bind("<ButtonPress>", self._leave, add="+")

    def _enter(self, _event=None):
        self._after = self.widget.after(self.delay, self._show)

    def _show(self):
        if self.window is not None:
            return
        try:
            x = self.widget.winfo_rootx() + 12
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        except tk.TclError:
            return
        self.window = tk.Toplevel(self.widget)
        self.window.wm_overrideredirect(True)
        self.window.wm_geometry(f"+{x}+{y}")
        label = tk.Label(self.window, text=self.text, bg="#1D2433", fg=theme.TEXT,
                         font=(theme.UI_FAMILY, 8), padx=8, pady=4,
                         highlightthickness=1, highlightbackground=theme.BORDER)
        label.pack()

    def _leave(self, _event=None):
        if self._after:
            try:
                self.widget.after_cancel(self._after)
            except tk.TclError:
                pass
            self._after = None
        if self.window is not None:
            self.window.destroy()
            self.window = None


def _bg_of(widget) -> str:
    try:
        return widget.cget("bg")
    except tk.TclError:
        return theme.PANEL


def divider(master, bg=theme.BORDER, pady=6) -> tk.Frame:
    line = tk.Frame(master, bg=bg, height=1)
    line.pack(fill="x", pady=pady)
    return line


def label(master, text: str, *, fg=theme.MUTED, font=None, bg=theme.PANEL, **kwargs) -> tk.Label:
    return tk.Label(master, text=text, fg=fg, bg=bg,
                    font=font or (theme.UI_FAMILY, 9), **kwargs)


def clamp(value, low, high):
    return max(low, min(high, value))


def mix_color(a: str, b: str, t: float) -> str:
    """在两个 #RRGGBB 之间线性插值。"""
    try:
        pa = tuple(int(a[i:i + 2], 16) for i in (1, 3, 5))
        pb = tuple(int(b[i:i + 2], 16) for i in (1, 3, 5))
    except (ValueError, IndexError):
        return a
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(pa, pb))


def rotate_point(cx, cy, x, y, angle):
    rad = math.radians(angle)
    dx, dy = x - cx, y - cy
    return (cx + dx * math.cos(rad) - dy * math.sin(rad),
            cy + dx * math.sin(rad) + dy * math.cos(rad))
