"""Fast packaging checks without downloading a compiler or Windows runtime."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tools import build_launcher, build_windows


class PortableTests(unittest.TestCase):
    def setUp(self):
        build = build_windows.ROOT / "build"
        build.mkdir(exist_ok=True)
        work = tempfile.TemporaryDirectory(dir=build, prefix="test-portable-")
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.out = self.root / "发行 目录"

    def test_preserves_existing_release(self):
        self.out.mkdir()
        file = self.out / "自定义模板.json"
        file.write_bytes(b"{}")
        with self.assertRaises(FileExistsError):
            build_windows.build(self.out)
        self.assertEqual(file.read_bytes(), b"{}")

    def test_failed_build_discards_only_its_own_workspace(self):
        app = self.root / "krystallized"
        app.mkdir()
        (app / "__init__.py").write_text('__version__ = "1.2.3"', encoding="utf-8")
        existing = self.root / "build" / "other-work"
        existing.mkdir(parents=True)
        with patch.object(build_launcher, "ROOT", self.root), \
                patch.object(build_launcher, "_compiler", side_effect=OSError("offline")), \
                self.assertRaisesRegex(OSError, "offline"):
            build_launcher.build(self.out / build_windows.EXE)
        self.assertEqual(list(existing.parent.iterdir()), [existing])
        self.assertFalse(self.out.exists())

    def test_rejects_invalid_executable(self):
        path = self.root / build_windows.EXE
        path.write_bytes(b"MZ")
        with self.assertRaisesRegex(RuntimeError, "Windows x64"):
            build_launcher.verify_launcher(path)
        with path.open("wb") as stream:
            stream.truncate(1024 * 1024)
        with self.assertRaisesRegex(RuntimeError, "1 MiB"):
            build_launcher.verify_launcher(path)

    def test_markdown_refresh_checks_links_and_excludes_developer_notes(self):
        (self.root / "examples").mkdir()
        (self.root / "docs").mkdir()
        (self.root / "examples" / "README.md").write_text(
            "[示例](Demo%20Track.wav)", encoding="utf-8")
        title = f"# {build_windows.PRODUCT} {build_windows.VERSION} 使用说明"
        guide = f"{title}\n\n双击 `{build_windows.EXE}`。\n"
        (self.root / "docs/windows.md").write_text(guide, encoding="utf-8")
        (self.root / "README.md").write_text("开发说明", encoding="utf-8")
        (self.out / "examples").mkdir(parents=True)
        (self.out / build_windows.EXE).touch()
        dest = self.out / "README.md"
        dest.write_bytes(b"previous")
        with patch.object(build_windows, "ROOT", self.root):
            with self.assertRaises(FileNotFoundError):
                build_windows.build(self.out, readme_only=True)
            self.assertEqual(dest.read_bytes(), b"previous")
            (self.out / "examples" / "Demo Track.wav").touch()
            self.assertEqual(build_windows.build(self.out, readme_only=True), dest)
            self.assertEqual(dest.read_text(encoding="utf-8"), guide)
            with patch.object(build_windows, "VERSION", "0"):
                with self.assertRaises(ValueError):
                    build_windows.windows_guide()

    def test_lfs_pointer_stops_build_before_compilation(self):
        models = self.root / "krystallized/models"
        models.mkdir(parents=True)
        (models / "beat_this_small0.onnx").write_text(
            "version https://git-lfs.github.com/spec/v1\n", encoding="utf-8")
        with patch.object(build_windows, "ROOT", self.root), self.assertRaisesRegex(ValueError, "tools/fetch_models"):
            build_windows.check_models()

    def test_build_omits_local_models_and_renamed_copies(self):
        package = self.root / "krystallized"
        for folder in ("models", "assets", "fonts"):
            (package / folder).mkdir(parents=True)
        for name in build_windows.MODEL_FILES:
            (package / "models" / name).touch()
        for name in build_windows.ASSETS:
            (package / "assets" / name).touch()
        private = ["models/htdemucs_ft_drums_fp16weights.onnx", "models/renamed.bin",
                   "models/personal.onnx.part", "assets/Drums.ONNX", "custom.onnx"]
        for name in private:
            (package / name).write_bytes(b"private model")
        with patch.object(build_windows, "ROOT", self.root):
            build_windows.copy_application(self.out)
        out = self.out / "app/krystallized"
        for name in private:
            self.assertFalse((out / name).exists())
            self.assertEqual((package / name).read_bytes(), b"private model")
        self.assertEqual({p.name for p in (out / "models").iterdir()},
                         {"beat_this_small0.onnx", "logmel.onnx", "beat-this-LICENSE.txt", "README.md"})

    def test_zip_checks_models_including_unexpected_paths(self):
        path = self.root / "release.zip"
        top = f"{build_windows.PRODUCT} {build_windows.VERSION}/"
        models = build_windows.MODEL_DIR
        source = build_windows.ROOT / "krystallized/models"
        # Keep this test runnable in a fresh checkout without any downloaded weights.
        tiny = {name: name.encode() for name in build_windows.MODELS}
        pins = {name: (len(data), hashlib.sha256(data).hexdigest()) for name, data in tiny.items()}
        files = {models + name: data for name, data in tiny.items()}
        for name in ("README.md", "beat-this-LICENSE.txt"):
            files[models + name] = (source / name).read_bytes()

        def write(**changes):
            with ZipFile(path, "w") as archive:
                for name, data in {**files, **changes}.items():
                    archive.writestr(top + name, data)

        with patch.object(build_windows, "MODELS", pins):
            write()
            build_windows.check_zip(path)
            for name in (models + "unlisted.dat", "runtime/user.ONNX", "examples/backup.onnx",
                         models + "beat-this-LICENSE.txt", models + "logmel.onnx"):
                with self.subTest(name=name):
                    write(**{name: b"x" * len(files.get(name, b"private model"))})
                    with self.assertRaises(ValueError):
                        build_windows.check_zip(path)

    def test_fresh_source_maps_docs_and_renders_the_sample(self):
        from krystallized.demo import MUSIC, DRUMS
        from krystallized.template_pack import inspect_pack
        examples = self.out / "examples"
        assets = self.out / "app/krystallized/assets"
        assets.mkdir(parents=True)
        for audio in (MUSIC, DRUMS):
            self.assertTrue(audio.is_file())
            (assets / audio.name).touch()
        with patch.object(build_windows.subprocess, "run") as run:
            build_windows.prepare_examples(examples, None)
            run.assert_called_once()
            cmd = run.call_args.args[0]
            self.assertIn(examples / "Freestyle.mp4", cmd)
            self.assertIn(examples / "Remix.json", cmd)
            self.assertIn(MUSIC, cmd)
            self.assertEqual(cmd[cmd.index("--drum-track")+1], DRUMS)
            self.assertNotIn("--separate-drums", cmd)
            self.assertTrue((examples / "Camera.mid").is_file())
            self.assertTrue(run.call_args.kwargs["check"])
        (examples / "Freestyle.mp4").touch()
        info = inspect_pack(examples / build_windows.PACK)
        self.assertEqual(info.name, "暮雾")
        self.assertIsNotNone(info.preview)
        self.assertEqual(info.assets, 0)
        build_windows.write_guides(self.out)
        guide = (self.out / "README.md").read_text(encoding="utf-8")
        start = (examples / "快速上手.md").read_text(encoding="utf-8")
        self.assertIn("](examples/快速上手.md)", guide)
        self.assertIn("](examples/Freestyle.mp4)", guide)
        self.assertIn("](examples/camera.png)", guide)
        self.assertIn("](examples/trigger.png)", guide)
        self.assertIn("](app/krystallized/assets/Untitled.mp3)", guide)
        self.assertIn("](../app/krystallized/assets/drum.mp3)", start)
        self.assertIn("](../README.md)", start)
        self.assertIn("](Freestyle.mp4)", start)
        self.assertNotIn("<!-- sample -->", guide + start)
