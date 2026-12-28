"""
piles_widget.py — Collections: several groups of games (or apps) as piles of covers.

Click a pile and it opens in the same place: the game played last as a large
picture, the others in a row below it. It closes again by itself. The data is
that of Tabs (stack_widget.py) with "look": "piles"; the pictures are drawn by
ui/piles.py.
"""
from __future__ import annotations

import time

import desktop_widgets.config as config
from desktop_widgets.services import steam
from desktop_widgets.services.screens import area_for
from desktop_widgets.ui import motion, piles
from desktop_widgets.ui import scaled as tk
from desktop_widgets.widgets.painted import Painted
from desktop_widgets.widgets.stack_widget import StackWidget

NAME_MS = 350               # pointing at a cover this long shows its full name
STARTED_MS = 1500           # it closes after starting a game …
AWAY_MS = 8000              # … and when the pointer has been away this long
_steam: dict = {"stamp": None, "games": {}}


def _look_at_steam() -> bool:
    """When games were played, from Steam's own files; True when that changed."""
    try:
        now = steam.stamp()
        if now == _steam["stamp"]:
            return False
        _steam.update(stamp=now, games={g["appid"]: g for g in steam.games()})
    except Exception as exc:                    # never let Steam's files stop the widget
        print(f"[collections] {exc}")
        return False
    return True


class PilesWidget(Painted, StackWidget):
    def __init__(self, mgr, stack: dict) -> None:
        self.opened = False
        self._p = motion.Spring(0.0, stiffness=340, damping=1.0)        # closed 0 … 1 open
        self._shift = motion.Spring(0.0, stiffness=420, damping=1.0)    # the row of covers
        self._lifts: dict = {}                  # what is pointed at -> how much
        self._scene = self._orders = None
        self._name_job = None
        self._since = 0.0
        self._launched = ("", 0.0)
        self._bubble = None
        _look_at_steam()
        super().__init__(mgr, stack)
        self._making = None
        self.win.after(700, self._prepare)

    # ── What it shows ──────────────────────────────────────

    @property
    def _natural_h(self) -> int:
        return piles.height(len(self._groups()), self.units)

    def _played(self, app: dict) -> dict:
        """When and how long: Steam knows it, or else it was opened from here."""
        game = dict(_steam["games"].get(piles.appid(app), {}))
        used = self.mgr.data.get("usage", {}).get(app["path"], {}).get("last", 0)
        game["last_played"] = max(game.get("last_played", 0), used)
        return game

    def _make_scene(self) -> None:
        groups = self._groups()
        paths = [[a["path"] for a in g["apps"]] for g in groups]
        if self._orders is None or self._orders[0] != paths:
            self._orders = paths, [piles.order(g["apps"], self._played) for g in groups]
        self._still = {}
        self._scene = piles.Scene(groups, self._orders[1], self._played, self._theme(), self.W, self.H, self.k, self.units)

    def _prepare(self) -> None:
        """Get all covers ready, one at a time in between other things."""
        try:
            if not self.win.winfo_exists():
                return
            if self._making is None:
                self._making = self._scene.prepare()
            next(self._making)
            self.win.after(25, self._prepare)
        except (StopIteration, tk.TclError):
            self._making = None

    # ── Drawing: one picture, in the glass itself ──────────

    def _draw(self) -> None:
        self._make_scene()
        self._shift.target = min(self._shift.target, self._furthest())
        self._start_picture()
        self._place_spots()
        self._paint()

    def _glass_image(self):
        self._still = {}
        return super()._glass_image()

    def _picture(self, base):
        return self._scene.draw(base, self._p.value, self.active_index, self._shift.value * self._p.value, self._lift,
                                self._drag_idx, self._still)

    def _springs(self) -> list:
        return [self._p, self._shift]

    def _tools_fit(self) -> bool:
        return self.opened

    def _furthest(self) -> float:
        return self._scene.furthest(self.active_index) if self._groups() else 0.0

    def _place_spots(self) -> None:
        """What can be clicked, for where everything is going to be."""
        scene, tools = self._scene, [s for s in self._spots if s.get("tool")]
        spots = self._spots = tools
        menu = lambda: self.mgr.widget_menu(self)
        if not self.opened:
            for i, (x, y, w, h) in enumerate(scene.boxes):
                spots.append({"x1": x, "y1": y, "x2": x + w, "y2": y + h, "key": ("pile", i),
                              "click": lambda i=i: self.open(i), "right": menu})
            return
        spots.append({"x1": 0, "y1": 0, "x2": self.W - 76, "y2": piles.HEAD - 3, "key": "back",
                      "click": self.close, "right": menu})
        places = scene.orders[self.active_index]
        if not places:
            spots.append({"x1": 0, "y1": piles.HEAD, "x2": self.W, "y2": self.H, "click": self._add})
        for place, i in enumerate(places):
            x, y, w, h = scene.hero if not place else \
                (*scene.slot(self.active_index, place, self._shift.target), piles.COVER_W, piles.COVER_H)
            half = piles.COVER_GAP / 2 if place else 0
            if x < self.W and x + w > 0:
                self._app_spot(i, (x - half, y, x + w + half - 0.1, y + h))
                spots[-1].pop("dbl")                # one click already opens it
                spots[-1]["key"] = ("app", i)

    # ── Opening and closing ────────────────────────────────

    def open(self, index: int) -> None:
        if not 0 <= index < len(self._groups()):
            return
        self.stack["active"] = index
        self.opened, self._since = True, time.perf_counter()
        self._shift.snap(0.0)
        if _look_at_steam():
            self._orders = None
        config.save(self.mgr.data)
        self._go(1.0)

    def close(self) -> None:
        if not self.opened:
            return
        self.opened, self._since = False, time.perf_counter()
        self._orders = None                         # what was just played is on top now
        self._go(0.0)

    def _go(self, target: float) -> None:
        self._stop_waiting()
        self._hide_name()
        self._hov = None
        self._lifts.clear()
        self._p.target = target
        self.redraw()
        self._wake()

    def flip_to(self, index: int, animate: bool = True) -> None:
        """Tabs switch; collections open."""
        self.open(index)
        if not animate:
            self._p.snap(1.0)
            self._paint()

    # ── Pointer ────────────────────────────────────────────

    def _on_cursor(self, e) -> None:
        if self._mode:
            return
        spot = self._hit(e.x, e.y) or {}
        self.cv.config(cursor="hand2" if spot else "arrow")
        self._point_at(spot.get("key"))
        if spot.get("idx") != self._hov:
            self._hov = spot.get("idx")
            self._hide_name()
            if self._hov is not None and self._hov != self._scene.orders[self.active_index][0]:
                self._name_job = self.win.after(NAME_MS, self._show_name)

    def _on_leave(self, _e=None) -> None:
        if self._mode:
            return
        self._hov = None
        self._hide_name()
        self._light(None)
        if self.opened and self._close_job is None:
            self._close_after(AWAY_MS, away=True)

    def _on_press(self, e) -> None:
        self._hide_name()
        super()._on_press(e)

    def _wheel(self, e):
        if self._mode or not e.delta or not self.opened:
            return None
        step = piles.COVER_W + piles.COVER_GAP
        to = max(0.0, min(self._furthest(), self._shift.target - step * (2 if e.delta > 0 else -2)))
        if to != self._shift.target:
            self._shift.target = to
            self._hide_name()
            self._place_spots()
            self._wake()
        return "break"

    def _clicked(self, spot) -> None:
        """One click starts a game; the second click of a double-click on a
        pile, or on a cover, does not count."""
        i, now = (spot or {}).get("idx"), time.perf_counter()
        apps = self.group["apps"]
        if i is None or i >= len(apps) or now - self._since < 0.45:
            return
        path = apps[i]["path"]
        if self._launched[0] == path and now - self._launched[1] < 0.8:
            return
        self._launched = path, now
        self.mgr.open_app(path)
        self._close_after(STARTED_MS, away=False)

    def _reorder(self, src: int, dst: int) -> None:
        """The game played last comes first, so there is nothing to arrange."""

    def aim(self, x_root: int, y_root: int) -> None:
        """Something is dropped here: it goes to the pile under the pointer."""
        if not self.opened:
            spot = self._hit((x_root - self._win_x()) / self.k, (y_root - self._win_y()) / self.k)
            if spot and "key" in spot:
                self.stack["active"] = spot["key"][1]

    def _on_wmdrop(self, paths: list) -> None:
        self.aim(*self.win.winfo_pointerxy())
        super()._on_wmdrop(paths)

    def _right_click(self, e) -> None:
        if e is not None:
            self.aim(self._win_x() + round(e.x * self.k), self._win_y() + round(e.y * self.k))
        super()._right_click(e)

    def menu_items(self) -> list:
        return [(f"Add to {self.group['name']}", "add", self._add)]

    # ── The full name of a cover ───────────────────────────

    def _show_name(self) -> None:
        self._name_job = None
        apps = self.group["apps"]
        if self._hov is None or self._hov >= len(apps) or self._mode or not self.opened:
            return
        from desktop_widgets.ui.layered import LayeredWindow
        from desktop_widgets.widgets.dock_widget import name_bubble
        k, place = self.k, self._scene.orders[self.active_index].index(self._hov)
        x, y = self._scene.slot(self.active_index, place, self._shift.target)
        image = name_bubble(apps[self._hov]["name"], self._theme(), k)
        left, _top, right, _b = area_for(self.win, *self.rect())
        bx = round(self._win_x() + (x + piles.COVER_W / 2) * k - image.width / 2)
        self._hide_name()
        self._bubble = LayeredWindow(self.mgr.root, 0, 0, 1, 1, click_through=True)
        self._bubble.show(image, max(left + 2, min(right - image.width - 2, bx)),
                          round(self._win_y() + (y - 1) * k - image.height + 4 * k))

    def _hide_name(self) -> None:
        if self._name_job is not None:
            self.win.after_cancel(self._name_job)
            self._name_job = None
        if self._bubble is not None:
            self._bubble.destroy()
            self._bubble = None

    def destroy(self) -> None:
        self._hide_name()
        self._stop_waiting()
        super().destroy()
