"""
base_widget.py — What every desktop widget shares.

A widget is a piece of glass (ui/glass.py) without a title bar. Any empty spot
drags it, widths are whole columns so edges line up, and the right-click menu
is always the same: what you can add, Edit widget, Remove.

A subclass gives its saved data (_home_block), its size (_natural_w/_natural_h)
and draws itself on self.cv in _draw().

W, H and everything drawn are in design units (ui/scaled.py): self.k is how
much larger that is on this widget's screen. rect(), positions and pictures are
in real pixels.
"""
from __future__ import annotations

from desktop_widgets.ui import scaled as tk
from typing import TYPE_CHECKING

import desktop_widgets.config as config
import desktop_widgets.theme as _th
from desktop_widgets.services.screens import area_for, clamp, widget_scale
from desktop_widgets.ui.scaled import px, scale_of
from desktop_widgets.theme import CHROMA, HDR_H, MARGIN, PAD, RSZ, TYPE
from desktop_widgets.ui import glass, motion
from desktop_widgets.ui.drawing import glyph
from desktop_widgets.utils import magnetic_snap, push_desktop

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager


class BaseWidget:
    KIND = ""                   # apps, media, steam, system, notes, files
    MIN_UNITS = MAX_UNITS = 2   # allowed width in columns; equal means fixed
    DEFAULT_UNITS = 2
    RESIZE_H = False            # the height can be dragged as well
    TOOLS = ()                  # icons shown at the top right under the pointer

    _CURSORS = {"se": "size_nw_se", "sw": "size_ne_sw", "e": "size_we", "w": "size_we", "s": "size_ns"}

    def __init__(self, mgr: "Manager") -> None:
        self.mgr = mgr
        self.W, self.H = 100, 60
        self._mode = ""                         # drag | resize | reorder | ""
        self._rsz_edge = ""
        self._px = self._py = 0
        self._moved = False
        self._prev: tk.Toplevel | None = None   # where a dragged widget will land
        self._guide_win = self._guide_cv = None
        self._spots: list[dict] = getattr(self, "_spots", [])
        self._glass_photo = None
        self._glass_key = None
        self._glass_job = None
        self._inside = False                    # the pointer is on this widget

        self.win = tk.Toplevel(mgr.root)
        self.win.overrideredirect(True)
        self.win.configure(bg=CHROMA)
        self.win.attributes("-transparentcolor", CHROMA)
        self.win.attributes("-topmost", False)
        self.cv = tk.Canvas(self.win, bg=CHROMA, highlightthickness=0)
        self.cv.pack(fill="both", expand=True)

        self.cv.bind("<ButtonPress-1>",   self._on_press)
        self.cv.bind("<B1-Motion>",       self._on_motion)
        self.cv.bind("<ButtonRelease-1>", self._on_release)
        self.cv.bind("<Motion>",          self._on_cursor)
        self.cv.bind("<Leave>",           self._on_leave)
        self.cv.bind("<Button-3>",        self._right_click)
        self.win.bind("<Enter>",     lambda e: self._pointer_inside(True), add="+")
        self.win.bind("<Leave>",     self._pointer_left, add="+")
        self.win.bind("<Configure>", self._moved_or_sized, add="+")
        self.win.after(400, lambda: push_desktop(self.win.winfo_id()))

    # ── Data and size ──────────────────────────────────────

    def _home_block(self) -> dict:
        """The saved data of this widget (its place, size and choices)."""
        raise NotImplementedError

    @property
    def units(self) -> int:
        """Width in columns."""
        value = self._home_block().get("units", self.DEFAULT_UNITS)
        return max(self.MIN_UNITS, min(self.MAX_UNITS, int(value)))

    @property
    def _natural_w(self) -> int:
        return _th.units_w(self.units)

    @property
    def _natural_h(self) -> int:
        return self.H

    def _theme(self):
        return config.get_theme(self.mgr.data)

    # ── Scale ──────────────────────────────────────────────

    @property
    def k(self) -> float:
        return scale_of(self.win)

    @property
    def size_px(self) -> tuple[int, int]:
        """The widget's size on the screen."""
        return px(self.W * self.k), px(self.H * self.k)

    def _fit_scale(self, area) -> bool:
        """Take the scale of the screen the widget is on; True when it changed."""
        k = widget_scale(area, self.mgr.data)
        if k == self.k:
            return False
        tk.set_scale(self.win, k)
        return True

    def _take_size(self) -> None:
        self.W, self.H = self._natural_w, self._natural_h

    # ── Placing ────────────────────────────────────────────

    def place(self, x: int, y: int) -> None:
        """First placement, at the widget's own size."""
        x, y = self._settle(x, y)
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
        motion.appear(self.win)
        self.win.update_idletasks()         # show it (still see-through) now: a move before that can get lost

    def _settle(self, x, y) -> tuple[int, int]:
        """Take the scale and size for a spot, and keep it on the screen."""
        area = area_for(self.win, x, y, 40, 40)
        self._fit_scale(area)
        self._take_size()
        return clamp(x, y, *self.size_px, area, margin=px(MARGIN * self.k))

    def restore_home(self) -> None:
        """Go back to the saved position and size, fitted to the current screens.

        Used when the display layout changes (a monitor reconnects, the
        resolution settles after sign-in). The saved spot is never overwritten
        here, so a temporarily small screen cannot lose it."""
        blk = self._home_block()
        if self._mode:
            return
        x, y = self._settle(int(blk.get("x", self._win_x())), int(blk.get("y", self._win_y())))
        self.win.geometry(f"{self.W}x{self.H}+{x}+{y}")
        self.cv.config(width=self.W, height=self.H)
        self.redraw()

    def _refresh_size(self) -> None:
        """Take the size the contents need now, and keep neighbours clear of it."""
        old = self.rect()
        self._take_size()
        if self.size_px == old[2:]:
            return
        self.win.geometry(f"{self.W}x{self.H}")
        self.cv.config(width=self.W, height=self.H)
        self.fit_work_area()
        self.mgr.after_resize(self, old)

    def fit_work_area(self) -> None:
        """Keep content growth and display changes above the taskbar."""
        x, y = self._win_x(), self._win_y()
        if getattr(self.win, "_motion_glide", None) is not None:       # judge where it is sliding to
            x, y = self._home_block()["x"], self._home_block()["y"]
        area = area_for(self.win, x, y, *self.size_px)
        left, top, right, bottom = area
        k = self.k
        width = min(self.W, max(1, int((right - left) / k) - 2 * MARGIN))
        height = min(self.H, max(1, int((bottom - top) / k) - 2 * MARGIN))
        nx, ny = clamp(x, y, px(width * k), px(height * k), area, margin=px(MARGIN * k))
        if (width, height, nx, ny) != (self.W, self.H, x, y):
            self.W, self.H = width, height
            self.win._motion_glide = None
            self.win.geometry(f"{width}x{height}+{nx}+{ny}")
            self.cv.configure(width=width, height=height)

    def _win_x(self) -> int:
        """Window X from its geometry: winfo_x() can be stale right after a move."""
        return motion._position(self.win)[0]

    def _win_y(self) -> int:
        return motion._position(self.win)[1]

    def rect(self) -> tuple[int, int, int, int]:
        return (self._win_x(), self._win_y(), *self.size_px)

    def _save_geometry(self) -> None:
        blk = self._home_block()
        blk["x"], blk["y"] = self._win_x(), self._win_y()
        config.save(self.mgr.data)

    def destroy(self) -> None:
        self._hide_prev()
        motion.vanish(self.win)

    # ── Glass ──────────────────────────────────────────────

    def _tone(self, image, t):
        """Hook: work colour into the glass (a cover's glow, a calm text area).
        The image is in real pixels."""
        return image

    def _glass_image(self):
        t = self._theme()
        image = self._tone(glass.surface(*self.rect(), t), t)
        return glass.finish(image, t, glass.RADIUS * self.k)

    def _paint_glass(self) -> None:
        """The widget's surface for the spot it is at right now."""
        from PIL import ImageTk
        key = (*self.rect(), self._theme().bg, glass.version)
        self._glass_key = key
        self._glass_photo = ImageTk.PhotoImage(self._glass_image(), master=self.cv)
        if self.cv.find_withtag("glass"):
            self.cv.itemconfigure("glass", image=self._glass_photo)
        else:
            self.cv.create_image(0, 0, image=self._glass_photo, anchor="nw", tags="glass")
            self.cv.tag_lower("glass")

    def _moved_or_sized(self, e) -> None:
        if e.widget is self.win and self._glass_job is None:
            self._glass_job = self.win.after_idle(self._follow_glass)

    def _follow_glass(self) -> None:
        """The window moved: show the piece of wallpaper that is behind it now."""
        self._glass_job = None
        try:
            if self._glass_key and self._glass_key[:2] != (self._win_x(), self._win_y()) and glass.active():
                self._paint_glass()
        except tk.TclError:
            pass

    # ── Drawing ────────────────────────────────────────────

    def redraw(self) -> None:
        self.fit_work_area()
        self.cv.delete("all")
        self._spots = []
        self._paint_glass()
        self._draw()
        self._draw_tools()

    def _draw(self) -> None:
        """Override: draw the contents on self.cv."""

    def paint_title(self, text: str, room: int = 0) -> None:
        """The small name at the top left."""
        from desktop_widgets.ui.tiles import fit_label
        room = self.W - 2 * (PAD + 2) - (room or 26 * len(self.TOOLS))
        self.cv.create_text(PAD + 2, HDR_H // 2 + 2, text=fit_label(self.cv, text, TYPE["header"], room),
                            font=TYPE["header"], fill=self._theme().txt, anchor="w")

    def _tools_fit(self) -> bool:
        return True

    def _draw_tools(self) -> None:
        """Add and More: only there while the pointer is on the widget."""
        if not self.TOOLS or not self._tools_fit():
            return
        t = self._theme()
        state = "normal" if self._inside else "hidden"
        for i, (icon, command) in enumerate(reversed(self.TOOLS)):
            x, y = self.W - PAD - 9 - 28 * i, HDR_H // 2 + 2
            item = glyph(self.cv, x, y, icon, t.txt, 14, tags="tools")
            self.cv.itemconfigure(item, state=state)
            self._spots.insert(0, {"x1": x - 14, "y1": y - 16, "x2": x + 13, "y2": y + 16, "tool": True,
                                   "click": lambda c=command: getattr(self, c)()})

    def _more(self) -> None:
        self._right_click(None)

    def _pointer_inside(self, inside: bool) -> None:
        if inside != self._inside:
            self._inside = inside
            self.cv.itemconfigure("tools", state="normal" if inside else "hidden")

    def _pointer_left(self, _e=None) -> None:
        x, y = self.win.winfo_pointerxy()
        wx, wy, w, h = self.rect()
        self._pointer_inside(wx <= x < wx + w and wy <= y < wy + h)

    def paint_empty(self, icon: str, title: str, hint: str, top: int = 0, command=None) -> None:
        """Nothing to show yet: an icon, a short title and what to do."""
        t = self._theme()
        cx, cy = self.W // 2, (top + self.H) // 2
        glyph(self.cv, cx, cy - 26, icon, t.txt2, 22)
        self.cv.create_text(cx, cy + 4, text=title, font=TYPE["strong"], fill=t.txt)
        self.cv.create_text(cx, cy + 14, text=hint, font=TYPE["caption"], fill=t.txt2, anchor="n",
                            width=max(60, self.W - 2 * PAD), justify="center")
        if command:
            self._spots.append({"x1": 0, "y1": top, "x2": self.W, "y2": self.H, "click": command})

    # ── Rows of icons (Apps and Files) ─────────────────────

    def grid_cols(self) -> int:
        """How many icons fit next to each other."""
        return max(2, (self.W - 20) // (_th.ICON_SZ + 20))

    @staticmethod
    def grid_cols_at(width: int) -> int:
        return max(2, (width - 20) // (_th.ICON_SZ + 20))

    @staticmethod
    def cell_h() -> int:
        return _th.ICON_SZ + 30

    def grid_h(self, count: int, top: int, most_rows: int = 99) -> int:
        cols = self.grid_cols_at(self._natural_w)
        rows = max(1, min(most_rows, -(-count // cols)))
        return top + rows * self.cell_h() + PAD - 4

    def grid_cells(self, count: int, top: int, offset: int | None = None):
        """(index, x, y, width, height) of every icon that is visible now."""
        cols, cell_h = self.grid_cols(), self.cell_h()
        shown = max(1, (self.H - top - PAD + 4) // cell_h)
        if offset is None:
            offset = self._scroll_rows(-(-count // cols), shown, top)
        left, width = 10, (self.W - 20) / cols
        for i in range(offset * cols, min(count, (offset + shown) * cols)):
            x1 = round(left + (i % cols) * width)
            x2 = round(left + (i % cols + 1) * width)
            yield i, x1, top + (i // cols - offset) * cell_h, x2 - x1, cell_h

    def _scroll_rows(self, total: int, shown: int, top: int) -> int:
        """The first visible row; draws a thin position bar when there is more."""
        self._max_row_offset = most = max(0, total - shown)
        self._row_offset = min(getattr(self, "_row_offset", 0), most)
        if not getattr(self, "_wheel_bound", False):
            self.cv.bind("<MouseWheel>", self._scroll_tiles)
            self._wheel_bound = True
        if most:
            from desktop_widgets.ui.drawing import rounded_rect
            t = self._theme()
            y1, y2 = top + 4, self.H - PAD - 6
            size = max(18, (y2 - y1) * shown / total)
            y = y1 + (y2 - y1 - size) * self._row_offset / most
            rounded_rect(self.cv, self.W - 7, y, self.W - 4, y + size, 1, fill=_th.mix(t.bg, t.txt, 0.4))
        return self._row_offset

    def _scroll_tiles(self, event):
        if self._mode or not event.delta or not getattr(self, "_max_row_offset", 0):
            return None
        offset = max(0, min(self._max_row_offset, self._row_offset + (-1 if event.delta > 0 else 1)))
        if offset != self._row_offset:
            self._row_offset = offset
            self.redraw()
        return "break"

    # ── Pointer ────────────────────────────────────────────

    def _hit(self, x, y) -> dict | None:
        return next((s for s in self._spots if s["x1"] <= x <= s["x2"] and s["y1"] <= y <= s["y2"]), None)

    def _edge(self, x: int, y: int) -> str:
        """The edge being pointed at, when dragging it changes the size."""
        edge = "s" if self.RESIZE_H and y >= self.H - RSZ else ""
        if self.MIN_UNITS != self.MAX_UNITS:
            edge += "e" if x >= self.W - RSZ else "w" if x <= RSZ else ""
        return edge

    def _on_cursor(self, e: tk.Event) -> None:
        if self._mode:
            return
        edge, spot = self._edge(e.x, e.y), self._hit(e.x, e.y)
        tool = spot and spot.get("tool")
        self.cv.config(cursor=self._CURSORS[edge] if edge and not tool else "hand2" if spot else "arrow")

    def _on_leave(self, _e=None) -> None:
        """The pointer left the canvas."""

    def _on_press(self, e: tk.Event) -> None:
        self._px, self._py = e.x, e.y
        self._moved = False
        spot = self._hit(e.x, e.y)
        edge = "" if spot and spot.get("tool") else self._edge(e.x, e.y)
        if edge:
            self._mode, self._rsz_edge = "resize", edge
            self._rsz_from = self.rect()
        elif spot and "click" in spot:
            self._mode = "click"
            self._press_spot = spot
            return
        else:
            self._mode = "" if spot else "drag"
        self._on_press_extra(e)

    def _on_press_extra(self, e: tk.Event) -> None:
        """Hook: decide what a press on the contents does."""

    def _on_motion(self, e: tk.Event) -> None:
        dx, dy = e.x - self._px, e.y - self._py
        if not self._moved and abs(dx) < 4 and abs(dy) < 4:
            return
        self._moved = True
        if self._mode == "click":               # it was a drag after all
            self._mode = "drag"
        if self._mode == "drag":
            self.win._motion_glide = None       # grabbed again: stop any glide
            nx, ny = clamp(self._win_x() + px(dx * self.k), self._win_y() + px(dy * self.k), *self.size_px,
                           area_for(self.win, e.x_root, e.y_root), margin=px(MARGIN * self.k))
            self.win.geometry(f"+{nx}+{ny}")
            self._show_prev(nx, ny)
        elif self._mode == "resize":
            self._do_resize(e)
        self._on_motion_extra(e)

    def _on_motion_extra(self, e: tk.Event) -> None:
        """Hook for subclasses."""

    def _do_resize(self, e: tk.Event) -> None:
        """Steps through whole columns (and rows) while an edge is dragged."""
        x0, y0, w0, h0 = self._rsz_from
        blk, edge = self._home_block(), self._rsz_edge
        width = e.x_root - x0 if "e" in edge else x0 + w0 - e.x_root if "w" in edge else w0
        height = e.y_root - y0 if "s" in edge else h0
        blk["units"] = max(self.MIN_UNITS, min(self.MAX_UNITS, _th.units_for(width / self.k)))
        if "s" in edge:
            self._set_height(height / self.k)
        size = (self._natural_w, self._natural_h)
        if size == (self.W, self.H):
            return
        self.W, self.H = size
        x = x0 + w0 - self.size_px[0] if "w" in edge else x0
        self.win.geometry(f"{self.W}x{self.H}+{x}+{y0}")
        self.cv.config(width=self.W, height=self.H)
        self.redraw()

    def _set_height(self, height: float) -> None:
        """Hook: remember a dragged height (RESIZE_H)."""

    def _on_release(self, e: tk.Event) -> None:
        self._hide_prev()
        if self._mode == "click" and not self._moved:
            self._mode = ""
            self._press_spot["click"]()
            return
        if self._mode == "drag" and self._moved:
            area = area_for(self.win, *self.rect())
            if self._fit_scale(area):           # another monitor: take its size
                self._take_size()
                self.win.geometry(f"{self.W}x{self.H}")
                self.cv.config(width=self.W, height=self.H)
                self.redraw()
            nx, ny = self._snapped(self._win_x(), self._win_y(), area)
            self._home_block()["x"], self._home_block()["y"] = nx, ny
            motion.glide(self.win, nx, ny, ms=160, done=self._save_geometry)
            self.mgr.make_room(self, (nx, ny, *self.size_px))
            self._did("drag")
        elif self._mode == "resize" and self._moved:
            self.fit_work_area()
            self._save_geometry()
            self.mgr.after_resize(self, self._rsz_from)
        self._on_release_extra(e)
        self._mode = ""
        self._moved = False

    def _on_release_extra(self, e: tk.Event) -> None:
        """Hook for subclasses."""

    # ── Right-click ────────────────────────────────────────

    def _did(self, what: str) -> None:
        """Tell the first-start card (ui/welcome_screen.py) what was tried."""
        tell = getattr(self.mgr, "did", None)
        if tell:
            tell(what)

    def _right_click(self, e) -> None:
        self._did("menu")
        spot = self._hit(e.x, e.y) if e is not None else None
        if spot and "right" in spot:
            spot["right"]()
        else:
            self.mgr.widget_menu(self)

    def menu_items(self) -> list:
        """What this widget offers above Edit widget: [(label, icon, command)]."""
        return []

    # ── Where a dragged widget lands ───────────────────────

    def _snapped(self, x, y, area):
        left, top, right, bottom = area
        others = [(ox - left, oy - top, w, h) for ox, oy, w, h in self._monitor_rects(area)]
        gap = px(MARGIN * self.k)
        sx, sy = magnetic_snap(x - left, y - top, *self.size_px, others, threshold=px(16 * self.k),
                               sw=right - left, sh=bottom - top, gap=gap)
        sx, sy = clamp(sx + left, sy + top, *self.size_px, area, margin=gap)
        dock = getattr(self.mgr, "dock", None)
        return self.mgr.beside_dock((sx, sy, *self.size_px), area) if dock else (sx, sy)

    def _monitor_rects(self, area):
        return [r for r in self.mgr.all_rects(exclude=self) if area_for(self.win, *r) == area]

    def _show_prev(self, nx: int, ny: int) -> None:
        w, h = self.size_px
        area = area_for(self.win, nx, ny, w, h)
        sx, sy = self._snapped(nx, ny, area)
        if self._prev is None:
            self._prev = tk.Toplevel(self.mgr.root)
            self._prev.overrideredirect(True)
            self._prev.attributes("-alpha", 0.14)
            self._prev.configure(bg=self._theme().accent)
        self._prev.geometry(f"{w}x{h}+{sx}+{sy}")
        self._update_guides(sx, sy, area)

    def _update_guides(self, sx: int, sy: int, area) -> None:
        """Dashed lines along the edges the widget lines up with."""
        left, top, right, bottom = area
        guides, (w, h), gap = set(), self.size_px, px(MARGIN * self.k)
        if sx == left + (right - left) // 2 - w // 2:
            guides.add(("v", left + (right - left) // 2))
        for ox, oy, ow, oh in self._monitor_rects(area):
            for mine, edge in ((sx, ox), (sx + w, ox + ow), (sx, ox + ow + gap), (sx + w, ox - gap)):
                if mine == edge:
                    guides.add(("v", edge))
            for mine, edge in ((sy, oy), (sy + h, oy + oh), (sy, oy + oh + gap), (sy + h, oy - gap)):
                if mine == edge:
                    guides.add(("h", edge))
        if not guides:
            self._hide_guides()
            return
        width, height = right - left, bottom - top
        if self._guide_win is None:
            self._guide_win = g = tk.Toplevel(self.mgr.root)
            g.overrideredirect(True)
            g.attributes("-transparentcolor", CHROMA)
            g.attributes("-alpha", 0.85)
            g.configure(bg=CHROMA)
            self._guide_cv = tk.Canvas(g, bg=CHROMA, highlightthickness=0)
            self._guide_cv.pack(fill="both", expand=True)
        self._guide_win.geometry(f"{width}x{height}+{left}+{top}")
        self._guide_cv.delete("all")
        accent = self._theme().accent
        for kind, at in guides:
            line = (at - left, 0, at - left, height) if kind == "v" else (0, at - top, width, at - top)
            self._guide_cv.create_line(*line, fill=accent, width=1, dash=(6, 4))

    def _hide_guides(self) -> None:
        if self._guide_win is not None:
            self._guide_win.destroy()
            self._guide_win = self._guide_cv = None

    def _hide_prev(self) -> None:
        if self._prev is not None:
            self._prev.destroy()
            self._prev = None
        self._hide_guides()
