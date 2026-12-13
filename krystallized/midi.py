"""Read velocity-sensitive Note On events and write an edited MIDI trigger track."""
from __future__ import annotations

from collections import defaultdict, deque
import os
from pathlib import Path
from struct import pack, unpack
import tempfile

import numpy as np

from .beat_grid import BeatGrid

MAX_NOTES = 100_000
_MAX_BYTES = 16 * 1024 * 1024


class _Reader:
    """Bound variable-length fields to their enclosing chunk."""

    def __init__(self, data):
        self.data = data
        self.pos = 0

    def take(self, size):
        start = self.pos
        self.pos += size
        if self.pos > len(self.data):
            raise ValueError("MIDI 文件不完整，请重新导出。")
        return self.data[start:self.pos]

    def byte(self):
        if self.pos >= len(self.data):
            raise ValueError("MIDI 音轨不完整，请重新导出。")
        self.pos += 1
        return self.data[self.pos - 1]

    def variable(self):
        value = 0
        for _ in range(4):
            data = self.byte()
            value = (value << 7) | (data & 127)
            if data < 128:
                return value
        raise ValueError("MIDI 的时间或长度字段无效。")

    def chunk(self):
        name, size = unpack(">4sI", self.take(8))
        return name, self.take(size)


def _track(data, notes, tempos):
    track = _Reader(data)
    held = defaultdict(deque)
    tick = 0
    running = None
    while track.pos < len(data):
        tick += track.variable()
        status = track.byte()
        if status < 128:
            if running is None:
                raise ValueError("MIDI 音轨缺少通道事件状态。")
            status = running
            track.pos -= 1  # The byte just read is the first data byte.
        elif status < 0xF0:
            running = status
        else:
            running = None
        if status == 0xFF:
            kind = track.byte()
            if kind >= 128:
                raise ValueError("MIDI 元事件类型无效。")
            payload = track.take(track.variable())
            if kind == 0x2F:
                if payload or track.pos != len(data):
                    raise ValueError("MIDI 音轨结束标记无效。")
                return
            if kind == 0x51:
                if len(payload) != 3 or not any(payload):
                    raise ValueError("MIDI 速度事件无效。")
                tempos[tick] = int.from_bytes(payload, "big")
                if len(tempos) > 100_000:
                    raise ValueError("MIDI 变速事件过多，请简化速度曲线。")
        elif status in (0xF0, 0xF7):
            track.take(track.variable())
        elif status >= 0xF0:
            raise ValueError("MIDI 音轨包含无效的系统事件。")
        else:
            command = status >> 4
            first = track.byte()
            second = 0 if command in (0xC, 0xD) else track.byte()
            if first >= 128 or second >= 128:
                raise ValueError("MIDI 通道事件的数据无效。")
            if command == 0x9 and second:
                # Multiple tracks can hit the same drum simultaneously. Keep
                # the strongest hit without collapsing chords to one pitch.
                key = (tick, first)
                if key not in notes:
                    notes[key] = [second, None]
                    if len(notes) > MAX_NOTES:
                        raise ValueError(f"MIDI 触发点超过 {MAX_NOTES} 个，请截短或精简音轨。")
                else:
                    notes[key][0] = max(notes[key][0], second)
                queue = held[status & 15, first]
                if not queue or queue[-1] != tick:
                    queue.append(tick)
            elif command in (0x8, 0x9):
                queue = held[status & 15, first]
                if queue:
                    start = queue.popleft()
                    note = notes[start, first]
                    if tick > start:
                        note[1] = max(note[1] or 0, tick)
    raise ValueError("MIDI 缺少音轨结束标记。")


def _seconds(division, notes, tempos):
    if division & 0x8000:
        fps, subframes = 256 - (division >> 8), division & 255
        if fps not in (24, 25, 29, 30) or not subframes:
            raise ValueError("MIDI 的 SMPTE 帧率或每帧分辨率无效。")
        # MIDI's -29 means 30 drop-frame. Tempo messages don't affect SMPTE.
        num, den = (1001, 30_000) if fps == 29 else (1, fps)
        return tuple(t * num / (den * subframes) for t in sorted(notes))

    # Accumulate integer tick × microsecond products across all tempo changes.
    # The beat grid and the video frame rate must never quantize the triggers.
    tempo = 500_000  # Default 120 BPM.
    previous = elapsed = 0
    times = []
    for tick in sorted(notes.union(tempos)):
        elapsed += (tick - previous) * tempo
        previous = tick
        tempo = tempos.get(tick, tempo)
        if tick in notes:
            seconds = elapsed / (division * 1_000_000)
            if times and seconds <= times[-1]:
                raise ValueError("MIDI 时间跨度过大，无法区分相邻触发点，请截短音轨。")
            times.append(seconds)
    return tuple(times)


def read_events(path: Path, audio=None, settings=None, *, follow=False):
    """Return (seconds, pitch, velocity, duration) for each nonzero Note On.

    By default honour the source tempo map and all leading silence. With
    follow=True place the file's quarter notes on the current song grid.
    """
    try:
        with Path(path).open("rb") as stream:
            data = stream.read(_MAX_BYTES + 1)
    except OSError as exc:
        raise ValueError(f"无法读取 MIDI 文件，请检查文件及路径：{path}") from exc
    if len(data) > _MAX_BYTES:
        raise ValueError("MIDI 文件超过 16 MiB，请截短或精简音轨。")
    source = _Reader(memoryview(data))
    name, header = source.chunk()
    if name != b"MThd" or len(header) < 6:
        raise ValueError("请选择标准 MIDI 文件（.mid 或 .midi）。")
    fmt, count, division = unpack(">HHH", header[:6])
    if fmt not in (0, 1):
        raise ValueError(f"不支持 MIDI 格式 {fmt}，请导出为格式 0 或 1。")
    if not count or (fmt == 0 and count != 1) or not division:
        raise ValueError("MIDI 音轨数或时间分辨率无效。")
    notes, tempos = {}, {}
    while source.pos < len(data):
        name, block = source.chunk()
        if name == b"MTrk":
            _track(block, notes, tempos)
            count -= 1
    if count:
        raise ValueError("MIDI 音轨数与文件头不符。")
    if not notes:
        raise ValueError("MIDI 中没有可触发的音符，请提供含有非零力度 Note On 的文件。")
    ticks = {tick for tick, _ in notes}
    ticks.update(end for _, end in notes.values() if end is not None)
    if follow:
        if division & 0x8000:
            raise ValueError("SMPTE 文件没有四分拍刻度，请按原 MIDI 时间导入。")
        if audio is None:
            raise ValueError("跟随歌曲 BPM 需要先分析音频。")
        grid = BeatGrid(audio, settings)
        if grid.reference:
            raise ValueError("未检测到速度。请先手填 BPM 或按原 MIDI 时间导入。")
        ordered = sorted(ticks)
        clock = dict(zip(ordered, grid.seconds(np.asarray(ordered) / division).tolist()))
    else:
        clock = dict(zip(sorted(ticks), _seconds(division, ticks, tempos)))
    events = []
    for (tick, pitch), (velocity, end) in sorted(notes.items()):
        t = clock[tick]
        if t >= 0:
            length = clock[end]-t if end is not None else .125
            events.append((t, pitch, velocity, length))
    if not events:
        raise ValueError("所有 MIDI 触发点都位于歌曲开头之前，请检查全局偏移。")
    return tuple(events)


def read_midi(path: Path) -> tuple[float, ...]:
    """Compatibility API for older time-only templates."""
    return tuple(dict.fromkeys(event[0] for event in read_events(path)))


def _delta(ticks):
    if not 0 <= ticks <= 0x0fffffff:
        raise ValueError("音符之间的间隔过长，无法写入 MIDI。")
    result = [ticks & 127]
    ticks >>= 7
    while ticks:
        result.append((ticks & 127) | 128)
        ticks >>= 7
    return bytes(reversed(result))


def write_events(path, events, audio, settings=None):
    """Write the edited trigger track as format 0 with the song's tempo map.

    The output is independent of the source file. The editor stores note
    times in seconds, so map zero seconds, including any pickup, to tick 0.
    """
    if not events or len(events) > MAX_NOTES:
        raise ValueError(f"导出 MIDI 需要 1 到 {MAX_NOTES} 个音符。")
    grid = BeatGrid(audio, settings)
    ppq = 3840
    zero = grid.quarter(0.)

    def tick(seconds):
        return round((grid.quarter(seconds)-zero) * ppq)

    meter = bytes((grid.numerator, grid.denominator.bit_length()-1, 24, 8))
    track = [(0, 0, b"\xff\x58\x04" + meter)]
    tempos = {0: round(60e6 / grid.bpm(0.))}
    for at, period in zip(grid.times, grid.periods):
        if at >= 0:
            tempos[tick(at)] = round(period * 1e6)
    last = None
    for at, micros in tempos.items():
        if not 1 <= micros < 1 << 24:
            raise ValueError("歌曲速度超出 MIDI 可写范围，请手动指定 BPM。")
        if micros != last:
            track.append((at, 0, b"\xff\x51\x03" + micros.to_bytes(3, "big")))
            last = micros
    for seconds, pitch, velocity, length in events:
        if not (0 <= pitch <= 127 and 1 <= velocity <= 127 and seconds >= 0 and length > 0):
            raise ValueError("无效的 MIDI 触发音符。")
        start = tick(seconds)
        stop = max(start+1, tick(seconds+length))
        track.append((start, 2, bytes((0x99, pitch, velocity))))
        track.append((stop, 1, bytes((0x89, pitch, 0))))
    data = bytearray()
    last = 0
    for at, _, payload in sorted(track):
        data += _delta(at-last) + payload
        last = at
    data += b"\x00\xff\x2f\x00"
    header = b"MThd" + pack(">IHHH", 6, 0, 1, ppq)
    stream = tempfile.NamedTemporaryFile(dir=Path(path).parent, delete=False)
    try:
        with stream:
            stream.write(header + b"MTrk" + pack(">I", len(data)) + data)
        os.replace(stream.name, path)
    finally:
        Path(stream.name).unlink(missing_ok=True)
