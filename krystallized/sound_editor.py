"""Import decisions, independent drum monitor and non-destructive timing controls."""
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
from .drums import DRUM_MODEL_ENV, separate, prepare_stem
from .media import AUDIO_EXTENSIONS,find_ffmpeg
from .preflight import Preflight,open_lazy
from .project import Project
from .rhythm import BeatSettings,settings_from,timed_analysis
from .scene_keys import record, sample_scene
from .tempo_dialog import TempoDialog


class SoundCommands:
    def audio_reset(self):
        self.beats=BeatSettings()
        self.lazy=False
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

    def load_audio(self,path,mode=None):
        if self.busy:
            return
        self.pause()
        if mode is None:
            dialog=Preflight(self,path)
            accepted=dialog.exec()
            mode=dialog.mode
            dialog.deleteLater()
            if not accepted:
                return
        def ready(song):
            self.audio_cache.cleanup()
            self.song=song
            self.audio_reset()
            self.lazy=mode=="direct"
            self.position,self.cued=min(6.05,self.duration*.5),True
            if self.editing:
                self._workspace.past.clear()
                self._workspace.future.clear()
            self.past.clear()
            self.future.clear()
            self.seconds=""
            self.timeline.load(song.analysis)
            self.setWindowTitle(f"{path.name}   /   KrystallizeD Audio")
            self.sync()
            if not song.ffmpeg:
                self.notify("未找到 FFmpeg，仅可静音预览 WAV 音频。")
            elif self.lazy:
                self.notify("直接打开 · 可先排版或手填 BPM。在「鼓轨」里点击「现在分析」即可预览音乐动效。")
            elif mode=="drums":
                self.process_drums()
        load=open_lazy if mode=="direct" else Project.open
        self.task("读取曲目信息" if mode=="direct" else "音频预分析",
                  lambda cb:load(path,progress=cb,cancel=self.stop),ready)

    def tempo_label(self):
        if not hasattr(self,"bpm"):
            return
        self.bpm.show_tempo(self.song.analysis, self.position)
        title="鼓轨" if self.drum_path is None else "试听鼓轨" if self.monitor_drums else "鼓轨 ✓" if self.beats.drums else "鼓轨"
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
            settings,action,method=dialog.settings,dialog.action,dialog.method
            try:
                settings.validate()
                if action=="import":
                    self.import_drum_file(settings)
                elif action=="separate" or (settings.drums and self.drum_path is None):
                    self.process_drums(settings=settings,method=method)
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
        elif self.lazy:
            self.notify("直接打开模式。点击「鼓轨 → 现在分析」启动自动识别。")

    def listen_to(self,drums):
        self.pause()
        self.monitor_drums=bool(drums and self.drum_path)
        self.tempo_label()
        self.toggle()

    @property
    def manual_hits(self):
        return self.beats.hits

    def edit_manual_drums(self):
        if self.busy:
            return
        from .manual_drums import DrumEditor
        self.pause()
        dialog=DrumEditor(self)
        if dialog.exec() and dialog.hits:
            settings=replace(self.beats,hits=list(dialog.hits),drums=True,
                             drum_offset=self.beats.drum_offset if self.manual_hits else 0.)
            self.process_drums(settings=settings,method="manual")
        dialog.deleteLater()

    def process_drums(self,source=None,settings=None,method="fast",reuse=False,after="apply"):
        if self.busy:
            return
        model_path = None
        if source is None and method == "studio" and not os.environ.get(DRUM_MODEL_ENV):
            model_path, _ = QFileDialog.getOpenFileName(
                self, "精细分离 · 请选择有权使用的本地鼓组模型", "", "HT-Demucs FT 鼓组模型 (*.onnx)")
            if not model_path:
                return
        if settings is None:
            offset=0. if self.drum_path is not None else self.beats.drum_offset
            settings=replace(self.beats,drums=True,drum_offset=offset)
        else:
            settings=replace(settings)
        if not reuse and method!="manual":
            settings.drums=True
            settings.hits=[]
        settings.validate()
        folder=Path(tempfile.mkdtemp(dir=self.audio_cache.name))
        song=self.song
        name=self.drum_name if reuse else Path(source).name if source else ("精细分离" if method=="studio" else "快速分离")
        if method=="manual":
            name=f"手绘鼓组 · {len(settings.hits)} 个鼓点"
        raw=self.raw_analysis
        def work(progress):
            try:
                return generate(progress)
            except Exception:
                shutil.rmtree(folder,ignore_errors=True)
                raise
        def generate(progress):
            ffmpeg=song.ffmpeg or find_ffmpeg()
            inp=source
            if inp is None:
                inp=folder/"drums.wav"
                if method=="manual":
                    from .manual_drums import write_drums
                    write_drums(settings.hits,raw.duration,inp,lambda p:progress(.72*p),self.stop)
                else:
                    separate(song.path,inp,ffmpeg,lambda p:progress(.72*p),self.stop,
                             method=method,model_path=model_path)
            # Keep the original isolated track for repeat adjustments, so a
            # negative offset followed by a positive one does not lose samples.
            target=folder/"aligned.wav"
            start=.72 if source is None else 0.
            prepare_stem(Path(inp),target,ffmpeg,raw.duration,settings.drum_offset,
                         lambda p:progress(start+(.82-start)*p),self.stop)
            stem=analyze_stem(target,ffmpeg,progress=lambda p:progress(.82+.18*p),cancel=self.stop)
            return Path(inp),target,stem
        def done(result):
            self.drum_source,self.drum_path,self.drum_analysis=result
            self.drum_name=name
            self.prune_drum_cache()
            self.monitor_drums=False
            self.set_beats(settings)
            if after!="apply":
                self.after_tempo(after)
            else:
                self.notify(f"{name} · 鼓轨已对齐。可在「鼓轨」中试听或导出 WAV，视频沿用原曲音轨。")
        self.task("对齐鼓轨" if source else "生成手绘鼓轨" if method=="manual" else name,work,done)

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

    def analyze_now(self):
        path=self.song.path
        def done(song):
            self.raw_analysis=song.analysis
            self.lazy=False
            self.set_beats(self.beats)
            self.notify("音频分析完成")
        self.task("音频分析",lambda cb:Project.open(path,progress=cb,cancel=self.stop),done)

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
                        self.process_drums(settings=data,method="manual")
                        return
                    if self.manual_hits:
                        self.forget_drums()
                    if self.drum_path and data.drum_offset!=self.beats.drum_offset:
                        self.process_drums(self.drum_source,data,reuse=True)
                    else:
                        self.set_beats(replace(data,drums=data.drums and self.drum_path is not None))
                    if data.drums and self.drum_path is None:
                        self.notify("已恢复速度设置。请另外导入对应的鼓轨。")
        except (ValueError,OSError,TypeError,KeyError) as exc:
            QMessageBox.warning(self,"节拍图读取或写入失败",str(exc))

    def edit_camera(self):
        if self.busy:
            return
        from .camera_dialog import CameraDialog
        self.pause()
        current = sample_scene(self.scene, self.position/self.duration).fx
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
        if self.lazy:
            add("现在分析",self.analyze_now)
        add("节拍与分段变速…",self.edit_tempo)
        add("保存节拍图…",lambda:self._tempo_file(True))
        add("加载节拍图…",lambda:self._tempo_file(False))
        menu.addSeparator()
        add("镜头推进曲线…", self.edit_camera)
        add("导入已有鼓轨…",self.import_drum_file)
        add("编辑手绘鼓组…" if self.manual_hits else "手绘鼓组…",self.edit_manual_drums)
        add("快速分离鼓组",self.process_drums)
        add("精细分离鼓组  ·  自备模型…",lambda:self.process_drums(method="studio"))
        if self.drum_path:
            menu.addSeparator()
            menu.addAction(self.drum_name[:36]).setEnabled(False)
            add("动画跟随原曲" if self.beats.drums else "动画跟随鼓组",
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
        progress=cb
        raw=None
        if self.lazy:
            raw=Project.open(song.path,progress=lambda x:cb(x*.13),cancel=self.stop).analysis
            song.analysis=timed_analysis(raw,self.beats,self.drum_analysis)
            progress=lambda x:cb(.13+.87*x)
        song.export(output,scene,profile,limit,audio,progress,self.stop,medley=medley)
        return raw
