"""
dock_widget.py — The Apps widget as a dock.

One slim bar of icons without a title. Icons grow as the pointer passes, the
app's name floats above the bar, and one click opens it. Drag the bar by any
empty spot. Everything else (adding, reordering, dragging apps out, dropping
shortcuts in) is inherited from the Apps widget.
"""
from __future__ import annotations

import math
import time
import tkinter as tk
from typing import TYPE_CHECKING

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageTk

import desktop_widgets.config as config
import desktop_widgets.theme as _th
from desktop_widgets.services import running
from desktop_widgets.services.screens import area_for
from desktop_widgets.theme import is_light
from desktop_widgets.ui import motion
from desktop_widgets.ui.app_cards import app_tone, _blend
from desktop_widgets.ui.drawing import card_image, key_out
from desktop_widgets.ui.tiles import icon_image, _rgb
from desktop_widgets.widgets.group_widget import GroupWidget

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

SIDE = 14               # space at both ends
GROW = 1.55             # how large the icon under the pointer gets
FOOT = 16               # below the icons: the "open" pill


class DockWidget(GroupWidget):
    HEADER = False
    MIN_W = MIN_H = 40

    def __init__(self, mgr: "Manager", group: dict) -> None:
        self._near = motion.Spring(0.0, stiffness=240, damping=0.9)     # pointer over the dock: 0..1
        self._px_at = motion.Spring(0.0, stiffness=900, damping=1.0)    # follows the pointer
        self._py_at = motion.Spring(0.0, stiffness=900, damping=1.0)
        self._hops: dict = {}                                           # app index -> launch hop start
        self._frame_job = None
        self._frame_last = 0.0
        self._sprites: dict = {}
        self._base = None
        self._base_key = None
        self._item = None
        self._bubble = None
        self._bubble_text = None
        self._launched = ("", 0.0)
        super().__init__(mgr, group)

    # A dock is never collapsed, whatever the saved data or a layout says.
    @property
    def _collapsed(self) -> bool:
        return False

    @_collapsed.setter
    def _collapsed(self, _value) -> None:
        pass

    def toggle_collapse(self) -> None:
        pass

    def place(self, x, y, collapsed=False, **_):
        super().place(x, y, collapsed=False)

    def _edge(self, x: int, y: int) -> str:
        return ""                       # sized by its icons

    # ── Sizing ─────────────────────────────────────────────

    @property
    def _icon(self) -> int:
        return round(_th.ICON_SZ * 0.79)

    @property
    def _pitch(self) -> int:
        return self._icon + {"compact": 5, "spacious": 13}.get(self.mgr.data.get("cell_size"), 8)

    @property
    def _row_h(self) -> int:
        return self._icon + 20

    def _per_row(self, room: int) -> int:
        n = max(1, len(self.group["apps"]))
        return max(1, min(n, (room - 2 * SIDE) // self._pitch))

    def _rows(self, per: int) -> int:
        return max(1, -(-len(self.group["apps"]) // per))

    @property
    def _natural_w(self) -> int:
        if not self.group["apps"]:
            return 210
        x, y = self.group.get("x", 60), self.group.get("y", 60)
        left, _t, right, _b = area_for(self.win, x, y, 60, 60)
        per = self._per_row(right - left - 40)
        # With only a few icons there must still be room for them to grow.
        return 2 * SIDE + max(per * self._pitch, round(per * self._icon + self._icon * GROW))

    @property
    def _natural_h(self) -> int:
        rows = self._rows(self._per_row(self._natural_w)) if self.group["apps"] else 1
        return round(self._icon * GROW) + 10 + FOOT + (rows - 1) * self._row_h

    def _spot(self, i: int, per: int, rows: int):
        """Resting centre x and baseline y of icon i."""
        n = len(self.group["apps"])
        row = i // per
        count = per if row < rows - 1 else n - per * (rows - 1)
        x = self.W / 2 + (i % per - (count - 1) / 2) * ((self.W - 2 * SIDE) / per)
        return x, self.H - FOOT - (rows - 1 - row) * self._row_h

    # ── Drawing ────────────────────────────────────────────

    def _draw(self) -> None:
        self._spots.clear(); self._refs.clear()
        t, apps, gid = self._theme(), self.group["apps"], self.group["id"]
        r = config.get_corner_radius(self.mgr.data)
        key = (self.W, self.H, r, t.bg, t.border)
        if key != self._base_key:
            self._base_key = key
            self._base = card_image(self.W, self.H, r, t.bg, t.border)
            k = 3
            inner = Image.new("L", (self.W * k, self.H * k))
            ImageDraw.Draw(inner).rounded_rectangle((k, k, (self.W - 1) * k - 1, (self.H - 1) * k - 1),
                                                    radius=max(0, r - 1) * k, fill=255)
            self._inner = inner.reduce(k)
            # The glow starts below the top edge, like the media widget's.
            ramp = Image.linear_gradient("L").resize((self.W, self.H))
            self._inner = ImageChops.multiply(self._inner, ramp.point(lambda v: min(255, round(v * 1.7))))
        if not apps:
            self._item = None
            self.cv.create_text(self.W // 2 - 48, self.H // 2, text=_th.ICON["add"], fill=t.txt2,
                                font=(_th.ICON_FONT, -14))
            self.cv.create_text(self.W // 2 + 8, self.H // 2, text="Add apps", fill=t.txt, font=_th.TYPE["strong"])
            self._spots.append({"x1": self.W // 2 - 70, "y1": 12, "x2": self.W // 2 + 60, "y2": self.H - 12,
                                "click": lambda: self.mgr.add_app(gid)})
            return
        running.watch(a["path"] for a in apps)
        per = self._per_row(self.W)
        rows = self._rows(per)
        self._centres = [self._spot(i, per, rows) for i in range(len(apps))]
        half = self._pitch / 2
        for i, (app, (x, y)) in enumerate(zip(apps, self._centres)):
            p, n = app["path"], app["name"]
            self._spots.append({
                "x1": x - half, "y1": y - self._icon - 4, "x2": x + half - 1, "y2": y + FOOT - 4, "idx": i,
                "dbl": lambda: None,            # one click already opened it
                "right": lambda pa=p, na=n: self.mgr.app_ctx(pa, na, gid),
            })
        self._item = self.cv.create_image(0, 0, anchor="nw")
        self._paint()

    def _sprite(self, app, t):
        """(icon with its soft shadow at full size, padding, colour)."""
        size = round(self._icon * GROW)
        key = (app["path"], app.get("icon_path"), size, t.bg, t.accent)
        if key not in self._sprites:
            if len(self._sprites) > 120:
                self._sprites.clear()
            pad = 8
            icon = icon_image(app, size * 2, t.accent).resize((size, size), Image.Resampling.LANCZOS)
            sprite = Image.new("RGBA", (size + 2 * pad,) * 2)
            shade = Image.new("L", sprite.size)
            shade.paste(icon.getchannel("A").point(lambda a: round(a * (0.22 if is_light(t) else 0.4))), (pad, pad + 3))
            sprite.putalpha(shade.filter(ImageFilter.GaussianBlur(2.5)))
            sprite.alpha_composite(icon, (pad, pad))
            self._sprites[key] = (sprite, size, app_tone(app, t))
        return self._sprites[key]

    def _layout_now(self):
        """[(centre x, baseline y, size)] of every icon at this moment."""
        near = max(0.0, min(1.0, self._near.value))
        px, py, base = self._px_at.value, self._py_at.value, self._icon
        if near < 0.004 or self._drag_idx is not None:
            return [(x, y, float(base)) for x, y in self._centres]
        reach = self._pitch * 2.4
        rows: dict = {}
        for i, (x, y) in enumerate(self._centres):
            away = math.hypot(px - x, max(0.0, abs(py - (y - base / 2)) - base) * 1.6) / reach
            k = max(0.0, 1 - away)
            rows.setdefault(y, []).append((i, x, base * (1 + (GROW - 1) * near * k * k * (3 - 2 * k))))
        out = [None] * len(self._centres)
        for y, row in rows.items():
            total = sum(size for _i, _x, size in row)
            if len(row) == 1 or total <= len(row) * base + 0.5:
                for i, x, size in row:
                    out[i] = (x, y, size)
                continue
            # Neighbours make room: the icons share the row's own width.
            first, last = row[0][1] - base / 2, row[-1][1] + base / 2
            slack = max(0.0, min(first - 6, self._icon * (GROW - 1) / 2)) * near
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
        return abs(math.sin(p * math.pi * 2)) * (1 - p) * 13

    def _compose(self) -> Image.Image:
        t, apps, now = self._theme(), self.group["apps"], time.perf_counter()
        light, bg = is_light(t), _rgb(t.bg)
        places = self._layout_now()
        base = self._icon
        # Every icon throws a little of its own colour on the bar.
        k = 4
        glow = Image.new("RGB", (max(1, self.W // k), max(1, self.H // k)), bg)
        d = ImageDraw.Draw(glow)
        for app, (x, y, size) in zip(apps, places):
            up = (size / base - 1) / (GROW - 1)
            r = size * 0.62 / k
            color = _blend(bg, self._sprite(app, t)[2], (0.24 + 0.42 * up) * (0.75 if light else 1))
            d.ellipse((x / k - r, (y - 6) / k - r * 0.8, x / k + r, (y - 6) / k + r * 0.8), fill=color)
        glow = glow.filter(ImageFilter.GaussianBlur(5)).resize((self.W, self.H), Image.Resampling.BILINEAR)
        out = self._base.copy()
        out.paste(glow, (0, 0), self._inner)
        order = sorted(range(len(apps)), key=lambda i: places[i][2])         # the biggest on top
        d = ImageDraw.Draw(out)
        for i in order:
            x, y, size = places[i]
            sprite, full, tone = self._sprite(apps[i], t)
            if running.is_running(apps[i]["path"]):
                w = 4 + 2 * (size - base) / base
                pill = Image.new("L", (round(2 * w) * 4, 12))
                ImageDraw.Draw(pill).rounded_rectangle((0, 0, pill.width - 1, 11), radius=6, fill=255)
                pill = pill.reduce(4)
                out.paste(tone + (255,), (round(x - pill.width / 2), y + 6), pill)
            scale = size / full
            side = max(8, round(sprite.width * scale))
            icon = sprite.resize((side, side), Image.Resampling.BICUBIC, reducing_gap=2.0)
            if i == self._drag_idx:
                icon.putalpha(icon.getchannel("A").point(lambda a: a * 2 // 5))
            top = y - size - 8 * scale - self._hop(i, now)
            at = (round(x - side / 2), round(top))
            if at[0] >= 0 and at[1] >= 0:
                out.alpha_composite(icon, at)
            else:
                out.alpha_composite(icon, (max(0, at[0]), max(0, at[1])), (max(0, -at[0]), max(0, -at[1])))
        if self._drag_over is not None and self._drag_idx is not None and self._drag_over != self._drag_idx \
                and self._drag_over < len(places):
            x, y, _s = places[self._drag_over]
            side = -1 if self._drag_over < self._drag_idx else 1
            x += side * self._pitch / 2
            d.rounded_rectangle((x - 1.5, y - base, x + 1.5, y), radius=1.5, fill=_rgb(t.accent) + (255,))
        return key_out(out)

    def _paint(self) -> None:
        if self._item is None or not self.cv.type(self._item):
            return
        self._photo = ImageTk.PhotoImage(self._compose(), master=self.cv)
        self.cv.itemconfigure(self._item, image=self._photo)
        self._show_name()

    # ── The name above the bar ─────────────────────────────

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
        look = (apps[i]["name"], t.bg, t.txt)
        if self._bubble is None:
            from desktop_widgets.ui.layered import LayeredWindow
            self._bubble = LayeredWindow(self.mgr.root, 0, 0, 1, 1, click_through=True)
        if self._bubble_text != look:
            self._bubble_text = look
            self._bubble_image = name_bubble(look[0], t)
        x, y, size = self._layout_now()[i]
        w, h = self._bubble_image.size
        left, top, right, _b = area_for(self.win, *self.rect())
        wx, wy = self._win_x(), self._win_y()
        bx = max(left + 2, min(right - w - 2, round(wx + x - w / 2)))
        by = round(wy + y - size - h - 2)
        by = min(by, wy - h + 6)
        if by < top:                                # no room above: hang below the bar
            by = wy + self.H - 4
        self._bubble.show(self._bubble_image, bx, by, opacity=round(255 * near))

    def _hide_name(self) -> None:
        if self._bubble is not None:
            self._bubble.destroy()
            self._bubble = self._bubble_text = None

    # ── Motion ─────────────────────────────────────────────

    def _wake(self) -> None:
        if not motion.enabled():
            for spring in (self._near, self._px_at, self._py_at):
                spring.snap(spring.target)
            self._hops.clear()
            self._paint()
        elif self._frame_job is None:
            self._frame_last = time.perf_counter()
            motion._fine_timer(True)
            self._frame_job = self.win.after(motion.FRAME_MS, self._frame)

    def _frame(self) -> None:
        self._frame_job = None
        try:
            now = time.perf_counter()
            dt, self._frame_last = min(0.05, now - self._frame_last), now
            moving = any([s.step(dt) for s in (self._near, self._px_at, self._py_at)])
            self._paint()
            if (moving or self._hops) and self.win.winfo_exists():
                self._frame_job = self.win.after(motion.FRAME_MS, self._frame)
                return
        except tk.TclError:
            pass
        motion._fine_timer(False)

    # ── Pointer ────────────────────────────────────────────

    def _on_hover_direct(self, e: tk.Event) -> None:
        if self._mode:
            return
        spot = self._hit(e.x, e.y)
        self._hov = spot.get("idx") if spot else None
        self.cv.config(cursor="hand2" if spot else "fleur")
        if not self.group["apps"]:
            return
        if self._near.target == 0 and self._near.value < 0.05:     # coming in: start right here
            self._px_at.snap(e.x)
            self._py_at.snap(e.y)
        self._px_at.target, self._py_at.target = e.x, e.y
        self._near.target = 1.0
        self._wake()

    def _on_cursor(self, e: tk.Event) -> None:
        self._on_hover_direct(e)

    def _on_leave(self, e) -> None:
        if self._mode in ("reorder", "drag"):
            return
        self._near.target = 0.0
        self._hov = None
        self.cv.config(cursor="arrow")
        self._hide_name()
        if self.group["apps"]:
            self._wake()

    def _on_press(self, e: tk.Event) -> None:
        # No title bar: any spot without an icon moves the dock.
        self._px, self._py = e.x, e.y
        self._moved = False
        self._mode = "" if self._hit(e.x, e.y) else "drag"
        if self._mode == "drag":
            self._near.target = 0.0
            self._hov = None
            self._hide_name()
            if self.group["apps"]:
                self._wake()
        self._on_press_extra(e)

    def _on_motion_extra(self, e: tk.Event) -> None:
        if self._mode == "reorder" and self._drag_idx is None:
            self._hide_name()
        super()._on_motion_extra(e)

    def _on_release_extra(self, e: tk.Event) -> None:
        super()._on_release_extra(e)
        if 0 <= e.x < self.W and 0 <= e.y < self.H:
            self._on_hover_direct(e)            # still on an icon: keep it large, with its name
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
        self.mgr.launch(path)

    def _reorder(self, src: int, dst: int) -> None:
        apps = self.group["apps"]
        apps.insert(dst, apps.pop(src))
        self._near.snap(0.0)

    def _refresh_size(self) -> None:
        """Grow from the middle, so a centred dock stays centred."""
        old_w = self.W
        super()._refresh_size()
        if self.W != old_w:
            from desktop_widgets.services.screens import clamp
            x, y = self._win_x() + (old_w - self.W) // 2, self._win_y()
            x, y = clamp(x, y, self.W, self.H, area_for(self.win, x, y, self.W, self.H))
            self.win.geometry(f"+{x}+{y}")
            self._save_geometry()

    def destroy(self) -> None:
        self._hide_name()
        super().destroy()


def name_bubble(text: str, t) -> Image.Image:
    """A small rounded label with a soft shadow (RGBA)."""
    from desktop_widgets.widgets.media_widget import _best_font, _truncate
    k, pad = 3, 8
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
    return out.resize((w + 2 * pad, h + 2 * pad), Image.Resampling.LANCZOS)
