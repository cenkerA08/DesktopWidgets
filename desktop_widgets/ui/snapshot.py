"""snapshot.py — A small, live picture of the desktop with your widgets on it.

Only this app's own windows are read (PrintWindow), never the screen.
"""
from __future__ import annotations

import ctypes
import tkinter as tk
from ctypes import wintypes

from PIL import Image, ImageChops, ImageColor, ImageDraw

from desktop_widgets.theme import CHROMA
from desktop_widgets.ui import glass
from desktop_widgets.ui.scaled import scale_of, size_of

PW_RENDERFULLCONTENT = 2


class _Header(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG),
                ("planes", wintypes.WORD), ("bits", wintypes.WORD), ("compression", wintypes.DWORD),
                ("rest", wintypes.DWORD * 5)]


def _api():
    user, gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    handle, integer = ctypes.c_void_p, ctypes.c_int
    for call, result, arguments in (
            (user.GetAncestor, handle, [handle, wintypes.UINT]),
            (user.GetDC, handle, [handle]),
            (user.ReleaseDC, integer, [handle, handle]),
            (user.PrintWindow, integer, [handle, handle, wintypes.UINT]),
            (gdi.CreateCompatibleDC, handle, [handle]),
            (gdi.CreateDIBSection, handle, [handle, handle, wintypes.UINT, ctypes.POINTER(handle), handle,
                                            wintypes.DWORD]),
            (gdi.SelectObject, handle, [handle, handle]),
            (gdi.DeleteObject, integer, [handle]),
            (gdi.DeleteDC, integer, [handle])):
        call.restype, call.argtypes = result, arguments
    return user, gdi


def grab(win) -> Image.Image | None:
    """What one of our windows shows (RGB, in screen pixels)."""
    w, h = size_of(win)
    if w < 2 or h < 2:
        return None
    user, gdi = _api()
    screen = user.GetDC(None)
    dc = gdi.CreateCompatibleDC(screen)
    bits = ctypes.c_void_p()
    bitmap = gdi.CreateDIBSection(dc, ctypes.byref(_Header(40, w, -h, 1, 32)), 0, ctypes.byref(bits), None, 0)
    try:
        if not bitmap:
            return None
        before = gdi.SelectObject(dc, bitmap)
        done = user.PrintWindow(user.GetAncestor(win.winfo_id(), 2), dc, PW_RENDERFULLCONTENT)
        image = Image.frombuffer("RGB", (w, h), ctypes.string_at(bits, w * h * 4), "raw", "BGRX", 0, 1)
        gdi.SelectObject(dc, before)
        return image if done else None
    finally:
        if bitmap:
            gdi.DeleteObject(bitmap)
        gdi.DeleteDC(dc)
        user.ReleaseDC(None, screen)


def desktop(mgr, screen: tuple, width: int, height: int, t, seen: dict | None = None, only=None) -> Image.Image:
    """The screen (left, top, right, bottom) with its widgets, at width x height.
    seen: remembers how every widget looked; with `only`, just that one is
    looked at again and the others are as they were."""
    seen = {} if seen is None else seen
    left, top, right, bottom = screen
    f = width / (right - left)
    picture = glass.wallpaper(screen, (width, height), t)
    parts = [(w.win, w.rect(), glass.RADIUS) for w in mgr.all_widgets()]
    for win, (x, y, w, h), radius in parts:
        if x + w <= left or x >= right or y + h <= top or y >= bottom:
            continue
        size = max(1, round(w * f)), max(1, round(h * f))
        at = round((x - left) * f), round((y - top) * f)
        known = seen.get(win)
        if only is not None and win is not only and known and known[0].size == size:
            picture.paste(known[0], at, known[1])
            continue
        try:
            shown = grab(win)
        except (tk.TclError, OSError):
            shown = None
        small = shown.resize(size, Image.Resampling.BOX) if shown else Image.new("RGB", size, t.bg)
        mask = Image.new("L", (size[0] * 4, size[1] * 4))
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, size[0] * 4 - 1, size[1] * 4 - 1),
                                               radius=(radius * scale_of(win) + 1) * f * 4, fill=255)
        mask = mask.reduce(4)
        if shown:                                       # see-through parts (black here) stay wallpaper
            gone = ImageChops.difference(shown, Image.new("RGB", shown.size, ImageColor.getrgb(CHROMA)))
            r, g, b = (band.point(lambda v: 255 if v > 3 else 0) for band in gone.split())
            there = ImageChops.lighter(ImageChops.lighter(r, g), b)
            mask = ImageChops.multiply(mask, there.resize(size, Image.Resampling.BOX))
        seen[win] = small, mask
        picture.paste(small, at, mask)
    if mgr.tray_bar:
        (x, y, w, h), bar = mgr.tray_bar.rect(), mgr.tray_bar.image
        if left <= x < right and top <= y < bottom:
            small = bar.resize((max(1, round(w * f)), max(1, round(h * f))), Image.Resampling.BOX)
            picture.paste(small, (round((x - left) * f), round((y - top) * f)), small)
    return picture
