"""
glass.py — The frosted glass every widget is made of.

Widgets lie on the desktop, so what is behind them is the wallpaper. Each
screen's wallpaper is blurred and tinted once at a quarter of its size; a
widget's surface is then a quick crop of that. Moving wallpapers (Wallpaper
Engine, Lively) can't be read, and then the surface is plain.
"""
from __future__ import annotations

import ctypes
import os
from ctypes import wintypes

from PIL import Image, ImageColor, ImageDraw, ImageEnhance, ImageFilter, ImageOps

RADIUS = 20             # corners of every widget, times its scale
SCALE = 4               # the blurred copy is this much smaller
BLUR = 10               # in the small copy's pixels
CLEAR_BLUR = 0.8        # the same for clear glass: shapes stay visible, fine detail doesn't disturb text
_MOVING = {"wallpaper32.exe", "wallpaper64.exe", "lively.exe", "livelywpf.exe", "lively.ui.winui.exe"}

_screens: list = []     # [((left, top, right, bottom), {"dark": image, ...})], each look made when it is first needed
_plain: list = []        # the same screens, as they are: [(rect, image)]
_signature = None
_bright = [-1, False]    # the version it was measured for, and the answer
version = 0             # goes up whenever the wallpaper changes


# ── Reading the wallpaper ──────────────────────────────────

class _GUID(ctypes.Structure):
    _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]


def _guid(text: str) -> _GUID:
    import uuid
    return _GUID.from_buffer_copy(uuid.UUID(text).bytes_le)


def _desktop():
    """(position, background colour, [(monitor rect, image path)]) from Windows."""
    ole = ctypes.OleDLL("ole32")
    ole.CoTaskMemFree.argtypes, ole.CoTaskMemFree.restype = [ctypes.c_void_p], None
    try:
        ole.CoInitialize(None)
    except OSError:
        pass                                            # already set up another way
    me = ctypes.c_void_p()
    ole.CoCreateInstance(ctypes.byref(_guid("{C2CF3110-460E-4fc1-B9D0-8A1C0C9CC4BD}")), None, 0x17,
                         ctypes.byref(_guid("{B92B56A9-8B55-4E14-9A89-0199BBB6F93B}")), ctypes.byref(me))
    table = ctypes.cast(me, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents

    def call(index, *args):
        types = [type(a) if isinstance(a, ctypes._SimpleCData) else ctypes.c_void_p for a in args]
        return ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *types)(table[index])(me, *args)

    def text(index, *args):
        out = ctypes.c_void_p()
        call(index, *args, ctypes.byref(out))
        value = ctypes.wstring_at(out) if out else ""
        ole.CoTaskMemFree(out)
        return value

    try:
        count, position, colour = wintypes.UINT(), ctypes.c_int(), wintypes.DWORD()
        call(6, ctypes.byref(count))
        call(9, ctypes.byref(colour))
        call(11, ctypes.byref(position))
        monitors = []
        for i in range(count.value):
            try:
                name = text(5, wintypes.UINT(i))
                rect = wintypes.RECT()
                call(7, ctypes.c_wchar_p(name), ctypes.byref(rect))
                if rect.right > rect.left:
                    monitors.append(((rect.left, rect.top, rect.right, rect.bottom),
                                     text(4, ctypes.c_wchar_p(name))))
            except OSError:
                continue                                # a monitor that is switched off
        c = colour.value
        return position.value, (c & 255, c >> 8 & 255, c >> 16 & 255), monitors
    finally:
        ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(table[2])(me)


def _is_moving() -> bool:
    try:
        import psutil
        return any((p.info["name"] or "").lower() in _MOVING for p in psutil.process_iter(["name"]))
    except Exception:
        return False


def _place(path: str, rect, position: int, colour, span) -> Image.Image:
    """The wallpaper as one screen shows it, at 1/SCALE of its size."""
    w, h = (max(1, (rect[2] - rect[0]) // SCALE), max(1, (rect[3] - rect[1]) // SCALE))
    out = Image.new("RGB", (w, h), colour)
    if not path or not os.path.isfile(path):
        return out
    with Image.open(path) as source:
        full = source.size
        if position not in (0, 1):
            source.draft("RGB", (w * 2, h * 2))         # decodes big JPEGs quickly
        picture = source.convert("RGB")
    how = Image.Resampling.BILINEAR
    if position == 2:                                   # stretch
        return picture.resize((w, h), how)
    if position == 3:                                   # fit
        inner = ImageOps.contain(picture, (w, h), how)
        out.paste(inner, ((w - inner.width) // 2, (h - inner.height) // 2))
        return out
    if position in (0, 1):                              # centre, tile
        size = max(1, full[0] // SCALE), max(1, full[1] // SCALE)
        inner = picture.resize(size, how, reducing_gap=2.0)
        if position == 0:
            out.paste(inner, ((w - size[0]) // 2, (h - size[1]) // 2))
        else:
            for x in range(0, w, size[0]):
                for y in range(0, h, size[1]):
                    out.paste(inner, (x, y))
        return out
    if position == 5:                                   # one picture over all screens
        whole = ImageOps.fit(picture, ((span[2] - span[0]) // SCALE, (span[3] - span[1]) // SCALE), how)
        x, y = (rect[0] - span[0]) // SCALE, (rect[1] - span[1]) // SCALE
        return whole.crop((x, y, x + w, y + h))
    return ImageOps.fit(picture, (w, h), how)           # fill


def _tint(image: Image.Image) -> dict:
    """The dark and light glass. Bright spots are held back in the dark one
    (and dark spots in the light one), so text always stays readable."""
    def dark(base):
        return [round(base * 0.58 + 0.42 * v * (1 - 0.45 * v / 255)) for v in range(256)]
    def light(base):
        return [round(base * 0.88 + 0.12 * v) for v in range(256)]
    return {"dark": image.point(dark(24) + dark(25) + dark(32)),
            "light": image.point(light(248) + light(249) + light(252))}


def _clear(image: Image.Image, light: bool) -> Image.Image:
    """See-through glass: the wallpaper itself, with bright parts held back so
    white text stays readable. For dark text it is the other way around."""
    curve = [round(12 + 0.92 * v * (1 - 0.54 * v / 255)) for v in range(256)]
    if light:
        curve = [255 - v for v in reversed(curve)]
    soft = ImageEnhance.Color(image.filter(ImageFilter.GaussianBlur(CLEAR_BLUR))).enhance(1.2)
    return soft.point(curve * 3)


def _make(image: Image.Image, look: str) -> Image.Image:
    """One look of a screen's wallpaper."""
    if look.startswith("clear"):
        return _clear(image, look.endswith("light"))
    soft = image.filter(ImageFilter.GaussianBlur(BLUR))
    return _tint(ImageEnhance.Color(soft).enhance(1.35))[look]


def _look(t) -> str:
    from desktop_widgets.theme import is_light
    return ("clear " if t.clear else "") + ("light" if is_light(t) else "dark")


def refresh() -> bool:
    """Look at the wallpaper again; True when the glass changed."""
    global _screens, _plain, _signature, version
    try:
        position, colour, monitors = _desktop()
        stamps = []
        for _rect, path in monitors:
            try:
                stamps.append(os.stat(path).st_mtime_ns if path else 0)
            except OSError:
                stamps.append(None)
        moving = _is_moving()
        signature = (position, colour, tuple(monitors), tuple(stamps), moving)
        if signature == _signature:
            return False
        _signature = signature
        screens, plain = [], []
        if not moving:
            rects = [m[0] for m in monitors]
            span = (min(r[0] for r in rects), min(r[1] for r in rects),
                    max(r[2] for r in rects), max(r[3] for r in rects)) if rects else (0, 0, 1, 1)
            for rect, path in monitors:
                plain.append((rect, _place(path, rect, position, colour, span)))
                screens.append((rect, {}))
        _screens, _plain = screens, plain
    except Exception as exc:                            # never let the backdrop stop a widget
        print(f"[glass] {exc}")
        if _signature == "failed":
            return False
        _screens, _plain, _signature = [], [], "failed"
    version += 1
    return True


# ── Surfaces ───────────────────────────────────────────────

def active() -> bool:
    if _signature is None:
        refresh()
    return bool(_screens)


def is_bright() -> bool:
    """Whether the wallpaper is so bright that clear glass needs dark text."""
    active()
    if _bright[0] != version:
        levels = [image.convert("L").resize((1, 1), Image.Resampling.BOX).getpixel((0, 0)) for _rect, image in _plain]
        _bright[:] = [version, bool(levels) and sum(levels) / len(levels) > 150]
    return _bright[1]


def monitors() -> list:
    """(left, top, right, bottom) of every screen with a readable wallpaper."""
    active()
    return [rect for rect, _image in _plain]


def wallpaper(rect, size, t) -> Image.Image:
    """A small copy of the wallpaper on one screen; a calm colour if it can't be read."""
    from desktop_widgets.theme import is_light, mix
    active()
    image = next((image for r, image in _plain if r == tuple(rect)), None)
    if image is None:
        return Image.new("RGB", size, mix(t.bg, "#3a6ea5", 0.22 if is_light(t) else 0.3))
    return image.resize(size, Image.Resampling.LANCZOS)


def surface(x: int, y: int, w: int, h: int, t) -> Image.Image:
    """The glass for a window at this spot (RGB, square corners)."""
    w, h = max(1, int(w)), max(1, int(h))
    if not active():
        return Image.new("RGB", (w, h), t.bg)
    cx, cy = x + w / 2, y + h / 2
    def away(screen):
        l, top, r, b = screen[0]
        return max(l - cx, 0, cx - r) + max(top - cy, 0, cy - b)
    rect, looks = min(_screens, key=away)
    look = _look(t)
    if look not in looks:
        looks[look] = _make(next(image for r, image in _plain if r == rect), look)
    image = looks[look]
    bw, bh = min(image.width, w / SCALE), min(image.height, h / SCALE)
    bx = max(0.0, min(image.width - bw, (x - rect[0]) / SCALE))
    by = max(0.0, min(image.height - bh, (y - rect[1]) / SCALE))
    return image.resize((w, h), Image.Resampling.BILINEAR, box=(bx, by, bx + bw, by + bh))


def behind(x: int, y: int, w: int, h: int) -> str | None:
    """The average colour of the wallpaper at this spot; None if it can't be read."""
    active()
    for (left, top, right, bottom), image in _plain:
        if left <= x + w / 2 < right and top <= y + h / 2 < bottom:
            box = (x - left) // SCALE, (y - top) // SCALE
            part = image.crop((*box, box[0] + max(1, w // SCALE), box[1] + max(1, h // SCALE)))
            return "#%02x%02x%02x" % part.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
    return None


_frames: dict = {}


def _frame(w: int, h: int, r: int, look: str):
    """(shape mask, fine light edge) for a surface of this size."""
    key = (w, h, r, look)
    if key not in _frames:
        k, r = 3, round(r, 2)
        mask = Image.new("L", (w * k, h * k))
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=r * k, fill=255)
        ring = Image.new("L", (w * k, h * k))
        ImageDraw.Draw(ring).rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=r * k,
                                               outline={"light": 150, "dark": 34, "clear dark": 90, "clear light": 170}[look], width=k)
        edge = Image.new("RGBA", (w, h), (255, 255, 255, 0))
        edge.putalpha(ring.reduce(k))
        if len(_frames) > 40:
            _frames.clear()
        _frames[key] = (mask.reduce(k), edge)
    return _frames[key]


def outline(w: int, h: int, r: float, t):
    """(shape mask, fine light edge) of glass in these colours."""
    return _frame(w, h, r, _look(t))


def cut(image: Image.Image, t, r: float = RADIUS) -> Image.Image:
    """Clear the corners again after something was drawn over them."""
    from desktop_widgets.theme import CHROMA
    mask, _edge = _frame(image.width, image.height, r, _look(t))
    image.paste(ImageColor.getrgb(CHROMA) + (255,), (0, 0), mask.point(lambda a: 0 if a >= 128 else 255))
    return image


def finish(image: Image.Image, t, r: float = RADIUS) -> Image.Image:
    """Round the corners, add the light edge and make the outside see-through."""
    from desktop_widgets.ui.drawing import key_out
    mask, edge = _frame(image.width, image.height, r, _look(t))
    out = image.convert("RGBA")
    out.alpha_composite(edge)
    out.putalpha(mask)
    return key_out(out)
