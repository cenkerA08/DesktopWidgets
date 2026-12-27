"""tray_bar.py — The search bar in a corner: search, add a widget, settings.

It is glass like the widgets and as wide as most of them. When a widget is in
the way it makes itself small, down to its three buttons, and it grows back when
there is room again: no widget ever has to move for it. The window itself never
moves or changes size, only the picture in it (layered.py): around the bar it
is see-through, and clicks there go to the desktop.
"""
from __future__ import annotations
import time
from desktop_widgets.ui import scaled as tk
from typing import TYPE_CHECKING

from PIL import Image, ImageColor, ImageDraw, ImageFont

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

RADIUS = 16
ICON_SIZE = 16
HINT = "Search apps, games and files"
CLEAR = 8                   # this close to a widget it makes itself small
WATCH_MS = 300              # how often it looks whether there is room
FRAME_MS = 8


def _part(value: float, start: float, length: float) -> float:
    """0 to 1 while value goes through start..start + length, with soft ends."""
    t = max(0.0, min(1.0, (value - start) / length))
    return t * t * (3 - 2 * t)


class TrayBar:
    BUTTONS = (("search", "search"), ("add", "add"), ("settings", "settings"))
    W, SMALL, H = th.units_w(2), 140, 44
    EDGE, CELL = 26, 44                 # the middle of the outer icons, and from one button to the next

    def __init__(self, mgr: "Manager") -> None:
        self.mgr = mgr
        self._hover = self._held = None
        self.wide = True
        self._wide = Spring(1.0, 250, 1.0)      # 0 only the buttons, 1 with the search field
        self._light = {key: Spring(0.0, 420, 1.0) for key, _icon in self.BUTTONS}   # under the mouse
        self._press = {key: Spring(0.0, 600, 0.8) for key, _icon in self.BUTTONS}   # held down
        self._job = None
        self._time = 0.0
        self.image = None                   # what it shows now (RGBA), as large as rect()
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
        """Where it is, or is growing to: widgets keep clear of it."""
        return self._spot(self._area, self.corner, self.wide)

    def rect_in(self, corner: str) -> tuple[int, int, int, int]:
        """Where it would be in another corner."""
        return self._spot(self._area, corner, self._room(corner))

    def _spot(self, area, corner, wide) -> tuple[int, int, int, int]:
        w, h = tk.px((self.W if wide else self.SMALL) * self.k), tk.px(self.H * self.k)
        return (*corner_position(area, w, h, corner, margin=tk.px(24 * self.k)), w, h)

    def reposition(self) -> None:
        root = self.mgr.root
        self._area = area_for(root, 0, 0, root.winfo_screenwidth(), root.winfo_screenheight())
        tk.set_scale(self.win, widget_scale(self._area, self.mgr.data))
        self.corner = self.mgr.data.get("tray_corner", "bottom_right")
        self.wide = self._room(self.corner)
        self._wide.snap(1.0 if self.wide else 0.0)
        x, y, w, h = self._full = self._spot(self._area, self.corner, True)
        self.win.geometry(f"{w}x{h}+{x}+{y}")
        self.redraw()

    # ── Wide or small ──────────────────────────────────────

    def _room(self, corner) -> bool:
        """No widget is where the search field would be."""
        x, y, w, h = self._spot(self._area, corner, True)
        gap = CLEAR * self.k
        return not any(x - gap < a + c and a < x + w + gap and y - gap < b + d and b < y + h + gap
                       for a, b, c, d in self.mgr.all_rects())

    def _watch(self) -> None:
        self._watch_job = self.win.after(WATCH_MS, self._watch)
        if not any(w._mode for w in self.mgr.all_widgets()):       # not while one is being dragged
            wide = self._room(self.corner)
            if wide != self.wide:
                self.wide = wide
                self._wide.target = 1.0 if wide else 0.0
                self._play()

    def _springs(self) -> list:
        return [self._wide, *self._light.values(), *self._press.values()]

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

    def _shape(self) -> tuple[float, float]:
        """(left, width) of what is drawn, in design units: it stays in its corner."""
        w = self.SMALL + (self.W - self.SMALL) * self._wide.value
        return (0.0 if self.corner.endswith("left") else self.W - w), w

    def _cells(self) -> dict:
        """{button: (left, right, middle of its icon)}; the search field is one large button."""
        x, w = self._shape()
        right, half = x + w, self.CELL / 2
        gear = right - self.EDGE
        add = gear - self.CELL
        return {"search": (x + self.EDGE - half, add - half, x + self.EDGE),
                "add": (add - half, add + half, add), "settings": (gear - half, gear + half, gear)}

    def _key_at(self, x):
        return next((key for key, (left, right, _icon) in self._cells().items() if left <= x < right), None)

    def _click(self, key) -> None:
        {"search": self.mgr.toggle_launcher, "add": self.mgr.show_add_picker,
         "settings": self.mgr.open_settings}[key]()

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
        self._glass = glass.surface(*self._full, self.t)
        size = round(ICON_SIZE * self.k)
        self._icons = {}
        for key, icon in self.BUTTONS:      # four times as large, with room around it to shrink
            glyph = icon_glyph_image(icon, "#ffffff", size * 4)
            big = Image.new("L", (size * 8, size * 8))
            big.paste(glyph.getchannel("A"), ((big.width - glyph.width) // 2, (big.height - glyph.height) // 2))
            self._icons[key] = big
        self._hint = Image.new("L", self._glass.size)       # the words, from the left edge of the bar
        ImageDraw.Draw(self._hint).text((round((self.EDGE + 20) * self.k), self._glass.height / 2), HINT, fill=255,
                                        font=ImageFont.truetype(th.PIL_FONT, round(13 * self.k)), anchor="lm")
        self._paint()

    def _picture(self) -> Image.Image:
        k, many, middle = self.k, 4, self._glass.height / 2
        left, wide = self._shape()
        x, w = round(left * k), min(self._glass.width, round(wide * k))
        x = min(x, self._glass.width - w)
        self._dot = self._waiting()
        image = self._glass.copy()
        ink, soft = ImageColor.getrgb(self.t.txt), ImageColor.getrgb(self.t.txt2)
        cells = self._cells()
        shown = _part(self._wide.value, 0.6, 0.4)           # the words come last and go first
        for key, (start, end, icon) in cells.items():
            glow = self._light[key].value
            if glow > 0.01:
                spot = Image.new("L", (round((end - start - 4) * k) * many, round((self.H - 10) * k) * many))
                ImageDraw.Draw(spot).rounded_rectangle((0, 0, spot.width - 1, spot.height - 1), radius=11 * k * many,
                                                       fill=round(255 * 0.14 * glow))
                image.paste(ink, (round((start + 2) * k), round(5 * k)), spot.reduce(many))
            big = self._icons[key]
            side = round(big.width / 4 * (1 - 0.14 * self._press[key].value) / 2) * 2
            at = round(icon * k), round(middle)
            mask = big.resize((side, side), Image.Resampling.LANCZOS)
            image.paste(ink, (at[0] - side // 2, at[1] - side // 2), mask)
            if key == "settings" and self._dot:
                side, r = round(7 * k), round(ICON_SIZE * k / 2)
                spot = Image.new("L", (side * many, side * many))
                ImageDraw.Draw(spot).ellipse((0, 0, spot.width - 1, spot.height - 1), fill=255)
                image.paste(ImageColor.getrgb(self.t.accent), (round(at[0] + r - side / 2), round(at[1] - r - side / 2)),
                            spot.reduce(many))
        if shown > 0:
            image.paste(soft, (x, 0), self._hint.point(lambda v: round(v * shown)))
            line, high = round((cells["add"][0] - 3) * k), round(20 * k)
            image.paste(ink, (line, round(middle - high / 2)), Image.new("L", (max(1, round(k)), high), round(40 * shown)))

        shape, edge = glass.outline(w, image.height, RADIUS * k, self.t)
        out = image.convert("RGBA")
        out.alpha_composite(edge, (x, 0))
        mask = Image.new("L", image.size)
        mask.paste(shape, (x, 0))
        out.putalpha(mask)
        return out

    def _paint(self) -> None:
        picture, (x, y, w, h) = self._picture(), self.rect()
        x -= self._full[0]
        self.image = picture.crop((x, 0, x + w, h))
        self.window.show(picture, *self._full[:2])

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
