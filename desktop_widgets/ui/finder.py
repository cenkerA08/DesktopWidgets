"""finder.py — What is typed and what is found, for the search in the corner
(tray_bar.py) and the quick launcher (launcher.py). They only draw it.

Their windows show a picture with see-through edges (layered.py), and such a
window shows no Tk widgets. So the text field is there, out of sight, for
everything a field can do (paste, select, other keyboards), and what is in it is
drawn into the picture.
"""
from __future__ import annotations

import ctypes
import os
import threading
import time
import tkinter

from PIL import Image, ImageColor, ImageDraw

from desktop_widgets import config, theme as th
from desktop_widgets.services import search

BLINK_MS = 530
_installed: dict = {"apps": None, "loaded": 0.0, "loading": False}


def _load_installed() -> None:
    """Installed apps are slow to list (COM), so load them once in the background."""
    if _installed["loading"] or (_installed["apps"] is not None and time.time() - _installed["loaded"] < 600):
        return
    _installed["loading"] = True
    def run():
        try:
            from desktop_widgets.services.catalog import find_all
            _installed["apps"] = find_all()
            _installed["loaded"] = time.time()
        except Exception as exc:
            print(f"[search] installed apps: {exc}")
            _installed["apps"] = _installed["apps"] or []
        finally:
            _installed["loading"] = False
    threading.Thread(target=run, name="installed-apps", daemon=True).start()


def open_item(mgr, item: dict) -> None:
    if item["kind"] == "command":
        {"settings": mgr.open_settings, "arrange": mgr.open_arranger}.get(item["command"], mgr.show_add_picker)()
    elif item["kind"] == "file":
        search.record_launch(mgr.data, item["path"])
        config.save(mgr.data)
        try:
            os.startfile(item["path"])
        except OSError as exc:
            from tkinter import messagebox
            messagebox.showerror("Could not open file", str(exc))
    else:
        app = item["app"]
        if app.get("launch"):
            config.URL_APPS[app["path"]] = {"launch": app["launch"], "icon_path": app.get("icon_path")}
        mgr.open_app(app["path"])


class Finder:
    def __init__(self, mgr, win, changed, close, most: int = search.MAX_RESULTS) -> None:
        """changed() after anything that looks different; close() when it is done."""
        self.mgr, self.win, self.changed, self.close, self.most = mgr, win, changed, close, most
        self.results: list[dict] = []
        self.selected, self.over, self.lit = 0, False, True
        self._icons: dict = {}
        self._jobs: dict = {}
        _load_installed()
        self.items = search.collect(mgr.data, _installed["apps"])
        self.query = tkinter.StringVar(win)
        self.entry = tkinter.Entry(win, textvariable=self.query, borderwidth=0)
        self.entry.place(x=-60, y=-60, width=20, height=20)
        self.query.trace_add("write", lambda *_: self.update())
        for keys, handler in ((("<Escape>",), self.close), (("<Return>", "<KP_Enter>"), self.open),
                              (("<Down>", "<Right>", "<Tab>"), lambda: self.move(1)),
                              (("<Up>", "<Left>", "<Shift-Tab>"), lambda: self.move(-1))):
            for key in keys:
                self.entry.bind(key, lambda e, h=handler: (h(), "break")[1])
        self.entry.bind("<KeyRelease>", lambda e: None if self.over else self.changed())    # Home, End, Ctrl+A
        self.entry.bind("<FocusOut>", lambda e: self._later("focus", 120, self._look_away))
        self.update()
        self._later("blink", BLINK_MS, self._blink)
        self._wait_for_installed()

    def _later(self, name, ms, what) -> None:
        if name in self._jobs:
            self.win.after_cancel(self._jobs[name])
        self._jobs[name] = self.win.after(ms, what)

    def take_focus(self) -> None:
        self.win.update_idletasks()
        self.win.lift()
        try:
            user = ctypes.windll.user32
            user.SetForegroundWindow(user.GetParent(self.win.winfo_id()) or self.win.winfo_id())
        except (AttributeError, OSError):
            pass
        self.win.focus_force()
        self.entry.focus_set()

    def _look_away(self) -> None:
        if not self.over and not self.win.focus_get():
            self.close()

    def _wait_for_installed(self) -> None:
        """Add installed apps to the results once they are known."""
        if _installed["loading"] or _installed["apps"] is None:
            self._later("installed", 200, self._wait_for_installed)
        elif not any(i["kind"] == "installed" for i in self.items):
            self.items = search.collect(self.mgr.data, _installed["apps"])
            self.update()

    def _blink(self) -> None:
        self._later("blink", BLINK_MS, self._blink)
        self.lit = not self.lit
        self.changed()

    # ── Results ────────────────────────────────────────────

    def update(self) -> None:
        self.results = search.search(self.items, self.query.get(), self.mgr.data.get("usage"))[:self.most]
        self.selected = 0
        self._show()

    def _show(self) -> None:
        if not self.over:
            self.lit = True                 # no blinking while something happens
            self._later("blink", BLINK_MS, self._blink)
            self.changed()

    def move(self, step: int) -> None:
        if self.results:
            self.selected = (self.selected + step) % len(self.results)
            self._show()

    def point(self, i) -> None:
        if i is not None and i != self.selected:
            self.selected = i
            self._show()

    def open(self) -> None:
        if self.results and not self.over:
            item = self.results[self.selected]
            self.close()
            open_item(self.mgr, item)

    def done(self) -> None:
        """No more keys; the last picture can still be drawn."""
        if not self.over:
            self.over = True
            for job in self._jobs.values():
                self.win.after_cancel(job)
            self._jobs.clear()
            self.entry.destroy()

    # ── Drawing ────────────────────────────────────────────

    def icon(self, item: dict, size: int, t) -> Image.Image:
        """Its icon (RGBA)."""
        key = item["kind"], item["path"], item.get("command"), size, t.txt
        if key not in self._icons:
            from desktop_widgets.ui.drawing import icon_glyph_image
            from desktop_widgets.ui.tiles import icon_image
            image = None
            if item["kind"] != "command":
                try:
                    image = icon_image(item["app"], 96, t.accent).convert("RGBA")
                except Exception:
                    pass
            if image is None:
                name = {"settings": "settings", "arrange": "sparkle", "add_widget": "add"}.get(item.get("command"), "apps")
                glyph = icon_glyph_image(name, t.txt, round(size * 0.62) * 2)
                image = Image.new("RGBA", (size * 2, size * 2))
                image.paste(glyph, ((image.width - glyph.width) // 2, (image.height - glyph.height) // 2), glyph)
            self._icons[key] = image.resize((size, size), Image.Resampling.LANCZOS)
        return self._icons[key]

    def text(self, size: tuple[int, int], t, font_px: int, k: float, hint: str) -> Image.Image:
        """The field as it is now (RGBA), see-through around the words. Long
        text moves along, so the place where you type stays in sight."""
        from desktop_widgets.widgets.media_widget import _best_font
        typed = self.query.get()
        out = Image.new("RGBA", size, ImageColor.getrgb(t.txt) + (0,))
        d, middle = ImageDraw.Draw(out), size[1] / 2
        font = _best_font(typed or hint, th.PIL_FONT, font_px)
        at, chosen = len(typed), None
        if not self.over:
            at = self.entry.index("insert")
            if self.entry.selection_present():
                chosen = self.entry.index("sel.first"), self.entry.index("sel.last")
        thick, high = max(2, round(1.5 * k)), round(font_px * 0.66)
        caret = font.getlength(typed[:at])
        shift = max(0, caret + thick + 1 - size[0])
        if chosen:
            d.rectangle((font.getlength(typed[:chosen[0]]) - shift, middle - high,
                         font.getlength(typed[:chosen[1]]) - shift, middle + high),
                        fill=ImageColor.getrgb(t.accent) + (110,))
        if typed:
            d.text((-shift, middle), typed, font=font, fill=t.txt, anchor="lm")
        else:
            d.text((thick + round(3 * k), middle), hint, font=font, fill=t.txt2, anchor="lm")
        if self.lit and not self.over:
            d.rectangle((caret - shift, middle - high, caret - shift + thick - 1, middle + high), fill=t.accent)
        return out
