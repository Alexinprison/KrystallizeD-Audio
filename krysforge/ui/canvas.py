"""画布：显示原版渲染结果，并支持选择、拖动、缩放手柄和安全区。"""
from __future__ import annotations

import tkinter as tk
from typing import Callable

from PIL import Image, ImageTk

from . import theme

DESIGN_W, DESIGN_H = 1280, 720
HANDLES = ("nw", "n", "ne", "e", "se", "s", "sw", "w")
CURSORS = {
    "nw": "size_nw_se", "se": "size_nw_se", "ne": "size_ne_sw", "sw": "size_ne_sw",
    "n": "size_ns", "s": "size_ns", "e": "size_we", "w": "size_we",
}


class PreviewCanvas(tk.Canvas):
    def __init__(self, master, *, on_select: Callable[[str], None],
                 on_transform: Callable[[str, dict], None],
                 on_transform_begin: Callable[[], None],
                 on_transform_end: Callable[[], None],
                 on_double_click: Callable[[str], None] | None = None,
                 on_context: Callable[[str, int, int], None] | None = None):
        super().__init__(master, bg=theme.BG, highlightthickness=0, bd=0)
        self.on_select = on_select
        self.on_transform = on_transform
        self.on_transform_begin = on_transform_begin
        self.on_transform_end = on_transform_end
        self.on_double_click = on_double_click
        self.on_context = on_context
        self.document = None
        self.frame: Image.Image | None = None
        self._photo = None
        self._scaled_cache: tuple | None = None
        self._scaled_image = None
        self.safe_area = False
        self.zoom = 1.0
        self.selection = ""
        self._rect = (0, 0, 1, 1)
        self._scale = 1.0
        self._drag = None
        self._guides = None
        self._hover_handle = None
        self._hover_element = False
        self._frame_key = None
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", self._motion)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Double-Button-1>", self._double)
        self.bind("<Button-3>", self._context)
        self.bind("<Motion>", self._hover)
        self.bind("<Control-MouseWheel>", self._wheel)
        self.bind("<Leave>", lambda _e: self._set_guides(None))

    # ------------------------------------------------------------------
    def set_document(self, document) -> None:
        self.document = document
        self.selection = document.selection if document else ""
        self.redraw()

    def set_selection(self, uid: str) -> None:
        self.selection = uid
        self.redraw()

    def set_safe_area(self, enabled: bool) -> None:
        self.safe_area = enabled
        self.redraw()

    def set_frame(self, image: Image.Image | None) -> None:
        self.frame = image
        self._frame_key = (id(image), image.size if image else None)
        self.redraw()

    def redraw(self) -> None:
        self.delete("all")
        width = max(2, self.winfo_width())
        height = max(2, self.winfo_height())
        rect = self._fit_rect(width, height)
        self._rect = rect
        x, y, w, h = rect
        # 背板
        self.create_rectangle(0, 0, width, height, fill=theme.BG, outline="")
        if w < 20 or h < 20:
            return
        # 画布阴影与边框
        self.create_rectangle(x + 5, y + 7, x + w + 5, y + h + 7,
                              fill="#05070B", outline="")
        if self.frame is not None:
            photo = self._photo_for(w, h)
            self.create_image(x, y, anchor="nw", image=photo)
            self._photo = photo
        else:
            self.create_rectangle(x, y, x + w, y + h, fill="#0D1119", outline="")
            self.create_text(x + w / 2, y + h / 2, text="正在准备预览…",
                             fill=theme.DIM, font=(theme.UI_FAMILY, 12))
        self.create_rectangle(x, y, x + w, y + h, outline=theme.BORDER_LIGHT, width=1)
        self._draw_safe_area(x, y, w, h)
        if self.document is not None:
            self._draw_selection()
        if self._guides:
            for gx in self._guides.get("x", ()):
                px = x + gx * w
                self.create_line(px, y, px, y + h, fill=theme.ACCENT, dash=(3, 4))
            for gy in self._guides.get("y", ()):
                py = y + gy * h
                self.create_line(x, py, x + w, py, fill=theme.ACCENT, dash=(3, 4))
        # 画布标识
        self.create_text(x + 8, y - 12, anchor="w", text="1280 × 720",
                         fill=theme.DIM, font=(theme.MONO_FAMILY, 8))
        zoom = int(round(self.zoom * 100))
        self.create_text(x + w - 8, y - 12, anchor="e", text=f"适应 {zoom}%",
                         fill=theme.DIM, font=(theme.MONO_FAMILY, 8))

    def _draw_dot_grid(self, width: int, height: int) -> None:
        step = 28
        for gx in range(step, width, step):
            for gy in range(step, height, step):
                self.create_line(gx, gy, gx + 1, gy, fill="#141A26")

    def _fit_rect(self, width: int, height: int):
        pad_x, pad_y = 26, 30
        avail_w = max(40, width - pad_x * 2)
        avail_h = max(40, height - pad_y * 2)
        scale = min(avail_w / DESIGN_W, avail_h / DESIGN_H) * self.zoom
        w, h = DESIGN_W * scale, DESIGN_H * scale
        x = (width - w) / 2
        y = (height - h) / 2 + 4
        self._scale = scale
        return x, y, w, h

    def _photo_for(self, width, height):
        key = (self._frame_key, round(width), round(height))
        if self._scaled_cache != key or self._scaled_image is None:
            image = self.frame
            if image.size != (round(width), round(height)):
                image = image.resize((max(1, round(width)), max(1, round(height))),
                                     Image.Resampling.BILINEAR)
            self._scaled_image = ImageTk.PhotoImage(image, master=self)
            self._scaled_cache = key
        return self._scaled_image

    # ------------------------------------------------------------------
    def _draw_safe_area(self, x, y, w, h):
        if not self.safe_area:
            return
        color = "#5EEAD4"
        for frac in (.08, .92):
            self.create_line(x + w * frac, y, x + w * frac, y + h,
                             fill=color, dash=(3, 5), width=1)
        for frac in (.08, .12, .92, .95):
            self.create_line(x, y + h * frac, x + w, y + h * frac,
                             fill="#FFC46B" if frac in (.12, .95) else color,
                             dash=(3, 5), width=1)
        self.create_line(x, y + h / 2, x + w, y + h / 2, fill=color, dash=(2, 6))

    def _element(self, uid: str):
        if self.document is None:
            return None
        return self.document.element(uid)

    def _draw_selection(self) -> None:
        element = self._element(self.selection)
        if element is None:
            return
        x, y, w, h = self._rect
        box = self._element_box(element)
        if box is None:
            return
        left, top, right, bottom = box
        color = theme.WARN if element.locked else theme.ACCENT
        self.create_rectangle(left, top, right, bottom, outline=color,
                              width=1.5, dash=(5, 4))
        if not element.locked and element.visible:
            self._draw_handles(left, top, right, bottom)
        # 名称标签
        name = element.name or element.kind
        if len(name) > 22:
            name = name[:21] + "…"
        text_id = self.create_text(left + 6, top - 10, anchor="sw", text=name,
                                   fill=theme.ACCENT_INK, font=(theme.UI_FAMILY, 8, "bold"))
        bbox = self.bbox(text_id)
        if bbox:
            pad = 4
            self.create_rectangle(bbox[0] - pad, bbox[1] - 1, bbox[2] + pad, bbox[3] + 1,
                                  fill=theme.ACCENT, outline="")
            self.tag_raise(text_id)
        if element.locked:
            self.create_text(right - 6, top - 10, anchor="se", text="锁定",
                             fill=theme.WARN, font=(theme.UI_FAMILY, 8))

    def _draw_handles(self, left, top, right, bottom):
        points = {
            "nw": (left, top), "n": ((left + right) / 2, top),
            "ne": (right, top), "e": (right, (top + bottom) / 2),
            "se": (right, bottom), "s": ((left + right) / 2, bottom),
            "sw": (left, bottom), "w": (left, (top + bottom) / 2),
        }
        for key, (px, py) in points.items():
            size = 4 if key in ("n", "s", "e", "w") else 5
            active = key == self._hover_handle
            self.create_rectangle(px - size, py - size, px + size, py + size,
                                  fill=theme.ACCENT if active else theme.PANEL,
                                  outline=theme.ACCENT, width=1.2)

    # ------------------------------------------------------------------
    def _element_box(self, element):
        if self.document is None:
            return None
        x, y, w, h = self._rect
        try:
            left, top, right, bottom = element.box((DESIGN_W, DESIGN_H))
        except Exception:
            return None
        sx, sy = w / DESIGN_W, h / DESIGN_H
        return (x + left * sx, y + top * sy, x + right * sx, y + bottom * sy)

    def _to_design(self, px, py):
        x, y, w, h = self._rect
        if w <= 0 or h <= 0:
            return 0.0, 0.0
        return (px - x) / w * DESIGN_W, (py - y) / h * DESIGN_H

    def _handle_at(self, px, py):
        element = self._element(self.selection)
        if element is None or element.locked or not element.visible:
            return None
        box = self._element_box(element)
        if box is None:
            return None
        left, top, right, bottom = box
        points = {
            "nw": (left, top), "n": ((left + right) / 2, top),
            "ne": (right, top), "e": (right, (top + bottom) / 2),
            "se": (right, bottom), "s": ((left + right) / 2, bottom),
            "sw": (left, bottom), "w": (left, (top + bottom) / 2),
        }
        for key, (hx, hy) in points.items():
            if abs(px - hx) <= 7 and abs(py - hy) <= 7:
                return key
        return None

    def _hit(self, px, py) -> str:
        if self.document is None:
            return ""
        dx, dy = self._to_design(px, py)
        for element in reversed(self.document.composition):
            if not element.visible:
                continue
            try:
                if element.contains(dx, dy, (DESIGN_W, DESIGN_H)):
                    return element.uid
            except Exception:
                pass
            # 锁定图层用外框命中，便于在画布上选中。
            if element.locked:
                left, top, right, bottom = element.box((DESIGN_W, DESIGN_H))
                if left <= dx <= right and top <= dy <= bottom:
                    return element.uid
        return ""

    # ------------------------------------------------------------------
    def _press(self, event):
        if self.document is None:
            return
        self.focus_set()
        handle = self._handle_at(event.x, event.y)
        uid = self.selection
        if handle is None:
            uid = self._hit(event.x, event.y)
            if uid != self.selection:
                self.selection = uid
                self.on_select(uid)
                self.redraw()
        element = self._element(uid)
        if element is None:
            return
        if handle is None and element.locked:
            return
        self.on_transform_begin()
        dx, dy = self._to_design(event.x, event.y)
        self._drag = {
            "mode": "resize" if handle else "move",
            "handle": handle,
            "uid": uid,
            "start": (dx, dy),
            "x": element.x, "y": element.y,
            "width": element.width, "height": element.height,
        }
        self._set_guides(None)

    def _motion(self, event):
        drag = self._drag
        if drag is None:
            return
        dx, dy = self._to_design(event.x, event.y)
        mx = (dx - drag["start"][0]) / DESIGN_W
        my = (dy - drag["start"][1]) / DESIGN_H
        if drag["mode"] == "move":
            x = max(0.0, min(1.0, drag["x"] + mx))
            y = max(0.0, min(1.0, drag["y"] + my))
            guides = {"x": [], "y": []}
            if abs(x - .5) < .008 and not (event.state & 0x0008):
                x = .5
                guides["x"].append(.5)
            if abs(y - .5) < .008 and not (event.state & 0x0008):
                y = .5
                guides["y"].append(.5)
            self._set_guides(guides if (guides["x"] or guides["y"]) else None)
            self.on_transform(drag["uid"], {"x": x, "y": y})
        else:
            self._resize(drag, mx, my, event.state)
        self.redraw()

    def _resize(self, drag, mx, my, state):
        handle = drag["handle"]
        left = drag["x"] - drag["width"] / 2
        right = drag["x"] + drag["width"] / 2
        top = drag["y"] - drag["height"] / 2
        bottom = drag["y"] + drag["height"] / 2
        if "w" in handle:
            left += mx
        if "e" in handle:
            right += mx
        if "n" in handle:
            top += my
        if "s" in handle:
            bottom += my
        width = max(.01, min(2.0, right - left))
        height = max(.01, min(2.0, bottom - top))
        if state & 0x0001 and len(handle) == 2:  # Shift: 保持宽高比
            ratio = drag["height"] / max(drag["width"], 1e-6)
            if abs(mx) > abs(my):
                height = max(.01, min(2.0, width * ratio))
            else:
                width = max(.01, min(2.0, height / max(ratio, 1e-6)))
            if "w" in handle:
                left = right - width
            else:
                right = left + width
            if "n" in handle:
                top = bottom - height
            else:
                bottom = top + height
        x = max(0.0, min(1.0, (left + right) / 2))
        y = max(0.0, min(1.0, (top + bottom) / 2))
        self.on_transform(drag["uid"], {"x": x, "y": y, "width": width, "height": height})

    def _release(self, _event=None):
        if self._drag is not None:
            self._drag = None
            self._set_guides(None)
            self.on_transform_end()
            self.redraw()

    def _double(self, event):
        uid = self._hit(event.x, event.y)
        if uid and self.on_double_click:
            self.selection = uid
            self.on_select(uid)
            self.on_double_click(uid)

    def _context(self, event):
        uid = self._hit(event.x, event.y)
        if uid != self.selection:
            self.selection = uid
            self.on_select(uid)
            self.redraw()
        if uid and self.on_context:
            self.on_context(uid, event.x_root, event.y_root)

    def _hover(self, event):
        handle = self._handle_at(event.x, event.y)
        if handle != self._hover_handle:
            self._hover_handle = handle
            self.redraw()
        if handle:
            self.configure(cursor=CURSORS.get(handle, "hand2"))
            return
        uid = self._hit(event.x, event.y)
        element = self._element(uid)
        if element is not None and not element.locked:
            self.configure(cursor="fleur")
        else:
            self.configure(cursor="hand2" if uid else "")

    def _set_guides(self, guides):
        if guides != self._guides:
            self._guides = guides
            self.redraw()

    def _wheel(self, event):
        step = 0.1 if event.delta > 0 else -0.1
        self.zoom = max(0.6, min(1.8, self.zoom + step))
        self.redraw()
        return "break"
