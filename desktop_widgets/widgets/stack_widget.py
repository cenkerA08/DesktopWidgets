"""
stack_widget.py — Apps in tabs: several groups of apps in one widget.

The tabs are at the top; click one, or scroll the mouse wheel over them, to
switch. Everything else (reordering, dragging apps out, dropping shortcuts in)
works like the Icons type: `group` is whichever tab is showing.

Data: data["stacks"] = [{id, name, groups: [group ids], active, units, x, y}].
The groups themselves stay in data["groups"].
"""
from __future__ import annotations
from desktop_widgets.ui import scaled as tk
from typing import TYPE_CHECKING

import desktop_widgets.config as config
from desktop_widgets.ui import motion
import desktop_widgets.theme as _th
from desktop_widgets.theme import PAD
from desktop_widgets.widgets.group_widget import GroupWidget
from desktop_widgets.ui.drawing import rounded_rect

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

TAB_Y = 12          # the row of tabs
TAB_H = 28
TAB_PAD = 11        # space inside a tab, left and right
TAB_GAP = 2
TAB_ROW = 32        # from one row of tabs to the next


def split_rows(widths: list, room: float) -> list:
    """[(first, end)] per row: as few rows as possible, and evenly filled, so
    four tabs become two and two rather than three and one."""
    def rows(limit):
        out, start, x = [], 0, 0
        for i, w in enumerate(widths):
            if i > start and x + w > limit:
                out.append((start, i))
                start, x = i, 0
            x += w + TAB_GAP
        return out + [(start, len(widths))] if widths else []
    best = rows(room)
    for limit in sorted({sum(widths[a:b]) + TAB_GAP * (b - a - 1)
                         for a in range(len(widths)) for b in range(a + 1, len(widths) + 1)}):
        if limit >= max(widths) and limit <= room and len(rows(limit)) == len(best):
            return rows(limit)
    return best


class StackWidget(GroupWidget):
    MIN_UNITS = 2

    def __init__(self, mgr: "Manager", stack: dict) -> None:
        self.stack = stack
        self.mgr = mgr
        self._tab_hov: int | None = None
        self._flip_token = None             # the running switch animation
        self._tab_centers: list = []
        self._tabs, self._tabs_key = [], None
        self._indicator = None
        super().__init__(mgr, self.group)
        self.cv.bind("<MouseWheel>", self._wheel)
        self._wheel_bound = True            # the wheel is shared with the tabs

    # ── The tab that is showing ────────────────────────────

    def _groups(self) -> list[dict]:
        by_id = {g["id"]: g for g in self.mgr.data["groups"]}
        return [by_id[gid] for gid in self.stack.get("groups", []) if gid in by_id]

    @property
    def group(self) -> dict:
        groups = self._groups()
        if not groups:
            return {"id": None, "name": self.stack.get("name", "Apps"), "apps": []}
        return groups[self.active_index]

    @group.setter
    def group(self, value) -> None:
        pass        # GroupWidget assigns it in __init__; the tabs decide themselves

    @property
    def active_index(self) -> int:
        return max(0, min(self.stack.get("active", 0), len(self._groups()) - 1))

    def _home_block(self):
        return self.stack

    # ── Size: tall enough for the fullest tab, so switching never resizes ──

    @property
    def style(self) -> str:
        return "icons"

    @property
    def body_top(self) -> int:
        return max([y for _x1, _x2, y, _name in self._tab_layout()], default=TAB_Y) + TAB_H + 10

    @property
    def _natural_h(self) -> int:
        most = max([len(g["apps"]) for g in self._groups()] + [1])
        return max(150, self.grid_h(most, self.body_top))

    # ── Switching ──────────────────────────────────────────

    def flip_to(self, index: int, animate: bool = True) -> None:
        groups = self._groups()
        if not groups:
            return
        index %= len(groups)
        old = self.active_index
        if index == old:
            return
        old_at = self._tab_centers[old] if old < len(self._tab_centers) else None
        old_group, old_offset = self.group, getattr(self, "_row_offset", 0)
        self.stack["active"] = index
        self._row_offset = 0
        self._hov = None
        if self._motion is not None:
            self._motion.springs.clear()
        config.save(self.mgr.data)
        self._flip_token = None
        self.redraw()                        # one redraw; the animation only moves items
        if animate and motion.enabled():
            self._play_flip(1 if index > old else -1, old_at, old_group, old_offset)

    def flip(self, step: int) -> None:
        self.flip_to(self.active_index + step)

    def _edge_masks(self) -> list:
        """Strips of glass over the sides, so sliding icons disappear neatly at
        the widget's edges instead of running over its border."""
        from PIL import ImageTk
        surface, top, side, k = self._glass_image(), self.body_top - 4, PAD - 4, self.k
        self._mask_photos = [ImageTk.PhotoImage(surface.crop([tk.px(v * k) for v in box]), master=self.cv) for box in
                             ((0, top, side, self.H), (self.W - side, top, self.W, self.H))]
        return [self.cv.create_image(x, top, image=photo, anchor="nw")
                for x, photo in zip((0, self.W - side), self._mask_photos)]

    def _play_flip(self, direction: int, old_at, old_group, old_offset) -> None:
        """Swipe between folders like pages: the old apps slide out one side
        while the new ones slide in from the other; the pill behind the tab follows."""
        cv = self.cv
        t = self._theme()
        travel = self.W - PAD
        new_items = [it for item, label, _r in (self._motion.items.values() if self._motion else ())
                     for it in (item, label) if it and cv.type(it)]
        old_items = [it for _i, _box, item, label, _r in
                     self._icon_cells(t, old_group["apps"], old_offset, still=True) for it in (item, label)]
        for it in new_items:
            cv.move(it, travel * direction, 0)
        masks = self._edge_masks()
        indicator = self._indicator
        label = f"tab{self.active_index}"
        at = None                               # where the pill is on its way to the new tab
        if indicator and cv.type(indicator) and old_at is not None:
            new_at, at = self._tab_centers[self.active_index], old_at
            cv.move(indicator, old_at[0] - new_at[0], old_at[1] - new_at[1])
            cv.tag_raise("tab")                 # the pill passes behind the names
            cv.itemconfigure(label, fill=t.txt2)
        token = object()
        self._flip_token = token
        moved = [0.0]

        def step(_t, e):
            nonlocal at
            if self._flip_token is not token:
                return                          # a newer flip or redraw took over
            delta = -travel * direction * e - moved[0]
            moved[0] += delta
            for it in new_items + old_items:
                if cv.type(it):
                    cv.move(it, delta, 0)
            if at is not None and cv.type(indicator):
                to = [a + (b - a) * e for a, b in zip(old_at, new_at)]
                cv.move(indicator, to[0] - at[0], to[1] - at[1])
                at = to
                if e > 0.7:                     # nearly there: dark on the pill
                    cv.itemconfigure(label, fill=t.bg)

        def done():
            for it in old_items + masks:
                cv.delete(it)
            if self._flip_token is token:
                self._flip_token = None
        motion.animate(cv, 320, step, done, ease=motion.ease_in_out)

    def _wheel(self, e) -> str | None:
        if self._mode or not e.delta:
            return None
        if e.y < self.body_top or e.state & 1:      # over the tabs, or Shift
            self.flip(-1 if e.delta > 0 else 1)
            return "break"
        return self._scroll_tiles(e)

    # ── Tabs ───────────────────────────────────────────────

    def _draw_top(self, t) -> None:
        tabs = self._tab_layout()
        self._tab_centers = [((x1 + x2) / 2, y) for x1, x2, y, _name in tabs]
        self._tabs_end = max([x2 for _x1, x2, y, _name in tabs if y == TAB_Y], default=0)
        font, active = _th.TYPE["strong"], self.active_index
        self._indicator = None
        for i, (x1, x2, y1, name) in enumerate(tabs):
            y2 = y1 + TAB_H
            if i == active:                         # the one that is open: a filled pill
                self._indicator = rounded_rect(self.cv, x1, y1, x2, y2, TAB_H // 2, fill=t.txt)
            elif i == self._tab_hov:
                rounded_rect(self.cv, x1, y1, x2, y2, TAB_H // 2, fill=_th.mix(t.bg, t.txt, 0.14))
            self.cv.create_text((x1 + x2) // 2, y1 + TAB_H // 2, text=name, font=font, tags=("tab", f"tab{i}"),
                                fill=t.bg if i == active else t.txt if i == self._tab_hov else t.txt2)
            self._spots.append({"x1": x1, "y1": y1, "x2": x2, "y2": y2, "tab": i,
                                "click": lambda k=i: self.flip_to(k),
                                "right": lambda: self.mgr.widget_menu(self)})

    def _tools_fit(self) -> bool:
        return self._tabs_end < self.W - 74

    def _tab_layout(self) -> list:
        """[(x1, x2, y, name)] of every tab. All of them are always visible: what
        does not fit next to each other goes on another row."""
        left, room = PAD - 4, self._natural_w - 2 * (PAD - 4)
        names = tuple(g["name"] for g in self._groups())
        key = (names, room, self.k)
        if self._tabs_key == key:
            return self._tabs
        font = tk.Font(self.mgr.root, _th.TYPE["strong"], self.k)
        shown = []
        for name in names:
            while len(name) > 1 and font.measure(name) > room - 2 * TAB_PAD:
                name = name[:-2].rstrip(".… ") + "…"
            shown.append((name, font.measure(name)))
        # A little less space inside the tabs is better than a second row.
        spare = (room - sum(w for _n, w in shown) - TAB_GAP * (len(shown) - 1)) // (2 * max(1, len(shown)))
        pad = max(7, min(TAB_PAD, spare)) if spare >= 7 else TAB_PAD
        widths = [w + 2 * pad for _n, w in shown]
        self._tabs = []
        for row, (a, b) in enumerate(split_rows(widths, room)):
            x = left
            for (name, _w), width in zip(shown[a:b], widths[a:b]):
                self._tabs.append((x, x + width, TAB_Y + row * TAB_ROW, name))
                x += width + TAB_GAP
        self._tabs_key = key
        return self._tabs

    # ── Pointer ────────────────────────────────────────────

    def _on_cursor(self, e: tk.Event) -> None:
        super()._on_cursor(e)
        tab = None if self._mode else (self._hit(e.x, e.y) or {}).get("tab")
        if tab != self._tab_hov and self._flip_token is None:
            self._tab_hov = tab
            self.redraw()

    def _on_leave(self, _e=None) -> None:
        super()._on_leave(_e)
        if self._tab_hov is not None and not self._mode and self._flip_token is None:
            self._tab_hov = None
            self.redraw()

    def _add(self) -> None:
        if self.group.get("id") is not None:
            super()._add()

    def _on_wmdrop(self, paths: list) -> None:
        if self.group.get("id") is not None:
            super()._on_wmdrop(paths)
