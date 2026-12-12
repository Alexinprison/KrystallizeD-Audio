"""Scrollable editor pages. All controls edit the same layout as the renderer."""
from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .effects import ALIGNS, BACKGROUNDS, EDGE_STYLES, FONTS, LEVELS, RANGES, Effects
from .background import MEDIA, VIDEO_EXTENSIONS, video_duration
from .project import load_cover


def combo(parent, choices, value, callback=None, width=13):
    keys = list(choices)
    widget = ttk.Combobox(parent, values=list(choices.values()), width=width, state="readonly")
    widget.current(keys.index(value))
    if callback:
        widget.bind("<<ComboboxSelected>>", lambda _: callback(keys[widget.current()]))
    return widget


def _scroll_page(book, title, color):
    panel = ttk.Frame(book)
    book.add(panel, text=title)
    view = tk.Canvas(panel, width=240, height=1, highlightthickness=0, bg=color)
    view.grid(row=0, column=0, sticky="nsew")
    panel.rowconfigure(0, weight=1)
    panel.columnconfigure(0, weight=1)
    bar = ttk.Scrollbar(panel, orient="vertical", command=view.yview)
    panel.columnconfigure(1, minsize=bar.winfo_reqwidth())
    view.configure(yscrollcommand=bar.set)
    content = ttk.Frame(view, padding=(12, 8, 3, 8))
    item = view.create_window(0, 0, window=content, anchor="nw")

    def fit(_):
        width, height = content.winfo_reqwidth(), content.winfo_reqheight()
        if view.winfo_reqwidth() != width:
            view.configure(width=width)
        view.itemconfigure(item, width=max(width, view.winfo_width()))
        view.configure(scrollregion=(0, 0, width, height))
        if height > view.winfo_height():
            bar.grid(row=0, column=1, sticky="ns")
        else:
            bar.grid_remove()
            view.yview_moveto(0)

    def scroll(event):
        if content.winfo_reqheight() > view.winfo_height():
            up = event.num == 4 or event.delta > 0
            view.yview_scroll(-1 if up else 1, "units")
        # Prevent ttk changing a combobox when scrolling over it.
        return "break"

    def bind_wheel(widget):
        for event in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            widget.bind(event, scroll)
        for child in widget.winfo_children():
            bind_wheel(child)

    view.after_idle(lambda: bind_wheel(view))
    content.bind("<Configure>", fit)
    view.bind("<Configure>", fit)
    return content


class _Control:
    """Unit-aware slider. A checkbox restores the last nonzero setting."""

    def __init__(self, parent, studio, key, timing):
        self.studio, self.key, self.timing = studio, key, timing
        name, low, high = RANGES[key]
        index = parent.grid_size()[1]
        self.enabled = tk.BooleanVar()
        if low == 0:
            label = ttk.Checkbutton(parent, text=name, variable=self.enabled, command=self._toggle)
        else:
            label = ttk.Label(parent, text=name, style="Hint.TLabel")
        label.grid(row=index, column=0, sticky="w", pady=4)
        self.value = tk.DoubleVar()
        self.readout = ttk.Label(parent, width=6, anchor="e", style="Hint.TLabel")
        self.readout.grid(row=index, column=2, sticky="e")
        self.units = 1000 if high <= .5 else (10 if high > 10 else 100)
        self.scale = ttk.Scale(parent, from_=low*self.units, to=high*self.units,
                               variable=self.value, length=95,
                               command=lambda v: self._edit(round(float(v))/self.units))
        self.scale.grid(row=index, column=1, sticky="ew", padx=(8, 0))

    def _toggle(self):
        self._edit(self.previous if self.enabled.get() else 0)

    def _edit(self, value):
        setattr(self.studio.layout.fx, self.key, value)
        self.sync(value)
        self.studio.redraw()

    def sync(self, value, reset=False):
        if reset or value:
            self.previous = value or getattr(Effects(), self.key) or (.75 if self.timing else .3)
        self.value.set(value*self.units)
        self.enabled.set(value != 0)
        if self.timing:
            display = f"{value*1000:.0f} ms" if self.units == 1000 else f"{value:g} s"
        else:
            display = f"{value:.0%}"
        self.readout.configure(text=display)


class Inspector(ttk.Frame):
    def __init__(self, studio, color):
        super().__init__(studio.root)
        self.studio = studio
        self.choices = {}
        self.controls = {}
        row = ttk.Frame(self, padding=(12, 10, 10, 8))
        row.pack(fill="x")
        ttk.Label(row, text="效果强度", style="Hint.TLabel").pack(side="left", padx=(0, 6))
        self._choice(row, "intensity", LEVELS, 4)
        self.debug = tk.BooleanVar()
        self.safe_area = ttk.Checkbutton(row, text="安全区预览", variable=self.debug,
                                         command=lambda: self._edit("safe_area_debug", self.debug.get()))
        self.safe_area.pack(side="right", padx=(8, 0))
        self.book = ttk.Notebook(self)
        self.book.pack(expand=True, fill="both")
        studio._inspector(_scroll_page(self.book, "图层", color))
        image = _scroll_page(self.book, "画面", color)
        motion = _scroll_page(self.book, "动效", color)
        text = _scroll_page(self.book, "文字", color)

        row = self._header(image, "背景来源")
        self._choice(row, "background", BACKGROUNDS, 10)
        self.import_button = ttk.Button(row, text="图片或视频", style="Layer.TButton", command=self._pick_image)
        self.import_button.pack(side="right", padx=(6, 0))
        self.filename = ttk.Label(image, style="Hint.TLabel")
        self.filename.pack(anchor="w", pady=(4, 0))
        self._group(image, "全局调色", ("brightness", "contrast", "saturation"), ())
        self._group(image, "环境光", ("lights", "drift", "vignette", "grid", "particles"), ("drift_period",))
        self._group(image, "调色与质感", ("bloom", "hue", "flash", "grain"), ("grain_period",))

        self._group(motion, "舞台场景", ("impact", "dispersion", "depth", "director"), ("opener",))
        self._group(motion, "镜头运动", ("shake", "push", "blur"), ("shake_period", "shutter"))
        self._group(motion, "节拍与频谱", ("cover_motion", "bass_scale", "peaks", "trails"),
                    ("decay", "hold", "trail_time"))

        row = self._header(text, "标题与副标题")
        self._choice(row, "font", FONTS, 10)
        self._choice(row, "align", ALIGNS, 8).pack_configure(padx=(6, 0))
        row = ttk.Frame(text)
        row.pack(fill="x", pady=(8, 0))
        ttk.Label(row, text="边缘样式", style="Hint.TLabel").pack(side="left", padx=(0, 8))
        self._choice(row, "edge_style", EDGE_STYLES, 8)
        self._group(text, "字形与间距", ("text_edge", "text_gradient", "text_glow", "tracking"))
        self._group(text, "文字动画", ("text_rise", "text_scale"), ("intro", "outro", "typewriter"))
        row = ttk.Frame(text)
        row.pack(fill="x", pady=(12, 0))
        self.preview_buttons = []
        for outro, label in ((False, "从头播放"), (True, "预览片尾")):
            button = ttk.Button(row, text=label, style="Layer.TButton",
                                command=lambda end=outro: studio.preview_transition(end))
            button.pack(side="left", padx=(0, 6) if not outro else 0, fill="x", expand=True)
            self.preview_buttons.append(button)

    @staticmethod
    def _header(parent, name):
        ttk.Label(parent, text=name, style="Heading.TLabel").pack(anchor="w", pady=(4, 7))
        row = ttk.Frame(parent)
        row.pack(fill="x")
        return row

    def _choice(self, parent, key, choices, width):
        widget = combo(parent, choices, getattr(self.studio.layout.fx, key),
                       lambda value: self._edit(key, value), width)
        widget.pack(side="left", fill="x", expand=True)
        self.choices[key] = (widget, list(choices))
        return widget

    def _group(self, parent, name, amounts, times=()):
        keys = amounts + times
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=(10, 4))
        ttk.Label(row, text=name, style="Heading.TLabel").pack(side="left")
        ttk.Button(row, text="重置", width=5, style="Layer.TButton",
                   command=lambda: self._reset(keys)).pack(side="right")
        group = ttk.Frame(parent)
        group.pack(fill="x")
        group.columnconfigure(1, weight=1)
        for key in keys:
            self.controls[key] = _Control(group, self.studio, key, key in times)

    def _reset(self, keys):
        defaults = Effects()
        for key in keys:
            value = getattr(defaults, key)
            setattr(self.studio.layout.fx, key, value)
            self.controls[key].sync(value, reset=True)
        self.studio.redraw()

    def _edit(self, key, value):
        layout = self.studio.layout
        if key == "align":
            layout.set_align(value)
            self.studio._positions()
        elif key == "background" and value in MEDIA and (
                not layout.fx.image or (Path(layout.fx.image).suffix.lower() in VIDEO_EXTENSIONS) != (value == "video")):
            self._pick_image()
            return
        else:
            setattr(layout.fx, key, value)
        if key == "background":
            self._show_image()
        self.studio.redraw()

    def _pick_image(self):
        files = "*.png *.jpg *.jpeg *.webp *.bmp " + " ".join("*"+ext for ext in VIDEO_EXTENSIONS)
        path = filedialog.askopenfilename(title="导入背景素材", filetypes=[("图片或视频", files)])
        if path:
            try:
                image = Path(path).resolve()
                video = image.suffix.lower() in VIDEO_EXTENSIONS
                if video:
                    video_duration(image)
                else:
                    load_cover(image)
            except (OSError, ValueError):
                messagebox.showerror("背景素材错误", f"无法读取背景，请检查素材和路径。\n{path}")
            else:
                fx = self.studio.layout.fx
                fx.image, fx.background = str(image), "video" if video else "image"
                self.studio.view = None
                self.studio.redraw()
        self._show_image()

    def _show_image(self):
        fx = self.studio.layout.fx
        widget, values = self.choices["background"]
        widget.current(values.index(fx.background))
        if fx.background in MEDIA:
            name = Path(fx.image).name
            name = name if len(name) <= 17 else name[:9] + "…" + name[-7:]
        elif fx.background == "cover":
            name = "随曲目封面更新"
        else:
            name = "颜色随图层配色更新"
        self.filename.configure(text=name)

    def sync(self):
        fx = self.studio.layout.fx
        self.debug.set(fx.safe_area_debug)
        for key, (widget, keys) in self.choices.items():
            widget.current(keys.index(getattr(fx, key)))
        for key, control in self.controls.items():
            control.sync(getattr(fx, key), reset=True)
        self._show_image()
