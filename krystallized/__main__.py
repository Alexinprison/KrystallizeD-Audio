"""CLI entry point. No display or Tk installation is required for batch renders."""
from __future__ import annotations

import argparse
import math
import tempfile
import json
import sys
from pathlib import Path

from PIL import ImageFile

from .background import FITS, MEDIA, framing, protect_media, set_media
from .effects import ALIGNS, BACKGROUNDS, EDGE_STYLES, FONTS, LEVELS, RANGES
from .demo import write_demo
from .camera_curve import CAMERA_MODES
from .rhythm import BEAT_SOURCES
from .layout import MODES, PALETTES, THEMES, load_layout, theme_preset
from .project import AUDIO_MODES, PROFILES, Project, clip_duration, load_cover
from .render import Renderer


def _parser():
    parser = argparse.ArgumentParser(prog="krystallized", description="KrystallizeD Audio 音乐可视化")
    commands = parser.add_subparsers(dest="command")
    gui = commands.add_parser("gui", help="打开桌面编辑器（默认）")
    gui.add_argument("input", nargs="?", type=Path)
    demo = commands.add_parser("demo", help="生成原创的 8 秒双声道示例音频")
    demo.add_argument("output", nargs="?", type=Path, default=Path("Afterglow.wav"))
    video = commands.add_parser("export", help="导出 H.264 MP4")
    video.add_argument("--audio", choices=AUDIO_MODES, default="auto", help="音轨编码")
    preview = commands.add_parser("preview", help="保存指定时间的 PNG 画面")
    preview.add_argument("--at", type=float, default=0.0, help="时间点（秒）")
    for p in (video, preview):
        p.add_argument("input", type=Path)
        p.add_argument("output", type=Path)
        p.add_argument("--bpm",type=float,help="手动 BPM，范围 30 到 320")
        p.add_argument("--first-beat",type=float,default=0.,help="手动第一拍时间，单位秒")
        p.add_argument("--tempo-map",type=Path,help="加载从编辑器保存的分段节拍图")
        p.add_argument("--beat-offset",type=float,help="全局节拍偏移毫秒，正值延后")
        p.add_argument("--beats-per-bar", type=int, help="手动模式下每小节拍数，2–12，默认 4")
        p.add_argument("--beat-source", choices=BEAT_SOURCES, help="节拍判定，默认结合下拍与起音")
        group=p.add_mutually_exclusive_group()
        group.add_argument("--drum-track",type=Path,help="已有的独立鼓组音频")
        group.add_argument("--separate-drums",choices=("fast","studio"),help="快速分离 fast 或自备模型精细分离 studio")
        p.add_argument("--drum-model", type=Path, help="studio 使用的本地 ONNX 模型，也可设置 KRYSTALLIZED_DRUM_MODEL")
        p.add_argument("--drum-offset",type=float,help="鼓组音频独立偏移毫秒")
        p.add_argument("--profile", default="draft", choices=PROFILES, help="草稿 720p30 或正式 1080p60")
        p.add_argument("--seconds", type=float, help="仅处理开头 N 秒")
        p.add_argument("--template", type=Path, help="导入布局 JSON")
        p.add_argument("--mode", choices=MODES)
        p.add_argument("--palette", choices=PALETTES)
        p.add_argument("--title")
        p.add_argument("--artist")
        p.add_argument("--cover", type=Path)
        style = p.add_argument_group("排版与场景")
        style.add_argument("--medley", action="store_true",
                           help="使用内置三景自动混剪，保留曲目信息和封面，忽略单景布局设置")
        style.add_argument("--theme", choices=THEMES, help="棱镜、电弧、月蚀或经典")
        style.add_argument("--layout", choices=ALIGNS, help="标题和副标题对齐方式")
        style.add_argument("--font", choices=FONTS, help="现代无衬线或经典衬线标题")
        style.add_argument("--edge-style", choices=EDGE_STYLES, help="单层描边或阴影")
        style.add_argument("--safe-area-debug", action=argparse.BooleanOptionalAction, default=None,
                           help="在输出画面绘制安全区参考线")
        style.add_argument("--background", choices=BACKGROUNDS, help="渐变、封面、图片或视频")
        media = style.add_mutually_exclusive_group()
        media.add_argument("--background-image", type=Path, help="使用指定图片作为背景")
        media.add_argument("--background-video", type=Path, help="使用静音循环视频背景")
        style.add_argument("--background-fit", choices=FITS, help="铺满裁剪 fill 或完整显示 fit")
        style.add_argument("--background-focus", type=float, nargs=2, metavar=("X", "Y"),
                           help="横纵取景位置，0 到 1，默认 0.5 0.5")
        style.add_argument("--background-zoom", type=float, help="背景缩放 1 到 4 倍")
        style.add_argument("--intensity", choices=LEVELS, help="全部特效的强度档位")
        controls = p.add_argument_group("特效强度与时间", "强度范围见各项说明。时间参数默认以秒计。")
        controls.add_argument("--camera-mode", choices=CAMERA_MODES, help="电平曲线、下拍、起音或 MIDI")
        controls.add_argument("--push-smoothing", type=float, help="电平曲线平滑时间，0–1 秒，0 即时")
        controls.add_argument("--camera-midi", type=Path, help="导入 MIDI 文件并启用 MIDI 推进")
        controls.add_argument("--midi-offset", type=float, metavar="MS", help="MIDI 偏移毫秒，正值延后")
        controls.add_argument("--push-attack", type=float, help="从触发到镜头峰值的秒数 (0–2)")
        controls.add_argument("--push-sustain", type=float, help="镜头峰值保持秒数 (0–3)")
        controls.add_argument("--push-decay", type=float, help="镜头回落秒数 (0.02–5)，默认跟随节拍回弹")
        controls.add_argument("--push-threshold", type=float, metavar="DBFS",
                              help="镜头推进电平阈值，单位 dBFS")
        for key, (label, lo, hi) in RANGES.items():
            flag = "--" + key.replace("_", "-")
            controls.add_argument(flag, type=float, metavar="N", help=f"{label} ({lo:g}–{hi:g})")
    for p in (video, preview, demo):
        p.add_argument("--force", action="store_true", help="允许覆盖已有输出")
    return parser


def _report(stage):
    last = -1

    def progress(value):
        nonlocal last
        percent = int(value * 100)
        if percent != last:
            print(f"\r{stage}  {percent:3d}%", end="\n" if percent == 100 else "",
                  file=sys.stderr, flush=True)
            last = percent
    return progress


def _timing(song,args):
    from .drums import separate,prepare_stem
    from .rhythm import BeatSettings,Segment,settings_from,timed_analysis
    from .analysis import analyze_stem
    if args.tempo_map:
        if args.bpm is not None:
            raise ValueError("手动 BPM 与节拍图请选择其一。")
        try:
            settings=settings_from(json.loads(args.tempo_map.read_text(encoding="utf-8-sig")))
        except (TypeError,KeyError,ValueError) as exc:
            raise ValueError("请使用从鼓轨面板保存的节拍图。") from exc
    elif args.bpm is not None:
        settings=BeatSettings(mode="manual",segments=[Segment(args.first_beat,args.bpm)])
    else:
        settings=BeatSettings()
    if args.beat_offset is not None:
        settings.offset=args.beat_offset
    if args.beats_per_bar is not None:
        if settings.mode != "manual":
            raise ValueError("--beats-per-bar 需要 --bpm 或手动节拍图。")
        settings.beats_per_bar = args.beats_per_bar
    if args.drum_offset is not None:
        settings.drum_offset=args.drum_offset
    settings.validate()
    stem=None
    if args.separate_drums or args.drum_track or settings.hits:
        if not song.ffmpeg:
            raise ValueError("处理鼓轨需要 FFmpeg。")
        with tempfile.TemporaryDirectory(prefix="kd-drum-") as folder:
            source=args.drum_track
            if args.separate_drums or args.drum_track:
                settings.hits=[]
                settings.drums=True
            if settings.hits:
                from .manual_drums import write_drums
                source=Path(folder)/"generated.wav"
                write_drums(settings.hits,song.analysis.duration,source,_report("生成手绘鼓轨"),None)
            elif args.separate_drums:
                source=Path(folder)/"isolated.wav"
                separate(song.path,source,song.ffmpeg,_report("分离鼓组"),
                         method=args.separate_drums,model_path=args.drum_model)
            aligned=Path(folder)/"aligned.wav"
            prepare_stem(source,aligned,song.ffmpeg,song.analysis.duration,settings.drum_offset)
            stem=analyze_stem(aligned,song.ffmpeg,progress=_report("分析鼓轨"))
    if settings.drums and stem is None:
        raise ValueError("节拍图启用了鼓组，请指定 --drum-track 或 --separate-drums。")
    song.analysis=timed_analysis(song.analysis,settings,stem)


def _background(args, layout):
    source = args.background_image or args.background_video
    crop = args.background_fit or args.background_focus or args.background_zoom is not None
    if not (source or crop or args.background):
        return
    fx = layout.fx
    # A free composition draws its own layers and ignores the native scene plate.
    free = layout.composition is not None and not any(e.native == "background" for e in layout.composition)
    layer = None
    if free:
        layer = next((e for e in reversed(layout.composition) if e.kind == "background" and e.visible), None)
        if layer and not source and layer.style in MEDIA:
            set_media(fx, layer.style, layer.image, framing(layer))
    if source:
        kind = "video" if args.background_video else "image"
        if args.background and args.background != kind:
            raise ValueError(f"--background-{kind} 与 --background 的类型不一致。")
        fx.background, fx.image = kind, str(source)
    elif args.background:
        fx.background = args.background
    if crop and fx.background not in MEDIA:
        raise ValueError("请先指定需要裁剪的图片或视频背景。")
    if args.background_fit:
        fx.media_fit = args.background_fit
    if args.background_focus:
        fx.media_x, fx.media_y = args.background_focus
    if args.background_zoom is not None:
        fx.media_zoom = args.background_zoom
    fx.validate()
    layout.sync_backdrop()
    if free:
        from .catalog import make
        if layer is None:
            layer = make("background", "image")
            layout.composition.insert(0, layer)
        if fx.background in MEDIA:
            set_media(layer, fx.background, fx.image, framing(fx))
        else:
            layer.style = "album" if fx.background == "cover" else "gradient"
            layer.image = ""


def _run(args):
    if args.command in (None, "gui"):
        try:
            from .studio import launch
        except ImportError as exc:
            raise RuntimeError(f"编辑器需要 PySide6-Essentials。请检查 Python 安装。{exc}") from exc
        launch(getattr(args, "input", None))
        return
    output = args.output.expanduser()
    if output.exists() and not args.force:
        raise ValueError(f"文件已存在：{output}。请更换文件名或指定 --force。")
    if args.command == "demo":
        if output.suffix.lower() != ".wav":
            raise ValueError("示例音频请使用 .wav 文件名。")
        output.parent.mkdir(parents=True, exist_ok=True)
        write_demo(output)
    else:
        if args.separate_drums == "studio":
            from .drums import drum_model_path
            args.drum_model = drum_model_path(args.drum_model)
        elif args.drum_model is not None:
            raise ValueError("--drum-model 仅用于 --separate-drums studio。")
        if args.command == "preview":
            if output.suffix.lower() != ".png" or not math.isfinite(args.at) or args.at < 0:
                raise ValueError("预览需指定 .png 路径和非负时间点。")
        elif output.suffix.lower() != ".mp4":
            raise ValueError("视频文件扩展名应为 .mp4。")
        for source in (args.input,args.cover,args.template,args.drum_track,args.tempo_map,args.camera_midi):
            if source and output.exists() and source.exists() and output.samefile(source):
                raise ValueError("输出不能覆盖输入文件。")
        layout = load_layout(args.template) if args.template else None
        if layout is None or (args.theme and args.theme != layout.fx.theme):
            layout = theme_preset(args.theme or "prism", args.mode or "bars", args.layout)
        if args.mode:
            layout.switch_mode(args.mode)
        if args.palette:
            layout.palette = args.palette
        if args.layout:
            layout.set_align(args.layout)
        for key in ("intensity", "font", "edge_style", "safe_area_debug", "background", "push_threshold",
                    "camera_mode", "beat_source", "push_smoothing", "push_attack", "push_sustain", "push_decay", *RANGES):
            value = getattr(args, key)
            if value is not None:
                setattr(layout.fx, key, value)
                # An explicit command-line value overrides just this animation.
                layout.fx.scene_keys.pop(key, None)
        if args.camera_midi:
            if args.camera_mode not in (None, "trigger"):
                raise ValueError("--camera-midi 仅用于 MIDI 模式（--camera-mode trigger）。")
            from .midi import read_midi
            layout.fx.midi_notes = read_midi(args.camera_midi)
            layout.fx.midi_name = args.camera_midi.name
            layout.fx.camera_mode = "trigger"
        if args.midi_offset is not None:
            layout.fx.midi_offset = args.midi_offset / 1000
        _background(args, layout)
        layout.fx.validate()
        protect_media(layout, output)
        # Keyframe times use the whole song. Limiting analysis to a short
        # preview would squeeze the entire animation into that excerpt.
        animated = layout.fx.scene_keys or any(e.keys for e in layout.composition or ())
        song = Project.open(args.input, None if animated else args.seconds, _report("分析音频"))
        duration = clip_duration(args.seconds, song.analysis.duration)
        _timing(song,args)
        song.track.title = args.title or song.track.title
        song.track.artist = args.artist or song.track.artist
        if args.cover:
            song.track.cover = load_cover(args.cover)
        size, fps = PROFILES[args.profile]
        if args.command == "preview":
            output.parent.mkdir(parents=True, exist_ok=True)
            if args.medley:
                from .medley import Medley
                view = Medley(song.analysis, song.track, size, duration, camera=layout.fx)
            else:
                view = Renderer(song.analysis, song.track, layout, size, duration)
            try:
                view.frame(args.at).save(output)
            finally:
                view.close()
        else:
            print(f"{size[0]}×{size[1]} · {fps} fps · {duration:.3f} s", file=sys.stderr)
            song.export(output, layout, args.profile, seconds=duration, audio_mode=args.audio,
                        progress=_report("编码视频"), medley=args.medley)
    print(output.absolute())


def main() -> int:
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure") and not stream.isatty():
                stream.reconfigure(encoding="utf-8")
    # Let Pillow pack a full HD frame directly instead of joining ~96 small
    # chunks on every pipe write. Keep the application's setting local to main.
    previous_block = ImageFile.MAXBLOCK
    ImageFile.MAXBLOCK = max(previous_block, 1920 * 1080 * 3)
    try:
        _run(_parser().parse_args())
        return 0
    except KeyboardInterrupt:
        print("\n已取消。", file=sys.stderr)
        return 130
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"\n错误：{exc}", file=sys.stderr)
        return 1
    finally:
        ImageFile.MAXBLOCK = previous_block


if __name__ == "__main__":
    sys.exit(main())
