"""
welcome_screen.py — The first start.

WelcomeScreen offers a ready-made desktop: a picture of someone's own screen
with widgets full of their own programs and games, and a switch for each. After
that, Practice is a small card with three things to try on the real widgets.
Someone who has widgets already can open it too: then the switches are for
their own widgets and what they don't have yet, and Verdict asks afterwards
whether to keep it or to put everything back.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw, ImageTk

from desktop_widgets import config
from desktop_widgets import theme as th
from desktop_widgets.services import catalog, first_start
from desktop_widgets.services.screens import area_for, area_scale, widget_scale
from desktop_widgets.theme import ICON, R_PANEL, R_WIN, TYPE, on_color
from desktop_widgets.ui import glass, motion, previews
from desktop_widgets.ui import scaled as tk
from desktop_widgets.ui.components import RoundedButton, ToggleSwitch, open_window, thin_scrollbar
from desktop_widgets.ui.drawing import rounded_rect

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

SIDE, TOP = 28, 108
PIC_H, ROW_W, ROW_H = 343, 312, 49
MOST_ROWS = 9                   # more than this: the list scrolls
PARTS = (("today", "Today", "The time, the date and the weather"),
         ("dock", "Dock", "Your programs, one click away"),
         ("games", "Games", ""),
         ("steam", "Steam", "Go on where you left off"),
         ("media", "Music", "What is playing now"),
         ("system", "This PC", "Processor, memory and graphics"),
         ("notes", "Notes", "For what you should not forget"))
OFF_AT_FIRST = {"notes"}


def _look():
    """What this PC has, on a worker thread."""
    from desktop_widgets.ui.app_picker import find_all
    entries = find_all()
    try:
        from desktop_widgets.services import steam
        has_steam = bool(steam.games())
    except Exception:
        has_steam = False
    return entries, has_steam, first_start.left_side_free()


class WelcomeScreen:
    def __init__(self, mgr: "Manager", on_done) -> None:
        self.mgr, self.on_done, self.closed = mgr, on_done, False
        root, self.t = mgr.root, config.get_theme(mgr.data)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        self.area = area = area_for(root, 0, 0, sw, sh)
        self.k_widgets = widget_scale(area, mgr.data)
        self.screen = next((r for r in glass.monitors() if r[0] <= area[0] and r[1] <= area[1]
                            and r[2] >= area[2] and r[3] >= area[3]), (0, 0, sw, sh))

        self.own = self._own_widgets()
        self.fresh = not mgr.all_widgets()                  # nothing there yet: the very first start
        self.on = {key: key not in OFF_AT_FIRST or key in self.own for key in self._names()}
        self.dock, self.games, self.left_free, self.ready = [], [], True, False
        k = area_scale(area)
        self.rows = min(MOST_ROWS, max(7, len(self.on)), max(5, int(((area[3] - area[1]) / k - 230) // ROW_H)))
        self.pic_h = max(PIC_H, self.rows * ROW_H)
        self.pic_w = min(self.pic_h * 16 // 9, int((area[2] - area[0]) / k) - ROW_W - 3 * SIDE - 40)
        self.W, self.H = W, H = SIDE + self.pic_w + 28 + ROW_W + SIDE, TOP + self.pic_h + 24 + 38 + SIDE
        self.row_x = SIDE + self.pic_w + 28

        self.bg = tk.Toplevel(root)                         # everything else steps back
        self.bg.overrideredirect(True)
        self.bg.attributes("-alpha", 0.0)
        self.bg.configure(bg="#000000")
        self.bg.geometry(f"{sw}x{sh}+0+0")
        self._fade(0.0)
        self.win, self.cv = open_window(mgr, W, H, self.t, (area[0] + area[2] - tk.px(W * k)) // 2,
                                        (area[1] + area[3] - tk.px(H * k)) // 2)
        self.k = tk.scale_of(self.win)
        self.win.bind("<Escape>", lambda e: self.finish(False))
        self.win.bind("<Return>", lambda e: self.finish(True))

        self._cut: dict = {}                                # pictures of single widgets, by spot
        self._job = None
        self._wall()
        self._build()
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="first-start")
        self._found = pool.submit(_look)
        pool.shutdown(wait=False)
        self.win.after(60, self._poll)
        self.win.focus_force()
        self.win.grab_set()

    # ── What is there already ──────────────────────────────

    def _own_widgets(self) -> dict:
        """{part: widget} on this screen. Those on other screens stay out of it."""
        mgr, found = self.mgr, {}
        for widget in mgr.all_widgets():
            if area_for(mgr.root, *widget.rect()) == self.area:
                kind = widget.KIND
                part = "dock" if widget is mgr.dock else kind if kind in dict.fromkeys(p[0] for p in PARTS) and getattr(widget, "KEY", kind) == kind else \
                    mgr._key(widget)
                found[part] = widget
        return found

    def _names(self) -> list[str]:
        """Every row: what there is to choose from, then their own other widgets."""
        elsewhere = {"dock" if w is self.mgr.dock else w.KIND for w in self.mgr.all_widgets()} - set(self.own)
        parts = [p[0] for p in PARTS if p[0] not in elsewhere]
        return parts + [key for key in self.own if key not in parts]

    def _describe(self, key: str) -> tuple[str, str]:
        """Name and line below it of a row."""
        widget, known = self.own.get(key), {p[0]: p[1:] for p in PARTS}
        if key in known:
            name, detail = known[key]
            if key == "games":
                detail = f"The {len(self.games)} you played last" if self.count > len(self.games) else \
                    "Your games, one click away"
            if key == "dock" and widget:
                detail = self._count(len(widget.group["apps"]), "app")
            return name, detail if widget or self.fresh else "New: " + detail[0].lower() + detail[1:]
        blk = widget._home_block()
        if widget.KIND == "steam":
            return {"achievements": ("Achievements", "From your Steam games"),
                    "playtime": ("Playtime", "Your hours in Steam")}[widget.LOOK]
        if widget.KIND == "files":
            return blk["name"], "A folder" if blk.get("folder") else self._count(len(blk.get("files", [])), "file")
        groups = widget._groups() if "groups" in blk else [blk]
        if len(groups) > 1:
            return blk.get("name") or "Tabs", ", ".join(g["name"] for g in groups)
        return groups[0]["name"], self._count(len(groups[0]["apps"]), "app")

    @staticmethod
    def _count(n: int, what: str) -> str:
        return f"{n} {what}{'' if n == 1 else 's'}"

    def _fade(self, now: float) -> None:
        if not self.closed:
            now = min(0.55, now + 0.05)
            self.bg.attributes("-alpha", now)
            if now < 0.55:
                self.bg.after(14, self._fade, now)

    def _poll(self) -> None:
        if self.closed:
            return
        if not self._found.done():
            self.win.after(60, self._poll)
            return
        try:
            entries, has_steam, self.left_free = self._found.result()
        except Exception as exc:                            # an empty dock is still a start
            print(f"[welcome] {exc}")
            entries, has_steam = [], False
        self.dock = [catalog.saved(e) for e in first_start.dock_apps(entries)]
        self.games = [catalog.saved(e) for e in first_start.games(entries)]
        self.count = sum(e["kind"] == "game" for e in entries)
        missing = {"steam": not has_steam, "dock": not self.dock,
                   "games": not self.games or first_start.has_games(self.mgr.data.get("groups", []), self.games)}
        for key, gone in missing.items():
            if gone and key not in self.own:
                self.on.pop(key, None)
        self.ready = True
        self._build()
        self._paint()

    # ── The window ─────────────────────────────────────────

    def _build(self) -> None:
        t, cv, W, H = self.t, self.cv, self.W, self.H
        for child in cv.winfo_children():
            child.destroy()
        cv.delete("all")
        rounded_rect(cv, 0, 0, W, H, R_WIN, fill=t.bg, outline=t.border, hard=True)
        if not self.fresh:
            title, text = "A fresh desktop", "Your own widgets in a neat layout, and what you don’t have yet. " \
                                             "Turn on what you want." if self.ready else "Looking at this PC…"
        else:
            title, text = ("Your desktop is ready", "Made with the programs and games on this PC. Turn off what you don’t "
                       "want.") if self.ready else ("Welcome to DesktopWidget", "Looking at the programs and games on this PC…")
        cv.create_text(SIDE, 45, text=title, anchor="w", font=TYPE["display"], fill=t.txt)
        cv.create_text(SIDE, 77, text=text, anchor="w", font=TYPE["body"], fill=t.txt2)
        self._picture = cv.create_image(SIDE + self.pic_w / 2, TOP + self.pic_h / 2)
        self._show()
        if self.ready:
            self._list()
            cv.create_window(W - SIDE, H - SIDE, anchor="se", window=RoundedButton(
                cv, "Put it on my desktop", lambda: self.finish(True), t, accent=True, height=38, padx=22))
        cv.create_window(SIDE, H - SIDE, anchor="sw", window=RoundedButton(
            cv, "Start empty" if self.fresh else "Keep it as it is", lambda: self.finish(False), t, height=38, padx=22))
        self._hint = cv.create_text(self.row_x - 28, H - SIDE - 19, anchor="e", font=TYPE["caption"], fill=t.txt2)
        self._say(False)

    def _list(self) -> None:
        """A switch for every widget; a long list scrolls."""
        t, keys = self.t, list(self.on)
        high, full = self.rows * ROW_H, len(keys) * ROW_H
        view = tk.Canvas(self.cv, width=ROW_W, height=high, bg=t.bg, highlightthickness=0)
        self.cv.create_window(self.row_x, TOP, window=view, anchor="nw")
        more = full > high
        right = ROW_W - (14 if more else 0)
        for i, key in enumerate(keys):
            y, (name, detail) = i * ROW_H, self._describe(key)
            if i:
                view.create_line(0, y, right, y, fill=t.border)
            view.create_text(0, y + 15, text=self._fit(name, TYPE["strong"], right - 90), anchor="w", font=TYPE["strong"],
                             fill=t.txt)
            view.create_text(0, y + 33, text=self._fit(detail, TYPE["caption"], right - 90), anchor="w",
                             font=TYPE["caption"], fill=t.txt2)
            holder = tk.Frame(view, bg=t.bg)
            ToggleSwitch(holder, t, self.on[key], lambda on, k=key: self._switch(k, on)).pack()
            view.create_window(right, y + 24, window=holder, anchor="e")
        if more:
            view.configure(scrollregion=(0, 0, ROW_W, full))
            bar, update = thin_scrollbar(self.cv, view, t, t.bg)
            self.cv.create_window(self.row_x + ROW_W, TOP, window=bar, anchor="ne", height=high)

            def wheel(e):
                view.yview_moveto(view.yview()[0] - e.delta / 120 * ROW_H / full)
                update()
            self.win.bind("<MouseWheel>", wheel)
            self.win.after(50, update)

    def _fit(self, text: str, font, room: float) -> str:
        """Cut off with … what is wider than there is room for."""
        measure = tk.Font(self.win, font).measure
        if measure(text) <= room:
            return text
        while text and measure(text + "…") > room:
            text = text[:-1]
        return text.rstrip() + "…"

    def _say(self, crowded: bool) -> None:
        text = "This is more than fits. Turn something off." if crowded else \
            "You can change everything later" if self.fresh else "You can always go back"
        self.cv.itemconfigure(self._hint, text=text, fill=self.t.warn if crowded else self.t.txt2)

    def _switch(self, key: str, on: bool) -> None:
        self.on[key] = on
        self._paint()

    # ── The picture ────────────────────────────────────────

    def _wall(self) -> None:
        """Their own screen, as large as fits."""
        left, top, right, bottom = self.screen
        f = min(self.pic_w / (right - left), self.pic_h / (bottom - top)) * self.k
        self.f = f * self.k_widgets                         # design units of widgets -> pixels here
        self.wall = glass.wallpaper(self.screen, (tk.px((right - left) * f), tk.px((bottom - top) * f)), self.t)
        self.wide = glass.wallpaper(self.screen, (round((right - left) / self.k_widgets),
                                                  round((bottom - top) / self.k_widgets)), self.t)
        self.shown = self.wall.copy()

    def _sizes(self) -> dict:
        from desktop_widgets.widgets import media_widget, steam_widget as sw
        from desktop_widgets.widgets.base_widget import BaseWidget
        rows = -(-len(self.games) // BaseWidget.grid_cols_at(360))
        size = {"today": (360, 124), "dock": (len(self.dock) * 58 + 24, 74), "games": (360, 54 + rows * 76),
                "steam": (360, sw.HERO_H + 2 * sw.SIDE + sw.LIB_H + sw.GAP + 2),
                "media": (360, media_widget.geometry("player").height), "system": (360, 124), "notes": (174, 210)}
        size.update({part: (widget.W, widget.H) for part, widget in self.own.items()})
        return {part: size[part] for part in self._order() if self.on[part]}

    def _order(self) -> list[str]:
        """The order in which widgets get their place: their own apps after the games."""
        first = [p for p in ("dock", "today", "games") if p in self.on]
        extra = [p for p in self.on if p not in dict.fromkeys(q[0] for q in PARTS)]
        return first + extra + [p for p in self.on if p not in first and p not in extra]

    def _paint(self) -> None:
        """The widgets that are on, where they will be. New ones are drawn one
        at a time, so the window never stands still."""
        if self._job:
            self.win.after_cancel(self._job)
            self._job = None
        left, top = self.screen[:2]
        area, k = self.area, self.k_widgets
        sizes, solid = self._sizes(), self.mgr.standing(area)
        dock = self.own.get("dock")
        if dock:                                            # stays where it is, or makes room when it goes
            x, y, w, h = dock.rect()
            at = (x - area[0]) / k, (y - area[1]) / k
            solid = [b for b in solid if "dock" in sizes or abs(b[0] - at[0]) + abs(b[1] - at[1]) > 2]
        room = {p: v for p, v in sizes.items() if not (dock and p == "dock")}
        spots = first_start.layout(room, (area[2] - area[0]) / k, (area[3] - area[1]) / k, self.left_free, solid)
        self._say(first_start.crowded(room, spots))
        if dock and "dock" in sizes:
            spots["dock"] = at
        self.shown = self.wall.copy()
        for part, (x, y) in spots.items():
            x, y = round(x + (area[0] - left) / k), round(y + (area[1] - top) / k)
            if (part, x, y) not in self._cut:
                self._show()
                self._cut[part, x, y] = self._draw_part(part, x, y)
                self._job = self.win.after(15, self._paint)
                return
            image, px, py = self._cut[part, x, y]
            self.shown.paste(image, (px, py))
        self._show()

    def _draw_part(self, part: str, x: int, y: int):
        """(picture, left, top): one widget with the wallpaper around it."""
        w, h = self._sizes()[part]
        edge, f = first_start.GAP // 2, self.f          # up to half way to a neighbour
        left, top = max(0, x - edge), max(0, y - edge)
        right, bottom = min(self.wide.width, x + w + edge), min(self.wide.height, y + h + edge)
        s = _Spot(right - left, bottom - top, self.t, self.wide.crop((left, top, right, bottom)))
        s.at = x - left, y - top
        try:
            if part in self.own:
                self._draw_own(s, part, w, h)
            elif part == "dock":
                s.panel(w, h)
                for i, app in enumerate(self.dock):
                    s.app(app, s.at[0] + 12 + 58 * (i + 0.5), s.at[1] + 37, 46)
            elif part == "games":
                s.panel(w, h)
                s.text(s.at[0] + 16, s.at[1] + 23, "Games", 13, semi=True)
                s.icons(s.at[0], s.at[1] + 44, w, self.games, 5)
            else:
                look = {"today": "clock", "steam": "games", "media": "player", "system": "rings", "notes": "small"}[part]
                previews._PAINTERS[part, look][0](s, self.mgr.data)
        except Exception as exc:                            # a picture must never stop the first start
            print(f"[welcome] {part}: {exc}")
        px, py = round(left * f), round(top * f)
        return s.im.convert("RGB").resize((max(1, round(right * f) - px), max(1, round(bottom * f) - py)),
                                          Image.Resampling.LANCZOS), px, py

    def _draw_own(self, s, part: str, w: int, h: int) -> None:
        """One of their own widgets, with what is in it."""
        from desktop_widgets.ui.add_widget_screen import current_look
        widget, data = self.own[part], self.mgr.data
        blk, s.size = widget._home_block(), (w, h)
        if part == "notes":
            wide = int((w - 32) / 6.6)
            lines = [line[:wide] for line in data["notes"].get("text", "").split("\n")[:max(1, (h - 50) // 21)]]
            previews._note(w, h, lines)(s, data)
        elif widget.KIND == "steam":
            previews._PAINTERS["steam", widget.LOOK][0](s, data)
        elif widget.KIND == "files":
            previews._PAINTERS["files", "folder" if blk.get("folder") else "shortcuts"][0](s, data)
        elif widget.KIND == "apps":
            groups = widget._groups() if "groups" in blk else [blk]
            group = next((g for g in groups if g["id"] == blk.get("active")), groups[0])
            look = blk.get("look", "tabs") if "groups" in blk else group.get("layout", "icons")
            apps = [group["apps"][i] for i in widget._bento_order(group)] if look == "tiles" else group["apps"]
            previews.fill(s, *s.at, w, h, look, group, apps, [g["name"] for g in groups],
                          groups if look == "piles" else None)
        else:
            previews._PAINTERS[part, current_look(self.mgr, part)][0](s, data)

    def _show(self) -> None:
        image = self.shown
        big = Image.new("L", (image.width * 3, image.height * 3))
        ImageDraw.Draw(big).rounded_rectangle((0, 0, big.width - 1, big.height - 1), radius=R_PANEL * self.k * 3, fill=255)
        out = Image.new("RGB", image.size, self.t.bg)
        out.paste(image, (0, 0), big.reduce(3))
        self._photo = ImageTk.PhotoImage(out, master=self.cv)
        self.cv.itemconfigure(self._picture, image=self._photo)

    # ── Done ───────────────────────────────────────────────

    def finish(self, use: bool) -> None:
        if self.closed or (use and not self.ready):
            return
        self.closed = True
        try:
            self.win.grab_release()
        except tk.TclError:
            pass
        motion.vanish(self.bg)
        motion.vanish(self.win)
        parts = [key for key in self._order() if use and self.on[key]]
        if self.fresh:
            if parts:
                self.mgr.furnish(parts, self.dock, self.games, self.left_free)
            self.mgr.practice = Practice(self.mgr, ("drag", "menu", "add") if parts else ("add", "drag", "menu"))
        elif use:
            self.mgr.furnish(parts, self.dock, self.games, self.left_free, self.own)
            Verdict(self.mgr)
        self.on_done()


class _Spot(previews.Stage):
    """A piece of the screen; painters put their widget at `at`."""
    at, size = (0, 0), None

    def panel(self, w, h, dx=0):
        self.glass(*self.at, *(self.size or (w, h)), 20)
        return self.at


# ── Try it ─────────────────────────────────────────────────

STEP_W, STEP_PIC, STEP_H = 206, 106, 150
STEPS = {"drag": ("Drag a widget", "move"), "menu": ("Right-click a widget", "menu:apps"), "add": ("Press + for more", "bar:add")}


class Practice:
    """Three things to do on the real widgets; each gets a tick when it is done."""

    def __init__(self, mgr: "Manager", order) -> None:
        self.mgr, self.order, self.done, self.closed = mgr, order, set(), False
        self.t = config.get_theme(mgr.data)
        root = mgr.root
        area = area_for(root, 0, 0, root.winfo_screenwidth(), root.winfo_screenheight())
        from desktop_widgets.services.screens import area_scale
        k = area_scale(area)
        self.w, self.h = 3 * STEP_W + 2 * 12 + 48, 84 + STEP_H + 24
        self.win, self.cv = open_window(mgr, self.w, self.h, self.t, (area[0] + area[2] - tk.px(self.w * k)) // 2,
                                        (area[1] + area[3] - tk.px(self.h * k)) // 2)
        self.k = tk.scale_of(self.win)
        self.win.bind("<Escape>", lambda e: self.close())
        self.cv.bind("<ButtonPress-1>", self._grab)
        self.cv.bind("<B1-Motion>", self._move)
        self._photos = {key: self._photo(STEPS[key][1]) for key in order}
        self.draw()

    def _photo(self, picture: str):
        from desktop_widgets.ui import tour
        size = tk.px((STEP_W - 2) * self.k), tk.px(STEP_PIC * self.k)
        zoom = STEP_PIC / 126                               # these pictures are made for the tour
        try:
            image = tour.paint(picture, self.mgr.data, self.t, STEP_W - 2, STEP_PIC, zoom)
        except Exception as exc:
            print(f"[welcome] {picture}: {exc}")
            image = Image.new("RGB", size, self.t.btn_h)
        image = image.resize(size, Image.Resampling.LANCZOS)
        mask = Image.new("L", (size[0] * 3, size[1] * 3))
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, mask.height + 60 * self.k),
                                               radius=12 * self.k * 3, fill=255)
        image.putalpha(mask.reduce(3))
        return ImageTk.PhotoImage(image, master=self.cv)

    def draw(self) -> None:
        t, cv, ready = self.t, self.cv, len(self.done) == len(self.order)
        for child in cv.winfo_children():
            child.destroy()
        cv.delete("all")
        rounded_rect(cv, 0, 0, self.w, self.h, R_WIN, fill=t.bg, outline=t.border, hard=True)
        cv.create_text(24, 32, text="That’s all you need" if ready else "Try it", anchor="w", font=TYPE["title"], fill=t.txt)
        cv.create_text(24, 57, text="Have fun with your new desktop." if ready else "Do these three on your own desktop.",
                       anchor="w", font=TYPE["body"], fill=t.txt2)
        cv.create_window(self.w - 24, 43, anchor="e", window=RoundedButton(
            cv, "Done" if ready else "Skip", self.close, t, accent=ready, height=34, padx=20))
        for i, key in enumerate(self.order):
            x, y, done = 24 + i * (STEP_W + 12), 84, key in self.done
            rounded_rect(cv, x, y, x + STEP_W, y + STEP_H, 13, fill=t.btn, outline=t.accent if done else t.border)
            cv.create_image(x + 1, y + 1, image=self._photos[key], anchor="nw")
            cy = y + STEP_PIC + (STEP_H - STEP_PIC) / 2
            rounded_rect(cv, x + 12, cy - 11, x + 34, cy + 11, 11, fill=t.accent if done else t.btn_h)
            cv.create_text(x + 23, cy, text=ICON["check"] if done else str(i + 1), fill=on_color(t.accent) if done else t.txt,
                           font=(th.ICON_FONT, -11) if done else TYPE["strong"])
            cv.create_text(x + 43, cy, text=STEPS[key][0], anchor="w", font=TYPE["strong"], fill=t.txt2 if done else t.txt)

    def did(self, what: str) -> None:
        if self.closed or what in self.done or what not in self.order:
            return
        self.done.add(what)
        self.draw()
        if len(self.done) == len(self.order):
            self.win.after(6000, self.close)

    def _grab(self, e) -> None:
        x, y = motion._position(self.win)
        self._from = e.x_root - x, e.y_root - y

    def _move(self, e) -> None:
        self.win.geometry(f"+{e.x_root - self._from[0]}+{e.y_root - self._from[1]}")

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            self.mgr.practice = None
            motion.vanish(self.win)


class Verdict:
    """After a fresh desktop: keep it, or put everything back."""
    W, H = 420, 146

    def __init__(self, mgr: "Manager") -> None:
        self.mgr, t = mgr, config.get_theme(mgr.data)
        root = mgr.root
        area = area_for(root, 0, 0, root.winfo_screenwidth(), root.winfo_screenheight())
        k = area_scale(area)
        self.win, cv = open_window(mgr, self.W, self.H, t, (area[0] + area[2] - tk.px(self.W * k)) // 2,
                                   (area[1] + area[3] - tk.px(self.H * k)) // 2)
        self.win.bind("<Escape>", lambda e: self.close())
        cv.create_text(24, 34, text="Do you like it?", anchor="w", font=TYPE["title"], fill=t.txt)
        cv.create_text(24, 60, text="Your old desktop is saved, with everything in it.", anchor="w",
                       font=TYPE["body"], fill=t.txt2)
        half = (self.W - 48 - 8) // 2
        cv.create_window(24, self.H - 22, anchor="sw", window=RoundedButton(
            cv, "Put it back", self.back, t, width=half, height=36))
        cv.create_window(self.W - 24, self.H - 22, anchor="se", window=RoundedButton(
            cv, "Keep it", self.close, t, accent=True, width=half, height=36))

    def back(self) -> None:
        self.close()
        self.mgr.desktop_back()

    def close(self) -> None:
        motion.vanish(self.win)
