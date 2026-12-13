"""Shared framing and song-clock video sources for images and silent backgrounds."""
from __future__ import annotations

from collections import OrderedDict, deque
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from functools import lru_cache
from pathlib import Path
from queue import Empty, SimpleQueue
import re
import subprocess
import threading

import cv2
import numpy as np
from PIL import Image, ImageOps

from .media import find_ffmpeg, _NO_WINDOW


MEDIA = ("image", "video")
VIDEO_EXTENSIONS = (".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".mpg", ".mpeg", ".ts")
FRAMING = ("media_fit", "media_x", "media_y", "media_zoom")
FITS = {"fill": "铺满裁剪", "fit": "完整显示"}


def framing(obj):
    return {field: getattr(obj, field) for field in FRAMING}


def validate_framing(obj):
    if not isinstance(obj.media_fit, str) or obj.media_fit not in FITS:
        raise ValueError("背景适配方式无效。")
    for value, lo, hi in ((obj.media_x, 0, 1), (obj.media_y, 0, 1), (obj.media_zoom, 1, 4)):
        if type(value) not in (int, float) or not lo <= value <= hi:
            raise ValueError("背景焦点应在 0 到 1 之间，缩放应在 1 到 4 倍之间。")


def placement(source, size, fit, zoom):
    """Return display size and signed travel, in output pixels."""
    iw, ih = source
    w, h = size
    scale = (min if fit == "fit" else max)(w / iw, h / ih) * zoom
    dw, dh = max(1., iw * scale), max(1., ih * scale)
    return dw, dh, w - dw, h - dh


def frame_media(image, size, media_fit="fill", media_x=.5, media_y=.5, media_zoom=1.,
                *, preserve_alpha=False):
    """Scale once from a fractional source window. Even panorama crops stay bounded."""
    w, h = size
    dw, dh, dx, dy = placement(image.size, size, media_fit, media_zoom)
    x, y = dx * media_x, dy * media_y
    left, top = max(0, round(x)), max(0, round(y))
    tw, th = min(w - left, max(1, round(dw))), min(h - top, max(1, round(dh)))
    iw, ih = image.size
    box = (max(0., -x * iw / dw), max(0., -y * ih / dh),
           min(iw, (w-x) * iw / dw), min(ih, (h-y) * ih / dh))
    tile = image.resize((tw, th), Image.Resampling.LANCZOS, box)
    if preserve_alpha:
        # Logos and standalone photos expose the lower layers in the margins.
        if (tw, th) == size:
            return tile if tile.mode == "RGBA" else tile.convert("RGBA")
        base = Image.new("RGBA", size)
        base.paste(tile, (left, top))
        return base
    if tile.mode == "RGBA":
        rgb = Image.new("RGB", tile.size)
        rgb.paste(tile, mask=tile.getchannel("A"))
        tile = rgb
    if (tw, th) == size:
        return tile
    # Soft extension keeps the entire subject visible on portrait/ultrawide imports.
    small = ImageOps.fit(image, (max(1,w//8), max(1,h//8)), Image.Resampling.BILINEAR)
    soft = cv2.GaussianBlur(np.asarray(small.convert("RGB")), (0,0), max(1, min(w,h)/110))
    base = Image.fromarray(cv2.resize(cv2.convertScaleAbs(soft, alpha=.52), size))
    base.paste(tile, (left, top))
    return base


# Timestamps are emitted after FFmpeg's autorotation. Using AVTB gives integer
# microseconds even on variable-frame-rate clips. No ffprobe / OpenCV plug-in.
_TIMEOUT = 12.
_STAMP = re.compile(rb"^\[Parsed_showinfo_[^]]+\]\s*n:\s*\d+ pts:\s*(-?\d+) pts_time:[^ ]+(?:\s+duration:\s*(\d+))?.*? s:(\d+)x(\d+)")
_INFO = "settb=AVTB,showinfo=checksum=0"


def _input(path, *seek):
    return [find_ffmpeg(), "-hide_banner", "-nostdin", "-nostats", "-filter_threads", "1",
            "-threads", "1", "-copyts", "-start_at_zero", *seek,
            "-protocol_whitelist", "file,pipe", "-format_whitelist", "mov,matroska,avi,mpegts,mpeg",
            "-i", str(path), "-map", "0:V:0", "-an", "-sn", "-dn", "-fps_mode", "passthrough"]


def _launch(command, output):
    try:
        return subprocess.Popen(command, stdout=output, stderr=subprocess.PIPE, creationflags=_NO_WINDOW)
    except OSError as exc:
        raise ValueError(f"无法启动背景视频解码器。请检查 {command[0]}。{exc}") from exc


@lru_cache(maxsize=32)
def _duration(path, modified, length):
    # Container duration can include a longer audio stream. Inspect the actual
    # last picture and its duration instead. Normally only the final GOP is read.
    for seek in (("-sseof", "-1"), ()):
        command = [*_input(path, *seek), "-vf", _INFO, "-f", "null", "-"]
        with _launch(command, subprocess.DEVNULL) as process:
            timeout = threading.Timer(_TIMEOUT, process.kill)
            timeout.start()
            try:
                previous = last = None
                step = 0
                log = deque(maxlen=2)
                for line in process.stderr:
                    if match := _STAMP.search(line):
                        previous, last = last, int(match[1])
                        step = int(match[2] or 0)
                    else:
                        log.append(line.strip()[-240:])
                if process.wait():
                    if timeout.finished.is_set():
                        raise ValueError(f"读取背景视频时长超时。请检查 {path}")
                    detail = b" ".join(log).decode("utf-8", "replace")
                    raise ValueError(f"背景视频缺少可读取的视频轨，或格式不受支持。请检查 {path} {detail}")
                if last is not None:
                    interval = step or (last-previous if previous is not None else 40_000)
                    return max(1, last + max(1, interval))
            finally:
                timeout.cancel()
    raise ValueError(f"读取不到背景视频时间戳。请检查视频及 FFmpeg 版本。{path}")


def video_duration(path):
    path = Path(path).resolve()
    if path.suffix.lower() not in VIDEO_EXTENSIONS or not path.is_file():
        raise ValueError(f"请选择本地背景视频文件。请检查 {path}")
    stat = path.stat()
    return _duration(path, stat.st_mtime_ns, stat.st_size)


def _timestamps(stream, queue, errors):
    # Drain diagnostics in parallel: even a single H.264 metadata block can
    # exceed a Windows pipe buffer. A blocked RGB pipe bounds queued timestamps.
    try:
        for line in stream:
            match = _STAMP.search(line)
            if match:
                queue.put((int(match[1]), int(match[3]), int(match[4])))
            elif b"error" in line.lower() or b"invalid" in line.lower():
                errors.append(line.strip()[-240:])
    finally:
        queue.put(None)


def _decode(path, start, limit):
    # Restrict raw video output before crossing the pipe, correcting anamorphic
    # sample aspect ratios and keeping the decoded tile below ~2.1 megapixels.
    width = "iw*if(gt(sar,0),sar,1)"
    scale = f"min(1,min({limit}/max({width},ih),sqrt(2100000/({width}*ih))))"
    vf = f"scale=w='max(1,round({width}*{scale}))':h='max(1,round(ih*{scale}))',setsar=1,{_INFO}"
    command = [*_input(path, "-ss", f"{start/1e6:.6f}"), "-vf", vf,
               "-threads", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    with _launch(command, subprocess.PIPE) as process:
        # A missing/unrecognised showinfo line can leave FFmpeg blocked on
        # the RGB pipe. Bound waits for both streams and always reap the child.
        times, errors = SimpleQueue(), deque(maxlen=2)
        reader = threading.Thread(target=_timestamps, args=(process.stderr, times, errors), daemon=True)
        pixels = ThreadPoolExecutor(1, thread_name_prefix="video-pipe")
        reader.start()
        try:
            while (stamp := times.get(timeout=_TIMEOUT)) is not None:
                pts, w, h = stamp
                if not (0 < max(w,h) <= limit and 0 < w*h <= 2_110_000):
                    raise ValueError(f"背景视频解码尺寸异常。请检查 {path}")
                data = pixels.submit(process.stdout.read, w*h*3).result(timeout=_TIMEOUT)
                if len(data) != w*h*3:
                    raise ValueError(f"背景视频帧不完整。请检查 {path}")
                frame = Image.frombytes("RGB", (w,h), data)
                del data
                yield pts, frame
            if process.wait(timeout=_TIMEOUT):
                detail = b" ".join(errors).decode("utf-8", "replace")
                raise ValueError(f"背景视频无法解码。请检查 {path} {detail}")
        except (Empty, FutureTimeout, subprocess.TimeoutExpired) as exc:
            raise ValueError(f"背景视频解码超时，请检查视频及 FFmpeg 版本。{path}") from exc
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()
            reader.join()
            pixels.shutdown(wait=True)


class _Video:
    def __init__(self, path, limit):
        self.path, self.limit = path, limit
        self.duration = video_duration(path)
        self.stream = self.current = self.ahead = None

    def close(self):
        if self.stream is not None:
            self.stream.close()
            self.stream = self.current = self.ahead = None

    def frame(self, seconds):
        target = round(seconds * 1_000_000) % self.duration
        if self.current is None or not 0 <= target - self.current[0] <= 500_000:
            self.close()
            # Seek to a preceding keyframe, then select by PTS, never by frame
            # count or wall time. The first requested instant may be mid-frame.
            start = max(0, target - 500_000)
            self.stream = _decode(self.path, start, self.limit)
            self.current = next(self.stream, None)
            if start and (self.current is None or self.current[0] > target):
                self.close()
                self.stream = _decode(self.path, 0, self.limit)
                self.current = next(self.stream, None)
            if self.current is None:
                raise ValueError(f"无法读取背景视频。请检查 {self.path}")
            self.ahead = next(self.stream, None)
        while self.ahead is not None and self.ahead[0] <= target:
            self.current = self.ahead
            self.ahead = next(self.stream, None)
        return self.current[1]


class VideoFrames:
    """Renderer-local cache. Two sources, two frames each, independent of song length."""
    def __init__(self, size):
        self.limit = min(2048, max(640, max(size)*2))
        self.sources = OrderedDict()

    def frame(self, path, seconds):
        path = Path(path).resolve()
        stat = path.stat()
        key = path, stat.st_mtime_ns, stat.st_size
        if key not in self.sources:
            if len(self.sources) >= 2:
                self.sources.popitem(last=False)[1].close()
            self.sources[key] = _Video(path, self.limit)
        self.sources.move_to_end(key)
        return self.sources[key].frame(seconds)

    def close(self):
        for stream in self.sources.values():
            stream.close()
        self.sources.clear()


def set_media(item, kind, path, crop):
    """Set a material without altering transform, blend, or keyframe data."""
    if hasattr(item, "style"):
        if item.style not in MEDIA:
            # A procedural background's blur, motion and light would hide the
            # chosen composition. Start with unfiltered media on the first import.
            item.thickness, item.smooth, item.glow, item.gain = 1., 0., 0., 0.
        item.style = kind
    else:
        item.background = kind
    item.image = str(path)
    for field in FRAMING:
        setattr(item, field, crop[field])


def protect_media(layout, output):
    if not output.exists():
        return
    for source in (layout.fx, *(layout.composition or ())):
        if source.image and Path(source.image).exists() and output.samefile(source.image):
            raise ValueError("输出不能覆盖背景图片、视频或图层素材。")
