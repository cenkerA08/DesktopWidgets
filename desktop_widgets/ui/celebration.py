"""New Year greeting: fireworks over the desktop that write the year in sparks.

Drawn in windows with real transparency (layered.py), so there is no dark
backdrop: the light falls straight on the wallpaper. A rocket for every digit
goes up, their sparks fly together into the year, the greeting appears under it
with fireworks all around, and in the end the year falls down as sparks.

Shown once per new year: the first time the app runs from 6 pm on New Year's
Eve on (through January), also if it was already running at 6 pm. It waits
while a full-screen app such as a game is in front. A click on it or Esc closes it.

Smoothness: frames are drawn on a background thread, smaller than the screen
(Pillow does the heavy work outside Python's lock). Everything follows the real
clock: a slow frame is skipped, it never drags.
"""
from __future__ import annotations

import math
import os
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFilter, ImageFont

from desktop_widgets import config

FPS = 60                        # at most
STRIPS = max(2, min(8, (os.cpu_count() or 4) // 2))      # parts of a frame that are enlarged at the same time
TRAIL = 0.16                    # seconds a trail glows after
FORMED, FALLS, END = 3.0, 13.0, 15.6        # the year is there, falls down, and all is over (s)
SMOOTH = ImageFilter.Kernel((3, 3), (1, 2, 1, 2, 5, 2, 1, 2, 1))
CLOSING = 0.35                  # closed by hand
CHECK_MS = 60_000               # while running: is it time yet?
TITLE = "Happy New Year"
MESSAGE = "I wish you all a happy new year and thank you for using DesktopWidgets."
# What a spark starts as and what it turns into; the first is gold
COLORS = (((255, 214, 130), (255, 120, 50)), ((255, 140, 185), (255, 50, 105)), ((135, 205, 255), (80, 110, 255)),
          ((165, 255, 205), (40, 200, 150)), ((220, 180, 255), (150, 85, 255)), ((255, 245, 225), (255, 180, 80)))


def new_year_due(now: datetime | None = None) -> int | None:
    """The year to celebrate: from 6 pm on New Year's Eve through January."""
    now = now or datetime.now()
    if now.month == 12 and now.day == 31 and now.hour >= 18:
        return now.year + 1
    if now.month == 1:
        return now.year
    return None


def _fullscreen_app_in_front() -> bool:
    """A game or video in full screen: don't jump in front of it."""
    try:
        import ctypes, ctypes.wintypes as wt
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, name, 64)
        if name.value in ("Progman", "WorkerW", "Shell_TrayWnd"):
            return False                        # the desktop itself
        rect = wt.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        monitor = user32.MonitorFromWindow(hwnd, 2)

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]
        info = MONITORINFO(ctypes.sizeof(MONITORINFO))
        user32.GetMonitorInfoW(monitor, ctypes.byref(info))
        m = info.rcMonitor
        return (rect.left <= m.left and rect.top <= m.top and rect.right >= m.right and rect.bottom >= m.bottom)
    except Exception:
        return False


def maybe_celebrate(mgr, now: datetime | None = None, force: bool = False) -> bool:
    """Show the greeting if it is New Year and this user has not seen it yet."""
    year = new_year_due(now)
    if force:
        today = datetime.now()
        year = year or (today.year + (1 if today.month == 12 else 0))
    if not year:
        return False
    seen = mgr.data.setdefault("celebrations", {})
    if not force and seen.get("new_year") == year:
        return False
    if new_year_due(now):
        seen["new_year"] = year
    else:                               # a preview before the time doesn't count
        seen.pop("new_year", None)
    config.save(mgr.data)
    Fireworks(mgr, year)
    return True


def watch(mgr, busy=lambda: False) -> None:
    """Keep checking while the app runs, so 6 pm on New Year's Eve is noticed
    without a restart. busy(): another screen is open, try again later."""
    def check():
        try:
            year = new_year_due()
            seen = mgr.data.get("celebrations", {}).get("new_year")
            if year and seen != year and not busy() and not _fullscreen_app_in_front():
                maybe_celebrate(mgr)
        except Exception as exc:
            print(f"[celebration] {exc}")
        mgr.root.after(CHECK_MS, check)
    check()


def _font(name, size):
    for candidate in (name, "segoeui.ttf"):
        try:
            return ImageFont.truetype(candidate, int(size))
        except OSError:
            continue
    return ImageFont.load_default()


def _soft(value: float) -> float:
    """0 to 1 with soft ends."""
    t = max(0.0, min(1.0, value))
    return t * t * (3 - 2 * t)


def _mix(a, b, t: float) -> tuple:
    return tuple(x + (y - x) * t for x, y in zip(a, b))


# ── The year and the message ───────────────────────────────

class _Writing:
    """Everything that is read: the year in sparks and the greeting under it.
    Pictures at full sharpness, each shown in a small window of its own."""

    def __init__(self, w: int, h: int, scale: float, year: int, light: bool = False):
        s, text = scale, str(year)
        rnd = random.Random(year)
        font = _font("segoeuib.ttf", 300 * s)
        mid = w / 2, h * 0.40
        box = font.getbbox(text, anchor="mm")
        room = round(60 * s)
        self.at = round(mid[0] + box[0]) - room, round(mid[1] + box[1]) - room
        size = round(box[2] - box[0]) + 2 * room, round(box[3] - box[1]) + 2 * room
        mask = Image.new("L", size)
        centre = mid[0] - self.at[0], mid[1] - self.at[1]
        ImageDraw.Draw(mask).text(centre, text, font=font, fill=255, anchor="mm")

        # Spots in the letters: a few fly in as sparks, all of them make the sharp picture
        inside, rim = mask.load(), mask.filter(ImageFilter.FIND_EDGES).load()
        amount = round(sum(mask.resize((size[0] // 4, size[1] // 4)).histogram()[128:]) * 16 / (15 * s * s))
        spots = []
        while len(spots) < amount:
            x, y = rnd.uniform(room, size[0] - room), rnd.uniform(room, size[1] - room)
            if inside[int(x), int(y)] > 128:
                spots.append((x, y))
        edge = [(x, y) for y in range(room, size[1] - room) for x in range(room, size[0] - room) if rim[x, y] > 70]
        outline = rnd.sample(edge, min(len(edge), amount // 4))
        chosen = rnd.sample(spots, min(len(spots), 900)) + rnd.sample(outline, min(len(outline), 500))
        self.targets = [(self.at[0] + x, self.at[1] + y) for x, y in chosen]
        step = font.getlength(text) / len(text)
        self.starts = [mid[0] + (i - (len(text) - 1) / 2) * step for i in range(len(text))]
        self.top = self.at[1] + room

        # Three layers: one that stays, and two that twinkle in turn
        shade = mask.resize((size[0] // 4, size[1] // 4)).filter(ImageFilter.GaussianBlur(5 * s)).resize(size)
        base = Image.new("RGBA", size)
        base.putalpha(shade.point(lambda v: v * (40 if light else 170) // 255))
        halo = Image.new("RGBA", size, (255, 176, 70, 0))
        halo.putalpha(mask.reduce(4).filter(ImageFilter.GaussianBlur(3.2 * s)).resize(size).point(lambda v: v * 120 // 255))
        base.alpha_composite(halo)
        warm = Image.linear_gradient("L").resize(size)
        warm = Image.merge("RGBA", (warm.point(lambda v: 255), warm.point(lambda v: 205 - v * 60 // 255),
                                    warm.point(lambda v: 110 - v * 70 // 255), mask.point(lambda v: v * 150 // 255)))
        base.alpha_composite(warm)
        base.alpha_composite(self._dots(size, outline, rnd, 1.0, 2.0))
        self.layers = [base] + [self._dots(size, spots[i::2], rnd, 0.7, 2.3) for i in (0, 1)]
        self.words, self.words_at = self._greeting(w, self.at[1] + size[1] - room + round(56 * s), s, light)

    @staticmethod
    def _dots(size, spots, rnd, small: float, large: float) -> Image.Image:
        """Little lights with a glow, from amber to nearly white."""
        n, scale = 2, size[1] / 330
        ink = Image.new("RGB", (size[0] * n, size[1] * n), (255, 205, 120))
        alpha = Image.new("L", ink.size)
        d, a = ImageDraw.Draw(ink), ImageDraw.Draw(alpha)
        for x, y in spots:
            k = rnd.random()
            r = (small + (large - small) * k ** 4) * n * scale
            colour = tuple(round(v) for v in _mix((255, 178, 74), (255, 246, 218), k))
            box = x * n - r, y * n - r, x * n + r, y * n + r
            d.ellipse((box[0] - 2, box[1] - 2, box[2] + 2, box[3] + 2), fill=colour)
            a.ellipse(box, fill=round(140 + 115 * k))
        alpha = alpha.reduce(n)
        glow = alpha.filter(ImageFilter.GaussianBlur(3.5 * scale)).point(lambda v: min(255, v * 2 // 3))
        out = Image.new("RGBA", size, (255, 196, 105, 0))
        out.putalpha(glow)
        sharp = ink.reduce(n).convert("RGBA")
        sharp.putalpha(alpha)
        out.alpha_composite(sharp)
        return out

    @staticmethod
    def _greeting(w: int, y: int, s: float, light: bool):
        big, small = _font("seguisb.ttf", 44 * s), _font("seguisb.ttf", 20 * s)
        room = round(50 * s)
        size = round(max(big.getlength(TITLE), small.getlength(MESSAGE))) + 2 * room, round(100 * s) + 2 * room
        letters = Image.new("L", size)
        d = ImageDraw.Draw(letters)
        d.text((size[0] / 2, room + 24 * s), TITLE, font=big, fill=255, anchor="mm")
        d.text((size[0] / 2, room + 76 * s), MESSAGE, font=small, fill=245, anchor="mm")
        # Readable on any wallpaper: a wide soft shade, and a close one along the letters
        wide = letters.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(16 * s))
        near = letters.filter(ImageFilter.GaussianBlur(3 * s))
        shade = ImageChops.lighter(wide.point(lambda v: min(150, round(v * 1.5))), near.point(lambda v: min(190, v * 2)))
        ink, paper = ((27, 31, 38), (255, 255, 255)) if light else ((255, 255, 255), (0, 0, 0))
        out = Image.new("RGBA", size, (*paper, 0))
        out.putalpha(shade)
        front = Image.new("RGBA", size, (*ink, 0))
        front.putalpha(letters)
        out.alpha_composite(front)
        return out, (round((w - size[0]) / 2), y - room)


# ── Fireworks ──────────────────────────────────────────────

class _Rocket:
    """Goes up and slows down; `then` is what it becomes."""

    def __init__(self, at: float, x0: float, x: float, floor: float, y: float, then, flight: float = 1.0):
        self.at, self.x0, self.x, self.floor, self.y, self.then, self.flight = at, x0, x, floor, y, then, flight
        self.last = x0, floor

    def spot(self, t: float) -> tuple:
        p = max(0.0, min(1.0, (t - self.at) / self.flight))
        up = 1 - (1 - p) ** 2
        return self.x0 + (self.x - self.x0) * p, self.floor + (self.y - self.floor) * up


class _Burst:
    """One shell. Where its sparks are follows from the time alone, so a slow
    frame changes nothing about the movement."""

    KINDS = {   # sparks, speed, air resistance, fall, shortest and longest life (s)
        "flower": (190, 450, 2.2, 45, 1.3, 2.0),
        "willow": (150, 350, 1.8, 95, 2.2, 3.3),
        "ring": (80, 380, 2.2, 40, 1.1, 1.5),
    }

    def __init__(self, at: float, x: float, y: float, kind: str, colours: tuple, size: float, unit: float, rnd,
                 light: bool = False):
        count, speed, self.drag, fall, short, long = self.KINDS[kind]
        self.at, self.x, self.y, self.kind = at, x, y, kind
        self.colour, self.fall, self.radius = colours[0], fall * unit, 150 * unit * size
        self.sparks, self.end = [], at + long
        tilt, turn = rnd.uniform(0.25, 0.6), rnd.uniform(-0.6, 0.6)
        for i in range(round(count * (0.55 + 0.45 * size))):
            angle, inner = rnd.uniform(0, 2 * math.pi), kind == "flower" and i % 5 == 0
            if kind == "ring":
                angle = 2 * math.pi * i / count
                px, py = math.cos(angle), math.sin(angle) * tilt
                dx, dy = px * math.cos(turn) - py * math.sin(turn), px * math.sin(turn) + py * math.cos(turn)
            else:                                   # a ball, seen from the front
                z = rnd.uniform(-1, 1)
                flat = math.sqrt(1 - z * z) * rnd.uniform(0.9, 1.04)
                dx, dy = math.cos(angle) * flat, math.sin(angle) * flat
            v = speed * unit * size * (0.45 if inner else 1)
            self.sparks.append((dx * v, dy * v, 1 / rnd.uniform(short, long), inner, rnd.random() < 0.45))
        self.shades = [self._shades(colours, light), self._shades(colours[::-1], light)]
        self.before = 0.0, 0.0

    @staticmethod
    def _shades(colours, light: bool) -> list:
        """What a spark looks like through its life, in 32 steps."""
        out = []
        for i in range(32):
            life = i / 31
            hot = (0.0 if light else 0.55) * max(0.0, 1 - life * 4)     # white at first, but not on white
            colour = _mix(_mix(colours[0], (255, 255, 255), hot), colours[1], min(1, (0.55 if light else 0) + life * 1.5))
            out.append(tuple(round(v * min(1.0, (1 - life) * 1.7)) for v in colour))
        return out

    def draw(self, d, t: float, width: int, rnd) -> None:
        age = t - self.at
        if age <= 0:
            return
        reach = (1 - math.exp(-self.drag * age)) / self.drag
        drop = self.fall * (age - reach) / self.drag
        (reach0, drop0), self.before = self.before, (reach, drop)
        x, y, lift = self.x, self.y, 0.4 + 0.6 * min(1.0, age / 0.22)     # not a white ball at first
        for dx, dy, pace, inner, glitter in self.sparks:
            life = age * pace
            if life >= 1:
                continue
            colour = self.shades[inner][int(life * 31)]
            if lift < 1:
                colour = tuple(int(v * lift) for v in colour)
            elif glitter and life > 0.5:            # crackles as it goes out
                if rnd.random() < 0.6:
                    continue
                colour = tuple(min(255, v * 2) for v in colour)
            d.line((x + dx * reach0, y + dy * reach0 + drop0, x + dx * reach, y + dy * reach + drop),
                   fill=colour, width=width)


class _Show:
    """The sky: plain numbers and Pillow pictures only (no Tk), so the render
    thread can own it.

    It is drawn smaller than the screen. What was drawn fades a little every
    frame and only the newest bit of every spark is added: that makes the trails."""

    def __init__(self, w: int, h: int, scale: float, animate: bool, year: int, light: bool = False):
        self.light = light                          # the wallpaper: light can't shine on white
        self.w, self.h, self.scale, self.animate, self.year = w, h, scale, animate, year
        self.q = max(2, math.ceil(w / 1300))
        self.sw, self.sh = math.ceil(w / self.q), math.ceil(h / self.q)
        self.unit = self.sh / 540
        self.line = 2 if self.unit < 1.7 else 3
        self.rnd = random.Random(year * 7)
        self.writing = _Writing(w, h, scale, year, light)
        self.rockets: list[_Rocket] = []
        self.sparks: list[_Burst] = []
        self.flashes: list = []
        self.trails = Image.new("RGB", (self.sw, self.sh))
        self.time = 0.0
        self.closed_at = None                       # closed by hand: fades out from here
        self.stop = False
        self._pool = None
        self._glows: dict = {}
        self._year = self._make_year()
        self.plan = self._make_plan() if animate else []

    # ── Course ─────────────────────────────────────────────

    def _make_plan(self) -> list:
        """(time, x, y, kind, colours, size) of every shell: around the year,
        and all over the sky at the end."""
        rnd, plan, at, side = self.rnd, [], FORMED - 0.7, 0
        colours = COLORS[1:]
        while at < FALLS - 2.6:
            side = (side + 1) % 5
            x = rnd.uniform(0.08, 0.24) if side in (0, 2) else rnd.uniform(0.76, 0.92) if side in (1, 3) else rnd.uniform(0.38, 0.62)
            y, size = (rnd.uniform(0.18, 0.5), rnd.uniform(0.75, 1.05)) if side != 4 else (rnd.uniform(0.07, 0.12), 0.6)
            kind = rnd.choice(("flower", "flower", "flower", "willow", "ring"))
            plan.append((at, x, y, kind, COLORS[0] if kind == "willow" else colours[len(plan) % len(colours)], size))
            at += rnd.uniform(0.45, 0.75)
        for i, (x, y, kind, size) in enumerate(((0.16, 0.26, "flower", 1.1), (0.84, 0.24, "flower", 1.1),
                                                (0.33, 0.14, "willow", 1.0), (0.67, 0.13, "willow", 1.0),
                                                (0.10, 0.52, "flower", 0.8), (0.90, 0.55, "flower", 0.8),
                                                (0.50, 0.17, "willow", 1.35))):
            plan.append((FALLS - 2.2 + i * 0.17, x, y, kind, COLORS[0] if kind == "willow" else colours[i % len(colours)], size))
        return sorted(plan)

    def _make_year(self) -> list:
        """The sparks that write the year: (digit, dx, dy, delay, x, y, fall delay, sideways)."""
        q, u, rnd, starts = self.q, self.unit, self.rnd, self.writing.starts
        if self.animate:
            for i, x in enumerate(starts):          # one rocket for each digit
                self.rockets.append(_Rocket(0.15 + i * 0.13, x / q + (x / q - self.sw / 2) * 0.5, x / q, self.sh + 8,
                                            self.writing.top / q, None, 1.05))
        out = []
        for x, y in self.writing.targets:
            digit = min(range(len(starts)), key=lambda i: abs(starts[i] - x))
            z, angle = rnd.uniform(-1, 1), rnd.uniform(0, 2 * math.pi)
            v = 330 * u * math.sqrt(1 - z * z)
            out.append((digit, math.cos(angle) * v, math.sin(angle) * v, rnd.uniform(0, 0.35), x / q, y / q,
                        rnd.uniform(0, 0.55), rnd.uniform(-26, 26) * u))
        return out

    @property
    def finished(self) -> bool:
        return self.time >= END or (self.closed_at is not None and self.time - self.closed_at > CLOSING)

    @property
    def opacity(self) -> float:
        if self.closed_at is not None:
            return max(0.0, 1 - (self.time - self.closed_at) / CLOSING)
        return min(1.0, max(0.0, (END - self.time) / 0.5))

    def shown(self) -> tuple:
        """How visible the year is, how it twinkles, and how visible the greeting is."""
        t = self.time
        if not self.animate:
            year = words = _soft(t / 0.4) * (1 - _soft((t - FALLS) / 0.5))
            return year, 0.5, words
        year = _soft((t - FORMED + 0.75) / 0.8) * (1 - _soft((t - FALLS) / 0.45))
        words = _soft((t - FORMED) / 0.6) * (1 - _soft((t - FALLS + 0.3) / 0.5))
        return year, 0.5 + 0.5 * math.sin(t * 4.2), words

    # ── Drawing ────────────────────────────────────────────

    def advance(self, t: float) -> None:
        """Draw what happened since the last frame."""
        passed, before = t - self.time, self.time
        self.time = t
        if not self.animate or passed <= 0:
            return
        keep = math.exp(-passed / TRAIL)
        self.trails = self.trails.point([int(v * keep) for v in range(256)] * 3)
        d, u, rnd = ImageDraw.Draw(self.trails), self.unit, self.rnd
        while self.plan and self.plan[0][0] <= t:
            at, x, y, kind, colours, size = self.plan.pop(0)
            x, y = x * self.sw, y * self.sh
            self.rockets.append(_Rocket(at, x + rnd.uniform(-40, 40) * u, x, self.sh + 8, y,
                                        (kind, colours, size)))
        for r in self.rockets[:]:
            spot = r.spot(t)
            d.line((*r.last, *spot), fill=(235, 130, 30) if self.light else (255, 214, 150), width=self.line)
            for _ in range(3):                      # what it loses on the way
                back = rnd.random()
                x = r.last[0] + (spot[0] - r.last[0]) * back + rnd.gauss(0, 1.3 * u)
                y = r.last[1] + (spot[1] - r.last[1]) * back + rnd.uniform(0, 9 * u)
                d.point((x, y), fill=(230, 150, 70))
            r.last = spot
            if t >= r.at + r.flight:
                self.rockets.remove(r)
                kind, colours, size = r.then or ("", COLORS[0], 0.8)
                self.flashes.append((r.at + r.flight, r.x, r.y, colours[0], (170 if r.then else 100) * u * size))
                if r.then:
                    self.sparks.append(_Burst(r.at + r.flight, r.x, r.y, kind, colours, size, u, rnd, self.light))
        for burst in self.sparks:
            burst.draw(d, t, self.line, rnd)
        self.sparks = [b for b in self.sparks if t < b.end]
        self.flashes = [f for f in self.flashes if t < f[0] + 0.45]
        self._write(d, before, t)

    def _write(self, d, before: float, t: float) -> None:
        """The sparks of the year: out of the rockets, into the letters, and down at the end."""
        rnd, starts, top, q = self.rnd, self.writing.starts, self.writing.top / self.q, self.q
        gold = (235, 138, 36) if self.light else (255, 206, 122)
        if t < FORMED + 0.4:
            bright = 1 - _soft((t - FORMED) / 0.4)
            paths = []
            for now in (before, t):
                ages = [now - (1.2 + i * 0.13) for i in range(len(starts))]
                paths.append([(age, (1 - math.exp(-2.4 * age)) / 2.4 if age > 0 else 0) for age in ages])
            for digit, dx, dy, delay, x, y, _wait, _side in self._year:
                (age0, reach0), (age, reach) = paths[0][digit], paths[1][digit]
                if age <= 0:
                    continue
                k0, k = _soft((age0 - 0.3 - delay) / 0.95), _soft((age - 0.3 - delay) / 0.95)
                sx = starts[digit] / q
                x0, y0 = sx + dx * reach0, top + dy * reach0
                x1, y1 = sx + dx * reach, top + dy * reach
                b = bright * (0.22 + 0.5 * k + 0.28 * rnd.random())     # brighter as it finds its place
                d.line((x0 + (x - x0) * k0, y0 + (y - y0) * k0, x1 + (x - x1) * k, y1 + (y - y1) * k),
                       fill=tuple(int(v * b) for v in gold), width=1)
        elif t < FALLS:
            for _ in range(5):                      # a glint here and there
                x, y = rnd.choice(self._year)[4:6]
                d.point((x, y), fill=(255, 240, 205))
        else:
            for _digit, _dx, _dy, _delay, x, y, wait, side in self._year:
                age0, age = max(0.0, before - FALLS - wait), t - FALLS - wait
                if age > 1.5:
                    continue
                b = (1 - max(0.0, age) / 1.5) ** 1.5 * rnd.choice((0.15, 0.5, 0.95))
                age, drop = max(0.0, age), 95 * self.unit
                d.line((x + side * age0, y + drop * age0 * age0, x + side * age, y + drop * age * age),
                       fill=tuple(int(v * b) for v in gold), width=1)

    def _glow(self, radius: int) -> Image.Image:
        if radius not in self._glows:
            ball = Image.radial_gradient("L").resize((2 * radius + 1, 2 * radius + 1))
            self._glows[radius] = ball.point([int(max(0.0, 1 - v / 181) ** 2.6 * 255) for v in range(256)])
        return self._glows[radius]

    def picture(self) -> Image.Image:
        """The sky, small: premultiplied, blue first, as Windows wants it."""
        small, u = self.trails.reduce(4), self.unit
        light = small.filter(ImageFilter.GaussianBlur(4.5 * u)).point(lambda v: min(255, int(v * 1.5)))
        light = ImageChops.add(light, small.filter(ImageFilter.GaussianBlur(1.3 * u)).point(lambda v: int(v * 0.9)))
        for at, x, y, colour, radius in self.flashes:
            k = max(0.0, 1 - (self.time - at) / 0.45) ** 2
            r = max(2, int(radius / 4 * (1.35 - 0.35 * k)))
            spot = Image.new("RGB", (2 * r + 1, 2 * r + 1))
            spot.paste(tuple(int(v * k * (0.3 if self.light else 0.8)) for v in colour), (0, 0), self._glow(r))
            box = int(x / 4) - r, int(y / 4) - r
            box += box[0] + spot.width, box[1] + spot.height
            light.paste(ImageChops.add(light.crop(box), spot), box[:2])
        whole = ImageChops.add(self.trails, light.resize(self.trails.size, Image.Resampling.BILINEAR))
        r, g, b = whole.split()
        # Partly covering what is behind it, so it is light on a dark wallpaper and colour on a white one
        cover = ImageChops.lighter(ImageChops.lighter(r, g), b).point(
            [min(255, v * 5 // 4) if self.light else v * 5 // 8 for v in range(256)])
        return Image.merge("RGBX", (b, g, r, cover))        # not RGBA: resizing that would multiply it once more

    def start_frame(self) -> list:
        """Enlarge the sky to the whole screen, in strips at the same time. Gives
        the strips that are being made: meanwhile the next frame can be drawn."""
        small = self.picture()
        if self._pool is None:
            self._pool = ThreadPoolExecutor(STRIPS, "sky")
        fx, fy = self.w / self.q, self.h / self.q

        def strip(i):
            top, bottom = self.h * i // STRIPS, self.h * (i + 1) // STRIPS
            y0, y1 = fy * top / self.h, fy * bottom / self.h
            first = max(0, int(y0) - 3)
            part = small.crop((0, first, small.width, min(small.height, math.ceil(y1) + 3)))
            part = part.filter(SMOOTH)              # no steps along the streaks
            return part.resize((self.w, bottom - top), Image.Resampling.BILINEAR,
                               box=(0, y0 - first, fx, y1 - first)).tobytes()
        return [self._pool.submit(strip, i) for i in range(STRIPS)]

    def frame(self) -> bytes:
        return b"".join(strip.result() for strip in self.start_frame())

    def release(self) -> None:
        self.stop = True
        if self._pool is not None:
            self._pool.shutdown(wait=False)


def _render_loop(slot: dict, lock: threading.Lock, make) -> None:
    """Background thread: prepare the show, then draw it at a steady pace."""
    try:
        show = make()
        with lock:
            slot["show"] = show
        start = next_at = time.perf_counter()
        waiting = None
        while not show.stop and not show.finished:
            show.advance(time.perf_counter() - start)
            started = show.start_frame() if show.animate else None
            data, waiting = waiting and b"".join(strip.result() for strip in waiting), started
            with lock:
                slot["frame"] = data
            next_at += 1 / FPS
            delay = next_at - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            else:
                next_at = time.perf_counter()        # behind: don't try to catch up
        show.release()
    except Exception as exc:
        print(f"[celebration] {exc}")
    with lock:
        slot["done"] = True


class Fireworks:
    """The greeting on the screen. The sky comes from the render thread; this
    side only puts it on screen, fades the letters and handles clicks."""

    POLL_MS = 8

    def __init__(self, mgr, year: int, threaded: bool = True):
        from desktop_widgets.ui import glass, layered, motion
        from desktop_widgets.services import screens
        self.mgr, self.year, self.threaded = mgr, year, threaded
        root = mgr.root
        self.left, self.top, right, bottom = screens.area_for(root, root.winfo_pointerx(), root.winfo_pointery())
        self.w, self.h = right - self.left, bottom - self.top
        scale = max(0.6, min(2.2, min(self.h / 1080, self.w / 1300)))
        self._windows = [layered.LayeredWindow(root, self.left, self.top, self.w, self.h)]
        self._window_class = layered.LayeredWindow
        self.win = self._windows[0].win
        self._letters: list = []                    # (window, bytes, size, where) of the year and the greeting
        self.show: _Show | None = None
        self._slot: dict = {}
        self._lock = threading.Lock()
        self._after = None
        self._bind(self.win)
        animate = motion.enabled()
        behind = glass.behind(self.left, self.top, self.w, self.h)
        light = behind is not None and ImageColor.getcolor(behind, "L") > 165
        motion._fine_timer(True)
        self._timer = motion._fine_timer
        make = lambda: _Show(self.w, self.h, scale, animate, year, light)
        if threaded:
            threading.Thread(target=_render_loop, args=(self._slot, self._lock, make),
                             name="fireworks", daemon=True).start()
        else:
            self._slot["show"] = make()
        self._tick()

    def _bind(self, win) -> None:
        win.bind("<Button-1>", lambda e: self.close())
        win.bind("<Escape>", lambda e: self.close())

    def _open(self, show: _Show) -> None:
        """Prepared: windows for the letters, in front of the sky."""
        self.show = show
        writing = show.writing
        for image, (x, y) in [(layer, writing.at) for layer in writing.layers] + [(writing.words, writing.words_at)]:
            window = self._window_class(self.mgr.root, self.left + x, self.top + y, *image.size)
            self._bind(window.win)
            self._windows.append(window)
            self._letters.append([window, image.convert("RGBa").tobytes("raw", "BGRa"), image.size, -1])

    def _fade_letters(self) -> None:
        year, twinkle, words = self.show.shown()
        whole = self.show.opacity
        for letters, part in zip(self._letters, (year, year * (0.45 + 0.55 * twinkle),
                                                 year * (1 - 0.55 * twinkle), words)):
            opacity = round(255 * part * whole)
            if opacity != letters[3]:
                window, data, size, before = letters
                letters[3] = opacity
                if opacity or before > 0:
                    window.show_bytes(data, *size, opacity)
                    if before <= 0 and window is self._windows[-1]:
                        window.win.focus_force()    # Esc closes it

    def _tick(self) -> None:
        """Put the newest finished frame on screen."""
        self._after = None
        try:
            if not self.win.winfo_exists():
                return
        except Exception:
            return
        if not self.threaded and self.show is not None:      # tests: draw right here
            self.show.advance(self.show.time + 1 / 30)
            self._slot["frame"] = self.show.frame() if self.show.animate else None
            self._slot["done"] = self.show.finished
        with self._lock:
            show = self._slot.pop("show", None)
            fresh, frame = "frame" in self._slot, self._slot.pop("frame", None)
            done = self._slot.get("done", False)
        if show is not None:
            self._open(show)
        if fresh and self.show is not None:
            if frame is not None:
                self._windows[0].show_bytes(frame, self.w, self.h, round(255 * self.show.opacity))
            self._fade_letters()
        if done:
            return self._destroy()
        self._after = self.win.after(self.POLL_MS, self._tick)

    def close(self) -> None:
        if self.show is not None and self.show.closed_at is None:
            self.show.closed_at = self.show.time

    def _destroy(self) -> None:
        if self.show is not None:
            self.show.release()
        if self._after:
            self.win.after_cancel(self._after)
            self._after = None
        self._timer(False)
        for window in self._windows:
            window.destroy()
