"""Strict desktop + FFmpeg verification. Any skipped test is an incomplete check."""
from __future__ import annotations

import argparse
import platform
import re
import subprocess
import sys
import tempfile
import time
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from krystallized.demo import RATE, write_demo
from krystallized.media import find_ffmpeg


def cli(*args, timeout=120):
    subprocess.run([sys.executable, "-m", "krystallized", *args], check=True, cwd=ROOT, timeout=timeout)


def check_video(log: str, progress: str, resolution: str, fps: int, seconds: int):
    for expression in (rf"Video: h264.*yuv420p.*{resolution}.*{fps} fps",
                       r"Audio: alac.*48000 Hz, stereo"):
        if not re.search(expression, log):
            raise RuntimeError(f"Failed stream check {expression}\n{log}")
    counts = re.findall(r"^frame=\s*(\d+)\b", progress, flags=re.M)
    expected = fps * seconds
    if not counts or int(counts[-1]) != expected or "progress=end" not in progress.splitlines():
        raise RuntimeError(f"Expected {expected} decoded frames\n{log}\n{progress[-500:]}")


def check_pcm(source: Path, decoded: Path, seconds: int):
    """The demo is 16-bit stereo. Compare one second at a time, including the tail."""
    with wave.open(str(source), "rb") as original, decoded.open("rb") as pcm:
        if (original.getframerate(), original.getnchannels(), original.getsampwidth()) != (RATE, 2, 2):
            raise RuntimeError("Expected the 48 kHz stereo 16-bit demo")
        for i in range(seconds):
            block = original.readframes(RATE)
            if len(block) != RATE * 4 or pcm.read(len(block)) != block:
                raise RuntimeError(f"Decoded audio does not match the input at second {i}")
        if pcm.read(1):
            raise RuntimeError("Decoded audio has extra samples")


def verify_export(ffmpeg, source, mode, profile, resolution, fps, seconds):
    output = source.with_suffix(f".{profile}.mp4")
    pcm = output.with_suffix(".s16")
    started = time.monotonic()
    cli("export", source, output, "--seconds", str(seconds), "--profile", profile,
        "--template", ROOT / "examples" / f"{mode}.json", timeout=120 if seconds == 1 else None)
    # Use FFmpeg's machine-readable progress and pass through decoded frames
    # so duplicated output frames cannot mask a dropped source frame.
    result = subprocess.run(
        [ffmpeg, "-nostdin", "-hide_banner", "-xerror", "-nostats", "-progress", "pipe:1",
         "-i", output, "-map", "0:v:0", "-fps_mode", "passthrough", "-f", "null", "-",
         "-map", "0:a:0", "-c:a", "pcm_s16le", "-f", "s16le", pcm],
        capture_output=True, timeout=60 if seconds == 1 else None)
    log = result.stderr.decode("utf-8", "replace")
    if result.returncode:
        raise RuntimeError(f"FFmpeg failed to decode the exported MP4\n{log}")
    check_video(log, result.stdout.decode("utf-8", "replace"), resolution, fps, seconds)
    check_pcm(source, pcm, seconds)
    print(f"{profile} OK, H.264 yuv420p {resolution}, {seconds * fps} frames at {fps} fps, "
          f"ALAC 48 kHz stereo, {seconds * RATE} samples/channel bit-exact, "
          f"{time.monotonic() - started:.1f}s elapsed", flush=True)


def verify(long_test=False):
    print("System", platform.system(), platform.release(), platform.machine(), flush=True)
    print("Python", sys.version, flush=True)
    ffmpeg = find_ffmpeg()
    version = subprocess.run([ffmpeg, "-version"], capture_output=True, timeout=15, check=True)
    print(version.stdout.decode("utf-8", "replace").splitlines()[0], flush=True)
    tests = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
    result = unittest.TextTestRunner(verbosity=2).run(tests)
    if not result.wasSuccessful() or result.skipped:
        raise SystemExit("Incomplete verification. A graphical desktop and FFmpeg with libx264 are required.")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "KrystallizeD 示例.wav"
        cli("demo", path)
        verify_export(ffmpeg, path, "prism", "draft", "1280x720", 30, 1)
        verify_export(ffmpeg, path, "eclipse", "final", "1920x1080", 60, 1)
        if long_test:
            path = Path(folder) / "十分钟.wav"
            print("Starting ten-minute 1080p60 export and full decode...", flush=True)
            write_demo(path, duration=600)
            verify_export(ffmpeg, path, "ring", "final", "1920x1080", 60, 600)
    print("KrystallizeD Audio verification passed. GUI, audio formats, templates, 720p30 and 1080p60 OK.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--long", action="store_true", help="Also encode and verify a ten-minute 1080p60 video")
    verify(parser.parse_args().long)
