"""painted.py — For widgets that are drawn as one picture, in the glass itself.

That way everything can move smoothly: springs say where things are, and every
frame is a new picture on the same piece of glass. A subclass gives _picture()
and, for what moves besides being pointed at, _springs().
"""
from __future__ import annotations

import time

from PIL import ImageTk

from desktop_widgets.ui import glass, motion
from desktop_widgets.ui import scaled as tk
from desktop_widgets.widgets.base_widget import BaseWidget


class Painted:
    _base = _item = _photo = _frame_job = _close_job = None
    _frame_last = 0.0
    opened = False

    def _picture(self, base):
        """Draw everything on this piece of glass and return it."""
        raise NotImplementedError

    def _springs(self) -> list:
        return []

    def _lift(self, key) -> float:
        """How much something is pointed at, 0 to 1."""
        return self._lifts[key].value if key in self._lifts else 0.0

    # ── The picture ────────────────────────────────────────

    def _glass_image(self):
        self._base = super()._glass_image()
        return self._base

    def _paint_glass(self) -> None:
        super()._paint_glass()
        if self._item is not None:
            self._paint()

    def redraw(self) -> None:
        self._item = None
        BaseWidget.redraw(self)

    def _start_picture(self) -> None:
        self._item = self.cv.create_image(0, 0, anchor="nw")

    def _paint(self) -> None:
        if self._item is None or not self.cv.type(self._item):
            return
        out = glass.cut(self._picture(self._base.copy()), self._theme(), glass.RADIUS * self.k)
        if self._photo is None or (self._photo.width(), self._photo.height()) != out.size:
            self._photo = ImageTk.PhotoImage(out, master=self.cv)
        else:
            self._photo.paste(out)              # much quicker than a new one
        self.cv.itemconfigure(self._item, image=self._photo)

    # ── Motion ─────────────────────────────────────────────

    def _wake(self) -> None:
        springs = [*self._springs(), *self._lifts.values()]
        if not motion.enabled():
            for spring in springs:
                spring.snap(spring.target)
            self._paint()
        elif self._frame_job is None:
            self._frame_last = time.perf_counter()
            motion._fine_timer(True)
            self._frame_job = self.win.after(motion.FRAME_MS, self._frame)

    def _frame(self) -> None:
        self._frame_job = None
        try:
            now = time.perf_counter()
            dt, self._frame_last = min(0.05, now - self._frame_last), now
            moving = any([s.step(dt) for s in (*self._springs(), *self._lifts.values())])
            self._lifts = {key: s for key, s in self._lifts.items() if s.target or s.value}
            if self.win.winfo_exists():
                self._paint()
                if moving:
                    spent = round((time.perf_counter() - now) * 1000)
                    self._frame_job = self.win.after(max(1, motion.FRAME_MS - spent), self._frame)
                    return
        except tk.TclError:
            pass
        motion._fine_timer(False)

    def _light(self, key) -> None:
        """Lift what is pointed at, and let go of the rest."""
        if key is not None and key not in self._lifts:
            self._lifts[key] = motion.Spring(0.0, stiffness=300, damping=0.9)
        for other, spring in self._lifts.items():
            spring.target = 1.0 if other == key else 0.0
        self._wake()

    def _point_at(self, key) -> None:
        """Light up what the pointer is on, when that changed."""
        if key not in self._lifts or not self._lifts[key].target:
            if key is not None or any(s.target for s in self._lifts.values()):
                self._light(key)

    # ── Closing by itself ──────────────────────────────────

    def _close_after(self, ms: int, away: bool) -> None:
        """Close in a while; when away, only if the pointer still is."""
        self._stop_waiting()

        def look():
            self._close_job = None
            try:
                if self.win.winfo_exists() and not self._mode and not (away and self._pointer_here()):
                    self.close()
            except tk.TclError:
                pass
        self._close_job = self.win.after(ms, look)

    def _stop_waiting(self) -> None:
        if self._close_job is not None:
            self.win.after_cancel(self._close_job)
            self._close_job = None

    def _pointer_here(self) -> bool:
        x, y = self.win.winfo_pointerxy()
        left, top, w, h = self.rect()
        return left <= x < left + w and top <= y < top + h
