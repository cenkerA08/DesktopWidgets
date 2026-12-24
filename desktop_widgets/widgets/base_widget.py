"""
base_widget.py — Universal base class for ALL desktop widgets.
Handles: drag, resize (all 8 edges/corners), collapse, snap, screen clamping.
Subclasses only need to implement _draw() and optionally override HDR_H, MIN_W, MIN_H.
"""
from __future__ import annotations
import tkinter as tk
from typing import TYPE_CHECKING
from desktop_widgets.theme import CHROMA, SNAP, MARGIN, RSZ, HDR_H, TYPE, R_PANEL, ACTION_R, INSET
from desktop_widgets.utils import snap_to_grid, clamp_to_screen, magnetic_snap, push_desktop
import desktop_widgets.config as _config_mod   # avoid name clash with local vars

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

# keep the name 'config' available inside the class methods that use it
import desktop_widgets.config as config
from desktop_widgets.services.screens import area_for, clamp


from desktop_widgets.ui import motion
from desktop_widgets.ui.drawing import rounded_rect as _rounded_rect, glyph, card


class BaseWidget:
    """
    Base for all floating desktop widgets.

    Subclass contract:
        self.mgr        — Manager instance
        self.data_key   — string key into mgr.data (e.g. "stats")
                          OR None for group widgets (use self.group instead)
        MIN_W, MIN_H    — class-level resize limits
        MAX_W, MAX_H    — class-level resize limits

    Subclass must implement:
        _draw()         — (re)draw widget contents on self.cv
        _get_pos_data() — return dict with x, y, w (optional), h (optional), collapsed
        _save_pos()     — persist position/size back to mgr.data
    """

    MIN_W = 160
    MAX_W = 800
    MIN_H = 60
    MAX_H = 700

    # Resize cursor map
    _CURSORS = {
        "se": "size_nw_se", "sw": "size_ne_sw",
        "ne": "size_ne_sw", "nw": "size_nw_se",
        "e":  "size_we",    "w":  "size_we",
        "s":  "size_ns",    "":   "arrow",
    }

    HEADER = True       # False: no title bar, so no collapse button or resize grip

    def __init__(self, mgr: "Manager") -> None:
        self.mgr = mgr
        self._collapsed = False
        self._full_h = self.MIN_H    # height when expanded
        self.W = self.MIN_W
        self.H = self.MIN_H

        # Interaction state
        self._mode = ""          # "drag" | "resize" | ""
        self._rsz_edge = ""
        self._px = self._py = 0
        self._moved = False
        self._rsz_x0 = self._rsz_y0 = 0
        self._rsz_w0 = self._rsz_h0 = 0
        self._prev: tk.Toplevel | None = None   # snap preview window

        # Build the window
        self.win = tk.Toplevel(mgr.root)
        self.win.overrideredirect(True)
        self.win.configure(bg=CHROMA)
        self.win.attributes("-transparentcolor", CHROMA)
        self.win.attributes("-topmost", False)

        self.cv = tk.Canvas(self.win, bg=CHROMA, highlightthickness=0)
        self.cv.pack(fill="both", expand=True)

        # Bind universal interactions
        self.cv.bind("<ButtonPress-1>",   self._on_press)
        self.cv.bind("<B1-Motion>",       self._on_motion)
        self.cv.bind("<ButtonRelease-1>", self._on_release)
        self.cv.bind("<Motion>",          self._on_cursor)

        self.win.after(400, lambda: push_desktop(self.win.winfo_id()))

    # ── Public API ─────────────────────────────────────────

    def place(self, x: int, y: int, w: int | None = None, h: int | None = None,
              collapsed: bool = False) -> None:
        """Set initial position/size. Call after __init__."""
        self.W = w or self.W
        self._full_h = h or self._full_h
        self._collapsed = collapsed
        self.H = HDR_H if collapsed else self._full_h
        x, y = clamp(x, y, self.W, self.H,
                     area_for(self.win, x, y, self.W, self.H))
        self.win.geometry(f"{self.W}x{self.H}+{x}+{y}")
        self.cv.config(width=self.W, height=self.H)
        self.redraw()
        if getattr(self, "_shadow", None) is None:
            try:
                from desktop_widgets.ui.shadow import WidgetShadow
                self._shadow = WidgetShadow(self)
                self.win._dw_shadow = self._shadow       # motion fades it along
                self.win.after(450, self._shadow.lower)  # below the widget once it is pushed down
            except Exception as exc:                     # a shadow must never stop a widget
                print(f"[shadow] {exc}")
                self._shadow = None
        motion.appear(self.win)                  # first placement only

    def redraw(self) -> None:
        """Full redraw. Calls subclass _draw()."""
        self.fit_work_area()
        self.cv.delete("all")
        t  = self._theme()
        r  = config.get_corner_radius(self.mgr.data)

        # One flat card whose outside is exactly the transparent key colour,
        # so the corners stay clean on any wallpaper.
        card(self.cv, 0, 0, self.W, self.H, r, t.bg, t.border)

        if not self.HEADER:
            self._draw()
            return
        # Collapse chevron
        self.cv.create_rectangle(0, 0, HDR_H, HDR_H,
                                 fill="", outline="", tags="collapse_btn")
        glyph(self.cv, HDR_H // 2 + 2, HDR_H // 2 + 1,
              "chevron_right" if self._collapsed else "chevron_down",
              t.txt2, 11, tags="collapse_btn")

        # Resize grip — only shown when resize is enabled
        if (not self._collapsed and self.mgr.data.get("resize_enabled", True)
                and (self.MIN_W != self.MAX_W or self.MIN_H != self.MAX_H)):
            for dx, dy in ((5, 5), (5, 9), (9, 5)):
                x, y = self.W - 4 - dx, self.H - 4 - dy
                self.cv.create_oval(x - 1, y - 1, x + 1, y + 1, fill=t.border, outline="")
        self._draw()

    def paint_header(self, title: str, meta: str = "", meta_on: bool = False,
                     action: bool = False) -> None:
        """Shared header: title left, quiet status and an add button right."""
        t = self._theme()
        right = self.W - 14
        if action:
            size = 2 * ACTION_R
            x2, y1 = self.W - 8, (HDR_H - size) // 2
            _rounded_rect(self.cv, x2 - size, y1, x2, y1 + size, 5, fill=t.btn,
                          outline=t.border)
            glyph(self.cv, x2 - size / 2, y1 + size / 2, "add", t.txt, 12, tags="add_btn")
            right = x2 - size - 10
        meta_w = 0
        self._meta_left = None
        if meta and not self._collapsed:
            item = self.cv.create_text(right, HDR_H // 2, text=meta, font=TYPE["meta"],
                                       fill=t.txt2, anchor="e")
            x1, _, x2, _ = self.cv.bbox(item)
            self._meta_left = x1
            meta_w = x2 - x1 + 10
            if meta_on:      # a small live dot before the status
                cy = HDR_H // 2 + 1
                self.cv.create_oval(x1 - 11, cy - 3, x1 - 5, cy + 3, fill=t.ok, outline="")
                meta_w += 10
        room = max(24, right - meta_w - (HDR_H + 2))
        item = self.cv.create_text(HDR_H + 2, HDR_H // 2, text=title,
                                   font=TYPE["header"], fill=t.txt, anchor="w")
        # Trim long titles to the space left of the status text.
        while title and self.cv.bbox(item)[2] - self.cv.bbox(item)[0] > room:
            title = title[:-1]
            self.cv.itemconfigure(item, text=title.rstrip() + "…")


    def paint_panel(self, x1: int, y1: int, x2: int, y2: int, fill: str | None = None,
                    glow: str | None = None):
        """Inset card on the widget surface (Windows 11 'layer')."""
        from desktop_widgets.ui.drawing import panel_image
        t = self._theme()
        photo = panel_image(self.cv, x2 - x1, y2 - y1, R_PANEL, fill or t.btn, t.border, t.bg)
        return self.cv.create_image(x1, y1, image=photo, anchor="nw")

    def paint_empty(self, kind: str, title: str, hint: str, top: int = HDR_H) -> None:
        """Empty state: the widget's icon, a short title and a hint."""
        from PIL import ImageTk
        from desktop_widgets.ui.drawing import widget_icon
        t = self._theme()
        x1, y1, x2, y2 = INSET, top, self.W - INSET, self.H - INSET
        self.paint_panel(x1, y1, x2, y2)
        cy = (y1 + y2) // 2
        compact = y2 - y1 < 110
        if not compact:
            photo = ImageTk.PhotoImage(widget_icon(kind, t.txt2, 28), master=self.cv)
            self.__dict__.setdefault("_empty_refs", []).append(photo)
            del self._empty_refs[:-2]
            self.cv.create_image(self.W // 2, cy - 26, image=photo)
        self.cv.create_text(self.W // 2, cy + (0 if compact else 6) - 6, text=title,
                            font=TYPE["strong"], fill=t.txt)
        self.cv.create_text(self.W // 2, cy + (0 if compact else 6) + 13, text=hint,
                            font=TYPE["caption"], fill=t.txt2,
                            width=max(60, x2 - x1 - 24), justify="center")

    def _home_block(self) -> dict | None:
        """The saved data block holding this widget's x/y (its "home")."""
        return None

    def restore_home(self) -> None:
        """Go back to the saved position and size, fitted to the current screens.

        Used when the display layout changes (a monitor reconnects, the
        resolution settles after sign-in). The saved layout is never
        overwritten here, so a temporarily small screen cannot lose it."""
        blk = self._home_block()
        if not blk or self._mode:
            return
        if hasattr(self, "_natural_w"):          # folders, files and stacks size to content
            self.W, self._full_h = self._natural_w, self._natural_h
        else:
            if blk.get("w") and self.MIN_W != self.MAX_W:
                self.W = max(self.MIN_W, min(self.MAX_W, int(blk["w"])))
            if blk.get("h") and self.MIN_H != self.MAX_H:
                self._full_h = max(self.MIN_H, min(self.MAX_H, int(blk["h"])))
        self.H = HDR_H if self._collapsed else self._full_h
        x, y = int(blk.get("x", self._win_x())), int(blk.get("y", self._win_y()))
        x, y = clamp(x, y, self.W, self.H, area_for(self.win, x, y, self.W, self.H))
        self.win.geometry(f"{self.W}x{self.H}+{x}+{y}")
        self.cv.config(width=self.W, height=self.H)
        self.redraw()

    def fit_work_area(self):
        """Keep content growth, expansion and display changes above the taskbar."""
        x, y = self._win_x(), self._win_y()
        area = area_for(self.win, x, y, self.W, self.H)
        left, top, right, bottom = area
        width = min(self.W, max(1, right-left-20))
        height = min(self.H, max(1, bottom-top-20))
        nx, ny = clamp(x, y, width, height, area)
        if (width, height, nx, ny) != (self.W, self.H, x, y):
            self.W, self.H = width, height
            self.win.geometry(f'{width}x{height}+{nx}+{ny}')
            self.cv.configure(width=width, height=height)

    def tile_range(self, count, cols, cell_h, pad, top=HDR_H):
        """Scroll rows inside the widget when its contents exceed the work area."""
        rows = max(1, (self.H - top - pad) // cell_h)
        total_rows = (count + cols - 1) // cols
        self._max_row_offset = max(0, total_rows - rows)
        self._row_offset = min(getattr(self, '_row_offset', 0), self._max_row_offset)
        if not getattr(self, '_tile_wheel_bound', False):
            self.cv.bind('<MouseWheel>', self._scroll_tiles)
            self._tile_wheel_bound = True
        if self._max_row_offset:
            self.cv.create_text(self.W//2, self.H-8,
                                text='Scroll for more', fill=self._theme().txt2,
                                font=TYPE['caption'])
        start = self._row_offset * cols
        return range(start, min(count, start + rows*cols))

    def _scroll_tiles(self, event):
        if self._collapsed or self._mode or not event.delta:
            return
        self._row_offset = max(0, min(self._max_row_offset,
                                      self._row_offset + (-1 if event.delta > 0 else 1)))
        self.redraw()
        return 'break'

    def destroy(self) -> None:
        self._hide_prev()
        motion.vanish(self.win)

    # ── Subclass stubs ─────────────────────────────────────

    def _draw(self) -> None:
        """Override in subclass to draw widget body."""
        pass

    def _glow(self) -> str | None:
        """Colour of the soft corner light; widgets pick their own (or None)."""
        return self._theme().accent

    def _theme(self):
        """Override to support per-widget theme overrides."""
        import desktop_widgets.config as config
        return config.get_theme(self.mgr.data)

    def _get_rect(self) -> tuple[int, int, int, int]:
        """Return current (x, y, w, h)."""
        return (self._win_x(), self._win_y(), self.W, self.H)

    def _win_x(self) -> int:
        """
        Read window X from the geometry string — avoids DWM shadow offset.
        winfo_x() on Windows with overrideredirect adds ~8px per save/reload cycle.
        """
        try:
            g = self.win.geometry()  # e.g. "300x200+150+80"
            return int(g.split("+")[1])
        except Exception:
            return self.win.winfo_x()

    def _win_y(self) -> int:
        """Read window Y from the geometry string — see _win_x."""
        try:
            g = self.win.geometry()
            return int(g.split("+")[2])
        except Exception:
            return self.win.winfo_y()

    def _save_geometry(self) -> None:
        """Override in subclass to persist position."""
        pass

    def _notify_collapse_change(self) -> None:
        """Called after collapse state changes. Override to persist."""
        pass

    # ── Collapse ───────────────────────────────────────────

    def toggle_collapse(self) -> None:
        if getattr(self, "_resizing_motion", False):
            return                                # still animating the last toggle
        self._collapsed = not self._collapsed
        old_h = self.H
        new_h = HDR_H if self._collapsed else self._full_h
        # Widgets stacked right below move along with the edge, frame by frame,
        # instead of jumping once the animation is over.
        plan = getattr(self.mgr, "collapse_moves", None)
        moves = plan(self, old_h, new_h) if plan else None

        def follow(e):
            for w, x, y0, y1 in moves or ():
                try:
                    w.win.geometry(f"+{x}+{round(y0 + (y1 - y0) * e)}")
                except tk.TclError:
                    pass

        def finish():
            self._resizing_motion = False
            self.redraw()
            self._notify_collapse_change()
            if moves is None:
                self.mgr.reflow_after_collapse(self)
            else:
                follow(1.0)
                for w, *_ in moves:
                    w._save_geometry()
        self._resizing_motion = True
        if self._collapsed:
            # Shrink the full drawing down to the header, then draw the header.
            self._full_h = self.H
            self.H = HDR_H
            motion.resize_height(self.win, self.cv, old_h, self.H, done=finish, follow=follow)
        else:
            self.H = self._full_h
            nx, ny = self._win_x(), self._win_y()
            nx, ny = clamp(nx, ny, self.W, self.H,
                           area_for(self.win, nx, ny, self.W, HDR_H))
            self.win.geometry(f"+{nx}+{ny}")
            # Draw the expanded widget first, then let the window grow over it.
            self.cv.config(height=self.H)
            self.redraw()
            self.win.geometry(f"{self.W}x{old_h}")
            motion.resize_height(self.win, self.cv, old_h, self.H, done=finish, follow=follow)

    # ── Edge detection ─────────────────────────────────────

    def _edge(self, x: int, y: int) -> str:
        """Returns resize edge only when resize_enabled is True in settings."""
        if self._collapsed:
            return ""
        if not self.mgr.data.get("resize_enabled", True):
            return ""
        r = x >= self.W - RSZ;  l = x <= RSZ
        b = y >= self.H - RSZ;  t_zone = HDR_H <= y <= HDR_H + RSZ
        if r and b: return "se"
        if l and b: return "sw"
        if r and t_zone: return "ne"
        if l and t_zone: return "nw"
        if r: return "e"
        if l: return "w"
        if b: return "s"
        return ""

    # ── Input events ───────────────────────────────────────

    def _on_cursor(self, e: tk.Event) -> None:
        edge = self._edge(e.x, e.y)
        if edge:
            self.cv.config(cursor=self._CURSORS.get(edge, "arrow"))
        elif e.y <= HDR_H:
            self.cv.config(cursor="hand2" if e.x <= HDR_H else "fleur")
        else:
            self.cv.config(cursor="arrow")

    def _on_press(self, e: tk.Event) -> None:
        self._px, self._py = e.x, e.y
        self._moved = False
        edge = self._edge(e.x, e.y)
        if edge:
            self._mode = "resize"
            self._rsz_edge = edge
            self._rsz_x0 = self._win_x()
            self._rsz_y0 = self._win_y()
            self._rsz_w0 = self.W
            self._rsz_h0 = self.H
        elif e.y <= HDR_H:
            # Check collapse button — full left square of the header
            if e.x <= HDR_H:
                self._mode = "collapse_click"
            else:
                self._mode = "drag"
        else:
            self._mode = ""
        self._on_press_extra(e)

    def _on_press_extra(self, e: tk.Event) -> None:
        """Hook for subclasses (e.g. GroupWin) to intercept press."""
        pass

    def _on_motion(self, e: tk.Event) -> None:
        dx = e.x - self._px; dy = e.y - self._py
        if abs(dx) < 2 and abs(dy) < 2: return
        self._moved = True

        if self._mode == "drag":
            self.win._motion_glide = None         # grabbed again: stop any glide
            nx = self._win_x() + dx
            ny = self._win_y() + dy
            nx, ny = clamp(nx, ny, self.W, self.H,
                           area_for(self.win, e.x_root, e.y_root))
            self.win.geometry(f"+{nx}+{ny}")
            self._show_prev(nx, ny)

        elif self._mode == "resize":
            self._do_resize(e)

        self._on_motion_extra(e)

    def _on_motion_extra(self, e: tk.Event) -> None:
        pass

    def _do_resize(self, e: tk.Event) -> None:
        """Universal resize — works for all widgets."""
        edge = self._rsz_edge
        mx = e.x_root; my = e.y_root
        x0, y0, w0, h0 = (self._rsz_x0, self._rsz_y0,
                           self._rsz_w0, self._rsz_h0)

        if "e" in edge:
            nw = max(self.MIN_W, min(self.MAX_W, mx - x0))
        elif "w" in edge:
            nw = max(self.MIN_W, min(self.MAX_W, x0 + w0 - mx))
        else:
            nw = self.W

        if "s" in edge:
            nh = max(self.MIN_H, min(self.MAX_H, my - y0))
        elif "n" in edge:
            nh = max(self.MIN_H, min(self.MAX_H, y0 + h0 - my))
        else:
            nh = self.H

        area = area_for(self.win, x0, y0, w0, h0)
        left, top, right, bottom = area
        nw = min(nw, max(1, (x0 + w0 - left - 10) if "w" in edge else right - x0 - 10))
        nh = min(nh, max(1, (y0 + h0 - top - 10) if "n" in edge else bottom - y0 - 10))
        self.W = nw
        if not self._collapsed:
            self.H = nh
            self._full_h = nh

        self.win.geometry(f"{nw}x{self.H}")
        self.cv.config(width=nw, height=self.H)

        if "w" in edge:
            self.win.geometry(f"+{x0 + w0 - nw}+{self._win_y()}")
        if "n" in edge:
            self.win.geometry(f"+{self._win_x()}+{y0 + h0 - nh}")

        self._on_resize_extra(nw, nh)
        self.redraw()

    def _on_resize_extra(self, nw: int, nh: int) -> None:
        """Hook for subclasses that need to update their layout on resize."""
        pass

    def _on_release(self, e: tk.Event) -> None:
        self._hide_prev()

        if self._mode == "collapse_click" and not self._moved:
            self.toggle_collapse()

        elif self._mode == "drag" and self._moved:
            nx, ny = self._win_x(), self._win_y()
            area = area_for(self.win, nx, ny, self.W, self.H)
            left, top, right, bottom = area
            sw, sh = right - left, bottom - top
            # Magnetic snap to other widgets and screen centre
            others = self._monitor_rects(area)
            nx, ny = magnetic_snap(nx-left, ny-top, self.W, self.H,
                                   [(x-left, y-top, w, h) for x,y,w,h in others], sw=sw, sh=sh)
            nx, ny = clamp(nx+left, ny+top, self.W, self.H, area)
            # Settle into the snapped spot instead of jumping there
            motion.glide(self.win, nx, ny, ms=160, done=self._save_geometry)

            # Push all overlapping widgets away — 4 directions, cascading
            from desktop_widgets.utils import reflow_push_down
            all_widgets = self.mgr.all_widgets()
            other_widgets = [w for w in all_widgets if w is not self
                             and area_for(self.win, *w.rect()) == area]
            new_positions  = reflow_push_down(nx, ny, self.W, self.H,
                                              other_widgets, sw, sh, origin=(left, top))
            for widget, (wx, wy) in new_positions.items():
                ox, oy, _, _ = widget.rect()
                if wx != ox or wy != oy:
                    # Widgets that are in the way slide aside smoothly.
                    motion.glide(widget.win, wx, wy, ms=240, done=widget._save_geometry)

            self._save_geometry()

        elif self._mode == "resize" and self._moved:
            nx, ny = self._win_x(), self._win_y()
            nx, ny = clamp(nx, ny, self.W, self.H,
                           area_for(self.win, nx, ny, self.W, self.H))
            self.win.geometry(f"+{nx}+{ny}")
            if "w" in self._rsz_edge:
                # window moved — update stored position
                pass
            self._save_geometry()

        self._on_release_extra(e)
        self._mode = ""
        self._moved = False

    def _on_release_extra(self, e: tk.Event) -> None:
        pass

    # ── Snap preview ───────────────────────────────────────

    def _monitor_rects(self, area):
        return [r for r in self.mgr.all_rects(exclude=self)
                if area_for(self.win, *r) == area]

    def _show_prev(self, nx: int, ny: int) -> None:
        area = area_for(self.win, nx, ny, self.W, self.H)
        left, top, right, bottom = area
        sw, sh = right-left, bottom-top
        others = [(x-left, y-top, w, h) for x,y,w,h in self._monitor_rects(area)]
        sx, sy = magnetic_snap(nx-left, ny-top, self.W, self.H, others, sw=sw, sh=sh)
        sx, sy = clamp(sx+left, sy+top, self.W, self.H, area)

        # Ghost preview window
        if self._prev:
            try: self._prev.geometry(f"{self.W}x{self.H}+{sx}+{sy}")
            except: pass
        else:
            p = tk.Toplevel(self.mgr.root)
            p.overrideredirect(True)
            p.attributes("-alpha", 0.14)
            p.configure(bg=self._theme().accent)
            p.geometry(f"{self.W}x{self.H}+{sx}+{sy}")
            self._prev = p

        self._update_guides(sx-left, sy-top, others, sw, sh, left, top)

    def _update_guides(self, sx: int, sy: int,
                       others: list, sw: int, sh: int, left=0, top=0) -> None:
        """Draw dashed alignment guide lines when snapped to another widget's edge."""
        t = self._theme()
        THRESH = 6

        guides = []

        # Screen centre guides
        cx_snap = sw // 2 - self.W // 2
        cy_snap = sh // 2 - self.H // 2
        if abs(sx - cx_snap) <= THRESH:
            guides.append(("v", sw // 2))
        if abs(sy - cy_snap) <= THRESH:
            guides.append(("h", sh // 2))

        for ox, oy, ow, oh in others:
            if abs(sx - ox) <= THRESH:
                guides.append(("v", ox))
            if abs(sx - (ox + ow - self.W)) <= THRESH:
                guides.append(("v", ox + ow))
            if abs(sx - (ox + ow + MARGIN)) <= THRESH:
                guides.append(("v", ox + ow))
            if abs(sx + self.W + MARGIN - ox) <= THRESH:
                guides.append(("v", ox))
            if abs(sy - oy) <= THRESH:
                guides.append(("h", oy))
            if abs(sy - (oy + oh - self.H)) <= THRESH:
                guides.append(("h", oy + oh))
            if abs(sy - (oy + oh + MARGIN)) <= THRESH:
                guides.append(("h", oy + oh))
            if abs(sy + self.H + MARGIN - oy) <= THRESH:
                guides.append(("h", oy))

        if not guides:
            self._hide_guides()
            return

        if not hasattr(self, "_guide_win") or self._guide_win is None:
            from desktop_widgets.theme import CHROMA
            g = tk.Toplevel(self.mgr.root)
            g.overrideredirect(True)
            g.attributes("-transparentcolor", CHROMA)
            g.attributes("-alpha", 0.85)
            g.configure(bg=CHROMA)
            g.geometry(f"{sw}x{sh}+{left}+{top}")
            g.attributes("-topmost", True)
            gcv = tk.Canvas(g, bg=CHROMA, highlightthickness=0,
                            width=sw, height=sh)
            gcv.pack()
            self._guide_win = g
            self._guide_cv  = gcv
        else:
            try:
                self._guide_win.geometry(f"{sw}x{sh}+{left}+{top}")
                self._guide_cv.config(width=sw, height=sh)
            except Exception:
                self._guide_win = None
                return

        self._guide_cv.delete("all")
        seen = set()
        for kind, pos in guides:
            if (kind, pos) in seen:
                continue
            seen.add((kind, pos))
            if kind == "v":
                self._guide_cv.create_line(pos, 0, pos, sh,
                    fill=t.accent, width=1, dash=(6, 4))
            else:
                self._guide_cv.create_line(0, pos, sw, pos,
                    fill=t.accent, width=1, dash=(6, 4))

    def _hide_guides(self) -> None:
        if hasattr(self, "_guide_win") and self._guide_win:
            try: self._guide_win.destroy()
            except: pass
            self._guide_win = None
            self._guide_cv  = None

    def _hide_prev(self) -> None:
        if self._prev:
            try: self._prev.destroy()
            except: pass
            self._prev = None
        self._hide_guides()


def find_non_overlapping_release(x, y, w, h, others, sw, sh):
    from desktop_widgets.utils import find_non_overlapping
    return find_non_overlapping(x, y, w, h, others, sw, sh)
