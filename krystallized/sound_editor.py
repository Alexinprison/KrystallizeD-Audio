"""Automatic analysis, imported drum monitor and non-destructive timing controls."""
from __future__ import annotations

from dataclasses import asdict,replace
import json
import os
from pathlib import Path
import shutil
import tempfile

from PySide6.QtCore import Qt,QPoint
from PySide6.QtWidgets import QFileDialog,QMenu,QMessageBox

from .analysis import analyze_stem
from .drums import prepare_stem
from .camera_curve import events, level_curve
from .media import AUDIO_EXTENSIONS,find_ffmpeg
from .project import Project
from .rhythm import BeatSettings, legacy_triggers, settings_from, timed_analysis
from .scene_keys import record, sample_scene
from .tempo_dialog import TempoDialog


class SoundCommands:
    def audio_reset(self):
        self.beats=BeatSettings()
        self._timeline_key=None
        self.drum_path=self.drum_analysis=self.drum_source=None
        self.drum_name=""
        self.monitor_drums=False
        self.audio_cache=tempfile.TemporaryDirectory(prefix="kd-audio-",ignore_cleanup_errors=True)
        if self.song is None:
            from .demo import DRUMS, load_demo
            self.song, self.drum_path, self.drum_analysis, self.beats = load_demo(Path(self.audio_cache.name))
            self.drum_source, self.drum_name = DRUMS, DRUMS.name
        self.raw_analysis=self.song.analysis
        if self.drum_analysis is not None:
            self.song.analysis=timed_analysis(self.raw_analysis,self.beats,self.drum_analysis)

    def load_audio(self,path):
        if self.busy:
            return
        self.pause()
        def ready(song):
            self.audio_cache.cleanup()
            self.song=song
            self.audio_reset()
            self.position,self.cued=min(6.05,self.duration*.5),True
            if self.editing:
                self._workspace.past.clear()
                self._workspace.future.clear()
            self.past.clear()
            self.future.clear()
            self.seconds=""
            self.timeline.load(song.analysis,reset=True)
            self.setWindowTitle(f"{path.name}   /   KrystallizeD Audio")
            self.sync()
            if not song.ffmpeg:
                self.notify("未找到 FFmpeg，仅可静音预览 WAV 音频。")
        self.task("音频预分析", lambda cb: Project.open(path, progress=cb, cancel=self.stop), ready)

    def sync_response_timeline(self):
        audio = self.song.analysis
        fx = sample_scene(self.scene, self.position / self.duration).fx
        mode = fx.beat_source
        key = (id(audio), mode, fx.sync_division, fx.audio_source, fx.midi_events, fx.midi_notes,
               fx.midi_offset, fx.push_smoothing, fx.push_threshold, tuple(map(tuple, fx.push_curve)))
        if key != self._timeline_key:
            self.timeline.set_events(mode, events(audio, fx)[0])
            self.timeline.set_envelope(level_curve(audio, fx) if mode == "audio" else None, audio.fps)
            self._timeline_key = key

    def edit_marker(self, seconds, add):
        if self.busy or self.timeline.mode != "auto":
            return
        self.pause()
        at = round(seconds - self.beats.offset/1000, 7)
        added = set(self.beats.onset_add)
        removed = set(self.beats.onset_remove)
        if add:
            if at in added:
                return
            if at in removed:
                removed.remove(at)
            else:
                added.add(at)
        elif at in added:
            added.remove(at)
        else:
            removed.add(at)
        self.remember()
        self.set_beats(replace(self.beats, onset_add=sorted(added), onset_remove=sorted(removed)))

    def reset_markers(self):
        if not self.busy and (self.beats.onset_add or self.beats.onset_remove):
            self.remember()
            self.set_beats(replace(self.beats, onset_add=[], onset_remove=[]))

    def edit_trigger(self):
        if self.busy:
            return
        from .trigger_editor import TriggerEditor
        self.pause()
        dialog = TriggerEditor(self, self.scene.fx, self.song.analysis, self.beats, self.position)
        if dialog.exec():
            try:
                self.apply_triggers(dialog.values, dialog.settings)
            except ValueError as exc:
                QMessageBox.warning(self, "MIDI 触发编辑器", str(exc))
        dialog.deleteLater()

    def apply_triggers(self, values, settings):
        fx = replace(self.scene.fx, **values)
        fx.validate()
        settings.validate()
        self.remember()
        self.scene.fx = fx
        if "beat_source" in fx.scene_keys:
            record(self.scene, "beat_source", "trigger", self.position, self.duration)
        else:
            fx.beat_source = "trigger"
        if settings != self.beats:
            self.set_beats(settings)
        self.sync()

    def tempo_label(self):
        if not hasattr(self,"bpm"):
            return
        self.bpm.show_tempo(self.song.analysis, self.position)
        title="鼓轨" if self.drum_path is None else "试听鼓轨" if self.monitor_drums else "鼓轨 ✓"
        self.drums_button.setText(title+"  ▾")

    def set_beats(self,settings):
        self.beats=settings.validate()
        self.song.analysis=timed_analysis(self.raw_analysis,settings,self.drum_analysis)
        self.timeline.load(self.song.analysis)
        self.position=min(self.position,self.duration)
        self._render_key=None
        self.tempo_label()
        self.redraw()

    def edit_tempo(self):
        if self.busy:
            return
        self.pause()
        dialog=TempoDialog(self)
        if dialog.exec():
            settings,action=dialog.settings,dialog.action
            try:
                settings.validate()
                if action=="import":
                    self.import_drum_file(settings)
                elif self.drum_path and settings.drum_offset!=self.beats.drum_offset:
                    self.process_drums(self.drum_source,settings,reuse=True,after=action)
                else:
                    self.set_beats(settings)
                    self.after_tempo(action)
            except ValueError as exc:
                QMessageBox.warning(self,"节拍设置",str(exc))
        dialog.deleteLater()

    def after_tempo(self,action):
        if action=="export":
            self.export_drums()
        elif action in ("listen","original"):
            self.listen_to(action=="listen")
        elif self.beats.mode=="manual":
            self.notify(f"手动节拍已应用 · {len(self.beats.segments)} 段")

    def listen_to(self,drums):
        self.pause()
        self.monitor_drums=bool(drums and self.drum_path)
        self.tempo_label()
        self.toggle()

    def process_drums(self, source, settings=None, reuse=False, after="apply"):
        if self.busy:
            return
        source = Path(source)
        if settings is None:
            offset = 0. if self.drum_path is not None else self.beats.drum_offset
            settings = replace(self.beats, drum_offset=offset)
        settings.validate()
        folder = Path(tempfile.mkdtemp(dir=self.audio_cache.name))
        song = self.song
        name = self.drum_name if reuse else source.name
        target = folder/"aligned.wav"

        def work(progress):
            try:
                ffmpeg = song.ffmpeg or find_ffmpeg()
                prepare_stem(source, target, ffmpeg, self.raw_analysis.duration, settings.drum_offset,
                             lambda p: progress(.82*p), self.stop)
                return analyze_stem(target, ffmpeg, progress=lambda p: progress(.82+.18*p), cancel=self.stop)
            except Exception:
                shutil.rmtree(folder, ignore_errors=True)
                raise

        def done(stem):
            self.drum_source, self.drum_path, self.drum_analysis = source, target, stem
            self.drum_name = name
            self.prune_drum_cache()
            self.monitor_drums = False
            self.set_beats(settings)
            self.sync_layers()
            if after != "apply":
                self.after_tempo(after)
            else:
                self.notify(f"{name} · 鼓轨已对齐。音频模式优先使用鼓轨，视频仍使用原曲。")
        self.task("对齐鼓轨", work, done)

    def import_drum_file(self,settings=None):
        patterns=" ".join("*"+ext for ext in AUDIO_EXTENSIONS)
        name,_=QFileDialog.getOpenFileName(self,"导入已有鼓轨","",f"音频 ({patterns})")
        if name:
            self.process_drums(Path(name),settings)

    def export_drums(self):
        from .studio import save_as
        if not self.drum_path:
            return
        path=save_as(self,"导出对齐后的鼓轨",self.song.path.stem+" - Drums",".wav","鼓组音轨 (*.wav)")
        if not path:
            return
        if path.exists() and any(path.samefile(p) for p in (self.song.path,self.drum_source) if p and p.exists()):
            QMessageBox.warning(self,"无法导出","请不要覆盖原曲或导入的鼓轨。")
            return
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as out:
                temp=Path(out.name)
            try:
                shutil.copyfile(self.drum_path,temp)
                os.replace(temp,path)
            finally:
                temp.unlink(missing_ok=True)
            self.notify("已导出鼓轨  "+str(path))
        except OSError as exc:
            QMessageBox.warning(self,"鼓轨导出失败",str(exc))

    def _tempo_file(self,save):
        from .studio import save_as
        try:
            if save:
                path=save_as(self,"保存节拍图",self.song.path.stem+" - Tempo",".json","节拍图 (*.json)")
                if path:
                    with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,delete=False) as out:
                        temp=Path(out.name)
                    try:
                        temp.write_text(json.dumps(asdict(self.beats),indent=2,allow_nan=False),encoding="utf-8")
                        os.replace(temp,path)
                    finally:
                        temp.unlink(missing_ok=True)
            else:
                name,_=QFileDialog.getOpenFileName(self,"加载节拍图","","节拍图 (*.json)")
                if name:
                    data=settings_from(json.loads(Path(name).read_text(encoding="utf-8-sig")))
                    if data.hits:
                        notes = legacy_triggers(data)
                        self.apply_triggers(dict(midi_events=notes, midi_name=Path(name).name,
                                                 midi_notes=tuple(dict.fromkeys(n[0] for n in notes)),
                                                 midi_offset=0.), self.beats)
                        data = replace(data, hits=[], drums=False, drum_offset=self.beats.drum_offset)
                    if self.drum_path and data.drum_offset!=self.beats.drum_offset:
                        self.process_drums(self.drum_source,data,reuse=True)
                    else:
                        self.set_beats(replace(data,drums=data.drums and self.drum_path is not None))
                    if data.drums and self.drum_path is None:
                        self.notify("已恢复速度设置。请另外导入对应的鼓轨。")
        except (ValueError,OSError,TypeError,KeyError) as exc:
            QMessageBox.warning(self,"节拍图读取或写入失败",str(exc))

    def edit_camera(self, *, audio_only=False):
        if self.busy:
            return
        from .camera_dialog import CameraDialog
        self.pause()
        current = sample_scene(self.scene, self.position/self.duration).fx
        if audio_only:
            current = replace(current, beat_source="audio")
        dialog = CameraDialog(self, current, self.song.analysis, self.position)
        initial_push = dialog.values["push"]
        keyed = "push" in current.scene_keys
        if keyed:
            dialog.amount.setToolTip("修改后会更新主时间轴当前位置的「镜头推近」关键帧。")
        if dialog.exec():
            changes = dialog.values
            # A dialog can round the interpolated value. Opening it to adjust a
            # different setting must not add a key or quantise an existing one.
            push = changes.pop("push") if keyed else None
            edit_push = keyed and push != initial_push
            fx = replace(self.scene.fx, **changes)
            if fx != self.scene.fx or edit_push:
                self.remember()
                self.scene.fx = fx
                if edit_push:
                    record(self.scene, "push", push, self.position, self.duration)
                self.sync()
        dialog.deleteLater()

    def drum_menu(self):
        if self.busy:
            return
        menu=QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        def add(text,fn):
            menu.addAction(text,lambda checked=False:fn())
        add("节拍与分段变速…",self.edit_tempo)
        add("保存节拍图…",lambda:self._tempo_file(True))
        add("加载节拍图…",lambda:self._tempo_file(False))
        menu.addSeparator()
        add("恢复自动起音标记", self.reset_markers)
        add("编辑当前节拍响应…", self.edit_camera)
        add("MIDI 触发编辑器…", self.edit_trigger)
        add("导入已有鼓轨…", self.import_drum_file)
        if self.drum_path:
            menu.addSeparator()
            menu.addAction(self.drum_name[:36]).setEnabled(False)
            add("频谱跟随原曲" if self.beats.drums else "频谱跟随鼓轨",
                lambda:self.set_beats(replace(self.beats,drums=not self.beats.drums)))
            add("单独试听鼓轨",lambda:self.listen_to(True))
            add("切回原曲试听",lambda:self.listen_to(False))
            add("导出鼓轨 WAV…",self.export_drums)
            add("移除鼓轨",self.forget_drums)
        size=menu.sizeHint()
        menu.popup(self.drums_button.mapToGlobal(self.drums_button.rect().topRight())-
                   QPoint(size.width(),size.height()+4))

    def prune_drum_cache(self):
        # Repeated offset changes should not consume a WAV per edit.
        keep={path for path in (self.drum_path,self.drum_source) if path}
        for file in Path(self.audio_cache.name).glob("*/*.wav"):
            if file not in keep:
                try:
                    file.unlink(missing_ok=True)
                    file.parent.rmdir()
                except OSError:
                    pass  # The player may still be closing a Windows file handle.

    def forget_drums(self):
        self.pause()
        self.drum_path=self.drum_source=self.drum_analysis=None
        self.prune_drum_cache()
        self.monitor_drums=False
        self.drum_name=""
        self.set_beats(replace(self.beats,drums=False,drum_offset=0.,hits=[]))

    def render_export(self,song,output,scene,profile,limit,audio,cb,medley):
        # The isolated track is never passed to the multiplexer as a source.
        song.export(output,scene,profile,limit,audio,cb,self.stop,medley=medley)
