"""tray_bar.py — Search, add a widget and settings, in a corner of the desktop.

Nothing is there until the mouse is in the corner; then three round buttons
come out of it. Search turns them into one line to type in, with what it finds
as icons at its end. No widget has to keep clear of it: with a widget in the
corner, the mouse has to rest in the very corner for a moment, and the buttons
come over the widget.

The window never moves or changes size, only the picture in it (layered.py):
where that is see-through, clicks go to the desktop or the widget there.
"""
from __future__ import annotations
import ctypes
import time
from ctypes import wintypes
from desktop_widgets.ui import scaled as tk
from typing import TYPE_CHECKING

from PIL import Image, ImageColor, ImageDraw

import desktop_widgets.config as config
from desktop_widgets import theme as th
from desktop_widgets.services.screens import area_for, corner_position, widget_scale
from desktop_widgets.ui import glass, motion
from desktop_widgets.ui.drawing import icon_glyph_image
from desktop_widgets.ui.finder import Finder
from desktop_widgets.ui.layered import LayeredWindow
from desktop_widgets.ui.motion import Spring
from desktop_widgets.utils import push_desktop

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

MARGIN = 24
ICON_SIZE = 16
NEAR = 96                   # the mouse is in the corner this close to it
TIGHT = 40                  # and this close when a widget is there
REST = 0.35                 # seconds in the corner before they come over a widget
AWAY = 0.35                 # seconds out of it before they go
HELLO = 1500, 5000          # after the start they show themselves, until someone found them
WATCH_MS = 90               # how often it looks where the mouse is
FRAME_MS = 8

_user = ctypes.WinDLL("user32")     # an own handle: argtypes on windll.user32 are shared by every module
_user.WindowFromPoint.argtypes, _user.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
_user.GetAncestor.argtypes, _user.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
_user.GetWindow.argtypes, _user.GetWindow.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
_user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
_user.GetAsyncKeyState.restype = ctypes.c_short


def _root(hwnd) -> int:
    return _user.GetAncestor(hwnd, 2) or 0


def _part(value: float, start: float, length: float) -> float:
    """0 to 1 while value goes through start..start + length, with soft ends."""
    t = max(0.0, min(1.0, (value - start) / length))
    return t * t * (3 - 2 * t)


class TrayBar:
    BUTTONS = ("settings", "add", "search")         # from the corner
    SIZE, GAP = 46, 8
    TALL = 3 * SIZE + 2 * GAP
    W, FOUND, CELL = th.units_w(2), 5, 42           # the line to search in: how many it shows, and how wide each is

    def __init__(self, mgr: "Manager") -> None:
        self.mgr = mgr
        self._hover = self._held = self.finder = None
        self._shown = Spring(0.0, 210, 1.0)         # the buttons are there
        self._line = Spring(0.0, 230, 1.0)          # they became the line to search in
        self._light = {key: Spring(0.0, 420, 1.0) for key in self.BUTTONS}   # under the mouse
        self._press = {key: Spring(0.0, 600, 0.8) for key in self.BUTTONS}   # held down
        self._job = None
        self._time = 0.0
        self._came = self._left = None              # when the mouse came into the corner, and left it
        self._used = False                          # something was opened: they go until the mouse comes back
        self._hello = False
        self.image = None                           # the three buttons as they are (RGBA), as large as rect()
        self.window = LayeredWindow(mgr.root, 0, 0, 1, 1, topmost=False)
        self.win = self.window.win
        self.win.configure(cursor="hand2")
        self.win.bind("<Motion>", lambda e: self._point(self._key_at(e.x / self.k, e.y / self.k)))
        self.win.bind("<Leave>", lambda e: self._point(None))
        self.win.bind("<ButtonPress-1>", lambda e: self._hold(self._key_at(e.x / self.k, e.y / self.k)))
        self.win.bind("<ButtonRelease-1>", lambda e: self._let_go(self._key_at(e.x / self.k, e.y / self.k)))
        self.win.bind("<MouseWheel>", lambda e: self.finder and self.finder.move(-1 if e.delta > 0 else 1))
        self.reposition()
        self._desktop_job = self.win.after(500, lambda: push_desktop(self.win.winfo_id()))
        self._watch_job = self.win.after(WATCH_MS, self._watch)
        self._hello_job = None
        if not mgr.data.get("corner_found"):
            self._hello_job = self.win.after(HELLO[0], self._say_hello)

    @property
    def k(self) -> float:
        return tk.scale_of(self.win)

    def rect(self) -> tuple[int, int, int, int]:
        """Where the buttons come."""
        return self.rect_in(self.corner)

    def rect_in(self, corner: str) -> tuple[int, int, int, int]:
        """Where they would come in another corner."""
        return self._spot(corner, self.SIZE)

    def _spot(self, corner, w) -> tuple[int, int, int, int]:
        w, h = tk.px(w * self.k), tk.px(self.TALL * self.k)
        return (*corner_position(self._area, w, h, corner, margin=tk.px(MARGIN * self.k)), w, h)

    def reposition(self) -> None:
        root = self.mgr.root
        self._area = area_for(root, 0, 0, root.winfo_screenwidth(), root.winfo_screenheight())
        tk.set_scale(self.win, widget_scale(self._area, self.mgr.data))
        self.corner = self.mgr.data.get("tray_corner", "bottom_right")
        x, y, w, h = self._full = self._spot(self.corner, self.W)
        self.win.geometry(f"{w}x{h}+{x}+{y}")
        self.redraw()

    # ── Coming and going ───────────────────────────────────

    def _say_hello(self) -> None:
        self._hello = True
        self._hello_job = self.win.after(HELLO[1], self._bye)

    def _bye(self) -> None:
        self._hello, self._hello_job = False, None

    def _distance(self, x, y) -> tuple[float, float]:
        """How far from the corner, sideways and up or down, in design units."""
        left, top, right, bottom = self._area
        return ((x - left if self.corner.endswith("left") else right - 1 - x) / self.k,
                (y - top if self.corner.startswith("top") else bottom - 1 - y) / self.k)

    def _below(self) -> list:
        """The widgets where the buttons come."""
        x, y, w, h = self.rect()
        return [widget for widget in self.mgr.all_widgets()
                if (r := widget.rect())[0] < x + w and x < r[0] + r[2] and r[1] < y + h and y < r[1] + r[3]]

    def _on_desktop(self, x, y) -> bool:
        """Nothing but the desktop, a widget or the buttons is under the mouse."""
        hwnd = _root(_user.WindowFromPoint(wintypes.POINT(x, y)))
        name = ctypes.create_unicode_buffer(64)
        _user.GetClassNameW(hwnd, name, 64)
        return (name.value in ("Progman", "WorkerW") or hwnd == _root(self.win.winfo_id())
                or any(hwnd == _root(w.win.winfo_id()) for w in self.mgr.all_widgets()))

    def _in_corner(self, x, y) -> bool:
        across, up = self._distance(x, y)
        if self._shown.target:                      # they stay while the mouse is around them
            inside = -MARGIN < across < MARGIN + self.SIZE + 20 and -MARGIN < up < MARGIN + self.TALL + 20
            return inside and self._on_desktop(x, y)
        if not (0 <= across < NEAR and 0 <= up < NEAR) or _user.GetAsyncKeyState(1) < 0:
            return False
        if self._below():
            if across >= TIGHT or up >= TIGHT:
                return False
        elif any(r[0] <= x < r[0] + r[2] and r[1] <= y < r[1] + r[3] for r in (w.rect() for w in self.mgr.all_widgets())):
            return False
        return self._on_desktop(x, y)

    def _watch(self) -> None:
        self._watch_job = self.win.after(WATCH_MS, self._watch)
        if self.finder is None:
            self._look(*self.mgr.root.winfo_pointerxy(), time.perf_counter())

    def _look(self, x, y, now) -> None:
        moving = any(w._mode for w in self.mgr.all_widgets())       # a widget is being dragged
        inside = not moving and self._in_corner(x, y)
        if not inside:
            self._came = self._used = None
            self._left = self._left or now
        else:
            self._came, self._left = self._came or now, None
        stay = (self._hello or getattr(self.mgr, "practice", None) is not None) and not moving
        if self._shown.target:
            if self._used or not (stay or inside or now - self._left < AWAY and not moving):
                self._show(False)
        elif stay or (inside and not self._used and (now - self._came >= REST or not self._below())):
            self._show(True)
        if inside and self._shown.target and not self._used and not self.mgr.data.get("corner_found"):
            self.mgr.data["corner_found"] = True
            config.save(self.mgr.data)

    def _show(self, on: bool) -> None:
        if on and self._shown.value == 0:
            self._line.snap(0.0)
            self._come_over(self._below())
        self._shown.target = 1.0 if on else 0.0
        if on:
            self._line.target = 0.0
        self._play()

    def _come_over(self, widgets) -> None:
        """In front of these widgets, but not of other apps."""
        me = _root(self.win.winfo_id())
        for widget in widgets:
            it = hwnd = _root(widget.win.winfo_id())
            while (hwnd := _user.GetWindow(hwnd, 3)) and hwnd != me:       # upwards from the widget
                pass
            if not hwnd:                                                   # not above it yet
                above = _user.GetWindow(it, 3)
                _user.SetWindowPos(me, above, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)

    # ── Search ─────────────────────────────────────────────

    def search(self) -> None:
        if self.finder is None:
            self.finder = Finder(self.mgr, self.win, self._refresh, self.end_search, self.FOUND)
            self._shown.target = self._line.target = 1.0
            self._hover = None
            for light in self._light.values():
                light.target = 0.0
            self.finder.take_focus()
            self._play()

    def end_search(self) -> None:
        """Away again. The buttons come back when the mouse leaves the corner and returns."""
        finder, self.finder = self.finder, None
        if finder is None:
            return
        self._last = self._words(finder)            # stays in the picture while it goes
        finder.done()
        self._used = True
        self._shown.target = 0.0
        push_desktop(self.win.winfo_id())
        self._play()

    def _refresh(self) -> None:
        if self.finder is not None and self._job is None:
            self._paint()

    # ── Buttons ────────────────────────────────────────────

    def _springs(self) -> list:
        return [self._shown, self._line, *self._light.values(), *self._press.values()]

    def _play(self) -> None:
        """Run until everything is where it should be."""
        if not motion.enabled():
            for spring in self._springs():
                spring.snap(spring.target)
            self._paint()
        elif self._job is None:
            motion._fine_timer(True)
            self._time = time.perf_counter() - FRAME_MS / 1000     # the first frame already moves
            self._frame()

    def _frame(self) -> None:
        now = time.perf_counter()
        passed, self._time = min(0.04, now - self._time), now
        moving = any([spring.step(passed) for spring in self._springs()])
        self._paint()
        if moving:
            spent = (time.perf_counter() - now) * 1000
            self._job = self.win.after(max(1, round(FRAME_MS - spent)), self._frame)
        else:
            self._job = None
            motion._fine_timer(False)

    def _point(self, key) -> None:
        if isinstance(key, int):
            self.finder.point(key)
            key = None
        if key != self._hover:
            self._hover = key
            for name, light in self._light.items():
                light.target = 1.0 if name == key else 0.0
            self._play()

    def _hold(self, key) -> None:
        self._held = key
        if key in self._press:
            self._press[key].target = 1.0
            self._play()

    def _let_go(self, key) -> None:
        held, self._held = self._held, None
        if held in self._press:
            self._press[held].target = 0.0
            self._play()
        if held is not None and key == held:
            self._click(key)

    def _click(self, key) -> None:
        if isinstance(key, int):
            self.finder.selected = key
            self.finder.open()
        elif key == "search":
            self.search()
        else:
            self._used = True                       # what opens may be over them
            self._show(False)
            {"add": self.mgr.show_add_picker, "settings": self.mgr.open_settings}[key]()

    def _middles(self) -> dict:
        """{button: (x, y) of its middle} in the picture, in design units."""
        x = self.SIZE / 2 if self.corner.endswith("left") else self.W - self.SIZE / 2
        ys = [self.SIZE / 2 + i * (self.SIZE + self.GAP) for i in range(3)]
        if self.corner.startswith("bottom"):
            ys = [self.TALL - y for y in ys]
        return {key: (x, y) for key, y in zip(self.BUTTONS, ys)}

    def _found_at(self, i, many) -> float:
        """The middle of a result; the last one is at the end of the line."""
        return self.W - self.SIZE / 2 - 2 - (many - 1 - i) * self.CELL

    def _key_at(self, x, y):
        """The button at this spot; in the line the number of a result."""
        if self.finder is not None:
            many = len(self.finder.results)
            return next((i for i in range(many) if abs(x - self._found_at(i, many)) <= self.CELL / 2
                         and abs(y - self._middles()["settings"][1]) <= self.SIZE / 2), None)
        if self._shown.target == 0:
            return None
        return next((key for key, (cx, cy) in self._middles().items()
                     if abs(x - cx) <= self.SIZE / 2 and abs(y - cy) <= (self.SIZE + self.GAP) / 2), None)

    # ── Drawing ────────────────────────────────────────────

    def mark_update(self) -> None:
        """A dot at the gear while a new version waits in Settings."""
        if self._waiting() != self._dot:
            self._still()
            self._paint()

    def _waiting(self) -> bool:
        updates = getattr(self.mgr, "updates", None)
        return updates is not None and updates.state in ("ready", "failed") and updates.card is None

    def redraw(self) -> None:
        """Everything again, after a change of place, wallpaper or colours."""
        self.t = config.get_theme(self.mgr.data)
        self._glass = glass.surface(*self._full, self.t)
        size = round(ICON_SIZE * self.k)
        self._icons = {}
        for key in self.BUTTONS:            # four times as large, with room around it to shrink
            glyph = icon_glyph_image(key, "#ffffff", size * 4)
            big = Image.new("L", (size * 8, size * 8))
            big.paste(glyph.getchannel("A"), ((big.width - glyph.width) // 2, (big.height - glyph.height) // 2))
            self._icons[key] = big
        self._still()
        self._paint()

    def _still(self) -> None:
        """The buttons without a mouse, for the picture in Settings."""
        self._dot = self._waiting()
        self.image = Image.new("RGBA", self.rect()[2:])
        shift = self.rect()[0] - self._full[0]
        for key, (x, y) in self._middles().items():
            face = self._button(key, 0, 0)
            self.image.alpha_composite(face, (max(0, round(x * self.k - face.width / 2) - shift),
                                              max(0, round(y * self.k - face.height / 2))))

    def _icon(self, image, key, cx, cy, size=1.0, color=None) -> None:
        big = self._icons[key]
        side = round(big.width / 4 * size / 2) * 2
        image.paste(ImageColor.getrgb(color or self.t.txt), (round(cx) - side // 2, round(cy) - side // 2),
                    big.resize((side, side), Image.Resampling.LANCZOS))

    def _button(self, key, light, press) -> Image.Image:
        """One round button (RGBA)."""
        k, side = self.k, tk.px(self.SIZE * self.k)
        cx, cy = self._middles()[key]
        x = max(0, min(self._glass.width - side, round(cx * k - side / 2)))
        y = max(0, min(self._glass.height - side, round(cy * k - side / 2)))
        image = self._glass.crop((x, y, x + side, y + side))
        if light > 0.01:
            image = Image.blend(image, Image.new("RGB", image.size, self.t.txt), 0.14 * light)
        self._icon(image, key, side / 2, side / 2, 1 - 0.14 * press)
        if key == "settings" and self._dot:
            dot, at = round(7 * k), round(side / 2 + 4.5 * k)
            spot = Image.new("L", (dot * 4, dot * 4))
            ImageDraw.Draw(spot).ellipse((0, 0, spot.width - 1, spot.height - 1), fill=255)
            image.paste(ImageColor.getrgb(self.t.accent), (at, side - at - dot), spot.reduce(4))
        shape, edge = glass.outline(side, side, side / 2, self.t)
        image = image.convert("RGBA")
        image.alpha_composite(edge)
        image.putalpha(shape)
        return image

    def _words(self, finder) -> Image.Image:
        """What is in the line and the name over the result it opens (RGBA)."""
        from desktop_widgets.widgets.dock_widget import name_bubble
        from desktop_widgets.widgets.media_widget import _best_font
        k, t, many = self.k, self.t, len(finder.results)
        px = lambda v: round(v * k)
        cy = self._middles()["settings"][1]
        out = Image.new("RGBA", self._glass.size)
        room = self._found_at(0, many) - self.CELL / 2 - 6 if many else self.W - 116
        field = finder.text((px(room - 42), px(28)), t, px(14), k, "Search")
        out.paste(field, (px(42), px(cy - 14)))
        if not many and finder.query.get().strip():
            ImageDraw.Draw(out).text((px(self.W - 20), px(cy)), "No matches", fill=t.txt2, anchor="rm",
                                     font=_best_font("No", th.PIL_FONT, px(12)))
        for i, item in enumerate(finder.results):
            cx = self._found_at(i, many)
            if i == finder.selected:
                side = px(38)
                veil = Image.new("L", (side * 4, side * 4))
                ImageDraw.Draw(veil).rounded_rectangle((0, 0, side * 4 - 1, side * 4 - 1), px(13) * 4, fill=44)
                plate = Image.new("RGBA", (side, side), ImageColor.getrgb(t.txt))
                plate.putalpha(veil.reduce(4))
                out.alpha_composite(plate, (px(cx) - side // 2, px(cy) - side // 2))
                name = name_bubble(item["name"], t, k)
                y = cy - self.SIZE / 2 - 2 if self.corner.startswith("bottom") else cy + self.SIZE / 2 + 2
                y = px(y) - name.height if self.corner.startswith("bottom") else px(y)
                out.alpha_composite(name, (max(0, min(out.width - name.width, px(cx) - name.width // 2)),
                                           max(0, min(out.height - name.height, y))))
            icon = finder.icon(item, px(28), t)
            out.alpha_composite(icon, (px(cx) - icon.width // 2, px(cy) - icon.height // 2))
        return out

    def _picture(self) -> Image.Image:
        k, shown, line = self.k, self._shown.value, self._line.value
        out = Image.new("RGBA", self._glass.size)
        if shown <= 0.001:
            return out
        middles, bottom = self._middles(), self.corner.startswith("bottom")
        fade = 1 - _part(line, 0, 0.35)
        for i, key in enumerate(self.BUTTONS):
            here = _part(shown, i * 0.16, 0.68) * (fade if line else 1)
            if here <= 0 or (key == "search" and line > 0):
                continue
            face = self._button(key, self._light[key].value, self._press[key].value)
            x, y = middles[key]
            side = max(1, round(face.width * (0.7 + 0.3 * here)))
            if side != face.width:
                face = face.resize((side, side), Image.Resampling.BILINEAR)
            if here < 1:
                face.putalpha(face.getchannel("A").point(lambda v: round(v * here)))
            y += (1 - here) * (12 if bottom else -12)
            out.alpha_composite(face, (max(0, min(out.width - side, round(x * k - side / 2))),
                                       max(0, min(out.height - side, round(y * k - side / 2)))))
        if line > 0:
            self._paint_line(out, middles, line, shown)
        return out

    def _paint_line(self, out, middles, line, shown) -> None:
        """The search button on its way to the corner, and there wide enough to type in."""
        k, side = self.k, tk.px(self.SIZE * self.k)
        travel, grown, seen = _part(line, 0, 0.5), _part(line, 0.3, 0.7), _part(line, 0.65, 0.35)
        w = side + round((out.width - side) * grown)
        x = 0 if self.corner.endswith("left") else out.width - w
        start, end = middles["search"][1], middles["settings"][1]
        y = max(0, min(out.height - side, round((start + (end - start) * travel) * k - side / 2)))
        body = self._glass.crop((x, y, x + w, y + side))
        self._icon(body, "search", side / 2, side / 2, color=th.mix(self.t.txt, self.t.txt2, grown))
        shape, edge = glass.outline(w, side, side / 2, self.t)
        body = body.convert("RGBA")
        body.alpha_composite(edge)
        body.putalpha(shape)
        out.alpha_composite(body, (x, y))
        if seen > 0:
            words = self._words(self.finder) if self.finder is not None else self._last
            if seen < 1 or w < out.width:           # it comes along with the line, and stays inside it
                words = words.crop((0, 0, w, out.height))
                words.putalpha(words.getchannel("A").point(lambda v: round(v * seen)))
            out.alpha_composite(words, (x, 0))
        if shown < 1:
            out.putalpha(out.getchannel("A").point(lambda v: round(v * min(1, shown))))

    def _paint(self) -> None:
        self.window.show(self._picture(), *self._full[:2])

    def destroy(self) -> None:
        try:
            if self.finder is not None:
                self.finder.done()
            for job in (self._desktop_job, self._watch_job, self._hello_job):
                if job is not None:
                    self.win.after_cancel(job)
            if self._job is not None:
                self.win.after_cancel(self._job)
                motion._fine_timer(False)
            self.window.destroy()
        except tk.TclError:
            pass
