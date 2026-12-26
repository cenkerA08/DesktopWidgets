"""edit_widget.py — Edit widget: everything about one widget, in one small panel.

It opens next to the widget and every change shows right away. EditApp is the
same kind of panel for one app: its name and icon.
"""
from __future__ import annotations

from desktop_widgets.ui import scaled as tk
from tkinter import filedialog

from PIL import ImageTk

from desktop_widgets import config
from desktop_widgets import theme as th
from desktop_widgets.services.screens import area_for, area_scale
from desktop_widgets.theme import ICON, R_CTRL, TYPE, on_color
from desktop_widgets.ui import motion
from desktop_widgets.ui.add_widget_screen import KINDS
from desktop_widgets.ui.components import RoundedButton, close_button, open_window, stepper
from desktop_widgets.ui.drawing import rounded_rect
from desktop_widgets.utils import ask_string, bring_forward, push_desktop

WIDTH, SIDE = 372, 20
FONTS = ("Segoe UI", "Calibri", "Arial", "Verdana", "Tahoma", "Consolas", "Courier New", "Lucida Console")


def text_field(parent, t, value, width, changed):
    """A rounded text box; changed(text) runs with every key."""
    cv = tk.Canvas(parent, width=width, height=36, bg=t.bg, highlightthickness=0)
    var = tk.StringVar(value=value)
    entry = tk.Entry(cv, textvariable=var, bg=t.btn, fg=t.txt, insertbackground=t.txt, selectbackground=t.accent,
                     selectforeground=on_color(t.accent), font=TYPE["body"], relief="flat", bd=0, highlightthickness=0)
    def paint(focus):
        cv.delete("box")
        box = rounded_rect(cv, 0, 0, width, 36, R_CTRL, fill=t.btn, outline=t.accent if focus else t.border)
        cv.addtag_withtag("box", box)
        cv.tag_lower("box")
    paint(False)
    cv.create_window(12, 18, window=entry, anchor="w", width=width - 24, height=24)
    entry.bind("<FocusIn>", lambda e: paint(True))
    entry.bind("<FocusOut>", lambda e: paint(False))
    var.trace_add("write", lambda *_: changed(var.get().strip()))
    cv.entry, cv.var = entry, var
    return cv


def segments(parent, t, options, selected, choose, width):
    """A row of choices next to each other: [(value, label)]."""
    cv = tk.Canvas(parent, width=width, height=36, bg=t.bg, highlightthickness=0, cursor="hand2")
    measure = tk.Font(cv, TYPE["strong"]).measure
    words = [measure(label) for _value, label in options]
    step = (width - 6) / len(options)
    if max(words) + 12 > step:                      # a long word: every choice gets the room it needs
        spare = (width - 6 - sum(words)) / len(options)
        edges = [3 + sum(words[:i]) + spare * i for i in range(len(options) + 1)]
    else:
        edges = [3 + step * i for i in range(len(options) + 1)]
    state = {"hover": None}
    def draw():
        cv.delete("all")
        rounded_rect(cv, 0, 0, width, 36, 10, fill=t.btn, outline=t.border)
        for i, (value, label) in enumerate(options):
            x1, x2 = round(edges[i]), round(edges[i + 1])
            on = value == selected
            if on or state["hover"] == i:
                rounded_rect(cv, x1, 3, x2, 33, 8, fill=t.accent if on else t.btn_h)
            cv.create_text((x1 + x2) / 2, 18, text=label, font=TYPE["strong" if on else "body"],
                           fill=on_color(t.accent) if on else t.txt)
    def at(e):
        return next((i for i in range(len(options)) if e.x < edges[i + 1]), len(options) - 1)
    def hover(i):
        if state["hover"] != i:
            state["hover"] = i
            draw()
    cv.bind("<Motion>", lambda e: hover(at(e)))
    cv.bind("<Leave>", lambda e: hover(None))
    cv.bind("<ButtonRelease-1>", lambda e: options[at(e)][0] != selected and choose(options[at(e)][0]))
    draw()
    return cv


def icon_button(parent, t, icon, command, enabled=True):
    """A small square button with only an icon."""
    cv = tk.Canvas(parent, width=28, height=28, bg=parent.cget("bg"), highlightthickness=0,
                   cursor="hand2" if enabled else "")
    def draw(hover=False):
        cv.delete("all")
        if hover and enabled:
            rounded_rect(cv, 0, 0, 28, 28, 7, fill=t.btn_h)
        cv.create_text(14, 14, text=ICON[icon], font=(th.ICON_FONT, -12),
                       fill=t.txt if enabled else th.mix(t.btn, t.txt2, 0.35))
    draw()
    cv.bind("<Enter>", lambda e: draw(True))
    cv.bind("<Leave>", lambda e: draw())
    if enabled:
        cv.bind("<ButtonRelease-1>", lambda e: command())
    return cv


class Panel:
    """A small window next to something on the desktop, as tall as its contents."""
    TITLE = ""

    def __init__(self, mgr, near):
        self.mgr, self.near = mgr, near             # near: () -> the rect to stay clear of
        self.t = config.get_theme(mgr.data)
        self.width = WIDTH - 2 * SIDE
        self.win = self.cv = None
        self.closed = False
        self.build()

    def build(self) -> None:
        """Draw the contents (again). The window is kept, so nothing flickers."""
        t = self.t
        first = self.win is None
        if first:
            x, y, w, _h = self.near()
            area = area_for(self.mgr.root, x, y, w, 40)
            k = area_scale(area)
            wide, gap = tk.px(WIDTH * k), tk.px(14 * k)
            left = x + w + gap if x + w + gap + wide < area[2] else x - gap - wide
            if left < area[0]:                      # a wide dock: above or below it
                left = x + (w - wide) // 2
            self.spot = (left, y)
            self.win, self.cv = open_window(self.mgr, WIDTH, 300, t, left, y)
            self.win.bind("<Escape>", lambda e: self.close())
            self.cv.bind("<ButtonPress-1>", self._grab, add="+")
            self.cv.bind("<B1-Motion>", self._drag, add="+")
        cv, old = self.cv, getattr(self, "body", None)
        self.body = body = tk.Frame(cv, bg=t.bg)
        self.contents(body)
        body.update_idletasks()
        height = 58 + body.winfo_reqheight() + SIDE
        cv.delete("all")
        rounded_rect(cv, 0, 0, WIDTH, height, th.R_WIN, fill=t.bg, outline=t.border, hard=True)
        cv.create_text(SIDE, 32, text=self.TITLE, anchor="w", font=TYPE["title"], fill=t.txt)
        close_button(cv, WIDTH - 44, 12, t, self.close)
        cv.create_window(SIDE, 58, window=body, anchor="nw", width=self.width)
        if old is not None:
            old.destroy()
        x, y = self.spot
        k = tk.scale_of(self.win)
        wide, tall, gap = tk.px(WIDTH * k), tk.px(height * k), tk.px(14 * k)
        area = area_for(self.mgr.root, x, y, wide, 40)
        nx, ny, nw, nh = self.near()
        if first and x < nx + nw and nx < x + wide:                     # over a wide dock
            y = ny - tall - gap if ny - tall - gap > area[1] else ny + nh + gap
        y = max(area[1] + 12, min(y, area[3] - 12 - tall))
        self.spot = (x, y)
        self.win.geometry(f"{WIDTH}x{height}+{x}+{y}")
        if first:
            self.win.focus_force()

    def contents(self, body) -> None:
        raise NotImplementedError

    # ── Rows ───────────────────────────────────────────────

    def label(self, body, text) -> None:
        tk.Label(body, text=text, font=TYPE["caption"], bg=self.t.bg, fg=self.t.txt2, bd=0, padx=0
                 ).pack(anchor="w", pady=(0, 5))

    def add(self, item, gap=16):
        item.pack(anchor="w", pady=(0, gap))
        return item

    def row(self, body, title, control, gap=12) -> None:
        """A name on the left, something to change on the right."""
        line = tk.Frame(body, bg=self.t.bg, width=self.width, height=34)
        line.pack_propagate(False)
        line.pack(anchor="w", pady=(0, gap))
        tk.Label(line, text=title, font=TYPE["body"], bg=self.t.bg, fg=self.t.txt, bd=0, padx=0).pack(side="left")
        control(line).pack(side="right")

    def picker(self, title, value, options, choose):
        """A row control that opens a list: options are (label, value)."""
        def make(parent):
            def pop():
                self.mgr.popup([(name, "check" if v == value else None, lambda v=v: choose(v)) for name, v in options])
            name = next((n for n, v in options if v == value), title)
            measure = tk.Font(parent, TYPE["body"]).measure
            while measure(name) > 170:
                name = name[:-2].rstrip(".… ") + "…"
            return RoundedButton(parent, name, pop, self.t, icon="chevron_down", height=32, padx=12)
        return make

    def _grab(self, e) -> None:
        self._from = (e.x_root - self.spot[0], e.y_root - self.spot[1]) if e.y < 56 and e.x < WIDTH - 50 else None

    def _drag(self, e) -> None:
        if getattr(self, "_from", None):
            self.spot = (e.x_root - self._from[0], e.y_root - self._from[1])
            self.win.geometry(f"+{self.spot[0]}+{self.spot[1]}")

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            motion.vanish(self.win)


class EditWidget(Panel):
    TITLE = "Edit widget"

    def __init__(self, mgr, widget, front=False):
        self.widget, self.front = widget, front
        super().__init__(mgr, lambda: self.widget.rect())

    def build(self) -> None:
        super().build()
        if self.front:                              # (again: another type can be another window)
            bring_forward(self.widget.win.winfo_id())

    def close(self) -> None:
        if self.front and not self.closed:
            push_desktop(self.widget.win.winfo_id())
            if getattr(self.widget, "_shadow", None) is not None:
                self.widget._shadow.lower()
        super().close()

    @property
    def blk(self) -> dict:
        return self.widget._home_block()

    def contents(self, body) -> None:
        t, widget, blk = self.t, self.widget, self.blk
        kind = widget.KIND
        tabs = widget._groups() if kind == "apps" and "groups" in blk else None
        if kind in ("apps", "files") and not tabs:
            self.label(body, "Name")
            self.add(text_field(body, t, blk.get("name", ""), self.width, self._rename))
        if kind not in ("files", "notes"):
            looks = [look for look in KINDS[kind][3] if kind != "apps" or look[0] != "dock"
                     or self.mgr.dock in (None, widget)]         # there is only one dock
            if tabs and len(tabs) > 1:
                looks = [look for look in looks if look[0] in ("tabs", "piles")]
            if kind == "steam":                                 # one of each type
                there = {w.LOOK for w in self.mgr.all_widgets() if w.KIND == "steam" and w is not widget}
                looks = [look for look in looks if look[0] not in there]
            now = blk.get("look", "tabs") if tabs else getattr(widget, "LOOK", None) or blk.get("layout") or looks[0][0]
            if len(looks) > 1:
                self.label(body, "Type")
                self.add(segments(body, t, [(key, name) for key, name, _d in looks], now, self._set_look, self.width))
        if kind == "apps" and widget is self.mgr.dock:
            self.label(body, "Place")
            self.add(segments(body, t, [(e, e.capitalize()) for e in ("left", "bottom", "top", "right")], widget.edge,
                              self._set_edge, self.width))
        if tabs:
            self._tabs(body, tabs)
        if widget.MIN_UNITS != widget.MAX_UNITS:
            self.row(body, "Width", lambda p: stepper(p, t, lambda: widget.units, self._set_units,
                                                      widget.MIN_UNITS, widget.MAX_UNITS))
        if kind == "apps" and not tabs and widget.style == "tiles" and len(blk["apps"]) >= 4 and widget.cols >= 3:
            options = [("Most used app", None)] + [(a["name"], a["path"]) for a in blk["apps"]]
            pinned = blk.get("pinned") if any(p == blk.get("pinned") for _n, p in options) else None
            self.row(body, "Large tile", self.picker("Large tile", pinned, options, self._set_big))
        if kind == "system" and widget.style == "graphs":
            self._metrics(body)
        if kind == "notes":
            font = self.mgr.data.get("ui_font", "Segoe UI")
            self.row(body, "Font", self.picker("Font", font, [(f, f) for f in FONTS], self._set_font))
        if kind == "files" and widget.is_folder:
            self.row(body, "Rows", lambda p: stepper(p, t, lambda: blk.get("rows", 2), self._set_rows, 1, 8))
            self.row(body, "Order", self.picker("Order", blk.get("sort", "newest"),
                                                [("Newest first", "newest"), ("By name", "name")], self._set_sort))
            self.row(body, "Folder", lambda p: RoundedButton(p, "Choose…", self._set_folder, t, height=32))
        if kind == "today":
            self.row(body, "City", lambda p: RoundedButton(p, widget.city["name"][:22] if widget.city else "Choose…",
                                                           widget.choose_city, t, height=32))
            if widget.city:
                self.label(body, "Temperature")
                self.add(segments(body, t, [("c", "Celsius"), ("f", "Fahrenheit")], "f" if widget.fahrenheit else "c",
                                  self._set_unit, self.width))
        if kind == "steam" and widget.LOOK == "games":
            self.row(body, "Rows of games", lambda p: stepper(p, t, lambda: widget.rows, self._set_rows, 0, 7))

        line = tk.Frame(body, bg=t.bg)
        line.pack(anchor="w", pady=(4, 0))
        half = (self.width - 8) // 2
        RoundedButton(line, "Remove", lambda: self.mgr.remove_widget(self.widget), t, fg=t.danger, width=half,
                      height=34).pack(side="left", padx=(0, 8))
        RoundedButton(line, "Done", self.close, t, accent=True, width=half, height=34).pack(side="left")

    # ── Changes ────────────────────────────────────────────

    def _changed(self, resize=True, rebuild=True) -> None:
        if resize:
            self.mgr._reshape(self.widget)
        config.save(self.mgr.data)
        if rebuild:
            self.build()

    def _rename(self, name: str) -> None:
        if name:
            self.blk["name"] = name
            self.widget.redraw()
            config.save(self.mgr.data)

    def _set_look(self, look: str) -> None:
        self.widget = self.mgr.set_look(self.widget, look)
        self.build()
        self.win.lift()

    def _set_edge(self, edge: str) -> None:
        self.widget.move_to(edge)
        self.build()

    def _set_units(self, units: int) -> None:
        self.blk["units"] = units
        self._changed(rebuild=self.widget.KIND == "apps" and "groups" not in self.blk)

    def _set_rows(self, rows: int) -> None:
        self.blk["rows"] = rows
        self._changed(rebuild=False)

    def _set_unit(self, unit: str) -> None:
        self.blk["unit"] = unit
        self._changed(resize=False)
        self.widget.redraw()

    def _set_big(self, path) -> None:
        self.mgr.set_big_tile(self.blk, path)
        self.build()

    def _set_font(self, font: str) -> None:
        self.mgr.data["ui_font"] = font
        self.widget.redraw()
        self._changed(resize=False)

    def _set_sort(self, sort: str) -> None:
        self.widget._set_sort(sort)
        self.build()

    def _set_folder(self) -> None:
        self.widget._change_folder()
        self.build()

    def _tabs(self, body, tabs) -> None:
        """The tabs in order, and new ones."""
        t, mgr, st = self.t, self.mgr, self.blk
        piles = st.get("look") == "piles"
        self.label(body, "Collections" if piles else "Tabs")
        def do(action, *args):
            action(*args)
            self.build()
        for i, group in enumerate(tabs):
            cv = tk.Canvas(body, width=self.width, height=38, bg=t.bg, highlightthickness=0)
            cv.pack(anchor="w", pady=(0, 6))
            rounded_rect(cv, 0, 0, self.width, 38, R_CTRL, fill=t.btn, outline=t.border)
            many, gid = len(tabs) > 1, group["id"]
            menu = [("Rename", "edit", lambda g=group: do(self._rename_tab, g))]
            if many:
                menu += [("Make it its own widget", "open", lambda g=gid: do(mgr.take_out_tab, g)), None,
                         ("Remove", "delete", lambda g=gid: do(mgr.delete_tab, g))]
            buttons = [("up", lambda g=gid: do(mgr.move_tab, g, -1), i > 0),
                       ("down", lambda g=gid: do(mgr.move_tab, g, 1), i < len(tabs) - 1),
                       ("more", lambda m=menu: mgr.popup(m), True)]
            holder = tk.Frame(cv, bg=t.btn)
            for icon, command, enabled in buttons:
                icon_button(holder, t, icon, command, enabled).pack(side="left")
            cv.create_window(self.width - 6, 19, window=holder, anchor="e")
            from desktop_widgets.ui.tiles import fit_label
            room = self.width - 28 - 28 * len(buttons)
            cv.create_text(14, 19, text=fit_label(cv, group["name"], TYPE["body"], room), anchor="w",
                           font=TYPE["body"], fill=t.txt)
        line = tk.Frame(body, bg=t.bg)
        line.pack(anchor="w", pady=(2, 16))
        RoundedButton(line, "New collection" if piles else "New tab", lambda: do(mgr.add_tab, st), t, icon="add", height=32).pack(side="left")
        loose = [g for g in mgr.data["groups"] if g["id"] in mgr.wins]
        if loose:
            RoundedButton(line, "Move a widget in", lambda: mgr.popup(
                [(g["name"], "apps", lambda gid=g["id"]: do(mgr.add_tab, st, gid)) for g in loose]),
                t, height=32).pack(side="left", padx=(8, 0))

    def _rename_tab(self, group) -> None:
        what = "collection" if self.blk.get("look") == "piles" else "tab"
        name = ask_string(self.mgr.root, f"Rename {what}", f"{what.capitalize()} name", initial=group["name"], theme=self.t)
        if name and name.strip():
            group["name"] = name.strip()
            self.mgr._reshape(self.widget)          # the tabs may need another row
            config.save(self.mgr.data)

    def _metrics(self, body) -> None:
        """What Graphs shows; the first one gets the large graph."""
        from desktop_widgets.widgets.statsplus_widget import ALL_METRICS, DEFAULT_METRICS
        t = self.t
        active = self.blk.setdefault("metrics", list(DEFAULT_METRICS))
        def toggle(key):
            if key not in active:
                active.append(key)
            elif len(active) > 1:
                active.remove(key)
            self._changed()
        self.label(body, "Shown (the first one is the large graph)")
        measure = tk.Font(body, TYPE["label"]).measure
        line, used = None, 0
        for key, name, *_rest in ALL_METRICS:
            width = measure(name) + 24
            if line is None or used + width > self.width:
                line, used = tk.Frame(body, bg=t.bg), 0
                line.pack(anchor="w", pady=(0, 6))
            RoundedButton(line, name, lambda k=key: toggle(k), t, accent=key in active, font=TYPE["label"],
                          padx=12, pady=5, pill=True, width=width).pack(side="left", padx=(0, 6))
            used += width + 6
        tk.Frame(body, bg=t.bg, height=8).pack()


class EditApp(Panel):
    TITLE = "Edit name and icon"

    def __init__(self, mgr, app, changed):
        self.app, self.changed = app, changed
        x, y = mgr.root.winfo_pointerx(), mgr.root.winfo_pointery()
        super().__init__(mgr, lambda: (x - 20, y - 60, 40, 40))
        self.field.entry.focus_set()
        self.field.entry.select_range(0, "end")

    def contents(self, body) -> None:
        from desktop_widgets.ui.tiles import icon_image
        t = self.t
        top = tk.Frame(body, bg=t.bg)
        top.pack(anchor="w", pady=(0, 18))
        self._photo = ImageTk.PhotoImage(icon_image(self.app, 128, t.accent).resize(
            (tk.px(64 * tk.scale_of(body)),) * 2), master=body)
        tk.Label(top, image=self._photo, bg=t.bg).pack(side="left", padx=(0, 16))
        side = tk.Frame(top, bg=t.bg)
        side.pack(side="left")
        self.field = text_field(side, t, self.app["name"], self.width - 88, self._rename)
        self.field.pack(anchor="w", pady=(0, 8))
        self.field.entry.bind("<Return>", lambda e: self.close())
        line = tk.Frame(side, bg=t.bg)
        line.pack(anchor="w")
        RoundedButton(line, "Change icon", self._pick, t, height=32).pack(side="left")
        if "own_icon" in self.app:
            RoundedButton(line, "Reset", self._reset, t, height=32).pack(side="left", padx=(8, 0))
        RoundedButton(body, "Done", self.close, t, accent=True, width=self.width, height=34).pack(anchor="w")

    def _rename(self, name: str) -> None:
        if name:
            self.app["name"] = name
            config.save(self.mgr.data)
            self.changed()

    def _pick(self) -> None:
        image = filedialog.askopenfilename(parent=self.win, title="Choose an app icon", filetypes=[
            ("Icon or image", "*.ico *.png *.jpg *.jpeg *.webp *.exe"), ("All files", "*.*")])
        if image:
            if "own_icon" not in self.app:
                self.app["own_icon"] = self.app.get("icon_path") or ""      # to go back to
            self._show(image)

    def _reset(self) -> None:
        self._show(self.app.pop("own_icon"))

    def _show(self, image: str) -> None:
        from desktop_widgets.ui.app_cards import forget_app
        from desktop_widgets.utils import clear_icon_cache
        if image:
            self.app["icon_path"] = image
        else:
            self.app.pop("icon_path", None)
        clear_icon_cache(self.app["path"])
        forget_app(self.mgr.root, self.app["path"])
        config.save(self.mgr.data)
        self.changed()
        self.build()
