"""Installed as app/launch.py, run by the portable Windows GUI launcher."""
from __future__ import annotations

import ctypes
import io
import os
from pathlib import Path
import sys
import tempfile
import traceback


def _notice(message: str, icon: int) -> None:
    ctypes.windll.user32.MessageBoxW(None, message, "KrystallizeD Audio", icon)


def run() -> int:
    root = Path(__file__).resolve().parent
    # pythonw -I deliberately excludes the working directory and user site.
    # Import only the app adjacent to this file and its private runtime.
    sys.path.insert(0, str(root))
    runtime = root.parent / "runtime"
    libraries = runtime / "Lib" / "site-packages"
    binary = next((libraries / "imageio_ffmpeg" / "binaries").glob("ffmpeg*.exe"), None)
    if not binary:
        raise FileNotFoundError("内置 FFmpeg 缺失，请恢复完整的 runtime 文件夹。")
    os.environ.setdefault("KRYSTALLIZED_FFMPEG", str(binary))
    if sys.platform == "win32":
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("KrystallizeD.Audio.Studio")
    # A windowed executable has no console streams. Keep diagnostics for CLI
    # failures while allowing third-party libraries to write to stdout/stderr.
    if sys.stdout is None:
        sys.stdout = io.StringIO()
    if sys.stderr is None:
        sys.stderr = io.StringIO()
    if sys.stdin is None:
        sys.stdin = open(os.devnull, encoding="utf-8")

    args = sys.argv[1:]
    if args and args[0] in {"demo", "preview", "export", "--help", "-h"}:
        from krystallized.__main__ import main

        try:
            code = main()
        except SystemExit as exc:
            code = int(exc.code or 0)
        stream = sys.stderr if code else sys.stdout
        if code or "--help" in args or "-h" in args:
            if isinstance(stream, io.StringIO):
                _notice(stream.getvalue()[-2500:], 0x10 if code else 0x40)
        return code

    from PIL import ImageFile
    from krystallized.studio import launch

    ImageFile.MAXBLOCK = max(ImageFile.MAXBLOCK, 1920 * 1080 * 3)
    if args and args[0] == "gui":
        args = args[1:]
    launch(Path(args[0]) if args else None)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(run())
    except Exception as error:
        message = f"启动失败。{error}"
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".log",
                                             prefix="KrystallizeD-", delete=False) as log:
                traceback.print_exc(file=log)
            message += f"\n\n诊断记录已保存至\n{log.name}"
        except OSError:
            pass
        _notice(message+"\n\n请确认启动器与 app、runtime 两个文件夹放在一起。", 0x10)
        raise SystemExit(1)
