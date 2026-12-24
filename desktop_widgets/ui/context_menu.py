"""context_menu.py — The right-click menu: a small rounded flyout with icons."""
from __future__ import annotations
from desktop_widgets.ui import scaled as tk

from desktop_widgets import theme as th
from desktop_widgets.services.screens import area_for, area_scale, clamp
from desktop_widgets.theme import CHROMA, ICON, TYPE
from desktop_widgets.ui import motion
from desktop_widgets.ui.drawing import rounded_rect

ITEM_H, LINE_H, MIN_W, PAD, RADIUS = 34, 9, 200, 6, 12


class ContextMenu:
    """items: (label, icon name, command), or None for a line. Something with
    the delete icon is shown in red."""

    def __init__(self, root: tk.Misc, t, items: list) -> None:
        self.root, self.t = root, t
        self.items = [i for n, i in enumerate(items) if i or (0 < n < len(items) - 1)]
        self.hover: int | None = None
        self.win: tk.Toplevel | None = None

    def show(self, x: int, y: int) -> None:
        t = self.t
        area = area_for(self.root, x, y)
        k = area_scale(area)
        measure = tk.Font(self.root, TYPE["body"], k).measure
        self.w = w = max([MIN_W] + [measure(i[0]) + 72 for i in self.items if i])
        self.rows, at = [], PAD                     # (y1, y2, index) of everything clickable
        for n, item in enumerate(self.items):
            if item:
                self.rows.append((at, at + ITEM_H, n))
            at += ITEM_H if item else LINE_H
        h = at + PAD
        x, y = clamp(x, y, tk.px(w * k), tk.px(h * k), area, margin=4)
        self.win = win = tk.Toplevel(self.root, scale=k)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.attributes("-transparentcolor", CHROMA)
        win.configure(bg=CHROMA)
        win.geometry(f"{w}x{h}+{x}+{y}")
        motion.appear(win, ms=110)                  # quick fade, like Windows menus
        self.cv = cv = tk.Canvas(win, width=w, height=h, bg=CHROMA, highlightthickness=0)
        cv.pack(fill="both", expand=True)
        rounded_rect(cv, 0, 0, w, h, RADIUS, fill=t.bg, outline=t.border, hard=True)
        at = PAD
        for item in self.items:
            if not item:
                cv.create_line(12, at + LINE_H // 2, w - 12, at + LINE_H // 2, fill=t.border)
            at += ITEM_H if item else LINE_H
        cv.bind("<Motion>", lambda e: self._point(self._at(e.x, e.y)))
        cv.bind("<Leave>", lambda e: self._point(None))
        cv.bind("<ButtonRelease-1>", lambda e: self._choose(self._at(e.x, e.y)))
        cv.bind("<ButtonPress>", self._outside)     # the grab sends presses elsewhere here too
        for key, step in (("<Down>", 1), ("<Up>", -1)):
            win.bind(key, lambda e, s=step: self._step(s))
        win.bind("<Return>", lambda e: self._choose(self.hover))
        win.bind("<Escape>", lambda e: self.close())
        win.bind("<FocusOut>", lambda e: self.close())
        self._draw()
        win.focus_force()
        win.grab_set()

    def _draw(self) -> None:
        t, cv = self.t, self.cv
        cv.delete("item")
        for y1, y2, n in self.rows:
            label, icon, _command = self.items[n]
            color = t.danger if icon == "delete" else t.txt
            if n == self.hover:
                cv.addtag_withtag("item", rounded_rect(cv, 5, y1, self.w - 5, y2, 8, fill=t.btn_h))
            cy = (y1 + y2) // 2
            if icon:
                cv.create_text(25, cy, text=ICON[icon], fill=color, font=(th.ICON_FONT, -14), tags="item")
            cv.create_text(48, cy, text=label, anchor="w", font=TYPE["body"], fill=color, tags="item")

    def _at(self, x, y) -> int | None:
        return next((n for y1, y2, n in self.rows if y1 <= y < y2 and 0 <= x < self.w), None)

    def _point(self, n) -> None:
        if n != self.hover and self.win is not None:
            self.hover = n
            self._draw()

    def _step(self, step: int) -> None:
        order = [n for *_y, n in self.rows]
        at = order.index(self.hover) + step if self.hover in order else (0 if step > 0 else -1)
        self._point(order[at % len(order)])

    def _choose(self, n) -> None:
        if n is None:
            return
        command = self.items[n][2]
        self.close()
        command()

    def _outside(self, e) -> None:
        if not (0 <= e.x < self.w and 0 <= e.y < self.win.winfo_height()):
            self.close()

    def close(self) -> None:
        win, self.win = self.win, None
        if win is not None:
            try:
                win.grab_release()
            except tk.TclError:
                pass
            motion.vanish(win, ms=110)
