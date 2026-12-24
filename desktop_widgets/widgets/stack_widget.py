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
ARROW_W = 22        # scroll arrows, only there when the tabs do not fit


class StackWidget(GroupWidget):
    MIN_UNITS = 2

    def __init__(self, mgr: "Manager", stack: dict) -> None:
        self.stack = stack
        self.mgr = mgr
        self._tab_hov: int | None = None
        self._flip_token = None             # the running switch animation
        self._tab_centers: list = []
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
        return TAB_Y + TAB_H + 10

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
        old_x = self._tab_centers[old] if old < len(self._tab_centers) else None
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
            self._play_flip(1 if index > old else -1, old_x, old_group, old_offset)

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

    def _play_flip(self, direction: int, old_x, old_group, old_offset) -> None:
        """Swipe between folders like pages: the old apps slide out one side
        while the new ones slide in from the other; the tab underline follows."""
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
        new_x = None
        if indicator and cv.type(indicator) and old_x is not None:
            new_x = self._tab_centers[self.active_index]
            half = new_x - cv.coords(indicator)[0]
            cv.move(indicator, old_x - new_x, 0)
        token = object()
        self._flip_token = token
        moved = [0.0]

        def step(_t, e):
            if self._flip_token is not token:
                return                          # a newer flip or redraw took over
            delta = -travel * direction * e - moved[0]
            moved[0] += delta
            for it in new_items + old_items:
                if cv.type(it):
                    cv.move(it, delta, 0)
            if new_x is not None and cv.type(indicator):
                x = old_x + (new_x - old_x) * e
                cv.move(indicator, x - (cv.coords(indicator)[0] + half), 0)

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
        tabs, overflow, (left, right) = self._tab_layout()
        self._tab_centers = [(x1 + x2) / 2 for x1, x2, _name in tabs]
        self._tabs_end = tabs[-1][1] if tabs else 0
        y1, y2, cy = TAB_Y, TAB_Y + TAB_H, TAB_Y + TAB_H // 2
        font, active = _th.TYPE["strong"], self.active_index
        self._indicator = None
        for i, (x1, x2, name) in enumerate(tabs):
            if x1 < left - 1 or x2 > right + 1:
                continue
            if i == active:                         # the one that is open: a filled pill
                self._indicator = rounded_rect(self.cv, x1, y1, x2, y2, TAB_H // 2, fill=t.txt)
            elif i == self._tab_hov:
                rounded_rect(self.cv, x1, y1, x2, y2, TAB_H // 2, fill=_th.mix(t.bg, t.txt, 0.14))
            self.cv.create_text((x1 + x2) // 2, cy, text=name, font=font,
                                fill=t.bg if i == active else t.txt if i == self._tab_hov else t.txt2)
            self._spots.append({"x1": x1, "y1": y1, "x2": x2, "y2": y2, "tab": i,
                                "click": lambda k=i: self.flip_to(k),
                                "right": lambda: self.mgr.widget_menu(self)})
        if overflow:
            for side, x, step in (("chevron_left", left - ARROW_W // 2 - 2, -1),
                                  ("chevron_right", right + ARROW_W // 2 + 2, 1)):
                self.cv.create_text(x, cy, text=_th.ICON[side], fill=t.txt2, font=(_th.ICON_FONT, -11))
                self._spots.append({"x1": x - ARROW_W // 2, "y1": y1, "x2": x + ARROW_W // 2,
                                    "y2": y2, "click": lambda s=step: self.flip(s)})

    def _tools_fit(self) -> bool:
        return self._tabs_end < self.W - 74

    def _tab_layout(self):
        """[(x1, x2, name)] for every tab in canvas coordinates, after scrolling
        so the active tab is visible; plus whether arrows are needed."""
        font = tk.Font(self.cv, _th.TYPE["strong"])
        groups = self._groups()
        names = [font.measure(g["name"]) for g in groups]
        left, right = PAD - 4, self.W - PAD + 4
        # A little less space inside the tabs is better than having to scroll them.
        spare = (right - left - sum(names) - 2 * (len(names) - 1)) // (2 * max(1, len(names)))
        overflow = spare < 6
        widths = [w + 2 * (TAB_PAD if overflow else min(TAB_PAD, spare)) for w in names]
        if overflow:
            left, right = left + ARROW_W, right - ARROW_W
        xs, x = [], 0
        for w in widths:
            xs.append((x, x + w))
            x += w + 2
        offset = 0
        if overflow and xs:
            a1, a2 = xs[self.active_index]
            offset = max(0, min(a1 - (right - left - (a2 - a1)) // 2, x - 2 - (right - left)))
        return [(left + a - offset, left + b - offset, g["name"])
                for (a, b), g in zip(xs, groups)], overflow, (left, right)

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
