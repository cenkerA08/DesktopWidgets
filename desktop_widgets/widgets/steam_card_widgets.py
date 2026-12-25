"""
steam_card_widgets.py — Steam's Achievements and Playtime.

They stand next to Games (steam_widget.py) and each other: there is one of
each. What they show comes from Steam's own files (services/steam_awards.py and
steam_time.py), and ui/steam_cards.py draws it.
"""
from __future__ import annotations

import os
from typing import TYPE_CHECKING

from desktop_widgets.services import steam, steam_awards, steam_time
from desktop_widgets.ui import motion, steam_cards as cards
from desktop_widgets.ui import scaled as tk
from desktop_widgets.widgets.base_widget import BaseWidget
from desktop_widgets.widgets.painted import Painted

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

WATCH_MS = 10_000           # how often Steam's files are checked for changes
PICTURES_MS = 400           # how often new pictures are looked for, while some are on their way
AWAY_MS = 8000              # an open game closes when the pointer has been away this long


def _open(link: str) -> None:
    try:
        os.startfile(link)
    except OSError:
        pass


class _SteamCard(Painted, BaseWidget):
    KIND = "steam"
    KEY = ""                    # its block in the data

    def __init__(self, mgr: "Manager") -> None:
        self._lifts: dict = {}
        self._scene = None
        self._found = steam.steam_path() is not None
        self._read()
        super().__init__(mgr)
        blk = self._home_block()
        self.place(blk.get("x", 140), blk.get("y", 140))
        self.win.after(WATCH_MS, self._watch)

    def _home_block(self) -> dict:
        return self.mgr.data.setdefault(self.KEY, {})

    @property
    def _natural_h(self) -> int:
        return cards.H

    def _read(self) -> None:
        """Look at Steam's files."""

    def _changed(self) -> bool:
        """Steam's files are different from the last time."""
        return False

    def _watch(self) -> None:
        try:
            if not self.win.winfo_exists():
                return
            if not self._mode and self._changed():
                self._read()
                self.redraw()
        except tk.TclError:
            return
        except Exception as exc:                    # never let Steam's files stop the widget
            print(f"[steam] {exc}")
        self.win.after(WATCH_MS, self._watch)

    def _on_press_extra(self, _e) -> None:
        self._mode = self._mode or "drag"           # also from what only lights up

    def _on_cursor(self, e) -> None:
        if self._mode:
            return
        spot = self._hit(e.x, e.y) or {}
        self.cv.config(cursor="hand2" if "click" in spot else "arrow")
        self._point_at(spot.get("key"))

    def _on_leave(self, _e=None) -> None:
        if not self._mode:
            self._light(None)

    def _spot(self, key, x, y, w, h, click=None, right=None) -> None:
        spot = {"x1": x, "y1": y, "x2": x + w, "y2": y + h, "key": key}
        if click:
            spot["click"] = click
        if right:
            spot["right"] = right
        self._spots.append(spot)

    def _game_menu(self, game) -> None:
        self.mgr.popup([
            (f"Play {cards.neat(game['name'])}", "play", lambda: _open(steam.launch_url(game["appid"]))),
            ("Show in Steam", "game", lambda: _open(f"steam://nav/games/details/{game['appid']}")),
            None, *self.mgr.widget_menu_items(self)])

    def destroy(self) -> None:
        self._stop_waiting()
        super().destroy()


class AwardsWidget(_SteamCard):
    LOOK, KEY = "achievements", "steam_awards"

    def __init__(self, mgr: "Manager") -> None:
        self._p = motion.Spring(0.0, stiffness=230, damping=1.0)        # closed 0 … 1 open
        self._offset = motion.Spring(0.0, stiffness=300, damping=1.0)   # rows scrolled
        self._which = 0
        self._seen = -1                         # the pictures that were there while drawing
        super().__init__(mgr)
        self.cv.bind("<MouseWheel>", self._wheel)
        self.win.after(PICTURES_MS, self._pictures)

    def _read(self) -> None:
        open_game = self._games[self._which]["appid"] if self.opened else None
        installed = steam.games()
        self._games = steam_awards.recent(installed)
        self._waiting = sum(g.get("update", False) for g in installed)
        self._stamp = steam.stamp(), steam_awards.stamp(self._games)
        places = [g["appid"] for g in self._games]
        if open_game in places:                 # stay with the game that is open
            self._which = places.index(open_game)
        else:
            self._which, self.opened = 0, False
            self._p.snap(0.0)

    def _changed(self) -> bool:
        return self._stamp != (steam.stamp(), steam_awards.stamp(self._games))

    def _pictures(self) -> None:
        """Draw again when small pictures have arrived."""
        try:
            if not self.win.winfo_exists():
                return
            if self._seen != steam_awards.version and self._frame_job is None:
                self._paint()
            self.win.after(PICTURES_MS, self._pictures)
        except tk.TclError:
            pass

    # ── Drawing ────────────────────────────────────────────

    def _springs(self) -> list:
        return [self._p, self._offset]

    def _picture(self, base):
        self._seen = steam_awards.version
        return self._scene.draw(base, self._p.value, self._which, self._offset.value, self._lift)

    def _draw(self) -> None:
        if not self._games:
            self.paint_empty("game", "No achievements yet" if self._found else "Steam not found",
                             "Play a Steam game that has them." if self._found else
                             "Install Steam and sign in once to see your games here.")
            return
        self._scene = cards.Awards(self._games, self._waiting, self._theme(), self.W, self.k)
        self._offset.target = min(self._offset.target, self._furthest())
        self._start_picture()
        self._place_spots()
        self._paint()

    def _furthest(self) -> int:
        return max(0, len(self._scene.rows(self._which)) - cards.ROWS)

    def _place_spots(self) -> None:
        self._spots, scene, w = [], self._scene, self.W - 2 * cards.SIDE
        if self.opened:
            self._spot("back", 0, 0, self.W, cards.ROWS_Y - 6, self.close,
                       lambda: self._game_menu(self._games[self._which]))
        else:
            for i, (cx, _cy) in enumerate(scene.spots):
                self._spot(("game", i), cx - scene.slot / 2, 10, scene.slot - 0.1, 106, lambda i=i: self.open(i),
                           lambda i=i: self._game_menu(self._games[i]))
            if scene.next_game is not None:
                self._spot("next", cards.SIDE, cards.CARD_Y, w, cards.ROW_H, lambda: self.open(scene.next_game),
                           lambda: self._game_menu(self._games[scene.next_game]))
        if self._waiting:
            self._spot("foot", 0, cards.FOOT_Y - 12, 190, 26, lambda: _open("steam://open/downloads"))

    # ── Opening a game ─────────────────────────────────────

    def open(self, which: int) -> None:
        if 0 <= which < len(self._games):
            self._which, self.opened = which, True
            self._offset.snap(0.0)
            self._go(1.0)

    def close(self) -> None:
        if self.opened:
            self.opened = False
            self._go(0.0)

    def _go(self, target: float) -> None:
        self._stop_waiting()
        self._lifts.clear()
        self._p.target = target
        self._place_spots()
        self._wake()

    def _on_leave(self, e=None) -> None:
        super()._on_leave(e)
        if self.opened and self._close_job is None and not self._mode:
            self._close_after(AWAY_MS, away=True)

    def _wheel(self, e):
        if not self.opened or self._mode or not e.delta:
            return None
        to = max(0, min(self._furthest(), self._offset.target + (-1 if e.delta > 0 else 1)))
        if to != self._offset.target:
            self._offset.target = to
            self._wake()
        return "break"


class PlaytimeWidget(_SteamCard):
    LOOK, KEY = "playtime", "steam_time"

    def __init__(self, mgr: "Manager") -> None:
        self._p = motion.Spring(1.0, stiffness=210, damping=1.0)        # the bars, from the week before
        self._before = None
        self._back = 0                          # weeks ago
        super().__init__(mgr)
        self.cv.bind("<MouseWheel>", self._wheel)

    def _read(self) -> None:
        import datetime
        self._stamp, self._day = steam_time.stamp(), datetime.date.today()
        self._running = steam_time.running_app()
        self._played = steam_time.sessions(running=self._running)
        self._names = {g["appid"]: g["name"] for g in steam.games()}

    def _changed(self) -> bool:
        import datetime
        return bool(self._running) or steam_time.running_app() != self._running or \
            datetime.date.today() != self._day or steam_time.stamp() != self._stamp

    def _springs(self) -> list:
        return [self._p]

    def _pointed(self) -> int | None:
        """The day the pointer is on."""
        return next((key[1] for key, s in self._lifts.items() if s.target and isinstance(key, tuple)), None)

    def _picture(self, base):
        return self._scene.draw(base, self._pointed(), self._lift, self._before, self._p.value)

    def _draw(self) -> None:
        if not self._played:
            self.paint_empty("game", "Nothing played yet" if self._found else "Steam not found",
                             "Your hours show up here after your first Steam game." if self._found else
                             "Install Steam and sign in once to see your hours here.")
            return
        most = steam_time.weeks_back(self._played)
        self._back = min(self._back, most)
        self._scene = cards.Week(steam_time.week(self._played, self._back), self._names, self._back, self._back < most,
                                 self._theme(), self.W, self.k)
        self._start_picture()
        self._spot("chevron_left", self.W - 70, 12, 29, 32, lambda: self.turn(1))
        self._spot("chevron_right", self.W - 40, 12, 32, 32, lambda: self.turn(-1))
        for i in range(7):
            self._spot(("day", i), self._scene.column(i) - self._scene.slot / 2, cards.BAR_TOP - 14,
                       self._scene.slot - 0.1, cards.DAY_Y + 8 - cards.BAR_TOP + 14)
        self._paint()

    def turn(self, by: int) -> None:
        """Show an earlier (1) or later (-1) week."""
        to = max(0, min(steam_time.weeks_back(self._played), self._back + by))
        if to == self._back or self._scene is None:
            return
        old, p = self._scene.parts, self._p.value       # start from where the bars are right now
        self._before = old if self._before is None else [a + (b - a) * p for a, b in zip(self._before, old)]
        self._back = to
        self._p.snap(0.0)
        self._p.target = 1.0
        self.redraw()
        self._wake()

    def _wheel(self, e):
        if self._mode or not e.delta or self._scene is None:
            return None
        self.turn(1 if e.delta < 0 else -1)
        return "break"
