"""Windows with real per-pixel transparency (UpdateLayeredWindow).

Tk's -transparentcolor can only hide one exact colour, so soft edges get dark
fringes. A layered window shows a PIL RGBA image as-is: glows, shadows and
antialiased edges blend straight onto whatever is behind it (the wallpaper).
Used for the widgets' soft shadows and the New Year fireworks.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import tkinter as tk

from PIL import Image

# Private library handles: setting argtypes/restype on ctypes.windll.user32 would
# change them for every other module (it broke the drag-and-drop window hook).
user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")

GWL_EXSTYLE = -20
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80000, 0x20, 0x80, 0x08000000
ULW_ALPHA, AC_SRC_OVER, AC_SRC_ALPHA = 2, 0, 1


class _BLEND(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG),
                ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]


user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.GetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.UpdateLayeredWindow.argtypes = [wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT), ctypes.POINTER(wt.SIZE),
                                       wt.HDC, ctypes.POINTER(wt.POINT), wt.COLORREF,
                                       ctypes.POINTER(_BLEND), wt.DWORD]
gdi32.CreateDIBSection.restype = wt.HBITMAP
gdi32.CreateDIBSection.argtypes = [wt.HDC, ctypes.c_void_p, wt.UINT, ctypes.POINTER(ctypes.c_void_p),
                                   wt.HANDLE, wt.DWORD]
gdi32.SelectObject.restype = wt.HGDIOBJ
gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
gdi32.CreateCompatibleDC.restype = wt.HDC
gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wt.HDC]
user32.GetDC.restype = wt.HDC
user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]


class LayeredWindow:
    """A borderless window that displays an RGBA image with per-pixel alpha."""

    def __init__(self, root, x: int, y: int, width: int, height: int,
                 click_through: bool = False, topmost: bool = True):
        self.x, self.y, self.w, self.h = x, y, width, height
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", topmost)
        self.win.geometry(f"{width}x{height}+{x}+{y}")
        self.win.withdraw()                     # nothing is shown until the first frame
        self.win.update_idletasks()
        self.hwnd = user32.GetParent(self.win.winfo_id()) or self.win.winfo_id()
        style = user32.GetWindowLongPtrW(self.hwnd, GWL_EXSTYLE)
        style |= WS_EX_LAYERED | WS_EX_TOOLWINDOW
        if click_through:
            style |= WS_EX_TRANSPARENT | WS_EX_NOACTIVATE
        user32.SetWindowLongPtrW(self.hwnd, GWL_EXSTYLE, style)
        self._mem = gdi32.CreateCompatibleDC(None)
        self._bitmap = None
        self._bits = None
        self._size = None
        self._shown = False

    def _ensure_bitmap(self, w: int, h: int):
        if self._size == (w, h):
            return
        if self._bitmap:
            gdi32.DeleteObject(self._bitmap)
        header = _BITMAPINFOHEADER(ctypes.sizeof(_BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        self._bitmap = gdi32.CreateDIBSection(self._mem, ctypes.byref(header), 0, ctypes.byref(bits), None, 0)
        gdi32.SelectObject(self._mem, self._bitmap)
        self._bits, self._size = bits, (w, h)

    def show(self, image: Image.Image, x: int | None = None, y: int | None = None, opacity: int = 255):
        """Put `image` (RGBA) on screen at (x, y); opacity fades the whole window."""
        if x is not None:
            self.x, self.y = x, y
        w, h = image.size
        # Windows wants premultiplied BGRA.
        self.show_bytes(image.convert("RGBa").tobytes("raw", "BGRa"), w, h, opacity)

    def show_bytes(self, data: bytes, w: int, h: int, opacity: int = 255):
        """Like show(), for a frame that is already premultiplied BGRA (e.g. made
        on a background thread)."""
        self._ensure_bitmap(w, h)
        ctypes.memmove(self._bits, data, len(data))
        if not self._shown:
            self.win.deiconify()
            self._shown = True
        screen = user32.GetDC(None)
        blend = _BLEND(AC_SRC_OVER, 0, max(0, min(255, int(opacity))), AC_SRC_ALPHA)
        user32.UpdateLayeredWindow(self.hwnd, screen, ctypes.byref(wt.POINT(self.x, self.y)),
                                   ctypes.byref(wt.SIZE(w, h)), self._mem,
                                   ctypes.byref(wt.POINT(0, 0)), 0, ctypes.byref(blend), ULW_ALPHA)
        user32.ReleaseDC(None, screen)

    def move(self, x: int, y: int):
        """Move without re-sending the image."""
        self.x, self.y = x, y
        if self._shown:
            user32.SetWindowPos(self.hwnd, None, x, y, 0, 0, 0x0001 | 0x0004 | 0x0010)   # NOSIZE|NOZORDER|NOACTIVATE

    def destroy(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        if self._bitmap:
            gdi32.DeleteObject(self._bitmap)
            self._bitmap = None
        if self._mem:
            gdi32.DeleteDC(self._mem)
            self._mem = None
