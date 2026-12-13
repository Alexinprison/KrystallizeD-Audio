"""编辑文档：模板的增删改、撤销、关键帧与存取。"""
from __future__ import annotations

import copy
import re
from dataclasses import replace
from pathlib import Path

from .compat import Engine

MAX_UNDO = 80
COLOR_RE = re.compile(r"#[a-fA-F0-9]{6}")


class DocumentError(RuntimeError):
    pass


class TemplateDocument:
    def __init__(self, engine: Engine, layout, *, name: str = "新模板",
                 path: Path | None = None, promoted: bool = False):
        self.engine = engine
        self.layout = layout
        self.name = name
        self.path = Path(path) if path else None
        self.promoted = promoted
        self.dirty = False
        self.revision = 0
        self.selection = ""
        self.undo_stack: list[tuple] = []
        self.redo_stack: list[tuple] = []

    # ------------------------------------------------------------------
    @classmethod
    def blank(cls, engine: Engine) -> "TemplateDocument":
        layout = engine.theme_preset("prism")
        background = engine.make(
            "background", "gradient", color="#0B1020", color2="#241B3A",
            locked=True, name="背景", glow=0., thickness=1.)
        layout.composition = [background]
        layout.fx.background = "gradient"
        return cls(engine, layout, name="新模板")

    @classmethod
    def starter(cls, engine: Engine, key: str) -> "TemplateDocument":
        if key == "blank":
            return cls.blank(engine)
        if key == "mix":
            layout = engine.theme_preset("prism")
            layout.composition = engine.first_mix()
            return cls(engine, layout, name="星轨合奏")
        if key not in engine.themes:
            raise DocumentError(f"未知模板：{key}")
        layout = engine.theme_preset(key)
        layout.composition = engine.separate(layout)
        return cls(engine, layout, name=engine.themes[key])

    @classmethod
    def open(cls, engine: Engine, path: str | Path) -> "TemplateDocument":
        path = Path(path)
        try:
            layout = engine.load_layout(path)
        except (OSError, ValueError) as exc:
            raise DocumentError(str(exc)) from exc
        promoted = False
        if layout.composition is None:
            layout.composition = engine.separate(layout)
            promoted = True
        layout.fx.safe_area_debug = False
        return cls(engine, layout, name=path.stem, path=path, promoted=promoted)

    @classmethod
    def from_layout(cls, engine: Engine, layout, name: str = "导入模板") -> "TemplateDocument":
        if layout.composition is None:
            layout.composition = engine.separate(layout)
        return cls(engine, layout, name=name)

    # ------------------------------------------------------------------
    @property
    def composition(self) -> list:
        if self.layout.composition is None:
            self.layout.composition = []
        return self.layout.composition

    @property
    def native_count(self) -> int:
        return sum(1 for e in self.composition if e.native)

    def element(self, uid: str | None = None):
        uid = uid if uid is not None else self.selection
        return next((e for e in self.composition if e.uid == uid), None)

    def index_of(self, uid: str) -> int:
        for i, item in enumerate(self.composition):
            if item.uid == uid:
                return i
        return -1

    # ------------------------------------------------------------------
    def push_undo(self) -> None:
        self.undo_stack.append((copy.deepcopy(self.layout), self.selection))
        del self.undo_stack[:-MAX_UNDO]
        self.redo_stack.clear()

    def _restore(self, state: tuple) -> None:
        layout, selection = state
        self.layout = copy.deepcopy(layout)
        self.selection = selection if self.element(selection) else ""
        self.dirty = True
        self.revision += 1

    def undo(self) -> bool:
        if not self.undo_stack:
            return False
        self.redo_stack.append((copy.deepcopy(self.layout), self.selection))
        self._restore(self.undo_stack.pop())
        return True

    def redo(self) -> bool:
        if not self.redo_stack:
            return False
        self.undo_stack.append((copy.deepcopy(self.layout), self.selection))
        self._restore(self.redo_stack.pop())
        return True

    def can_undo(self) -> bool:
        return bool(self.undo_stack)

    def can_redo(self) -> bool:
        return bool(self.redo_stack)

    def touch(self) -> None:
        self.dirty = True
        self.revision += 1

    # ------------------------------------------------------------------
    def add(self, kind: str, preset: int | None = None) -> object:
        if len(self.composition) >= self.engine.max_layers:
            raise DocumentError(f"图层数量已达上限 {self.engine.max_layers}。")
        self.push_undo()
        if preset is None:
            element = self.engine.make(kind)
        else:
            element = self.engine.recipes(kind)[preset]
        if kind == "background":
            self.composition.insert(0, element)
        else:
            self.composition.append(element)
        self.selection = element.uid
        self.touch()
        return element

    def remove(self, uid: str) -> bool:
        index = self.index_of(uid)
        if index < 0:
            return False
        self.push_undo()
        del self.composition[index]
        if self.selection == uid:
            self.selection = self.composition[min(index, len(self.composition) - 1)].uid \
                if self.composition else ""
        self.touch()
        return True

    def duplicate(self, uid: str) -> str:
        element = self.element(uid)
        if element is None:
            return ""
        self.push_undo()
        clone = copy.deepcopy(element)
        clone.uid = self.engine.composition_mod.new_id()
        clone.name = f"{element.name} 副本"
        clone.x = min(1.0, clone.x + .03)
        clone.y = min(1.0, clone.y + .03)
        index = self.index_of(uid)
        self.composition.insert(index + 1, clone)
        self.selection = clone.uid
        self.touch()
        return clone.uid

    def move(self, uid: str, delta: int) -> bool:
        index = self.index_of(uid)
        target = max(0, min(len(self.composition) - 1, index + delta))
        if index < 0 or target == index:
            return False
        self.push_undo()
        item = self.composition.pop(index)
        self.composition.insert(target, item)
        self.touch()
        return True

    def move_to(self, uid: str, target: int) -> bool:
        index = self.index_of(uid)
        target = max(0, min(len(self.composition) - 1, int(target)))
        if index < 0 or target == index:
            return False
        self.push_undo()
        item = self.composition.pop(index)
        self.composition.insert(target, item)
        self.touch()
        return True

    def strip_native(self) -> int:
        count = sum(1 for item in self.composition if item.native)
        if not count:
            return 0
        self.push_undo()
        for item in self.composition:
            if item.native:
                item.native = ""
        self.touch()
        return count

    # ------------------------------------------------------------------
    def set_element(self, uid: str, attr: str, value, *, clamp: bool = True) -> None:
        item = self.element(uid)
        if item is None:
            return
        if clamp and attr in self.engine.element_ranges:
            low, high = self.engine.element_ranges[attr]
            if attr == "count":
                value = int(round(float(value)))
            elif attr in ("visible", "locked"):
                value = bool(value)
            elif attr not in ("color", "color2", "name", "text", "style", "blend", "font",
                              "align", "driver", "target", "image", "media_fit", "native"):
                try:
                    value = min(high, max(low, float(value)))
                except (TypeError, ValueError):
                    return
        if attr in ("color", "color2"):
            value = str(value).upper()
            if not COLOR_RE.fullmatch(value):
                return
        if attr == "name":
            value = str(value)[:128]
        if attr == "text":
            value = str(value)[:2048]
        if attr == "image":
            value = str(value)[:4096]
        setattr(item, attr, value)
        self.touch()

    def set_scene(self, attr: str, value) -> None:
        fx = self.layout.fx
        if attr == "response":
            self.layout.response = max(0.0, min(2.0, float(value)))
        elif attr == "palette":
            if value in self.engine.palettes:
                self.layout.palette = value
        elif attr == "mode":
            if value in self.engine.modes:
                self.layout.switch_mode(value)
        elif attr == "theme":
            if value in self.engine.themes:
                fx.theme = value
        elif attr == "background":
            if value in self.engine.backgrounds:
                fx.background = value
                # 让原生背景层跟随场景背景设置，与 CLI 的 _background 行为一致。
                self.layout.sync_backdrop()
        elif attr == "intensity":
            if value in self.engine.levels:
                fx.intensity = value
        elif attr == "beat_source":
            if value in self.engine.beat_sources:
                fx.beat_source = value
        elif attr == "sync_division":
            if value in (*self.engine.divisions, "bar"):
                fx.sync_division = value
        elif attr == "audio_source":
            if value in self.engine.audio_sources:
                fx.audio_source = value
        elif attr == "align":
            if value in self.engine.effects_mod.ALIGNS:
                fx.align = value
        elif attr == "font":
            if value in self.engine.effects_mod.FONTS:
                fx.font = value
        elif attr == "edge_style":
            if value in self.engine.effects_mod.EDGE_STYLES:
                fx.edge_style = value
        elif attr in self.engine.effect_ranges:
            label, low, high = self.engine.effect_ranges[attr]
            try:
                number = min(high, max(low, float(value)))
            except (TypeError, ValueError):
                return
            setattr(fx, attr, number)
        elif attr in ("media_fit", "media_x", "media_y", "media_zoom", "image"):
            setattr(fx, attr, value)
            if fx.background in ("image", "video"):
                self.layout.sync_backdrop()
        else:
            return
        self.touch()

    # ------------------------------------------------------------------
    def add_keyframe(self, uid: str, at: float) -> bool:
        item = self.element(uid)
        if item is None:
            return False
        self.push_undo()
        pose = item.pose(float(at)) if item.keys else item
        item.record(max(0.0, min(1.0, float(at))), pose)
        self.touch()
        return True

    def keyframe_at(self, uid: str, at: float, tolerance: float = 1e-3):
        item = self.element(uid)
        if item is None:
            return None
        return next((k for k in item.keys if abs(k.at - at) < tolerance), None)

    def remove_keyframe(self, uid: str, index: int) -> bool:
        item = self.element(uid)
        if item is None or not 0 <= index < len(item.keys):
            return False
        self.push_undo()
        del item.keys[index]
        self.touch()
        return True

    def clear_keyframes(self, uid: str) -> bool:
        item = self.element(uid)
        if item is None or not item.keys:
            return False
        self.push_undo()
        item.keys.clear()
        self.touch()
        return True

    # ------------------------------------------------------------------
    def rename(self, name: str, *, push: bool = True) -> None:
        name = (name or "").strip()[:80] or "未命名模板"
        if name == self.name:
            return
        if push:
            self.push_undo()
        self.name = name
        self.touch()

    def save(self, path: str | Path | None = None, name: str | None = None) -> Path:
        target = Path(path) if path else self.path
        if target is None:
            raise DocumentError("尚未指定保存位置。")
        try:
            self.engine.save_layout(self.layout, target)
        except (OSError, ValueError) as exc:
            raise DocumentError(str(exc)) from exc
        self.path = target
        if name is not None:
            self.name = name.strip()[:80] or target.stem
        elif self.name == "新模板":
            self.name = target.stem
        self.dirty = False
        return target

    # ------------------------------------------------------------------
    def outline(self) -> list[dict]:
        result = []
        for i, item in enumerate(reversed(self.composition)):
            result.append({
                "uid": item.uid,
                "index": len(self.composition) - 1 - i,
                "kind": item.kind,
                "style": item.style,
                "name": item.name,
                "visible": item.visible,
                "locked": item.locked,
                "native": bool(item.native),
                "keys": len(item.keys),
            })
        return result

    def summary(self) -> dict:
        return {
            "name": self.name,
            "path": str(self.path) if self.path else "",
            "layers": len(self.composition),
            "native": self.native_count,
            "dirty": self.dirty,
            "promoted": self.promoted,
        }

    def apply_preset(self, uid: str, kind: str, preset: int, *, keep_transform: bool = False) -> bool:
        item = self.element(uid)
        if item is None or kind != item.kind:
            return False
        source = self.engine.recipes(kind)[preset]
        if keep_transform:
            source = replace(source, uid=item.uid, name=item.name, x=item.x, y=item.y,
                             width=item.width, height=item.height, scale=item.scale,
                             angle=item.angle, opacity=item.opacity, visible=item.visible,
                             locked=item.locked, keys=item.keys)
        else:
            source = replace(source, uid=item.uid, name=item.name, visible=item.visible,
                             locked=item.locked)
        self.push_undo()
        index = self.index_of(uid)
        self.composition[index] = source
        self.selection = source.uid
        self.touch()
        return True

    def replace_element_style(self, uid: str, style: str) -> bool:
        item = self.element(uid)
        if item is None or style not in self.engine.styles.get(item.kind, {}):
            return False
        self.push_undo()
        item.style = style
        self.touch()
        return True
