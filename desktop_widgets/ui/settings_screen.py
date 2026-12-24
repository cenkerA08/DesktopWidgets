"""
settings_screen.py — Settings: the few things that are about the whole app.
Everything about one widget is in its own Edit widget panel (edit_widget.py).
"""
from __future__ import annotations
import tkinter as tk
from typing import TYPE_CHECKING
from desktop_widgets.theme import TYPE, R_PANEL, mix
import desktop_widgets.config as config
from desktop_widgets.version import VERSION
from desktop_widgets.ui import motion

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

NAV_W = 196
PAGE_PAD = 24


def _btn(parent, text, command, t, accent=False, danger=False, **kw):
    """Standard (or accent) Windows 11 button."""
    from desktop_widgets.ui.components import RoundedButton
    if danger:
        kw['fg'] = t.danger
    return RoundedButton(parent, text, command, t, accent=accent, **kw)


class SettingsScreen:
    TABS = [
        ("Look",    "appearance", "palette"),
        ("Desktop", "widgets",    "desktop"),
        ("System",  "system",     "settings"),
    ]

    def __init__(self, mgr: "Manager", initial_tab: str = "appearance") -> None:
        self.mgr = mgr
        self._tab = initial_tab
        self._scroll_pos = 0.0
        t = config.get_theme(mgr.data)
        from desktop_widgets.services.screens import area_for
        left, top, right, bottom = area_for(mgr.root, mgr.root.winfo_pointerx(), mgr.root.winfo_pointery())
        sw, sh = right-left, bottom-top
        margin = min(48, max(16, min(sw, sh) // 12))
        PW, PH = min(820, sw - 2 * margin), min(620, sh - 2 * margin)
        px, py = left+(sw - PW) // 2, top+(sh - PH) // 2

        self.bg = tk.Toplevel(mgr.root)
        self.bg.overrideredirect(True)
        self.bg.attributes("-topmost", True)
        self.bg.attributes("-alpha", 0.0)
        self.bg.configure(bg="#000000")
        self.bg.geometry(f"{sw}x{sh}+{left}+{top}")
        self.bg.bind("<Button-1>", self._bg_click)
        self._fade(0.0)

        self.win = tk.Toplevel(mgr.root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=t.bg)
        self.win.geometry(f"{PW}x{PH}+{px}+{py}")
        self.win.minsize(min(640, PW), min(520, PH))
        self.win.bind("<Escape>", lambda e: self.close())
        self.PW, self.PH = PW, PH

        self.bg.update_idletasks()
        self.win.lift(self.bg)
        self.win.focus_force()
        self.win.grab_set()

        self._build(t)

    def _fade(self, cur=0.0):
        cur = round(min(0.5, cur + 0.05), 3)
        try: self.bg.attributes("-alpha", cur)
        except: return
        if cur < 0.5: self.bg.after(14, lambda: self._fade(cur))

    def _bg_click(self, e):
        try:
            wx = self.win.winfo_x(); wy = self.win.winfo_y()
            ww = self.win.winfo_width(); wh = self.win.winfo_height()
            if not (wx <= e.x_root <= wx+ww and wy <= e.y_root <= wy+wh):
                self.close()
        except:
            self.close()

    def _build(self, t):
        for w in self.win.winfo_children():
            w.destroy()

        from desktop_widgets.theme import CHROMA
        from desktop_widgets.ui.components import paint_shell, NavItem
        self.win.configure(bg=CHROMA)
        self.win.attributes('-transparentcolor', CHROMA)
        shell = tk.Canvas(self.win, bg=CHROMA, highlightthickness=0)
        shell.pack(fill='both', expand=True)
        paint_shell(shell, self.PW, self.PH, t, 'Settings', self.close)
        self._drag_window(shell)
        body = tk.Frame(self.win, bg=t.bg)
        body.place(x=12, y=72, width=self.PW-20, height=self.PH-80)
        sidebar = tk.Frame(body, bg=t.bg, width=NAV_W)
        sidebar.pack(side='left', fill='y')
        sidebar.pack_propagate(False)
        self._nav = {}
        self._pages = {}
        for label, key, icon in self.TABS:
            item = NavItem(sidebar, label, icon, lambda k=key: self._switch(k), t,
                           selected=key == self._tab, width=NAV_W - 16)
            item.pack(anchor='w', padx=(4, 0), pady=(0, 4))
            self._nav[key] = item

        content = tk.Frame(body, bg=t.bg)
        content.pack(side="left", fill="both", expand=True)
        self._canvas = tk.Canvas(content, bg=t.bg, highlightthickness=0)
        self._canvas.pack(side="left", fill="both", expand=True)
        from desktop_widgets.ui.components import thin_scrollbar
        self._sb_canvas, self._sb_update = thin_scrollbar(content, self._canvas, t, bg=t.bg)
        self._sb_canvas.pack(side="right", fill="y", pady=(0, 12))
        self._scroll_inner = tk.Frame(self._canvas, bg=t.bg)
        self._win_id = self._canvas.create_window((0, 0), window=self._scroll_inner, anchor="nw")
        self._scroll_inner.bind("<Configure>", self._on_inner_configure)
        self._canvas.bind("<Configure>",       self._on_canvas_configure)
        self.win.bind("<MouseWheel>", self._on_mousewheel)
        self._render_tab(t)
        self._pages[self._tab] = (self._scroll_inner, 0.0)

    def _drag_window(self, cv):
        """The window has no title bar; drag it by its title area."""
        def press(e):
            self._drag = ((e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())
                          if e.y < 64 and e.x < self.PW - 60 else None)
        def move(e):
            if getattr(self, '_drag', None):
                dx, dy = self._drag
                self.win.geometry(f'+{e.x_root-dx}+{e.y_root-dy}')
        cv.bind('<ButtonPress-1>', press, add='+')
        cv.bind('<B1-Motion>', move, add='+')

    def _on_inner_configure(self, e):
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))
        self._update_scrollbar()

    def _on_canvas_configure(self, e):
        self._canvas.itemconfig(self._win_id, width=e.width)
        self._update_scrollbar()

    def _on_mousewheel(self, e):
        top, bottom = self._canvas.yview()
        if bottom - top < 1.0:
            self._canvas.yview_scroll(int(-1 * (e.delta / 120)), "units")
        self._update_scrollbar()

    def _update_scrollbar(self):
        try: self._sb_update()
        except Exception: pass

    def _switch(self, key):
        if key == self._tab:
            return
        self._pages[self._tab] = (self._scroll_inner, self._canvas.yview()[0])
        self._tab = key
        t = config.get_theme(self.mgr.data)
        for name, item in self._nav.items():
            item.set_selected(name == key)
        if key in self._pages:
            self._scroll_inner, self._scroll_pos = self._pages[key]
        else:
            self._scroll_inner = tk.Frame(self._canvas, bg=t.bg)
            self._scroll_inner.bind('<Configure>', self._on_inner_configure)
            self._scroll_pos = 0.0
            self._render_tab(t)
            self._pages[key] = (self._scroll_inner, 0.0)
        self._canvas.itemconfigure(self._win_id, window=self._scroll_inner)
        self._canvas.configure(scrollregion=(0, 0, self._canvas.winfo_width(),
                                            self._scroll_inner.winfo_reqheight()))
        self.win.after_idle(self._restore_scroll)

    def _rebuild(self):
        self.win.unbind("<MouseWheel>")
        try:    self._scroll_pos = self._canvas.yview()[0]
        except: self._scroll_pos = 0.0
        self._build(config.get_theme(self.mgr.data))
        self.win.after(30, self._restore_scroll)
        self.win.after(80, self._restore_scroll)

    def _restore_scroll(self):
        try:
            self._canvas.update_idletasks()
            self._canvas.yview_moveto(self._scroll_pos)
            self._update_scrollbar()
        except: pass

    @staticmethod
    def _card_theme(t):
        """Theme for controls that sit on a card: the card is the surface,
        buttons are one step lighter (darker on light themes)."""
        from desktop_widgets.theme import is_light
        tc = t.copy()
        tc.page = t.bg
        tc.bg = t.btn
        step = '#000000' if is_light(t) else '#ffffff'
        tc.btn = mix(t.btn, step, 0.04)
        tc.btn_h = mix(t.btn, step, 0.08)
        tc.hov = mix(t.btn, step, 0.06)
        return tc

    def _render_tab(self, t):
        title = next(name for name, key, _icon in self.TABS if key == self._tab)
        tk.Label(self._scroll_inner, text=title, font=TYPE['title'], bg=t.bg, fg=t.txt
                 ).pack(anchor='w', padx=(2, 0), pady=(2, 10))
        t = self._card_theme(t)
        if self._tab == "appearance": self._tab_appearance(t)
        elif self._tab == "widgets":  self._tab_widgets(t)
        elif self._tab == "system":   self._tab_system(t)

    # ── Look ───────────────────────────────────────────────

    def _choices(self, parent, t, options, selected, choose, width, cols=3):
        """A row of cards to pick one from: [(label, detail, value)]."""
        from desktop_widgets.ui.components import OptionButton
        frame = tk.Frame(parent, bg=t.bg)
        frame.pack(fill="x", padx=16, pady=(9, 3))
        for i, (label, detail, value) in enumerate(options):
            OptionButton(frame, label, detail, lambda v=value: choose(v), t, selected=selected == value,
                         width=width, height=56 if detail else 40
                         ).grid(row=i // cols, column=i % cols, padx=(0, 8), pady=(0, 8), sticky="w")

    def _tab_appearance(self, t):
        page, data = self._scroll_inner, self.mgr.data
        p = self._section(page, t, "Colours")
        self._choices(p, t, [("Match Windows", "Follows your PC", "auto"), ("Light", "Always light", "light"),
                             ("Dark", "Always dark", "dark")], data.get("mode", "auto"), self._set_mode, 172)
        p = self._section(page, t, "Icon size")
        self._choices(p, t, [("Small", "", 36), ("Medium", "", 48), ("Large", "", 64)],
                      data.get("icon_size", 48), self._set_icon_size, 172)

    # ── Desktop ────────────────────────────────────────────

    def _tab_widgets(self, t):
        from desktop_widgets.services.screens import CORNERS
        page, mgr = self._scroll_inner, self.mgr
        p = self._section(page, t, "Widgets")
        self._setting_row(p, t, "Add a widget", "To change one, right-click it on your desktop",
                          lambda parent: _btn(parent, "Add widget", lambda: (self.close(), mgr.show_add_picker()),
                                              t, accent=True, icon="add"))
        self._divider(p, t)
        def arrange_controls(parent):
            frame = tk.Frame(parent, bg=t.bg)
            if mgr.data.get("arrange_undo"):
                _btn(frame, "Undo", lambda: (mgr.undo_auto_arrange(), self._rebuild()), t
                     ).pack(side="left", padx=(0, 8))
            _btn(frame, "Auto arrange", lambda: (self.close(), mgr.open_arranger()), t, icon="sparkle"
                 ).pack(side="left")
            return frame
        self._setting_row(p, t, "Auto arrange", "Tidy up your desktop, or try another arrangement",
                          arrange_controls)
        self._launcher_section(page, t)
        p = self._section(page, t, "Corner bar")
        def choose_corner(value):
            mgr.data["tray_corner"] = value
            config.save(mgr.data)
            mgr.tray_bar.reposition()
            self._rebuild()
        self._choices(p, t, [(CORNERS[k], "", k) for k in ("top_left", "top_right", "bottom_left", "bottom_right")],
                      mgr.data.get("tray_corner", "bottom_right"), choose_corner, 129, cols=4)

    def _launcher_section(self, page, t):
        from desktop_widgets.services.hotkey import SHORTCUTS
        p = self._section(page, t, "Quick launcher")
        current = self.mgr.data.get("launcher_hotkey", "Ctrl+Alt+Space")
        hotkey = getattr(self.mgr, "hotkey", None)
        if current == "Off":
            detail = "Turned off. Pick a shortcut to search and open anything from anywhere."
        elif hotkey is not None and not hotkey.ok:
            detail = f"{current} is in use by another app. Pick a different shortcut."
        else:
            detail = f"Press {current} anywhere, type a few letters and press Enter."
        self._setting_row(p, t, "Shortcut", detail, None)
        chips = tk.Frame(p, bg=t.bg)
        chips.pack(fill="x", padx=16, pady=(0, 14))
        def choose(label):
            self.mgr.set_launcher_hotkey(label)
            self._rebuild()
        for label in list(SHORTCUTS) + ["Off"]:
            _btn(chips, label, lambda l=label: choose(l), t, accent=label == current,
                 font=TYPE["label"], padx=12, pady=5, pill=True).pack(side="left", padx=(0, 6))

    # ── System ─────────────────────────────────────────────

    def _tab_system(self, t):
        from desktop_widgets.utils import task_exists, create_task, remove_task
        import sys, os
        page = self._scroll_inner

        p = self._section(page, t, "Startup")
        holder = [None]
        status_text = tk.StringVar(value="Checking…")
        def control(parent):
            frame = tk.Frame(parent, bg=t.bg)
            tk.Label(frame, textvariable=status_text, font=TYPE['caption'], bg=t.bg,
                     fg=t.txt2).pack(side='left', padx=(0, 12))
            holder[0] = tk.Frame(frame, bg=t.bg)
            holder[0].pack(side='left')
            return frame
        self._setting_row(p, t, "Start with Windows", "Open your widgets automatically when you sign in",
                          control)
        state = [False]
        from concurrent.futures import ThreadPoolExecutor
        def run_job(job, complete):
            pool = ThreadPoolExecutor(max_workers=1)
            future = pool.submit(job)
            pool.shutdown(wait=False)
            def poll():
                if not holder[0].winfo_exists(): return
                if not future.done():
                    self.mgr.root.after(100, poll)
                    return
                try: complete(future.result())
                except Exception:
                    status_text.set('Could not change this. Try again.')
            self.mgr.root.after(100, poll)
        def show_state(enabled):
            state[0] = enabled
            status_text.set('')
            for child in holder[0].winfo_children(): child.destroy()
            self._switch_control(holder[0], t, enabled, lambda on: toggle()).pack()
        def toggle():
            status_text.set('Updating…')
            exe = sys.executable if getattr(sys, 'frozen', False) else f'"{sys.executable}" "{os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "main.py"))}"'
            def complete(ok):
                show_state(not state[0] if ok else state[0])
                if not ok: status_text.set('Windows could not change this.')
            run_job(remove_task if state[0] else lambda: create_task(exe), complete)
        run_job(task_exists, show_state)

        p = self._section(page, t, "Data")
        self._setting_row(p, t, "Your widgets and settings", config.DATA_FILE,
                          lambda parent: _btn(parent, "Open folder",
                                                      lambda: os.startfile(config.DATA_DIR), t))

        p = self._section(page, t, "About")
        self._setting_row(p, t, f"DesktopWidget {VERSION}",
                          "Updates are checked at startup. You choose when to install them.",
                          None)

    # ── Helpers ────────────────────────────────────────────

    def _section(self, page, t, title):
        """A heading on the page and a rounded card under it.
        Returns the frame the section's rows go into."""
        from desktop_widgets.ui.drawing import rounded_rect
        page_bg = page.cget("bg")
        tk.Label(page, text=title, font=TYPE["strong"], bg=page_bg, fg=t.txt
                 ).pack(anchor="w", padx=(2, 0), pady=(10, 6))
        cv = tk.Canvas(page, bg=page_bg, highlightthickness=0, height=40)
        cv.pack(fill="x", padx=(0, 12), pady=(0, 8))
        inner = tk.Frame(cv, bg=t.bg)
        win = cv.create_window(1, 6, window=inner, anchor="nw")
        size = [0, 0]
        def layout(_=None):
            w, h = cv.winfo_width(), inner.winfo_reqheight() + 12
            if [w, h] == size or w <= 1:
                return
            size[:] = [w, h]
            cv.configure(height=h)
            cv.itemconfigure(win, width=w - 2)
            cv.delete("card")
            item = rounded_rect(cv, 0, 0, w, h, R_PANEL, fill=t.bg, outline=t.border)
            cv.addtag_withtag("card", item)
            cv.tag_lower("card")
        pending = [None]
        def schedule(_=None):
            if pending[0] is None:
                pending[0] = cv.after_idle(lambda: (pending.__setitem__(0, None), layout()))
        cv.bind("<Configure>", schedule)
        inner.bind("<Configure>", schedule)
        return inner

    def _setting_row(self, parent, t, title, detail, control):
        """Title and description on the left, a control on the right."""
        row = tk.Frame(parent, bg=t.bg)
        row.pack(fill="x", padx=16, pady=9)
        text = tk.Frame(row, bg=t.bg)
        text.pack(side="left", fill="x", expand=True)
        tk.Label(text, text=title, font=TYPE["body"], bg=t.bg, fg=t.txt).pack(anchor="w")
        if detail:
            tk.Label(text, text=detail, font=TYPE["caption"], bg=t.bg, fg=t.txt2,
                     wraplength=380, justify="left").pack(anchor="w")
        if control:
            control(row).pack(side="right")
        return row

    def _divider(self, parent, t):
        tk.Frame(parent, bg=getattr(t, 'page', t.border), height=1).pack(fill="x")

    def _switch_control(self, parent, t, on, command):
        from desktop_widgets.ui.components import ToggleSwitch
        return ToggleSwitch(parent, t, on, command)

    def _set_mode(self, mode: str) -> None:
        self.mgr.data["mode"] = mode
        config.save(self.mgr.data)
        self.mgr.apply_theme()
        self._rebuild()

    def _set_icon_size(self, size: int) -> None:
        import desktop_widgets.theme as th
        self.mgr.data["icon_size"] = size
        th.apply_sizes(self.mgr.data)
        config.save(self.mgr.data)
        for widget in self.mgr.all_widgets():
            if widget.KIND in ("apps", "files"):
                self.mgr._reshape(widget)
        self._rebuild()

    def close(self):
        try: self.win.unbind("<MouseWheel>")
        except: pass
        try: self.win.grab_release()
        except: pass
        motion.vanish(self.bg)
        motion.vanish(self.win)
        self.mgr.settings_screen = None
