"""New Year greeting: rainbow cats bounce over the desktop between
neon lights that flash on the beat, and fireworks write the year in sparks. A
joke comes first (prank.py): a hacker "steals" your widgets. It follows the song: a big hit, a moment of
quiet, a build-up in which rockets climb slowly, and then the drop, where it all
goes wild: a shockwave, every rocket bursting at once, more cats, fireworks on
every beat and the year shaking on every kick.

It plays "OIIA OIIA (Spinning Cat)" by W&W, used with their permission
(assets/new_year/song.mp3). A song of your own in the app's data folder, as
"new year song.mp3" (or .wav), plays instead.

Drawn in windows with real transparency (layered.py), so there is no dark
backdrop: the light falls straight on the wallpaper. A rocket for every digit
goes up and their sparks fly together into the year; in the end the year falls
down as sparks and the cats drop off the screen.

Shown once per new year: the first time the app runs from 6 pm on New Year's
Eve on (through January), also if it was already running at 6 pm. It waits
while a full-screen app such as a game is in front. Clicks go
through it, so nobody ends it by accident; Esc closes it.

Smoothness: the sky is drawn on a background thread, smaller than the screen
(Pillow does the heavy work outside Python's lock). Every cat has a small window
of its own with pictures made beforehand. Everything follows the real clock: a
slow frame is skipped, it never drags.
"""
from __future__ import annotations

import colorsys
import math
import os
import random
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFilter, ImageFont

from desktop_widgets import config

BEAT = 60 / 150                 # in seconds
DROP = 29 * BEAT                # the drop: it goes wild
# The song's drop is at 33.885 s. It must be a constant-bitrate MP3: Windows seeks in a
# variable one as if it were constant, and starts it seconds off
AHEAD = 1.0                     # the show is this far ahead of the song: it feels right that way
SONG, SONG_FROM = "new year song", 33.885 - DROP - AHEAD    # the file, and where a whole song starts (s)
FORMED = 3.0                    # the year is there
PARTY_AT = 8 * BEAT             # the lights come on
HIT = DROP - 16.5 * BEAT        # a big hit in the song,
HUSH, RISE = DROP - 13 * BEAT, DROP - 9 * BEAT      # then a moment of quiet, then the build-up
FALLS = DROP + 41 * BEAT        # year and cats leave (all of it lasts half a minute)
END = FALLS + 2.5               # all is over
FLASH = 2                       # beats from flash to flash. That is 1.25 a second: never let it get near 3,
                                # faster flashes can give people a seizure
# The lights, eight beats each: colours, how many beams, and whether these cross
SCENES = ((((255, 40, 200), (40, 90, 255)), 7, False), (((255, 30, 60), (255, 120, 30)), 9, False),
          (((60, 255, 170), (150, 50, 255)), 6, True), (((0, 190, 255), (255, 60, 220)), 8, True),
          (((255, 210, 40), (255, 30, 120)), 7, False))
FPS = 30                        # of the sky: its trails hide the steps, and the cats need the time
STRIPS = max(2, min(8, (os.cpu_count() or 4) // 2))      # parts of the sky that are enlarged at the same time
TRAIL = 0.16                    # seconds a trail glows after
SMOOTH = ImageFilter.Kernel((3, 3), (1, 2, 1, 2, 5, 2, 1, 2, 1))
CLOSING = 0.35                  # closed by hand
CHECK_MS = 60_000               # while running: is it time yet?
SHOW_LONGEST = 30 * 60          # a show "on" longer than this has ended without telling us
TITLE = "Happy New Year"
MESSAGE = "I wish you all the best for the new year, and thank you for using DesktopWidgets!"
NAME = "cenkerA08"              # on GitHub, with its logo in front
# What a spark starts as and what it turns into; the first is gold
COLORS = (((255, 214, 130), (255, 120, 50)), ((255, 140, 185), (255, 50, 105)), ((135, 205, 255), (80, 110, 255)),
          ((165, 255, 205), (40, 200, 150)), ((220, 180, 255), (150, 85, 255)), ((255, 245, 225), (255, 180, 80)))
# spinning_cat.webp: the cat looking at you, then one round of spinning
CELL, COLUMNS, PICTURES, PACE = 320, 7, 43, 29      # size, per row, how many, and per second
LOOKS = 1.1                     # it looks at you this long, after spinning twice
HUES = 36                       # steps of the rainbow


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


_showing_since: float | None = None     # when the show on now began (monotonic), None when none is on


def showing() -> bool:
    import time
    return _showing_since is not None and time.monotonic() - _showing_since < SHOW_LONGEST


def take_replay(data: dict) -> bool:
    """The reset switch on the server: when its number has gone up since this
    PC last saw the show, forget that it did, so it plays again. Not while a
    show is on. True when it was forgotten (and saved)."""
    if not isinstance(data, dict) or showing():
        return False
    server = (data.get("telemetry") or {}).get("replay")
    seen = data.setdefault("celebrations", {})
    if not isinstance(server, int) or server <= (seen.get("replay") or 0):
        return False
    seen["replay"] = server
    had = seen.pop("new_year", None) is not None
    config.save(data)
    return had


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
        server = (mgr.data.get("telemetry") or {}).get("replay")
        if isinstance(server, int):         # seen since the latest reset: no need to again
            seen["replay"] = max(server, seen.get("replay") or 0)
        from desktop_widgets.services import telemetry
        telemetry.note_show(mgr.data, year)
    else:                               # a preview before the time doesn't count
        seen.pop("new_year", None)
    config.save(mgr.data)
    global _showing_since
    import time
    _showing_since = time.monotonic()

    def over() -> None:
        global _showing_since
        _showing_since = None
    start(mgr, year, on_done=over)
    return True


def start(mgr, year: int, on_done=None, joke: bool = True) -> "Greeting":
    """The whole of it: the hacker joke (not without animations), the show, and
    after a show that ran to its end the cat that thanks you and asks for
    feedback. on_done: called once all of it is over, however it ended."""
    from desktop_widgets.ui import motion
    joke = joke and motion.enabled()
    greeting = Greeting(mgr, year, hold=joke)
    greeting.year = year

    def ended(whole: bool) -> None:
        from desktop_widgets.services import telemetry
        telemetry.note_show(getattr(mgr, "data", None), year, show="whole" if whole else "stopped")
        if whole and motion.enabled():
            try:
                from desktop_widgets.ui.prank import Thanks
                Thanks(mgr, greeting, on_done)
                return
            except Exception as exc:
                print(f"[celebration] {exc}")
        if on_done:
            on_done()
    greeting.on_end = ended
    if joke:
        try:
            from desktop_widgets.ui.prank import Prank
            Prank(mgr, greeting)
        except Exception as exc:
            print(f"[celebration] {exc}")
            greeting.go()
    return greeting


def watch(mgr, busy=lambda: False) -> None:
    """Keep checking while the app runs, so 6 pm on New Year's Eve is noticed
    without a restart. busy(): another screen is open, try again later."""
    def check():
        try:
            take_replay(mgr.data)               # the server asked for the show again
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


def _energy(t: float) -> float:
    """How strong the lights are: nearly dark after the hit, then building up
    to the drop, and more than ever after it."""
    if t < HUSH:
        return 1.0
    if t < RISE:
        return 1 - 0.85 * _soft((t - HUSH) / 0.5)
    if t < DROP:
        return 0.15 + 0.85 * ((t - RISE) / (DROP - RISE)) ** 1.6
    return 1.2


def _spin(t: float) -> float:
    """How far the beams have turned: faster and faster in the build-up."""
    if t < RISE:
        return 0.55 * t
    r = min(t, DROP) - RISE
    return 0.55 * t + 1.9 * r * r / (2 * (DROP - RISE)) + max(0.0, t - DROP) * 1.9


def _last_flash(t: float) -> tuple:
    """(how long ago, how strong) of the last flash. Every FLASH beats, none just
    before the hit, one on the hit, none in the build-up, a big one on the drop."""
    every = FLASH * BEAT
    if t >= DROP:
        n = int((t - DROP) // every)
        return t - DROP - n * every, 1.0 if n == 0 else 0.7
    if t >= HIT:
        return t - HIT, 0.8
    at = PARTY_AT + (t - PARTY_AT) // every * every
    if at > HIT - 0.9:
        at -= every
    return t - at, 0.6


# ── The year and the message ───────────────────────────────

class _Writing:
    """Everything that is read: the year in sparks and the greeting under it.
    Pictures at full sharpness, each shown in a small window of its own."""

    def __init__(self, w: int, h: int, scale: float, year: int, light: bool = False):
        s, text = scale, str(year)
        rnd = random.Random(year)
        font = _font("segoeuib.ttf", 300 * s)
        mid = w / 2, h * 0.36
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
        size = round(max(big.getlength(TITLE), small.getlength(MESSAGE))) + 2 * room, round(138 * s) + 2 * room
        letters = Image.new("L", size)
        d = ImageDraw.Draw(letters)
        d.text((size[0] / 2, room + 24 * s), TITLE, font=big, fill=255, anchor="mm")
        d.text((size[0] / 2, room + 76 * s), MESSAGE, font=small, fill=245, anchor="mm")
        name, side, y_name = _font("seguisb.ttf", 22 * s), round(26 * s), room + 114 * s
        x = (size[0] - side - 9 * s - name.getlength(NAME)) / 2
        logo = _photo("github.png").getchannel("A").resize((side, side), Image.Resampling.LANCZOS)
        letters.paste(logo, (round(x), round(y_name - side / 2)))
        d.text((x + side + 9 * s, y_name), NAME, font=name, fill=255, anchor="lm")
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
        "big": (260, 560, 2.0, 50, 1.4, 2.2),
        "huge": (270, 680, 1.9, 55, 1.7, 2.7),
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


class _Sky:
    """Rockets and sparks: plain numbers and Pillow pictures only (no Tk), so the render
    thread can own it.

    It is drawn smaller than the screen. What was drawn fades a little every
    frame and only the newest bit of every spark is added: that makes the trails."""

    def __init__(self, w: int, h: int, writing, year: int, light: bool = False):
        self.light = light                          # the wallpaper: light can't shine on white
        self.w, self.h, self.writing = w, h, writing
        self.q = max(2, math.ceil(w / 1300))
        self.sw, self.sh = math.ceil(w / self.q), math.ceil(h / self.q)
        self.unit = self.sh / 540
        self.line = 2 if self.unit < 1.7 else 3
        self.rnd = random.Random(year * 7)
        self.rockets: list[_Rocket] = []
        self.sparks: list[_Burst] = []
        self.flashes: list = []
        self.trails = Image.new("RGB", (self.sw, self.sh))
        self.time = 0.0
        self.stop = False
        self._pool = None
        self._glows: dict = {}
        self._rising: dict = {}
        self._year = self._make_year()
        self.plan = self._make_plan()

    # ── Course ─────────────────────────────────────────────

    def _make_plan(self) -> list:
        """(launch, x, y, kind, colours, size, flight) of every shell: around the
        year, on the hit, all at once on the drop, on every beat after it, and all
        over the sky at the end."""
        rnd, plan = self.rnd, []
        colours = COLORS[1:]

        def shell(burst, x, y, kind, size, flight=1.0):
            colour = COLORS[0] if kind == "willow" else colours[len(plan) % len(colours)]
            plan.append((burst - flight, x, y, kind, colour, size, flight))
        at, side = FORMED - 0.7, 0
        while at < HUSH - 1.6:
            side = (side + 1) % 5
            x = rnd.uniform(0.08, 0.24) if side in (0, 2) else rnd.uniform(0.76, 0.92) if side in (1, 3) else rnd.uniform(0.38, 0.62)
            y, size = (rnd.uniform(0.18, 0.5), rnd.uniform(0.75, 1.05)) if side != 4 else (rnd.uniform(0.07, 0.12), 0.6)
            kind = rnd.choice(("flower", "flower", "flower", "willow", "ring"))
            shell(math.ceil((at + 1) / (BEAT / 2)) * BEAT / 2, x, y, kind, size)        # on the beat
            at += rnd.uniform(0.45, 0.75)
        for x, y in ((0.18, 0.3), (0.82, 0.28), (0.5, 0.1)):
            shell(HIT, x, y, "flower", 1.0)
        # They climb slowly through the build-up and all burst on the drop, all over the sky
        spots = [(0.5, 0.1, "huge", 1.5), (0.12, 0.2, "huge", 1.3), (0.88, 0.2, "huge", 1.3),
                 (0.3, 0.08, "huge", 1.2), (0.7, 0.08, "huge", 1.2), (0.05, 0.5, "big", 1.2), (0.95, 0.5, "big", 1.2),
                 (0.22, 0.42, "ring", 1.3), (0.78, 0.42, "ring", 1.3), (0.5, 0.62, "big", 1.1),
                 (0.36, 0.3, "flower", 1.2), (0.64, 0.3, "flower", 1.2), (0.15, 0.7, "flower", 1.0),
                 (0.85, 0.7, "flower", 1.0), (0.5, 0.35, "ring", 1.6)]
        for i, (x, y, kind, size) in enumerate(spots):
            shell(DROP, x, y, kind, size, 3.2 - i * 0.1)
        for i in range(8):                          # and a second wave right after
            shell(DROP + (i // 2 + 1) * BEAT / 2, (i * 0.618 + 0.05) % 1 * 0.9 + 0.05, rnd.uniform(0.08, 0.6),
                  ("huge", "big", "ring")[i % 3], rnd.uniform(1.0, 1.3))
        beat = 3
        while DROP + beat * BEAT < FALLS - 2.4:
            at, heavy = DROP + beat * BEAT, beat < 16          # heavy for the first bars
            for k in range(3 if heavy else 1 + (beat % 2 == 0)):
                x = rnd.uniform(0.05, 0.3) if (beat + k) % 2 else rnd.uniform(0.7, 0.95)
                shell(at, x, rnd.uniform(0.1, 0.55), rnd.choice(("flower", "big", "ring", "huge" if heavy else "big")),
                      rnd.uniform(0.95, 1.25))
            if beat % 4 == 0:
                shell(at, rnd.uniform(0.35, 0.65), rnd.uniform(0.05, 0.13), "willow", 1.2)
            beat += 1
        for i, (x, y, kind, size) in enumerate(((0.16, 0.26, "flower", 1.1), (0.84, 0.24, "flower", 1.1),
                                                (0.33, 0.14, "willow", 1.0), (0.67, 0.13, "willow", 1.0),
                                                (0.10, 0.52, "flower", 0.8), (0.90, 0.55, "flower", 0.8),
                                                (0.50, 0.17, "willow", 1.35))):
            shell(FALLS - 1.2 + i * 0.17, x, y, kind, size)
        return sorted(plan)

    def _make_year(self) -> list:
        """The sparks that write the year: (digit, dx, dy, delay, x, y, fall delay, sideways)."""
        q, u, rnd, starts = self.q, self.unit, self.rnd, self.writing.starts
        for i, x in enumerate(starts):              # one rocket for each digit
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

    def lights(self, size: tuple) -> Image.Image | None:
        """Neon beams that turn around the year, rings that come out of it on the
        beat, and a flash. Drawn tiny: it is all soft anyway."""
        t = self.time
        party = _soft((t - PARTY_AT) / 0.15) * (1 - _soft((t - FALLS) / 0.5))
        if party <= 0:
            return None
        wild, rise = t >= DROP, _soft((t - RISE) / (DROP - RISE)) if t < DROP else 0.0
        level, dim = party * _energy(t), 0.5 if self.light else 1
        beat = (t - PARTY_AT) / BEAT
        if wild:                                    # new colours every 4 beats, more beams, both ways
            colours, beams, cross = SCENES[int((t - DROP) / BEAT // 4) % len(SCENES)]
            beams, cross = beams + 4, True
        else:
            colours, beams, cross = SCENES[int(max(0.0, beat) // 8) % len(SCENES)]
        w, h = size
        cx, cy, far = w / 2, h * 0.36, w + h
        pulse = level * (0.6 + 0.4 * math.exp(-3 * (beat % 1))) * dim
        spin = _spin(t)
        out = Image.new("RGB", size)
        for turn in ((1, -1) if cross else (1,)):
            layer = Image.new("RGB", size)
            d = ImageDraw.Draw(layer)
            for i in range(beams):
                angle = turn * (spin + 2 * math.pi * i / beams)
                wide = (0.10 + 0.05 * math.sin(t * 1.7 + i * 2)) * (1 - 0.55 * rise) * (0.8 if wild else 1)
                d.polygon([(cx, cy)] + [(cx + far * math.cos(angle + a), cy + far * math.sin(angle + a))
                                        for a in (-wide, wide)],
                          fill=tuple(int(v * 0.42 * pulse) for v in colours[i % 2]))
            out = ImageChops.add(out, layer)
        if rise:                                    # a glow that comes up from below
            if size not in self._rising:
                self._rising[size] = Image.linear_gradient("L").resize(size).point(lambda v: v * v // 255)
            glow = self._rising[size].point(lambda v, k=rise * rise * 0.55 * party * dim: int(v * k))
            out = ImageChops.add(out, Image.merge("RGB", [glow.point(lambda v, c=c: v * c // 255) for c in colours[0]]))
        d = ImageDraw.Draw(out)
        for i in range(4 if wild else 3):
            age = beat % 1 + i
            r = w * 0.09 * (1 + age * (2.6 if wild else 1.9))
            k = level * max(0.0, 1 - age / (4 if wild else 3)) * dim
            d.ellipse((cx - r, cy - r * 0.8, cx + r, cy + r * 0.8), width=max(2, w // (60 if wild else 90)),
                      outline=tuple(int(v * 0.75 * min(1.0, k)) for v in colours[(int(beat) + i) % 2]))
        for at, strength in ((HIT, 0.6), (DROP, 1.0)):              # a shockwave
            age = t - at
            if 0 <= age < 1.0:
                r, k = w * 0.06 + far * age * 0.9, strength * party * (1 - age) ** 1.5 * dim
                d.ellipse((cx - r, cy - r * 0.8, cx + r, cy + r * 0.8), width=max(3, round(w / 25 * (1 - age))),
                          outline=tuple(int(v * k) for v in (255, 250, 240)))
        out = out.filter(ImageFilter.GaussianBlur(w / 160))
        age, strength = _last_flash(t)
        flash = party * strength * math.exp(-(3.5 if strength == 1.0 else 9) * age)
        if flash > 0.02:
            colour = _mix((255, 255, 255), colours[0], 0.1 if strength == 1.0 else 0.25)
            out = ImageChops.add(out, Image.new("RGB", size, tuple(int(v * flash) for v in colour)))
        return out

    # ── Drawing ────────────────────────────────────────────

    def advance(self, t: float) -> None:
        """Draw what happened since the last frame."""
        passed, before = t - self.time, self.time
        self.time = t
        if passed <= 0:
            return
        keep = math.exp(-passed / TRAIL)
        self.trails = self.trails.point([int(v * keep) for v in range(256)] * 3)
        d, u, rnd = ImageDraw.Draw(self.trails), self.unit, self.rnd
        while self.plan and self.plan[0][0] <= t:
            at, x, y, kind, colours, size, flight = self.plan.pop(0)
            x, y = x * self.sw, y * self.sh
            self.rockets.append(_Rocket(at, x + rnd.uniform(-40, 40) * u, x, self.sh + 8, y,
                                        (kind, colours, size), flight))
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
        party = self.lights(light.size)
        if party is not None:
            light = ImageChops.add(light, party)
        whole = ImageChops.add(self.trails, light.resize(self.trails.size, Image.Resampling.BILINEAR))
        wild = DROP <= self.time < FALLS + 0.5
        if wild:
            whole = ImageChops.add(whole, self._wild())
        r, g, b = whole.split()
        # Partly covering what is behind it, so it is light on a dark wallpaper and colour on a white one
        cover = ImageChops.lighter(ImageChops.lighter(r, g), b).point(
            [min(255, v * 5 // 4) if self.light else v * (7 if wild else 5) // 8 for v in range(256)])
        return Image.merge("RGBX", (b, g, r, cover))        # not RGBA: resizing that would multiply it once more

    def _wild(self) -> Image.Image:
        """After the drop: lasers that sweep up from below, and confetti raining down."""
        t, w, h, u = self.time - DROP, self.sw, self.sh, self.unit
        out = Image.new("RGB", (w, h))
        d = ImageDraw.Draw(out)
        fade = _soft(t / 0.3) * (1 - _soft((self.time - FALLS) / 0.5))
        beat = t / BEAT
        colours = SCENES[int(beat // 4) % len(SCENES)][0]
        kick = 0.55 + 0.45 * math.exp(-4 * (beat % 1))
        for i, x in enumerate((0.0, 0.25, 0.75, 1.0)):
            for j in range(3):
                angle = -math.pi / 2 + math.sin(t * (1.3 + 0.2 * i) + j * 2.1 + i) * 1.05
                end = x * w + math.cos(angle) * 2 * h, h + math.sin(angle) * 2 * h
                colour = colours[(i + j) % 2]
                for width, k in ((max(4, round(9 * u)), 0.22), (max(1, round(2 * u)), 0.9)):     # glow, then the beam
                    d.line((x * w, h, *end), fill=tuple(int(v * k * kick * fade) for v in colour), width=width)
        rnd = random.Random(5)
        for i in range(260):
            delay, speed = rnd.uniform(0, 3.5), rnd.uniform(60, 130) * u
            y = (t - delay) * speed - 10 * u
            if y < -10 * u:
                continue
            y %= h + 20 * u
            x = rnd.uniform(0, w) + math.sin(t * rnd.uniform(1.5, 3) + i) * 18 * u
            flip, size = math.cos(t * rnd.uniform(5, 11) + i), rnd.uniform(2.2, 3.8) * u
            colour = colorsys.hsv_to_rgb(rnd.random(), 0.75, 1.0)
            colour = tuple(int(v * 255 * fade * (0.55 + 0.45 * abs(flip))) for v in colour)
            d.rectangle((x - size, y - size * abs(flip) * 0.6, x + size, y + size * abs(flip) * 0.6), fill=colour)
        return out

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


def _render_loop(slot: dict, lock: threading.Lock, sky: _Sky, start: float) -> None:
    """Background thread: draw the sky at a steady pace."""
    try:
        next_at, waiting = time.perf_counter(), None
        while not sky.stop and time.perf_counter() - start < END:
            start = slot.get("start", start)        # kept in step with the song
            sky.advance(time.perf_counter() - start)
            started = sky.start_frame()
            if waiting:
                frame = b"".join(strip.result() for strip in waiting)
                with lock:
                    slot["frame"] = frame
            waiting = started
            next_at += 1 / FPS
            delay = next_at - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            else:
                next_at = time.perf_counter()        # behind: don't try to catch up
    except Exception as exc:
        if not sky.stop:
            print(f"[celebration] {exc}")


# ── The cats ───────────────────────────────────────────────

def _asset(name: str) -> Path:
    base = Path(sys._MEIPASS) if hasattr(sys, "_MEIPASS") else Path(__file__).resolve().parents[2]
    return base / "desktop_widgets" / "assets" / "new_year" / name


def _photo(name: str) -> Image.Image:
    with Image.open(_asset(name)) as image:
        return image.convert("RGBA")


def _ready(image: Image.Image) -> bytes:
    """Premultiplied, blue first: as Windows wants it."""
    return image.convert("RGBa").tobytes("raw", "BGRa")


def _spinning(size: int, edge: float) -> list[tuple]:
    """The cat from all sides, in grey and premultiplied: _rainbow() gives it a
    colour. With each its shape: no pixel may get lighter than that.
    The thin white edge keeps it easy to see on any wallpaper."""
    sheet, reach = _photo("spinning_cat.webp").convert("RGBa"), max(1, round(edge))
    room, out = reach + 2, []
    inner = size - 2 * room
    lighter = [round(255 * min(1.0, (v / 255) ** 0.62 * 1.25)) for v in range(256)]     # it is a dark cat
    for i in range(PICTURES):
        x, y = i % COLUMNS * CELL, i // COLUMNS * CELL
        small = sheet.resize((inner, inner), Image.Resampling.LANCZOS, box=(x, y, x + CELL, y + CELL)).convert("RGBA")
        cat = Image.new("RGBA", (size, size))
        cat.paste(small, (room, room))
        alpha = cat.getchannel("A")
        shape = alpha.filter(ImageFilter.MaxFilter(2 * reach + 1)).filter(ImageFilter.GaussianBlur(0.8))
        grey = Image.composite(cat.convert("RGB").convert("L").point(lighter), Image.new("L", cat.size, 255), alpha)
        grey = ImageChops.multiply(grey, shape)
        box = shape.getbbox()                       # without the empty space around it
        grey, shape = grey.crop(box), shape.crop(box)
        out.append((Image.merge("RGBA", (grey, grey, grey, shape)), Image.merge("RGBA", (shape,) * 4), box[:2]))
    return out


def _rainbow() -> list[list[int]]:
    """For every hue, what the greys become (blue first): black stays black,
    white stays white, and in between is full of colour."""
    out = []
    for i in range(HUES):
        table = []
        for full in reversed(colorsys.hsv_to_rgb(i / HUES, 0.85, 1.0)):
            for v in range(256):
                k = v / 255
                table.append(round(255 * (full * k / 0.72 if k < 0.72 else full + (1 - full) * (k - 0.72) / 0.28)))
        out.append(table + list(range(256)))
    return out


class _Show:
    """What is where at any moment: plain numbers and pictures only (no Tk), so
    another thread can prepare it."""

    def __init__(self, w: int, h: int, scale: float, animate: bool, year: int, light: bool = False):
        self.w, self.h, self.scale, self.animate = w, h, scale, animate
        self.time = 0.0
        self.closed_at = None                       # closed by hand: fades out from here
        self.writing = _Writing(w, h, scale, year, light)
        self.sky = _Sky(w, h, self.writing, year, light) if animate else None
        self.size = round(190 * scale)
        first = max(5, min(16, round(w / (0.85 * self.size))))
        self.count = first + first // 2 if animate else 0          # the others jump in on the drop
        self.pictures = _spinning(self.size, 2 * scale) if animate else []
        self.colours = _rainbow()
        rnd = random.Random(year)
        self.jumps = [self._jumps(i, i >= first, rnd) for i in range(self.count)]
        self.ways = [((1 if i % 2 else -1) * rnd.uniform(0.09, 0.2) * w, rnd.random() * (w - self.size))
                     for i in range(self.count)]               # (speed sideways, where it starts)

    def _jumps(self, i: int, late: bool, rnd) -> list:
        """(start, how long, how high) of every jump of cat i, in whole beats. Until
        the drop longer is higher (all fall equally fast) and the last one lands on
        it; after the drop they are short, many and wild. The last one goes
        through the floor at the end."""
        high, out = 0.93 * (self.h - self.size), []
        pull = 8 * high / (4 * BEAT) ** 2
        at = DROP if late else (0.5 + i * 0.5) * BEAT
        while at < DROP - 1e-6:
            long = min((1 if at >= RISE else (4, 3, 4, 2, 3)[i % 5]) * BEAT, DROP - at)     # small hops in the build-up
            if long < BEAT and out:                 # too short a hop: the jump before lasts longer
                at, long = out[-1][0], out.pop()[1] + long
            out.append((at, long, min(high, pull * long * long / 8)))
            at += long
        while at < FALLS:                           # all at once, landing on every other kick
            out.append((at, 2 * BEAT, high * (0.66 if round((at - DROP) / BEAT) % 4 == 0 else 0.42)
                        * rnd.uniform(0.9, 1.0)))
            at += 2 * BEAT
        return out

    def shake(self) -> tuple:
        """(dx, dy): the year shakes on the hit, on the drop and on every beat after it."""
        t = self.time
        if not self.animate or t >= FALLS:
            return 0, 0
        if t >= DROP:
            n = int((t - DROP) / BEAT)
            age, amp = t - DROP - n * BEAT, (60 if n == 0 else 16 if n % 2 == 0 else 8)
        elif HIT <= t < HIT + 1:
            n, age, amp = -1, t - HIT, 18
        elif t >= RISE:                             # a rumble that grows
            n, age, amp = int(t * 30) + 1000, 0.0, 7 * ((t - RISE) / (DROP - RISE)) ** 2
        else:
            return 0, 0
        k = amp * self.scale * math.exp(-(3.5 if n == 0 else 10) * age)
        angle = random.Random(n * 7919 + 3).uniform(0, 2 * math.pi)
        return round(k * math.cos(angle)), round(k * 0.6 * math.sin(angle))

    @property
    def finished(self) -> bool:
        return self.time >= END or (self.closed_at is not None and self.time - self.closed_at > CLOSING)

    @property
    def opacity(self) -> float:
        if self.closed_at is not None:
            return max(0.0, 1 - (self.time - self.closed_at) / CLOSING)
        return min(1.0, max(0.0, (END - self.time) / 0.3))

    def shown(self) -> tuple:
        """How visible the year is, how it twinkles, and how visible the greeting is."""
        t = self.time
        if not self.animate:
            year = words = _soft(t / 0.4) * (1 - _soft((t - FALLS) / 0.5))
            return year, 0.5, words
        year = _soft((t - FORMED + 0.75) / 0.8) * (1 - _soft((t - FALLS) / 0.45))
        words = _soft((t - FORMED) / 0.6) * (1 - _soft((t - FALLS + 0.3) / 0.5))
        twinkle = math.exp(-4 * ((t - DROP) / BEAT % 1)) if t >= DROP else 0.5 + 0.5 * math.sin(t * 4.2)
        return year, twinkle, words

    def cat(self, i: int) -> tuple:
        """(picture, hue, left, top) of cat i. It bounces like a ball: up from the
        bottom edge, and back from the sides. After the drop it is faster,
        spins all the time and runs through the rainbow."""
        t, jumps = self.time, self.jumps[i]
        room, floor = self.w - self.size, self.h - self.size
        if t <= jumps[0][0]:
            y = self.h
        else:
            n = next((n for n, jump in enumerate(jumps) if t < jump[0] + jump[1]), len(jumps) - 1)
            at, long, high = jumps[n]
            p = (t - at) / long                     # past 1 at the end: through the floor
            y = floor - 4 * high * p * (1 - p)
            if n == 0 and p < 0.5:                  # the first time it comes from below
                y += self.size * (1 - 2 * p)
        speed, x = self.ways[i]
        x = (x + speed * (t + 1.2 * max(0.0, t - DROP))) % (2 * room)
        x = x if x <= room else 2 * room - x
        if t >= DROP:
            picture = 1 + int((t - DROP) * PACE * 1.7 + i * 7) % (PICTURES - 1)
            hue = int((t * 0.25 + (t - DROP) * 1.4 + i / self.count) * HUES) % HUES
            return picture, hue, round(x), round(y)
        turn = 2 * (PICTURES - 1) / PACE + LOOKS
        at = (t + i * 0.83) % turn
        picture = 1 + int(at * PACE) % (PICTURES - 1) if at < turn - LOOKS else 0
        return picture, int((t * 0.25 + i / self.count) * HUES) % HUES, round(x), round(y)

    def picture(self, i: int, hue: int) -> bytes:
        grey, shape, _at = self.pictures[i]
        return ImageChops.darker(grey.point(self.colours[hue]), shape).tobytes()

# ── On the screen ──────────────────────────────────────────

class _Song:
    """Somebody's own song, played by Windows itself (MCI)."""

    def __init__(self, path: Path):
        import ctypes
        self._send = ctypes.WinDLL("winmm").mciSendStringW
        self._say(f'open "{path}" type mpegvideo alias newyear')
        try:
            self._say("set newyear time format milliseconds")
            long = int(self._say("status newyear length"))
            self.volume(1.0)
            self.offset = SONG_FROM if long > (SONG_FROM + END) * 1000 else 0
            self._say(f"play newyear from {round(self.offset * 1000)}")
        except (OSError, ValueError):
            self.stop()
            raise

    def _say(self, words: str) -> str:
        import ctypes
        answer = ctypes.create_unicode_buffer(128)
        problem = self._send(words, answer, 128, None)
        if problem:
            raise OSError(f"MCI {problem}: {words.split()[0]}")
        return answer.value

    def volume(self, part: float) -> None:
        """Half of what is possible at most: it comes unasked."""
        self._say(f"setaudio newyear volume to {round(500 * max(0.0, min(1.0, part)))}")

    def at(self) -> float:
        """Where the show is, going by the song."""
        return int(self._say("status newyear position")) / 1000 - self.offset

    def stop(self) -> None:
        try:
            self._say("close newyear")
        except OSError:
            pass

    @classmethod
    def find(cls) -> "_Song | None":
        """Your own song first, else the one that comes with the app."""
        places = [Path(config.DATA_DIR) / (SONG + kind) for kind in (".mp3", ".wav")]
        for path in places + [_asset("song.mp3")]:
            if path.is_file():
                try:
                    return cls(path)
                except (OSError, ValueError, AttributeError) as exc:
                    print(f"[celebration] {exc}")
        return None


class Greeting:
    """Puts the show on screen and handles clicks."""

    def __init__(self, mgr, year: int, threaded: bool = True, hold: bool = False):
        """hold: get it ready, but start only on go() (after the joke)."""
        from desktop_widgets.ui import glass, layered, motion
        from desktop_widgets.services import screens
        self.mgr, self.threaded, self._motion, self.held = mgr, threaded, motion, hold
        self.on_end = None                          # on_end(whole): called once it is gone; whole: it ran to its end
        self._whole = False
        root = mgr.root
        self.left, self.top, right, bottom = screens.area_for(root, root.winfo_pointerx(), root.winfo_pointery())
        self.w, self.h = right - self.left, bottom - self.top
        self.scale = scale = max(0.6, min(2.2, min(self.h / 1080, self.w / 1300)))
        self._window_class = layered.LayeredWindow
        self._cats: list = []
        self._letters: list = []                    # [window, bytes, size, opacity] of the year and the greeting
        self._windows = [self._window(0, 0, self.w, self.h)]        # the sky
        self.win = self._windows[0].win
        self.show: _Show | None = None
        self._slot: dict = {}
        self._lock = threading.Lock()
        self._song: _Song | None = None
        self._loud = 1.0
        self._after = None
        self._start = 0.0
        self._frames = 0
        animate = motion.enabled()
        behind = glass.behind(self.left, self.top, self.w, self.h)
        light = behind is not None and ImageColor.getcolor(behind, "L") > 165
        motion._fine_timer(True)

        def make():
            try:
                self._slot["show"] = _Show(self.w, self.h, scale, animate, year, light)
            except Exception as exc:
                print(f"[celebration] {exc}")
                self._slot["failed"] = True
        if threaded:
            threading.Thread(target=make, name="celebration", daemon=True).start()
        else:
            make()
        self._tick()

    def _window(self, x: int, y: int, w: int, h: int, keys: bool = False):
        """Clicks go through it. keys: this one can listen to Esc."""
        window = self._window_class(self.mgr.root, self.left + x, self.top + y, w, h, click_through=not keys)
        window.win.bind("<Escape>", lambda e: self.close())
        return window

    def _open(self, show: _Show) -> None:
        """Prepared: a window for everything, the last one in front."""
        self.show = show
        size, writing = show.size, show.writing
        for _ in range(show.count):
            window = self._window(0, 0, size, size)
            window.show_bytes(bytes(size * size * 4), size, size, 0)
            self._cats.append([window, None, b""])  # window, what it shows, and the bytes of that
        for image, (x, y) in [(layer, writing.at) for layer in writing.layers] + [(writing.words, writing.words_at)]:
            window, data = self._window(x, y, *image.size, keys=image is writing.words), _ready(image)
            window.show_bytes(data, *image.size, 0)
            self._letters.append([window, data, image.size, 0, (x, y), (0, 0)])
        self._windows += [*(cat[0] for cat in self._cats), *(letters[0] for letters in self._letters)]
        self._letters[-1][0].win.focus_force()      # Esc closes it
        self._start = time.perf_counter()
        if show.sky and self.threaded:
            self._song = _Song.find()
            self._start = time.perf_counter()       # opening the file took a moment
            self._slot["start"] = self._start
            threading.Thread(target=_render_loop, args=(self._slot, self._lock, show.sky, self._start),
                             name="fireworks", daemon=True).start()

    def _follow_song(self, now: float) -> None:
        """Keep in step with the song, so the drop comes when the song drops."""
        try:
            at = self._song.at()
        except (OSError, ValueError):
            return
        late = at - self.show.time
        if at > 0.3 and 0.03 < abs(late) < 1.0 and self.show.closed_at is None:
            self._start = now - at
            self._slot["start"] = self._start
            self.show.time = at

    def _fade_song(self) -> None:
        """Softer in the last seconds, or as soon as it is closed."""
        loud = min(self.show.opacity, _soft((END - self.show.time) / 2.5))
        if self._song and abs(loud - self._loud) > 0.04:
            self._loud = loud
            self._song.volume(loud)

    def _put(self, window, data: bytes, size: tuple, y: int, opacity: int) -> None:
        """Only what is above the bottom edge of the screen (a taskbar or another screen is below it)."""
        w, h = size
        rows = min(h, self.h - y)
        window.y = self.top + y
        if rows > 0:
            window.show_bytes(data if rows == h else data[:rows * w * 4], w, rows, opacity)
        else:
            window.show_bytes(bytes(4), 1, 1, 0)

    def _draw(self) -> None:
        show, whole = self.show, self.show.opacity
        with self._lock:
            sky = self._slot.pop("frame", None)
        if sky is not None:
            self._windows[0].show_bytes(sky, self.w, self.h, round(255 * whole))
        for i, cat in enumerate(self._cats):
            picture, hue, x, y = show.cat(i)
            if cat[1] != (picture, picture or hue):         # while it spins, the colour changes along with that
                cat[1:] = (picture, picture or hue), show.picture(picture, hue)
            shape, (dx, dy) = show.pictures[picture][1:]
            cat[0].x = self.left + x + dx
            self._put(cat[0], cat[2], shape.size, y + dy, round(255 * whole))
        year, twinkle, words = show.shown()
        shift = show.shake()
        for letters, part in zip(self._letters, (year, year * (0.45 + 0.55 * twinkle),
                                                 year * (1 - 0.55 * twinkle), words)):
            opacity = round(255 * part * whole)
            if opacity != letters[3] or shift != letters[5]:
                window, data, size, _before, (x, y), _moved = letters
                letters[3], letters[5] = opacity, shift
                window.x, window.y = self.left + x + shift[0], self.top + y + shift[1]
                window.show_bytes(data, *size, opacity)

    def _tick(self) -> None:
        self._after = None
        began = time.perf_counter()
        try:
            if not self.win.winfo_exists():
                return
            if self.show is None:
                if "failed" in self._slot:
                    return self._destroy()
                if "show" in self._slot and not self.held:
                    self._open(self._slot.pop("show"))
            else:
                self.show.time = began - self._start if self.threaded else self.show.time + 1 / 30
                self._frames += 1
                if self._song and self._frames % 15 == 0:
                    self._follow_song(began)
                if self.show.finished:
                    self._whole = self.show.closed_at is None
                    return self._destroy()
                if self.show.sky and not self.threaded:      # tests: draw right here
                    self.show.sky.advance(self.show.time)
                    self._slot["frame"] = self.show.sky.frame()
                self._draw()
                self._fade_song()
            self._after = self._motion.next_frame(self.win, self._tick, began)
        except Exception as exc:
            print(f"[celebration] {exc}")
            self._destroy()

    def go(self) -> None:
        """Start, after the joke."""
        self.held = False

    @property
    def gone(self) -> bool:
        return self._motion is None

    def close(self) -> None:
        if self.show is None:
            return self._destroy()
        if self.show.closed_at is None:
            self.show.closed_at = self.show.time
    
    def _destroy(self) -> None:
        if self._motion is None:
            return
        if self._song:
            self._song.stop()
            self._song = None
        if self.show is not None and self.show.sky:
            self.show.sky.release()
        self._motion._fine_timer(False)
        self._motion = None
        try:
            if self._after:
                self.win.after_cancel(self._after)
        except Exception:
            pass
        self._after = None
        for window in self._windows:
            window.destroy()
        if self.on_end:
            then, self.on_end = self.on_end, None
            then(self._whole)
