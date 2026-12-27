"""update_card.py — A small card next to the search bar when a new version is
there. It never takes the keyboard or covers the middle of the screen, and the
download runs in it too.
"""
from __future__ import annotations
import textwrap

from PIL import Image, ImageTk

import desktop_widgets.config as config
from desktop_widgets import theme as th
from desktop_widgets.theme import TYPE
from desktop_widgets.ui import motion, scaled as tk
from desktop_widgets.ui.components import RoundedButton, close_button, open_window
from desktop_widgets.ui.drawing import rounded_rect

W, H, SIDE = 360, 132, 16      # as wide as the search bar
ICON = 44
TEXT_X = SIDE + ICON + 14
GAP = 12                        # between the card and the bar
GOODBYE = 5000                  # how long "you find it in Settings" stays


def summary(body: str) -> str:
    """The first change, and how many more there are."""
    changes = [line[2:].strip() for line in (body or "").splitlines() if line.startswith(("- ", "* "))]
    if not changes:
        return "Improvements and fixes"
    more = f"  ·\u00a0{len(changes) - 1}\u00a0more" if len(changes) > 1 else ""
    return textwrap.shorten(changes[0], 84 - len(more), placeholder="…") + more


class UpdateCard:
    def __init__(self, mgr, updates) -> None:
        self.mgr, self.updates = mgr, updates
        self.t, self.closed, self.said_bye = config.get_theme(mgr.data), False, False
        self.win, self.cv = open_window(mgr, W, H, self.t, *self._place())
        self.k = tk.scale_of(self.win)
        updates.watch(self.show)
        self.show()

    def _place(self) -> tuple[int, int]:
        """Above or below the search bar, level with its outer edge."""
        from desktop_widgets.services.screens import area_for, area_scale
        bar = self.mgr.tray_bar
        x, y, w, h = bar.rect()
        k = area_scale(area_for(self.mgr.root, x + w // 2, y + h // 2))
        gap = tk.px(GAP * k)
        return (x if bar.corner.endswith("left") else x + w - tk.px(W * k),
                y + h + gap if bar.corner.startswith("top") else y - gap - tk.px(H * k))

    def _icon(self):
        from desktop_widgets.ui.tray import icon_path
        size = tk.px(ICON * self.k)
        with Image.open(icon_path()) as ico:
            ico.size = max(ico.info["sizes"])
            image = ico.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
        base = Image.new("RGBA", image.size, self.t.bg)
        base.alpha_composite(image)
        return ImageTk.PhotoImage(base.convert("RGB"), master=self.cv)

    # ── What it says ───────────────────────────────────────

    def show(self) -> None:
        if self.closed:
            return
        cv, t, up = self.cv, self.t, self.updates
        if up.state == "installing" and cv.find_withtag("bar"):     # only further: nothing is made again
            return self._progress()
        for child in cv.winfo_children():
            child.destroy()
        cv.delete("all")
        rounded_rect(cv, 0, 0, W, H, th.R_WIN, fill=t.bg, outline=t.border, hard=True)
        self._photo = self._icon()
        cv.create_image(SIDE, SIDE, image=self._photo, anchor="nw")
        busy, failed = up.state == "installing", up.state == "failed"
        title, detail = f"Version {up.version} is ready", summary(up.release.get("body"))
        if self.said_bye:
            title, detail = "We won’t show this again", "New versions wait for you in Settings, under Updates"
        elif busy:
            title, detail = f"Updating to {up.version}", "Your widgets come back by themselves"
        elif failed:
            title, detail = "The update didn’t work", up.problem
        cv.create_text(TEXT_X, SIDE + 10, text=title, anchor="w", font=TYPE["title"], fill=t.txt, tags="title")
        cv.create_text(TEXT_X, SIDE + 23, text=detail, anchor="nw", font=TYPE["caption"], fill=t.txt2,
                       width=W - TEXT_X - (SIDE if busy else 36), tags="detail")
        y = H - SIDE
        if busy:
            cv.create_text(SIDE, y - 20, anchor="w", font=TYPE["caption"], fill=t.txt2, tags="step")
            rounded_rect(cv, SIDE, y - 8, W - SIDE, y - 2, 3, fill=th.mix(t.bg, t.txt, 0.14))
            return self._progress()
        close_button(cv, W - 38, 8, t, self.close if self.said_bye else self.later, size=28)
        if self.said_bye:
            return
        x = W - SIDE
        for text, command, accent in (("Try again" if failed else "Update", up.install, True), ("Later", self.later, False)):
            button = RoundedButton(cv, text, command, t, accent=accent, height=32, padx=16)
            cv.create_window(x, y, window=button, anchor="se")
            x -= int(button.cget("width")) + 8
        if up.tell and not failed:
            link = cv.create_text(SIDE, y - 16, text="Don’t show again", anchor="w", font=TYPE["caption"],
                                  fill=t.txt2, tags="never")
            cv.tag_bind(link, "<ButtonRelease-1>", lambda e: self.never())
            cv.tag_bind(link, "<Enter>", lambda e: (cv.itemconfigure(link, fill=t.txt), cv.config(cursor="hand2")))
            cv.tag_bind(link, "<Leave>", lambda e: (cv.itemconfigure(link, fill=t.txt2), cv.config(cursor="")))

    def _progress(self) -> None:
        cv, up = self.cv, self.updates
        cv.itemconfigure("step", text=up.step + (f"  ·  {up.part:.0%}" if up.part is not None else "…"))
        cv.delete("bar")
        part = max(0.04, min(1.0, up.part if up.part is not None else 0))
        cv.addtag_withtag("bar", rounded_rect(cv, SIDE, H - SIDE - 8, SIDE + (W - 2 * SIDE) * part, H - SIDE - 2, 3,
                                              fill=self.t.accent))

    # ── Choices ────────────────────────────────────────────

    def later(self) -> None:
        self.updates.later()
        self.close()

    def never(self) -> None:
        self.updates.set_tell(False)
        self.said_bye = True
        self.cv.config(cursor="")
        self.show()
        self.win.after(GOODBYE, self.close)

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            self.updates.unwatch(self.show)
            self.updates.card = None
            motion.vanish(self.win)
            if self.mgr.tray_bar:
                self.mgr.tray_bar.mark_update()
