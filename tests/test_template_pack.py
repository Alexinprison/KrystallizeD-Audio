"""ZIP sharing, portability and library transaction tests."""
from __future__ import annotations

from io import BytesIO
import json
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

from PIL import Image

from krystallized import template_pack as packs
from krystallized.catalog import make, separate
from krystallized.layout import load_layout, save_layout, theme_preset
from krystallized.media import find_ffmpeg


class TemplatePackTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.folder = self.root / "我的模板"
        self.pack = self.root / "样例.krystpack.zip"
        self.document = self.root / "样例.json"
        self.image = self.root / "原图.png"
        Image.new("RGB", (48, 32), "#bd1234").save(self.image)
        save_layout(theme_preset("noir"), self.document)
        self.data = json.loads(self.document.read_text("utf-8"))

    def write(self, files):
        with ZipFile(self.pack, "w") as archive:
            for path, value in files.items():
                if isinstance(value, dict):
                    value = json.dumps(value)
                archive.writestr(path, value)

    def test_round_trip_snapshot_preview_and_portable_media(self):
        scene = theme_preset("sugar")
        scene.fx.background = "image"
        scene.fx.image = str(self.image)
        scene.composition = separate(scene)
        scene.composition.append(make("image", "fit", image=str(self.image)))
        scene.fx.cover_grade = {"r": 0.5}
        scene.fx.title_font = str(self.root / "local.ttf")
        scene.fx.artist_font = str(self.root / "other.otf")
        scene.fx.midi_events = ((0.25, 42, 100, 0.125),)
        preview = Image.new("RGB", (1920, 1080), "purple")
        packs.export_pack(scene, self.pack, name="面包", author="作者", preview=preview)
        self.assertEqual(scene.fx.title_font, str(self.root / "local.ttf"))
        self.assertEqual(scene.fx.image, str(self.image))
        self.assertEqual(preview.size, (1920, 1080))
        self.image.unlink()
        with ZipFile(self.pack) as z:
            manifest = json.loads(z.read("manifest.json"))
            self.assertEqual(manifest["app"], {"name": "KrystallizeD Audio", "minimum": "5.1.0",
                                               "schema": 4})
            self.assertEqual(len(manifest["assets"]), 1)
            data = json.loads(z.read("template.json"))
            self.assertNotIn("artist_font", data["fx"])
            self.assertNotIn("title_font", data["fx"])
            self.assertNotIn(self.root.name, z.read("template.json").decode())
        info = packs.inspect_pack(self.pack)
        self.assertEqual((info.name, info.author, info.assets, info.fonts_omitted),
                         ("面包", "作者", 1, True))
        self.assertFalse(self.folder.exists())
        with Image.open(BytesIO(info.preview)) as picture:
            self.assertEqual((picture.format, picture.size), ("PNG", (640, 360)))
        installed = packs.install_pack(self.pack, self.folder)
        self.assertEqual(installed.with_suffix(".preview.png").read_bytes(), info.preview)
        moved = self.folder.rename(self.root / "移动")
        restored = load_layout(moved / installed.name)
        self.assertEqual(restored.fx.cover_grade, scene.fx.cover_grade)
        self.assertEqual(restored.fx.midi_events, scene.fx.midi_events)
        self.assertEqual(restored.fx.title_font, "")
        self.assertEqual(restored.fx.image, restored.composition[-1].image)
        self.assertEqual(Path(restored.fx.image).parent, moved / "面包.assets")
        self.assertTrue(Path(restored.fx.image).is_file())

    def test_plain_nested_archive_v1_to_v4_and_ignored_font_paths(self):
        for version in range(1, 5):
            with self.subTest(version=version):
                data = dict(self.data, version=version)
                if version == 1:
                    data.pop("fx")
                else:
                    data["fx"].update(background="image", image="images/封面.png",
                                      artist_font="file:///unavailable/font.ttf")
                if version == 4:
                    data["composition"] = []
                self.write({"素材/普通.json": data, "素材/images/封面.png": self.image.read_bytes()})
                info = packs.inspect_pack(self.pack)
                self.assertEqual(info.name, "普通")
                self.assertIsNone(info.preview)
                self.assertEqual(info.fonts_omitted, version > 1)
                path = packs.install_pack(self.pack, self.folder)
                self.assertEqual(path.name, "普通.json" if version == 1 else f"普通 ({version}).json")
                result = load_layout(path)
                self.assertFalse(result.fx.artist_font)
                if version > 1:
                    self.assertEqual(Path(result.fx.image).read_bytes(), self.image.read_bytes())

    def test_no_source_filenames_or_inactive_materials_in_export(self):
        scene = theme_preset()
        scene.fx.midi_name = r"C:\Private\secret.mid"
        scene.fx.midi_events = ((0.5, 64, 127, 0.1),)
        scene.fx.image = str(self.image)  # Current background is the song cover.
        dormant = make("background", "solid", image=str(self.image))
        hidden = make("image", "fit", image=str(self.image), visible=False)
        scene.composition = [dormant]
        packs.export_pack(scene, self.pack, name="/home/Private/我的设计", author=r"C:\Private\作者")
        with ZipFile(self.pack) as z:
            self.assertEqual(set(z.namelist()), {"template.json", "manifest.json"})
            for member in z.namelist():
                content = z.read(member).decode()
                self.assertNotIn("Private", content)
                self.assertNotIn(self.root.name, content)
                self.assertNotIn("secret.mid", content)
            self.assertEqual(json.loads(z.read("manifest.json"))["name"], "我的设计")
        self.assertEqual(dormant.image, str(self.image))
        scene.composition.append(hidden)
        packs.export_pack(scene, self.pack, name="分享")
        with ZipFile(self.pack) as z:
            self.assertIn("assets/001.png", z.namelist())
            for member in ("template.json", "manifest.json"):
                self.assertNotIn("原图", z.read(member).decode())
        result = load_layout(packs.install_pack(self.pack, self.folder))
        self.assertEqual(result.fx.midi_events, scene.fx.midi_events)
        self.assertEqual(result.composition[0].image, "")
        self.assertFalse(result.composition[1].visible)
        self.assertTrue(Path(result.composition[1].image).is_file())

    def test_video_and_image_with_same_stem(self):
        video = self.image.with_suffix(".mp4")
        subprocess.run([find_ffmpeg(), "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "color=red:size=64x48:duration=0.5", "-c:v", "libx264", str(video)],
                       timeout=25, check=True)
        scene = theme_preset()
        scene.composition = [make("background", "video", image=str(video), media_zoom=1.5),
                             make("image", "fit", image=str(self.image))]
        packs.export_pack(scene, self.pack, name="预览")
        self.assertEqual(packs.inspect_pack(self.pack).assets, 2)
        restored = load_layout(packs.install_pack(self.pack, self.folder))
        self.assertEqual(restored.composition[0].media_zoom, 1.5)
        self.assertEqual(Path(restored.composition[0].image).read_bytes(), video.read_bytes())
        self.assertEqual(Path(restored.composition[1].image).read_bytes(), self.image.read_bytes())

    def test_declared_template_integrity_and_manifest(self):
        manifest = {"format": "krystallized.template.pack", "format_version": 1,
                    "template": "template.json", "name": "CON", "author": "KrysForge"}
        self.write({"manifest.json": manifest, "template.json": self.data})
        path = packs.install_pack(self.pack, self.folder)
        self.assertEqual(path.name, "_CON.json")
        for bad in ({"format_version": 2}, {"template": "../template.json"}, {"assets": ["/file.png"]},
                    {"preview": "../photo.png"}, {"checksums": {"template.json": "wrong"}}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.write({"manifest.json": manifest | bad, "template.json": self.data})
                packs.inspect_pack(self.pack)

    def test_rejects_external_media_before_layout_decoder(self):
        self.data["fx"]["background"] = "image"
        for raw in ("../原图.png", r"..\原图.png", str(self.image), r"C:\原图.png",
                    "//server/cover.png", "~/原图.png", "missing.png", "file:stream.png"):
            with self.subTest(raw=raw):
                for node in ("scene", "layer"):
                    data = dict(self.data)
                    if node == "scene":
                        data["fx"] = dict(self.data["fx"], image=raw)
                    else:
                        data.update(version=4, composition=[{"kind": "image", "image": raw}])
                    self.write({"template.json": data, "原图.png": self.image.read_bytes()})
                    with patch.object(packs, "load_layout") as read_layout, self.assertRaises(ValueError):
                        packs.install_pack(self.pack, self.folder)
                    read_layout.assert_not_called()
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_rejects_ambiguous_unsafe_or_oversize_members(self):
        link = ZipInfo("symbol.png")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        for extra in ({"B.json": self.data}, {"a.png": b"", "A.PNG": b""},
                      {"../other.png": b""}, {"C:/other.png": b""}, {link: b"elsewhere"},
                      {"CON.png": b""}, {"script.py": b""}):
            with self.subTest(extra=list(extra)), self.assertRaises(ValueError):
                self.write({"template.json": self.data} | extra)
                packs.inspect_pack(self.pack)
        self.write({"template.json": self.data})
        for limit in ("_FILE_LIMIT", "_TOTAL_LIMIT", "_ZIP_LIMIT"):
            with patch.object(packs, limit, 10), self.assertRaises(ValueError):
                packs.inspect_pack(self.pack)

    def test_final_publish_failure_and_name_collision_never_clobber_old_files(self):
        self.data["fx"].update(background="image", image="a.png")
        self.write({"template.json": self.data, "a.png": self.image.read_bytes(),
                    "preview.png": self.image.read_bytes()})
        original = packs.install_pack(self.pack, self.folder)
        self.assertEqual(original.name, "样例.json")

        def snapshot():
            return {p: p.read_bytes() if p.is_file() else None for p in self.folder.rglob("*")}

        before = snapshot()
        publish = packs._publish

        def fail(source, destination):
            if destination.suffix == ".json":
                raise OSError("disk full")
            publish(source, destination)

        with patch.object(packs, "_publish", side_effect=fail), self.assertRaises(OSError):
            packs.install_pack(self.pack, self.folder)
        self.assertEqual(before, snapshot())
        path = packs.install_pack(self.pack, self.folder)
        self.assertEqual(path.name, "样例 (2).json")
        self.assertNotEqual(load_layout(original).fx.image, load_layout(path).fx.image)
        after = snapshot()
        self.assertTrue(all(after[p] == data for p, data in before.items()))

    def test_concurrent_install_does_not_replace_another_writer(self):
        self.write({"template.json": self.data, "preview.png": self.image.read_bytes()})
        publish = packs._publish
        winner = self.folder / "样例.json"

        def race(source, destination):
            if destination == winner:
                winner.write_bytes(b"other writer")
            publish(source, destination)

        with patch.object(packs, "_publish", side_effect=race), self.assertRaises(FileExistsError):
            packs.install_pack(self.pack, self.folder)
        self.assertEqual(list(self.folder.iterdir()), [winner])
        self.assertEqual(winner.read_bytes(), b"other writer")

    def test_failed_export_preserves_output(self):
        scene = theme_preset("prism")
        scene.fx.background, scene.fx.image = "image", str(self.image)
        self.pack.write_bytes(b"previous")
        existing = set(self.root.iterdir())
        for limit in ("_ZIP_LIMIT", "_FILE_LIMIT", "_TOTAL_LIMIT"):
            with patch.object(packs, limit, 1), self.assertRaises(ValueError):
                packs.export_pack(scene, self.pack, name="试用")
            self.assertEqual(self.pack.read_bytes(), b"previous")
            self.assertEqual(set(self.root.iterdir()), existing)
        # The serializer accepts this partial object, but the editor cannot
        # reopen it. Even this late failure must leave the previous ZIP intact.
        scene.layers.pop("title")
        with self.assertRaises(ValueError):
            packs.export_pack(scene, self.pack, name="试用")
        self.assertEqual(self.pack.read_bytes(), b"previous")
        self.assertEqual(set(self.root.iterdir()), existing)
