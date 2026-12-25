"""steam_cards.py — The pictures of Steam's Achievements and Playtime types.

Awards: a ring for each of the games played last; clicking one opens what to go
for next in that game. Week: a bar for each day, with the games of that week
below. Both draw onto a piece of glass and know nothing of windows, so Add
widget uses them too. Sizes are in design units, times k.
"""
from __future__ import annotations

import datetime
import math

from PIL import Image, ImageDraw, ImageOps

from desktop_widgets import theme as th
from desktop_widgets.services import steam, steam_awards
from desktop_widgets.theme import PAD, is_light
from desktop_widgets.ui import piles
from desktop_widgets.ui.piles import _Cache, _glyph, _mix, _put, _rounded, _text, _turned
from desktop_widgets.ui.tiles import _rgb

H = 220                     # both, open and closed
SIDE = 14
RING = 35                   # closed: the size of a ring (to its outer edge)
RING_Y = 52
SMALL, SMALL_X, SMALL_Y = 25, SIDE + 26, 42                 # the ring of the game that is open
ROW_H, ROW_GAP, ROWS_Y = 51, 5, 80
ROWS = 2
CARD_Y = 128                # closed: what to go for next
FOOT_Y = 203
BAR_W, BAR_TOP, BAR_BASE, DAY_Y = 26, 79, 142, 156          # the week
APPS_Y, COVER_W, COVER_H = 171, 24, 36

_art = _Cache(120)


def as_app(game: dict) -> dict:
    return {"name": game["name"], "path": steam.launch_url(game["appid"])}


def neat(name: str) -> str:
    """Names in capitals only are written like the others."""
    return name.title() if name.isupper() and len(name) > 4 else name


def span(seconds: float, short: bool = False) -> str:
    """"3 h 12 min", "45 min"; short: "3 h"."""
    minutes = round(seconds / 60)
    if minutes < 60:
        return f"{minutes} min"
    hours, rest = divmod(minutes, 60)
    if short:
        return f"{seconds / 3600:.1f}".rstrip("0").rstrip(".") + " h" if hours < 10 else f"{round(seconds / 3600)} h"
    return f"{hours} h {rest} min" if rest else f"{hours} h"


class _Card:
    """What both share: words, glyphs and light panels, in design units."""

    def __init__(self, t, w, k):
        self.t, self.W, self.k = t, w, k

    def words(self, out, x, y, value, size, color=None, semi=False, room=0, anchor="l", alpha=1.0):
        image = _text(value, size * self.k, color or self.t.txt, semi, room * self.k)
        x = x * self.k - {"l": 1, "m": image.width / 2, "r": image.width - 1}[anchor]
        _put(out, image, x, y * self.k - image.height / 2, alpha)
        return image.width / self.k

    def glyph(self, out, x, y, name, size, color=None, alpha=1.0):
        image = _glyph(name, size * self.k, color or self.t.txt2)
        _put(out, image, x * self.k - image.width / 2, y * self.k - image.height / 2, alpha)

    def panel(self, out, x, y, w, h, r=11, hover=0.0, alpha=1.0):
        size = (round(w * self.k), round(h * self.k))
        level = _mix(95, 140, hover) if is_light(self.t) else _mix(20, 36, hover)
        face = Image.new("RGBA", size, (255, 255, 255, 0))
        face.putalpha(_rounded(size, r * self.k).point(lambda a: round(a * level / 255)))
        _put(out, face, x * self.k, y * self.k, alpha)

    def fill(self, out, x, y, w, h, r, color, alpha=1.0):
        size = (max(1, round(w * self.k)), max(1, round(h * self.k)))
        face = Image.new("RGBA", size, _rgb(color) + (0,))
        face.putalpha(_rounded(size, min(r * self.k, size[0] / 2, size[1] / 2)))
        _put(out, face, x * self.k, y * self.k, alpha)


# ── Achievements ───────────────────────────────────────────

def _ring(game, r: int, t, k) -> Image.Image:
    """A cover in a circle, with how far you are around it."""
    awards = game["awards"]
    part = awards["done"] / awards["total"]

    def make():
        n, size, wide = 4, 2 * r + 2, 5.2 * k
        mask, box, w = Image.new("L", (size * n, size * n)), (n, n, (size - 1) * n, (size - 1) * n), round(wide * n)
        d = ImageDraw.Draw(mask)
        d.ellipse(box, outline=255, width=w)
        out = Image.new("RGBA", (size, size), ((0, 0, 0) if is_light(t) else (255, 255, 255)) + (0,))
        out.putalpha(mask.reduce(n).point(lambda a: a * (30 if is_light(t) else 36) // 255))
        if part:
            mask = Image.new("L", mask.size)
            d, mid = ImageDraw.Draw(mask), size * n / 2
            d.arc(box, -90, -90 + 360 * part, fill=255, width=w)
            for angle in (-90, -90 + 360 * part):           # round ends
                x, y = (mid + f(math.radians(angle)) * (mid - n - w / 2) for f in (math.cos, math.sin))
                d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=255)
            line = Image.new("RGBA", out.size, _rgb(t.ok if part == 1 else t.accent) + (0,))
            line.putalpha(mask.reduce(n))
            out.alpha_composite(line)
        inner = round(size - 2 * wide - 5 * k)
        face = piles.cover(as_app(game), 2 * inner, 3 * inner, t, k, name=False)
        face = ImageOps.fit(face, (inner, inner), Image.Resampling.LANCZOS, centering=(0.5, 0.3)).convert("RGBA")
        face.putalpha(_rounded((inner, inner), inner / 2))
        out.alpha_composite(face, ((size - inner) // 2,) * 2)
        return out
    return _art.get_or(("ring", game["appid"], game["name"], awards["done"], awards["total"], r, t.bg, k), make)


def _picture(award, size: int, k) -> Image.Image | None:
    """The small picture of an achievement; None while it is on its way."""
    path = steam_awards.picture(award["image"])
    if path is None:
        return None

    def make():
        try:
            with Image.open(path) as source:
                face = source.convert("RGB").resize((size, size), Image.Resampling.LANCZOS)
        except (OSError, ValueError, Image.DecompressionBombError):
            return None
        face = piles._solid(face).convert("RGBA")
        face.alpha_composite(piles._edge((size, size), 7 * k))
        face.putalpha(_rounded((size, size), 7 * k))
        return face
    return _art.get_or(("award", path, size), make)


class Awards(_Card):
    """games: [{appid, name, awards: {done, total, todo, got}}]; waiting: games
    with an update."""

    def __init__(self, games, waiting, t, w, k):
        super().__init__(t, w, k)
        self.games, self.waiting = games, waiting
        slot = (w - 2 * SIDE) / 4
        left = SIDE + slot * (4 - len(games)) / 2
        self.spots = [(left + slot * (i + 0.5), RING_Y) for i in range(len(games))]
        self.slot = slot
        self.next_game = next((i for i, g in enumerate(games) if g["awards"]["todo"]), None)

    def rows(self, which) -> list[dict]:
        """What an open game shows: what is left, or the rarest you have."""
        awards = self.games[which]["awards"]
        return awards["todo"] or awards["got"]

    def draw(self, out, p=0.0, which=0, offset=0.0, hover=lambda key: 0.0):
        """Onto glass. p: 0 closed … 1 open; which: the open game; offset: rows scrolled."""
        p, k = max(0.0, min(1.0, p)), self.k
        shut, seen = max(0.0, 1 - p * 2.4), max(0.0, (p - 0.35) / 0.65)
        big = round(RING * k)
        for i, game in enumerate(self.games):
            on, (cx, cy) = i == which and p > 0, self.spots[i]
            up = hover(("game", i))
            scale = 1 + 0.05 * up
            if on:
                cx, cy, scale = _mix(cx, SMALL_X, p), _mix(cy, SMALL_Y, p), _mix(scale, SMALL / RING, p)
            _turned(out, _ring(game, big, self.t, k), cx * k, cy * k, scale, 0, 1.0 if on else shut)
            awards = game["awards"]
            self.words(out, self.spots[i][0], 104, f"{awards['done']} / {awards['total']}", 12, semi=True, anchor="m",
                       alpha=shut)
        if shut:
            self._next(out, hover("next"), shut)
        if seen and which < len(self.games):
            self._opened(out, which, offset, seen)
        self._foot(out, hover("foot"))
        return out

    def _next(self, out, hover, alpha) -> None:
        w = self.W - 2 * SIDE
        self.panel(out, SIDE, CARD_Y, w, ROW_H, hover=hover, alpha=alpha)
        if self.next_game is None:
            self.glyph(out, SIDE + 26, CARD_Y + ROW_H / 2, "check", 16, self.t.ok, alpha)
            self.words(out, SIDE + 52, CARD_Y + 17, "All done", 13, semi=True, alpha=alpha)
            self.words(out, SIDE + 52, CARD_Y + 35, "You have every achievement in these games", 12, self.t.txt2, room=w - 62, alpha=alpha)
            return
        game = self.games[self.next_game]
        self._award(out, SIDE, CARD_Y, game["awards"]["todo"][0], "Next up", alpha, neat(game["name"]))

    def _award(self, out, x, y, award, right, alpha, game="") -> None:
        k, w, size = self.k, self.W - 2 * SIDE, 36
        image = _picture(award, round(size * k), k)
        if image is None:
            self.panel(out, x + 8, y + 7.5, size, size, 7, alpha=alpha)
            self.glyph(out, x + 8 + size / 2, y + ROW_H / 2, "game", 14, alpha=alpha)
        else:
            _put(out, image, (x + 8) * k, (y + 7.5) * k, alpha)
        used = self.words(out, x + w - 10, y + 17, right, 11, self.t.txt2, anchor="r", alpha=alpha) if right else 0
        self.words(out, x + 53, y + 17, award["name"], 13, semi=True, room=w - 70 - used, alpha=alpha)
        text = " · ".join(filter(None, (game, award["text"])))
        self.words(out, x + 53, y + 35, text, 12, self.t.txt2, room=w - 64, alpha=alpha)

    def _opened(self, out, which, offset, seen) -> None:
        game, k = self.games[which], self.k
        awards, x = game["awards"], SMALL_X + SMALL + 14
        done, total = awards["done"], awards["total"]
        self.words(out, x, 33, neat(game["name"]), 15, semi=True, room=self.W - x - 40, alpha=seen)
        self.words(out, x, 53, f"All {total} achievements · your rarest" if done == total else
                   f"{done} of {total} · {total - done} to go", 12, self.t.txt2, alpha=seen)
        self.glyph(out, self.W - 24, 33, "close", 10, alpha=seen)
        rows, step = self.rows(which), ROW_H + ROW_GAP
        if not rows:
            self.words(out, self.W / 2, ROWS_Y + ROW_H, "Steam has no details about these yet", 12, self.t.txt2,
                       anchor="m", alpha=seen)
            return
        top, tall = round(ROWS_Y * k), round((ROWS * step - ROW_GAP) * k)
        part = out.crop((0, top, out.width, top + tall))    # rows only show between these lines
        for i, award in enumerate(rows):
            y = (i - offset) * step
            if -ROW_H < y < ROWS * step:
                self.panel(part, SIDE, y, self.W - 2 * SIDE, ROW_H, alpha=seen)
                rate = award["rate"]
                right = f"{award['now']:.0f} of {award['goal']:.0f}" if award["goal"] > 1 and award["now"] < award["goal"] \
                    and not award["at"] else (f"{rate:.0f}% have it" if rate >= 1 else "Under 1% have it") if rate else ""
                self._award(part, SIDE, y, award, right, seen)
        out.paste(part, (0, top))
        if len(rows) > ROWS:
            size = (ROWS * step - ROW_GAP) * ROWS / len(rows)
            y = ROWS_Y + (ROWS * step - ROW_GAP - size) * offset / (len(rows) - ROWS)
            self.fill(out, self.W - 8, y, 3, size, 1.5, self.t.txt, 0.35 * seen)

    def _foot(self, out, hover) -> None:
        n = self.waiting
        color = self.t.txt if hover > 0.5 and n else self.t.txt2
        self.glyph(out, SIDE + 9, FOOT_Y, "sync" if n else "check", 11, color)
        self.words(out, SIDE + 22, FOOT_Y, f"{n} update{'' if n == 1 else 's'} waiting" if n else "Every game is up to date", 12, color)


# ── Playtime ───────────────────────────────────────────────

class Week(_Card):
    """days: seven of steam_time.week(); names: {appid: name}; back: how many
    weeks ago; more: there is something before it."""

    def __init__(self, days, names, back, more, t, w, k):
        super().__init__(t, w, k)
        self.days, self.names, self.back, self.more = days, names, back, more
        self.slot = (w - 2 * SIDE) / 7
        most = max([d["seconds"] for d in days] + [3600])   # an hour or less never fills the picture
        self.parts = [d["seconds"] / most for d in days]

    def column(self, i) -> float:
        return SIDE + self.slot * (i + 0.5)

    def shown(self, day: int | None) -> list[tuple]:
        """[(appid or "", name, seconds)]: three at most, the rest together."""
        total: dict = {}
        for d in self.days if day is None else [self.days[day]]:
            for app, seconds in d["apps"].items():
                app = app if app in self.names else ""
                total[app] = total.get(app, 0) + seconds
        known = sorted(((a, neat(self.names[a]), s) for a, s in total.items() if a), key=lambda x: -x[2])
        keep = 2 if len(known) > 3 or "" in total else 3
        rest = sum(s for _a, _n, s in known[keep:]) + total.get("", 0)
        return known[:keep] + ([("", "Other games", rest)] if rest else [])

    def title(self, day: int | None) -> str:
        from desktop_widgets.widgets.today_widget import date_text
        if day is not None:
            left = (datetime.date.today() - self.days[day]["date"]).days
            return {0: "Today", 1: "Yesterday"}.get(left) or date_text(_noon(self.days[day]["date"]))
        if not self.back:
            return "Last 7 days"
        return " – ".join(date_text(_noon(self.days[i]["date"])).split(" ", 1)[1] for i in (0, 6))

    def draw(self, out, day: int | None = None, hover=lambda key: 0.0, before=None, p=1.0):
        """Onto glass. day: the one pointed at; before: the heights the bars come
        from, p: how far they are."""
        from desktop_widgets.widgets.today_widget import day_name
        t, seconds = self.t, sum(d["seconds"] for d in self.days) if day is None else self.days[day]["seconds"]
        self.words(out, SIDE + 2, 27, span(seconds) if seconds else "Not played", 19, semi=True, room=self.W - 100)
        self.words(out, SIDE + 2, 50, self.title(day), 12, t.txt2, room=self.W - 100)
        for x, name, on in ((self.W - 56, "chevron_left", self.more), (self.W - 26, "chevron_right", self.back > 0)):
            if self.more or self.back:
                up = hover(name) if on else 0
                self.panel(out, x - 12, 16, 24, 24, 7, up)
                self.glyph(out, x, 28, name, 10, t.txt if on else t.txt2, 1.0 if on else 0.35)
        top = max(range(7), key=lambda i: self.days[i]["seconds"])
        for i, d in enumerate(self.days):
            x, part = self.column(i), self.parts[i]
            if before is not None:
                part = _mix(before[i], part, p)
            tall = max(3.0, part * (BAR_BASE - BAR_TOP))
            now = d["date"] == datetime.date.today()
            faded = 1.0 if day in (None, i) else 0.45
            if part * (BAR_BASE - BAR_TOP) < 1:
                self.fill(out, x - BAR_W / 2, BAR_BASE - 3, BAR_W, 3, 1.5, t.txt, 0.16)
            else:
                self.fill(out, x - BAR_W / 2, BAR_BASE - tall, BAR_W, tall, 4, t.accent, faded)
            if d["seconds"] and (i == top if day is None else i == day) and (before is None or p > 0.6):
                self.words(out, x, BAR_BASE - tall - 9, span(d["seconds"], short=True), 11, t.txt, anchor="m")
            self.words(out, x, DAY_Y, day_name(_noon(d["date"])), 11, t.txt if now or day == i else t.txt2, now, anchor="m")
        self._apps(out, day)
        return out

    def _apps(self, out, day) -> None:
        k, shown = self.k, self.shown(day)
        if not shown:
            self.words(out, self.W / 2, APPS_Y + COVER_H / 2, "No Steam games" + (" on this day" if day is not None else
                       " in these days"), 12, self.t.txt2, anchor="m")
            return
        equal, frame = (self.W - 2 * SIDE) / len(shown), COVER_W + 20
        needs = [frame + max(_text(name, 12 * k, self.t.txt, True).width, _text(span(s), 11 * k, self.t.txt2).width) / k
                 for _a, name, s in shown]
        long = sum(n > equal for n in needs)                # short names leave their room to the long ones
        spare = (self.W - 2 * SIDE - sum(n for n in needs if n <= equal)) / max(1, long)
        x = SIDE + 2
        for (app, name, seconds), need in zip(shown, needs):
            wide = equal if not long else spare if need > equal else need
            size = (round(COVER_W * k), round(COVER_H * k))
            if app:
                face = piles.cover(as_app({"appid": app, "name": name}), *size, self.t, k, name=False).convert("RGBA")
                face.alpha_composite(piles._edge(size, 5 * k))
                face.putalpha(_rounded(size, 5 * k))
                _put(out, face, x * k, APPS_Y * k)
            else:
                self.panel(out, x, APPS_Y, COVER_W, COVER_H, 5)
                self.glyph(out, x + COVER_W / 2, APPS_Y + COVER_H / 2, "more", 11)
            self.words(out, x + COVER_W + 8, APPS_Y + 10, name, 12, semi=True, room=wide - COVER_W - 16)
            self.words(out, x + COVER_W + 8, APPS_Y + 27, span(seconds), 11, self.t.txt2, room=wide - COVER_W - 16)
            x += wide


def _noon(date) -> datetime.datetime:
    return datetime.datetime.combine(date, datetime.time(12))


# ── For Add widget, without Steam ──────────────────────────

def sample_games() -> list[dict]:
    def award(name, text):
        return {"name": name, "text": text, "image": "", "rate": 24.0, "now": 0, "goal": 0, "at": 0}
    todo = [award("Night Owl", "Finish a race after midnight."), award("Collector", "Find 20 hidden items.")]
    return [{"appid": f"sample{i}", "name": name, "awards": {"done": a, "total": b, "todo": todo if a < b else [], "got": []}}
            for i, (name, a, b) in enumerate((("Racing", 31, 40), ("Space", 24, 24), ("Farming", 12, 50), ("Puzzle", 18, 30)))]


def sample_week() -> tuple:
    hours = (0.8, 0, 1.6, 1.1, 0, 2.9, 2.2)
    today = datetime.date.today()
    days = [{"date": today - datetime.timedelta(days=6 - i), "seconds": h * 3600,
             "apps": {"sample0": h * 2300, "sample1": h * 1300} if h else {}} for i, h in enumerate(hours)]
    return days, {"sample0": "Racing", "sample1": "Space"}
