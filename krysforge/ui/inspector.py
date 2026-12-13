"""右侧检查器：图层参数、关键帧与场景参数。"""
from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import theme
from .widgets import (ChoiceRow, ColorRow, EntryRow, IconButton, LabeledSlider,
                      ModalDialog, ScrollFrame, Section, TextAreaRow, ToggleRow,
                      divider, label)

IMAGE_TYPES = [("图片", "*.png *.jpg *.jpeg *.webp *.bmp *.gif"), ("所有文件", "*.*")]
MEDIA_TYPES = [("图片或视频", "*.png *.jpg *.jpeg *.webp *.bmp *.gif *.mp4 *.mov *.m4v *.webm *.mkv *.avi"),
               ("所有文件", "*.*")]


class TabBar(tk.Frame):
    def __init__(self, master, tabs: list[tuple[str, str]], on_change):
        super().__init__(master, bg=theme.PANEL)
        self.buttons: dict[str, tk.Label] = {}
        self.underlines: dict[str, tk.Frame] = {}
        self.on_change = on_change
        row = tk.Frame(self, bg=theme.PANEL)
        row.pack(fill="x", padx=12, pady=(10, 0))
        for key, text in tabs:
            holder = tk.Frame(row, bg=theme.PANEL, cursor="hand2")
            holder.pack(side="left", expand=True, fill="x")
            item = tk.Label(holder, text=text, bg=theme.PANEL, fg=theme.MUTED,
                            font=(theme.UI_FAMILY, 10, "bold"), pady=8)
            item.pack(fill="x")
            underline = tk.Frame(holder, bg=theme.PANEL, height=2)
            underline.pack(fill="x")
            item.bind("<Button-1>", lambda _e, k=key: self.select(k))
            holder.bind("<Button-1>", lambda _e, k=key: self.select(k))
            self.buttons[key] = item
            self.underlines[key] = underline
        tk.Frame(self, bg=theme.BORDER, height=1).pack(fill="x", pady=(0, 0))
        self.current = ""

    def select(self, key: str):
        self.current = key
        for name, item in self.buttons.items():
            active = name == key
            item.configure(fg=theme.ACCENT if active else theme.MUTED)
            self.underlines[name].configure(bg=theme.ACCENT if active else theme.PANEL)
        self.on_change(key)


class InspectorPanel(tk.Frame):
    def __init__(self, master, app, *, on_structure_change=None):
        super().__init__(master, bg=theme.PANEL, width=344)
        self.pack_propagate(False)
        self.app = app
        self.on_structure_change = on_structure_change or (lambda: None)
        self.tabs = TabBar(self, [("layer", "图层参数"), ("scene", "场景参数")], self.show)
        self.tabs.pack(fill="x")
        self.layer_scroll = tk.Frame(self, bg=theme.PANEL)
        self.scene_scroll = tk.Frame(self, bg=theme.PANEL)
        self.layer_scroll.pack(fill="both", expand=True)
        self.layer_view = None
        self.scene_view = None
        self._layer_uid = None
        self._scene_doc = None

    # ------------------------------------------------------------------
    def show(self, key: str):
        if key == "layer":
            self.scene_scroll.pack_forget()
            self.layer_scroll.pack(fill="both", expand=True)
            self.rebuild_layer()
        else:
            self.layer_scroll.pack_forget()
            self.scene_scroll.pack(fill="both", expand=True)
            self.rebuild_scene()

    def select_tab(self, key: str):
        self.tabs.select(key)

    def refresh_keys(self):
        if self.layer_view is not None:
            self.layer_view._refresh_keys()
            self.layer_view.keys_section.set_right(f"{len(self.layer_view.element.keys)} 个")

    # ------------------------------------------------------------------
    def rebuild_layer(self, force: bool = False):
        document = self.app.document
        uid = document.selection if document else ""
        if not force and uid == self._layer_uid and self.layer_view is not None:
            return
        self._layer_uid = uid
        for child in self.layer_scroll.winfo_children():
            child.destroy()
        if document is None or not uid:
            self.layer_view = None
            self._empty_layer()
            return
        element = document.element(uid)
        if element is None:
            self._empty_layer()
            return
        self.layer_view = LayerView(self.layer_scroll, self.app, document, element,
                                    on_structure_change=self.on_structure_change)
        self.layer_view.pack(fill="both", expand=True)

    def _empty_layer(self):
        frame = tk.Frame(self.layer_scroll, bg=theme.PANEL)
        frame.pack(fill="both", expand=True)
        label(frame, "未选择图层", fg=theme.MUTED, font=(theme.UI_FAMILY, 12, "bold")).pack(pady=(60, 6))
        label(frame, "在左侧列表或画布上选择一个图层\n即可调整外观、变换和音乐响应",
              fg=theme.DIM, justify="center").pack()

    # ------------------------------------------------------------------
    def rebuild_scene(self, force: bool = False):
        document = self.app.document
        if document is None:
            return
        if not force and self._scene_doc is document and self.scene_view is not None:
            return
        self._scene_doc = document
        for child in self.scene_scroll.winfo_children():
            child.destroy()
        self.scene_view = SceneView(self.scene_scroll, self.app, document)
        self.scene_view.pack(fill="both", expand=True)


class LayerView(tk.Frame):
    def __init__(self, master, app, document, element, *, on_structure_change):
        super().__init__(master, bg=theme.PANEL)
        self.app = app
        self.document = document
        self.element = element
        self.on_structure_change = on_structure_change
        uid = element.uid
        engine = app.engine
        scroll = ScrollFrame(self, bg=theme.PANEL)
        scroll.pack(fill="both", expand=True)
        self.scroll = scroll
        body = scroll.interior
        # 顶部身份区
        header = tk.Frame(body, bg=theme.PANEL)
        header.pack(fill="x", padx=14, pady=(12, 2))
        color = theme.kind_color(element.kind)
        canvas = tk.Canvas(header, width=36, height=36, bg=theme.PANEL,
                           highlightthickness=0, bd=0)
        canvas.pack(side="left", padx=(0, 8))
        from .layers import KIND_GLYPHS
        from .widgets import mix_color, round_rect
        round_rect(canvas, 1, 1, 35, 35, 9, fill=mix_color(color, theme.BG, .7),
                   outline=mix_color(color, theme.BG, .45))
        canvas.create_text(18, 18, text=KIND_GLYPHS.get(element.kind, "◆"),
                           fill=color, font=(theme.UI_FAMILY, 14, "bold"))
        info = tk.Frame(header, bg=theme.PANEL)
        info.pack(side="left", fill="x", expand=True)
        self.name_var = tk.StringVar(value=element.name)
        name_entry = tk.Entry(info, textvariable=self.name_var, bg=theme.PANEL,
                              fg=theme.TEXT, insertbackground=theme.TEXT, relief="flat",
                              bd=0, font=(theme.UI_FAMILY, 12, "bold"),
                              highlightthickness=0)
        name_entry.pack(fill="x")
        name_entry.bind("<Return>", lambda _e: self._commit_name())
        name_entry.bind("<FocusOut>", lambda _e: self._commit_name())
        kind_name = engine.kinds.get(element.kind, element.kind)
        style_name = engine.styles.get(element.kind, {}).get(element.style, element.style)
        subtitle = f"{kind_name} · {style_name}"
        if element.native:
            subtitle += " · 原生图层"
        label(info, subtitle, fg=theme.MUTED, font=(theme.UI_FAMILY, 8)).pack(fill="x")
        actions = tk.Frame(header, bg=theme.PANEL)
        actions.pack(side="right")
        IconButton(actions, "●" if element.visible else "○",
                   lambda: app.toggle_element(uid, "visible"), size=24,
                   color=theme.ACCENT if element.visible else theme.DIM,
                   tooltip="显示 / 隐藏").pack(side="left")
        IconButton(actions, "■" if element.locked else "□",
                   lambda: app.toggle_element(uid, "locked"), size=24,
                   color=theme.WARN if element.locked else theme.DIM,
                   tooltip="锁定 / 解锁").pack(side="left")
        tk.Frame(body, bg=theme.BORDER, height=1).pack(fill="x", padx=14, pady=(10, 8))
        # 组件预设
        preset_row = tk.Frame(body, bg=theme.PANEL)
        preset_row.pack(fill="x", padx=14)
        from .widgets import PillButton
        PillButton(preset_row, "替换为同类组件预设", self._open_presets, kind="soft",
                   height=30, font=(theme.UI_FAMILY, 9)).pack(side="left")
        PillButton(preset_row, "重置参数", self._reset_to_preset, kind="ghost",
                   height=30, font=(theme.UI_FAMILY, 9)).pack(side="left", padx=(8, 0))

        # 变换
        transform = Section(body, "变换", expanded=True)
        transform.pack(fill="x", pady=(8, 2))
        self._slider(transform.body, "x", "水平位置", *engine.element_ranges["x"], percent=True)
        self._slider(transform.body, "y", "垂直位置", *engine.element_ranges["y"], percent=True)
        self._slider(transform.body, "width", "宽度", *engine.element_ranges["width"], percent=True)
        self._slider(transform.body, "height", "高度", *engine.element_ranges["height"], percent=True)
        self._slider(transform.body, "scale", "缩放", *engine.element_ranges["scale"], decimals=2)
        self._slider(transform.body, "angle", "旋转", *engine.element_ranges["angle"],
                     formatter=lambda v: f"{v:.0f}°")
        self._slider(transform.body, "opacity", "不透明度", *engine.element_ranges["opacity"], percent=True)

        # 外观
        look = Section(body, "外观", expanded=True)
        look.pack(fill="x", pady=2)
        choices = engine.styles.get(element.kind, {})
        self.style_choice = ChoiceRow(look.body, "样式", choices, element.style,
                                      on_change=lambda value: self._set_style(value))
        self.style_choice.pack(fill="x", pady=2)
        self._choice(look.body, "blend", "混合", engine.blends, element.blend)
        self._color(look.body, "color", "主色", element.color)
        self._color(look.body, "color2", "副色", element.color2)
        if element.kind == "text":
            self._text(look.body)
            self._choice(look.body, "font", "字体", engine.faces, element.font)
            self._choice(look.body, "align", "对齐", engine.aligns, element.align)
        if element.kind in ("image", "background", "cover") or element.style in ("image", "video", "album"):
            self._image(look.body)
        for attr in ("count", "thickness", "smooth", "glow", "gain"):
            if attr in engine.element_ranges:
                low, high = engine.element_ranges[attr]
                self._slider(look.body, attr, _label_for(attr), low, high,
                             percent=attr not in ("count", "gain"),
                             decimals=0 if attr == "count" else (2 if attr == "gain" else 2))

        # 音乐响应
        music = Section(body, "音乐响应", expanded=True)
        music.pack(fill="x", pady=2)
        self._choice(music.body, "driver", "驱动信号", engine.drivers, element.driver)
        self._choice(music.body, "target", "作用参数", engine.targets, element.target)
        self._slider(music.body, "amount", "响应幅度", *engine.element_ranges["amount"],
                     formatter=lambda v: f"{v * 100:.0f}%")

        # 关键帧
        keys = Section(body, "关键帧", expanded=True)
        keys.pack(fill="x", pady=2)
        self.keys_section = keys
        self.key_box = tk.Frame(keys.body, bg=theme.PANEL)
        self.key_box.pack(fill="x")
        self._refresh_keys()
        keys.set_right(f"{len(element.keys)} 个")
        buttons = tk.Frame(keys.body, bg=theme.PANEL)
        buttons.pack(fill="x", pady=(8, 0))
        PillButton(buttons, "在播放头添加 / 更新", self._add_key, kind="soft", height=28,
                   font=(theme.UI_FAMILY, 9)).pack(side="left")
        PillButton(buttons, "清空", self._clear_keys, kind="ghost", height=28,
                   font=(theme.UI_FAMILY, 9)).pack(side="left", padx=(8, 0))
        label(keys.body, "关键帧时间按模板比例保存，播放时会自动插值。",
              fg=theme.DIM, font=(theme.UI_FAMILY, 8), wraplength=280,
              justify="left").pack(fill="x", pady=(6, 0))
        tk.Frame(body, bg=theme.PANEL, height=18).pack(fill="x")

    # ------------------------------------------------------------------
    def _label_value(self, slider: LabeledSlider):
        return slider.get()

    def _slider(self, parent, attr, text, low, high, *, percent=False, formatter=None,
                decimals=2):
        element = self.element
        slider = LabeledSlider(
            parent, text, low=low, high=high, value=getattr(element, attr),
            percent=percent, formatter=formatter, decimals=decimals,
            on_begin=self.app.begin_edit,
            on_change=lambda value, a=attr: self.app.set_element(self.element.uid, a, value),
            on_end=self.app.end_edit)
        slider.pack(fill="x", pady=2)
        return slider

    def _choice(self, parent, attr, text, options, value):
        row = ChoiceRow(parent, text, options, value,
                        on_change=lambda key, a=attr: self._set_discrete(a, key))
        row.pack(fill="x", pady=2)
        return row

    def _color(self, parent, attr, text, value):
        row = ColorRow(parent, text, value,
                       on_change=lambda color, a=attr: self._set_discrete(a, color))
        row.pack(fill="x", pady=2)
        return row

    def _set_discrete(self, attr, value):
        self.app.begin_edit()
        self.app.set_element(self.element.uid, attr, value)
        self.app.end_edit()
        self.on_structure_change()

    def _set_style(self, value):
        if value == self.element.style:
            return
        self.document.push_undo()
        self.element.style = value
        self.document.touch()
        self.app.schedule_render()
        self.app.refresh_layers()
        self.on_structure_change()
        self.app.rebuild_inspector_layer()

    def _text(self, parent):
        row = TextAreaRow(parent, "文字内容", self.element.text, height=2,
                          on_commit=lambda value: self._set_text(value))
        row.pack(fill="x", pady=(4, 4))
        style = self.element.style
        if style in ("title", "artist", "artist_title"):
            label(parent, "曲名 / 艺术家样式会读取演示曲目信息；自定义文字样式使用上方内容。",
                  fg=theme.DIM, font=(theme.UI_FAMILY, 8), wraplength=280,
                  justify="left").pack(fill="x", pady=(0, 4))

    def _set_text(self, value):
        if value == self.element.text:
            return
        self.document.push_undo()
        self.element.text = value
        self.document.touch()
        self.app.schedule_render()

    def _image(self, parent):
        element = self.element
        box = tk.Frame(parent, bg=theme.PANEL)
        box.pack(fill="x", pady=(6, 2))
        tk.Label(box, text="素材", bg=theme.PANEL, fg=theme.MUTED, width=8, anchor="w",
                 font=(theme.UI_FAMILY, 9)).pack(side="left")
        name = Path(element.image).name if element.image else "未选择"
        self.image_label = tk.Label(box, text=name, bg=theme.CARD, fg=theme.MUTED,
                                    anchor="w", padx=6, font=(theme.UI_FAMILY, 8))
        self.image_label.pack(side="left", fill="x", expand=True, ipady=4)
        IconButton(box, "…", self._choose_image, size=24, bg=theme.PANEL,
                   tooltip="选择图片或视频").pack(side="left", padx=(2, 0))
        IconButton(box, "✕", self._clear_image, size=24, bg=theme.PANEL,
                   color=theme.DIM, tooltip="移除素材").pack(side="left", padx=(0, 2))
        self._choice(parent, "media_fit", "适配", {"fill": "铺满裁剪", "fit": "完整显示"},
                     element.media_fit)
        self._slider(parent, "media_x", "横向焦点", 0, 1, percent=True)
        self._slider(parent, "media_y", "纵向焦点", 0, 1, percent=True)
        self._slider(parent, "media_zoom", "素材缩放", 1, 4, decimals=2)

    def _choose_image(self):
        path = filedialog.askopenfilename(parent=self.winfo_toplevel(),
                                          title="选择图层素材", filetypes=MEDIA_TYPES)
        if path:
            self.document.push_undo()
            self.element.image = str(Path(path))
            self.document.touch()
            self.image_label.configure(text=Path(path).name)
            self.app.schedule_render()
            self.app.notify("已选择素材，保存模板时会复制到素材目录。")

    def _clear_image(self):
        self.document.push_undo()
        self.element.image = ""
        self.document.touch()
        self.image_label.configure(text="未选择")
        self.app.schedule_render()

    def _commit_name(self):
        value = self.name_var.get().strip()
        if value and value != self.element.name:
            self.document.push_undo()
            self.element.name = value[:128]
            self.document.touch()
            self.app.refresh_layers()
            self.on_structure_change()
        self.name_var.set(self.element.name)

    # ------------------------------------------------------------------
    def _refresh_keys(self):
        for child in self.key_box.winfo_children():
            child.destroy()
        element = self.element
        if not element.keys:
            label(self.key_box, "暂无关键帧。把播放头移到目标时间，点击下方按钮。",
                  fg=theme.DIM, font=(theme.UI_FAMILY, 8), wraplength=280,
                  justify="left").pack(fill="x", pady=4)
            return
        duration = self.app.duration
        for index, key in enumerate(element.keys[:40]):
            row = tk.Frame(self.key_box, bg=theme.CARD)
            row.pack(fill="x", pady=1)
            text = f"{key.at * duration:5.2f}s   {key.at * 100:4.1f}%"
            tk.Label(row, text=text, bg=theme.CARD, fg=theme.TEXT,
                     font=(theme.MONO_FAMILY, 8), anchor="w").pack(side="left", padx=6, pady=4)
            IconButton(row, "✕", lambda i=index: self._remove_key(i), size=20,
                       bg=theme.CARD, color=theme.DIM, tooltip="删除关键帧").pack(side="right", padx=2)
            IconButton(row, "◎", lambda k=key.at: self.app.seek_normalized(k), size=20,
                       bg=theme.CARD, color=theme.ACCENT, tooltip="跳转到该时间").pack(side="right")
        if len(element.keys) > 40:
            label(self.key_box, f"仅显示前 40 个，共 {len(element.keys)} 个关键帧。",
                  fg=theme.DIM, font=(theme.UI_FAMILY, 8)).pack(fill="x")

    def _add_key(self):
        self.app.add_keyframe(self.element.uid)
        self._refresh_keys()
        self._sync_keys_count()

    def _remove_key(self, index):
        self.document.push_undo()
        del self.element.keys[index]
        self.document.touch()
        self.app.schedule_render()
        self._refresh_keys()
        self._sync_keys_count()

    def _clear_keys(self):
        if not self.element.keys:
            return
        if not messagebox.askyesno("清空关键帧", "确定删除该图层的全部关键帧吗？",
                                   parent=self.winfo_toplevel()):
            return
        self.document.push_undo()
        self.element.keys.clear()
        self.document.touch()
        self.app.schedule_render()
        self._refresh_keys()
        self._sync_keys_count()

    def _sync_keys_count(self):
        self.keys_section.set_right(f"{len(self.element.keys)} 个")
        self.app.refresh_layers()

    def _open_presets(self):
        from .dialogs import AddLayerDialog
        dialog = AddLayerDialog(self.winfo_toplevel(), self.app,
                                preselect=self.element.kind, apply_uid=self.element.uid)
        dialog.show()

    def _reset_to_preset(self):
        if not messagebox.askyesno("重置参数", "把该图层恢复为同类预设的默认外观与变换？",
                                   parent=self.winfo_toplevel()):
            return
        presets = self.app.engine.recipes(self.element.kind)
        if not presets:
            return
        self.document.push_undo()
        source = presets[0]
        for field in ("width", "height", "scale", "angle", "opacity", "thickness",
                      "smooth", "glow", "gain", "count", "color", "color2", "driver",
                      "target", "amount", "blend", "font", "align", "media_fit"):
            if hasattr(source, field) and hasattr(self.element, field):
                setattr(self.element, field, getattr(source, field))
        self.document.touch()
        self.app.schedule_render()
        self.app.rebuild_inspector_layer()
        self.app.refresh_layers()


class SceneView(tk.Frame):
    def __init__(self, master, app, document):
        super().__init__(master, bg=theme.PANEL)
        self.app = app
        self.document = document
        self.engine = app.engine
        self.fx = document.layout.fx
        scroll = ScrollFrame(self, bg=theme.PANEL)
        scroll.pack(fill="both", expand=True)
        body = scroll.interior

        # 模板信息
        info = Section(body, "模板信息", expanded=True)
        info.pack(fill="x", pady=(6, 2))
        label(info.body, f"模板名称：{document.name}", fg=theme.TEXT, anchor="w",
              font=(theme.UI_FAMILY, 10, "bold")).pack(fill="x", pady=(0, 4))
        theme_row = tk.Frame(info.body, bg=theme.PANEL)
        theme_row.pack(fill="x", pady=2)
        label(theme_row, "视觉主题", fg=theme.MUTED, width=8, anchor="w").pack(side="left")
        label(theme_row, self.engine.themes.get(self.fx.theme, self.fx.theme),
              fg=theme.TEXT).pack(side="left")
        from .widgets import PillButton
        PillButton(theme_row, "更换主题…", self.app.open_template_library, kind="ghost",
                   height=26, font=(theme.UI_FAMILY, 8)).pack(side="right")
        ChoiceRow(info.body, "频谱模式", self.engine.modes, document.layout.mode,
                  on_change=lambda key: self._scene_choice("mode", key)).pack(fill="x", pady=2)
        ChoiceRow(info.body, "调色板", self.engine.palettes, document.layout.palette,
                  on_change=lambda key: self._scene_choice("palette", key)).pack(fill="x", pady=2)
        LabeledSlider(info.body, "节拍响应", low=0, high=2,
                      value=document.layout.response, decimals=2,
                      on_begin=app.begin_edit,
                      on_change=lambda v: self._scene_live("response", v),
                      on_end=app.end_edit).pack(fill="x", pady=2)
        ChoiceRow(info.body, "强度档位", self.engine.levels, self.fx.intensity,
                  on_change=lambda key: self._scene_choice("intensity", key)).pack(fill="x", pady=2)

        # 节拍
        beat = Section(body, "节拍与响应", expanded=True)
        beat.pack(fill="x", pady=2)
        ChoiceRow(beat.body, "节拍判定", self.engine.beat_sources, self.fx.beat_source,
                  on_change=lambda key: self._scene_choice("beat_source", key)).pack(fill="x", pady=2)
        divisions = [("1/4", "1/4 拍"), ("1/2", "1/2 拍"), ("1/1", "1/1 拍"), ("bar", "每小节")]
        ChoiceRow(beat.body, "同步时值", divisions, self.fx.sync_division,
                  on_change=lambda key: self._scene_choice("sync_division", key)).pack(fill="x", pady=2)
        ChoiceRow(beat.body, "音频来源", self.engine.audio_sources, self.fx.audio_source,
                  on_change=lambda key: self._scene_choice("audio_source", key)).pack(fill="x", pady=2)
        for attr in ("push_threshold", "push_smoothing", "push_attack", "push_sustain",
                     "decay", "hold", "trail_time"):
            self._fx_slider(beat.body, attr)

        # 镜头
        shot = Section(body, "镜头与动效", expanded=True)
        shot.pack(fill="x", pady=2)
        for attr in ("shake", "push", "drift", "drift_period", "shake_period",
                     "depth", "director", "impact"):
            self._fx_slider(shot.body, attr)

        # 光效
        light = Section(body, "光效与质感", expanded=False)
        light.pack(fill="x", pady=2)
        for attr in ("flash", "bloom", "grain", "blur", "hue", "dispersion",
                     "vignette", "lights", "grid", "particles"):
            self._fx_slider(light.body, attr)

        # 调色
        color = Section(body, "全局调色", expanded=False)
        color.pack(fill="x", pady=2)
        for attr in ("brightness", "contrast", "saturation"):
            self._fx_slider(color.body, attr, low=0, high=2)

        # 文字
        typo = Section(body, "标题与文字", expanded=False)
        typo.pack(fill="x", pady=2)
        for attr in ("text_edge", "text_gradient", "text_glow", "text_rise",
                     "text_scale", "tracking", "typewriter"):
            self._fx_slider(typo.body, attr)

        # 时间
        timing = Section(body, "时间与过渡", expanded=False)
        timing.pack(fill="x", pady=2)
        for attr in ("intro", "outro", "opener"):
            self._fx_slider(timing.body, attr)

        # 背景
        background = Section(body, "场景背景", expanded=True)
        background.pack(fill="x", pady=2)
        ChoiceRow(background.body, "背景类型", self.engine.backgrounds, self.fx.background,
                  on_change=lambda key: self._scene_choice("background", key)).pack(fill="x", pady=2)
        self.bg_label = label(background.body,
                              Path(self.fx.image).name if self.fx.image else "未选择素材",
                              fg=theme.DIM, font=(theme.UI_FAMILY, 8), anchor="w")
        self.bg_label.pack(fill="x", pady=(2, 4))
        row = tk.Frame(background.body, bg=theme.PANEL)
        row.pack(fill="x", pady=2)
        PillButton(row, "选择背景素材…", self._choose_background, kind="ghost",
                   height=26, font=(theme.UI_FAMILY, 8)).pack(side="left")
        PillButton(row, "清除", self._clear_background, kind="ghost", height=26,
                   font=(theme.UI_FAMILY, 8)).pack(side="left", padx=(6, 0))
        ChoiceRow(background.body, "适配", {"fill": "铺满裁剪", "fit": "完整显示"},
                  self.fx.media_fit,
                  on_change=lambda key: self._scene_choice("media_fit", key)).pack(fill="x", pady=2)
        for attr, text in (("media_x", "横向焦点"), ("media_y", "纵向焦点")):
            LabeledSlider(background.body, text, low=0, high=1, value=getattr(self.fx, attr),
                          percent=True, on_begin=app.begin_edit,
                          on_change=lambda v, a=attr: self._scene_live(a, v),
                          on_end=app.end_edit).pack(fill="x", pady=2)
        LabeledSlider(background.body, "素材缩放", low=1, high=4, value=self.fx.media_zoom,
                      decimals=2, on_begin=app.begin_edit,
                      on_change=lambda v: self._scene_live("media_zoom", v),
                      on_end=app.end_edit).pack(fill="x", pady=2)

        # 预览设置
        preview = Section(body, "预览设置", expanded=True)
        preview.pack(fill="x", pady=2)
        EntryRow(preview.body, "演示曲名", app.preview_title,
                 on_commit=self.app.set_preview_title).pack(fill="x", pady=2)
        EntryRow(preview.body, "演示艺术家", app.preview_artist,
                 on_commit=self.app.set_preview_artist).pack(fill="x", pady=2)
        self.cover_label = label(preview.body,
                                 Path(app.preview_cover).name if app.preview_cover else "未选择（使用主题封面）",
                                 fg=theme.DIM, font=(theme.UI_FAMILY, 8), anchor="w")
        self.cover_label.pack(fill="x", pady=(2, 2))
        row = tk.Frame(preview.body, bg=theme.PANEL)
        row.pack(fill="x", pady=2)
        PillButton(row, "选择封面图…", self._choose_cover, kind="ghost", height=26,
                   font=(theme.UI_FAMILY, 8)).pack(side="left")
        PillButton(row, "清除", self._clear_cover, kind="ghost", height=26,
                   font=(theme.UI_FAMILY, 8)).pack(side="left", padx=(6, 0))
        LabeledSlider(preview.body, "演示 BPM", low=60, high=180, value=app.bpm,
                      formatter=lambda v: f"{v:.0f} BPM", on_begin=app.begin_edit,
                      on_change=lambda v: self.app.set_bpm(v), on_end=app.end_edit).pack(fill="x", pady=2)
        LabeledSlider(preview.body, "演示时长", low=4, high=30, value=app.duration,
                      formatter=lambda v: f"{v:.0f} s", on_begin=app.begin_edit,
                      on_change=lambda v: self.app.set_duration(v), on_end=app.end_edit).pack(fill="x", pady=2)
        ToggleRow(preview.body, "安全区参考线", app.safe_area,
                  on_change=app.set_safe_area).pack(fill="x", pady=2)
        tk.Frame(body, bg=theme.PANEL, height=20).pack(fill="x")

    # ------------------------------------------------------------------
    def _fx_slider(self, parent, attr, low=None, high=None):
        spec = self.engine.effect_ranges.get(attr)
        if spec is None:
            return None
        text, lo, hi = spec
        if low is not None:
            lo = low
        if high is not None:
            hi = high
        value = getattr(self.fx, attr)
        if value is None:
            value = self.fx.decay
        formatter = None
        if attr.endswith("_period") or attr in ("opener", "intro", "outro", "decay",
                                                "hold", "trail_time", "push_attack",
                                                "push_sustain", "typewriter"):
            formatter = lambda v: f"{v:.2f}s"
        elif attr == "push_threshold":
            formatter = lambda v: f"{v:.1f} dB"
        slider = LabeledSlider(parent, text, low=lo, high=hi, value=value,
                               formatter=formatter, on_begin=self.app.begin_edit,
                               on_change=lambda v, a=attr: self._scene_live(a, v),
                               on_end=self.app.end_edit)
        slider.pack(fill="x", pady=2)
        return slider

    def _scene_live(self, attr, value):
        self.app.set_scene(attr, value)

    def _scene_choice(self, attr, value):
        self.app.begin_edit()
        self.app.set_scene(attr, value)
        self.app.end_edit()
        if attr in ("background", "mode", "palette", "theme"):
            self.app.rebuild_inspector_scene()
        if attr in ("background", "mode"):
            self.app.refresh_layers()
        self.app.schedule_render()

    def _choose_background(self):
        path = filedialog.askopenfilename(parent=self.winfo_toplevel(),
                                          title="选择场景背景", filetypes=MEDIA_TYPES)
        if path:
            kind = "video" if Path(path).suffix.lower() in (
                ".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi") else "image"
            self.app.begin_edit()
            self.app.set_scene("background", kind)
            self.app.set_scene("image", str(Path(path)))
            self.app.end_edit()
            self.bg_label.configure(text=Path(path).name)
            self.app.rebuild_inspector_scene()
            self.app.schedule_render()

    def _clear_background(self):
        self.app.begin_edit()
        self.app.set_scene("background", "gradient")
        self.app.set_scene("image", "")
        self.app.end_edit()
        self.bg_label.configure(text="未选择素材")
        self.app.rebuild_inspector_scene()
        self.app.schedule_render()

    def _choose_cover(self):
        path = filedialog.askopenfilename(parent=self.winfo_toplevel(),
                                          title="选择演示封面", filetypes=IMAGE_TYPES)
        if path:
            self.app.set_preview_cover(path)
            self.cover_label.configure(text=Path(path).name)

    def _clear_cover(self):
        self.app.set_preview_cover("")
        self.cover_label.configure(text="未选择（使用主题封面）")


def _label_for(attr: str) -> str:
    return {
        "count": "数量", "thickness": "粗细", "smooth": "平滑", "glow": "辉光",
        "gain": "增益", "media_x": "横向焦点", "media_y": "纵向焦点",
        "media_zoom": "素材缩放",
    }.get(attr, attr)

