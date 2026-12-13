"""主编辑器中央页中的内嵌模板工坊。

Windows 下把 KrysForge 的 Tk 窗口设置为当前 Qt 容器的 WS_CHILD，
因此工坊出现在主窗口内部，而不是另开顶层窗口。
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

from krystallized.studio_widgets import ACCENT, BG, INK, MUTED, button, label, layout, row, rule

SW_HIDE = 0
SW_SHOW = 5


def _child_windows(parent: int) -> list[int]:
    if sys.platform != "win32" or not parent:
        return []
    result: list[int] = []
    user32 = ctypes.windll.user32
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    @callback_type
    def callback(hwnd, _lparam):
        result.append(int(hwnd))
        return True

    try:
        user32.EnumChildWindows(parent, callback, 0)
    except Exception:
        return []
    return result


class WorkshopPanel(QWidget):
    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.root = Path(__file__).resolve().parent.parent
        self.process: subprocess.Popen | None = None
        self.log_handle = None
        self.log_path: Path | None = None
        self.blank = True
        self.template: Path | None = None
        self.setStyleSheet(f"QWidget{{background:{BG};}}")

        outer = layout(self, pad=(24, 16, 24, 18), gap=10)
        head = row(gap=10)
        outer.addLayout(head)
        head.addWidget(label("模板工坊", INK, 24, 700))
        self.status = label("内嵌在主编辑器内", MUTED, 12)
        head.addWidget(self.status)
        head.addStretch()
        head.addWidget(button("重新启动", self.restart, "repeat", kind="quiet", height=32))
        head.addWidget(button("返回编辑器", self.host.show_editor, "", kind="quiet", height=32))
        outer.addWidget(rule())

        self.surface = QWidget()
        self.surface.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
        self.surface.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.surface.setStyleSheet("background:#0b0f16;")
        surface_layout = QVBoxLayout(self.surface)
        surface_layout.setContentsMargins(0, 0, 0, 0)
        self.placeholder = QLabel("正在内嵌启动模板工坊…")
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.placeholder.setStyleSheet("color:#8c97ab;font-size:14px;background:#0b0f16;")
        surface_layout.addWidget(self.placeholder)
        outer.addWidget(self.surface, 1)

        self.poll = QTimer(self)
        self.poll.setInterval(700)
        self.poll.timeout.connect(self._watch)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.stop)

    # ------------------------------------------------------------------
    def showEvent(self, event):
        super().showEvent(event)
        self._native_visible(True)

    def hideEvent(self, event):
        self._native_visible(False)
        super().hideEvent(event)

    def closeEvent(self, event):
        self.stop()
        super().closeEvent(event)

    def _native_visible(self, visible: bool):
        if sys.platform != "win32":
            return
        try:
            parent = int(self.surface.winId())
        except Exception:
            return
        for hwnd in _child_windows(parent):
            try:
                ctypes.windll.user32.ShowWindow(hwnd, SW_SHOW if visible else SW_HIDE)
            except Exception:
                pass

    # ------------------------------------------------------------------
    def start(self, blank: bool = False, template: Path | str | None = None):
        requested_template = Path(template) if template else None
        requested_blank = bool(blank) or requested_template is None
        if (self.process is not None and self.process.poll() is None
                and self.blank == requested_blank
                and self.template == requested_template):
            self.show()
            self._native_visible(True)
            self.status.setText("内嵌运行中")
            return
        self.stop()
        self.blank = requested_blank
        self.template = requested_template
        self.placeholder.setText("正在内嵌启动模板工坊…")
        self.placeholder.show()
        self.status.setText("正在启动…")
        self.show()
        QTimer.singleShot(80, self._launch)

    def restart(self):
        self.stop()
        self.start(blank=self.blank, template=self.template)

    def _launch(self):
        if self.process is not None and self.process.poll() is None:
            return
        if sys.platform != "win32":
            self.placeholder.setText("当前系统不支持把 Tk 工坊嵌入 Qt 主窗口。")
            self.status.setText("无法内嵌")
            return
        try:
            parent = int(self.surface.winId())
        except Exception:
            parent = 0
        if not parent:
            self.placeholder.setText("等待主窗口容器…")
            QTimer.singleShot(200, self._launch)
            return
        command = [sys.executable, "-m", "krysforge", "studio",
                   "--embed-handle", str(parent)]
        if self.template is not None:
            command.append(str(self.template))
        else:
            command.extend(["--starter", "blank"])
        env = os.environ.copy()
        env["KRYSTALLIZED_SRC"] = str(self.root)
        env.setdefault("PYTHONUTF8", "1")
        current = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = str(self.root) + (os.pathsep + current if current else "")
        self.log_path = Path(tempfile.gettempdir()) / f"krysforge-embed-{os.getpid()}.log"
        try:
            self.log_handle = open(self.log_path, "w", encoding="utf-8", errors="replace")
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self.process = subprocess.Popen(
                command, cwd=str(self.root), env=env,
                stdout=self.log_handle, stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL, creationflags=flags,
            )
        except Exception as exc:
            self.placeholder.setText(f"模板工坊启动失败：{exc}")
            self.status.setText("启动失败")
            if self.log_handle is not None:
                self.log_handle.close()
                self.log_handle = None
            return
        self.status.setText("已内嵌启动，正在载入界面…")
        self.poll.start()
        QTimer.singleShot(1100, self._settled)

    def _settled(self):
        if self.process is not None and self.process.poll() is None:
            self.placeholder.hide()
            self.status.setText("内嵌运行中")
            self._native_visible(True)
        else:
            self._failed()

    def _failed(self):
        detail = ""
        if self.log_path and self.log_path.is_file():
            try:
                detail = self.log_path.read_text(encoding="utf-8", errors="replace")[-1200:]
            except OSError:
                detail = ""
        self.placeholder.setText("模板工坊启动失败。\n" + (detail or "请查看运行日志。"))
        self.placeholder.show()
        self.status.setText("启动失败")

    def _watch(self):
        if self.process is None:
            self.poll.stop()
            return
        code = self.process.poll()
        if code is not None:
            self.poll.stop()
            self._failed()

    def stop(self):
        self.poll.stop()
        process, self.process = self.process, None
        if process is not None and process.poll() is None:
            try:
                process.terminate()
                process.wait(timeout=2)
            except Exception:
                try:
                    process.kill()
                except Exception:
                    pass
        if self.log_handle is not None:
            try:
                self.log_handle.close()
            except Exception:
                pass
            self.log_handle = None
        for hwnd in _child_windows(int(self.surface.winId())) if sys.platform == "win32" else []:
            try:
                ctypes.windll.user32.ShowWindow(hwnd, SW_HIDE)
            except Exception:
                pass
