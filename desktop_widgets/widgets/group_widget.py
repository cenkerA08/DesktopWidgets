"""
group_widget.py — Apps widget.
Shows apps as Bento tiles (ui/app_cards.py): the most used one big, some wide,
the rest small. A plain icon grid is still available, and the Dock layout has
its own class (dock_widget.py). Supports drag-drop, reorder, collapse.
"""
from __future__ import annotations
import os, tkinter as tk
from tkinter import filedialog
from typing import TYPE_CHECKING

from desktop_widgets.theme import CHROMA, HDR_H, MIN_COLS, MAX_COLS, RSZ
import desktop_widgets.theme as _th
from desktop_widgets.widgets.base_widget import BaseWidget
from desktop_widgets.utils import get_icon, clear_icon_cache, clip, launch_app, ask_string, ask_confirm, resolve_lnk, resolve_url, allow_dnd_from_explorer, setup_wmdrop
import desktop_widgets.config as config
from desktop_widgets.ui.tiles import tile_photo, fit_label, icon_color, TileMotion
from desktop_widgets.ui import app_cards
from desktop_widgets.services import running

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

try:
    from tkinterdnd2 import DND_FILES
    DND_OK = True
except ImportError:
    DND_OK = False

try:
    from PIL import Image, ImageTk, ImageDraw
    PIL_OK = True
except ImportError:
    PIL_OK = False

# ── Tile constants ─────────────────────────────────────────
TILE_PAD = 6    # padding inside each tile
TILE_R   = _th.R_TILE    # tile corner radius
TILE_GAP = 4    # gap between tiles — widget bg shows through as natural separator


def _hex_rgb(c: str) -> tuple:
    c = c.lstrip("#")
    return (int(c[0:2],16), int(c[2:4],16), int(c[4:6],16))


def _recycle(path: str) -> None:
    """Send a file to the recycle bin silently."""
    try:
        import send2trash
        send2trash.send2trash(path)
        return
    except ImportError:
        pass
    try:
        import ctypes
        # SHFileOperation with FO_DELETE + FOF_ALLOWUNDO = recycle bin
        class SHFILEOPSTRUCT(ctypes.Structure):
            _fields_ = [
                ("hwnd",   ctypes.c_void_p),
                ("wFunc",  ctypes.c_uint),
                ("pFrom",  ctypes.c_wchar_p),
                ("pTo",    ctypes.c_wchar_p),
                ("fFlags", ctypes.c_ushort),
                ("fAnyOp", ctypes.c_bool),
                ("hName",  ctypes.c_void_p),
                ("szProg", ctypes.c_wchar_p),
                ("spare",  ctypes.c_void_p),
            ]
        op = SHFILEOPSTRUCT()
        op.wFunc  = 3          # FO_DELETE
        op.pFrom  = path + "\0\0"
        op.fFlags = 0x0040 | 0x0010  # FOF_ALLOWUNDO | FOF_NOCONFIRMATION
        ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    except Exception:
        pass


class GroupWidget(BaseWidget):
    MIN_W = 80
    MIN_H = HDR_H + _th.CELL_H + _th.PAD

    def __init__(self, mgr: "Manager", group: dict) -> None:
        self.group = group
        self._spots: list[dict] = []
        self._refs:  list = []
        self._hov:   int | None = None
        self._drag_idx:   int | None = None
        self._drag_over:  int | None = None
        self._drag_cross: bool = False   # True while dragging outside this widget
        self._last_collapse_ms: int = 0  # timestamp of last collapse toggle
        self._motion = None
        self._top_app: dict = {}         # folder id -> path of the app shown big
        self._running_seen = running.version()

        super().__init__(mgr)
        self._watch_running()

        # Drag-and-drop from Explorer
        if DND_OK:
            try:
                self.win.drop_target_register(DND_FILES)
                self.win.dnd_bind("<<Drop>>", self._on_drop)
            except: pass

        # Position from saved data
        self.place(
            x=group.get("x", 60),
            y=group.get("y", 60),
            collapsed=group.get("collapsed", False),
        )

    # ── Sizing ─────────────────────────────────────────────

    @property
    def cols(self) -> int:
        return self.group.get("cols", 5)

    @property
    def style(self) -> str:
        """"bento" (tiles) or "grid" (plain icons)."""
        return self.group.get("layout", "bento")

    @property
    def _natural_w(self) -> int:
        if self.style != "grid":
            return self._bento_w(app_cards.bento(len(self.group["apps"]), self.cols)[0])
        return self.cols * _th.CELL_W + _th.PAD * 2

    @staticmethod
    def _bento_w(cols: int) -> int:
        return cols * app_cards.pitch() - app_cards.GAP + _th.PAD * 2

    @staticmethod
    def _bento_h(rows: int) -> int:
        """Height of the tile area, including the space below it."""
        return rows * app_cards.pitch() - app_cards.GAP + _th.PAD + 2

    @property
    def body_top(self) -> int:
        """Where the tiles start (below the header; a stack adds its tabs)."""
        return HDR_H

    @property
    def _natural_h(self) -> int:
        n = len(self.group["apps"])
        if self.style != "grid":
            return self.body_top + self._bento_h(app_cards.bento(n, self.cols)[1])
        rows = max(1, -(-n // self.cols))
        return self.body_top + rows * _th.CELL_H + _th.PAD

    def place(self, x, y, collapsed=False, **_):
        super().place(x, y, w=self._natural_w, h=self._natural_h, collapsed=collapsed)

    def _refresh_size(self) -> None:
        old_h = self.H
        self.W = self._natural_w
        self._full_h = self._natural_h
        if not self._collapsed:
            self.H = self._full_h
        self.win.geometry(f"{self.W}x{self.H}")
        self.cv.config(width=self.W, height=self.H)
        if self.H != old_h:
            self.mgr.reflow_after_resize(self, old_h, self.H)

    def _home_block(self):
        return self.group

    # ── Theme ──────────────────────────────────────────────

    def _theme(self):
        return config.get_theme(self.mgr.data, self.group.get("theme_override"))

    # ── Draw ───────────────────────────────────────────────

    def _draw(self) -> None:
        self._spots.clear(); self._refs.clear()
        t    = self._theme()
        ww, wh = self.W, self.H
        apps = self.group["apps"]
        gid  = self.group["id"]

        # ── Header ────────────────────────────────────────
        self._draw_header(t)
        self._spots.append({
            "x1": ww - HDR_H, "y1": 0, "x2": ww, "y2": HDR_H,
            "click": lambda: self.mgr.add_app(gid),
        })

        if self._collapsed:
            return

        # ── Empty hint ────────────────────────────────────
        if not apps:
            self.paint_empty("folder", "No apps yet",
                             "Press + or drop shortcuts here" if DND_OK else "Press + to add apps",
                             top=self.body_top)
            return

        # ── Tile layout ───────────────────────────────────
        if self._motion is None:
            self._motion = TileMotion(self, t.txt, t.txt3)
        self._motion.colors = (t.txt3, t.txt)
        self._motion.clear()
        running.watch(a["path"] for a in apps)
        if self.style != "grid" and PIL_OK:
            self._draw_bento(t, apps, gid)
        else:
            self._draw_grid(t, apps, gid)

        # Cross-widget drag hint
        if self._drag_cross and self._drag_idx is not None:
            if self._drag_idx < len(apps):
                dname = clip(apps[self._drag_idx]["name"], 14)
                self.cv.create_text(self.W//2, self.H-9,
                    text=f"Drop '{dname}' on another folder or the desktop",
                    font=_th.TYPE["caption"], fill=t.txt2, anchor="center")

    # ── Bento tiles ────────────────────────────────────────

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
        """(rows, rows that fit, slots) for the widget's current size."""
        p = app_cards.pitch()
        fit = max(1, (self.W - 2 * _th.PAD + app_cards.GAP) // p)
        shown = max(1, (self.H - self.body_top - _th.PAD + app_cards.GAP) // p)
        _cols, rows, slots = app_cards.bento(count, min(self.cols, fit), hug=self._hugs,
                                             fill=0 if self._hugs else shown)
        return rows, shown, slots

    def _paint_tiles(self, t, group, offset=0):
        """Draw a folder's tiles; yields (app index, x, y, w, h, tile item, label,
        render, tint) for each, plus a last item for the small note on the big tile."""
        apps, cv = group["apps"], self.cv
        rows, shown, slots = self._pack(len(apps))
        font, strong = _th.TYPE["caption"], _th.TYPE["strong"]
        for i, slot in zip(self._bento_order(group), slots):
            if slot.row < offset or slot.row + slot.h > offset + shown:
                continue
            app = apps[i]
            x, y, w, h = app_cards.slot_box(slot._replace(row=slot.row - offset), _th.PAD, self.body_top + 2)
            state = ("idle" if self._drag_idx is None else "drag" if i == self._drag_idx
                     else "target" if i == self._drag_over else "idle")
            made = app_cards.card(cv, app, t, w, h, slot.kind, running.is_running(app["path"]))
            lift = self._motion.lift(i) if self._motion and state == "idle" else 0.0
            def render(value, made=made, state=state):
                return app_cards.card_photo(cv, made, value, state)
            photo = render(lift)
            self._refs.append(photo)
            item = cv.create_image(x, y, image=photo, anchor="nw")
            note = tint = None
            if slot.kind == "big":
                text = self._big_note(group, app)
                label = cv.create_text(x + 14, y + h - (38 if text else 24), anchor="w", fill=t.txt,
                                       font=_th.TYPE["title"], text=fit_label(cv, app["name"], _th.TYPE["title"], w - 28))
                if text:
                    note = cv.create_text(x + 14, y + h - 17, anchor="w", fill=t.txt3, font=font, text=text)
                tint = lambda _v: (t.txt, True)
            elif slot.kind == "wide":
                left = round(made.cx + made.size / 2 + 12)
                label = cv.create_text(x + left, y + h // 2, anchor="w", fill=t.txt, font=strong,
                                       text=fit_label(cv, app["name"], strong, w - left - 10))
                tint = lambda _v: (t.txt, True)
            else:                       # the name fades in under the pointer
                foot = "#%02x%02x%02x" % made.foot
                tint = lambda v, foot=foot: (_th.mix(foot, t.txt, max(0.0, min(1.0, v))), v > 0.15)
                fill, visible = tint(lift)
                label = cv.create_text(x + w // 2, y + h - 12, fill=fill, font=font,
                                       state="normal" if visible else "hidden",
                                       text=fit_label(cv, app["name"], font, w - 10))
            yield i, x, y, w, h, item, label, render, tint, state, note

    _hugs = True            # narrower with only a few apps (a stack keeps its width)

    def _draw_bento(self, t, apps, gid) -> None:
        group = self.group
        offset = getattr(self, "_row_offset", 0)
        # Scroll limits first: the number of rows that fit can have changed.
        rows, shown, _slots = self._pack(len(apps))
        self._max_row_offset = max(0, rows - shown)
        self._row_offset = offset = min(offset, self._max_row_offset)
        if not getattr(self, "_tile_wheel_bound", False):
            self.cv.bind("<MouseWheel>", self._scroll_tiles)
            self._tile_wheel_bound = True
        self._tile_notes = []
        for i, x, y, w, h, item, label, render, tint, state, note in self._paint_tiles(t, group, offset):
            if state == "idle":
                self._motion.bind(i, item, label, render, tint)
            if note:
                self._tile_notes.append(note)
            p, n = apps[i]["path"], apps[i]["name"]
            half = app_cards.GAP // 2           # no dead strips between tiles
            self._spots.append({
                "x1": x - half, "y1": y - half, "x2": x + w + half - 1, "y2": y + h + half - 1, "idx": i,
                "dbl":   lambda pa=p, ix=i: self._launch(ix, pa),
                "right": lambda pa=p, na=n, ga=gid: self.mgr.app_ctx(pa, na, ga),
            })
        if self._max_row_offset:
            self.cv.create_text(self.W // 2, self.H - 7, text="Scroll for more", fill=t.txt2,
                                font=_th.TYPE["caption"])

    # ── Plain icon grid ────────────────────────────────────

    def _draw_grid(self, t, apps, gid) -> None:
        cols   = max(1, min(self.cols, (self.W - 2*_th.PAD) // _th.CELL_W))
        cell_w = _th.CELL_W
        cell_h = _th.CELL_H
        tile_w, tile_h = cell_w - TILE_GAP, cell_h - TILE_GAP
        icon_sz = min(_th.ICON_SZ, tile_h - 32)

        top, slide = self.body_top, getattr(self, "_slide", 0)
        for i in self.tile_range(len(apps), cols, cell_h, _th.PAD, top=top):
            app = apps[i]
            col = i % cols; row = i // cols - self._row_offset
            ax  = _th.PAD + col * cell_w + slide
            ay  = top + row * cell_h
            cx  = ax + cell_w // 2
            is_hov  = (i == self._hov and self._drag_idx is None)
            is_drag = (i == self._drag_idx)
            is_over = (i == self._drag_over and self._drag_idx is not None
                       and i != self._drag_idx)
            state = ("drag" if is_drag else "target" if is_over else "idle")
            lift = self._motion.lift(i) if state == "idle" else 0.0
            is_running = running.is_running(app["path"])

            tile_item = None
            if PIL_OK:
                def render(value, app=app, state=state, is_running=is_running):
                    return tile_photo(self.cv, app, t, tile_w, tile_h, icon_sz,
                                      TILE_PAD + 2 + icon_sz // 2, state, TILE_R,
                                      transparent=True, lift=value, running=is_running)
                photo = render(lift)
                self._refs.append(photo)
                tile_item = self.cv.create_image(ax + TILE_GAP//2, ay + TILE_GAP//2,
                                                 image=photo, anchor="nw")
            else:
                self.cv.create_rectangle(ax+2, ay+2, ax+cell_w-2, ay+cell_h-2,
                    fill=t.hov if is_hov else t.btn,
                    outline=t.accent if (is_hov or is_drag) else t.border)

            # Label: trimmed to the tile's real width, brighter on hover
            label_font = _th.TYPE["caption"]
            label = self.cv.create_text(cx, ay + cell_h - 17,
                text=fit_label(self.cv, app["name"], label_font, tile_w - 12),
                font=label_font, fill=t.txt if (is_hov or lift > 0.5) else t.txt3,
                anchor="center")
            if tile_item is not None and state == "idle":
                self._motion.bind(i, tile_item, label, render)

            p, n = app["path"], app["name"]
            self._spots.append({
                "x1": ax, "y1": ay, "x2": ax+cell_w, "y2": ay+cell_h, "idx": i,
                "dbl":   lambda pa=p, ix=i: self._launch(ix, pa),
                "right": lambda pa=p, na=n, ga=gid: self.mgr.app_ctx(pa, na, ga),
            })

    def _launch(self, idx, path) -> None:
        """Start an app; its tile bounces as feedback."""
        if self._motion is not None:
            self._motion.bounce(idx)
        self.mgr.launch(path)

    def _watch_running(self) -> None:
        """Redraw when one of our apps opens or closes (checked off the UI thread)."""
        try:
            if not self.win.winfo_exists():
                return
        except tk.TclError:
            return
        seen = running.version()
        if seen != self._running_seen and not self._mode and not self._collapsed:
            self._running_seen = seen
            self.redraw()
        self.win.after(2000, self._watch_running)

    def _draw_header(self, t) -> None:
        count = len(self.group["apps"])
        self.paint_header(self.group["name"],
                          meta=f"{count} app{'s' if count != 1 else ''}" if count else "",
                          action=True)

    # ── Hit testing ────────────────────────────────────────

    def _hit(self, x, y) -> dict | None:
        for s in self._spots:
            if s["x1"] <= x <= s["x2"] and s["y1"] <= y <= s["y2"]:
                return s
        return None

    # ── Mouse overrides ────────────────────────────────────

    def _on_press_extra(self, e: tk.Event) -> None:
        s = self._hit(e.x, e.y)
        # Header buttons (+ add) fire immediately on press, before mode is set
        if s and "click" in s and "idx" not in s:
            s["click"](); self._mode = ""; return
        if self._mode in ("drag", "collapse_click", "resize"):
            return
        if s and "idx" in s:
            self._mode = "reorder"
            self._drag_idx = None; self._drag_over = None
            self._drag_cross = False
        self._press_s = s

    def _on_motion_extra(self, e: tk.Event) -> None:
        if self._mode == "reorder":
            if self._drag_idx is None and hasattr(self, "_press_s") and self._press_s:
                self._drag_idx  = self._press_s.get("idx")
                self._drag_over = self._drag_idx

            # In-widget: update drop-target slot
            h = self._hit(e.x, e.y)
            nov = h["idx"] if h and "idx" in h else self._drag_over
            if nov != self._drag_over:
                self._drag_over = nov
                self.redraw()

            # Cross-widget / desktop detection (only once drag is confirmed moved)
            if self._moved and self._drag_idx is not None:
                inside = (0 <= e.x <= self.W and 0 <= e.y <= self.H)
                if inside:
                    if self._drag_cross:
                        self._drag_cross = False
                        self.cv.config(cursor="fleur")
                        self.redraw()
                else:
                    # Compute screen coords for the hit test
                    sx = self._win_x() + e.x
                    sy = self._win_y() + e.y
                    target = self.mgr.find_group_widget_at(
                        sx, sy, exclude_gid=self.group["id"])
                    was_cross = self._drag_cross
                    self._drag_cross = True
                    # Use a distinct cursor so the user knows what will happen:
                    # fleur = will move to another widget, arrow = will go to desktop
                    self.cv.config(cursor="fleur" if target else "arrow")
                    if not was_cross:
                        self.redraw()

    def _on_release_extra(self, e: tk.Event) -> None:
        if self._mode == "reorder" and self._moved:
            inside = (0 <= e.x <= self.W and 0 <= e.y <= self.H)

            if not inside and self._drag_idx is not None:
                # ── Cross-widget or desktop drop ──────────────
                apps = self.group["apps"]
                if self._drag_idx < len(apps):
                    app = apps[self._drag_idx]
                    sx = self._win_x() + e.x
                    sy = self._win_y() + e.y
                    target_gw = self.mgr.find_group_widget_at(
                        sx, sy, exclude_gid=self.group["id"])
                    if target_gw is not None:
                        self.mgr.move_app_to_group(app, self.group["id"], target_gw)
                    else:
                        self.mgr.send_app_to_desktop(app, self.group["id"])
            else:
                # ── Normal in-widget reorder ──────────────────
                src, dst = self._drag_idx, self._drag_over
                apps = self.group["apps"]
                if (src is not None and dst is not None and src != dst
                        and 0 <= src < len(apps) and 0 <= dst < len(apps)):
                    self._reorder(src, dst)
                    config.save(self.mgr.data)

        elif self._mode == "reorder" and not self._moved:
            self._clicked(getattr(self, "_press_s", None))
        elif self._mode == "resize" and self._moved and self.style != "grid" and self._rsz_edge != "s":
            self._refresh_size()        # settle on whole columns

        self._drag_idx = None; self._drag_over = None
        self._drag_cross = False; self._hov = None
        if self._moved and self._motion is not None:
            self._motion.springs.clear()        # tiles moved: no lift on a stale index
        self._mode = ""
        self.cv.config(cursor="arrow")
        self.cv.bind("<Double-Button-1>", self._dbl)
        self.cv.bind("<Button-3>", self._right_click)
        self.redraw()

    def _clicked(self, spot) -> None:
        """A single click does nothing here; a double-click launches."""

    def _reorder(self, src: int, dst: int) -> None:
        """Put app `src` where `dst` is. Dropping an app on the big tile (or
        dragging the big one away) chooses which app is big."""
        apps = self.group["apps"]
        if self.style != "grid" and len(apps) >= 4 and self.cols >= 3:
            top = self.top_index()
            if top in (src, dst):
                self.group["pinned"] = apps[src if dst == top else dst]["path"]
                return
        apps.insert(dst, apps.pop(src))

    def _cols_for(self, width: int) -> int:
        if self.style != "grid":
            cols = round((width - _th.PAD * 2 + app_cards.GAP) / app_cards.pitch())
        else:
            cols = round((width - _th.PAD * 2) / _th.CELL_W)
        return max(MIN_COLS, min(MAX_COLS, cols))

    def _on_resize_extra(self, nw: int, nh: int) -> None:
        cols = self._cols_for(nw)
        if cols != self.cols:
            self.group["cols"] = cols

    # ── Double-click ───────────────────────────────────────

    def _dbl(self, e: tk.Event) -> None:
        try:
            now = int(self.win.tk.call("clock", "milliseconds"))
            if now - self._last_collapse_ms < 400:
                return
        except Exception:
            pass
        h = self._hit(e.x, e.y)
        if h and "dbl" in h: h["dbl"]()

    # ── Right-click ────────────────────────────────────────

    def _right_click(self, e: tk.Event) -> None:
        h = self._hit(e.x, e.y)
        if h and "right" in h: h["right"]()
        else: self.mgr.group_ctx(e, self.group)

    # ── Persist ────────────────────────────────────────────

    def _save_geometry(self) -> None:
        self.group["x"] = self._win_x()
        self.group["y"] = self._win_y()
        config.save(self.mgr.data)

    def _notify_collapse_change(self) -> None:
        self.group["collapsed"] = self._collapsed
        try:
            self._last_collapse_ms = int(self.win.tk.call("clock", "milliseconds"))
        except Exception:
            self._last_collapse_ms = 0
        config.save(self.mgr.data)

    # ── Drop from Explorer ─────────────────────────────────

    def _on_drop(self, event) -> None:
        try: paths = self.win.tk.splitlist(event.data)
        except: paths = [event.data]
        self._on_wmdrop(paths)

    def bind_events(self) -> None:
        self.cv.bind("<Double-Button-1>", self._dbl)
        self.cv.bind("<Button-3>",        self._right_click)
        self.cv.bind("<Leave>",           self._on_leave)
        self.cv.bind("<Motion>",          self._on_hover_direct)
        # Apply UIPI fix at 200ms, 600ms, and 1500ms.
        # tkinterdnd2 registers its OLE drop target asynchronously so one shot
        # isn't always enough — the later retries guarantee it sticks.
        for delay in (200, 600, 1500):
            self.win.after(delay, self._apply_uipi_fix)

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

    def _on_leave(self, e) -> None:
        # KEY FIX: never reset cursor/hover while any interaction is active.
        # Previously this fired during drags and forced the "blocked" no-drop cursor.
        if self._mode in ("reorder", "drag", "resize", "collapse_click"):
            return
        if self._hov is not None:
            self._hov = None
            self._set_hover(None)
        self.cv.config(cursor="arrow")

    def _on_hover_direct(self, e: tk.Event) -> None:
        """Owns ALL cursor logic and hover highlights when idle."""
        if self._mode not in ("", "reorder"):
            return
        if self._mode == "reorder":
            return

        edge = self._edge(e.x, e.y)
        if edge:
            self.cv.config(cursor=self._CURSORS.get(edge, "arrow"))
        elif e.y <= HDR_H:
            if e.x <= HDR_H or e.x >= self.W - HDR_H:
                self.cv.config(cursor="hand2")
            else:
                self.cv.config(cursor="fleur")
        else:
            h = self._hit(e.x, e.y)
            self.cv.config(cursor="hand2" if (h and "idx" in h) else "arrow")

        h = self._hit(e.x, e.y)
        idx = h.get("idx") if h and "idx" in h else None
        if idx != self._hov:
            self._hov = idx
            self._set_hover(idx)

    def _set_hover(self, idx) -> None:
        """Lift the tile under the pointer smoothly (falls back to a redraw)."""
        if self._motion is not None and self._motion.items:
            self._motion.hover(idx)
        else:
            self.redraw()

    # ── Rect for snapping ──────────────────────────────────

    def rect(self) -> tuple[int, int, int, int]:
        return (self._win_x(), self._win_y(), self.W, self.H)
