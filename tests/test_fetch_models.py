"""Exercise model installation without a live network or real weights."""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import URLError

from tools import fetch_models as models


def signature(data):
    return len(data), hashlib.sha256(data).hexdigest()


class PublishedModelsTests(unittest.TestCase):
    def test_only_beat_detection_models_are_distributed(self):
        self.assertEqual(set(models.MODELS), {"beat_this_small0.onnx", "logmel.onnx"})


class FetchModelsTests(unittest.TestCase):
    def setUp(self):
        build = Path(__file__).resolve().parents[1] / "build"
        build.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=build, prefix="test-models-")
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "模型"
        self.path = self.folder / "test.onnx"
        self.data = b"valid weights"
        for key, value in (("MODEL_DIR", self.folder), ("BLOCK", 4),
                           ("MODELS", {self.path.name: signature(self.data)})):
            stub = patch.object(models, key, value)
            stub.start()
            self.addCleanup(stub.stop)
        request = patch.object(models, "urlopen")
        self.open = request.start()
        self.addCleanup(request.stop)
        sleep = patch.object(models.time, "sleep")
        self.sleep = sleep.start()
        self.addCleanup(sleep.stop)

    def cli(self, *args):
        with patch("sys.argv", ["fetch_models.py", *args]), redirect_stderr(io.StringIO()) as error, \
                redirect_stdout(io.StringIO()) as progress:
            code = models.main()
        return code, error.getvalue(), progress.getvalue()

    def test_check_is_offline_and_rejects_corruption_of_same_size(self):
        code, error, _ = self.cli("--check")
        self.assertEqual(code, 1)
        self.assertIn(self.path.name, error)
        self.assertFalse(self.folder.exists())
        self.folder.mkdir()
        self.path.write_bytes(b"x"*len(self.data))
        self.assertEqual(self.cli("--check")[0], 1)
        self.path.write_bytes(self.data)
        self.assertEqual(self.cli("--check")[0], 0)
        self.open.assert_not_called()

    def test_downloads_only_missing_or_invalid_files_then_reuses_them(self):
        self.folder.mkdir()
        private = self.folder / "user.onnx"
        private.write_bytes(b"user data")
        ready = self.folder / "cached.onnx"
        ready.write_bytes(b"ready")
        models.MODELS[ready.name] = signature(b"ready")
        self.path.write_bytes(b"version https://git-lfs.github.com/spec/v1")
        self.open.side_effect = [URLError("offline"), io.BytesIO(self.data)]
        code, _, progress = self.cli()
        self.assertEqual(code, 0)
        self.assertIn("100%", progress)
        self.sleep.assert_called_once()
        self.assertEqual(self.path.read_bytes(), self.data)
        self.assertEqual(self.cli()[0], 0)
        self.assertEqual(self.open.call_count, 2)
        self.open.assert_called_with(f"{models.BASE_URL}/{self.path.name}", timeout=60)
        models.check_models(self.folder)
        self.assertEqual(private.read_bytes(), b"user data")

    def test_bad_responses_never_replace_the_existing_file(self):
        self.folder.mkdir()
        self.path.write_bytes(b"original")
        for bad in (b"short", self.data+b"extra", b"x"*len(self.data)):
            with self.subTest(bad=bad):
                self.open.reset_mock()
                self.open.side_effect = lambda *args, **kwargs: io.BytesIO(bad)
                code, error, _ = self.cli()
                self.assertEqual(code, 1)
                self.assertIn(self.path.name, error)
                self.assertEqual(self.open.call_count, models.ATTEMPTS)
                self.assertEqual(self.path.read_bytes(), b"original")
                self.assertEqual(list(self.folder.iterdir()), [self.path])

    def test_cancelled_download_removes_partial_file(self):
        stream = self.open.return_value.__enter__.return_value
        stream.read.side_effect = [b"part", KeyboardInterrupt()]
        with self.assertRaises(KeyboardInterrupt):
            self.cli()
        self.assertEqual(list(self.folder.iterdir()), [])
        self.sleep.assert_not_called()
