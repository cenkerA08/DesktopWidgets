"""
settings_screen.py — Settings: the few things that are about the whole app.
One page: a live picture of the desktop with the look next to it, the rest below.
Everything about one widget is in its own Edit widget panel (edit_widget.py);
a click on a widget in the picture opens it.
"""
from __future__ import annotations

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING

from PIL import Image, ImageColor, ImageDraw, ImageTk

import desktop_widgets.config as config
from desktop_widgets import theme as th
from desktop_widgets.services.screens import CORNERS
from desktop_widgets.theme import R_PANEL, TYPE
from desktop_widgets.ui import glass, motion, scaled as tk, snapshot
from desktop_widgets.ui.components import RoundedButton, ToggleSwitch, close_button, open_window
from desktop_widgets.ui.drawing import rounded_rect
from desktop_widgets.ui.edit_widget import segments
from desktop_widgets.version import VERSION

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

W, H, SIDE = 840, 724, 28
TOP = 76                        # upper edge of the picture
PIC_W, PIC_H = 480, 270
COL_X = SIDE + PIC_W + 28       # the choices next to it
COL_W = W - SIDE - COL_X
CARD_Y, ROW_H = TOP + PIC_H + 50, 46
LIVE_MS = 250                   # the picture of the desktop: the next widget is looked at again
HINT = "Click a widget to edit it, or a corner to have the buttons there"
MODES = [("auto", "Auto"), ("light", "Light"), ("dark", "Dark"), ("clear", "Clear")]
WIDGET_SIZES = [(0.85, "Small"), (1.0, "Normal"), (1.2, "Large")]
ICON_SIZES = [(36, "Small"), (48, "Medium"), (64, "Large")]


def widget_name(widget) -> str:
    """What to call a widget: the name it was given, or its kind."""
    from desktop_widgets.ui.add_widget_screen import KINDS
    given = widget._home_block().get("name") if widget.KIND in ("apps", "files") else ""
    look = getattr(widget, "LOOK", "") if widget.KIND == "steam" else ""
    return given or next((name for key, name, _d in KINDS[widget.KIND][3] if key == look), KINDS[widget.KIND][0])


def _marked(size, box, radius, k, fill, outline, line=1) -> Image.Image:
    """A see-through box over the picture, with smooth edges."""
    n = 3
    mark = Image.new("RGBA", (size[0] * n, size[1] * n), ImageColor.getrgb(outline)[:3] + (0,))
    ImageDraw.Draw(mark).rounded_rectangle([v * k * n for v in box], radius=radius * k * n, fill=fill, outline=outline,
                                           width=max(1, round(line * k * n)))
    return mark.reduce(n)


class SettingsScreen:
    def __init__(self, mgr: "Manager") -> None:
        self.mgr = mgr
        self.closed = False
        self.autostart = None           # None: still asking Windows
        self.note = ""
        self._hover = None              # pointed at: ("widget", it), ("bar", ) or ("corner", which)
        self._moving_bar = False        # the buttons are being dragged in the picture
        self.t = config.get_theme(mgr.data)
        self.win, self.cv = open_window(mgr, W, H, self.t)
        self.k = tk.scale_of(self.win)
        self.screen = self._screen()
        self.win.bind("<Escape>", lambda e: self.close())
        self.cv.bind("<ButtonPress-1>", self._grab, add="+")
        self.cv.bind("<B1-Motion>", self._drag, add="+")
        self._shot, self._seen, self._turn = None, {}, 0
        mgr.updates.look_if_old()       # first: what it changes is then drawn once
        self.build()
        self.win.focus_force()
        mgr.updates.watch(self._updates_changed)
        self._run(self._task_exists, self._show_autostart)
        self.win.after(LIVE_MS, self._live)

    def _screen(self) -> tuple:
        """The monitor this window is on, taskbar included."""
        from desktop_widgets.services.screens import area_for
        area = area_for(self.win, *self._centre())
        x, y = (area[0] + area[2]) / 2, (area[1] + area[3]) / 2
        return next((r for r in glass.monitors() if r[0] <= x < r[2] and r[1] <= y < r[3]), area)

    def _centre(self):
        x, y = motion._position(self.win)
        w, h = tk.size_of(self.win)
        return x + max(w, 2) // 2, y + max(h, 2) // 2

    # ── Page ───────────────────────────────────────────────

    def build(self) -> None:
        t, cv, mgr = self.t, self.cv, self.mgr
        for child in cv.winfo_children():
            child.destroy()
        cv.delete("all")
        rounded_rect(cv, 0, 0, W, H, th.R_WIN, fill=t.bg, outline=t.border, hard=True)
        cv.create_text(SIDE, 42, text="Settings", anchor="w", font=TYPE["display"], fill=t.txt)
        close_button(cv, W - 44, 12, t, self.close)

        # The desktop, in small
        left, top, right, bottom = self.screen
        f = min(PIC_W / (right - left), PIC_H / (bottom - top))
        self.pw, self.ph = round((right - left) * f), round((bottom - top) * f)
        self.px, self.py = SIDE + (PIC_W - self.pw) // 2, TOP + (PIC_H - self.ph) // 2
        self._picture = cv.create_image(self.px, self.py, anchor="nw", tags="picture")
        cv.tag_bind("picture", "<Motion>", self._over)
        cv.tag_bind("picture", "<Leave>", lambda e: self._over(None))
        cv.tag_bind("picture", "<ButtonPress-1>", self._press)
        cv.tag_bind("picture", "<B1-Motion>", self._over)
        cv.tag_bind("picture", "<ButtonRelease-1>", self._release)
        self._note = cv.create_text(SIDE, TOP + PIC_H + 22, anchor="w", font=TYPE["caption"], fill=t.txt2,
                                    text=self.note or HINT)
        if self._shot is None:
            self.refresh()
        else:                           # only a row changed
            self._show_picture()

        # The look, next to it
        data, y = mgr.data, TOP
        for title, options, value, choose in (
                ("Colours", MODES, data.get("mode", "auto"), self._set_mode),
                ("Widget size", WIDGET_SIZES, data.get("widget_size", 1.0), self._set_widget_size),
                ("Icon size", ICON_SIZES, data.get("icon_size", 48), self._set_icon_size)):
            cv.create_text(COL_X, y + 7, text=title, anchor="w", font=TYPE["strong"], fill=t.txt)
            cv.create_window(COL_X, y + 22, anchor="nw",
                             window=segments(cv, t, options, value, choose, COL_W))
            y += 74
        bottom, half = TOP + PIC_H, (COL_W - 8) // 2
        cv.create_window(COL_X, bottom, anchor="sw", window=RoundedButton(
            cv, "Add widget", lambda: self._leave(mgr.show_add_picker), t, accent=True, icon="add",
            width=half, height=36))
        cv.create_window(COL_X + half + 8, bottom, anchor="sw", window=RoundedButton(
            cv, "Auto arrange", lambda: self._leave(mgr.open_arranger), t, width=half, height=36))
        if data.get("arrange_undo"):
            cv.create_window(W - SIDE, bottom + 22, anchor="e", window=RoundedButton(
                cv, "Undo last arrange", self._undo_arrange, t, font=TYPE["label"], padx=10, height=26))

        # Everything else
        card = t.btn
        rows = (("Ready-made desktop", "Choose your widgets again and get them in a neat layout", self._ready_made_button),
                ("Quick launcher", self._launcher_text(), self._launcher_picker),
                ("Start with Windows", self._autostart_text(), self._autostart_switch),
                ("Updates", self._updates_text(), self._updates_buttons),
                ("Your data", "Widgets and settings are saved on this PC", self._data_button),
                ("Feedback", "Tell us about a problem or an idea", self._feedback_button))
        rounded_rect(cv, SIDE, CARD_Y, W - SIDE, CARD_Y + len(rows) * ROW_H, R_PANEL, fill=card, outline=t.border)
        for i, (title, detail, control) in enumerate(rows):
            y = CARD_Y + i * ROW_H
            if i:
                cv.create_line(SIDE + 1, y, W - SIDE - 1, y, fill=t.border)
            cv.create_text(SIDE + 18, y + 15, text=title, anchor="w", font=TYPE["body"], fill=t.txt)
            line = cv.create_text(SIDE + 18, y + 32, text=detail, anchor="w", font=TYPE["caption"], fill=t.txt2)
            if control == self._autostart_switch:
                self._autostart_line = line
            holder = tk.Frame(cv, bg=card)
            made = control(holder)
            if made is not None:
                made.pack()
                cv.create_window(W - SIDE - 16, y + ROW_H // 2, window=holder, anchor="e")
        cv.create_text(SIDE, H - 26, anchor="w", font=TYPE["caption"], fill=t.txt2,
                       text=f"DesktopWidget {VERSION}")
        news = cv.create_text(W - SIDE, H - 26, anchor="e", font=TYPE["caption"], fill=t.accent, text="What’s new")
        cv.tag_bind(news, "<ButtonRelease-1>", lambda e: self._leave(mgr.open_tour))
        cv.tag_bind(news, "<Enter>", lambda e: (cv.itemconfigure(news, fill=t.txt), cv.config(cursor="hand2")))
        cv.tag_bind(news, "<Leave>", lambda e: (cv.itemconfigure(news, fill=t.accent), cv.config(cursor="")))

    def _grab(self, e) -> None:
        x, y = motion._position(self.win)
        self._from = (e.x_root - x, e.y_root - y) if e.y < TOP - 8 and e.x < W - 50 else None

    def _drag(self, e) -> None:
        if getattr(self, "_from", None):
            self.win.geometry(f"+{e.x_root - self._from[0]}+{e.y_root - self._from[1]}")

    # ── Live picture ───────────────────────────────────────

    def refresh(self, again=(), only=None) -> None:
        """Take the picture again; and once more after `again` milliseconds,
        while widgets are still sliding to their place."""
        if self.closed:
            return
        for ms in again:
            self.win.after(ms, self.refresh)
        size = tk.px(self.pw * self.k), tk.px(self.ph * self.k)
        self._shot = snapshot.desktop(self.mgr, self.screen, *size, self.t, self._seen, only)
        self._show_picture()

    def _live(self) -> None:
        """One widget at a time: all at once is long enough to feel."""
        if not self.closed:
            widgets = self.mgr.all_widgets()
            if widgets:
                self._turn = (self._turn + 1) % len(widgets)
                self.refresh(only=widgets[self._turn].win)
            self.win.after(LIVE_MS, self._live)

    def _corner_box(self, corner) -> tuple:
        """Where the buttons would be in the picture, in picture units."""
        return self._small(self.mgr.tray_bar.rect_in(corner))

    def _show_picture(self) -> None:
        image, k = self._shot.convert("RGBA"), self.k
        what, which = self._hover or ("", None)
        if what == "corner" and which != self.mgr.data.get("tray_corner", "bottom_right"):
            image.alpha_composite(_marked(image.size, self._corner_box(which), 6, k, self.t.accent + "88", "#ffffff"))
        elif what == "widget" and which in self.mgr.all_widgets():
            self._mark_widget(image, which)
        big = Image.new("L", (image.width * 3, image.height * 3))
        ImageDraw.Draw(big).rounded_rectangle((0, 0, big.width - 1, big.height - 1), radius=R_PANEL * k * 3, fill=255)
        out = Image.new("RGB", image.size, self.t.bg)
        out.paste(image.convert("RGB"), (0, 0), big.reduce(3))
        self._photo = ImageTk.PhotoImage(out, master=self.cv)
        self.cv.itemconfigure(self._picture, image=self._photo)

    def _small(self, rect) -> tuple:
        """(x1, y1, x2, y2) in the picture of a (x, y, w, h) on the screen."""
        f = self.pw / (self.screen[2] - self.screen[0])
        x, y = (rect[0] - self.screen[0]) * f, (rect[1] - self.screen[1]) * f
        return x, y, x + rect[2] * f, y + rect[3] * f

    def _mark_widget(self, image, widget) -> None:
        """A line around it, and its name above or below it."""
        from desktop_widgets.widgets.dock_widget import name_bubble
        k, box = self.k, self._small(widget.rect())
        f = self.pw / (self.screen[2] - self.screen[0])
        image.alpha_composite(_marked(image.size, [v + d for v, d in zip(box, (-1, -1, 1, 1))],
                                      glass.RADIUS * widget.k * f + 1, k, self.t.accent + "2e", self.t.accent, 2))
        name = name_bubble(widget_name(widget), self.t, k)
        x = max(0, min(image.width - name.width, round((box[0] + box[2]) / 2 * k - name.width / 2)))
        y = round(box[1] * k) - name.height + round(4 * k)
        if y < 0:
            y = min(image.height - name.height, round(box[3] * k - 4 * k))
        image.alpha_composite(name, (x, y))

    def _corner_at(self, x, y):
        if self.pw / 3 < x < self.pw * 2 / 3 or self.ph / 3 < y < self.ph * 2 / 3:
            return None
        return self._quarter(x, y)

    def _quarter(self, x, y) -> str:
        return ("top" if y < self.ph / 2 else "bottom") + ("_left" if x < self.pw / 2 else "_right")

    def _at(self, e) -> tuple | None:
        """What is pointed at. The buttons and widgets come before the corner they are in."""
        x, y = e.x - self.px, e.y - self.py
        if self._moving_bar:
            return "corner", self._quarter(x, y)
        def on(rect, room=0):
            x1, y1, x2, y2 = self._small(rect)
            return x1 - room <= x <= x2 + room and y1 - room <= y <= y2 + room
        if self.mgr.tray_bar and on(self.mgr.tray_bar.rect(), 3):
            return "bar", None
        widget = next((w for w in self.mgr.all_widgets() if on(w.rect())), None)
        if widget is not None:
            return "widget", widget
        corner = self._corner_at(x, y)
        return ("corner", corner) if corner else None

    def _over(self, e) -> None:
        spot = self._at(e) if e is not None else None
        if spot != self._hover:
            self._hover = spot
            self.cv.configure(cursor="" if spot is None else "fleur" if self._moving_bar or spot[0] == "bar" else "hand2")
            self._show_picture()

    def _press(self, e) -> None:
        spot = self._at(e)
        self._moving_bar = spot is not None and spot[0] == "bar"

    def _release(self, e) -> None:
        what, which = self._at(e) or ("", None)
        self._moving_bar = False
        if what == "widget":
            self._leave(lambda: self.mgr.edit_widget(which, front=True))
        elif what == "corner" and which in CORNERS:
            self.mgr.data["tray_corner"] = which
            config.save(self.mgr.data)
            self.mgr.tray_bar.reposition()
            self._hover = None
            self.refresh((80, 300))

    # ── Look ───────────────────────────────────────────────

    def _changed(self, note="") -> None:
        self.note, self._shot = note, None
        self.t = config.get_theme(self.mgr.data)
        self.build()
        self.refresh((60, 300, 700))

    def _set_mode(self, mode: str) -> None:
        self.mgr.data["mode"] = mode
        config.save(self.mgr.data)
        self.mgr.apply_theme()
        self._changed()

    def _set_widget_size(self, size: float) -> None:
        fits = self.mgr.set_widget_size(size)
        self._changed("" if fits else "There is not enough room on your desktop for larger widgets")

    def _set_icon_size(self, size: int) -> None:
        self.mgr.data["icon_size"] = size
        th.apply_sizes(self.mgr.data)
        config.save(self.mgr.data)
        for widget in self.mgr.all_widgets():
            if widget.KIND in ("apps", "files"):
                self.mgr._reshape(widget)
        self._changed()

    def _undo_arrange(self) -> None:
        self.mgr.undo_auto_arrange()
        self._changed()

    # ── The rest ───────────────────────────────────────────

    def _launcher_text(self) -> str:
        current = self.mgr.data.get("launcher_hotkey", "Ctrl+Alt+Space")
        hotkey = getattr(self.mgr, "hotkey", None)
        if current == "Off":
            return "Turned off. Pick a shortcut to find and open anything from anywhere"
        if hotkey is not None and not hotkey.ok:
            return f"{current} is in use by another app. Pick a different shortcut"
        return f"Press {current} anywhere to find and open anything"

    def _launcher_picker(self, parent):
        from desktop_widgets.services.hotkey import SHORTCUTS
        current = self.mgr.data.get("launcher_hotkey", "Ctrl+Alt+Space")
        def choose(label):
            self.mgr.set_launcher_hotkey(label)
            self.build()
        def pop():
            self.mgr.popup([(label, "check" if label == current else None, lambda l=label: choose(l))
                            for label in [*SHORTCUTS, "Off"]])
        return RoundedButton(parent, current, pop, self._card_theme(), icon="chevron_down", height=32, padx=12)

    def _ready_made_button(self, parent):
        t = self._card_theme()
        RoundedButton(parent, "Choose", lambda: self._leave(self.mgr.open_ready_made), t, height=32,
                      padx=12).pack(side="right")
        if self.mgr.data.get("desktop_before"):
            RoundedButton(parent, "Put the old one back", lambda: self._leave(self.mgr.desktop_back), t, height=32,
                          padx=12).pack(side="right", padx=(0, 8))
        self.cv.create_window(W - SIDE - 16, CARD_Y + ROW_H // 2, window=parent, anchor="e")

    def _updates_text(self) -> str:
        up = self.mgr.updates
        return {"looking": "Looking for a new version…", "current": "You have the newest version",
                "ready": f"Version {up.version} is ready", "failed": f"Version {up.version} is ready",
                "offline": "Could not look for a new version. Is this PC online?",
                "installing": f"Updating to {up.version}…",
                "source": "This copy runs from source, so it does not update itself"}.get(up.state, "")

    def _updates_buttons(self, parent):
        up, t = self.mgr.updates, self._card_theme()
        self._updates_shown = up.state
        if up.state in ("ready", "failed"):
            RoundedButton(parent, "Update", lambda: self._leave(up.install), t, accent=True, height=32,
                          padx=16).pack(side="right")
        elif up.state in ("current", "offline"):
            RoundedButton(parent, "Look again", up.look, t, height=32, padx=12).pack(side="right")
        if up.state not in ("source", "installing"):
            names = {True: "Tell me at startup", False: "Only show it here"}
            def choose(on):
                up.set_tell(on)
                self.build()
            RoundedButton(parent, names[up.tell], lambda: self.mgr.popup(
                [(name, "check" if on == up.tell else None, lambda on=on: choose(on)) for on, name in names.items()]),
                t, icon="chevron_down", height=32, padx=12).pack(side="right", padx=(0, 8))
        self.cv.create_window(W - SIDE - 16, CARD_Y + 3 * ROW_H + ROW_H // 2, window=parent, anchor="e")

    def _updates_changed(self) -> None:
        if not self.closed and self.mgr.updates.state != self._updates_shown:
            self.build()

    def _data_button(self, parent):
        return RoundedButton(parent, "Open folder", lambda: os.startfile(config.DATA_DIR), self._card_theme(),
                             height=32, padx=12)

    def _feedback_button(self, parent):
        return RoundedButton(parent, "Send feedback", lambda: self._leave(self.mgr.open_feedback), self._card_theme(),
                             height=32, padx=12)

    def _card_theme(self):
        """Buttons on the card are one step away from it."""
        t = self.t.copy()
        step = "#000000" if th.is_light(t) else "#ffffff"
        t.bg, t.btn, t.btn_h = self.t.btn, th.mix(self.t.btn, step, 0.05), th.mix(self.t.btn, step, 0.1)
        return t

    def _autostart_text(self) -> str:
        return "Checking…" if self.autostart is None else "Your widgets are there when you sign in"

    def _autostart_switch(self, parent):
        if self.autostart is not None:
            return ToggleSwitch(parent, self._card_theme(), self.autostart, lambda on: self._toggle_autostart())

    @staticmethod
    def _task_exists() -> bool:
        from desktop_widgets.utils import task_exists
        return task_exists()

    def _show_autostart(self, on) -> None:
        self.autostart = bool(on)
        self.build()

    def _toggle_autostart(self) -> None:
        from desktop_widgets.utils import create_task, remove_task
        was = self.autostart
        main = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "main.py"))
        exe = sys.executable if getattr(sys, "frozen", False) else f'"{sys.executable}" "{main}"'
        def complete(ok):
            self._show_autostart(was if not ok else not was)
            if not ok:
                self.cv.itemconfigure(self._autostart_line, text="Windows could not change this. Try again")
        self.cv.itemconfigure(self._autostart_line, text="One moment…")
        self._run(remove_task if was else lambda: create_task(exe), complete)

    def _run(self, job, complete) -> None:
        """Do something slow in the background, then complete(result) here."""
        pool = ThreadPoolExecutor(max_workers=1)
        future = pool.submit(job)
        pool.shutdown(wait=False)
        def poll():
            if self.closed:
                return
            if not future.done():
                self.win.after(100, poll)
                return
            try:
                result = future.result()
            except Exception as exc:
                print(f"[settings] {exc}")
                result = False
            complete(result)
        self.win.after(100, poll)

    # ── Closing ────────────────────────────────────────────

    def _leave(self, then) -> None:
        self.close()
        then()

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            self.mgr.updates.unwatch(self._updates_changed)
            motion.vanish(self.win)
            self.mgr.settings_screen = None
