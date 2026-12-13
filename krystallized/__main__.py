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
from .beat_grid import DIVISIONS
from .effects import ALIGNS, BACKGROUNDS, EDGE_STYLES, FONTS, LEVELS, SCENE_RANGES
from .demo import write_demo
from .rhythm import AUDIO_SOURCES, BEAT_SOURCES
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
        timing = p.add_argument_group("节拍判定和速度")
        timing.add_argument("--beat-source", choices=BEAT_SOURCES,
                            help="自动起音（默认）、同步、音频或 MIDI 触发")
        timing.add_argument("--bpm", type=float, help="手动指定速度 30–320 BPM。按拍响应请同时选 --beat-source sync")
        timing.add_argument("--first-beat", type=float, default=0., help="手动第一拍时间，单位秒")
        timing.add_argument("--tempo-map", type=Path, help="加载从编辑器保存的分段节拍图")
        timing.add_argument("--beat-offset", type=float, help="全局节拍偏移毫秒，正值延后")
        timing.add_argument("--beats-per-bar", type=int, help="拍号分子，2–12，默认 4")
        timing.add_argument("--beat-unit", type=int, choices=(2, 4, 8, 16), help="拍号分母，默认 4")
        timing.add_argument("--sync-division", choices=(*DIVISIONS, "bar"),
                            help="同步音符时值，默认 1/4。bar 表示每小节一次")
        timing.add_argument("--audio-source", choices=AUDIO_SOURCES, help="音频模式优先鼓轨（默认）或使用原曲")
        timing.add_argument("--drum-track", type=Path, help="导入独立鼓组音频，缺省时使用原曲")
        timing.add_argument("--drum-offset", type=float, help="鼓组音频独立偏移毫秒")
        timing.add_argument("--midi", "--camera-midi", type=Path, help="导入含音符力度的 MIDI，默认启用触发模式")
        timing.add_argument("--midi-follow", action="store_true", help="按歌曲速度和节拍图导入 MIDI，默认保留原文件时间")
        timing.add_argument("--midi-offset", type=float, metavar="MS", help="MIDI 偏移毫秒，正值延后")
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
        style.add_argument("--theme", choices=THEMES, help="、".join(THEMES.values()))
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
        controls.add_argument("--push-smoothing", type=float, help="音频模式电平曲线平滑时间，0–1 秒，0 即时")
        controls.add_argument("--push-attack", type=float, help="从触发到响应峰值的秒数 (0–2)")
        controls.add_argument("--push-sustain", type=float, help="响应峰值保持秒数 (0–3)")
        controls.add_argument("--push-decay", type=float, help="响应回落秒数 (0.02–5)，默认跟随节拍回弹")
        controls.add_argument("--push-threshold", type=float, metavar="DBFS",
                              help="音频模式电平阈值，单位 dBFS")
        for key, (label, lo, hi) in SCENE_RANGES.items():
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


def _timing(song, args):
    from .drums import prepare_stem
    from .rhythm import BeatSettings, Segment, settings_from, timed_analysis
    from .analysis import analyze_stem

    if args.tempo_map:
        if args.bpm is not None:
            raise ValueError("手动 BPM 与节拍图请选择其一。")
        try:
            settings = settings_from(json.loads(args.tempo_map.read_text(encoding="utf-8-sig")))
        except (TypeError, KeyError, ValueError) as exc:
            raise ValueError("请使用从编辑器保存的节拍图。") from exc
    elif args.bpm is not None:
        settings = BeatSettings(mode="manual", segments=[Segment(args.first_beat, args.bpm)])
    else:
        settings = BeatSettings()
    if args.beat_offset is not None:
        settings.offset = args.beat_offset
    if args.beats_per_bar is not None:
        settings.beats_per_bar = args.beats_per_bar
    if args.beat_unit is not None:
        settings.beat_unit = args.beat_unit
    if args.drum_offset is not None:
        settings.drum_offset = args.drum_offset
    settings.validate()
    stem = None
    if args.drum_track:
        if not song.ffmpeg:
            raise ValueError("处理鼓轨需要 FFmpeg。")
        with tempfile.TemporaryDirectory(prefix="kd-drum-") as folder:
            aligned = Path(folder) / "aligned.wav"
            prepare_stem(args.drum_track, aligned, song.ffmpeg, song.analysis.duration, settings.drum_offset)
            stem = analyze_stem(aligned, song.ffmpeg, progress=_report("分析鼓轨"))
    song.analysis = timed_analysis(song.analysis, settings, stem)
    return settings


def _triggers(song, args, settings, fx):
    """Map MIDI ticks after the song's tempo grid and offsets are final."""
    if args.midi:
        from .midi import read_events
        fx.midi_events = read_events(args.midi, song.analysis, settings, follow=args.midi_follow)
        fx.midi_name = args.midi.name
    elif settings.hits:
        from .rhythm import legacy_triggers
        fx.midi_events = legacy_triggers(settings)
        fx.midi_name = args.tempo_map.name
    else:
        return
    fx.midi_notes = ()
    if args.beat_source is None:
        fx.beat_source = "trigger"
    fx.validate()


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
        if args.midi_follow and not args.midi:
            raise ValueError("--midi-follow 需要 --midi 指定 MIDI 文件。")
        if args.command == "preview":
            if output.suffix.lower() != ".png" or not math.isfinite(args.at) or args.at < 0:
                raise ValueError("预览需指定 .png 路径和非负时间点。")
        elif output.suffix.lower() != ".mp4":
            raise ValueError("视频文件扩展名应为 .mp4。")
        for source in (args.input, args.cover, args.template, args.drum_track, args.tempo_map, args.midi):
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
                    "beat_source", "sync_division", "audio_source", "push_smoothing", "push_attack",
                    "push_sustain", "push_decay", *SCENE_RANGES):
            value = getattr(args, key)
            if value is not None:
                if key == "response":
                    if not 0 <= value <= 2:
                        raise ValueError("节拍响应应在 0 到 2 之间。")
                    layout.response = value
                else:
                    setattr(layout.fx, key, value)
                # An explicit command-line value overrides just this animation.
                layout.fx.scene_keys.pop(key, None)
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
        settings = _timing(song, args)
        if args.midi or args.tempo_map:
            _triggers(song, args, settings, layout.fx)
        song.track.title = args.title or song.track.title
        song.track.artist = args.artist or song.track.artist
        if args.cover:
            song.track.cover = load_cover(args.cover)
        size, fps = PROFILES[args.profile]
        if args.command == "preview":
            output.parent.mkdir(parents=True, exist_ok=True)
            if args.medley:
                from .medley import Medley
                view = Medley(song.analysis, song.track, size, duration, camera=layout.fx,
                              response=layout.response)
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
