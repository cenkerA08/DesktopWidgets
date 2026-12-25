"""city_picker.py — Weather for which city? Type, and click the right one."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from desktop_widgets.services import weather
from desktop_widgets.theme import TYPE
from desktop_widgets.ui import scaled as tk
from desktop_widgets.ui.components import RoundedButton
from desktop_widgets.ui.drawing import rounded_rect
from desktop_widgets.ui.edit_widget import Panel, text_field
from desktop_widgets.ui.tiles import fit_label

ROWS, ROW_H = 5, 42


class CityPicker(Panel):
    TITLE = "Weather for which city?"

    def __init__(self, mgr, widget):
        self.widget = widget
        self.places, self.message = [], "Type the name of a city"
        self.on, self._job, self._asked = 0, None, ""
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="cities")
        super().__init__(mgr, lambda: self.widget.rect())
        self.field.entry.focus_set()

    def contents(self, body) -> None:
        t = self.t
        self.field = text_field(body, t, "", self.width, self._typed)
        self.add(self.field, 10)
        for key, step in (("<Down>", 1), ("<Up>", -1)):
            self.field.entry.bind(key, lambda e, s=step: self._mark(self.on + s))
        self.field.entry.bind("<Return>", lambda e: self._choose(self.on))
        self.list = cv = tk.Canvas(body, width=self.width, height=ROWS * ROW_H, bg=t.bg, highlightthickness=0)
        cv.bind("<Motion>", lambda e: self._mark(int(e.y // ROW_H)))
        cv.bind("<ButtonRelease-1>", lambda e: self._choose(int(e.y // ROW_H)))
        self.add(cv, 10)
        tk.Label(body, text="Weather by Open-Meteo.com. Only the city is sent.", font=TYPE["caption"], bg=t.bg,
                 fg=t.txt2, bd=0, padx=0).pack(anchor="w", pady=(0, 12))
        line = tk.Frame(body, bg=t.bg)
        line.pack(anchor="w")
        half = (self.width - 8) // 2
        RoundedButton(line, "No weather", lambda: self._done(False), t, width=half, height=34
                      ).pack(side="left", padx=(0, 8))
        RoundedButton(line, "Cancel", self.close, t, width=half, height=34).pack(side="left")
        self._draw()

    def _draw(self) -> None:
        cv, t = self.list, self.t
        cv.delete("all")
        cv.configure(cursor="hand2" if self.places else "")
        if not self.places:
            cv.create_text(self.width / 2, ROWS * ROW_H / 2, text=self.message, font=TYPE["body"], fill=t.txt2)
        for i, place in enumerate(self.places):
            y = i * ROW_H
            if i == self.on:
                rounded_rect(cv, 0, y + 1, self.width, y + ROW_H - 1, 8, fill=t.btn_h)
            wide = tk.Font(cv, TYPE["strong"]).measure(place["name"])
            cv.create_text(12, y + ROW_H / 2, text=place["name"], font=TYPE["strong"], fill=t.txt, anchor="w")
            cv.create_text(22 + wide, y + ROW_H / 2, font=TYPE["caption"], fill=t.txt2, anchor="w",
                           text=fit_label(cv, place["area"], TYPE["caption"], self.width - wide - 34))

    def _mark(self, i: int) -> None:
        if 0 <= i < len(self.places) and i != self.on:
            self.on = i
            self._draw()

    # ── Looking ────────────────────────────────────────────

    def _typed(self, text: str) -> None:
        """Look a moment after the last key, not with every letter."""
        if self._job:
            self.win.after_cancel(self._job)
            self._job = None
        if len(text) < 2:
            self._show([], "Type the name of a city")
            self._asked = ""
        elif text != self._asked:
            self._job = self.win.after(350, self._ask, text)

    def _ask(self, text: str) -> None:
        self._asked, self._job = text, None
        if not self.places:
            self._show([], "Looking…")
        self._poll(text, self._pool.submit(weather.search, text))

    def _poll(self, text: str, future) -> None:
        if self.closed or text != self._asked:
            return
        if not future.done():
            self.win.after(60, self._poll, text, future)
            return
        try:
            found = future.result()
            self._show(found, "No city found")
        except Exception as exc:
            print(f"[weather] search: {type(exc).__name__}")
            self._asked = ""                        # the same text may be tried again
            self._show([], "No connection. Try again in a moment")

    def _show(self, places, message) -> None:
        self.places, self.message, self.on = places, message, 0
        self._draw()

    def _choose(self, i: int) -> None:
        if 0 <= i < len(self.places):
            place = self.places[i]
            self._done({key: place[key] for key in ("name", "lat", "lon")})

    def _done(self, place) -> None:
        self.close()
        self.widget.set_city(place)

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
        super().close()
