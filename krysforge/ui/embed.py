"""把 KrysForge 的 Tk 窗口嵌入主编辑器的原生窗口句柄。

只在 Windows 上启用。主程序传入 Qt 容器的 HWND，Tk 窗口会成为它的
WS_CHILD 子窗口，因此不再以独立顶层窗口出现。
"""
from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

GWL_STYLE = -16
WS_CHILD = 0x40000000
WS_POPUP = 0x80000000
WS_CAPTION = 0x00C00000
WS_THICKFRAME = 0x00040000
WS_MINIMIZEBOX = 0x00020000
WS_MAXIMIZEBOX = 0x00010000
WS_SYSMENU = 0x00080000
WS_CLIPCHILDREN = 0x02000000
GA_ROOT = 2
SWP_NOZORDER = 0x0004
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
SW_SHOW = 5


class _Rect(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


def _user32():
    if sys.platform != "win32":
        return None
    user32 = ctypes.windll.user32
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetParent.argtypes = [wintypes.HWND]
    user32.GetParent.restype = wintypes.HWND
    user32.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
    user32.SetParent.restype = wintypes.HWND
    user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    wintypes.UINT]
    user32.SetWindowPos.restype = wintypes.BOOL
    user32.MoveWindow.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, wintypes.BOOL]
    user32.MoveWindow.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(_Rect)]
    user32.GetClientRect.restype = wintypes.BOOL
    return user32


def _client_size(user32, hwnd):
    rect = _Rect()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
        return 0, 0
    return max(1, rect.right - rect.left), max(1, rect.bottom - rect.top)


def attach(root, parent_handle: int) -> bool:
    """把已创建的 Tk root 嵌入 parent_handle。成功返回 True。"""
    user32 = _user32()
    if user32 is None or not parent_handle:
        return False
    try:
        root.update_idletasks()
        root.update_idletasks()
        root.overrideredirect(True)
        root.update_idletasks()
        client = root.winfo_id()
        hwnd = user32.GetAncestor(client, GA_ROOT) or client
        if not user32.IsWindow(parent_handle):
            return False
        root.withdraw()
        if not user32.SetParent(hwnd, parent_handle):
            # SetParent 返回旧父窗口；旧父为 0 时也可能成功，继续检查样式。
            pass
        style = user32.GetWindowLongPtrW(hwnd, GWL_STYLE)
        style &= ~(WS_POPUP | WS_CAPTION | WS_THICKFRAME | WS_SYSMENU
                   | WS_MINIMIZEBOX | WS_MAXIMIZEBOX)
        style |= WS_CHILD | WS_CLIPCHILDREN
        user32.SetWindowLongPtrW(hwnd, GWL_STYLE, style)
        width, height = _client_size(user32, parent_handle)
        user32.SetWindowPos(hwnd, 0, 0, 0, width, height,
                            SWP_NOZORDER | SWP_FRAMECHANGED | SWP_SHOWWINDOW)
        user32.MoveWindow(hwnd, 0, 0, width, height, True)
        root.geometry(f"{width}x{height}+0+0")
        user32.ShowWindow(hwnd, SW_SHOW)
        root.deiconify()
        root.update_idletasks()

        def follow():
            try:
                if not root.winfo_exists():
                    return
                if not user32.IsWindow(parent_handle):
                    root.destroy()
                    return
                width, height = _client_size(user32, parent_handle)
                if width > 1 and height > 1:
                    root.geometry(f"{width}x{height}+0+0")
                    user32.MoveWindow(hwnd, 0, 0, width, height, True)
                root.after(140, follow)
            except Exception:
                try:
                    root.destroy()
                except Exception:
                    pass

        root.after(140, follow)
        return True
    except Exception:
        try:
            root.deiconify()
        except Exception:
            pass
        return False


