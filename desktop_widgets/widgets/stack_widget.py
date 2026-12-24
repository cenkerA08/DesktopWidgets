"""
stack_widget.py — Folder stack: several app folders in one widget.

A row of category tabs sits under the header; click a tab, or scroll the
mouse wheel over the tabs, to flip between folders. Everything else (tiles,
reordering, dragging apps out, dropping shortcuts in, the + button) works
exactly like a single folder: the stack is a GroupWidget whose `group` is
whichever folder is showing.

Data: data["stacks"] = [{id, name, groups: [group ids], active, cols, x, y,
collapsed, theme_override}]. The folders themselves stay in data["groups"].
"""
from __future__ import annotations
import tkinter as tk
import tkinter.font as tkfont
from typing import TYPE_CHECKING

import time
import desktop_widgets.config as config
from desktop_widgets.ui import motion
import desktop_widgets.theme as _th
from desktop_widgets.theme import HDR_H
from desktop_widgets.widgets.group_widget import GroupWidget
from desktop_widgets.ui.drawing import rounded_rect
from desktop_widgets.ui import app_cards

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

TAB_H = 36          # height of the category tab strip
TAB_PAD = 12        # horizontal padding inside a tab
ARROW_W = 26        # scroll arrows shown when the tabs do not fit


class StackWidget(GroupWidget):
    def __init__(self, mgr: "Manager", stack: dict) -> None:
        self.stack = stack
        self.mgr = mgr
        self._slide = 0                     # (old frame-by-frame slide, no longer used)
        self._slide_job = None
        self._tab_hov: int | None = None
        self._flip_token = None             # the running switch animation
        self._tab_centers: list = []
        self._indicator = None
        super().__init__(mgr, self.group)
        self.cv.bind("<MouseWheel>", self._wheel)
        self._tile_wheel_bound = True       # the stack routes the wheel itself

    # ── The folder that is showing ─────────────────────────

    def _groups(self) -> list[dict]:
        by_id = {g["id"]: g for g in self.mgr.data["groups"]}
        return [by_id[gid] for gid in self.stack.get("groups", []) if gid in by_id]

    @property
    def group(self) -> dict:
        groups = self._groups()
        if not groups:
            return {"id": None, "name": self.stack.get("name", "Stack"), "apps": []}
        index = max(0, min(self.stack.get("active", 0), len(groups) - 1))
        return groups[index]

    @group.setter
    def group(self, value) -> None:
        pass        # GroupWidget assigns it in __init__; the stack decides itself

    @property
    def active_index(self) -> int:
        return max(0, min(self.stack.get("active", 0), len(self._groups()) - 1))

    # ── Sizing: tall enough for the biggest folder, so flipping never resizes ──

    @property
    def cols(self) -> int:
        return self.stack.get("cols", 5)

    @property
    def style(self) -> str:
        return self.stack.get("layout", "bento")

    _hugs = False                       # every tab keeps the widget's full width

    @property
    def _natural_w(self) -> int:
        if self.style != "grid":
            return self._bento_w(self.cols)
        return self.cols * _th.CELL_W + _th.PAD * 2

    @property
    def body_top(self) -> int:
        return HDR_H + TAB_H + (4 if self.style != "grid" else 0)

    @property
    def _natural_h(self) -> int:
        most = max([len(g["apps"]) for g in self._groups()] + [1])
        if self.style != "grid":
            # More apps never need fewer rows, so the fullest tab decides.
            return self.body_top + self._bento_h(app_cards.bento(most, self.cols, hug=False)[1])
        rows = max(1, -(-most // self.cols))
        return self.body_top + rows * _th.CELL_H + _th.PAD

    def place(self, x, y, collapsed=False, **_):
        super().place(self.stack.get("x", x), self.stack.get("y", y),
                      collapsed=self.stack.get("collapsed", collapsed))

    def _theme(self):
        return config.get_theme(self.mgr.data, self.stack.get("theme_override"))

    def _home_block(self):
        return self.stack

    # ── Flipping ───────────────────────────────────────────

    def flip_to(self, index: int, animate: bool = True) -> None:
        groups = self._groups()
        if not groups:
            return
        index %= len(groups)
        old = self.active_index
        if index == old:
            return
        old_x = self._tab_centers[old] if old < len(self._tab_centers) else None
        old_group, old_offset = self.group, self._row_offset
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

    def _draw_old_tiles(self, t, group, row_offset) -> list:
        """The previous folder's tiles, drawn again so they can slide away."""
        apps = group["apps"]
        if not apps:
            return []
        if self.style != "grid":
            motion_, self._motion = self._motion, None          # at rest: no hover state
            try:
                return [it for tile in self._paint_tiles(t, group, row_offset)
                        for it in (tile[5], tile[6], tile[10]) if it]
            finally:
                self._motion = motion_
        from desktop_widgets.ui.tiles import tile_photo, fit_label
        from desktop_widgets.widgets.group_widget import TILE_GAP, TILE_PAD, TILE_R
        cols = max(1, min(self.cols, (self.W - 2*_th.PAD) // _th.CELL_W))
        rows = max(1, (self.H - self.body_top - _th.PAD) // _th.CELL_H)
        tile_w, tile_h = _th.CELL_W - TILE_GAP, _th.CELL_H - TILE_GAP
        icon_sz = min(_th.ICON_SZ, tile_h - 32)
        items, start = [], row_offset * cols
        for i in range(start, min(len(apps), start + rows * cols)):
            col, row = i % cols, i // cols - row_offset
            ax, ay = _th.PAD + col * _th.CELL_W, self.body_top + row * _th.CELL_H
            photo = tile_photo(self.cv, apps[i], t, tile_w, tile_h, icon_sz,
                               TILE_PAD + 2 + icon_sz // 2, "idle", TILE_R, transparent=True)
            self._refs.append(photo)
            items.append(self.cv.create_image(ax + TILE_GAP // 2, ay + TILE_GAP // 2,
                                              image=photo, anchor="nw"))
            items.append(self.cv.create_text(ax + _th.CELL_W // 2, ay + _th.CELL_H - 17,
                                             text=fit_label(self.cv, apps[i]["name"], _th.TYPE["caption"], tile_w - 12),
                                             font=_th.TYPE["caption"], fill=t.txt3))
        return items

    def _edge_masks(self, t) -> list:
        """Strips over the side padding so sliding tiles disappear neatly at the
        widget's edges instead of running over its border."""
        from PIL import ImageTk
        from desktop_widgets.ui.drawing import card_image, key_out
        r, top, side = config.get_corner_radius(self.mgr.data), self.body_top, _th.PAD - 2
        surface = key_out(card_image(self.W, self.H, r, t.bg, t.border))    # border and corners included
        self._mask_photos = [ImageTk.PhotoImage(surface.crop(box), master=self.cv) for box in
                             ((0, top, side, self.H), (self.W - side, top, self.W, self.H))]
        return [self.cv.create_image(x, top, image=photo, anchor="nw")
                for x, photo in zip((0, self.W - side), self._mask_photos)]

    def _play_flip(self, direction: int, old_x, old_group, old_offset) -> None:
        """Swipe between folders like pages: the old apps slide out one side
        while the new ones slide in from the other; the tab underline follows."""
        cv = self.cv
        t = self._theme()
        travel = self.W - _th.PAD
        new_items = [it for item, label, _r in (self._motion.items.values() if self._motion else ())
                     for it in (item, label) if it and cv.type(it)]
        new_items += [it for it in getattr(self, "_tile_notes", ()) if cv.type(it)]
        old_items = self._draw_old_tiles(t, old_group, old_offset)
        for it in new_items:
            cv.move(it, travel * direction, 0)
        masks = self._edge_masks(t)
        indicator = self._indicator
        new_x = None
        if indicator and cv.type(indicator) and old_x is not None:
            new_x = cv.coords(indicator)[0] + 8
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
                cv.move(indicator, x - (cv.coords(indicator)[0] + 8), 0)

        def done():
            for it in old_items + masks:
                cv.delete(it)
            if self._flip_token is token:
                self._flip_token = None
        motion.animate(cv, 320, step, done, ease=motion.ease_in_out)

    def _wheel(self, e) -> str | None:
        if self._collapsed or self._mode or not e.delta:
            return None
        if HDR_H <= e.y <= HDR_H + TAB_H or e.state & 1:     # over the tabs, or Shift
            self.flip(-1 if e.delta > 0 else 1)
            return "break"
        return self._scroll_tiles(e)

    # ── Drawing ────────────────────────────────────────────

    def _draw_header(self, t) -> None:
        apps = len(self.group["apps"])
        self.paint_header(self.stack.get("name", "Stack"),
                          meta=f"{apps} app{'s' if apps != 1 else ''}", action=True)
        if not self._collapsed:
            self._draw_tabs(t)

    def _tab_layout(self):
        """[(x1, x2, name)] for every tab in canvas coordinates, after scrolling
        so the active tab is visible; plus whether arrows are needed."""
        font = tkfont.Font(root=self.cv, font=_th.TYPE["body"])
        groups = self._groups()
        widths = [font.measure(g["name"]) + 2 * TAB_PAD for g in groups]
        left, right = _th.PAD - 4, self.W - _th.PAD + 4
        overflow = sum(widths) + 2 * (len(widths) - 1) > right - left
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

    def _draw_tabs(self, t) -> None:
        tabs, overflow, (left, right) = self._tab_layout()
        self._tab_centers = [(x1 + x2) / 2 for x1, x2, _name in tabs]
        y1, y2 = HDR_H, HDR_H + TAB_H - 6
        font = _th.TYPE["body"]
        active = self.active_index
        for i, (x1, x2, name) in enumerate(tabs):
            if x2 < left or x1 > right:
                continue
            if i == self._tab_hov and i != active:
                rounded_rect(self.cv, max(x1, left), y1, min(x2, right), y2, 5, fill=t.hov)
            label = name
            if x1 < left or x2 > right:          # partly hidden behind an arrow
                label = ""
            self.cv.create_text((x1 + x2) // 2, (y1 + y2) // 2, text=label, font=font,
                                fill=t.txt if i == active else t.txt2)
            if i == active:
                cx = (x1 + x2) // 2
                self._indicator = rounded_rect(self.cv, cx - 8, y2 - 3, cx + 8, y2, 1, fill=t.accent)
            self._spots.append({"x1": max(x1, left), "y1": y1, "x2": min(x2, right), "y2": y2,
                                "click": lambda k=i: self.flip_to(k), "tab": i})
        if overflow:
            for side, x, step in (("chevron_left", left - ARROW_W // 2, -1),
                                  ("chevron_right", right + ARROW_W // 2, 1)):
                self.cv.create_text(x, (y1 + y2) // 2, text=_th.ICON[side], fill=t.txt2,
                                    font=(_th.ICON_FONT, -11))
                self._spots.append({"x1": x - ARROW_W // 2, "y1": y1, "x2": x + ARROW_W // 2,
                                    "y2": y2, "click": lambda s=step: self.flip(s)})
        # Hairline under the tabs separates them from the apps.
        self.cv.create_line(_th.INSET, HDR_H + TAB_H - 1, self.W - _th.INSET, HDR_H + TAB_H - 1,
                            fill=t.border)

    # ── Pointer ────────────────────────────────────────────

    def _on_hover_direct(self, e: tk.Event) -> None:
        tab = None
        if not self._mode and HDR_H <= e.y <= HDR_H + TAB_H:
            spot = self._hit(e.x, e.y)
            if spot and "click" in spot:
                self.cv.config(cursor="hand2")
                tab = spot.get("tab")
        if tab != self._tab_hov and self._flip_token is None:
            self._tab_hov = tab
            self.redraw()
        if HDR_H <= e.y <= HDR_H + TAB_H and not self._mode:
            if not (self._hit(e.x, e.y) or {}).get("click"):
                self.cv.config(cursor="arrow")
            return
        super()._on_hover_direct(e)

    def _on_leave(self, e) -> None:
        if self._tab_hov is not None and not self._mode and self._flip_token is None:
            self._tab_hov = None
            self.redraw()
        super()._on_leave(e)

    def _right_click(self, e: tk.Event) -> None:
        spot = self._hit(e.x, e.y)
        if spot and "right" in spot:
            spot["right"]()
        elif spot and "tab" in spot:
            self.mgr.stack_tab_ctx(e, self.stack, self._groups()[spot["tab"]])
        else:
            self.mgr.stack_ctx(e, self.stack)

    def _dbl(self, e: tk.Event) -> None:
        if HDR_H <= e.y <= HDR_H + TAB_H:
            return          # double-clicking a tab only flips to it
        if self.group.get("id") is None:
            return
        super()._dbl(e)

    def _on_drop(self, event) -> None:
        if self.group.get("id") is not None:
            super()._on_drop(event)

    def _on_wmdrop(self, paths: list) -> None:
        if self.group.get("id") is not None:
            super()._on_wmdrop(paths)

    # ── Persist ────────────────────────────────────────────

    def _on_resize_extra(self, nw: int, nh: int) -> None:
        self.stack["cols"] = self._cols_for(nw)

    def _save_geometry(self) -> None:
        self.stack["x"] = self._win_x()
        self.stack["y"] = self._win_y()
        config.save(self.mgr.data)

    def _notify_collapse_change(self) -> None:
        self.stack["collapsed"] = self._collapsed
        try:
            self._last_collapse_ms = int(self.win.tk.call("clock", "milliseconds"))
        except Exception:
            self._last_collapse_ms = 0
        config.save(self.mgr.data)

    def destroy(self) -> None:
        if self._slide_job:
            try: self.win.after_cancel(self._slide_job)
            except Exception: pass
        super().destroy()
