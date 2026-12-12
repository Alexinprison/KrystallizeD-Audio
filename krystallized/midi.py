"""Read a Standard MIDI File once and keep only the camera trigger times."""
from __future__ import annotations

from pathlib import Path
from struct import unpack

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
                notes.add(tick)
                if len(notes) > MAX_NOTES:
                    raise ValueError(f"MIDI 触发点超过 {MAX_NOTES} 个，请截短或精简音轨。")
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


def read_midi(path: Path) -> tuple[float, ...]:
    """Return the sorted, unique positive-velocity Note On times in seconds."""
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
    notes, tempos = set(), {}
    while source.pos < len(data):
        name, block = source.chunk()
        if name == b"MTrk":
            _track(block, notes, tempos)
            count -= 1
    if count:
        raise ValueError("MIDI 音轨数与文件头不符。")
    if not notes:
        raise ValueError("MIDI 中没有可触发的音符，请提供含有非零力度 Note On 的文件。")
    return _seconds(division, notes, tempos)
