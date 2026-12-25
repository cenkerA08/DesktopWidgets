"""Add apps: the widget on the left fills up while you pick games and programs
on the right. What there is comes from services/catalog.py; files can also be
dropped on the window or browsed for."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from tkinter import filedialog
import os
import time

from PIL import Image, ImageDraw, ImageTk

from desktop_widgets import config
from desktop_widgets import theme as th
from desktop_widgets.services import catalog
from desktop_widgets.services.apps import app_entry
from desktop_widgets.services.search import find
from desktop_widgets.theme import CHROMA, R_CTRL, R_WIN, TYPE, mix, on_color
from desktop_widgets.ui import motion, previews
from desktop_widgets.ui import scaled as tk
from desktop_widgets.ui.components import RoundedButton, centred, close_button, thin_scrollbar
from desktop_widgets.ui.drawing import rounded_rect
from desktop_widgets.ui.tiles import fit_label, icon_image

try:
    from tkinterdnd2 import DND_FILES
    DND_OK = True
except ImportError:
    DND_OK = False

W, H = 940, 660
LEFT = 24                     # the preview column
PIC_W = 268
SIDE = LEFT + PIC_W + 26      # where the right part starts
TILE_H, GAP, ICON = 100, 6, 46
HEAD = 38                     # the line above a group of tiles
GRID_TOP = 122
_last: dict = {"entries": None}         # the list of a moment ago, so the window opens full


def find_all():
    """The catalogue, and which of it is open right now (on a worker thread)."""
    entries = catalog.find_all()
    try:
        from desktop_widgets.services.running import STORE, _program, _snapshot
        now = _snapshot()
        for e in entries:
            target = e.get("target") or (e["path"] if e["path"].lower().endswith(".exe") else "")
            if e["path"].lower().startswith(STORE):
                e["open"] = e["path"].lower() in now
            else:
                e["open"] = bool(target) and _program(target) in now
    except Exception as exc:
        print(f"[app picker] open apps: {exc}")
    return entries


class AppPicker:
    def __init__(self, mgr, on_add, group=None, look="icons", tabs=()):
        """group: the apps widget (or tab) they go to; look: its type; tabs:
        the names of all tabs when it is one of them."""
        self.root, self.data, self.on_add = mgr.root, mgr.data, on_add
        self.group = group or {"name": "Apps", "apps": []}
        self.look, self.tabs = look, tabs
        self.entries: list[dict] = _last["entries"] or []
        self.there = {catalog.identity(a) for a in self.group["apps"]}
        self.names_there = {catalog.plain(a["name"]) for a in self.group["apps"]}
        self.selected: dict = {}        # identity -> entry, in the order they were clicked
        self.tab, self.tools_open, self.loaded = "all", False, False
        self.places: list = []          # (entry, x, y) of every tile
        self.cursor = self.hover = None  # index of a place
        self._icons, self._queue, self._job, self._pic_job = {}, [], None, None
        self.t = t = config.get_theme(mgr.data)

        k, width, height, x, y = centred(mgr.root, W, H)
        self.k, self.width, self.height = k, width, height
        self.win = tk.Toplevel(mgr.root, scale=k)
        self.win.title("Add apps")
        self.win.overrideredirect(True)
        self.win.attributes("-transparentcolor", CHROMA)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=CHROMA)
        self.win.geometry(f"{width}x{height}+{x}+{y}")
        self.cv = cv = tk.Canvas(self.win, bg=CHROMA, highlightthickness=0)
        cv.pack(fill="both", expand=True)
        motion.appear(self.win)
        rounded_rect(cv, 0, 0, width, height, R_WIN, fill=t.bg, outline=t.border, hard=True)
        self._build_left()
        self._build_right()
        self._bind()
        self.show()

        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="installed-apps")
        self.future = pool.submit(find_all)
        pool.shutdown(wait=False)
        self.root.after(60, self.poll)
        self.win.focus_force()
        self.search.focus_set()

    # ── The two sides ──────────────────────────────────────

    def _build_left(self):
        cv, t = self.cv, self.t
        title = f"Add to {self.group['name']}"
        font = TYPE["display"] if tk.Font(cv, TYPE["display"]).measure(title) <= PIC_W else TYPE["title"]
        cv.create_text(LEFT + 2, 38, text=fit_label(cv, title, font, PIC_W), anchor="w", fill=t.txt, font=font)
        self.pic_h = self.height - 76 - 78
        self._pic = cv.create_image(LEFT, 76, anchor="nw")
        self.add_button = None

    def _build_right(self):
        cv, t, width = self.cv, self.t, self.width
        right = width - 60                                  # left of the close button
        close_button(cv, width - 44, 12, t, self.close)
        rounded_rect(cv, SIDE, 18, right, 58, R_CTRL, fill=t.btn, outline=t.border)
        self._line = cv.create_line(SIDE + R_CTRL, 57, right - R_CTRL, 57, fill=t.accent, width=2, state="hidden")
        cv.create_text(SIDE + 20, 38, text=th.ICON["search"], fill=t.txt2, font=(th.ICON_FONT, -14))
        self.query = tk.StringVar(master=self.win)
        self.search = tk.Entry(cv, textvariable=self.query, bg=t.btn, fg=t.txt, insertbackground=t.txt,
                               font=TYPE["body"], relief="flat", highlightthickness=0, borderwidth=0)
        cv.create_window(SIDE + 38, 38, window=self.search, anchor="w", width=right - SIDE - 52, height=26)
        hint = tk.Label(cv, text="Search games and programs", bg=t.btn, fg=t.txt2, font=TYPE["body"], cursor="xterm")
        hint.bind("<Button-1>", lambda e: self.search.focus_set())
        self._hint = cv.create_window(SIDE + 38, 38, window=hint, anchor="w")

        self._chips: dict = {}
        browse = RoundedButton(cv, "Browse files…", self.browse, t, font=TYPE["label"], pady=5)
        cv.create_window(width - 28, 72, window=browse, anchor="ne")

        self.grid_w, self.grid_h = width - SIDE - 24, self.height - GRID_TOP - 14
        self.grid = tk.Canvas(cv, bg=t.bg, highlightthickness=0, width=self.grid_w, height=self.grid_h)
        cv.create_window(SIDE, GRID_TOP, window=self.grid, anchor="nw")
        bar, self._bar = thin_scrollbar(cv, self.grid, t, bg=t.bg)
        cv.create_window(width - 14, GRID_TOP, window=bar, anchor="nw", height=self.grid_h)
        self.cols = max(2, (self.grid_w + GAP) // (106 + GAP))
        self.tile_w = (self.grid_w - (self.cols - 1) * GAP) / self.cols

    def _bind(self):
        win, grid, search = self.win, self.grid, self.search
        self.query.trace_add("write", lambda *_: self.show())
        search.bind("<FocusIn>", lambda e: self.cv.itemconfigure(self._line, state="normal"))
        search.bind("<FocusOut>", lambda e: self.cv.itemconfigure(self._line, state="hidden"))
        win.bind("<Escape>", lambda e: self.query.set("") if self.query.get() else self.close())
        win.bind("<Return>", lambda e: self._enter())
        for key, step in (("<Down>", "down"), ("<Up>", "up"), ("<Right>", 1), ("<Left>", -1)):
            win.bind(key, lambda e, s=step: self._step(s))
        for widget in (grid, win):
            widget.bind("<MouseWheel>", self._wheel)
        grid.bind("<Motion>", lambda e: self._point(self._at(e.x, e.y)))
        grid.bind("<Leave>", lambda e: self._point(None))
        grid.bind("<ButtonRelease-1>", self._click)
        drag = {}
        def press(e):
            drag["from"] = (e.x_root - win.winfo_x(), e.y_root - win.winfo_y()) if e.y < 70 and e.x < SIDE - 10 else None
        def move(e):
            if drag.get("from"):
                win.geometry(f"+{e.x_root - drag['from'][0]}+{e.y_root - drag['from'][1]}")
        self.cv.bind("<ButtonPress-1>", press, add="+")
        self.cv.bind("<B1-Motion>", move, add="+")
        if DND_OK:
            try:
                win.drop_target_register(DND_FILES)
                win.dnd_bind("<<Drop>>", self._on_drop)
            except (tk.TclError, AttributeError):
                pass

    def close(self):
        for job in (self._job, self._pic_job):
            if job:
                self.root.after_cancel(job)
        self._job = self._pic_job = None
        motion.vanish(self.win)

    # ── What there is ──────────────────────────────────────

    def poll(self):
        if not self.win.winfo_exists():
            return
        if not self.future.done():
            self.root.after(60, self.poll)
            return
        try:
            self.entries = _last["entries"] = self.future.result()
        except Exception as exc:
            print(f"[app picker] {exc}")
        self.loaded = True
        top = self.grid.yview()[0]
        self.show()
        self.grid.yview_moveto(top)
        self._load_visible()

    def games(self) -> list[dict]:
        """Played last first, then by name."""
        return sorted((e for e in self.entries if e["kind"] == catalog.GAME),
                      key=lambda e: (-e.get("last_played", 0), e["name"].casefold()))

    def sections(self) -> list[tuple]:
        """[(title, entries, link text, link command)] of what is shown."""
        query, games = self.query.get().strip(), self.games()
        if query:
            pool = {"games": lambda e: e["kind"] in (catalog.GAME, catalog.LAUNCHER),
                    "programs": lambda e: e["kind"] != catalog.GAME}.get(self.tab, lambda e: True)
            found = [e for e in find(self.entries, query) if pool(e)]
            return [("Best matches", found, "", None)] if found else []
        programs = [e for e in self.entries if e["kind"] == catalog.PROGRAM]
        launchers = [e for e in self.entries if e["kind"] == catalog.LAUNCHER]
        if self.tab == "games":
            by_source: dict = {}
            for e in games:
                by_source.setdefault(e.get("source") or "", []).append(e)
            large = sorted((s for s, g in by_source.items() if s and len(g) > self.cols), key=lambda s: -len(by_source[s]))
            rest = [e for e in games if (e.get("source") or "") not in large]
            return [(s, by_source[s], "", None) for s in large] + \
                [("More games" if large else "Games", rest, "", None), ("Launchers", launchers, "", None)]
        if self.tab == "programs":
            tools = [e for e in self.entries if e["kind"] == catalog.TOOL]
            return [("Programs", programs, "", None),
                    ("Windows tools", tools if self.tools_open else [], "" if self.tools_open else f"Show {len(tools)}",
                     self._show_tools if tools else None)]
        some = games[:2 * self.cols]
        opened = [e for e in self.entries if e.get("open") and e["kind"] in (catalog.PROGRAM, catalog.LAUNCHER)]
        return [("Played lately" if some and some[0].get("last_played") else "Games", some,
                 f"All {len(games)} games" if len(games) > len(some) else "", lambda: self.set_tab("games")),
                ("Open right now", opened[:self.cols], "", None),
                ("Programs", sorted(programs + launchers, key=lambda e: e["name"].casefold()), "", None)]

    def _show_tools(self):
        self.tools_open = True
        self.show(keep=True)

    def set_tab(self, key):
        self.tab = key
        self.show()

    def _draw_chips(self):
        counts = {"games": len(self.games())}
        x = SIDE
        for key, label in (("all", "All"), ("games", "Games"), ("programs", "Programs")):
            text = f"{label}  {counts[key]}" if counts.get(key) else label
            old = self._chips.get(key)
            if old and old[0] == text:
                old[1].set_selected(key == self.tab)
                chip = old[1]
                self.cv.coords(old[2], x, 72)
            else:
                if old:
                    old[1].destroy()
                    self.cv.delete(old[2])
                chip = RoundedButton(self.cv, text, lambda k=key: self.set_tab(k), self.t, accent=key == self.tab,
                                     font=TYPE["label"], padx=15, pady=5, pill=True)
                self._chips[key] = (text, chip, self.cv.create_window(x, 72, window=chip, anchor="nw"))
            x += int(chip.cget("width")) + 8

    # ── The tiles ──────────────────────────────────────────

    def show(self, keep=False):
        """Draw what fits the search and the chosen chip."""
        g, t = self.grid, self.t
        self.cv.itemconfigure(self._hint, state="hidden" if self.query.get() else "normal")
        self._draw_chips()
        g.delete("all")
        self.places, self._links, self.hover = [], [], None
        y = 0
        for title, entries, link, command in self.sections():
            if not entries and not link:
                continue
            g.create_text(4, y + 16, text=title, anchor="w", fill=t.txt, font=TYPE["strong"])
            if link:
                item = g.create_text(self.grid_w - 6, y + 16, text=link, anchor="e", fill=t.accent, font=TYPE["label"])
                self._links.append((g.bbox(item), command))
            y += HEAD
            for i, e in enumerate(entries):
                self.places.append((e, i % self.cols * (self.tile_w + GAP), y + i // self.cols * (TILE_H + GAP)))
            y += -(-len(entries) // self.cols) * (TILE_H + GAP) + 8
        g.configure(scrollregion=(0, 0, self.grid_w, max(y, self.grid_h)))
        for i in range(len(self.places)):
            self._draw_tile(i)
        if not self.places:
            self._say_why()
        self.cursor = 0 if self.query.get().strip() and self.places else None
        self._mark()
        if not keep:
            g.yview_moveto(0)
        self._load_visible()
        self._bar()
        self._update_left()

    def _say_why(self):
        g, t, cx = self.grid, self.t, self.grid_w // 2
        if not self.loaded:
            lines = "Looking for your games and programs…", ""
        elif self.query.get().strip():
            lines = "Nothing found", "Not in the list? Use Browse files, or drop a shortcut or .exe here."
        else:
            lines = "No installed apps found", "Use Browse files, or drop a shortcut or .exe here."
        self.message = lines[0]
        g.create_text(cx, 120, text=lines[0], fill=t.txt, font=TYPE["strong"])
        g.create_text(cx, 144, text=lines[1], fill=t.txt2, font=TYPE["caption"], width=self.grid_w - 60, justify="center")

    def _is_there(self, e) -> bool:
        """Is it in the widget? It may have been added as a program or as a shortcut."""
        return catalog.identity(e) in self.there or catalog.plain(e["name"]) in self.names_there or \
            os.path.normcase(e.get("target") or "-") in self.there

    def _draw_tile(self, i):
        g, t = self.grid, self.t
        e, x, y = self.places[i]
        tag, w = f"t{i}", self.tile_w
        g.delete(tag)
        there, chosen = self._is_there(e), catalog.identity(e) in self.selected
        fill = mix(t.bg, t.accent, 0.24) if chosen else t.btn_h if i == self.hover and not there else None
        if fill:
            g.addtag_withtag(tag, rounded_rect(g, x, y, x + w, y + TILE_H, 12, fill=fill,
                                               outline=t.accent if chosen else ""))
        key = catalog.identity(e)
        if key in self._icons:
            g.create_image(x + (w - ICON) / 2, y + 11, image=self._icons[key], anchor="nw", tags=tag)
        else:
            g.addtag_withtag(tag, rounded_rect(g, x + (w - ICON) / 2, y + 11, x + (w + ICON) / 2, y + 11 + ICON, 11,
                                               fill=t.btn))
        g.create_text(x + w / 2, y + 63, text=self._label(e["name"], w - 10), anchor="n", justify="center",
                      fill=t.txt2 if there else t.txt, font=TYPE["tiny"], tags=tag)
        if there or chosen:
            cx, cy = x + w - 16, y + 16
            g.addtag_withtag(tag, rounded_rect(g, cx - 9, cy - 9, cx + 9, cy + 9, 9,
                                               fill=t.accent if chosen else mix(t.bg, t.txt, 0.16)))
            g.create_text(cx, cy, text=th.ICON["check"], fill=on_color(t.accent) if chosen else t.txt,
                          font=(th.ICON_FONT, -10), tags=tag)

    def _label(self, name, room):
        """The name on at most two lines."""
        cache = self.__dict__.setdefault("_labels", {})
        if (name, room) not in cache:
            font = self.__dict__.setdefault("_font", tk.Font(self.grid, TYPE["tiny"]))
            words, first = name.split(" "), ""
            while words and font.measure(f"{first} {words[0]}".strip()) <= room:
                first = f"{first} {words.pop(0)}".strip()
            if not first:                           # one very long word
                first, words = fit_label(self.grid, words[0], TYPE["tiny"], room), words[1:]
            rest = fit_label(self.grid, " ".join(words), TYPE["tiny"], room) if words else ""
            cache[name, room] = first + ("\n" + rest if rest else "")
        return cache[name, room]

    def _mark(self):
        """A ring around the tile Enter picks."""
        self.grid.delete("ring")
        if self.cursor is not None and self.cursor < len(self.places):
            _e, x, y = self.places[self.cursor]
            self.grid.addtag_withtag("ring", rounded_rect(self.grid, x, y, x + self.tile_w, y + TILE_H, 12,
                                                          outline=self.t.accent, width=2))

    # Icons come from COM/GDI and must be made on the Tk thread: a few at a
    # time, those in view first, so scrolling and typing stay smooth.
    def _load_visible(self):
        top = self.grid.canvasy(0)
        self._queue = [i for i, (e, _x, y) in enumerate(self.places)
                       if top - TILE_H < y < top + self.grid_h + TILE_H and catalog.identity(e) not in self._icons]
        if self._queue and not self._job:
            self._job = self.root.after(5, self._load_icons)

    def _load_icons(self):
        self._job, until = None, time.perf_counter() + 0.012
        while self._queue and time.perf_counter() < until:
            i = self._queue.pop(0)
            if i < len(self.places):
                e = self.places[i][0]
                n = tk.px(ICON * self.k)
                icon = icon_image(e, 96, self.t.accent).resize((n, n), Image.Resampling.LANCZOS)
                key = catalog.identity(e)
                self._icons[key] = ImageTk.PhotoImage(icon, master=self.grid)
                for j, (other, _x, _y) in enumerate(self.places):
                    if catalog.identity(other) == key:
                        self._draw_tile(j)
        if self._queue:
            self._job = self.root.after(8, self._load_icons)

    # ── Pointer and keys ───────────────────────────────────

    def _at(self, x, y):
        y = self.grid.canvasy(y)
        return next((i for i, (_e, tx, ty) in enumerate(self.places)
                     if tx <= x < tx + self.tile_w and ty <= y < ty + TILE_H), None)

    def _link_at(self, x, y):
        y = self.grid.canvasy(y)
        return next((c for (x1, y1, x2, y2), c in self._links if x1 - 8 <= x <= x2 + 8 and y1 - 6 <= y <= y2 + 6), None)

    def _point(self, i):
        if i is None:
            x, y = self.grid.winfo_pointerxy()
            x, y = (x - self.grid.winfo_rootx()) / self.k, (y - self.grid.winfo_rooty()) / self.k
            self.grid.config(cursor="hand2" if self._link_at(x, y) else "")
        else:
            self.grid.config(cursor="" if self._is_there(self.places[i][0]) else "hand2")
        if i != self.hover:
            before, self.hover = self.hover, i
            for n in (before, i):
                if n is not None and n < len(self.places):
                    self._draw_tile(n)
            self.grid.tag_raise("ring")

    def _click(self, e):
        link, i = self._link_at(e.x, e.y), self._at(e.x, e.y)
        if link:
            link()
        elif i is not None:
            self.toggle(i)

    def _wheel(self, event):
        if self.grid.yview() != (0.0, 1.0):
            self.grid.yview_scroll(tk.px(-event.delta / 120 * 70 * self.k), "units")
            self._bar()
            self._load_visible()
        return "break"

    def _step(self, step):
        """Arrow keys: up and down always, left and right once a tile is marked."""
        if not self.places or (isinstance(step, int) and self.cursor is None):
            return None
        if self.cursor is None:
            new = 0
        elif isinstance(step, int):
            new = max(0, min(len(self.places) - 1, self.cursor + step))
        else:                                       # the nearest tile in the next row
            _e, x, y = self.places[self.cursor]
            rows = [p[2] for p in self.places if (p[2] > y if step == "down" else p[2] < y)]
            if not rows:
                return "break"
            row = min(rows) if step == "down" else max(rows)
            new = min((i for i, p in enumerate(self.places) if p[2] == row), key=lambda i: abs(self.places[i][1] - x))
        self.cursor = new
        self._mark()
        y, top = self.places[new][2], self.grid.canvasy(0)
        total = max(self.places[-1][2] + TILE_H + 8, self.grid_h)
        if y - HEAD < top or y + TILE_H > top + self.grid_h:
            self.grid.yview_moveto(max(0, y - HEAD if y - HEAD < top else y + TILE_H + 8 - self.grid_h) / total)
            self._load_visible()
            self._bar()
        return "break"

    def _enter(self):
        """Pick the marked tile (and be ready for the next search), or add them all."""
        if self.cursor is not None and self.cursor < len(self.places):
            self.toggle(self.cursor)
            if self.query.get():
                self.query.set("")
        else:
            self.add_selected()

    # ── What you picked ────────────────────────────────────

    def toggle(self, i):
        entry = self.places[i][0]
        if self._is_there(entry):
            return
        key = catalog.identity(entry)
        if self.selected.pop(key, None) is None:
            self.selected[key] = entry
        for j, (e, _x, _y) in enumerate(self.places):
            if catalog.identity(e) == key:
                self._draw_tile(j)
        self.grid.tag_raise("ring")
        self._update_left()

    def _update_left(self):
        count = len(self.selected)
        if self.add_button is None or self._count != count:
            self._count = count
            if self.add_button:
                self.add_button.destroy()
            text = f"Add {count} app{'s' if count != 1 else ''}" if count else "Pick your apps"
            self.add_button = RoundedButton(self.cv, text, self.add_selected, self.t, accent=bool(count),
                                            width=PIC_W, height=40, font=TYPE["strong"])
            self.cv.create_window(LEFT, self.height - 62, window=self.add_button, anchor="nw")
        key = tuple(self.selected)
        if key != self.__dict__.get("_pic_key"):
            self._pic_key = key
            if self._pic_job:
                self.root.after_cancel(self._pic_job)
            self._pic_job = self.root.after(1, self._draw_preview)

    def _draw_preview(self):
        """The widget as it will be."""
        self._pic_job = None
        w, h, k = PIC_W, self.pic_h, self.k
        apps = self.group["apps"] + list(self.selected.values())
        try:
            image = previews.widget(self.look, self.group, apps, self.tabs, self.t, w, h)
        except Exception as exc:                    # a picture must never stop someone adding apps
            print(f"[app picker] preview: {exc}")
            image = Image.new("RGB", (w * 2, h * 2), self.t.btn)
        mask = Image.new("L", image.size)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, image.width - 1, image.height - 1), radius=28, fill=255)
        back = Image.new("RGB", image.size, self.t.bg)
        back.paste(image, (0, 0), mask)
        self._pic_photo = ImageTk.PhotoImage(back.resize((tk.px(w * k), tk.px(h * k)), Image.Resampling.LANCZOS),
                                             master=self.cv)
        self.cv.itemconfigure(self._pic, image=self._pic_photo)

    def add_selected(self):
        if self.selected:
            self.on_add([catalog.saved(e) for e in self.selected.values()])
            self.close()

    # ── Files and drops ────────────────────────────────────

    def _add_paths(self, paths):
        """Files join what you picked, so you still see them in the widget first."""
        for path in paths:
            try:
                entry = dict(app_entry(path), kind=catalog.PROGRAM)
            except ValueError:
                self.cv.delete("note")
                self.cv.create_text(LEFT + 2, self.height - 72, anchor="w", tags="note", fill=self.t.danger,
                                    font=TYPE["caption"], text="Only programs and shortcuts can be added")
                self.root.after(4000, lambda: self.win.winfo_exists() and self.cv.delete("note"))
                continue
            if not self._is_there(entry):
                self.selected.setdefault(catalog.identity(entry), entry)
        self.show(keep=True)

    def _on_drop(self, event):
        try:
            paths = self.win.tk.splitlist(event.data)
        except tk.TclError:
            paths = [event.data]
        self._add_paths(paths)

    def browse(self):
        self.win.attributes("-topmost", False)
        paths = filedialog.askopenfilenames(
            parent=self.win, title="Choose apps or game shortcuts",
            filetypes=[("Apps and shortcuts", "*.exe *.lnk *.url *.appref-ms"), ("All files", "*.*")])
        if self.win.winfo_exists():
            self.win.attributes("-topmost", True)
            self._add_paths(paths)
