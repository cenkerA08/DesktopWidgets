"""tray_bar.py — The little bar in a corner: search, add a widget, settings.

It rests as a thin line. When the mouse comes near, the line stretches and the
glass rises out of it with the icons; going away is the same the other way
round, and it can turn halfway. The window itself never moves or changes size,
only the picture in it (layered.py): around the line it is see-through, and
clicks there go to the desktop.
"""
from __future__ import annotations
import ctypes
import time
from ctypes import wintypes
from desktop_widgets.ui import scaled as tk
from typing import TYPE_CHECKING

from PIL import Image, ImageColor, ImageDraw, ImageStat

import desktop_widgets.config as config
from desktop_widgets import theme as th
from desktop_widgets.services.screens import area_for, corner_position, widget_scale
from desktop_widgets.ui import glass, motion
from desktop_widgets.ui.drawing import icon_glyph_image
from desktop_widgets.ui.layered import LayeredWindow
from desktop_widgets.ui.motion import Spring
from desktop_widgets.utils import push_desktop

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

LEARNED = 3                 # clicks on the bar before it rests as a line
LINE_W, LINE_H = 36, 5
RADIUS = 16
ICON_SIZE = 16
WATCH_MS, SURE_MS = 100, 45         # how often it looks for the mouse, and the second look
OPEN_AFTER, CLOSE_AFTER = 2, 4      # looks in a row: passing by on the way to the clock opens nothing
NEAR, AWAY = 24, 40                 # it opens this close, and closes a bit further away
FRAME_MS = 8
FIRST, SECOND = 480, 250            # springs: opening is width first, then height; closing the reverse

_user = ctypes.WinDLL("user32")
_user.WindowFromPoint.argtypes, _user.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
_user.GetAncestor.argtypes, _user.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
_user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]


def _part(value: float, start: float, length: float) -> float:
    """0 to 1 while value goes through start..start + length, with soft ends."""
    t = max(0.0, min(1.0, (value - start) / length))
    return t * t * (3 - 2 * t)


class TrayBar:
    BUTTONS = (("search", "search"), ("add", "add"), ("settings", "settings"))
    CELL, PAD = 44, 4
    W = CELL * len(BUTTONS) + 2 * PAD
    H = 44

    def __init__(self, mgr: "Manager") -> None:
        self.mgr = mgr
        self._hover = self._held = None
        self._looks = 0                     # how often in a row it should change
        self.open = self._called_for()
        at = 1.0 if self.open else 0.0      # 0 the line, 1 the bar
        self._wide, self._tall = Spring(at, damping=1.0), Spring(at, damping=1.0)
        self._light = {key: Spring(0.0, 420, 1.0) for key, _icon in self.BUTTONS}   # under the mouse
        self._press = {key: Spring(0.0, 600, 0.8) for key, _icon in self.BUTTONS}   # held down
        self._job = None
        self._time = 0.0
        self.image = None                   # what it shows now (RGBA)
        self.window = LayeredWindow(mgr.root, 0, 0, 1, 1, topmost=False)
        self.win = self.window.win
        self.win.configure(cursor="hand2")
        self.win.bind("<Motion>", lambda e: self._point(self._key_at(e.x / self.k)))
        self.win.bind("<Leave>", lambda e: self._point(None))
        self.win.bind("<ButtonPress-1>", lambda e: self._hold(self._key_at(e.x / self.k)))
        self.win.bind("<ButtonRelease-1>", lambda e: self._let_go(self._key_at(e.x / self.k)))
        self.reposition()
        self._desktop_job = self.win.after(500, lambda: push_desktop(self.win.winfo_id()))
        self._watch_job = self.win.after(WATCH_MS, self._watch)

    @property
    def k(self) -> float:
        return tk.scale_of(self.win)

    def rect(self) -> tuple[int, int, int, int]:
        """The whole bar, also while it is a line: widgets keep clear of it."""
        return (*self._at, tk.px(self.W * self.k), tk.px(self.H * self.k))

    def reposition(self) -> None:
        root = self.mgr.root
        area = area_for(root, 0, 0, root.winfo_screenwidth(), root.winfo_screenheight())
        k = widget_scale(area, self.mgr.data)
        tk.set_scale(self.win, k)
        self.corner = self.mgr.data.get("tray_corner", "bottom_right")
        w, h = tk.px(self.W * k), tk.px(self.H * k)
        self._at = corner_position(area, w, h, self.corner, margin=tk.px(24 * k))
        self.win.geometry(f"{w}x{h}+{self._at[0]}+{self._at[1]}")
        self.redraw()

    # ── Line or bar ────────────────────────────────────────

    def _called_for(self) -> bool:
        """Open without the mouse: for who doesn't know it yet, and while
        Settings shows where it is."""
        settings = getattr(self.mgr, "settings_screen", None)
        return (self.mgr.data.get("bar_used", 0) < LEARNED or bool(getattr(self.mgr, "practice", None))
                or (settings is not None and not settings.closed))

    def _near(self) -> bool:
        """The mouse is close to the bar, on the desktop: not in a window that
        lies over it, and not on a widget next to it."""
        x, y, w, h = self.rect()
        gap = tk.px((AWAY if self.open else NEAR) * self.k)
        px, py = self.win.winfo_pointerxy()
        if not (x - gap <= px < x + w + gap and y - gap <= py < y + h + gap):
            return False
        under = _user.GetAncestor(_user.WindowFromPoint(wintypes.POINT(px, py)), 2)
        if under == _user.GetAncestor(self.win.winfo_id(), 2):
            return True
        name = ctypes.create_unicode_buffer(32)
        _user.GetClassNameW(under, name, 32)
        return name.value in ("Progman", "WorkerW")

    def _watch(self) -> None:
        called, change = self._called_for(), False
        if (called or self._near()) == self.open:
            self._looks = 0
        else:
            self._looks += 1
            change = called or self._looks >= (CLOSE_AFTER if self.open else OPEN_AFTER)
        self._watch_job = self.win.after(SURE_MS if self._looks and not self.open else WATCH_MS, self._watch)
        if change:
            self._looks = 0
            self.turn(not self.open)

    def turn(self, open_: bool) -> None:
        """Grow into the bar, or shrink back to the line, from where it is now."""
        self.open = open_
        for spring, stiff in ((self._wide, FIRST if open_ else SECOND), (self._tall, SECOND if open_ else FIRST)):
            spring.k, spring.c = stiff, 2 * stiff ** 0.5
            spring.target = 1.0 if open_ else 0.0
        self._play()

    def _springs(self) -> list:
        return [self._wide, self._tall, *self._light.values(), *self._press.values()]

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

    # ── Buttons ────────────────────────────────────────────

    def _point(self, key) -> None:
        if key == self._hover:
            return
        self._hover = key
        for name, light in self._light.items():
            light.target = 1.0 if name == key else 0.0
        self._play()

    def _hold(self, key) -> None:
        if key:
            self._held = key
            self._press[key].target = 1.0
            self._play()

    def _let_go(self, key) -> None:
        held, self._held = self._held, None
        if held:
            self._press[held].target = 0.0
            self._play()
            if key == held:
                self._click(key)

    def _key_at(self, x):
        i = int((x - self.PAD) // self.CELL)
        return self.BUTTONS[i][0] if 0 <= i < len(self.BUTTONS) else None

    def _click(self, key) -> None:
        if self._tall.value < 0.6:                   # still a line: the mouse being there opens it
            return
        action = {"search": self.mgr.toggle_launcher, "add": self.mgr.show_add_picker,
                  "settings": self.mgr.open_settings}.get(key)
        if action:
            if self.mgr.data.get("bar_used", 0) < LEARNED:
                self.mgr.data["bar_used"] = self.mgr.data.get("bar_used", 0) + 1
                config.save(self.mgr.data)
            action()

    # ── Drawing ────────────────────────────────────────────

    def mark_update(self) -> None:
        """A dot at the gear while a new version waits in Settings."""
        if self._waiting() != self._dot:
            self._paint()

    def _waiting(self) -> bool:
        updates = getattr(self.mgr, "updates", None)
        return updates is not None and updates.state in ("ready", "failed") and updates.card is None

    def redraw(self) -> None:
        """Everything again, after a change of place, wallpaper or colours."""
        self.t = config.get_theme(self.mgr.data)
        x, y, w, h = self.rect()
        self._glass = glass.surface(x, y, w, h, self.t)
        self._tone = "#%02x%02x%02x" % tuple(round(v) for v in ImageStat.Stat(self._glass).mean[:3])
        behind = glass.behind(x, y, w, h) or self._tone
        self._line = th.mix(behind, "#1b1f26" if ImageColor.getcolor(behind, "L") > 165 else "#ffffff", 0.66)
        size = round(ICON_SIZE * self.k)
        self._icons = {}
        for key, icon in self.BUTTONS:      # four times as large, with room around it to shrink and move
            glyph = icon_glyph_image(icon, "#ffffff", size * 4)
            big = Image.new("L", (size * 12, size * 12))
            big.paste(glyph.getchannel("A"), ((big.width - glyph.width) // 2, (big.height - glyph.height) // 2))
            self._icons[key] = big
        self._paint()

    def _shape(self) -> tuple:
        """(x, y, w, h) of what is drawn, in design units: it grows out of the corner."""
        w = LINE_W + (self.W - LINE_W) * self._wide.value
        h = LINE_H + (self.H - LINE_H) * self._tall.value
        return (0 if self.corner.endswith("left") else self.W - w,
                0 if self.corner.startswith("top") else self.H - h, w, h)

    def _picture(self) -> Image.Image:
        k, tall, many = self.k, self._tall.value, 4
        (width, height), light = self._glass.size, th.is_light(self.t)
        fx, fy = width / self.W, height / self.H        # whole pixels at the edges
        x, y, w, h = self._shape()
        radius = min(h / 2, LINE_H / 2 + (RADIUS - LINE_H / 2) * _part(h, LINE_H, 2 * RADIUS))

        self._dot = self._waiting()
        image = self._glass.copy()
        ink = ImageColor.getrgb(self.t.txt)
        for i, (key, _icon) in enumerate(self.BUTTONS):
            order = i if self.corner.endswith("left") else len(self.BUTTONS) - 1 - i
            shown = _part(tall, 0.3 + 0.07 * order, 0.5)        # one just after the other, from the corner
            center = self.PAD + (i + 0.5) * self.CELL
            shown *= _part(min(center - x, x + w - center), 9, 13)      # never cut off by the edge
            if shown <= 0:
                continue
            left, lower = self.PAD + i * self.CELL, y + h / 2 - self.H / 2
            glow = self._light[key].value * shown
            if glow > 0.01:
                spot = Image.new("L", ((self.CELL - 4) * many, (self.H - 10) * many))
                ImageDraw.Draw(spot).rounded_rectangle((0, 0, spot.width - 1, spot.height - 1), radius=11 * many,
                                                       fill=round(255 * 0.14 * glow))
                spot = spot.resize((round((self.CELL - 4) * k), round((self.H - 10) * k)), Image.Resampling.BOX)
                image.paste(ink, (round((left + 2) * k), round((5 + lower) * k)), spot)
            big = self._icons[key]
            size = (0.72 + 0.28 * shown) * (1 - 0.14 * self._press[key].value)
            side = big.width // 16 * 2
            cx, cy = round((left + self.CELL / 2) * k), round(self.H * k / 2) + lower * k
            px, py = cx - side // 2, round(cy) - side // 2
            step = 4 / size                                     # pixels of the large one for each here
            sx, sy = big.width / 2 - (cx - px) * step, big.height / 2 - (cy - py) * step
            mask = big.resize((side, side), Image.Resampling.LANCZOS, box=(sx, sy, sx + side * step, sy + side * step))
            image.paste(ink, (px, py), mask.point(lambda v, a=shown: round(v * a)))
            if key == "settings" and self._dot:
                side, r = round(7 * k), round(ICON_SIZE * k / 2)
                spot = Image.new("L", (side * many, side * many))
                ImageDraw.Draw(spot).ellipse((0, 0, spot.width - 1, spot.height - 1), fill=round(255 * shown))
                image.paste(ImageColor.getrgb(self.t.accent), (round(cx + r - side / 2), round(cy - r - side / 2)),
                            spot.reduce(many))

        rest = 1 - _part(tall, 0, 0.45)
        if rest > 0:
            image = Image.blend(image, Image.new("RGB", image.size, self._line), rest)
        mask = Image.new("L", (width * many, height * many))
        box = (x * fx * many, y * fy * many, (x + w) * fx * many - 1, (y + h) * fy * many - 1)
        ring = mask.copy()
        ImageDraw.Draw(mask).rounded_rectangle(box, radius=radius * k * many, fill=255)
        edge = round((150 if light else 34) * (1 - rest))       # the light edge of glass.finish
        ImageDraw.Draw(ring).rounded_rectangle(box, radius=radius * k * many, outline=edge, width=many)
        image.paste((255, 255, 255), (0, 0), ring.reduce(many))
        image.putalpha(mask.reduce(many))
        return image

    def _paint(self) -> None:
        self.image = self._picture()
        self.window.show(self.image, *self._at)

    def destroy(self) -> None:
        try:
            self.win.after_cancel(self._desktop_job)
            self.win.after_cancel(self._watch_job)
            if self._job is not None:
                self.win.after_cancel(self._job)
                motion._fine_timer(False)
            self.window.destroy()
        except tk.TclError:
            pass
