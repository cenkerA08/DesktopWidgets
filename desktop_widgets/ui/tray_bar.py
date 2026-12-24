"""tray_bar.py — The little bar in a corner: search, add a widget, settings."""
from __future__ import annotations
from desktop_widgets.ui import scaled as tk
from typing import TYPE_CHECKING

from PIL import ImageTk

import desktop_widgets.config as config
from desktop_widgets import theme as th
from desktop_widgets.services.screens import area_for, corner_position, widget_scale
from desktop_widgets.theme import CHROMA, ICON
from desktop_widgets.ui import glass, motion
from desktop_widgets.ui.drawing import rounded_rect
from desktop_widgets.utils import push_desktop

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager


class TrayBar:
    BUTTONS = (("search", "search"), ("add", "add"), ("settings", "settings"))
    CELL, PAD = 44, 4
    W = CELL * len(BUTTONS) + 2 * PAD
    H = 44

    def __init__(self, mgr: "Manager") -> None:
        self.mgr = mgr
        self._hover = None
        self.win = tk.Toplevel(mgr.root)
        self.win.overrideredirect(True)
        self.win.configure(bg=CHROMA)
        self.win.attributes("-transparentcolor", CHROMA)
        self.cv = tk.Canvas(self.win, width=self.W, height=self.H, bg=CHROMA, highlightthickness=0, cursor="hand2")
        self.cv.pack(fill="both", expand=True)
        self.cv.bind("<Motion>", lambda e: self._point(self._key_at(e.x)))
        self.cv.bind("<Leave>", lambda e: self._point(None))
        self.cv.bind("<ButtonRelease-1>", self._click)
        self.reposition()
        self._desktop_job = self.win.after(500, lambda: push_desktop(self.win.winfo_id()))

    def rect(self) -> tuple[int, int, int, int]:
        k = tk.scale_of(self.win)
        return (*motion._position(self.win), tk.px(self.W * k), tk.px(self.H * k))

    def reposition(self) -> None:
        root = self.mgr.root
        area = area_for(root, 0, 0, root.winfo_screenwidth(), root.winfo_screenheight())
        k = widget_scale(area, self.mgr.data)
        tk.set_scale(self.win, k)
        x, y = corner_position(area, tk.px(self.W * k), tk.px(self.H * k),
                               self.mgr.data.get("tray_corner", "bottom_right"), margin=tk.px(24 * k))
        self.cv.configure(width=self.W, height=self.H)
        self.win.geometry(f"{self.W}x{self.H}+{x}+{y}")
        self.redraw()

    def _point(self, key) -> None:
        if key != self._hover:
            self._hover = key
            self.redraw()

    def _key_at(self, x):
        i = (x - self.PAD) // self.CELL
        return self.BUTTONS[i][0] if 0 <= i < len(self.BUTTONS) else None

    def _click(self, event) -> None:
        action = {"search": self.mgr.toggle_launcher, "add": self.mgr.show_add_picker,
                  "settings": self.mgr.open_settings}.get(self._key_at(event.x))
        if action:
            action()

    def redraw(self) -> None:
        t, cv = config.get_theme(self.mgr.data), self.cv
        cv.delete("all")
        x, y, w, h = self.rect()
        self._photo = ImageTk.PhotoImage(glass.finish(glass.surface(x, y, w, h, t), t, 16 * tk.scale_of(cv)), master=cv)
        cv.create_image(0, 0, image=self._photo, anchor="nw")
        for i, (key, icon) in enumerate(self.BUTTONS):
            x1 = self.PAD + i * self.CELL
            if self._hover == key:
                rounded_rect(cv, x1 + 2, 5, x1 + self.CELL - 2, self.H - 5, 11, fill=th.mix(t.bg, t.txt, 0.16))
            cv.create_text(x1 + self.CELL // 2, self.H // 2, text=ICON[icon], fill=t.txt, font=(th.ICON_FONT, -16))

    def destroy(self) -> None:
        try:
            self.win.after_cancel(self._desktop_job)
            self.win.destroy()
        except tk.TclError:
            pass
