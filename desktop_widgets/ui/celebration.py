"""New Year greeting: cats spin all around the screen, the year and the greeting
stand in the middle, and a cat comes up from below with its thumb up.

Drawn in windows with real transparency (layered.py), so there is no dark
backdrop: everything stands straight on the wallpaper. In the end the cats drop
off the screen.

Shown once per new year: the first time the app runs from 6 pm on New Year's
Eve on (through January), also if it was already running at 6 pm. It waits
while a full-screen app such as a game is in front. A click on it or Esc closes it.

Smoothness: every cat has a small window of its own and all its pictures are made
beforehand, on a background thread. Everything follows the real clock: a slow
frame is skipped, it never drags.
"""
from __future__ import annotations

import math
import random
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFilter, ImageFont

from desktop_widgets import config

YEAR_AT, WORDS_AT, THUMB_AT = 0.9, 1.6, 4.0     # when these come (s)
FALLS, END = 13.0, 15.6         # the cats drop off the screen, and all is over (s)
LAP = 7.5                       # once around the screen (s)
CLOSING = 0.35                  # closed by hand
CHECK_MS = 60_000               # while running: is it time yet?
TITLE = "Happy New Year"
MESSAGE = "I wish you all a happy new year and thank you for using DesktopWidgets."
# spinning_cat.webp: the cat looking at you, then one round of spinning
CELL, COLUMNS, PICTURES, PACE = 320, 7, 43, 29      # size, per row, how many, and per second
LOOKS = 1.1                     # it looks at you this long, after spinning twice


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
    Greeting(mgr, year)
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
        mid = w / 2, h * 0.36
        box = font.getbbox(text, anchor="mm")
        room = round(60 * s)
        self.at = round(mid[0] + box[0]) - room, round(mid[1] + box[1]) - room
        size = round(box[2] - box[0]) + 2 * room, round(box[3] - box[1]) + 2 * room
        mask = Image.new("L", size)
        centre = mid[0] - self.at[0], mid[1] - self.at[1]
        ImageDraw.Draw(mask).text(centre, text, font=font, fill=255, anchor="mm")

        # Little lights all over the letters
        inside, rim = mask.load(), mask.filter(ImageFilter.FIND_EDGES).load()
        amount = round(sum(mask.resize((size[0] // 4, size[1] // 4)).histogram()[128:]) * 16 / (15 * s * s))
        spots = []
        while len(spots) < amount:
            x, y = rnd.uniform(room, size[0] - room), rnd.uniform(room, size[1] - room)
            if inside[int(x), int(y)] > 128:
                spots.append((x, y))
        edge = [(x, y) for y in range(room, size[1] - room) for x in range(room, size[0] - room) if rim[x, y] > 70]
        outline = rnd.sample(edge, min(len(edge), amount // 4))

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


# ── The cats ───────────────────────────────────────────────

def _asset(name: str) -> Image.Image:
    base = Path(sys._MEIPASS) if hasattr(sys, "_MEIPASS") else Path(__file__).resolve().parents[2]
    with Image.open(base / "desktop_widgets" / "assets" / "new_year" / name) as image:
        return image.convert("RGBA")


def _ready(image: Image.Image) -> bytes:
    """Premultiplied, blue first: as Windows wants it."""
    return image.convert("RGBa").tobytes("raw", "BGRa")


def _sticker(image: Image.Image, edge: float) -> Image.Image:
    """With a thin white edge: a dark cat is easy to see on a dark wallpaper too."""
    reach = max(1, round(edge))
    shape = image.getchannel("A").filter(ImageFilter.MaxFilter(2 * reach + 1)).filter(ImageFilter.GaussianBlur(0.8))
    out = Image.new("RGBA", image.size, (255, 255, 255, 0))
    out.putalpha(shape)
    out.alpha_composite(image)
    return out


def _spinning(size: int, edge: float) -> list[bytes]:
    sheet, room = _asset("spinning_cat.webp").convert("RGBa"), round(edge) + 2
    inner, out = size - 2 * room, []
    for i in range(PICTURES):
        x, y = i % COLUMNS * CELL, i // COLUMNS * CELL
        cat = Image.new("RGBA", (size, size))
        cat.paste(sheet.resize((inner, inner), Image.Resampling.LANCZOS, box=(x, y, x + CELL, y + CELL)).convert("RGBA"),
                  (room, room))
        out.append(_ready(_sticker(cat, edge)))
    return out


class _Track:
    """The way around the screen: up at the left, and on with the clock. Below 0
    is the way in, from under the bottom edge."""

    def __init__(self, w: int, h: int, size: int):
        self.x, self.y = size * 0.6, size * 0.6                 # the middle of a cat stays this far from the edge
        self.r = min(size * 0.8, (h - 2 * self.y) / 2, (w - 2 * self.x) / 2)
        self.wide, self.tall = w - 2 * self.x - 2 * self.r, h - 2 * self.y - 2 * self.r
        self.bend = math.pi / 2 * self.r
        self.length = 2 * (self.wide + self.tall) + 4 * self.bend
        self.way_in = self.y + self.r + size / 2

    def spot(self, s: float) -> tuple:
        x0, y0, r = self.x, self.y, self.r
        x1, y1 = x0 + 2 * r + self.wide, y0 + 2 * r + self.tall
        if s >= 0:
            s %= self.length
        # every side, with the middle of the bend after it and the angle where that starts
        for straight, x, y, dx, dy, cx, cy, angle in (
                (self.tall, x0, y1 - r, 0, -1, x0 + r, y0 + r, math.pi),
                (self.wide, x0 + r, y0, 1, 0, x1 - r, y0 + r, -math.pi / 2),
                (self.tall, x1, y0 + r, 0, 1, x1 - r, y1 - r, 0.0),
                (self.wide, x1 - r, y1, -1, 0, x0 + r, y1 - r, math.pi / 2)):
            if s <= straight:
                return x + dx * s, y + dy * s
            s -= straight
            if s <= self.bend:
                angle += s / max(1e-6, r)
                return cx + r * math.cos(angle), cy + r * math.sin(angle)
            s -= self.bend
        return x0, y1 - r


class _Show:
    """What is where at any moment: plain numbers and pictures only (no Tk), so
    another thread can prepare it."""

    def __init__(self, w: int, h: int, scale: float, animate: bool, year: int, light: bool = False):
        self.w, self.h, self.scale, self.animate = w, h, scale, animate
        self.time = 0.0
        self.closed_at = None                       # closed by hand: fades out from here
        self.writing = _Writing(w, h, scale, year, light)
        self.size = round(190 * scale)
        self.track = _Track(w, h, self.size)
        self.count = max(4, round(self.track.length / (1.6 * self.size))) if animate else 0
        self.pictures = _spinning(self.size, 2 * scale) if animate else []
        thumb = _asset("thumbs_up_cat.webp")
        below = self.writing.words_at[1] + self.writing.words.height - 50 * scale      # under the greeting
        tall = round(max(120, min(400 * scale, (h - below) / 0.92, w * 0.8 * thumb.height / thumb.width)))
        thumb = thumb.convert("RGBa").resize((round(thumb.width * tall / thumb.height), tall), Image.Resampling.LANCZOS)
        self.thumb, self.thumb_size = thumb.tobytes("raw", "BGRa"), thumb.size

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
        t, gone = self.time, 1 - _soft((self.time - FALLS - 0.6) / 0.6)
        if not self.animate:
            return _soft(t / 0.4) * gone, 0.5, _soft(t / 0.4) * gone
        return _soft((t - YEAR_AT) / 0.6) * gone, 0.5 + 0.5 * math.sin(t * 4.2), _soft((t - WORDS_AT) / 0.6) * gone

    def cat(self, i: int) -> tuple:
        """(picture, left, top) of cat i."""
        track, turn = self.track, 2 * (PICTURES - 1) / PACE + LOOKS
        drops = FALLS + (i * 5 % self.count) / self.count * 0.7         # not one after the other
        t = min(self.time, drops)
        x, y = track.spot(track.length * (t / LAP - i / self.count) - track.way_in)
        y -= abs(math.sin(t * 7 + i)) * 0.07 * self.size                # a little dance
        fall = max(0.0, self.time - drops)
        if fall:
            y += (1700 * fall - 480) * fall * self.scale
            x += (self.w / 2 - x) * 0.12 * fall
        at = (self.time + i * 0.83) % turn
        picture = 1 + int(at * PACE) % (PICTURES - 1) if at < turn - LOOKS else 0
        return picture, round(x - self.size / 2), round(y - self.size / 2)

    def thumb_top(self) -> int:
        """The cat with its thumb up looks over the bottom edge."""
        t, tall = self.time - THUMB_AT, self.thumb_size[1]
        if not self.animate:
            return round(self.h - 0.88 * tall)
        if t <= 0:
            return self.h
        up = 1 - math.exp(-6 * t) * math.cos(9 * t)                     # a bit too far, and back
        up += 0.05 * abs(math.sin(t * 5)) * _soft(t - 1)
        away = max(0.0, self.time - FALLS - 0.5) / 0.4
        return round(self.h - 0.88 * tall * (up - (1.1 * away * away - 0.25 * away if away else 0)))


# ── On the screen ──────────────────────────────────────────

class Greeting:
    """Puts the show on screen and handles clicks."""

    def __init__(self, mgr, year: int, threaded: bool = True):
        from desktop_widgets.ui import glass, layered, motion
        from desktop_widgets.services import screens
        self.mgr, self.threaded, self._motion = mgr, threaded, motion
        root = mgr.root
        self.left, self.top, right, bottom = screens.area_for(root, root.winfo_pointerx(), root.winfo_pointery())
        self.w, self.h = right - self.left, bottom - self.top
        scale = max(0.6, min(2.2, min(self.h / 1080, self.w / 1300)))
        self._window_class = layered.LayeredWindow
        self._cats: list = []
        self._letters: list = []                    # [window, bytes, size, opacity] of the year and the greeting
        self._thumb = None
        self._windows = [self._window(0, 0, 1, 1)]  # the first one only keeps the clock
        self.win = self._windows[0].win
        self.show: _Show | None = None
        self._slot: dict = {}
        self._after = None
        self._start = 0.0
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

    def _window(self, x: int, y: int, w: int, h: int):
        window = self._window_class(self.mgr.root, self.left + x, self.top + y, w, h)
        window.win.bind("<Button-1>", lambda e: self.close())
        window.win.bind("<Escape>", lambda e: self.close())
        return window

    def _open(self, show: _Show) -> None:
        """Prepared: a window for everything, the last one in front."""
        self.show = show
        size, writing = show.size, show.writing
        for _ in range(show.count):
            self._cats.append(self._window(0, 0, size, size))
            self._cats[-1].show_bytes(show.pictures[0], size, size, 0)
        for image, (x, y) in [(layer, writing.at) for layer in writing.layers] + [(writing.words, writing.words_at)]:
            window, data = self._window(x, y, *image.size), _ready(image)
            window.show_bytes(data, *image.size, 0)
            self._letters.append([window, data, image.size, 0])
        self._thumb = self._window(round((self.w - show.thumb_size[0]) / 2), 0, *show.thumb_size)
        self._thumb.show_bytes(show.thumb, *show.thumb_size, 0)
        self._windows += [*self._cats, *(letters[0] for letters in self._letters), self._thumb]
        self._letters[-1][0].win.focus_force()      # Esc closes it
        self._start = time.perf_counter()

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
        for i, window in enumerate(self._cats):
            picture, x, y = show.cat(i)
            window.x = self.left + x
            self._put(window, show.pictures[picture], (show.size, show.size), y, round(255 * whole))
        year, twinkle, words = show.shown()
        for letters, part in zip(self._letters, (year, year * (0.45 + 0.55 * twinkle),
                                                 year * (1 - 0.55 * twinkle), words)):
            opacity = round(255 * part * whole)
            if opacity != letters[3]:
                window, data, size, _before = letters
                letters[3] = opacity
                window.show_bytes(data, *size, opacity)
        self._put(self._thumb, show.thumb, show.thumb_size, show.thumb_top(),
                  round(255 * whole * (1 if show.animate else words)))

    def _tick(self) -> None:
        self._after = None
        began = time.perf_counter()
        try:
            if not self.win.winfo_exists():
                return
            if self.show is None:
                if "failed" in self._slot:
                    return self._destroy()
                if "show" in self._slot:
                    self._open(self._slot.pop("show"))
            else:
                self.show.time = began - self._start if self.threaded else self.show.time + 1 / 30
                if self.show.finished:
                    return self._destroy()
                self._draw()
            self._after = self._motion.next_frame(self.win, self._tick, began)
        except Exception as exc:
            print(f"[celebration] {exc}")
            self._destroy()

    def close(self) -> None:
        if self.show is not None and self.show.closed_at is None:
            self.show.closed_at = self.show.time

    def _destroy(self) -> None:
        if self._motion is None:
            return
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
