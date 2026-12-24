"""Soft drop shadows under widgets.

A widget window can only be fully see-through or fully solid (colour key), so
it can't draw its own soft shadow. Each widget gets a small companion window
instead: per-pixel alpha (layered.py), click-through, kept at the very bottom
of the desktop (below all widgets, so a shadow never darkens a neighbour),
following its widget as it moves, resizes, fades, hides and closes.
"""
from __future__ import annotations

import tkinter as tk

from PIL import Image, ImageDraw, ImageFilter

from desktop_widgets.ui.scaled import scale_of, size_of

PAD = 22          # room around the widget for the shadow (all of these times its scale)
DROP = 6          # the light comes from above
BLUR = 12
_slices: dict = {}


def _nine_slice(r: float, strength: int, k: float) -> Image.Image:
    """A small blurred card; stretched to any size without blurring again."""
    key = (r, strength, k)
    if key not in _slices:
        pad, drop = round(PAD * k), round(DROP * k)
        side = 2 * pad + 2 * round(r) + 8
        mask = Image.new("L", (side, side))
        ImageDraw.Draw(mask).rounded_rectangle((pad, pad + drop, side - pad, side - pad + drop),
                                               radius=r + 2, fill=strength)
        mask = mask.filter(ImageFilter.GaussianBlur(BLUR * k))
        _slices[key] = mask
    return _slices[key]


def shadow_image(w: int, h: int, r: float, strength: int = 70, k: float = 1.0) -> Image.Image:
    """RGBA shadow for a widget of w x h pixels, with PAD * k around it."""
    small, pad = _nine_slice(r, strength, k), round(PAD * k)
    side, c = small.width, small.width // 2
    W, H = w + 2 * pad, h + 2 * pad
    mask = Image.new("L", (W, H))
    def part(box, size, at):
        if size[0] > 0 and size[1] > 0:
            mask.paste(small.crop(box).resize(size, Image.Resampling.BILINEAR), at)
    # Corners as they are; edges and middle stretched from a 1 px strip.
    part((0, 0, c, c), (c, c), (0, 0))
    part((c, 0, c + 1, c), (W - 2 * c, c), (c, 0))
    part((side - c, 0, side, c), (c, c), (W - c, 0))
    part((0, c, c, c + 1), (c, H - 2 * c), (0, c))
    part((c, c, c + 1, c + 1), (W - 2 * c, H - 2 * c), (c, c))
    part((side - c, c, side, c + 1), (c, H - 2 * c), (W - c, c))
    part((0, side - c, c, side), (c, c), (0, H - c))
    part((c, side - c, c + 1, side), (W - 2 * c, c), (c, H - c))
    part((side - c, side - c, side, side), (c, c), (W - c, H - c))
    image = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    image.putalpha(mask)
    return image


class WidgetShadow:
    """The shadow window of one widget."""

    def __init__(self, widget):
        from desktop_widgets.ui.layered import LayeredWindow
        self.widget = widget
        self.window = LayeredWindow(widget.mgr.root, 0, 0, 1, 1, click_through=True, topmost=False)
        self._size = None
        self._image = None
        self._opacity = 255
        self._shown = True
        self._job = None
        win = widget.win
        win.bind("<Configure>", lambda e: self.sync(), add="+")
        win.bind("<Unmap>", lambda e: self.hide(), add="+")
        win.bind("<Map>", lambda e: self.show(), add="+")
        win.bind("<Destroy>", lambda e: self.destroy() if e.widget is win else None, add="+")
        self.sync()

    def _geometry(self):
        win = self.widget.win
        return win.winfo_rootx(), win.winfo_rooty(), *size_of(win)

    def sync(self) -> None:
        """Follow the widget: same place, same size."""
        if self.window is None:
            return
        try:
            x, y, w, h = self._geometry()
        except tk.TclError:
            return
        if w < 4 or h < 4:
            return
        from desktop_widgets.ui.glass import RADIUS
        k = scale_of(self.widget.win)
        r, pad = RADIUS * k, round(PAD * k)
        dark = sum(int(self.widget._theme().bg.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)) < 384
        size = (w, h, r, dark, k)
        if size != self._size:
            self._size = size
            self._image = shadow_image(w, h, r, 95 if dark else 60, k)
            self.window.show(self._image, x - pad, y - pad, self._opacity if self._shown else 0)
            self.lower()
        else:
            self.window.move(x - pad, y - pad)

    def set_opacity(self, alpha: float) -> None:
        """Fade with the widget (appear / vanish)."""
        self._opacity = max(0, min(255, round(255 * alpha)))
        if self.window is not None and self._image is not None and self._shown:
            self.window.show(self._image, opacity=self._opacity)

    def hide(self) -> None:
        self._shown = False
        if self.window is not None and self._image is not None:
            self.window.show(self._image, opacity=0)

    def show(self) -> None:
        self._shown = True
        self._size = None
        self.sync()

    def lower(self) -> None:
        """Below every widget (HWND_BOTTOM), so it never darkens a neighbour."""
        if self.window is None:
            return
        try:
            import ctypes
            ctypes.windll.user32.SetWindowPos(self.window.hwnd, 1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
        except Exception:
            pass

    def destroy(self) -> None:
        if self.window is not None:
            self.window.destroy()
            self.window = None
