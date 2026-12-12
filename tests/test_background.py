"""Framing geometry, local video timestamps, portable templates and silent exports."""
from dataclasses import asdict, replace
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import wave

import numpy as np
from PIL import Image

from krystallized.__main__ import _background, _parser
from krystallized.background import VideoFrames, frame_media, framing, video_duration, _decode
from krystallized.catalog import make, separate, save_look, load_look
from krystallized.composition import read_element
from krystallized.demo import demo_features, write_demo
from krystallized.layout import load_layout, save_layout, theme_preset
from krystallized.media import Track, find_ffmpeg
from krystallized.project import PROFILES, Project
from krystallized.render import Renderer


class FramingTests(unittest.TestCase):
    def test_panorama_focus_and_portrait_fit(self):
        source = Image.new("RGB", (300, 90), "blue")
        source.paste("red", (0, 0, 150, 90))
        left = frame_media(source, (160,90), media_x=0, media_zoom=2)
        right = frame_media(source, (160,90), media_x=1, media_zoom=2)
        self.assertEqual(left.getpixel((80,45)), (255,0,0))
        self.assertEqual(right.getpixel((80,45)), (0,0,255))
        portrait = Image.new("RGB", (30,90), "white")
        fitted = np.asarray(frame_media(portrait, (160,90), media_fit="fit"))
        self.assertEqual(int((fitted[45,:,0] == 255).sum()), 30)
        self.assertTrue(0 < fitted[10,0,0] < 200)
        for shape in ((1,7000), (7200,1)):
            for fit in ("fill","fit"):
                self.assertEqual(frame_media(Image.new("RGB", shape), (81,51), fit, 1, 1, 4).size, (81,51))

    def test_framing_validation_on_layers_and_native_settings(self):
        fx = theme_preset().fx
        for key, bad in (("media_fit", "stretch"), ("media_zoom", 0), ("media_x", 1.1),
                         ("media_y", float("nan")), ("media_zoom", True)):
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    read_element(asdict(make("background","image", **{key:bad})))
                with self.assertRaises(ValueError):
                    replace(fx, **{key:bad}).validate()


class BackgroundVideoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ffmpeg = find_ffmpeg()
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        cls.path = cls.root / "竖版 视频.mp4"
        cls.song = cls.root / "原曲.wav"
        write_demo(cls.song, duration=2.)
        # Eight color-coded 125 ms frames. The clip also has a different,
        # longer soundtrack, which must not affect loop length or the export.
        colors = np.array([(220,30,30), (30,220,30), (30,30,220), (225,220,20),
                           (30,200,195), (200,15,225), (160,160,160), (66,66,66)], np.uint8)
        raw = np.broadcast_to(colors[:,None,None,:], (8,80,48,3)).tobytes()
        subprocess.run([cls.ffmpeg, "-v", "error", "-nostdin", "-f", "rawvideo",
                        "-pix_fmt", "rgb24", "-s", "48x80", "-framerate", "8", "-i", "pipe:0",
                        "-f", "lavfi", "-i", "sine=frequency=873:duration=1.375",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", cls.path],
                       input=raw, check=True, timeout=25)
        cls.track = Track("Demo", "Artist", None)
        cls.audio = demo_features()[0]

    def layout(self):
        layout = theme_preset()
        layout.composition = [make("background","video", image=str(self.path), media_fit="fit")]
        return layout

    def test_variable_seeks_video_only_loop_and_bounded_cache(self):
        self.assertEqual(video_duration(self.path), 1_000_000)
        frames = VideoFrames((320,180))
        self.addCleanup(frames.close)
        tiles = [frames.frame(self.path, i/8).tobytes() for i in range(8)]
        self.assertEqual(len(set(tiles)), 8)
        for i in (1, 7, 0, 5, 6, 3):
            for loops in (0, 1, 150):
                self.assertEqual(frames.frame(self.path, i/8+.0625+loops).tobytes(), tiles[i])
        for i in range(3):
            source = self.root/f"copy-{i}.mp4"
            source.write_bytes(self.path.read_bytes())
            frames.frame(source, 0)
        self.assertEqual(len(frames.sources), 2)

    def test_missing_frame_metadata_times_out_and_reaps_ffmpeg(self):
        children = []
        create = subprocess.Popen

        def start(*args, **kwargs):
            process = create(*args, **kwargs)
            children.append(process)
            return process

        def no_timestamps(stream, queue, errors):
            for _ in stream:
                pass

        with patch("krystallized.background._timestamps", no_timestamps), \
                patch("krystallized.background._TIMEOUT", .35), patch("subprocess.Popen", start):
            with self.assertRaisesRegex(ValueError, "超时"):
                next(_decode(self.path, 0, 640))
        self.assertIsNotNone(children[0].poll())

    def test_decoder_errors_are_actionable(self):
        with patch("subprocess.Popen", side_effect=OSError("permission denied")):
            with self.assertRaisesRegex(ValueError, "无法启动背景视频解码器"):
                next(_decode(self.path, 0, 640))
        invalid = self.root/"损坏.mp4"
        invalid.write_bytes(b"invalid file")
        with self.assertRaisesRegex(ValueError, "损坏.mp4"):
            video_duration(invalid)

    def test_variable_frame_rate_holds_until_next_timestamp(self):
        clip = self.root/"variable.mp4"
        subprocess.run([self.ffmpeg, "-v", "error", "-nostdin", "-i", self.path,
                        "-vf", r"select=eq(n\,0)+eq(n\,1)+eq(n\,6)+eq(n\,7)",
                        "-an", "-fps_mode", "vfr", "-c:v", "libx264", clip],
                       check=True, timeout=20)
        frames = VideoFrames((320,180))
        self.addCleanup(frames.close)
        expected = frames.frame(clip,.125).tobytes()
        self.assertEqual(frames.frame(clip,.74).tobytes(), expected)
        self.assertNotEqual(frames.frame(clip,.75).tobytes(), expected)
        self.assertEqual(frames.frame(clip,.66).tobytes(), expected)

    def test_native_and_component_paths_and_crop_survive_move(self):
        scene = self.layout()
        scene.fx.background, scene.fx.image = "video", str(self.path)
        scene.fx.media_x, scene.fx.media_y, scene.fx.media_zoom = .08, .9, 1.7
        scene.composition.extend(separate(scene))
        template = self.root/"模板.json"
        save_layout(scene, template)
        self.assertEqual(load_layout(template), scene)
        doc = json.loads(template.read_text(encoding="utf8"))
        self.assertEqual(doc["fx"]["image"], self.path.name)
        self.assertEqual(doc["composition"][0]["image"], self.path.name)
        self.assertEqual(framing(scene.composition[1]), framing(scene.fx))
        saved = save_look(self.root,scene.composition[0],"视频背景")
        self.assertEqual(load_look(saved).image, str(self.path))
        moved = self.root/"搬家"
        moved.mkdir()
        (moved/self.path.name).write_bytes(self.path.read_bytes())
        dest = template.rename(moved/template.name)
        other = load_layout(dest)
        self.assertEqual(Path(other.fx.image), moved/self.path.name)
        self.assertEqual(other.composition[0].media_fit, "fit")
        (moved/self.path.name).unlink()
        with self.assertRaises(ValueError):
            load_layout(dest)

    def test_cli_import_applies_to_free_and_native_templates(self):
        for scene in (theme_preset("prism"), theme_preset("legacy"), self.layout()):
            args = _parser().parse_args(["preview",str(self.song),"frame.png",
                                         "--background-video",str(self.path), "--background-fit","fit",
                                         "--background-focus",".6",".4","--background-zoom","1.1"])
            _background(args, scene)
            self.assertEqual(scene.fx.background, "video")
            if scene.composition:
                self.assertEqual(framing(scene.composition[0]), framing(scene.fx))
            renderer = Renderer(self.audio,self.track,scene,(192,108))
            self.addCleanup(renderer.close)
            expected = renderer.frame(.126).tobytes()
            self.assertNotEqual(renderer.frame(.9).tobytes(), expected)
            self.assertEqual(renderer.frame(.126).tobytes(), expected)

    def test_gallery_saves_and_shares_video_with_private_copy(self):
        from krystallized.gallery import store_look, _export
        from krystallized.compositor import Compositor
        layer = self.layout().composition[0]
        saved = load_look(store_look(self.root/"library", layer, "竖屏视频"))
        copied = Path(saved.image)
        self.assertNotEqual(copied, self.path)
        self.assertEqual(copied.read_bytes(), self.path.read_bytes())
        exported = self.root/"分享.json"
        _export(exported, saved)
        copied.unlink()
        shared = load_look(exported)
        self.assertEqual(Path(shared.image).parent, self.root/"分享.assets")
        self.assertEqual(framing(shared), framing(layer))
        cards = Compositor(self.audio,self.track,(160,90),self.audio.duration)
        self.assertEqual(cards.thumbnail(shared).size, (160,90))
        self.assertFalse(cards._thumb.video.sources)

    def test_parallel_export_loops_frames_and_preserves_pcm(self):
        source = self.layout()
        project = Project(self.song, self.track, self.audio, self.ffmpeg)
        output = self.root/"export.mp4"
        with self.assertRaisesRegex(ValueError, "不能覆盖"):
            project.export(self.path, source)
        with patch.dict(PROFILES, {"test": ((160,90), 24)}), patch("krystallized.project.os.cpu_count", return_value=12):
            project.export(output, source, "test", seconds=2, audio_mode="alac")
        def decode(*params):
            return subprocess.check_output([self.ffmpeg, "-v","error","-nostdin","-i", output,
                                            *params, "pipe:1"], timeout=20)
        rgb = np.frombuffer(decode("-an","-pix_fmt","rgb24","-f","rawvideo"),np.uint8).reshape(48,90,160,3)
        with wave.open(str(self.song), "rb") as original:
            self.assertEqual(decode("-vn","-f","s16le"), original.readframes(original.getnframes()))
        preview = Renderer(self.audio,self.track,source,(160,90))
        self.addCleanup(preview.close)
        for i in range(24):
            expected = preview.frame(i / 24).getpixel((80,45))
            np.testing.assert_allclose(rgb[i,45,80], expected, atol=7)
            np.testing.assert_allclose(rgb[i+24,45,80], expected, atol=7)


class CropInteractionTests(unittest.TestCase):
    def test_drag_fit_reset_and_confirm(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication
        from krystallized.crop_dialog import CropDialog
        app = QApplication.instance() or QApplication(["test","-platform","offscreen"] if os.name=="posix" else ["test"])
        path = Path(__file__).resolve().parents[1]/"krystallized/assets/oracle.png"
        dialog = CropDialog(None, path, "image")
        self.addCleanup(dialog.close)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        dialog.show()
        app.processEvents()
        canvas = dialog.preview
        center = canvas.rect().center()
        dialog.scale.setValue(200)
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=center)
        QTest.mouseMove(canvas, center + QPoint(35,25))
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=center + QPoint(35,25))
        self.assertLess(dialog.values["media_x"], .5)
        self.assertLess(dialog.values["media_y"], .5)
        dialog.fit.buttons["fit"].click()
        self.assertEqual(dialog.values, dict(media_fit="fit",media_x=.5,media_y=.5,media_zoom=1.))
        dialog.confirm.click()
        self.assertTrue(dialog.result())
