"""
dock_widget.py — The Apps widget as a dock.

One slim bar of icons without a title, always in the middle of an edge of the
screen: lying at the bottom or the top, standing at the left or the right. There
is only one. Icons grow as the pointer passes, the app's name floats next to the
bar, and one click opens it.

Everything is worked out for a lying dock: `a` runs along the bar and `b` goes
from its back to its foot, where the dots are: one under every open app, drawn out
into a strip under the app in use. _to() turns that into x and y; a
standing dock has its foot at the edge of the screen.
Everything else (adding, reordering, dragging apps out, dropping shortcuts in)
is inherited from the Apps widget.
"""
from __future__ import annotations

import math
import time
from desktop_widgets.ui import scaled as tk
from typing import TYPE_CHECKING

from PIL import Image, ImageChops, ImageDraw, ImageFilter

import desktop_widgets.theme as _th
from desktop_widgets.services import app_windows, running
from desktop_widgets.services.arrange import MARGIN as EDGE
from desktop_widgets.services.screens import area_for, clamp
from desktop_widgets.theme import is_light
from desktop_widgets.ui import glass, motion
from desktop_widgets.ui.drawing import glyph, show_photo
from desktop_widgets.ui.tiles import icon_image, _rgb
from desktop_widgets.widgets.group_widget import GroupWidget

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

SIDE = 12               # space at both ends
GROW = 1.28             # how large the icon under the pointer gets
FOOT = 14               # below the icons: the "open" dot
DOT = 4
STRIP = 0.68            # under the app in use, as a part of its icon
LOOK_MS = 150           # how often to see which app is in use
HEAD = 14               # above the icons
EDGES = ("bottom", "top", "left", "right")


class DockWidget(GroupWidget):
    TOOLS = ()
    MIN_UNITS = MAX_UNITS = 2       # sized by its icons, not in columns

    def __init__(self, mgr: "Manager", group: dict) -> None:
        self._photo = None
        self._near = motion.Spring(0.0, stiffness=480, damping=0.95)     # pointer over the dock: 0..1
        self._px_at = motion.Spring(0.0, stiffness=2200, damping=1.0)    # follows the pointer
        self._py_at = motion.Spring(0.0, stiffness=2200, damping=1.0)
        self._hops: dict = {}                                           # app index -> launch hop start
        self._frame_job = None
        self._frame_last = 0.0
        self._sprites: dict = {}
        self._base = None
        self._item = None
        self._bubble = None
        self._bubble_text = None
        self._launched = ("", 0.0)
        self._mouse = None                                              # on the screen, while it is dragged
        self._strips: dict = {}                                         # app path -> how far its dot is a strip
        self._used = 0                                                  # the window in use when we last looked
        super().__init__(mgr, group)
        self._watch_used()

    # ── Lying or standing ──────────────────────────────────

    @property
    def edge(self) -> str:
        """The edge of the screen it is at."""
        blk = self._home_block()
        if blk.get("edge") in EDGES:
            return blk["edge"]
        x, y = blk.get("x", 60), blk.get("y", 60)       # from before it could stand: high or low
        _l, top, _r, bottom = area_for(self.win, x, y, 40, 40)
        return "bottom" if y + 37 * self.k > (top + bottom) / 2 else "top"

    @property
    def upright(self) -> bool:
        return self.edge in ("left", "right")

    @property
    def _long(self) -> int:
        return self.H if self.upright else self.W

    @property
    def _deep(self) -> int:
        return self.W if self.upright else self.H

    def _to(self, a, b):
        """A place in a lying dock -> x, y in this one."""
        edge = self.edge
        return (self._deep - b, a) if edge == "left" else (b, a) if edge == "right" else (a, b)

    def _from(self, x, y):
        edge = self.edge
        return (y, self._deep - x) if edge == "left" else (y, x) if edge == "right" else (x, y)

    def icon_boxes(self) -> list[tuple]:
        """(x1, y1, x2, y2) of every icon at rest."""
        half = self._icon / 2
        middles = [self._to(a, b - half) for a, b in self._centres]
        return [(x - half, y - half, x + half, y + half) for x, y in middles]

    # ── Sizing ─────────────────────────────────────────────

    @property
    def _icon(self) -> int:
        return round(_th.ICON_SZ * 0.94)

    @property
    def _pitch(self) -> int:
        return self._icon + 13

    @property
    def _row_h(self) -> int:
        return self._icon + 20

    @property
    def _slots(self) -> int:
        """The apps, and search after them."""
        return len(self.group["apps"]) + 1

    def _per_row(self, room: int) -> int:
        return max(1, min(self._slots, (room - 2 * SIDE) // self._pitch))

    def _rows(self, per: int) -> int:
        return max(1, -(-self._slots // per))

    def _natural(self) -> tuple[int, int]:
        """(length, depth)"""
        upright = self.upright
        if not self.group["apps"]:
            return (self._icon + HEAD + FOOT, self._icon + HEAD + FOOT) if upright else (174, self._icon + HEAD + FOOT)
        x, y = self.group.get("x", 60), self.group.get("y", 60)
        left, top, right, bottom = area_for(self.win, x, y, 40, 40)
        room = (bottom - top) / self.k - 160 if upright else (right - left) / self.k - 40   # clear of the search bar
        per = self._per_row(int(room))
        return 2 * SIDE + per * self._pitch, self._icon + HEAD + FOOT + (self._rows(per) - 1) * self._row_h

    @property
    def _natural_w(self) -> int:
        return self._natural()[1 if self.upright else 0]

    @property
    def _natural_h(self) -> int:
        return self._natural()[0 if self.upright else 1]

    def _spot(self, i: int, per: int, rows: int):
        """Resting centre and baseline of icon i, as (a, b)."""
        n = self._slots
        row = i // per
        count = per if row < rows - 1 else n - per * (rows - 1)
        a = self._long / 2 + (i % per - (count - 1) / 2) * ((self._long - 2 * SIDE) / per)
        return a, self._deep - FOOT - (rows - 1 - row) * self._row_h

    # ── Drawing ────────────────────────────────────────────

    def _paint_glass(self) -> None:
        """The icons are drawn into the glass itself, so they stay smooth in motion."""
        super()._paint_glass()
        if self._item is not None:
            self._paint()

    def _glass_image(self):
        self._base = super()._glass_image()
        return self._base

    def redraw(self) -> None:
        self._item = None
        super().redraw()

    def _draw(self) -> None:
        t, apps = self._theme(), self.group["apps"]
        if not apps and self.upright:
            glyph(self.cv, self.W // 2, self.H // 2, "add", t.txt, 18)
            self._spots.append({"x1": 0, "y1": 0, "x2": self.W, "y2": self.H, "click": self._add})
            return
        if not apps:
            glyph(self.cv, self.W // 2 - 38, self.H // 2, "add", t.txt, 15)
            self.cv.create_text(self.W // 2 + 12, self.H // 2, text="Add apps", fill=t.txt, font=_th.TYPE["strong"])
            self._spots.append({"x1": 0, "y1": 0, "x2": self.W, "y2": self.H, "click": self._add})
            return
        running.watch(a["path"] for a in apps)
        per = self._per_row(self._long)
        rows = self._rows(per)
        *self._centres, self._search = [self._spot(i, per, rows) for i in range(self._slots)]
        half = self._pitch / 2
        for i, (a, b) in enumerate(self._centres + [self._search]):
            (x1, y1), (x2, y2) = self._to(a - half, b - self._icon - 4), self._to(a + half - 1, b + FOOT - 4)
            box = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
            if i == len(apps):                      # search, at the end
                self._spots.append(dict(zip(("x1", "y1", "x2", "y2"), box), click=lambda: self.mgr.toggle_launcher()))
                continue
            self._app_spot(i, box)
            self._spots[-1].pop("dbl")              # one click already opened it
        self._item = self.cv.create_image(0, 0, anchor="nw")
        self._paint()

    def _sprite(self, app, t):
        """(icon with its soft shadow at full size, that size)."""
        k = self.k
        size = round(self._icon * GROW * k)
        key = (app["path"], app.get("icon_path"), size, t.bg, t.accent)
        if key not in self._sprites:
            if len(self._sprites) > 120:
                self._sprites.clear()
            pad = round(8 * k)
            icon = icon_image(app, min(256, size * 2), t.accent).resize((size, size), Image.Resampling.LANCZOS)
            sprite = Image.new("RGBA", (size + 2 * pad,) * 2)
            shade = Image.new("L", sprite.size)
            shade.paste(icon.getchannel("A").point(lambda a: round(a * (0.22 if is_light(t) else 0.4))), (pad, pad + round(3 * k)))
            sprite.putalpha(shade.filter(ImageFilter.GaussianBlur(2.5 * k)))
            sprite.alpha_composite(icon, (pad, pad))
            self._sprites[key] = (sprite, size)
        return self._sprites[key]

    def _search_glyph(self, t, size: int) -> Image.Image:
        from desktop_widgets.ui.drawing import icon_glyph_image
        key = ("search", size, t.txt)
        if key not in self._sprites:
            self._sprites[key] = icon_glyph_image("search", t.txt, max(6, size))
        return self._sprites[key]

    def _layout_now(self):
        """[(centre, baseline, size)] of every icon at this moment, as (a, b)."""
        near = max(0.0, min(1.0, self._near.value))
        (px, py), base = self._from(self._px_at.value, self._py_at.value), self._icon
        centres = self._centres + [self._search]
        if near < 0.004 or self._drag_idx is not None:
            return [(x, y, float(base)) for x, y in centres]
        reach = self._pitch * 2.4
        rows: dict = {}
        for i, (x, y) in enumerate(centres):
            away = math.hypot(px - x, max(0.0, abs(py - (y - base / 2)) - base) * 1.6) / reach
            k = max(0.0, 1 - away)
            rows.setdefault(y, []).append((i, x, base * (1 + (GROW - 1) * near * k * k * (3 - 2 * k))))
        out = [None] * len(centres)
        for y, row in rows.items():
            total = sum(size for _i, _x, size in row)
            if len(row) == 1 or total <= len(row) * base + 0.5:
                for i, x, size in row:
                    out[i] = (x, y, size)
                continue
            # Neighbours make room: the icons share the row's own width.
            first, last = row[0][1] - base / 2, row[-1][1] + base / 2
            slack = max(0.0, min(first - 7, self._icon * (GROW - 1) / 2)) * near
            first, last = first - slack, last + slack
            gap = (last - first - total) / (len(row) - 1)
            x = first
            for i, _x, size in row:
                out[i] = (x + size / 2, y, size)
                x += size + gap
        return out

    def _hop(self, i, now) -> float:
        """How high icon i is jumping (it was just opened)."""
        start = self._hops.get(i)
        if start is None:
            return 0.0
        p = (now - start) / 0.9
        if p >= 1:
            del self._hops[i]
            return 0.0
        return abs(math.sin(p * math.pi * 2)) * (1 - p) * 9

    def _compose(self) -> Image.Image:
        t, apps, now = self._theme(), self.group["apps"], time.perf_counter()
        s = self.k                              # from here on in real pixels

        def turn(a, b):
            return tuple(v * s for v in self._to(a / s, b / s))
        places, base = [(x * s, y * s, size * s) for x, y, size in self._layout_now()], self._icon * s
        out = self._base.copy()
        order = sorted(range(len(apps)), key=lambda i: places[i][2])         # the biggest on top
        d = ImageDraw.Draw(out)
        for i in order:
            x, y, size = places[i]
            sprite, full = self._sprite(apps[i], t)
            strip = self._strips.get(apps[i]["path"])
            strip = max(0.0, strip.value) if strip else 0.0
            if strip or running.is_running(apps[i]["path"]):
                deep = round(DOT * s)
                long = deep + round((size * STRIP - deep) * strip)
                pill = Image.new("L", ((deep, long) if self.upright else (long, deep)))
                pill = pill.resize((pill.width * 4, pill.height * 4))
                ImageDraw.Draw(pill).rounded_rectangle((0, 0, pill.width - 1, pill.height - 1), radius=deep * 2, fill=255)
                pill = pill.reduce(4)
                px, py = turn(x, y + 5 * s + deep / 2)
                tone = _rgb(_th.mix(t.txt3, t.accent, min(1.0, strip)))
                out.paste(tone + (255,), (round(px - pill.width / 2), round(py - pill.height / 2)), pill)
            scale = size / full
            side = max(8, round(sprite.width * scale))
            icon = sprite.resize((side, side), Image.Resampling.BICUBIC, reducing_gap=2.0)
            if i == self._drag_idx:
                icon.putalpha(icon.getchannel("A").point(lambda a: a * 2 // 5))
            mx, my = turn(x, y - size - 8 * s * scale - self._hop(i, now) * s + side / 2)
            at = (round(mx - side / 2), round(my - side / 2))
            if at[0] >= 0 and at[1] >= 0:
                out.alpha_composite(icon, at)
            else:
                out.alpha_composite(icon, (max(0, at[0]), max(0, at[1])), (max(0, -at[0]), max(0, -at[1])))
        x, y, size = places[-1]                 # search
        r = size * 0.42
        cx, cy = turn(x, y - size / 2)          # where an icon this size has its middle
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=_rgb(_th.mix(t.bg, t.txt, 0.12)) + (255,))
        mark = self._search_glyph(t, round(size * 0.36))
        out.alpha_composite(mark, (round(cx - mark.width / 2), round(cy - mark.height / 2)))
        if self._drag_over is not None and self._drag_idx is not None and self._drag_over != self._drag_idx \
                and self._drag_over < len(apps):
            x, y, _s = places[self._drag_over]
            side = -1 if self._drag_over < self._drag_idx else 1
            x += side * self._pitch * s / 2
            (x1, y1), (x2, y2) = turn(x - 1.5 * s, y - base), turn(x + 1.5 * s, y)
            d.rounded_rectangle((min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)), radius=1.5 * s,
                                fill=_rgb(t.accent) + (255,))
        return glass.cut(out, t, glass.RADIUS * s)

    def _paint(self) -> None:
        if self._item is None or not self.cv.type(self._item):
            return
        self._photo = show_photo(self._photo, self._compose(), self.cv)
        self.cv.itemconfigure(self._item, image=self._photo)
        self._show_name()

    # ── The name next to the bar ─────────────────────────────

    def _show_name(self) -> None:
        near = max(0.0, min(1.0, self._near.value))
        apps = self.group["apps"]
        i = self._hov
        if i is None or i >= len(apps) or self._drag_idx is not None or near < 0.05:
            if self._bubble is not None:
                self._bubble.destroy()
                self._bubble = self._bubble_text = None
            return
        t = self._theme()
        k = self.k
        look = (apps[i]["name"], t.bg, t.txt, k)
        if self._bubble is None:
            from desktop_widgets.ui.layered import LayeredWindow
            self._bubble = LayeredWindow(self.mgr.root, 0, 0, 1, 1, click_through=True)
        if self._bubble_text != look:
            self._bubble_text = look
            self._bubble_image = name_bubble(look[0], t, k)
        a, b, size = self._layout_now()[i]
        w, h = self._bubble_image.size
        left, top, right, _b = area_for(self.win, *self.rect())
        wx, wy = self._win_x(), self._win_y()
        if self.upright:                            # on the side of the desktop
            x, y = (v * k for v in self._to(a, b - size / 2))
            wide = self.size_px[0]
            out = max(wide, x + size * k / 2) if self.edge == "left" else min(0, x - size * k / 2)
            bx = round(wx + out + 2 * k) if self.edge == "left" else round(wx + out - 2 * k) - w
            self._bubble.show(self._bubble_image, bx, round(wy + y - h / 2), opacity=round(255 * near))
            return
        x, y, size = a * k, b * k, size * k
        bx = max(left + 2, min(right - w - 2, round(wx + x - w / 2)))
        by = round(wy + y - size - h - 2)
        by = min(by, wy - h + round(6 * k))
        if by < top:                                # no room above: hang below the bar
            by = wy + self.size_px[1] - round(4 * k)
        self._bubble.show(self._bubble_image, bx, by, opacity=round(255 * near))

    def _hide_name(self) -> None:
        if self._bubble is not None:
            self._bubble.destroy()
            self._bubble = self._bubble_text = None

    # ── The app in use ─────────────────────────────────────

    def _watch_used(self) -> None:
        try:
            if not self.win.winfo_exists():
                return
            self.win.after(LOOK_MS, self._watch_used)
        except tk.TclError:
            return
        hwnd = app_windows.foreground()
        if hwnd == self._used:
            return
        used = app_windows.apps_of(hwnd, [a["path"] for a in self.group["apps"]]) if hwnd else None
        if used is not None:
            self._used = hwnd
            self._show_used(used)
        elif self._used and app_windows.is_away(self._used):
            self._used = 0                          # closed or minimised, and one of ours came up
            self._show_used(set())

    def _show_used(self, used) -> None:
        """Draw the dots of these apps out into strips, and let the others shrink back."""
        changed = False
        for path in used | set(self._strips):
            spring = self._strips.setdefault(path, motion.Spring(0.0, stiffness=300, damping=0.85))
            changed = changed or spring.target != (path in used)
            spring.target = float(path in used)
        if changed:
            self._wake()

    # ── Motion ─────────────────────────────────────────────

    def _wake(self) -> None:
        if not motion.enabled():
            for spring in (self._near, self._px_at, self._py_at, *self._strips.values()):
                spring.snap(spring.target)
            self._hops.clear()
            self._paint()
        elif self._frame_job is None:
            self._frame_last = time.perf_counter()
            motion._fine_timer(True)
            self._frame_job = motion.next_frame(self.win, self._frame)

    def _frame(self) -> None:
        self._frame_job = None
        try:
            now = time.perf_counter()
            dt, self._frame_last = min(0.05, now - self._frame_last), now
            moving = any([s.step(dt) for s in (self._near, self._px_at, self._py_at, *self._strips.values())])
            self._paint()
            if (moving or self._hops) and self.win.winfo_exists():
                self._frame_job = motion.next_frame(self.win, self._frame, now)
                return
        except tk.TclError:
            pass
        motion._fine_timer(False)

    # ── Pointer ────────────────────────────────────────────

    def _on_cursor(self, e: tk.Event) -> None:
        if self._mode:
            return
        spot = self._hit(e.x, e.y)
        self._hov = spot.get("idx") if spot else None
        self.cv.config(cursor="hand2" if spot else "arrow")
        if not self.group["apps"]:
            return
        if self._near.target == 0 and self._near.value < 0.05:     # coming in: start right here
            self._px_at.snap(e.x)
            self._py_at.snap(e.y)
        self._px_at.target, self._py_at.target = e.x, e.y
        self._near.target = 1.0
        self._wake()

    def _on_leave(self, _e=None) -> None:
        if self._mode in ("reorder", "drag"):
            return
        self._near.target = 0.0
        self._hov = None
        self.cv.config(cursor="arrow")
        self._hide_name()
        if self.group["apps"]:
            self._wake()

    def _on_motion(self, e: tk.Event) -> None:
        if self._mode == "drag":
            self._mouse = e.x_root, e.y_root
        super()._on_motion(e)

    def _on_press(self, e: tk.Event) -> None:
        self._mouse = None
        super()._on_press(e)
        if self._mode == "drag":
            self._near.target = 0.0
            self._hov = None
            self._hide_name()
            if self.group["apps"]:
                self._wake()

    def _on_motion_extra(self, e: tk.Event) -> None:
        if self._mode == "reorder" and self._drag_idx is None:
            self._hide_name()
        super()._on_motion_extra(e)

    def _on_release_extra(self, e: tk.Event) -> None:
        super()._on_release_extra(e)
        self._mode, self._mouse = "", None
        if 0 <= e.x < self.W and 0 <= e.y < self.H:
            self._on_cursor(e)                  # still on an icon: keep it large, with its name
        else:
            self._on_leave(e)

    def _clicked(self, spot) -> None:
        """One click opens the app (a habitual double-click opens it once)."""
        i = spot.get("idx") if spot else None
        if i is None or i >= len(self.group["apps"]):
            return
        path, now = self.group["apps"][i]["path"], time.time()
        if self._launched[0] == path and now - self._launched[1] < 0.8:
            return
        self._launched = (path, now)
        self._launch(i, path)

    def _launch(self, idx, path) -> None:
        self._hops[idx] = time.perf_counter()
        self._wake()
        self.mgr.open_app(path)

    def _reorder(self, src: int, dst: int) -> None:
        apps = self.group["apps"]
        apps.insert(dst, apps.pop(src))
        self._near.snap(0.0)

    # ── Its place: the middle of an edge ───────────────────

    def _spot_on(self, area) -> tuple[int, int]:
        """Its corner, at its own edge of this screen and with the size it has."""
        left, top, right, bottom = area
        (w, h), gap, edge = self.size_px, tk.px(EDGE * self.k), self.edge
        if edge in ("left", "right"):
            return left + gap if edge == "left" else right - gap - w, top + (bottom - top - h) // 2
        return left + (right - left - w) // 2, bottom - gap - h if edge == "bottom" else top + gap

    def _on_edge(self, edge: str, area) -> tuple[int, int, int, int]:
        """The rect it would have at that edge."""
        blk, size = self._home_block(), (self.W, self.H)
        before = {key: blk.get(key) for key in ("edge", "x", "y")}
        blk.update(edge=edge, x=(area[0] + area[2]) // 2, y=(area[1] + area[3]) // 2)
        self._take_size()
        rect = (*self._spot_on(area), *self.size_px)
        self.W, self.H = size
        for key, value in before.items():
            if value is None:
                blk.pop(key, None)
            else:
                blk[key] = value
        return rect

    def _nearest_edge(self, x, y, area) -> str:
        """The edge the mouse is closest to while the dock is held at (x, y)."""
        w, h = self.size_px
        px, py = self._mouse or (x + w / 2, y + h / 2)
        across, down = (px - area[0]) / (area[2] - area[0]), (py - area[1]) / (area[3] - area[1])
        away = {"bottom": 1 - down, "top": down, "left": across, "right": 1 - across}
        away[self.edge] -= 0.04                     # no flickering halfway
        return min(away, key=away.get)

    def _settle(self, x, y) -> tuple[int, int]:
        """A saved spot only says which screen."""
        area = area_for(self.win, x, y, 40, 40)
        self._fit_scale(area)
        self._take_size()
        return self._spot_on(area)

    MAGNETIC = False            # it only knows four places

    def _landing(self, x, y, area):
        """Where it goes when it is let go here (with its size there)."""
        return self._on_edge(self._nearest_edge(x, y, area), area)

    def _snapped(self, x, y, area):
        """Let go: turn when it goes to another kind of edge."""
        edge = self._nearest_edge(x, y, area)
        old = self.size_px
        self._home_block().update(edge=edge, x=(area[0] + area[2]) // 2, y=(area[1] + area[3]) // 2)
        self._take_size()
        spot = self._spot_on(area)
        if self.size_px != old:                     # start turned, under the mouse, and slide on from there
            w, h = self.size_px
            px, py = self._mouse or (x + old[0] / 2, y + old[1] / 2)
            self.win._motion_glide = None
            at = clamp(round(px - w / 2), round(py - h / 2), w, h, area, margin=tk.px(EDGE * self.k))
            self.win.geometry(f"{self.W}x{self.H}+{at[0]}+{at[1]}")
            self.cv.config(width=self.W, height=self.H)
        self._near.snap(0.0)
        self._home_block().update(x=spot[0], y=spot[1])
        self.redraw()
        return spot

    def move_to(self, edge: str) -> None:
        """Go to another edge of this screen."""
        old, area = self.size_px, area_for(self.win, *self.rect())
        self._home_block()["edge"] = edge
        self._take_size()
        x, y = self._spot_on(area)
        self._home_block().update(x=x, y=y)
        self._hide_name()
        self._near.snap(0.0)
        if self.size_px == old:
            motion.glide(self.win, x, y, ms=220, done=self._save_geometry)
        else:                                       # it turns: straight to its new place
            self.win._motion_glide = None
            self.win.geometry(f"{self.W}x{self.H}+{x}+{y}")
            self.cv.config(width=self.W, height=self.H)
            self._save_geometry()
        self.redraw()
        self.mgr.make_room(self, (x, y, *self.size_px))

    def _refresh_size(self) -> None:
        """More or fewer icons: stay in the middle."""
        old, blk = self.rect(), self._home_block()
        self.win._motion_glide = None
        x, y = self._settle(old[0], blk.get("y", old[1]))
        if (x, y, *self.size_px) == old:
            return
        self.win.geometry(f"{self.W}x{self.H}+{x}+{y}")
        self.cv.config(width=self.W, height=self.H)
        self._save_geometry()
        self.mgr.make_room(self, (x, y, *self.size_px))

    def destroy(self) -> None:
        self._hide_name()
        super().destroy()


def name_bubble(text: str, t, scale: float = 1.0) -> Image.Image:
    """A small rounded label with a soft shadow (RGBA), at a screen's scale."""
    from desktop_widgets.widgets.media_widget import _best_font, _truncate
    k, pad = 3 if scale <= 1.5 else 4, 8
    font = _best_font(text, _th.PIL_SEMI, 13 * k)
    text = _truncate(text, font, 260 * k)
    w, h = round(font.getlength(text) / k) + 24, 28
    size = ((w + 2 * pad) * k, (h + 2 * pad) * k)
    shape = Image.new("L", size)
    box = (pad * k, pad * k, (pad + w) * k - 1, (pad + h) * k - 1)
    ImageDraw.Draw(shape).rounded_rectangle(box, radius=8 * k, fill=255)
    out = Image.new("RGBA", size, (0, 0, 0, 255))
    out.putalpha(ImageChops.offset(shape, 0, 2 * k).filter(ImageFilter.GaussianBlur(3 * k)).point(lambda v: v * 2 // 5))
    d = ImageDraw.Draw(out)
    fill = _th.mix(t.bg, t.txt, 0.08) if not is_light(t) else "#ffffff"
    d.rounded_rectangle(box, radius=8 * k, fill=fill, outline=_th.mix(t.bg, t.txt, 0.18), width=k)
    d.text(((pad + w / 2) * k, (pad + h / 2) * k), text, fill=t.txt, font=font, anchor="mm")
    return out.resize((round((w + 2 * pad) * scale), round((h + 2 * pad) * scale)), Image.Resampling.LANCZOS)
