"""底部时间轴：波形、拍点、关键帧与播放头。"""
from __future__ import annotations

import tkinter as tk

from . import theme

LEFT = 18
RIGHT = 18


class Timeline(tk.Frame):
    def __init__(self, master, *, on_seek, on_seek_normalized=None):
        super().__init__(master, bg=theme.PANEL, height=124)
        self.pack_propagate(False)
        self.on_seek = on_seek
        self.on_seek_normalized = on_seek_normalized
        self.document = None
        self.analysis = None
        self.duration = 12.0
        self.time = 0.0
        self.wave: list[float] = []
        self.beats: list[float] = []
        self._drag = False
        self._hover_x = None
        header = tk.Frame(self, bg=theme.PANEL, height=24)
        header.pack(fill="x", side="bottom")
        self.hint = tk.Label(header, text="拖动播放头定位；关键帧以菱形显示", bg=theme.PANEL,
                             fg=theme.DIM, font=(theme.UI_FAMILY, 8))
        self.hint.pack(side="left", padx=18)
        self.count = tk.Label(header, text="", bg=theme.PANEL, fg=theme.DIM,
                              font=(theme.MONO_FAMILY, 8))
        self.count.pack(side="right", padx=18)
        self.canvas = tk.Canvas(self, bg=theme.PANEL, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda _e: self.redraw())
        self.canvas.bind("<Button-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)

    def set_document(self, document):
        self.document = document
        self.redraw()

    def set_analysis(self, analysis):
        self.analysis = analysis
        if analysis is None:
            self.wave, self.beats = [], []
        else:
            self.duration = max(1e-3, analysis.duration)
            rms = analysis.rms
            points = 360
            idx = [int(i * max(0, len(rms) - 1) / (points - 1)) for i in range(points)]
            values = [float(rms[i]) for i in idx]
            peak = max(values) if values else 1.0
            self.wave = [min(1.0, v / max(peak, 1e-6)) for v in values]
            beats = getattr(analysis, "beat_times", None)
            if beats is None:
                beats = []
            self.beats = [float(t) for t in beats if 0 <= t <= self.duration]
        self.redraw()

    def set_time(self, seconds: float):
        self.time = max(0.0, min(self.duration, seconds))
        self.redraw()

    def redraw(self):
        canvas = self.canvas
        canvas.delete("all")
        width = canvas.winfo_width()
        height = canvas.winfo_height()
        if width < 40 or height < 20:
            return
        x0, x1 = LEFT, width - RIGHT
        top, bottom = 14, height - 18
        track_top, track_bottom = top + 10, bottom - 10
        canvas.create_rectangle(0, 0, width, height, fill=theme.PANEL, outline="")
        # 秒刻度
        step = self._step()
        t = 0.0
        while t <= self.duration + 1e-6:
            x = x0 + (t / self.duration) * (x1 - x0)
            major = abs(t - round(t)) < 1e-6
            canvas.create_line(x, track_top, x, track_bottom,
                               fill=theme.BORDER if major else theme.BORDER_SOFT)
            if major and (step <= 1 or int(round(t)) % int(step) == 0):
                canvas.create_text(x, 8, text=f"{int(round(t)):02d}", fill=theme.DIM,
                                   font=(theme.MONO_FAMILY, 7))
            t += step
        # 波形
        if self.wave:
            mid = (track_top + track_bottom) / 2
            span = (track_bottom - track_top) * .46
            bar = max(1.0, (x1 - x0) / len(self.wave) * .55)
            for i, value in enumerate(self.wave):
                x = x0 + i / max(1, len(self.wave) - 1) * (x1 - x0)
                h = max(1.0, value * span)
                canvas.create_line(x, mid - h, x, mid + h,
                                   fill="#2A6F73", width=bar)
        # 拍点
        for beat in self.beats:
            x = x0 + (beat / self.duration) * (x1 - x0)
            canvas.create_line(x, track_top - 3, x, track_top + 3,
                               fill="#FFB86B", width=1)
        # 关键帧
        element = None
        if self.document is not None:
            element = self.document.element(self.document.selection)
        key_count = 0
        if element is not None:
            key_count = len(element.keys)
            for key in element.keys:
                x = x0 + key.at * (x1 - x0)
                y = track_top + 2
                canvas.create_polygon(x, y - 5, x + 5, y, x, y + 5, x - 5, y,
                                      fill=theme.ACCENT, outline=theme.PANEL)
        # 已播放区域
        px = x0 + (self.time / self.duration) * (x1 - x0)
        canvas.create_line(x0, bottom, px, bottom, fill=theme.ACCENT_DIM, width=2)
        canvas.create_line(px, top, px, bottom, fill=theme.ACCENT, width=1)
        canvas.create_polygon(px - 6, top, px + 6, top, px, top + 8,
                              fill=theme.ACCENT, outline="")
        if self._hover_x is not None and not self._drag:
            canvas.create_line(self._hover_x, track_top, self._hover_x, bottom,
                               fill=theme.BORDER_LIGHT, dash=(2, 3))
        self.count.configure(text=f"关键帧 {key_count} · {self.duration:.1f}s")

    def _step(self):
        if self.duration <= 8:
            return .5
        if self.duration <= 16:
            return 1
        return 2

    def _time_at(self, event):
        width = self.canvas.winfo_width()
        x0, x1 = LEFT, width - RIGHT
        if x1 <= x0:
            return 0.0
        ratio = (event.x - x0) / (x1 - x0)
        return max(0.0, min(1.0, ratio)) * self.duration

    def _press(self, event):
        if event.y < 8:
            return
        self._drag = True
        self.on_seek(self._time_at(event))

    def _motion(self, event):
        if self._drag:
            self.on_seek(self._time_at(event))

    def _release(self, _event):
        self._drag = False
        self.redraw()

    def _hover(self, event):
        x = event.x
        if LEFT <= x <= self.canvas.winfo_width() - RIGHT:
            self._hover_x = x
        else:
            self._hover_x = None
        self.redraw()
