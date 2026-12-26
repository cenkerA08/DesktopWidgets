"""dragging.py — Moving a widget with the mouse.

The widget follows the mouse exactly and clicks softly into place near a good
spot (services/snapping.py). Mouse movements only say where to go: the widget
is drawn at most once per frame, however many of them come in. The lines are
windows just as large as the line itself, so they cost next to nothing.
"""
from __future__ import annotations

import math
import time

from PIL import Image, ImageColor, ImageDraw

from desktop_widgets.services import snapping
from desktop_widgets.services.screens import area_for, clamp
from desktop_widgets.theme import MARGIN
from desktop_widgets.ui import motion
from desktop_widgets.ui.glass import RADIUS
from desktop_widgets.ui.layered import LayeredWindow
from desktop_widgets.ui.scaled import px

FRAME = 0.007           # seconds
SOFT = 0.04             # how quickly it slides into place
FAST = 1600             # design pixels per second: passing by, nothing grabs


def _line_image(length: int, hole: int, upright: bool, color: str, k: float) -> Image.Image:
    """A slim line with round ends, and a hint of dark around it so it shows on
    any wallpaper. With a hole it is two: one before and one after the widget."""
    if hole:
        part = _line_image((length - hole) // 2 - round(6 * k), 0, True, color, k)
        out = Image.new("RGBA", (part.width, length), (0, 0, 0, 0))
        out.paste(part, (0, 0))
        out.paste(part, (0, length - part.height))
        return out if upright else out.transpose(Image.Transpose.ROTATE_90)
    n, wide = 4, max(2, round(2 * k)) + 2
    end = Image.new("RGBA", (wide * n, 2 * wide * n), (0, 0, 0, 0))
    d = ImageDraw.Draw(end)
    d.rounded_rectangle((0, 0, end.width - 1, end.height - 1), radius=end.width / 2, fill=(0, 0, 0, 70))
    d.rounded_rectangle((n, n, end.width - 1 - n, end.height - 1 - n), radius=end.width / 2 - n,
                        fill=ImageColor.getrgb(color) + (255,))
    end = end.reduce(n)
    out = end.crop((0, wide, wide, wide + 1)).resize((wide, max(2 * wide, length)))
    out.paste(end.crop((0, 0, wide, wide)), (0, 0))
    out.paste(end.crop((0, wide, wide, 2 * wide)), (0, out.height - wide))
    return out if upright else out.transpose(Image.Transpose.ROTATE_90)


def _spot_image(w: int, h: int, color: str, k: float) -> Image.Image:
    """Where the widget will land, when that is not where it is held."""
    n, rgb = 2, ImageColor.getrgb(color)
    image = Image.new("RGBA", (w * n, h * n), rgb + (0,))
    ImageDraw.Draw(image).rounded_rectangle((0, 0, w * n - 1, h * n - 1), radius=RADIUS * k * n, fill=rgb + (38,),
                                            outline=rgb + (190,), width=max(1, round(1.5 * k * n)))
    return image.reduce(n)


class _Mark:
    """A line or the landing spot: drawn again only when its size changes."""

    def __init__(self, root, draw) -> None:
        self.window = LayeredWindow(root, 0, 0, 1, 1, click_through=True)
        self.draw, self.size, self.image, self.visible = draw, None, None, False

    def show(self, x: int, y: int, size) -> None:
        if size == self.size and self.visible:
            self.window.move(x, y)
            return
        if size != self.size:
            self.size, self.image = size, self.draw(size)
        self.visible = True
        self.window.show(self.image, x, y)

    def hide(self) -> None:
        if self.visible:
            self.visible = False
            self.window.show(self.image, opacity=0)


class Drag:
    def __init__(self, widget) -> None:
        self.widget, self.win, self.k = widget, widget.win, widget.k
        self.grip = px(widget._px * self.k), px(widget._py * self.k)
        self.held = (None, None)                # the spot it clicked to, on each axis
        self.behind = [0.0, 0.0]                # still to slide, right after it clicked or let go
        self.pointer = self._before = None
        self.at = self.land = None              # where it is (or slides to), and where it would end up
        self._time = 0.0
        self._job = None
        self._others: dict = {}
        self._marks: dict = {}                  # "v", "h" and "spot"
        self._closed = False
        motion.dragging = True
        motion._fine_timer(True)

    # ── Following the mouse ────────────────────────────────

    def to(self, x: int, y: int) -> None:
        self.pointer = x, y
        if self._job is None:
            wait = FRAME - (time.perf_counter() - self._time)
            if wait <= 0:
                self.frame()
            else:
                self._job = self.win.after(math.ceil(wait * 1000), self.frame)

    def frame(self) -> None:
        self._job = None
        now = time.perf_counter()
        passed, self._time = min(0.05, now - self._time), now
        fast = self._before is not None and math.dist(self.pointer, self._before) > FAST * self.k * passed
        self._before = self.pointer
        area = self._place(grab=not fast)
        fade = math.exp(-passed / SOFT) if motion.enabled() else 0
        self.behind = [b * fade if abs(b * fade) >= 0.6 else 0.0 for b in self.behind]
        self.win.geometry(f"+{round(self.at[0] + self.behind[0])}+{round(self.at[1] + self.behind[1])}")
        self._show(area)
        self.win.update_idletasks()             # move now: Tk waits until nothing animates otherwise
        if self._closed:
            return
        if fast or any(self.behind):            # the mouse may stand still now: finish it
            self._job = self.win.after(math.ceil(FRAME * 1000), self.frame)

    def _place(self, grab: bool = True):
        w, h = self.widget.size_px
        area = area_for(self.win, *self.pointer)
        free = clamp(self.pointer[0] - self.grip[0], self.pointer[1] - self.grip[1], w, h, area,
                     margin=px(MARGIN * self.k))
        held = (None, None)
        if self.widget.MAGNETIC:
            held = snapping.snap(*free, w, h, self.others(area), area, self.k, self.held)
            if not grab:                        # keep what it has, take nothing new
                held = tuple(new if new == old else None for new, old in zip(held, self.held))
        for i in (0, 1):
            if held[i] != self.held[i]:         # go on from where it is instead of jumping
                old, new = (free[i] if spot is None else spot for spot in (self.held[i], held[i]))
                self.behind[i] += old - new
        self.held = held
        self.at = tuple(f if spot is None else spot for f, spot in zip(free, held))
        self.land = self.widget._landing(*self.at, area)
        return area

    def others(self, area) -> list:
        if area not in self._others:
            self._others[area] = self.widget._monitor_rects(area)
        return self._others[area]

    def end(self) -> tuple[int, int]:
        """Let go: the spot it was held at."""
        self._place()
        self.close()
        return self.at

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        motion.dragging = False
        if self._job is not None:
            self.win.after_cancel(self._job)
        for mark in self._marks.values():
            mark.window.destroy()
        motion._fine_timer(False)

    # ── Lines ──────────────────────────────────────────────

    def _show(self, area) -> None:
        w, h = self.widget.size_px
        moved = self.land[:2] != self.at            # (x, y), and the size there when it changes
        lines = {} if moved else snapping.lines(*self.at, w, h, self.others(area), area, self.k,
                                                [spot is not None for spot in self.held])
        half = max(2, round(2 * self.k)) // 2 + 1
        color = self.widget._theme().accent
        for way in ("v", "h"):
            line = lines.get(way)
            spot = line and ((line[0] - half, line[1]) if way == "v" else (line[1], line[0] - half))
            self._mark(way, spot, line and (line[2] - line[1], line[3]),
                       lambda size, way=way: _line_image(*size, way == "v", color, self.k))
        self._mark("spot", self.land[:2] if moved else None, self.land[2:] or (w, h), lambda size: _spot_image(*size, color, self.k))

    def _mark(self, name, spot, size, draw) -> None:
        mark = self._marks.get(name)
        if spot:
            if mark is None:
                mark = self._marks[name] = _Mark(self.widget.mgr.root, draw)
            mark.show(*spot, size)
        elif mark:
            mark.hide()
