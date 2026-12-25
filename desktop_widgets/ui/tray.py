"""tray.py — the app's icon in the corner of the taskbar, as sharp as it gets."""
from __future__ import annotations

import ctypes
import sys
from pathlib import Path

import pystray
from pystray._util import win32

SM_CXSMICON = 49


def icon_path() -> Path:
    base = Path(getattr(sys, "_MEIPASS", "") or Path(__file__).resolve().parents[2])
    return base / "desktop_widgets" / "assets" / "icon.ico"


def icon_size() -> int:
    """How large the taskbar draws its small icons: 16, or more on a scaled screen."""
    try:
        user32 = ctypes.windll.user32
        bar = user32.FindWindowW("Shell_TrayWnd", None)
        dpi = user32.GetDpiForWindow(bar) if bar else 0
        return user32.GetSystemMetricsForDpi(SM_CXSMICON, dpi or user32.GetDpiForSystem()) or 16
    except (AttributeError, OSError):           # an older Windows
        return 16


class TrayIcon(pystray.Icon):
    """pystray loads a 32-pixel icon, which Windows then squeezes into 16: blurry.
    This one loads the picture drawn for the size it is shown at."""

    def _assert_icon_handle(self):
        if self._icon_handle:
            return
        size = icon_size()
        try:
            self._icon_handle = win32.LoadImage(None, str(icon_path()), win32.IMAGE_ICON, size, size,
                                                win32.LR_LOADFROMFILE)
        except OSError:
            super()._assert_icon_handle()
