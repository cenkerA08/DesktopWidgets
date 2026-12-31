"""Add widget: pick a kind on the left, then what it should look like."""
from __future__ import annotations

import time

from desktop_widgets.ui import scaled as tk

from PIL import Image, ImageDraw, ImageTk

from desktop_widgets import config
from desktop_widgets import theme as th
from desktop_widgets.theme import ICON, TYPE, on_color
from desktop_widgets.ui import glass, motion, previews
from desktop_widgets.ui.components import NavItem, close_button, open_window
from desktop_widgets.ui.drawing import rounded_rect

# kind: (name, icon, question, [(look, name, what it is)])
KINDS = {
    "apps": ("Apps", "apps", "Choose how your apps look", [
        ("dock", "Dock", "One slim bar, one click"),
        ("icons", "Icons", "Rows with their names"),
        ("tiles", "Tiles", "Most used app is largest"),
        ("tabs", "Tabs", "Several groups of apps"),
        ("piles", "Collections", "Games in piles of covers")]),
    "today": ("Today", "calendar", "Choose what today looks like", [
        ("clock", "Clock", "The time, the date and the weather"),
        ("days", "Forecast", "With the weather of the coming days"),
        ("dots", "Dots", "Large digits made of dots")]),
    "media": ("Media", "music", "Choose a media player", [
        ("player", "Player", "Large cover with a spinning record"),
        ("record", "Record", "One large record that keeps turning"),
        ("album", "Album", "A small square with the cover"),
        ("wave", "Wave", "Moving bars as the timeline"),
        ("compact", "Compact", "One slim row")]),
    "steam": ("Steam", "game", "Choose what to see from Steam", [
        ("games", "Games", "Your last game, and the others below"),
        ("achievements", "Achievements", "How far you are, and what is next"),
        ("playtime", "Playtime", "Your hours of every day")]),
    "system": ("System", "stats", "Choose how your PC is shown", [
        ("rings", "Rings", "CPU, memory and GPU at a glance"),
        ("graphs", "Graphs", "A graph and the details you pick")]),
    "notes": ("Notes", "note", "Choose a size", [
        ("small", "Small", "A sticky note"),
        ("large", "Large", "Room for a list to tick off")]),
    "files": ("Files", "folder", "Choose which files to show", [
        ("folder", "Folder", "What is in a folder, like Downloads"),
        ("shortcuts", "Shortcuts", "Files you pick yourself")]),
}
W, H, NAV_W = 1000, 588, 212
CARD_H, PIC_H = 236, 172


def columns(kind: str) -> tuple[int, int]:
    """(cards next to each other, their width)."""
    cols = 3 if len(KINDS[kind][3]) > 4 else 2
    return cols, (W - NAV_W - 48 - (cols - 1) * 16) // cols


def current_look(mgr, kind: str) -> str | None:
    """The look on the desktop now, for kinds there is only one widget of."""
    if kind == "steam":                         # one of each type: none switches to another
        return None
    key = "statsplus" if kind == "system" else kind
    widget = getattr(mgr, f"{key}_win", None) if kind not in ("apps", "files") else None
    if widget is None:
        return None
    if kind == "notes":
        return "small" if widget.units == 1 else "large"
    return widget._home_block().get("layout") or KINDS[kind][3][0][0]


_made: dict = {}                    # pictures from before, so opening this again is instant
FADE_MS = 150                       # new ones wait until the window is there


def _state(data: dict, t) -> tuple:
    """While this is the same, so are the pictures."""
    return (repr(t), glass.version, round(time.time() / 900), len(data.get("usage", {})),
            tuple((g["id"], g["name"], len(g["apps"])) for g in data.get("groups", [])))


class AddWidgetScreen:
    def __init__(self, mgr, kind: str = "apps", look: str | None = None):
        self.mgr = mgr
        self.t = t = config.get_theme(mgr.data)
        self._state = _state(mgr.data, t)
        self._fresh = True
        self.win, cv = open_window(mgr, W, H, t)
        self.cv = cv
        rounded_rect(cv, 1, 1, NAV_W, H - 1, th.R_WIN - 1, fill=th.mix(t.bg, t.txt, 0.05), corners="left")
        cv.create_text(24, 37, text="Add widget", anchor="w", fill=t.txt, font=TYPE["display"])
        self.nav = {}
        holder = tk.Frame(cv, bg=th.mix(t.bg, t.txt, 0.05))
        cv.create_window(12, 74, window=holder, anchor="nw")
        for key, (name, icon, _question, _looks) in KINDS.items():
            item = NavItem(holder, name, icon, lambda k=key: self.show(k), t, selected=key == kind,
                           width=NAV_W - 24, height=38)
            item.pack(pady=(0, 6))
            self.nav[key] = item
        close_button(cv, W - 44, 12, t, self.close)
        self.kind = self.chosen = None
        self._pictures: dict = {}
        self._waiting = None
        self.boxes: dict = {}
        cv.bind("<Motion>", lambda e: self._point(self._at(e.x, e.y)))
        cv.bind("<ButtonRelease-1>", lambda e: self._at(e.x, e.y) and self.add(self._at(e.x, e.y)))
        for key, step in (("<Right>", 1), ("<Left>", -1), ("<Down>", 2), ("<Up>", -2)):
            self.win.bind(key, lambda e, s=step: self._step(s))
        self.win.bind("<Return>", lambda e: self.add(self.chosen))
        self.win.bind("<Escape>", lambda e: self.close())
        self.win.bind("<Destroy>", self._destroyed)
        self.show(kind)
        if look in self.boxes:
            self._point(look)
        self.win.focus_force()

    def show(self, kind: str) -> None:
        self.kind, t, cv = kind, self.t, self.cv
        cols, self.card_w = columns(kind)
        for key, item in self.nav.items():
            item.set_selected(key == kind)
        _name, _icon, question, looks = KINDS[kind]
        self.now = current_look(self.mgr, kind)
        dock = kind == "apps" and getattr(self.mgr, "dock", None) is not None
        self.there = {"dock"} if dock else {self.now}       # can't be added again
        if kind == "steam":
            self.there = {w.LOOK for w in self.mgr.all_widgets() if w.KIND == "steam"}
        cv.delete("page")
        cv.create_text(NAV_W + 24, 34, text=question, anchor="w", fill=t.txt, font=TYPE["title"], tags="page")
        self.boxes, self._photos = {}, []
        for i, (look, name, detail) in enumerate(looks):
            if dock and look == "dock":
                detail = "You have it. Right-click to add"
            x, y = NAV_W + 24 + i % cols * (self.card_w + 16), 60 + i // cols * (CARD_H + 14)
            self.boxes[look] = (x, y)
            cv.addtag_withtag("page", rounded_rect(cv, x, y, x + self.card_w, y + CARD_H, 14, fill=t.btn, outline=t.border))
            cv.create_image(x + 8, y + 8, anchor="nw", tags=("page", f"pic_{look}"))
            cv.create_text(x + 14, y + PIC_H + 25, text=name, anchor="w", fill=t.txt, font=TYPE["strong"], tags="page")
            cv.create_text(x + 14, y + PIC_H + 45, text=detail, anchor="w", fill=t.txt2, font=TYPE["caption"], tags="page")
        self.chosen = None
        self._point(self.now or next((look for look, *_ in looks if look not in self.there), looks[0][0]))
        self._draw_next(first=True)

    def _draw_next(self, first: bool = False) -> None:
        """Pictures come in one at a time, so the screen itself opens at once."""
        if self._waiting:
            self.win.after_cancel(self._waiting)
        self._waiting = None
        for look in self.boxes:
            key = (self.kind, look)
            if key not in self._pictures:
                before = (*key, *self._size(), self._state)
                if first and before not in _made:       # the page itself is shown before that
                    self._waiting = self.win.after(FADE_MS if self._fresh else 5, self._draw_next)
                    self._fresh = False
                    return
                if before not in _made:
                    if any(old[-1] != self._state for old in _made) or len(_made) > 16:
                        _made.clear()
                    _made[before] = self._picture(look)
                    self._waiting = self.win.after(5, self._draw_next)
                self._pictures[key] = ImageTk.PhotoImage(_made[before], master=self.cv)
            self.cv.itemconfigure(f"pic_{look}", image=self._pictures[key])
            if self._waiting:
                return

    def _size(self) -> tuple[int, int]:
        k = tk.scale_of(self.cv)
        return tk.px((self.card_w - 16) * k), tk.px(PIC_H * k)

    def _picture(self, look: str) -> Image.Image:
        w, h = self.card_w - 16, PIC_H
        try:
            image = previews.draw(self.kind, look, self.mgr.data, self.t, w, h)
        except Exception as exc:                    # a picture must never stop someone adding a widget
            print(f"[add widget] {self.kind}/{look}: {exc}")
            image = Image.new("RGB", (w * 2, h * 2), self.t.btn_h)
        mask = Image.new("L", image.size)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, image.width - 1, image.height - 1), radius=20, fill=255)
        back = Image.new("RGB", image.size, self.t.btn)
        back.paste(image, (0, 0), mask)
        return back.resize(self._size(), Image.Resampling.LANCZOS)

    # ── Choosing ───────────────────────────────────────────

    def _at(self, x, y) -> str | None:
        return next((look for look, (bx, by) in self.boxes.items()
                     if bx <= x < bx + self.card_w and by <= y < by + CARD_H), None)

    def _point(self, look) -> None:
        """Mark a card and show its button."""
        over = look is not None
        self.cv.config(cursor="hand2" if over and look not in self.there else "")
        if look is None or look == self.chosen:
            return
        self.chosen, t, cv = look, self.t, self.cv
        cv.delete("mark")
        for key, (x, y) in self.boxes.items():
            if key != look and key not in self.there:
                continue
            right, bottom = x + self.card_w - 12, y + CARD_H - 12
            tags = ("page", "mark")
            if key == look:
                ring = rounded_rect(cv, x, y, x + self.card_w, y + CARD_H, 14, outline=t.accent, width=2)
                cv.addtag_withtag("page", ring)
                cv.addtag_withtag("mark", ring)
            if key in self.there:
                cv.create_text(right - 2, bottom - 15, text=ICON["check"], anchor="e", fill=t.ok,
                               font=(th.ICON_FONT, -15), tags=tags)
                continue
            label = "Switch" if self.now else "Add"
            pill = rounded_rect(cv, right - (72 if self.now else 60), bottom - 30, right, bottom, 8, fill=t.accent)
            cv.addtag_withtag("page", pill)
            cv.addtag_withtag("mark", pill)
            cv.create_text(right - (36 if self.now else 30), bottom - 15, text=label, fill=on_color(t.accent),
                           font=TYPE["strong"], tags=tags)

    def _step(self, step: int) -> None:
        looks = list(self.boxes)
        self._point(looks[max(0, min(len(looks) - 1, looks.index(self.chosen) + step))])

    def add(self, look: str) -> None:
        if look in self.there:
            return                                  # already on the desktop like this
        kind = self.kind
        self.close()
        self.mgr.add_widget(kind, look)

    def _destroyed(self, event) -> None:
        if event.widget is self.win:
            self.mgr._add_picker = None

    def close(self) -> None:
        if self._waiting:
            self.win.after_cancel(self._waiting)
            self._waiting = None
        motion.vanish(self.win)
