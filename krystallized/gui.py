"""Tk desktop editor. UI state is confined to Tk's main thread."""
from __future__ import annotations

import copy
import math
import queue
import sys
import tempfile
import threading
import time
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import ImageTk

from .analysis import analyze_wav
from .demo import write_demo
from .inspector import Inspector, combo
from .layout import MODES, NAMES, PALETTES, load_layout, preset, save_layout
from .media import AUDIO_EXTENSIONS, Track, find_ffmpeg
from .playback import Player
from .project import AUDIO_MODES, PROFILES, Project, clip_duration, load_cover
from .render import Renderer, clock

BG, PANEL, FIELD = "#11121a", "#1b1c27", "#292b3a"
INK, SUB, ACCENT = "#f4f3fc", "#b7b6cc", "#b5a0ff"
PROFILES_UI = {"draft": "草稿  720p · 30 fps", "final": "正式  1080p · 60 fps"}
LAYERS = ["cover", "spectrum", "title", "artist", "wave", "progress",
          "background", "glow", "particles", "grid"]


def _style(root):
    root.configure(bg=BG)
    family = {"win32": "Microsoft YaHei UI", "darwin": "PingFang SC"}.get(sys.platform, "sans-serif")
    root.option_add("*Font", (family, 10))
    root.option_add("*TCombobox*Listbox.background", FIELD)
    root.option_add("*TCombobox*Listbox.foreground", INK)
    root.option_add("*TCombobox*Listbox.selectBackground", "#534876")
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", font=(family, 10), background=PANEL, foreground=INK,
                    borderwidth=0, lightcolor=FIELD, darkcolor=FIELD, bordercolor=FIELD,
                    focuscolor=ACCENT, troughcolor=FIELD, arrowcolor=INK)
    style.configure("TButton", padding=(10, 7), background=FIELD, relief="flat")
    style.map("TButton", background=[("active", "#494660")], foreground=[("disabled", "#74748a")])
    style.configure("Accent.TButton", font=(family, 10, "bold"), foreground=BG, background=ACCENT)
    style.map("Accent.TButton", background=[("active", "#cebfff")])
    style.configure("Layer.TButton", padding=(4, 5))
    style.configure("Chosen.TButton", background="#53467d", padding=(4, 5), foreground="white")
    style.configure("TEntry", fieldbackground=FIELD, insertcolor=INK, padding=6)
    style.configure("TCombobox", fieldbackground=FIELD, padding=5)
    style.map("TCombobox", fieldbackground=[("readonly", FIELD)],
              selectbackground=[("readonly", FIELD)], selectforeground=[("readonly", INK)])
    style.configure("Horizontal.TScale", background=ACCENT, sliderlength=15,
                    lightcolor=ACCENT, darkcolor=ACCENT, gripcount=0)
    style.configure("Horizontal.TProgressbar", background=ACCENT, thickness=6,
                    lightcolor=ACCENT, darkcolor=ACCENT)
    style.configure("TCheckbutton", indicatorbackground=FIELD, indicatorforeground=ACCENT)
    style.map("TCheckbutton", background=[("active", PANEL)], indicatorbackground=[("selected", ACCENT)])
    style.configure("TNotebook", background=PANEL, tabmargins=(10, 0, 10, 5),
                    borderwidth=0, bordercolor=PANEL, lightcolor=PANEL, darkcolor=PANEL)
    style.configure("TNotebook.Tab", padding=(14, 5), background=FIELD, foreground=SUB,
                    bordercolor=PANEL)
    tabs = [("selected", "#53467d"), ("active", "#413d54"), ("", FIELD)]
    style.map("TNotebook.Tab", background=tabs, lightcolor=tabs, darkcolor=tabs,
              padding=[("selected", (14, 5))], foreground=[("selected", INK), ("active", INK)])
    style.configure("Heading.TLabel", font=(family, 10, "bold"))
    style.configure("Hint.TLabel", foreground=SUB, font=(family, 9))


def _window_sizes(screen_width, screen_height):
    """Leave room for the title bar and taskbar, also on scaled-down desktops."""
    w = max(1, screen_width - 40)
    h = max(1, screen_height - 85)
    return (min(900, w), min(600, h)), (min(1270, w), min(810, h))


class Studio:
    def __init__(self, root: tk.Tk, demo: Path):
        self.root = root
        root.title("KrystallizeD Audio")
        minimum, (width, height) = _window_sizes(root.winfo_screenwidth(), root.winfo_screenheight())
        root.minsize(*minimum)
        root.geometry(f"{width}x{height}")
        _style(root)
        self.layout = preset()
        self.selected = "spectrum"
        self.handles = True
        self.project = Project(demo, Track("Afterglow", "KrystallizeD Audio", None), analyze_wav(demo), None)
        self.player = Player()
        self.playing = False
        self.position = min(2.05, self.project.analysis.duration / 2)
        self.cued = True
        self.drag = None
        self.view = None
        self.preview_job = None
        self.play_job = None
        self.busy = self.closing = False
        self.messages = queue.SimpleQueue()
        self.cancel = threading.Event()
        self.origin = (0, 0)
        self.title = tk.StringVar(value=self.project.track.title)
        self.artist = tk.StringVar(value=self.project.track.artist)
        self.duration = tk.StringVar()
        self.status = tk.StringVar(value="示例曲目  ·  打开音频即可替换。滚轮缩放，Shift + 拖动可移动选中图层。")
        try:
            self.project.ffmpeg = find_ffmpeg()
        except FileNotFoundError:
            self.status.set("未找到 FFmpeg，仅可静音预览 PCM WAV。请安装 imageio-ffmpeg 后重启。")
        self._build()
        self._sync()
        self.title.trace_add("write", self._text_changed)
        self.artist.trace_add("write", self._text_changed)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Control-o>", lambda _: self.open_dialog())
        root.bind("<Control-s>", lambda _: self.save_template())
        root.bind("<Control-e>", lambda _: self.export_dialog())
        root.bind("<space>", self._space)
        root.bind("<Escape>", lambda _: self.cancel.set() if self.busy else self.pause())
        self.redraw()

    def _build(self):
        header = tk.Frame(self.root, bg=BG, padx=18, pady=12)
        header.pack(fill="x")
        tk.Label(header, text="KrystallizeD", font=("Segoe UI", 17, "bold"), bg=BG, fg=INK).pack(side="left")
        tk.Label(header, text="Audio", font=("Segoe UI", 17, "bold"), bg=BG, fg=ACCENT).pack(side="left")
        self.open_btn = ttk.Button(header, text="打开音频", command=self.open_dialog)
        self.open_btn.pack(side="left", padx=20)
        self.export_btn = ttk.Button(header, text="导出 MP4", style="Accent.TButton", command=self.export_dialog)
        self.export_btn.pack(side="right", padx=(16, 0))
        for label, command in (("保存模板", self.save_template), ("加载模板", self.load_template)):
            ttk.Button(header, text=label, command=command).pack(side="right", padx=3)

        footer = ttk.Frame(self.root, padding=(16, 9))
        footer.pack(fill="x", side="bottom")
        self.cancel_btn = ttk.Button(footer, text="取消", command=self.cancel.set, style="Layer.TButton")
        self.cancel_btn.pack(side="right", padx=(12, 0))
        self.cancel_btn.state(["disabled"])
        self.progress = ttk.Progressbar(footer, length=150, maximum=1)
        self.progress.pack(side="right")
        ttk.Label(footer, textvariable=self.status, style="Hint.TLabel").pack(side="left", fill="x", expand=True)

        self.inspector = Inspector(self, PANEL)
        self.inspector.book.bind("<<NotebookTabChanged>>", self._switch_page)
        self.inspector.pack(side="right", fill="y", padx=(0, 14), pady=(0, 12))
        center = tk.Frame(self.root, bg=BG)
        center.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        settings = ttk.Frame(center, padding=(12, 9))
        settings.pack(side="bottom", fill="x")
        settings.columnconfigure((1, 3), weight=1)
        for col, (name, var) in enumerate((("曲名", self.title), ("艺术家", self.artist))):
            ttk.Label(settings, text=name, style="Hint.TLabel").grid(row=0, column=col*2, sticky="w")
            ttk.Entry(settings, textvariable=var, width=10).grid(row=0, column=col*2+1, sticky="ew", padx=(6, 10))
        ttk.Button(settings, text="更换封面", command=self.change_cover).grid(row=0, column=4, sticky="ew")
        options = ttk.Frame(settings)
        options.grid(row=1, column=0, columnspan=5, sticky="ew", pady=(9, 0))
        self.profile = combo(options, PROFILES_UI, "draft", width=18)
        self.profile.pack(side="left")
        self.audio = combo(options, AUDIO_MODES, "auto", width=10)
        self.audio.pack(side="left", padx=10)
        ttk.Label(options, text="前", style="Hint.TLabel").pack(side="left")
        ttk.Entry(options, textvariable=self.duration, width=6).pack(side="left", padx=5)
        ttk.Label(options, text="秒  ·  留空为全曲", style="Hint.TLabel").pack(side="left")

        transport = tk.Frame(center, bg=BG, pady=10)
        transport.pack(side="bottom", fill="x")
        self.play_btn = ttk.Button(transport, text="播放", width=6, command=self.toggle)
        self.play_btn.pack(side="left")
        self.timestamp = tk.Label(transport, background=BG, foreground=INK, font=("Consolas", 10))
        self.timestamp.pack(side="right")
        self.timeline = tk.Canvas(transport, height=36, background=BG, cursor="hand2", highlightthickness=0)
        self.timeline.pack(side="left", expand=True, fill="x", padx=12)
        self.timeline.bind("<ButtonPress-1>", self._seek_start)
        self.timeline.bind("<B1-Motion>", self._seek)
        self.timeline.bind("<ButtonRelease-1>", self._seek_end)
        self.timeline.bind("<Configure>", lambda _: self._timeline())
        self.canvas = tk.Canvas(center, width=1, height=1, highlightthickness=0, bg="#090a10")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _: self.redraw())
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", lambda _: setattr(self, "drag", None))
        self.canvas.bind("<MouseWheel>", self._wheel)
        self.canvas.bind("<Button-4>", self._wheel)
        self.canvas.bind("<Button-5>", self._wheel)

    def _inspector(self, parent):
        ttk.Label(parent, text="可视化", style="Heading.TLabel").pack(anchor="w")
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=(7, 8))
        self.mode = combo(row, MODES, "bars", self.set_mode, 11)
        self.mode.pack(side="left", padx=(0, 6), expand=True, fill="x")
        self.palette = combo(row, PALETTES, "dusk", self.set_palette, 11)
        self.palette.pack(side="left", expand=True, fill="x")
        self.sliders = {}
        self._slider(parent, "response", "节拍脉冲", 0, 200)
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=(9, 7))
        ttk.Label(row, text="画面图层", style="Heading.TLabel").pack(side="left")
        ttk.Button(row, text="重置布局", style="Layer.TButton", command=self.reset).pack(side="right")
        layer_grid = ttk.Frame(parent)
        layer_grid.pack(fill="x")
        layer_grid.columnconfigure((0, 1), weight=1, uniform="layer")
        self.layer_buttons = {}
        self.visible = {}
        for j, key in enumerate(LAYERS):
            cell = ttk.Frame(layer_grid)
            cell.grid(row=j//2, column=j%2, sticky="ew", pady=2, padx=2)
            self.visible[key] = tk.BooleanVar(value=True)
            ttk.Checkbutton(cell, variable=self.visible[key], command=lambda k=key: self.show(k)).pack(side="left")
            btn = ttk.Button(cell, text=NAMES[key], style="Layer.TButton", width=7,
                             command=lambda k=key: self.select(k))
            btn.pack(expand=True, fill="x", side="left")
            self.layer_buttons[key] = btn
        self.heading = ttk.Label(parent, style="Heading.TLabel")
        self.heading.pack(anchor="w", pady=(15, 6))
        for key, label in (("scale", "缩放"), ("x", "水平"), ("y", "垂直")):
            self._slider(parent, key, label, 20 if key == "scale" else 0, 250 if key == "scale" else 100)
        self.info = ttk.Label(parent, style="Hint.TLabel", text="Afterglow.wav  ·  120 BPM", wraplength=250)
        self.info.pack(anchor="w", pady=(14, 0))

    def _slider(self, parent, key, name, lo, hi):
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text=name, style="Hint.TLabel", width=8).pack(side="left")
        value = tk.DoubleVar()
        label = ttk.Label(row, width=5, anchor="e")
        label.pack(side="right")
        ttk.Scale(row, from_=lo, to=hi, variable=value, length=114,
                  command=lambda v: self.adjust(key, float(v)/100)).pack(side="left", expand=True, fill="x")
        self.sliders[key] = (value, label)

    def _switch_page(self, _):
        # Keep a clean preview when tuning effects or typography.
        self.handles = self.inspector.book.index("current") == 0
        self.redraw()

    def _sync(self):
        self.inspector.sync()
        self.mode.current(list(MODES).index(self.layout.mode))
        self.palette.current(list(PALETTES).index(self.layout.palette))
        for key, var in self.visible.items():
            var.set(self.layout.layers[key].visible)
        self.select(self.selected)

    def select(self, key):
        self.selected = key
        for k, button in self.layer_buttons.items():
            button.configure(style="Chosen.TButton" if k == key else "Layer.TButton")
        self.heading.configure(text=f"位置与大小   /   {NAMES[key]}")
        self._positions()
        self.redraw()

    def _positions(self):
        layer = self.layout.layers[self.selected]
        for key, (var, label) in self.sliders.items():
            value = self.layout.response if key == "response" else getattr(layer, key)
            var.set(value * 100)
            label.configure(text=f"{value:.0%}")

    def adjust(self, key, value):
        if key == "response":
            self.layout.response = value
        else:
            setattr(self.layout.layers[self.selected], key, value)
        self.sliders[key][1].configure(text=f"{value:.0%}")
        self.redraw()

    def show(self, key):
        self.layout.layers[key].visible = self.visible[key].get()
        self.select(key)

    def set_mode(self, mode):
        self.layout.switch_mode(mode)
        self._sync()

    def set_palette(self, palette):
        self.layout.palette = palette
        self.redraw()

    def reset(self):
        # Reset the arrangement without discarding artwork or effect settings.
        fresh = preset(self.layout.mode, self.layout.fx.align)
        self.layout.layers = fresh.layers
        self.layout.response = fresh.response
        self._sync()

    def _text_changed(self, *_):
        self.project.track.title = self.title.get()
        self.project.track.artist = self.artist.get()
        self.redraw()

    def redraw(self):
        if self.preview_job is None:
            self.preview_job = self.root.after_idle(self._draw)

    def _draw(self):
        self.preview_job = None
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        unit = min(cw//16, ch//9)
        if unit < 1:
            return
        size = (16*unit, 9*unit)
        ox, oy = self.origin = ((cw-size[0])//2, (ch-size[1])//2)
        try:
            if self.view is None or self.view.size != size or self.view.layout is not self.layout:
                self.view = Renderer(self.project.analysis, self.project.track, self.layout, size)
            frame = self.view.frame(self.position)
        except (ValueError, OSError) as exc:
            if self.playing:
                self.pause()
            self.status.set(f"无法预览  ·  {exc}")
            return
        self.image = ImageTk.PhotoImage(frame, master=self.root)
        self.canvas.delete("all")
        self.canvas.create_image(ox, oy, anchor="nw", image=self.image)
        if self.handles and self.layout.layers[self.selected].visible and not self.playing:
            l, t, r, b = self.layout.bounds(self.selected, size)
            self.canvas.create_rectangle(l+ox, t+oy, r+ox, b+oy, outline="#e0dbff", dash=(5, 4))
            self.canvas.create_rectangle(r+ox-5, b+oy-5, r+ox+5, b+oy+5, fill=ACCENT, outline=INK)
        self._timeline()

    def _press(self, e):
        if self.view is None:
            return
        self.canvas.focus_set()
        self.handles = True
        self.pause()
        x, y = e.x-self.origin[0], e.y-self.origin[1]
        size = self.view.size
        current = self.layout.layers[self.selected]
        l, t, r, b = self.layout.bounds(self.selected, size)
        if current.visible and abs(r-x) < 10 and abs(b-y) < 10:
            self.drag = ("scale", x, y, current.scale, max(1, math.hypot(r-l, b-t)/2))
            return
        # Shift can move an obscured layer chosen in the inspector, even when
        # another element completely covers its bounds.
        if current.visible and e.state & 0x0001:
            key = self.selected
        else:
            key = self.layout.hit(x, y, size, self.selected)
        if key:
            self.select(key)
            layer = self.layout.layers[key]
            self.drag = ("move", x, y, layer.x, layer.y)

    def _motion(self, e):
        if not self.drag:
            return
        action, x, y, a, b = self.drag
        w, h = self.view.size
        px, py = e.x-self.origin[0], e.y-self.origin[1]
        layer = self.layout.layers[self.selected]
        if action == "move":
            layer.move(a + (px-x)/w, b + (py-y)/h)
        else:
            layer.zoom(a * math.hypot(px-layer.x*w, py-layer.y*h) / b)
        self._positions()
        self.redraw()

    def _wheel(self, e):
        self.handles = True
        layer = self.layout.layers[self.selected]
        layer.zoom(layer.scale * (1.08 if e.num == 4 or e.delta > 0 else 1/1.08))
        self._positions()
        self.redraw()

    def _timeline(self):
        width = self.timeline.winfo_width()
        if width < 3:
            return
        analysis = self.project.analysis
        end = width * self.position / analysis.duration
        self.timestamp.configure(text=f"{clock(self.position)} / {clock(analysis.duration)}")
        self.timeline.delete("all")
        step = max(3, width//260)
        for x in range(0, width, step):
            peak = analysis.rms[min(len(analysis.rms)-1, x*len(analysis.rms)//width)]
            h = 1 + 15*float(peak)
            self.timeline.create_line(x, 18-h, x, 18+h, width=2, fill=ACCENT if x < end else "#49485e")
        self.timeline.create_line(end, 0, end, 36, fill=INK, width=2)

    def _seek_start(self, e):
        self.resume = self.playing
        self.pause()
        self._seek(e)

    def _seek(self, e):
        self.cued = False
        self.position = min(1, max(0, e.x/self.timeline.winfo_width())) * self.project.analysis.duration
        self.redraw()

    def _seek_end(self, e):
        self._seek(e)
        if getattr(self, "resume", False):
            self.toggle()

    def _space(self, e):
        if not isinstance(e.widget, (ttk.Entry, ttk.Combobox, ttk.Button, ttk.Checkbutton)):
            self.toggle()
            return "break"

    def preview_transition(self, outro):
        if self.busy:
            return
        self.pause()
        self.cued = False
        self.position = max(0., self.project.analysis.duration - 2.5) if outro else 0.
        self.toggle()

    def toggle(self):
        if self.playing:
            self.pause()
            return
        if self.busy:
            return
        if self.cued or self.position >= self.project.analysis.duration:
            self.position = 0
        self.cued = False
        self.playing = True
        self.play_btn.configure(text="暂停")
        self.start = time.monotonic() - self.position
        if self.project.ffmpeg:
            self.player.play(self.project.path, self.position, self.project.ffmpeg)
        self._tick()

    def pause(self):
        self.playing = False
        self.player.stop()
        self.play_btn.configure(text="播放")
        if self.play_job is not None:
            self.root.after_cancel(self.play_job)
            self.play_job = None
        self.redraw()

    def _tick(self):
        self.play_job = None
        if not self.playing:
            return
        self.position = min(time.monotonic()-self.start, self.project.analysis.duration)
        if self.player.error:
            self.status.set(self.player.error[:85])
        if self.position >= self.project.analysis.duration:
            self.pause()
        else:
            self.redraw()
            self.play_job = self.root.after(30, self._tick)

    def open_dialog(self):
        if self.busy:
            return
        self.pause()
        patterns = " ".join("*" + ext for ext in AUDIO_EXTENSIONS)
        path = filedialog.askopenfilename(title="打开音频", filetypes=[("音乐文件", patterns), ("全部文件", "*")])
        if path:
            self.open(Path(path))

    def open(self, path):
        def read(progress):
            return Project.open(path, progress=progress, cancel=self.cancel)

        def loaded(song):
            self.project = song
            # The first frame is transparent during the intro. Show a readable
            # still without making the first press of Play skip the intro.
            self.position = min(2.05, song.analysis.duration / 2)
            self.cued = True
            self.view = None
            title, artist = song.track.title, song.track.artist
            self.title.set(title)
            self.artist.set(artist)
            self.duration.set("")
            tempo = f"{song.analysis.bpm:.1f} BPM" if song.analysis.bpm else "自由节拍"
            self.info.configure(text=f"{song.path.name[:35]}  ·  {tempo}")
            self.root.title(f"{song.path.name}   /   KrystallizeD Audio")
            if song.ffmpeg:
                self.status.set("分析完成。当前展示片中画面，播放将从头开始。点击时间轴可指定起点。")
            else:
                self.status.set("未找到 FFmpeg，仅可静音预览 PCM WAV。请安装 imageio-ffmpeg 后重启。")
            self.redraw()

        self._task("读取并分析音频", read, loaded)

    def change_cover(self):
        path = filedialog.askopenfilename(title="更换封面", filetypes=[("图片", "*.png *.jpg *.jpeg *.webp *.bmp")])
        if path:
            try:
                self.project.track.cover = load_cover(Path(path))
                self.view = None
                self.redraw()
            except ValueError as exc:
                messagebox.showerror("封面错误", str(exc))

    def _output_layout(self):
        # Safe guides are an editor overlay. Never bake them into user output.
        layout = copy.deepcopy(self.layout)
        layout.fx.safe_area_debug = False
        return layout

    def save_template(self):
        file = filedialog.asksaveasfilename(title="保存模板", defaultextension=".json",
                                            filetypes=[("KrystallizeD 布局", "*.json")])
        if file:
            try:
                path = Path(file)
                if path.suffix.lower() != ".json":
                    raise ValueError("请选择 .json 文件名。")
                save_layout(self._output_layout(), path)
                self.status.set(f"已保存模板  ·  {path.name}")
            except (OSError, ValueError) as exc:
                messagebox.showerror("无法保存", str(exc))

    def load_template(self):
        file = filedialog.askopenfilename(title="加载模板", filetypes=[("KrystallizeD 布局", "*.json")])
        if file:
            try:
                self.layout = load_layout(Path(file))
                self.layout.fx.safe_area_debug = self.inspector.debug.get()
                self._sync()
                self.status.set(f"已载入模板  ·  {Path(file).name}")
            except (OSError, ValueError) as exc:
                messagebox.showerror("无法加载", str(exc))

    def export_dialog(self):
        if self.busy:
            return
        self.pause()
        try:
            find_ffmpeg()
            text = self.duration.get().strip()
            try:
                value = float(text) if text else None
            except ValueError as exc:
                raise ValueError("截取秒数须为正数，留空表示全曲。") from exc
            duration = clip_duration(value, self.project.analysis.duration)
        except (OSError, ValueError) as exc:
            messagebox.showerror("无法导出", str(exc))
            return
        path = filedialog.asksaveasfilename(title="导出 MP4", defaultextension=".mp4",
                                             initialfile=self.project.path.stem+".mp4",
                                             filetypes=[("H.264 视频", "*.mp4")])
        if not path:
            return
        output = Path(path)
        profile = list(PROFILES)[self.profile.current()]
        audio = list(AUDIO_MODES)[self.audio.current()]
        # Capture an independent layout and track. Large, read-only features are shared.
        song = replace(self.project, track=replace(self.project.track))
        layout = self._output_layout()

        def encode(progress):
            song.export(output, layout, profile, duration, audio, progress, self.cancel)

        def finished(_):
            self.status.set(f"导出完成  ·  {output.name}")
            messagebox.showinfo("导出完成", f"视频已保存至\n{output}")

        self._task(f"正在导出  ·  {PROFILES_UI[profile]}", encode, finished)

    def _task(self, label, work, done):
        if self.busy:
            return
        self.pause()
        self.busy = True
        self.cancel.clear()
        for button in (self.open_btn, self.export_btn, self.play_btn, *self.inspector.preview_buttons):
            button.state(["disabled"])
        self.cancel_btn.state(["!disabled"])
        self.progress.configure(value=0)
        self.status.set(label)

        def run():
            previous = -1

            def report(value):
                nonlocal previous
                # Coalesce updates even for very long songs.
                tick = int(value*1000)
                if tick != previous:
                    previous = tick
                    self.messages.put(("progress", value))

            try:
                result = work(report)
            except Exception as exc:
                self.messages.put(("error", exc))
            else:
                self.messages.put(("done", result))

        def poll():
            while True:
                try:
                    kind, data = self.messages.get_nowait()
                except queue.Empty:
                    self.root.after(45, poll)
                    return
                if kind == "progress":
                    self.progress.configure(value=data)
                    self.status.set(f"{label}    {int(100*data)}%")
                    continue
                self.busy = False
                if self.closing:
                    self.root.destroy()
                    return
                self.cancel_btn.state(["disabled"])
                for button in (self.open_btn, self.export_btn, self.play_btn, *self.inspector.preview_buttons):
                    button.state(["!disabled"])
                if kind == "done":
                    done(data)
                else:
                    self.progress.configure(value=0)
                    if isinstance(data, InterruptedError):
                        self.status.set("任务已取消")
                    else:
                        self.status.set("任务失败")
                        messagebox.showerror("处理失败", str(data))
                return

        threading.Thread(target=run, daemon=True).start()
        self.root.after(45, poll)

    def close(self):
        if self.busy and not messagebox.askyesno("退出", "正在处理音频或视频，是否取消任务并退出？"):
            return
        self.player.stop()
        if self.busy:
            self.closing = True
            self.cancel.set()
            self.root.withdraw()
        else:
            self.root.destroy()


def launch(path: Path | None = None):
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise RuntimeError("无法连接图形桌面。请在桌面环境启动，或使用 export 命令。") from exc
    with tempfile.TemporaryDirectory(prefix="krystallized-", ignore_cleanup_errors=True) as folder:
        demo = Path(folder) / "Afterglow.wav"
        write_demo(demo)
        studio = Studio(root, demo)
        if path:
            root.after(100, lambda: studio.open(path))
        root.mainloop()
