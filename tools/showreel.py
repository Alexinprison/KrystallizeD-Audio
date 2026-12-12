"""Build the 16-second Supernova preset showcase with the editor renderer."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from krystallized.analysis import analyze_wav
from krystallized.artwork import theme_art
from krystallized.demo import write_showcase
from krystallized.medley import Medley
from krystallized.media import Track, export_video, find_ffmpeg
from krystallized.project import PROFILES


def export(output, profile="final", workers=1):
    size, fps = PROFILES[profile]
    ffmpeg = find_ffmpeg()
    with TemporaryDirectory() as folder:
        audio = Path(folder)/"Supernova.wav"
        write_showcase(audio)
        analysis = analyze_wav(audio)
        track = Track("Supernova", "KrystallizeD Audio", None)
        renders = tuple(Medley(analysis, track, size).frame for _ in range(workers))
        for key in ("prism", "voltage", "eclipse"):
            theme_art(key)
        last = -1

        def progress(fraction):
            nonlocal last
            percent = int(fraction*100)
            if percent != last:
                print(f"\rSupernova  {percent:3d}%", end="\n" if percent == 100 else "", flush=True)
                last = percent

        export_video(audio, output, ffmpeg, analysis.duration, fps, size, renders[0],
                     progress, audio_mode="aac", extra_renderers=renders[1:])


def main():
    parser = argparse.ArgumentParser(description="合成 16 秒 Supernova 三场景演示片")
    parser.add_argument("output", nargs="?", type=Path, default=Path("Supernova.mp4"))
    parser.add_argument("--profile", choices=PROFILES, default="final", help="正式 1080p60 或草稿 720p30")
    cores = os.cpu_count() or 1
    parser.add_argument("--workers", type=int, choices=(1, 2, 3),
                        default=3 if cores >= 10 else 2 if cores >= 5 else 1)
    parser.add_argument("--force", action="store_true", help="允许覆盖已有输出")
    args = parser.parse_args()
    output = args.output.expanduser()
    if output.exists() and not args.force:
        parser.error(f"文件已存在，请更换文件名或指定 --force。{output}")
    if output.suffix.lower() != ".mp4":
        parser.error("请指定 .mp4 文件名。")
    export(output, args.profile, args.workers)


if __name__ == "__main__":
    main()
