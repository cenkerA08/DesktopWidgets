"""
group_widget.py — The Apps widget, as icons or as tiles.

Icons: a name and rows of icons. Tiles: one app big, some wide, the rest small
(ui/app_cards.py). The Dock and Tabs types build on this class. Apps can be
reordered, dragged to another widget or the desktop, and dropped in from
Explorer.
"""
from __future__ import annotations
import os, tkinter as tk
from typing import TYPE_CHECKING

import desktop_widgets.theme as _th
from desktop_widgets.theme import HDR_H, PAD
from desktop_widgets.widgets.base_widget import BaseWidget
from desktop_widgets.utils import allow_dnd_from_explorer, setup_wmdrop
import desktop_widgets.config as config
from desktop_widgets.ui.tiles import tile_photo, fit_label, TileMotion
from desktop_widgets.ui import app_cards
from desktop_widgets.services import running

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

try:
    from tkinterdnd2 import DND_FILES
    DND_OK = True
except ImportError:
    DND_OK = False


class GroupWidget(BaseWidget):
    KIND = "apps"
    MIN_UNITS, MAX_UNITS = 1, _th.MAX_UNITS
    TOOLS = (("add", "_add"), ("more", "_more"))

    def __init__(self, mgr: "Manager", group: dict) -> None:
        self.group = group
        self._refs: list = []
        self._hov: int | None = None
        self._drag_idx: int | None = None
        self._drag_over: int | None = None
        self._drag_cross = False         # dragging an app outside this widget
        self._press_s = None
        self._motion = None
        self._top_app: dict = {}         # group id -> path of the app shown big
        self._running_seen = running.version()

        super().__init__(mgr)
        self._watch_running()
        if DND_OK:
            try:
                self.win.drop_target_register(DND_FILES)
                self.win.dnd_bind("<<Drop>>", self._on_drop)
            except Exception:
                pass
        self.cv.bind("<Double-Button-1>", self._dbl)
        blk = self._home_block()
        self.place(blk.get("x", 60), blk.get("y", 60))
        # tkinterdnd2 registers its drop target a little later, so one shot
        # isn't always enough; the later retries make sure this sticks.
        for delay in (200, 600, 1500):
            self.win.after(delay, self._apply_uipi_fix)

    def _home_block(self):
        return self.group

    # ── Sizing ─────────────────────────────────────────────

    @property
    def style(self) -> str:
        """"icons" or "tiles"."""
        return self.group.get("layout", "icons")

    @property
    def cols(self) -> int:
        return app_cards.cols_for(self.units) if self.style == "tiles" else self.grid_cols()

    @property
    def body_top(self) -> int:
        """Where the apps start."""
        return PAD if self.style == "tiles" else HDR_H + 4

    @property
    def _natural_h(self) -> int:
        count = len(self.group["apps"])
        if not count:
            return 140
        if self.style == "tiles":
            rows = app_cards.bento(count, self.cols, hug=False)[1]
            return round(rows * app_cards.pitch(self._natural_w, self.cols)) - app_cards.GAP + 2 * PAD
        return self.grid_h(count, self.body_top)

    # ── Draw ───────────────────────────────────────────────

    def _tools_fit(self) -> bool:
        return self.style != "tiles" or not self.group["apps"]

    def _add(self) -> None:
        self.mgr.add_app(self.group["id"])

    def menu_items(self) -> list:
        return [("Add apps", "add", self._add)]

    def _draw(self) -> None:
        self._refs.clear()
        t, apps = self._theme(), self.group["apps"]
        self._draw_top(t)
        if not apps:
            self.paint_empty("add", "Add apps", "or drop shortcuts here" if DND_OK else "",
                             top=max(self.body_top, HDR_H + 4) - 10, command=self._add)
            return
        if self._motion is None:
            self._motion = TileMotion(self, t.txt, t.txt3)
        self._motion.colors = (t.txt3, t.txt)
        self._motion.clear()
        running.watch(a["path"] for a in apps)
        if self.style == "tiles":
            self._draw_bento(t)
        else:
            self._draw_grid(t)

    def _draw_top(self, t) -> None:
        if self.style != "tiles" or not self.group["apps"]:
            self.paint_title(self.group["name"])

    def _app_spot(self, i, box) -> None:
        """The area of app i: double-click opens it, right-click has its menu."""
        app, gid = self.group["apps"][i], self.group["id"]
        path, name = app["path"], app["name"]
        self._spots.append({"x1": box[0], "y1": box[1], "x2": box[2], "y2": box[3], "idx": i,
                            "dbl": lambda: self._launch(i, path),
                            "right": lambda: self.mgr.app_ctx(path, name, gid)})

    def _drag_state(self, i) -> str:
        if self._drag_idx is None:
            return "idle"
        return "drag" if i == self._drag_idx else "target" if i == self._drag_over else "idle"

    def top_index(self, group=None) -> int:
        """Which app is shown big: the one picked by hand, else the most used
        one. Decided once per run, so tiles don't jump around while you work."""
        group = group or self.group
        apps = group["apps"]
        paths = [a["path"] for a in apps]
        if group.get("pinned") in paths:
            return paths.index(group["pinned"])
        path = self._top_app.get(group.get("id"))
        if path not in paths:
            usage = self.mgr.data.get("usage", {})
            used = [usage.get(p, {}).get("count", 0) for p in paths]
            path = paths[used.index(max(used))] if paths else None
            self._top_app[group.get("id")] = path
        return paths.index(path) if paths else 0

    def _bento_order(self, group) -> list[int]:
        """App indexes in slot order: the big one, then the rest as arranged."""
        top = self.top_index(group)
        return [top] + [i for i in range(len(group["apps"])) if i != top]

    def _big_note(self, group, app) -> str:
        if running.is_running(app["path"]):
            return "Open now"
        if group.get("pinned") != app["path"] and self.mgr.data.get("usage", {}).get(app["path"]):
            return "Most used"
        return ""

    def _pack(self, count):
        """(rows, rows that fit, slots, pitch) for the widget's current size."""
        p = app_cards.pitch(self.W, self.cols)
        shown = max(1, int((self.H - self.body_top - PAD + app_cards.GAP + 4) // p))
        _cols, rows, slots = app_cards.bento(count, self.cols, hug=False)
        return rows, shown, slots, p

    def _draw_bento(self, t) -> None:
        group, apps, cv = self.group, self.group["apps"], self.cv
        rows, shown, slots, p = self._pack(len(apps))
        offset = self._scroll_rows(rows, shown, self.body_top)
        font, strong = _th.TYPE["caption"], _th.TYPE["strong"]
        half = app_cards.GAP // 2                   # no dead strips between tiles
        for i, slot in zip(self._bento_order(group), slots):
            if slot.row < offset or slot.row + slot.h > offset + shown:
                continue
            app, state = apps[i], self._drag_state(i)
            x, y, w, h = app_cards.slot_box(slot._replace(row=slot.row - offset), PAD, self.body_top, p)
            made = app_cards.card(cv, app, t, w, h, slot.kind, running.is_running(app["path"]))
            lift = self._motion.lift(i) if state == "idle" else 0.0

            def render(value, made=made, state=state):
                return app_cards.card_photo(cv, made, value, state)
            photo = render(lift)
            self._refs.append(photo)
            item = cv.create_image(x, y, image=photo, anchor="nw")
            if slot.kind == "big":
                text, title = self._big_note(group, app), _th.TYPE["title"]
                label = cv.create_text(x + 14, y + h - (38 if text else 24), anchor="w", fill=t.txt, font=title,
                                       text=fit_label(cv, app["name"], title, w - 28))
                if text:
                    cv.create_text(x + 14, y + h - 17, anchor="w", fill=t.txt3, font=font, text=text)
                tint = lambda _v: (t.txt, True)
            elif slot.kind == "wide":
                left = round(made.cx + made.size / 2 + 12)
                label = cv.create_text(x + left, y + h // 2, anchor="w", fill=t.txt, font=strong,
                                       text=fit_label(cv, app["name"], strong, w - left - 10))
                tint = lambda _v: (t.txt, True)
            else:                                   # the name fades in under the pointer
                foot = "#%02x%02x%02x" % made.foot
                tint = lambda v, foot=foot: (_th.mix(foot, t.txt, max(0.0, min(1.0, v))), v > 0.15)
                fill, visible = tint(lift)
                label = cv.create_text(x + w // 2, y + h - 12, fill=fill, font=font,
                                       state="normal" if visible else "hidden",
                                       text=fit_label(cv, app["name"], font, w - 10))
            if state == "idle":
                self._motion.bind(i, item, label, render, tint)
            self._app_spot(i, (x - half, y - half, x + w + half - 1, y + h + half - 1))

    # ── Icons ──────────────────────────────────────────────

    def _icon_cells(self, t, apps, offset=None, still=False):
        """Draw a group's icons; yields (index, cell box, image item, label, render)."""
        size, font = _th.ICON_SZ, _th.TYPE["tiny"]
        for i, x, y, w, h in self.grid_cells(len(apps), self.body_top, offset):
            app, state = apps[i], "idle" if still else self._drag_state(i)
            open_now = running.is_running(app["path"])

            def render(value, app=app, state=state, open_now=open_now, w=w, h=h):
                return tile_photo(self.cv, app, t, w - 2, h, size, 4 + size // 2, state, 10,
                                  transparent=True, lift=value, running=open_now)
            lift = self._motion.lift(i) if state == "idle" and not still else 0.0
            photo = render(lift)
            self._refs.append(photo)
            item = self.cv.create_image(x + 1, y, image=photo, anchor="nw")
            label = self.cv.create_text(x + w // 2, y + size + 17, font=font,
                                        text=fit_label(self.cv, app["name"], font, w - 6),
                                        fill=t.txt if lift > 0.5 else t.txt3)
            yield i, (x, y, x + w - 1, y + h - 1), item, label, render

    def _draw_grid(self, t) -> None:
        for i, box, item, label, render in self._icon_cells(t, self.group["apps"]):
            if self._drag_state(i) == "idle":
                self._motion.bind(i, item, label, render)
            self._app_spot(i, box)

    def _launch(self, idx, path) -> None:
        """Start an app; its tile bounces as feedback."""
        if self._motion is not None:
            self._motion.bounce(idx)
        self.mgr.open_app(path)

    def _watch_running(self) -> None:
        """Redraw when one of our apps opens or closes (checked off the UI thread)."""
        try:
            if not self.win.winfo_exists():
                return
        except tk.TclError:
            return
        seen = running.version()
        if seen != self._running_seen and not self._mode:
            self._running_seen = seen
            self.redraw()
        self.win.after(500, self._watch_running)

    # ── Mouse ──────────────────────────────────────────────

    def _on_press_extra(self, e: tk.Event) -> None:
        if self._mode:
            return
        self._press_s = self._hit(e.x, e.y)
        self._mode = "reorder"
        self._drag_idx = self._drag_over = None
        self._drag_cross = False

    def _on_motion_extra(self, e: tk.Event) -> None:
        if self._mode != "reorder" or not self._press_s:
            return
        started = self._drag_idx is None
        if started:
            self._drag_idx = self._drag_over = self._press_s.get("idx")
        spot = self._hit(e.x, e.y)
        over = spot["idx"] if spot and "idx" in spot else self._drag_over
        inside = 0 <= e.x <= self.W and 0 <= e.y <= self.H
        if inside:
            cursor = "fleur"
        else:           # fleur: to another widget; arrow: onto the desktop
            target = self.mgr.find_group_widget_at(self._win_x() + round(e.x * self.k), self._win_y() + round(e.y * self.k),
                                                   exclude_gid=self.group["id"])
            cursor = "fleur" if target else "arrow"
        self.cv.config(cursor=cursor)
        if started or over != self._drag_over or inside == self._drag_cross:
            self._drag_over, self._drag_cross = over, not inside
            self.redraw()

    def _on_release_extra(self, e: tk.Event) -> None:
        if self._mode != "reorder":
            return
        apps, src, dst = self.group["apps"], self._drag_idx, self._drag_over
        moved = self._moved and src is not None and src < len(apps)
        inside = 0 <= e.x <= self.W and 0 <= e.y <= self.H
        self._drag_idx = self._drag_over = self._hov = None
        self._drag_cross = False
        self._mode = ""
        if not moved:
            self._clicked(self._press_s)
        elif inside:
            if dst is not None and src != dst and dst < len(apps):
                self._reorder(src, dst)
                config.save(self.mgr.data)
        else:
            target = self.mgr.find_group_widget_at(self._win_x() + round(e.x * self.k), self._win_y() + round(e.y * self.k),
                                                   exclude_gid=self.group["id"])
            if target is not None:
                self.mgr.move_app_to_group(apps[src], self.group["id"], target)
            else:
                self.mgr.send_app_to_desktop(apps[src], self.group["id"])
        if moved and self._motion is not None:
            self._motion.springs.clear()        # tiles moved: no lift on a stale index
        self.cv.config(cursor="arrow")
        if moved:
            self.redraw()

    def _clicked(self, spot) -> None:
        """A single click does nothing here; a double-click opens the app."""

    def _reorder(self, src: int, dst: int) -> None:
        """Put app `src` where `dst` is. Dropping an app on the big tile (or
        dragging the big one away) chooses which app is big."""
        apps = self.group["apps"]
        if self.style == "tiles" and len(apps) >= 4 and self.cols >= 3:
            top = self.top_index()
            if top in (src, dst):
                self.group["pinned"] = apps[src if dst == top else dst]["path"]
                return
        apps.insert(dst, apps.pop(src))

    def _dbl(self, e: tk.Event) -> None:
        spot = self._hit(e.x, e.y)
        if spot and "dbl" in spot:
            spot["dbl"]()

    # ── Drop from Explorer ─────────────────────────────────

    def _on_drop(self, event) -> None:
        try:
            paths = self.win.tk.splitlist(event.data)
        except tk.TclError:
            paths = [event.data]
        self._on_wmdrop(paths)

    def _apply_uipi_fix(self) -> None:
        """
        Whitelist WM_DROPFILES through UIPI and install a native WM_DROPFILES
        subclass handler so drops work even when running as Administrator.
        The native handler bypasses OLE (which fails cross-integrity) entirely.
        """
        try:
            hwnd = self.win.winfo_id()
            allow_dnd_from_explorer(hwnd)
            setup_wmdrop(hwnd, self.mgr.root, self._on_wmdrop)
        except Exception:
            pass

    def _on_wmdrop(self, paths: list) -> None:
        """
        Called by the native WM_DROPFILES handler (admin-mode DnD fallback).
        Mirrors the logic of _on_drop but receives a plain list of path strings.
        """
        from desktop_widgets.services.apps import app_entry
        from tkinter import messagebox
        entries, rejected = [], []
        for path in paths:
            try:
                entries.append(app_entry(path))
            except ValueError:
                rejected.append(os.path.basename(path))
        if entries:
            self.mgr.add_app_entries(self.group['id'], entries)
        if rejected:
            messagebox.showinfo('Could not add app',
                'Use the + button to search installed apps, or add an .exe, .lnk or .url shortcut.\n\n'
                + '\n'.join(rejected), parent=self.win)

    # ── Hover ──────────────────────────────────────────────

    def _on_leave(self, _e=None) -> None:
        if not self._mode and self._hov is not None:
            self._hov = None
            self._set_hover(None)

    def _on_cursor(self, e: tk.Event) -> None:
        if self._mode:
            return
        super()._on_cursor(e)
        idx = (self._hit(e.x, e.y) or {}).get("idx")
        if idx != self._hov:
            self._hov = idx
            self._set_hover(idx)

    def _set_hover(self, idx) -> None:
        """Lift the app under the pointer."""
        if self._motion is not None and self._motion.items:
            self._motion.hover(idx)
