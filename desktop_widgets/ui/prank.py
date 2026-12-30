"""The joke before the New Year show.

The screen goes dark and a deep hum starts: something scary is here. A
mysterious hacker comes up in the corner of the screen and types in a comic
speech bubble, bobbing up and down like a sprite in an old game while he talks.
He likes your widgets, sucks them into his laptop and plants a "virus": pop-ups
that count up and up until the screen is full. Then it all goes black, the cat
comes up and says it was a joke, and the show starts.

Nothing happens to anything: the widgets are only made invisible while their
pictures fly, and come back however it ends. Esc ends it all at any moment.
Everything is drawn in small windows of its own on the main thread. The sounds
play on a thread of their own: Windows takes a while to start every sound.
"""
from __future__ import annotations

import math
import queue
import random
import threading
import time

from PIL import Image, ImageDraw

from desktop_widgets.ui.celebration import _asset, _font, _photo, _ready, _soft

CPS = 24                        # letters typed per second
BOB = 0.15                      # seconds a step of the bobbing lasts: two steps, like an old game
FLY = 0.85                      # seconds a widget takes to be sucked up
COUNTS = (1, 2, 3, 10, 40, 400, 1000, 9999, 99999)      # then bigger and bigger
MOST_POPUPS = 140
MOST_FLYING = 30                # more widgets go along with the last ones
INK = (22, 22, 28, 255)


def _comic(size: float):
    return _font("comicbd.ttf", size)


def _number(n: int) -> str:
    return f"{n:,}".replace(",", " ")


# ── Sounds ─────────────────────────────────────────────────

class _Sounds:
    """Short sounds that may overlap (several voices of each), played by
    Windows (MCI) on a thread of their own. silent: for the tests, which only
    note what would sound."""

    VOICES = {"type": 3, "pop": 5, "slurp": 3, "thud": 1, "off": 1, "tada": 1, "dread": 1}

    def __init__(self, silent: bool = False):
        self.played: list[str] = []
        self._queue: queue.Queue = queue.Queue()
        self._name = f"dwprank{id(self) % 100000}"
        self.silent = silent
        if not silent:
            threading.Thread(target=self._run, name="prank sounds", daemon=True).start()

    def play(self, name: str) -> None:
        if self.silent:
            self.played.append(name)
        elif self._queue.qsize() < 8:           # behind: skip rather than lag
            self.played.append(name)
            self._queue.put(name)

    def close(self) -> None:
        self._queue.put(None)

    def _run(self) -> None:
        try:
            import ctypes
            send = ctypes.WinDLL("winmm").mciSendStringW
        except (OSError, AttributeError):
            return
        opened, turn = [], {}
        for name, voices in self.VOICES.items():
            for i in range(voices):
                alias = f"{self._name}_{name}{i}"
                if send(f'open "{_asset(name + ".wav")}" type waveaudio alias {alias}', None, 0, None) == 0:
                    opened.append(alias)
        try:
            while True:
                name = self._queue.get()
                if name is None:
                    break
                i = turn.get(name, 0)
                turn[name] = (i + 1) % self.VOICES[name]
                send(f"play {self._name}_{name}{i} from 0", None, 0, None)
        finally:
            for alias in opened:
                send(f"close {alias}", None, 0, None)


# ── Pictures ───────────────────────────────────────────────

class _Bubble:
    """A comic speech bubble for one line, with its tail down to the left. Drawn
    once at twice the size (smooth edges); picture(n) has the first n letters."""

    def __init__(self, text: str, s: float, width: float):
        self.text, k = text, 2
        self.font = _comic(30 * s)
        pad, self.line = round(24 * s), round(40 * s)
        words, lines = text.split(" "), [""]
        for word in words:
            wider = f"{lines[-1]} {word}".strip()
            if lines[-1] and self.font.getlength(wider) > width - 2 * pad:
                lines.append(word)
            else:
                lines[-1] = wider
        self.lines = lines
        edge, tail, left = max(2, round(3.5 * s)), round(56 * s), round(30 * s)
        bw = round(max(self.font.getlength(line) for line in lines) + 2 * pad)
        bh = round(len(lines) * self.line + 2 * pad - 6 * s)
        size = left + bw + 2 * edge, bh + tail + 2 * edge
        big = Image.new("RGBA", (size[0] * k, size[1] * k))
        d = ImageDraw.Draw(big)
        box = (left + edge, edge, left + edge + bw, edge + bh)
        tip = (edge, size[1] - edge)
        wedge = [(box[0] + bw * 0.16, box[3] - 4 * s), (box[0] + bw * 0.16 + 46 * s, box[3] - 4 * s), tip]
        radius = min(bh / 2, 36 * s)
        wedge = [(x * k, y * k) for x, y in wedge]
        d.rounded_rectangle([v * k for v in (box[0] - edge, box[1] - edge, box[2] + edge, box[3] + edge)],
                            radius=round((radius + edge) * k), fill=INK)
        for end in (wedge[0], wedge[1]):        # the tail's outline: half of it stays out
            d.line([end, wedge[2]], fill=INK, width=2 * edge * k)
        d.ellipse([wedge[2][0] - edge * k, wedge[2][1] - edge * k, wedge[2][0] + edge * k, wedge[2][1] + edge * k], fill=INK)
        d.polygon(wedge, fill=(255, 255, 255, 255))
        d.rounded_rectangle([v * k for v in box], radius=round(radius * k), fill=(255, 255, 255, 255))
        self.base = big.reduce(k)
        self.tip, self.at = tip, (box[0] + pad, box[1] + pad - 4 * s)
        self.size = self.base.size
        # When each letter appears: a moment longer after . , ! ?
        self.times, t = [], 0.0
        for letter in text:
            self.times.append(t)
            t += 1 / CPS + (0.2 if letter in ".,!?" else 0)
        self.long = t

    def picture(self, n: int) -> bytes:
        image = self.base.copy()
        d, left = ImageDraw.Draw(image), n
        for i, line in enumerate(self.lines):
            if left <= 0:
                break
            d.text((self.at[0], self.at[1] + i * self.line), line[:left], font=self.font, fill=INK)
            left -= len(line) + 1
        return _ready(image)

    def typed(self, age: float) -> int:
        return sum(1 for t in self.times if t <= age)

    def word_starts(self, before: int, now: int) -> int:
        """How many words began between letter `before` and `now`: each gets a drrr."""
        return sum(1 for i in range(before, now) if self.text[i] != " " and (i == 0 or self.text[i - 1] == " "))


def _popup(s: float, number: int, line: str) -> tuple[Image.Image, tuple]:
    """An obviously fake error window, in comic style. Gives the picture and
    where its progress bar goes."""
    w, h, pad = round(330 * s), round(170 * s), round(14 * s)
    k, edge = 2, max(2, round(3 * s))
    big = Image.new("RGBA", ((w + 2 * pad) * k, (h + 2 * pad) * k))
    d = ImageDraw.Draw(big)

    def box(x0, y0, x1, y1):
        return [round(v * k) for v in (x0 + pad, y0 + pad, x1 + pad, y1 + pad)]
    d.rounded_rectangle(box(5 * s, 7 * s, w + 5 * s, h + 7 * s), radius=round(12 * s * k), fill=(0, 0, 0, 90))   # shadow
    d.rounded_rectangle(box(0, 0, w, h), radius=round(12 * s * k), fill=(240, 240, 244, 255), outline=INK, width=edge * k)
    d.rounded_rectangle(box(0, 0, w, 36 * s), radius=round(12 * s * k), fill=(228, 40, 58, 255), outline=INK, width=edge * k)
    d.rectangle(box(edge, 22 * s, w - edge, 36 * s - edge), fill=(228, 40, 58, 255))
    d.line(box(0, 36 * s, w, 36 * s), fill=INK, width=edge * k)
    d.text(box(14 * s, 18 * s, 0, 0)[:2], "VIRUS.EXE", font=_comic(17 * s * k), fill=(255, 255, 255, 255), anchor="lm")
    x0 = w - 34 * s
    d.rectangle(box(x0, 8 * s, x0 + 22 * s, 30 * s), fill=(255, 255, 255, 255), outline=INK, width=edge * k)
    d.text(box(x0 + 11 * s, 19 * s, 0, 0)[:2], "X", font=_comic(15 * s * k), fill=INK, anchor="mm")
    d.polygon([tuple(box(x, y, 0, 0)[:2]) for x, y in ((48 * s, 52 * s), (80 * s, 106 * s), (16 * s, 106 * s))],
              fill=(255, 206, 0, 255), outline=INK, width=edge * k)
    d.text(box(48 * s, 88 * s, 0, 0)[:2], "!", font=_comic(30 * s * k), fill=INK, anchor="mm")
    size = 15
    while size > 9 and _comic(size * s * k).getlength(line) > (w - 108 * s) * k:
        size -= 1
    d.text(box(96 * s, 58 * s, 0, 0)[:2], line, font=_comic(size * s * k), fill=INK, anchor="lm")
    unit = "VIRUS" if number == 1 else "VIRUSES"
    d.text(box(96 * s, 90 * s, 0, 0)[:2], f"{_number(number)} {unit}", font=_comic(25 * s * k), fill=(200, 20, 40, 255), anchor="lm")
    bar = box(16 * s, 124 * s, w - 16 * s, 150 * s)
    d.rectangle(bar, fill=(255, 255, 255, 255), outline=INK, width=edge * k)
    image = big.reduce(k)
    inner = tuple(round(v / k) for v in bar)
    return image, (inner[0] + edge + 1, inner[1] + edge + 1, inner[2] - edge - 1, inner[3] - edge - 1)


def _fill_bar(image: Image.Image, bar: tuple, part: float, t: float) -> bytes:
    """The bar filled this far, with stripes that move."""
    out = image.copy()
    x0, y0, x1, y1 = bar
    end = x0 + round((x1 - x0) * max(0.0, min(1.0, part)))
    if end > x0:
        strip = Image.new("RGBA", (end - x0 + 1, y1 - y0 + 1), (228, 40, 58, 255))
        d, high = ImageDraw.Draw(strip), y1 - y0 + 1
        step = max(6, high)
        for x in range(-2 * step + int(t * 40) % (2 * step), strip.width, 2 * step):
            d.polygon([(x, high), (x + step, 0), (x + 2 * step, 0), (x + step, high)], fill=(255, 196, 0, 255))
        out.paste(strip, (x0, y0))
    return _ready(out)


def _virus_file(s: float) -> Image.Image:
    """The file he leaves behind: a page with a bug on it, and its name."""
    k, w, h = 2, round(78 * s), round(96 * s)
    font = _comic(15 * s * k)
    name = "not_a_virus.exe"
    width = max(w, round(font.getlength(name) / k)) + round(16 * s)
    big = Image.new("RGBA", (width * k, (h + round(34 * s)) * k))
    d = ImageDraw.Draw(big)
    x0, edge, fold = (width - w) / 2, max(2, round(3 * s)), 22 * s

    def p(x, y):
        return round((x0 + x) * k), round(y * k)
    d.polygon([p(0, 0), p(w - fold, 0), p(w, fold), p(w, h), p(0, h)], fill=(255, 255, 255, 255), outline=INK, width=edge * k)
    d.polygon([p(w - fold, 0), p(w - fold, fold), p(w, fold)], fill=(210, 210, 216, 255), outline=INK, width=edge * k)
    cx, cy, r = w / 2, h * 0.58, 17 * s
    for side in (-1, 1):                    # legs
        for dy in (-9, 0, 9):
            d.line([p(cx, cy + dy * s), p(cx + side * 27 * s, cy + dy * s * 1.6)], fill=INK, width=round(3 * s * k))
    d.ellipse([*p(cx - r, cy - r * 1.15), *p(cx + r, cy + r * 1.15)], fill=(214, 30, 50, 255), outline=INK, width=edge * k)
    d.ellipse([*p(cx - 9 * s, cy - r * 1.6), *p(cx + 9 * s, cy - r * 0.8)], fill=INK)      # head
    d.line([p(cx, cy - r * 0.9), p(cx, cy + r * 1.1)], fill=INK, width=round(2.5 * s * k))
    tx, ty = width / 2 * k, (h + 18 * s) * k
    d.text((tx, ty), name, font=font, fill=(255, 255, 255, 255), anchor="mm", stroke_width=round(3 * s * k), stroke_fill=INK)
    return big.reduce(k)


def _dark(w: int, h: int) -> bytes:
    """Dark over everything, darker and a little red towards the edges."""
    small = Image.radial_gradient("L").resize((max(2, w // 8), max(2, h // 8)), Image.Resampling.BILINEAR)
    cover = small.point(lambda v: round(125 + 110 * min(1.0, v / 181) ** 1.6))
    tint = small.point(lambda v: round(26 * min(1.0, v / 181)))
    image = Image.merge("RGBA", (tint, Image.new("L", small.size), Image.new("L", small.size, 4), cover))
    return _ready(image.resize((w, h), Image.Resampling.BILINEAR))


def _scaled(image: Image.Image, k: float) -> Image.Image:
    return image.resize((max(2, round(image.width * k)), max(2, round(image.height * k))), Image.Resampling.BILINEAR)


# ── The joke ───────────────────────────────────────────────

class Prank:
    """Plays the joke over the screen the greeting is on, then starts it."""

    def __init__(self, mgr, greeting, threaded: bool = True, sounds: _Sounds | None = None):
        from desktop_widgets.ui import layered, motion
        self.mgr, self.greeting, self.threaded, self._motion = mgr, greeting, threaded, motion
        self.left, self.top, self.w, self.h, self.s = greeting.left, greeting.top, greeting.w, greeting.h, greeting.scale
        self._window_class = layered.LayeredWindow
        self.sounds = sounds or _Sounds(silent=not threaded)
        self.rnd = random.Random()
        self._windows: list = []
        self._hidden: list = []                 # [window of a widget, how visible it was]
        self.targets = self._take_pictures()    # before anything of ours is on screen
        self._flights: list = []                # [window, picture, small one, (x, y, w, h), start, hidden]
        self._popups: list = []                 # [window, picture, bar, born]
        self._file = None
        self._black = None
        self._talk = None                       # [bubble, window, start, letters shown, who]
        self.t = 0.0
        self.done = False

        self._dark = self._window(0, 0, self.w, self.h, through=True)     # under all the rest
        self._dark_data, self._dark_shown = _dark(self.w, self.h), -1
        self._dark.show_bytes(self._dark_data, self.w, self.h, 0)

        hacker = _photo("hackerman.png")
        tall = round(min(self.h * 0.44, self.w * 0.42 * hacker.height / hacker.width))
        hacker = hacker.resize((round(hacker.width * tall / hacker.height), tall), Image.Resampling.LANCZOS)
        self.hacker_size = hacker.size
        self._hacker = self._window(0, self.h, *hacker.size)
        self._hacker.show_bytes(_ready(hacker), *hacker.size, 255)
        self._hacker_in = 0.0
        self.laptop = 0.8 * hacker.width, self.h - 0.58 * hacker.height        # where widgets go
        self._head = 0.3 * hacker.width, self.h - 0.76 * hacker.height          # where the bubble points
        self._hacker.win.focus_force()          # Esc ends it

        cat = _photo("thumbs_up_cat.webp")
        tall = round(min(self.h * 0.42, self.w * 0.5 * cat.height / cat.width))
        self._cat_picture = cat.resize((round(cat.width * tall / cat.height), tall), Image.Resampling.LANCZOS)
        self._cat = None
        self._cat_in = None
        self._cat_out = None

        self._start = time.perf_counter()
        self._script = self._story()
        self._wake = 0.0
        self._after = None
        self._tick()

    # ── Windows ────────────────────────────────────────────

    def _window(self, x: float, y: float, w: int, h: int, through: bool = False):
        window = self._window_class(self.mgr.root, round(self.left + x), round(self.top + y), w, h, click_through=through)
        window.win.bind("<Escape>", lambda e: self.close())
        self._windows.append(window)
        return window

    def _drop(self, window) -> None:
        if window in self._windows:
            self._windows.remove(window)
            window.destroy()

    # ── The widgets ────────────────────────────────────────

    def _take_pictures(self) -> list:
        """[window, (x, y, w, h) on the screen, picture] of every widget on this
        screen, nearest to the hacker first."""
        import tkinter as tk
        try:
            widgets = list(self.mgr.all_widgets())
        except AttributeError:
            return []
        found = []
        for widget in widgets:
            win = getattr(widget, "win", None)
            try:
                if win is None or not win.winfo_viewable():
                    continue
                x, y, w, h = win.winfo_rootx(), win.winfo_rooty(), win.winfo_width(), win.winfo_height()
                if float(win.attributes("-alpha")) < 0.05:
                    continue
            except (tk.TclError, AttributeError, ValueError):
                continue
            cx, cy = x + w / 2 - self.left, y + h / 2 - self.top
            if w >= 8 and h >= 8 and 0 <= cx < self.w and 0 <= cy < self.h:
                found.append([win, (x - self.left, y - self.top, w, h)])
        try:
            from PIL import ImageGrab
            for item in found:
                x, y, w, h = item[1]
                box = (self.left + x, self.top + y, self.left + x + w, self.top + y + h)
                item.append(ImageGrab.grab(bbox=box, all_screens=True).convert("RGBA"))
        except Exception as exc:
            print(f"[prank] {exc}")
            return []
        found.sort(key=lambda item: math.hypot(item[1][0] + item[1][2] / 2, self.h - item[1][1] - item[1][3] / 2))
        return found

    def _hide(self, win) -> None:
        try:
            self._hidden.append([win, float(win.attributes("-alpha"))])
            self._motion._alpha(win, 0.0)
        except Exception as exc:
            print(f"[prank] {exc}")

    def _give_back(self) -> None:
        """Every widget as it was: always, however it ends."""
        while self._hidden:
            win, alpha = self._hidden.pop()
            try:
                if win.winfo_exists():
                    self._motion._alpha(win, alpha)
            except Exception as exc:
                print(f"[prank] {exc}")

    # ── What happens ───────────────────────────────────────

    def _story(self):
        """Yields how long to wait before the next step."""
        self._hacker_in = self.t
        self.sounds.play("dread")
        yield 0.9
        yield self._say("HELLO, DESKTOPWIDGETS USER...") + 0.7
        if self.targets:
            many = len(self.targets)
            yield self._say(f"I REALLY LIKE YOUR COLLECTION OF WIDGETS." if many > 1 else
                            "I REALLY LIKE YOUR WIDGET.") + 0.8
            yield self._say("I THINK I'LL TAKE THEM. ALL OF THEM." if many > 1 else "I THINK I'LL TAKE IT.") + 0.3
            took = self._steal()
            self._say("HEHEHE... SLUUURP!")
            yield took + 0.6
        else:
            yield self._say("NO WIDGETS ON YOUR DESKTOP? HOW SAD.") + 0.8
        yield self._say("AND NOW... A LITTLE GIFT FOR YOU!") + 0.3
        yield self._plant() + 0.5
        self._say("MWAHAHAHAHA!")
        yield from self._flood()
        yield 0.35
        self._blank()
        yield 1.4
        self._cat_in = self.t
        yield 0.55
        self.sounds.play("tada")
        yield self._say("JUST KIDDING!", cat=True) + 0.6
        yield self._say("YOUR WIDGETS ARE SAFE. HAPPY NEW YEAR!", cat=True) + 1.0
        self._finish()
        yield 0.8
        self._destroy()

    def _say(self, text: str, cat: bool = False) -> float:
        """Start typing a line in a new bubble; gives how long that takes."""
        if self._talk:
            self._drop(self._talk[1])
        bubble = _Bubble(text, self.s, min(0.36 * self.w, 560 * self.s))
        window = self._window(0, 0, *bubble.size, through=True)
        window.show_bytes(bubble.picture(0), *bubble.size, 255)
        self._talk = [bubble, window, self.t, 0, cat]
        return bubble.long

    def _steal(self) -> float:
        """Every widget flies into the laptop, one after the other."""
        flying = self.targets[:MOST_FLYING]
        gap = min(0.28, 3.2 / max(1, len(flying)))
        for i, (win, rect, picture) in enumerate(flying):
            rest = [item[0] for item in self.targets[MOST_FLYING:]] if i == len(flying) - 1 else []
            small = _scaled(picture, min(1.0, 260 * self.s / max(picture.size)))
            self._flights.append([None, picture, small, rect, self.t + i * gap, [win, *rest]])
        return (len(flying) - 1) * gap + FLY

    def _plant(self) -> float:
        picture = _virus_file(self.s)
        self._file = [self._window(0, 0, *picture.size, through=True), _ready(picture), picture.size, self.t, False]
        return 0.9

    def _flood(self):
        """Pop-ups until the screen is full: faster and faster, every one counts higher."""
        first, bar = _popup(self.s, 1, "DOWNLOADING VIRUS...")
        pw, ph = first.size
        cell = max(40, round(min(pw, ph) * 0.45))
        cols, rows = math.ceil(self.w / cell), math.ceil(self.h / cell)
        empty = {(c, r) for c in range(cols) for r in range(rows)}
        number, shown = 1, 0
        lines = ("DOWNLOADING VIRUS...", "DOWNLOADING VIRUS...", "DOWNLOADING VIRUS...", "INSTALLING VIRUS...",
                 "DOWNLOADING MORE VIRUS...", "UPLOADING YOUR WIDGETS...")
        fx, fy = (self._file_spot() if self._file else (self.w / 2, self.h / 2))
        while empty and shown < MOST_POPUPS:
            if shown == 0:
                cx, cy = fx + 40 * self.s, fy - 60 * self.s
            else:
                c, r = self.rnd.choice(sorted(empty))
                cx, cy = (c + 0.5) * cell + self.rnd.uniform(-0.3, 0.3) * cell, (r + 0.5) * cell + self.rnd.uniform(-0.3, 0.3) * cell
            x = max(-pw * 0.1, min(self.w - pw * 0.9, cx - pw / 2))
            y = max(-ph * 0.1, min(self.h - ph * 0.9, cy - ph / 2))
            number = COUNTS[shown] if shown < len(COUNTS) else number * self.rnd.randint(3, 9)
            picture, bar = (first, bar) if shown == 0 else _popup(self.s, number, lines[shown % len(lines)])
            window = self._window(x, y, *picture.size)
            window.show_bytes(_fill_bar(picture, bar, 0, self.t), *picture.size, 255)
            self._popups.append([window, picture, bar, self.t])
            empty -= {(c, r) for c in range(cols) for r in range(rows)
                      if x + 8 * self.s <= (c + 0.5) * cell <= x + pw - 22 * self.s
                      and y + 8 * self.s <= (r + 0.5) * cell <= y + ph - 22 * self.s}
            self.sounds.play("pop")
            shown += 1
            yield max(0.035, 0.55 * 0.86 ** shown)

    def _blank(self) -> None:
        """Black, all of a sudden: and behind it everything as it was."""
        black, data = self._window(0, 0, self.w, self.h), b"\x00\x00\x00\xff" * (self.w * self.h)
        black.show_bytes(data, self.w, self.h, 255)
        black.win.focus_force()
        self._black = [black, 255, data]
        self.sounds.play("off")
        for window in [w for w in self._windows if w is not black]:
            self._drop(window)
        self._popups, self._flights, self._file, self._talk = [], [], None, None
        self._hacker = self._dark = None
        self._give_back()

    def _finish(self) -> None:
        """The black goes, the cat goes down, and the show begins."""
        self._cat_out = self.t
        if self._talk:
            self._drop(self._talk[1])
            self._talk = None
        if not self.greeting.gone:
            self.greeting.go()

    def _file_spot(self) -> tuple:
        return self.w * 0.56, self.h * 0.5

    # ── Every frame ────────────────────────────────────────

    def _tick(self) -> None:
        self._after = None
        began = time.perf_counter()
        try:
            if self.done:
                return
            self.t = began - self._start if self.threaded else self.t + 1 / 30
            while not self.done and self.t >= self._wake:
                try:
                    self._wake += next(self._script)
                except StopIteration:
                    return self._destroy()
            if self.done:
                return
            self._draw()
            self._after = self._motion.next_frame(self.mgr.root, self._tick, began)
        except Exception as exc:
            print(f"[prank] {exc}")
            self.close()

    def bob(self) -> int:
        """While he talks he goes up and down, in steps, like in an old game."""
        talking = self._talk and not self._talk[4] and self.t - self._talk[2] < self._talk[0].long
        return -round(7 * self.s) if talking and int(self.t / BOB) % 2 else 0

    def _draw(self) -> None:
        t, s = self.t, self.s
        if self._dark is not None:              # it gets dark as he comes
            opacity = round(255 * _soft((t - self._hacker_in) / 1.2))
            if opacity != self._dark_shown:
                self._dark_shown = opacity
                self._dark.show_bytes(self._dark_data, self.w, self.h, opacity)
        if self._hacker is not None:
            up = 1 - math.exp(-7 * (t - self._hacker_in)) * math.cos(6 * (t - self._hacker_in))
            top = self.h - self.hacker_size[1] * min(1.05, up) + self.bob()
            self._hacker.move(self.left, round(self.top + top))
        cat = self._draw_cat()
        if self._talk:
            bubble, window, start, before, by_cat = self._talk
            n = bubble.typed(t - start)
            if n != before:
                for _ in range(bubble.word_starts(before, n)):
                    self.sounds.play("type")
                self._talk[3] = n
                window.show_bytes(bubble.picture(n), *bubble.size, 255)
            if by_cat and cat:
                x, y = cat[0] + 0.8 * cat[2], cat[1] + 0.12 * cat[3]
            else:
                x, y = self._head[0], self._head[1] + self.bob()
            window.move(round(self.left + x - bubble.tip[0]), round(self.top + y - bubble.tip[1]))
        for flight in self._flights[:]:
            self._fly(flight, t)
        if self._file:
            self._throw(t)
        for popup in self._popups[-5:]:
            window, picture, bar, born = popup
            if t - born < 1.6:
                window.show_bytes(_fill_bar(picture, bar, (t - born) / 1.3, t), *picture.size, 255)
        if self._black and self._cat_out is not None:
            opacity = round(255 * (1 - _soft((t - self._cat_out) / 0.7)))
            if opacity != self._black[1]:
                self._black[1] = opacity
                self._black[0].show_bytes(self._black[2], self.w, self.h, opacity)

    def _draw_cat(self):
        """(left, top, w, h) of the cat that comes up and says it was a joke."""
        if self._cat_in is None:
            return None
        w, h = self._cat_picture.size
        if self._cat is None:
            self._cat = self._window((self.w - w) / 2, self.h, w, h, through=True)
            self._cat.show_bytes(_ready(self._cat_picture), w, h, 255)
        age = self.t - self._cat_in
        up = 1 - math.exp(-6 * age) * math.cos(9 * age)                    # a bit too far, and back
        if self._cat_out is not None:
            up -= 2.5 * _soft((self.t - self._cat_out) / 0.6)
        top = self.h - 0.92 * h * up
        self._cat.move(round(self.left + (self.w - w) / 2), round(self.top + top))
        return (self.w - w) / 2, top, w, h

    def _fly(self, flight: list, t: float) -> None:
        window, picture, small, (x, y, w, h), start, wins = flight
        p = (t - start) / FLY
        if p < 0:
            return
        if window is None:                      # its picture takes its place, and off it goes
            window = flight[0] = self._window(x, y, w, h, through=True)
            window.show_bytes(_ready(picture), w, h, 255)
            for win in wins:
                self._hide(win)
            self.sounds.play("slurp")
            return
        if p >= 1:
            self._drop(window)
            self._flights.remove(flight)
            return
        e = p * p
        k = max(0.02, (1 - e) ** 1.4)
        size = max(2, round(w * k)), max(2, round(h * k))
        image = (small if size[0] <= small.width else picture).resize(size, Image.Resampling.BILINEAR)
        lx, ly = self.laptop
        cx = x + w / 2 + (lx - x - w / 2) * e + math.sin(p * 9) * 14 * self.s * (1 - p)
        cy = y + h / 2 + (ly - y - h / 2) * e - math.sin(math.pi * e) * 90 * self.s
        window.x, window.y = round(self.left + cx - image.width / 2), round(self.top + cy - image.height / 2)
        window.show_bytes(_ready(image), *image.size, round(255 * min(1.0, (1 - p) / 0.2)))

    def _throw(self, t: float) -> None:
        """The file flies from the laptop to the middle and lands with a thud."""
        window, data, (w, h), start, landed = self._file
        p = min(1.0, (t - start) / 0.75)
        (x0, y0), (x1, y1) = self.laptop, self._file_spot()
        x = x0 + (x1 - x0) * p
        y = y0 + (y1 - y0) * p - math.sin(math.pi * p) * 0.3 * self.h
        if p >= 1 and not landed:
            self._file[4] = True
            self.sounds.play("thud")
        window.x, window.y = round(self.left + x - w / 2), round(self.top + y - h / 2)
        window.show_bytes(data, w, h, 255)

    # ── The end ────────────────────────────────────────────

    def close(self) -> None:
        """Esc: everything back, and no show either."""
        if self.done:
            return
        self._destroy()
        if not self.greeting.gone:
            self.greeting.close()

    def _destroy(self) -> None:
        if self.done:
            return
        self.done = True
        try:
            if self._after:
                self.mgr.root.after_cancel(self._after)
        except Exception:
            pass
        self._give_back()
        self.sounds.close()
        for window in self._windows[:]:
            self._drop(window)


# ── After the show ─────────────────────────────────────────

def _button(text: str, s: float, main: bool, hover: bool) -> Image.Image:
    """A comic button: thick outline, a shadow under it, and lighter under the mouse."""
    k, font = 2, _comic(22 * s * 2)
    w, h, edge = round(font.getlength(text) / k + 44 * s), round(52 * s), max(2, round(3.5 * s))
    big = Image.new("RGBA", ((w + 8) * k, (h + 8) * k))
    d = ImageDraw.Draw(big)
    face = (255, 214, 0, 255) if main else (255, 255, 255, 255)
    if hover:
        face = tuple(min(255, v + 30) for v in face[:3]) + (255,)
    lift = 0 if hover else round(4 * s)
    d.rounded_rectangle([2 * k, (2 + lift) * k, (w + 4) * k, (h + 4) * k], radius=round(16 * s * k), fill=INK)
    d.rounded_rectangle([2 * k, 2 * k, (w + 2) * k, (h + 2 - (4 * s - lift)) * k], radius=round(16 * s * k),
                        fill=face, outline=INK, width=edge * k)
    d.text(((w / 2 + 2) * k, (h / 2 + 2 - (4 * s - lift) / 2) * k), text, font=font, fill=INK, anchor="mm")
    return big.reduce(k)


class Thanks:
    """When the show has run to its end the cat comes up again: it thanks you,
    and asks if you would give feedback. Yes opens the feedback screen, and
    once feedback is sent the hacker comes back, cross about the score, for a
    battle (battle.py). No brings him back too. Esc only closes it."""

    WAIT = 20.0                                 # no answer: the cat goes by itself

    def __init__(self, mgr, greeting, on_done=None, threaded: bool = True, sounds: _Sounds | None = None):
        from desktop_widgets.ui import layered, motion
        from desktop_widgets.services import telemetry
        self.mgr, self.on_done, self.threaded, self._motion = mgr, on_done, threaded, motion
        self.greeting = greeting
        self.left, self.top, self.w, self.h, self.s = greeting.left, greeting.top, greeting.w, greeting.h, greeting.scale
        self._window_class = layered.LayeredWindow
        self.sounds = sounds or _Sounds(silent=not threaded)
        self.ask = bool(telemetry._url()) and isinstance(getattr(mgr, "data", None), dict)
        self.answer = None                      # "yes", "no", "esc" or "none"
        self._feedback_open = False             # the feedback screen says when it is all over
        self._windows: list = []
        cat = _photo("thumbs_up_cat.webp")
        tall = round(min(self.h * 0.36, self.w * 0.45 * cat.height / cat.width))
        cat = cat.resize((round(cat.width * tall / cat.height), tall), Image.Resampling.LANCZOS)
        self.cat_size = cat.size
        self._cat = self._window((self.w - cat.width) / 2, self.h, *cat.size, through=True)
        self._cat.show_bytes(_ready(cat), *cat.size, 255)
        text = ("HEY, THANKS FOR USING DESKTOPWIDGETS! WOULD YOU LIKE TO GIVE FEEDBACK?" if self.ask
                else "HEY, THANKS FOR USING DESKTOPWIDGETS!")
        self.bubble = _Bubble(text, self.s, min(0.36 * self.w, 560 * self.s))
        self._bubble = self._window(0, 0, *self.bubble.size, through=True)
        self._typed = 0
        self.buttons: list = []                 # [window, (normal, under the mouse), answer, (x, y)]
        self.t, self.out, self.done = 0.0, None, False
        self._start = time.perf_counter()
        self._after = None
        self._tick()

    def _window(self, x, y, w, h, through=False):
        window = self._window_class(self.mgr.root, round(self.left + x), round(self.top + y), w, h, click_through=through)
        window.win.bind("<Escape>", lambda e: self.choose("esc"))
        self._windows.append(window)
        return window

    def _add_buttons(self) -> None:
        """Right of the cat; they go along when it moves."""
        x = self.w / 2 + 0.5 * self.cat_size[0] + 24 * self.s
        y = self.h - 0.92 * self.cat_size[1] + 0.45 * self.cat_size[1]
        for text, main, answer in (("YES!", True, "yes"), ("NO THANKS", False, "no")):
            looks = [_ready(image) for image in (_button(text, self.s, main, False), _button(text, self.s, main, True))]
            size = _button(text, self.s, main, False).size
            window = self._window(x, y, *size)
            window.show_bytes(looks[0], *size, 255)
            window.win.configure(cursor="hand2")
            item = [window, looks, answer, (x, y), size]
            window.win.bind("<Button-1>", lambda e, a=answer: self.choose(a))
            window.win.bind("<Enter>", lambda e, i=item: i[0].show_bytes(i[1][1], *i[4], 255))
            window.win.bind("<Leave>", lambda e, i=item: i[0].show_bytes(i[1][0], *i[4], 255))
            self.buttons.append(item)
            y += size[1] + 12 * self.s
        self.buttons[0][0].win.focus_force()     # Esc says no
        self.sounds.play("pop")

    def choose(self, answer: str) -> None:
        if self.answer is not None:
            return
        self.answer = answer
        self.out = self.t
        for item in self.buttons:
            if item[0] in self._windows:
                self._windows.remove(item[0])
                item[0].destroy()
        self.buttons = []
        if self.ask and answer in ("no", "esc"):
            from desktop_widgets.services import telemetry
            telemetry.mark_asked(self.mgr.data)
            from desktop_widgets import config
            config.save(self.mgr.data)
        if answer == "yes":
            try:
                from desktop_widgets.ui.feedback_screen import FeedbackScreen
                from desktop_widgets.version import VERSION
                FeedbackScreen(self.mgr, VERSION, on_close=self._after_feedback)
                self._feedback_open = True
            except Exception as exc:
                print(f"[thanks] {exc}")

    def _after_feedback(self, rating) -> None:
        """Feedback sent: the hacker has something to say about that score."""
        self._feedback_open = False
        if rating is not None and self._motion.enabled():
            try:
                from desktop_widgets.ui.battle import Battle
                Battle(self.mgr, self.greeting, self.on_done, threaded=self.threaded, rating=rating)
                return
            except Exception as exc:
                print(f"[thanks] {exc}")
        if self.done and self.on_done:
            self.on_done()

    def _tick(self) -> None:
        self._after = None
        began = time.perf_counter()
        try:
            if self.done:
                return
            self.t = began - self._start if self.threaded else self.t + 1 / 30
            t, (w, h) = self.t, self.cat_size
            up = 1 - math.exp(-6 * t) * math.cos(9 * t)
            if self.out is not None:
                up -= 2.5 * _soft((t - self.out) / 0.6)
                if t - self.out > 0.7:
                    return self._destroy()
            top = self.h - 0.92 * h * up
            self._cat.move(round(self.left + (self.w - w) / 2), round(self.top + top))
            if self.out is None:
                n = self.bubble.typed(t - 0.5) if t > 0.5 else 0
                if n != self._typed:
                    for _ in range(self.bubble.word_starts(self._typed, n)):
                        self.sounds.play("type")
                    self._typed = n
                    self._bubble.show_bytes(self.bubble.picture(n), *self.bubble.size, 255)
                x, y = (self.w - w) / 2 + 0.8 * w, top + 0.12 * h
                self._bubble.move(round(self.left + x - self.bubble.tip[0]), round(self.top + y - self.bubble.tip[1]))
                typed_at = 0.5 + self.bubble.long
                if self.ask and not self.buttons and t > typed_at + 0.2:
                    self._add_buttons()
                for item in self.buttons:
                    item[0].move(round(self.left + item[3][0]), round(self.top + item[3][1] + (top - (self.h - 0.92 * h))))
                if t > typed_at + (self.WAIT if self.ask else 2.5):
                    self.answer, self.out = "none", t
                    self._drop_bubble()
            else:
                self._drop_bubble()
            self._after = self._motion.next_frame(self.mgr.root, self._tick, began)
        except Exception as exc:
            print(f"[thanks] {exc}")
            self._destroy()

    def _drop_bubble(self) -> None:
        if self._bubble in self._windows:
            self._windows.remove(self._bubble)
            self._bubble.destroy()

    def _destroy(self) -> None:
        if self.done:
            return
        self.done = True
        try:
            if self._after:
                self.mgr.root.after_cancel(self._after)
        except Exception:
            pass
        self.sounds.close()
        for window in self._windows[:]:
            window.destroy()
        self._windows = []
        if self._feedback_open:
            return
        if self.answer == "no" and self._motion.enabled():
            try:
                from desktop_widgets.ui.battle import Battle
                Battle(self.mgr, self.greeting, self.on_done, threaded=self.threaded)
                return
            except Exception as exc:
                print(f"[thanks] {exc}")
        if self.on_done:
            self.on_done()
