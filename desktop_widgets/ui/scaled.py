"""scaled.py — tkinter in design units.

Every size in this app is written for a 1920 x 1080 screen. On a 1440p or 4K
screen those pixels are smaller, so each window gets a scale of its own
(services/screens.py) and is drawn that much larger, sharply.

Import this module as `tk`: Toplevel(root, scale=k) makes a scaled window, and
everything inside it takes, reports and receives design units. Three things
stay in real pixels: where a window is on the screen (geometry's +x+y,
winfo_x, x_root), pictures (render them for scale_of(widget)), and windows
without a scale.
"""
from __future__ import annotations

import math
import tkinter as _tk
import tkinter.font as _tkfont
from tkinter import *                       # noqa: F401,F403  StringVar, TclError, Event…


def __getattr__(name):                      # tk.messagebox and the like
    return getattr(_tk, name)


def px(value: float) -> int:
    """A size or place in whole pixels, rounded the way Tk rounds."""
    return math.floor(value + 0.5)


def scale_of(widget) -> float:
    """The scale of the window this widget is in."""
    while widget is not None:
        k = widget.__dict__.get("_dw_scale")
        if k is not None:
            return k
        if isinstance(widget, (_tk.Toplevel, _tk.Tk)):
            return 1.0
        widget = widget.master
    return 1.0


def set_scale(window, k: float) -> None:
    """Give a window another scale (it moved to another screen). Draw it again after this."""
    window._dw_scale = k


def size_of(window) -> tuple[int, int]:
    """A window's size in real pixels."""
    return _tk.Misc.winfo_width(window), _tk.Misc.winfo_height(window)


def font_at(font, k: float):
    """A (family, size, …) font at a scale. Sizes in points are for a normal
    96 dpi screen: Windows' own scaling is already part of k."""
    if not isinstance(font, (tuple, list)) or len(font) < 2:
        return font
    size = font[1]
    pixels = -size if size < 0 else size * 96 / 72
    return (font[0], -max(1, px(pixels * k)), *font[2:])


class Font:
    """Measures text in design units, as it will look at a scale."""

    def __init__(self, widget, font, scale: float | None = None):
        self.k = scale_of(widget) if scale is None else scale
        self._font = _tkfont.Font(root=widget, font=font_at(font, self.k))

    def measure(self, text: str) -> int:
        return math.ceil(self._font.measure(text) / self.k)

    @property
    def height(self) -> int:
        return math.ceil(self._font.metrics("linespace") / self.k)


# ── Options ────────────────────────────────────────────────

_LENGTHS = {"bd", "borderwidth", "highlightthickness", "padx", "pady", "ipadx", "ipady", "wraplength", "insertwidth",
            "spacing1", "spacing2", "spacing3", "lmargin1", "lmargin2", "x", "y"}
_BOX = _LENGTHS | {"width", "height"}       # for labels and text fields these count letters


def _length(value, k):
    if isinstance(value, (tuple, list)):
        return tuple(_length(v, k) for v in value)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return value
    out = px(value * k)
    return out if out or not value else (1 if value > 0 else -1)


def _options(options: dict, k: float, names: set) -> dict:
    if not options:
        return options
    out = {}
    for key, value in options.items():
        name = key.rstrip("_")
        if name == "font":
            value = font_at(value, k)
        elif k != 1 and name in names:
            value = _length(value, k)
        elif k != 1 and name == "scrollregion" and isinstance(value, (tuple, list)):
            value = tuple(px(v * k) for v in value)
        out[key] = value
    return out


class _Scaled:
    _names = _LENGTHS

    def __init__(self, master=None, cnf=None, **kw):
        k = scale_of(master)
        super().__init__(master, **_options({**(cnf or {}), **kw}, k, self._names))

    def configure(self, cnf=None, **kw):
        if isinstance(cnf, dict):
            cnf = _options(cnf, scale_of(self), self._names)
        return super().configure(cnf, **_options(kw, scale_of(self), self._names))
    config = configure

    def cget(self, key):
        value = super().cget(key)
        k = scale_of(self)
        if k != 1 and key in self._names and key in ("width", "height"):
            return round(float(str(value)) / k)
        return value

    # Placing in the parent
    def pack_configure(self, cnf={}, **kw):
        super().pack_configure(cnf, **_options(kw, scale_of(self), _BOX))
    pack = pack_configure

    def grid_configure(self, cnf={}, **kw):
        super().grid_configure(cnf, **_options(kw, scale_of(self), _BOX))
    grid = grid_configure

    def place_configure(self, cnf={}, **kw):
        super().place_configure(cnf, **_options(kw, scale_of(self), _BOX))
    place = place_configure

    # Sizes
    def winfo_width(self):
        return round(super().winfo_width() / scale_of(self))

    def winfo_height(self):
        return round(super().winfo_height() / scale_of(self))

    def winfo_reqwidth(self):
        return math.ceil(super().winfo_reqwidth() / scale_of(self))

    def winfo_reqheight(self):
        return math.ceil(super().winfo_reqheight() / scale_of(self))

    # Events
    def _substitute(self, *args):
        found = super()._substitute(*args)
        k = scale_of(self)
        if k != 1 and len(found) == 1 and isinstance(found[0], _tk.Event):
            e = found[0]
            for name, how in (("x", math.floor), ("y", math.floor), ("width", round), ("height", round)):
                value = getattr(e, name, None)
                if isinstance(value, int):
                    setattr(e, name, how(value / k))
        return found


class Frame(_Scaled, _tk.Frame):
    _names = _BOX


class Label(_Scaled, _tk.Label):
    pass


class Entry(_Scaled, _tk.Entry):
    pass


class Text(_Scaled, _tk.Text):
    def tag_configure(self, tagName, cnf=None, **kw):
        return super().tag_configure(tagName, cnf, **_options(kw, scale_of(self), _LENGTHS))
    tag_config = tag_configure


class Toplevel(_Scaled, _tk.Toplevel):
    _names = _BOX

    def __init__(self, master=None, scale: float = 1.0, **kw):
        self._dw_scale = scale
        _tk.Toplevel.__init__(self, master, **_options(kw, scale, _BOX))

    def wm_geometry(self, newGeometry=None):
        """The size is in design units, the place in screen pixels."""
        k = self._dw_scale
        if newGeometry and k != 1 and newGeometry[0].isdigit():
            size, plus, place = newGeometry.partition("+")
            w, h = size.split("x")
            newGeometry = f"{px(int(w) * k)}x{px(int(h) * k)}{plus}{place}"
        return super().wm_geometry(newGeometry)
    geometry = wm_geometry

    def wm_minsize(self, width=None, height=None):
        k = self._dw_scale
        return super().wm_minsize(width and px(width * k), height and px(height * k))
    minsize = wm_minsize


class Canvas(_Scaled, _tk.Canvas):
    _names = _BOX

    def _create(self, itemType, args, kw):
        k = scale_of(self)
        args = _tk._flatten(args)
        if args and isinstance(args[-1], dict):
            kw, args = {**args[-1], **kw}, args[:-1]
        if k != 1:                          # pictures on whole pixels, so they stay sharp
            args = [px(v * k) if itemType == "image" else v * k for v in args]
        return super()._create(itemType, tuple(args), _options(kw, k, _BOX))

    def itemconfigure(self, tagOrId, cnf=None, **kw):
        return super().itemconfigure(tagOrId, cnf, **_options(kw, scale_of(self), _BOX))
    itemconfig = itemconfigure

    def coords(self, *args):
        k = scale_of(self)
        if k == 1:
            return super().coords(*args)
        args = _tk._flatten(args)
        if len(args) > 1:
            return super().coords(args[0], *[v * k for v in args[1:]])
        return [v / k for v in super().coords(*args)]

    def move(self, item, dx, dy):
        k = scale_of(self)
        super().move(item, dx * k, dy * k)

    def bbox(self, *args):
        box, k = super().bbox(*args), scale_of(self)
        return box if box is None or k == 1 else tuple(v / k for v in box)

    def canvasx(self, screenx, gridspacing=None):
        k = scale_of(self)
        return super().canvasx(screenx * k, gridspacing) / k

    def canvasy(self, screeny, gridspacing=None):
        k = scale_of(self)
        return super().canvasy(screeny * k, gridspacing) / k
