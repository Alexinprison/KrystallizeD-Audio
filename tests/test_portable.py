"""Fast packaging checks without downloading a compiler or Windows runtime."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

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
        (self.root / "examples" / "快速上手.md").write_text(
            "[示例](Demo%20Track.wav)", encoding="utf-8")
        title = f"# {build_windows.PRODUCT} {build_windows.VERSION} 使用说明"
        guide = f"{title}\n\n双击 `{build_windows.EXE}`。\n"
        (self.root / "README.md").write_text(
            guide + "\n<!-- end-windows-guide -->\n开发说明", encoding="utf-8")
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
