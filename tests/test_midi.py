"""Standard MIDI timing, tempo mapping and velocity-sensitive trigger tracks."""
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from krystallized.midi import read_events, read_midi, write_events
from krystallized.rhythm import BeatSettings, Segment


def chunk(kind, data):
    return kind + pack(">I", len(data)) + data


END = b"\x00\xff\x2f\x00"
HIT = b"\x00\x90\x3c\x40"


def midi(*tracks, fmt=0, division=480):
    header = chunk(b"MThd", pack(">HHH", fmt, len(tracks), division))
    return header + b"".join(chunk(b"MTrk", t + END) for t in tracks)


class MidiTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "鼓组.midi"

    def parse(self, data):
        self.path.write_bytes(data)
        return read_midi(self.path)

    def test_default_tempo_running_status_chord_and_note_off(self):
        music = (HIT + b"\x00\x40\x01"              # same tick, same status
                 b"\x78\x3c\x00\x78\x8f\x40\x7f"   # two note-off variants
                 b"\x81\x70\x9f\x30\x7f"           # 480 ticks, another channel
                 b"\x01\x30\x40")                   # one tick later
        self.assertEqual(self.parse(midi(music)), (0., .5, 481 / 960))

    def test_tempo_changes_across_tracks_keep_the_original_tick_clock(self):
        # Start at 150 BPM, change to 60 at beat 1 and to 120 at beat 3.
        clock = (b"\x00\xff\x51\x03\x06\x1a\x80"
                 b"\x83\x60\xff\x51\x03\x0f\x42\x40"
                 b"\x87\x40\xff\x51\x03\x07\xa1\x20")
        a = b"\x83\x60\x99\x24\x7f\x8b\x20\x24\x40"  # beats 1, 4
        b = HIT + b"\x83\x60\x3c\x40\x83\x60\x3f\x40"  # beats 0, 1, 2
        expected = (0., .4, 1.4, 2.9)
        for parts in ((clock, a, b), (b, a, clock)):
            self.assertEqual(self.parse(midi(*parts, fmt=1)), expected)

    def test_velocity_pitch_note_lengths_and_chords_across_tracks(self):
        # The hat ends with zero velocity. The kick spans a change to 60 BPM.
        tempo = b"\x78\xff\x51\x03\x0f\x42\x40"
        drums = (b"\x00\x99\x24\x61\x00\x2a\x25"
                 b"\x3c\x2a\x00\x81\x34\x89\x24\x7f")
        duplicate = b"\x00\x90\x24\x7c\x3c\x80\x24\x00"
        self.path.write_bytes(midi(drums, tempo, duplicate, fmt=1, division=120))
        self.assertEqual(read_events(self.path), ((0., 36, 124, 1.5), (0., 42, 37, .25)))
        self.assertEqual(read_midi(self.path), (0.,))

    def test_song_tempo_maps_both_edges_and_preserves_pickup(self):
        hits = b"\x78\x99\x26\x01\x81\x70\x89\x26\x00"
        self.path.write_bytes(midi(hits, division=120))
        self.assertEqual(read_events(self.path), ((.5, 38, 1, 1.),))
        settings = BeatSettings("manual", 125., [Segment(.25, 120.), Segment(1.25, 60.)])
        song = SimpleNamespace(duration=10.)
        self.assertEqual(read_events(self.path, song, settings, follow=True), ((.875, 38, 1, 1.5),))
        song.beat_times = [.25, .875, 1.25, 1.75]
        self.assertEqual(read_events(self.path, song, follow=True), ((.875, 38, 1, .875),))
        song.beat_times = []
        with self.assertRaisesRegex(ValueError, "BPM"):
            read_events(self.path, song, follow=True)
        self.path.write_bytes(midi(hits, division=0xE710))
        with self.assertRaisesRegex(ValueError, "SMPTE"):
            read_events(self.path, song, settings, follow=True)

    def test_export_round_trip_including_tempo_meter_and_leading_rest(self):
        settings = BeatSettings("manual", -35., [Segment(.4, 119.), Segment(1.76, 64.)],
                                beats_per_bar=6, beat_unit=8)
        song = SimpleNamespace(duration=10.)
        events = ((.01, 36, 127, .125), (1.67, 38, 63, .76), (1.67, 42, 80, .05),
                  (3.625, 127, 1, .02))
        write_events(self.path, events, song, settings)
        self.assertIn(b"\xff\x58\x04\x06\x03", self.path.read_bytes())
        np.testing.assert_allclose(read_events(self.path), events, atol=.0004)
        original = self.path.read_bytes()
        with patch("krystallized.midi.os.replace", side_effect=OSError), self.assertRaises(OSError):
            write_events(self.path, events[:1], song, settings)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.assertEqual(self.path.read_bytes(), original)

    def test_skips_metadata_sysex_program_pressure_controller_and_bend(self):
        music = (b"\x00\xff\x01\x81\x00" + b"\x90" * 128 +
                 b"\x00\xf0\x03\x90\x20\xf7\x00\xf7\x02\x0a\x00"
                 b"\x10\xc2\x01\x10\x02\x10\xd4\x03\x10\xa3\x02\x07"
                 b"\x10\xb4\x05\x10\x10\xe0\x02\x01" + HIT)
        self.assertEqual(self.parse(midi(music, division=96)), (.5,))

    def test_fixed_smpte_clock_including_drop_frame_ignores_tempo(self):
        music = b"\x00\xff\x51\x03\x0f\x42\x40\x83\x60\x90\x40\x40"
        for fps in (24, 25, 29, 30):
            division = (256 - fps) * 256 + 16
            seconds = 1.001 if fps == 29 else 30 / fps
            self.assertEqual(self.parse(midi(music, division=division)), (seconds,))

    def test_rejects_missing_invalid_incomplete_and_empty(self):
        with self.assertRaisesRegex(ValueError, "无法读取"):
            read_midi(self.path)
        for data in (b"", b"RIFF\x00\x00\x00\x00", midi(HIT, fmt=2),
                     midi(HIT, division=0), midi(HIT, division=0xE800),
                     midi(HIT, division=0xFE10), midi(HIT, HIT), midi(),
                     midi(HIT)[:-1], midi(HIT) + chunk(b"MTrk", END),
                     midi(HIT)[:14] + chunk(b"MTrk", HIT),
                     midi(b""), midi(b"\x00\x90\x40\x00"),
                     midi(b"\x00\x40\x40"), midi(b"\x00\x90\x80\x01"),
                     midi(b"\x00\xff\x51\x03\x00\x00\x00" + HIT),
                     midi(b"\x00\xff\x51\x02\x00\x10" + HIT),
                     midi(HIT + b"\x00\xff\x01\x00\x00\x3c\x10"),
                     midi(HIT + b"\x00\xf0\x7f"), midi(HIT + b"\x00\xf5"),
                     midi(HIT + END), midi(b"\xff\xff\xff\xff" + HIT)):
            with self.subTest(data=data), self.assertRaisesRegex(ValueError, "MIDI"):
                self.parse(data)

    def test_input_limits_count_unique_triggers(self):
        with patch("krystallized.midi._MAX_BYTES", 20), self.assertRaisesRegex(ValueError, "MiB"):
            self.parse(midi(HIT))
        with patch("krystallized.midi.MAX_NOTES", 1):
            self.assertEqual(self.parse(midi(HIT * 10)), (0.,))
            with self.assertRaisesRegex(ValueError, "触发点"):
                self.parse(midi(HIT + b"\x01\x3c\x40"))

    def test_extreme_tempo_change_cannot_return_duplicate_float_times(self):
        # A one-microsecond quarter note after years of silence exceeds the
        # precision of double-precision seconds for one-tick intervals.
        start = b"\x00\xff\x51\x03\xff\xff\xff"
        rest = b"\xff\xff\xff\x7f\xc0\x01" * 20
        fast = b"\x00\xff\x51\x03\x00\x00\x01"
        with self.assertRaisesRegex(ValueError, "时间跨度"):
            self.parse(midi(start + rest + fast + HIT + b"\x01\x40\x40"))
