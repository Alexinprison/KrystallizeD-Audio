"""Build the paired audio preset showcase with the editor renderer."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from krystallized.demo import load_demo
from krystallized.medley import Medley
from krystallized.media import export_video
from krystallized.rhythm import timed_analysis
from krystallized.project import PROFILES


def export(output, profile="final", workers=1):
    size, fps = PROFILES[profile]
    with TemporaryDirectory() as folder:
        song, _, drums, beats = load_demo(Path(folder))
        analysis = timed_analysis(song.analysis, beats, drums)
        renders = tuple(Medley(analysis, song.track, size).frame for _ in range(workers))
        last = -1

        def progress(fraction):
            nonlocal last
            percent = int(fraction*100)
            if percent != last:
                print(f"\rShowreel  {percent:3d}%", end="\n" if percent == 100 else "", flush=True)
                last = percent

        export_video(song.path, output, song.ffmpeg, analysis.duration, fps, size, renders[0],
                     progress, audio_mode="aac", extra_renderers=renders[1:])


def main():
    parser = argparse.ArgumentParser(description="用内置音乐和鼓轨生成三场景演示片")
    parser.add_argument("output", nargs="?", type=Path, default=Path("build/Showreel.mp4"))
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
