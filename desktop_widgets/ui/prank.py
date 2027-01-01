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
LATE = 0.1                      # seconds a step may run behind before the next waits from now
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


# Every pop-up is one of these: an error box, a whole browser window with a web
# page in it ("site"), a banner ad, a tall ad down the side ("tower") or a
# notification ("toast"). Each has a bar that fills: a download, the page
# loading, a scan.
# big: what the number counts ({n} is the number), for one and for more.
POPUPS = {
    "virus":    dict(title="VIRUS.EXE", head=(228, 40, 58), icon="warn", big=("{n} VIRUS", "{n} VIRUSES"),
                     lines=("DOWNLOADING VIRUS...", "INSTALLING VIRUS...", "DOWNLOADING MORE VIRUS...",
                            "UPLOADING YOUR WIDGETS..."), bar=((228, 40, 58), (255, 196, 0))),
    "onlyhacks": dict(style="site", tab="Hackerman | OnlyHacks", url="onlyhacks.com/hackerman", head=(132, 64, 230), icon="lock", big=("{n} NEW POST", "{n} NEW POSTS"),
                     lines=("HACKERMAN POSTED NEW EXPLOITS", "SUBSCRIBE FOR MY SOURCE CODE",
                            "MY PASSWORD IS PASSWORD"), bar=((132, 64, 230), (196, 160, 255))),
    "coders":   dict(style="site", tab="CodeMatch - Find your coder", url="codematch.love/near-you", title="HOT CODERS IN YOUR AREA", head=(240, 70, 150), icon="heart", big=("{n} CODER NEARBY", "{n} CODERS NEARBY"),
                     lines=("WANT TO REVIEW YOUR CODE", "KEVIN (0.3 KM) USES NO COMMENTS",
                            "THEY USE TABS AND SPACES"), bar=((240, 70, 150), (255, 190, 220))),
    "visitor":  dict(style="site", tab="!!! YOU WON !!!", url="free-prize-winner.biz/claim?id=1", title="!!! CONGRATULATIONS !!!", head=(255, 176, 0), icon="star", big=("VISITOR #{n}", "VISITOR #{n}"),
                     lines=("YOU WON A FREE IPHONE 47!", "CLICK HERE FOR YOUR PRIZE", "YOU ARE OUR LUCKY VISITOR"),
                     bar=((255, 176, 0), (255, 240, 120))),
    "ram":      dict(style="site", tab="Download More RAM - FREE", url="downloadmoreram.com", head=(40, 180, 90), icon="chip", big=("+{n} GB RAM", "+{n} GB RAM"),
                     lines=("DOWNLOADING FREE RAM...", "100% LEGIT. TRUST ME."),
                     bar=((40, 180, 90), (170, 240, 120))),
    "cleaner":  dict(style="tower", title="PC CLEANER PRO 2027", head=(40, 110, 230), icon="warn", big=("{n} PROBLEM", "{n} PROBLEMS"),
                     lines=("YOUR PC IS 99% SLOWER!", "WE FOUND YOUR HOMEWORK"),
                     bar=((40, 110, 230), (120, 200, 255))),
    "cats":     dict(style="banner", title="SINGLE CATS NEAR YOU", head=(250, 130, 30), icon="cat", big=("{n} CAT", "{n} CATS"),
                     lines=("WANT TO SIT ON YOUR KEYBOARD", "WANT TO KNOCK OVER YOUR MUG"),
                     bar=((250, 130, 30), (255, 214, 120))),
    "warranty": dict(style="toast", title="URGENT CALL: UNKNOWN NUMBER", head=(30, 160, 110), icon="phone", big=("{n} MISSED CALL", "{n} MISSED CALLS"),
                     lines=("ABOUT YOUR MOUSE'S WARRANTY", "YOUR KEYBOARD WARRANTY ENDS"),
                     bar=((30, 160, 110), (150, 240, 200))),
}


def _icon(d, kind: str, p, s: float, k: int, edge: int) -> None:
    """The picture on the left of a pop-up, in a 64 by 54 box: p(x, y) places it."""
    def at(points):
        return [p(x, y) for x, y in points]
    line = dict(outline=INK, width=edge * k)
    if kind == "warn":
        d.polygon(at(((48, 52), (80, 106), (16, 106))), fill=(255, 206, 0, 255), **line)
        d.text(p(48, 88), "!", font=_comic(30 * s * k), fill=INK, anchor="mm")
    elif kind == "heart":
        d.ellipse([*p(18, 56), *p(48, 86)], fill=(240, 50, 110, 255), **line)
        d.ellipse([*p(48, 56), *p(78, 86)], fill=(240, 50, 110, 255), **line)
        d.polygon(at(((20, 78), (76, 78), (48, 108))), fill=(240, 50, 110, 255))
        d.line(at(((20, 78), (48, 108), (76, 78))), fill=INK, width=edge * k)
    elif kind == "star":
        pts = [(48 + math.cos(math.radians(-90 + 36 * i)) * (28 if i % 2 == 0 else 12),
                81 + math.sin(math.radians(-90 + 36 * i)) * (28 if i % 2 == 0 else 12)) for i in range(10)]
        d.polygon(at(pts), fill=(255, 214, 0, 255), **line)
    elif kind == "lock":
        d.arc([*p(32, 50), *p(64, 84)], 180, 360, fill=INK, width=round(5 * s * k))
        d.rounded_rectangle([*p(24, 68), *p(72, 106)], radius=round(5 * s * k), fill=(132, 64, 230, 255), **line)
        d.ellipse([*p(43, 80), *p(53, 90)], fill=INK)
    elif kind == "chip":
        for i in range(4):
            for x0, x1 in ((14, 22), (74, 82)):
                d.line(at(((x0, 64 + i * 11), (x1, 64 + i * 11))), fill=INK, width=round(3 * s * k))
        d.rounded_rectangle([*p(22, 56), *p(74, 106)], radius=round(4 * s * k), fill=(40, 180, 90, 255), **line)
        d.text(p(48, 81), "RAM", font=_comic(13 * s * k), fill=(255, 255, 255, 255), anchor="mm")
    elif kind == "cat":
        d.polygon(at(((22, 70), (26, 48), (42, 62))), fill=(250, 130, 30, 255), **line)
        d.polygon(at(((74, 70), (70, 48), (54, 62))), fill=(250, 130, 30, 255), **line)
        d.ellipse([*p(18, 56), *p(78, 106)], fill=(250, 130, 30, 255), **line)
        for x in (36, 60):
            d.ellipse([*p(x - 4, 74), *p(x + 4, 84)], fill=INK)
        d.polygon(at(((44, 88), (52, 88), (48, 93))), fill=(240, 80, 120, 255))
    elif kind == "phone":
        d.rounded_rectangle([*p(30, 50), *p(66, 108)], radius=round(6 * s * k), fill=(60, 60, 70, 255), **line)
        d.rectangle([*p(35, 58), *p(61, 96)], fill=(150, 240, 200, 255))
        d.text(p(48, 77), "!", font=_comic(22 * s * k), fill=INK, anchor="mm")


def _fit(text: str, size: float, room: float, smallest: float, s: float, k: int):
    while size > smallest and _comic(size * s * k).getlength(text) > room * k:
        size -= 1
    return _comic(size * s * k)


def _error_box(s: float, number: int, line: str, kind: str = "virus") -> tuple[Image.Image, tuple]:
    """An obviously fake error window, in comic style. Gives the picture and
    where its progress bar goes."""
    spec = POPUPS[kind]
    w, h, pad = round(330 * s), round(170 * s), round(14 * s)
    k, edge = 2, max(2, round(3 * s))
    big = Image.new("RGBA", ((w + 2 * pad) * k, (h + 2 * pad) * k))
    d = ImageDraw.Draw(big)

    def box(x0, y0, x1, y1):
        return [round(v * k) for v in (x0 + pad, y0 + pad, x1 + pad, y1 + pad)]

    def p(x, y):
        return box(x * s, y * s, 0, 0)[:2]
    white = (255, 255, 255, 255)
    head = (*spec.get("head", (214, 216, 224)), 255)
    d.rounded_rectangle(box(5 * s, 7 * s, w + 5 * s, h + 7 * s), radius=round(12 * s * k), fill=(0, 0, 0, 90))   # shadow
    d.rounded_rectangle(box(0, 0, w, h), radius=round(12 * s * k), fill=(240, 240, 244, 255), outline=INK, width=edge * k)
    d.rounded_rectangle(box(0, 0, w, 36 * s), radius=round(12 * s * k), fill=head, outline=INK, width=edge * k)
    d.rectangle(box(edge, 22 * s, w - edge, 36 * s - edge), fill=head)
    d.line(box(0, 36 * s, w, 36 * s), fill=INK, width=edge * k)
    x0 = w - 34 * s
    if "url" in spec:                       # a browser: the dots, and an address bar
        for i, colour in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
            cx = (16 + 14 * i) * s
            d.ellipse(box(cx - 5 * s, 13 * s, cx + 5 * s, 23 * s), fill=(*colour, 255), outline=INK, width=k)
        d.rounded_rectangle(box(62 * s, 8 * s, x0 - 8 * s, 29 * s), radius=round(10 * s * k), fill=white,
                            outline=INK, width=max(1, edge - 1) * k)
        url = "https://" + spec["url"]
        d.text(box(72 * s, 18.5 * s, 0, 0)[:2], url, font=_fit(url, 12, x0 - 90 * s, 8, s, k), fill=INK, anchor="lm")
    else:
        title = spec["title"]
        d.text(box(14 * s, 18 * s, 0, 0)[:2], title, font=_fit(title, 17, x0 - 26 * s, 11, s, k), fill=white,
               anchor="lm", stroke_width=k, stroke_fill=INK)
    d.rectangle(box(x0, 8 * s, x0 + 22 * s, 30 * s), fill=white, outline=INK, width=edge * k)
    d.text(box(x0 + 11 * s, 19 * s, 0, 0)[:2], "X", font=_comic(15 * s * k), fill=INK, anchor="mm")
    _icon(d, spec["icon"], p, s, k, edge)
    d.text(box(96 * s, 58 * s, 0, 0)[:2], line, font=_fit(line, 15, w - 108 * s, 9, s, k), fill=INK, anchor="lm")
    one, many = spec["big"]
    count = (one if number == 1 else many).format(n=_number(number))
    colour = tuple(max(0, c - 30) for c in spec["bar"][0]) + (255,)
    d.text(box(96 * s, 90 * s, 0, 0)[:2], count, font=_fit(count, 25, w - 108 * s, 12, s, k), fill=colour, anchor="lm")
    bar = box(16 * s, 124 * s, w - 16 * s, 150 * s)
    d.rectangle(bar, fill=white, outline=INK, width=edge * k)
    image = big.reduce(k)
    inner = tuple(round(v / k) for v in bar)
    return image, (inner[0] + edge + 1, inner[1] + edge + 1, inner[2] - edge - 1, inner[3] - edge - 1)


def _ui(size: float):
    return _font("segoeui.ttf", size)


def _ui_bold(size: float):
    return _font("segoeuib.ttf", size)


class _Canvas:
    """A pop-up drawn twice as big and made smaller, for smooth edges. Places
    are in points of a pop-up at scale 1; s makes them bigger."""
    PAD = 14

    def __init__(self, s: float, w: float, h: float):
        self.s, self.k, self.w, self.h = s, 2, w, h
        size = (round((w + 2 * self.PAD) * s) * self.k, round((h + 2 * self.PAD) * s) * self.k)
        self.image = Image.new("RGBA", size)
        self.d = ImageDraw.Draw(self.image)
        self.edge = max(2, round(3 * s))

    def p(self, x, y):
        return round((x + self.PAD) * self.s * self.k), round((y + self.PAD) * self.s * self.k)

    def b(self, x0, y0, x1, y1):
        return [*self.p(x0, y0), *self.p(x1, y1)]

    def px(self, v):
        return max(1, round(v * self.s * self.k))

    def box(self, x0, y0, x1, y1, fill, r=0, line=True, width=None):
        width = self.px(width) if width else self.edge * self.k
        kw = dict(fill=fill, outline=INK if line else None, width=width if line else 0)
        if r:
            self.d.rounded_rectangle(self.b(x0, y0, x1, y1), radius=self.px(r), **kw)
        else:
            self.d.rectangle(self.b(x0, y0, x1, y1), **kw)

    def text(self, x, y, text, size, fill=INK, anchor="lm", font=_comic, room=None, stroke=0, smallest=8):
        while room and size > smallest and font(size * self.s * self.k).getlength(text) > room * self.s * self.k:
            size -= 0.5
        self.d.text(self.p(x, y), text, font=font(size * self.s * self.k), fill=fill, anchor=anchor,
                    stroke_width=self.px(stroke) if stroke else 0, stroke_fill=INK)

    def icon(self, kind, cx, cy, size=1.0):
        _icon(self.d, kind, lambda x, y: self.p(cx + (x - 48) * size, cy + (y - 80) * size), self.s, self.k, self.edge)

    def frame(self, fill, r=12):
        """The shadow and the window."""
        self.box(5, 7, self.w + 5, self.h + 7, (0, 0, 0, 90), r=r, line=False)
        self.box(0, 0, self.w, self.h, fill, r=r)

    def outline(self, r=12):
        self.d.rounded_rectangle(self.b(0, 0, self.w, self.h), radius=self.px(r), outline=INK, width=self.edge * self.k)

    def close(self, x, y, colour=INK):
        self.text(x, y, "X", 12, colour, "mm", _ui_bold)

    def ad(self):
        self.box(8, 6, 28, 20, (255, 255, 255, 230), r=3, width=1)
        self.text(18, 13, "Ad", 9, INK, "mm", _ui_bold)
        self.close(self.w - 14, 13)

    def finish(self, bar, inset=True) -> tuple:
        """The picture, and where in it the bar fills (in pixels)."""
        image = self.image.reduce(self.k)
        x0, y0 = (round((v + self.PAD) * self.s) for v in bar[:2])
        x1, y1 = (round((v + self.PAD) * self.s) for v in bar[2:])
        gap = self.edge + 1 if inset else 0
        return image, (x0 + gap, y0 + gap, x1 - gap, y1 - gap)


def _star(c: _Canvas, cx, cy, r, fill=(255, 196, 0, 255)) -> None:
    pts = [c.p(cx + math.cos(math.radians(-90 + 36 * i)) * (r if i % 2 == 0 else r * 0.45),
               cy + math.sin(math.radians(-90 + 36 * i)) * (r if i % 2 == 0 else r * 0.45)) for i in range(10)]
    c.d.polygon(pts, fill=fill, outline=INK, width=max(1, c.k))


def _face(c: _Canvas, cx, cy, r, skin, hair, glasses=False) -> None:
    """A little profile picture."""
    c.d.ellipse(c.b(cx - r, cy - r, cx + r, cy + r), fill=(255, 255, 255, 255), outline=INK, width=c.edge * c.k)
    c.d.chord(c.b(cx - r * 0.62, cy - r * 0.78, cx + r * 0.62, cy + r * 0.2), 180, 360, fill=hair)
    c.d.ellipse(c.b(cx - r * 0.5, cy - r * 0.6, cx + r * 0.5, cy + r * 0.45), fill=skin, outline=INK, width=c.k)
    c.d.chord(c.b(cx - r * 0.85, cy + r * 0.45, cx + r * 0.85, cy + r * 1.6), 180, 360, fill=hair, outline=INK, width=c.k)
    for dx in (-0.2, 0.2):
        c.d.ellipse(c.b(cx + (dx - 0.05) * r, cy - 0.15 * r, cx + (dx + 0.05) * r, cy - 0.03 * r), fill=INK)
    if glasses:
        for dx in (-0.22, 0.22):
            c.d.ellipse(c.b(cx + (dx - 0.16) * r, cy - 0.25 * r, cx + (dx + 0.16) * r, cy + 0.05 * r), outline=INK, width=c.k)


def _avatar(c: _Canvas, cx, cy, r) -> None:
    """The hacker himself, in a round picture."""
    try:
        head = _photo("hackerman.png").crop((0, 85, 195, 280)).convert("RGBA")
    except Exception:
        _face(c, cx, cy, r, (150, 100, 70, 255), (30, 30, 30, 255), glasses=True)
        return
    x0, y0, x1, y1 = c.b(cx - r, cy - r, cx + r, cy + r)
    head = head.resize((x1 - x0, y1 - y0), Image.Resampling.LANCZOS)
    mask = Image.new("L", head.size)
    ImageDraw.Draw(mask).ellipse((0, 0, head.width - 1, head.height - 1), fill=255)
    back = Image.new("RGBA", head.size, (255, 255, 255, 255))
    back.alpha_composite(head)
    c.image.paste(back, (x0, y0), mask)
    c.d.ellipse((x0, y0, x1, y1), outline=(132, 64, 230, 255), width=c.px(3))


def _browser(c: _Canvas, spec: dict, page) -> tuple:
    """A browser window: a tab, the address bar, a bar that loads the page."""
    w = c.w
    c.frame(page)
    c.box(0, 0, w, 34, (206, 209, 218, 255), r=12)
    c.box(c.edge / c.s, 20, w - c.edge / c.s, 33, (206, 209, 218, 255), line=False)
    c.box(10, 7, 200, 36, (255, 255, 255, 255), r=8, width=2)
    c.box(11, 30, 199, 37, (255, 255, 255, 255), line=False)
    c.d.ellipse(c.b(18, 15, 28, 25), fill=(*spec["head"], 255))
    c.text(34, 21, spec["tab"], 10.5, INK, font=_ui, room=150)
    c.text(186, 21, "x", 10, (90, 90, 100, 255), "mm", _ui_bold)
    c.text(w - 50, 18, "-", 13, INK, "mm", _ui_bold)
    c.close(w - 20, 18)
    c.box(0, 34, w, 64, (255, 255, 255, 255), line=False)
    c.text(14, 48, "<", 13, (120, 120, 130, 255), "mm", _ui_bold)
    c.text(30, 48, ">", 13, (190, 190, 196, 255), "mm", _ui_bold)
    c.box(46, 39, w - 14, 58, (240, 242, 246, 255), r=9, width=1.5)
    c.box(56, 45, 63, 52, (110, 110, 120, 255), r=1, line=False)
    c.d.arc(c.b(57, 41, 62, 48), 180, 360, fill=(110, 110, 120, 255), width=c.px(1.3))
    c.text(70, 48.5, "https://" + spec["url"], 10.5, INK, font=_ui, room=w - 100)
    c.d.line([c.p(0, 64), c.p(w, 64)], fill=(200, 202, 210, 255), width=c.px(1))
    return 0, 64, w, 69


def _site(s: float, number: int, line: str, kind: str) -> tuple:
    spec = POPUPS[kind]
    one, many = spec["big"]
    count = (one if number == 1 else many).format(n=_number(number))
    w, h = 400, 272
    white = (255, 255, 255, 255)
    page = {"onlyhacks": (22, 22, 30, 255), "coders": (255, 238, 246, 255), "ram": white,
            "visitor": (255, 214, 0, 255)}[kind]
    c = _Canvas(s, w, h)
    bar = _browser(c, spec, page)
    if kind == "onlyhacks":
        purple = (132, 64, 230, 255)
        c.text(16, 88, "Only", 18, white, font=_ui_bold)
        c.text(16 + _ui_bold(18).getlength("Only"), 88, "Hacks", 18, (170, 120, 255, 255), font=_ui_bold)
        c.box(w - 92, 78, w - 16, 98, page, r=10, line=False)
        c.d.rounded_rectangle(c.b(w - 92, 78, w - 16, 98), radius=c.px(10), outline=purple, width=c.px(1.5))
        c.text(w - 54, 88, "LOG IN", 10, white, "mm", _ui_bold)
        _avatar(c, 50, 140, 30)
        c.text(92, 126, "@hackerman", 16, white, font=_ui_bold)
        c.text(92, 147, line, 11, (200, 200, 214, 255), font=_ui, room=w - 108)
        c.text(92, 166, count, 11.5, (170, 120, 255, 255), font=_ui_bold, room=w - 108)
        for x0 in (16, 142, 268):
            c.box(x0, 182, x0 + 116, 228, (58, 38, 98, 255), r=8, line=False)
            c.icon("lock", x0 + 58, 205, 0.42)
        c.box(16, 238, w - 16, 262, purple, r=12, line=False)
        c.text(w / 2, 250, "SUBSCRIBE  -  $9.99 / MONTH", 12, white, "mm", _ui_bold)
    elif kind == "coders":
        pink = (240, 70, 150, 255)
        c.icon("heart", 26, 89, 0.3)
        c.text(42, 88, "CodeMatch", 18, pink, font=_ui_bold)
        c.text(w - 16, 88, count, 10.5, pink, "rm", _ui_bold, room=150)
        c.text(w / 2, 114, spec["title"], 19, INK, "mm", room=w - 30)
        c.text(w / 2, 134, line, 11, (110, 80, 100, 255), "mm", _ui, room=w - 30)
        people = (("KEVIN, 34", "0.3 KM", (240, 200, 170, 255), (90, 60, 30, 255), True),
                  ("PRIYA, 29", "1.2 KM", (200, 150, 110, 255), (30, 20, 20, 255), False),
                  ("DAVE, 41", "0.8 KM", (250, 215, 190, 255), (230, 170, 60, 255), True))
        for i, (name, far, skin, hair, specs) in enumerate(people):
            x0 = 16 + i * 125
            c.box(x0, 146, x0 + 118, 228, (255, 255, 255, 255), r=10, width=2)
            _face(c, x0 + 59, 172, 18, skin, hair, specs)
            c.text(x0 + 59, 202, name, 11, INK, "mm", _ui_bold)
            c.text(x0 + 59, 217, far + " AWAY", 9.5, (140, 110, 130, 255), "mm", _ui)
            c.d.ellipse(c.b(x0 + 98, 152, x0 + 108, 162), fill=(40, 200, 90, 255), outline=INK, width=c.k)
        c.box(16, 238, w - 16, 262, pink, r=12, line=False)
        c.text(w / 2, 250, "CHAT NOW", 13, white, "mm", _ui_bold)
    elif kind == "ram":
        green = (40, 180, 90, 255)
        c.box(0, 69, w, 104, green, line=False)
        c.text(16, 86, "DownloadMoreRAM.com", 17, white, font=_ui_bold)
        c.text(w - 16, 86, "No. 1 RAM SITE", 10, white, "rm", _ui_bold)
        c.icon("chip", 70, 166, 1.2)
        c.text(136, 126, "FREE RAM!!!", 24, INK, room=w - 150)
        c.text(136, 150, line, 11, (90, 90, 100, 255), font=_ui, room=w - 150)
        for i in range(5):
            _star(c, 144 + i * 17, 172, 7.5)
        c.text(232, 172, "4.9 (99 999 reviews)", 10, (90, 90, 100, 255), font=_ui, room=w - 245)
        c.text(136, 194, count, 14, (30, 150, 70, 255), font=_ui_bold, room=w - 150)
        c.box(136, 210, w - 16, 248, green, r=10)
        c.text((136 + w - 16) / 2, 229, "DOWNLOAD NOW", 17, white, "mm", stroke=1)
        c.text(16, 260, "* 100% not a virus", 8.5, (150, 150, 156, 255), font=_ui)
    else:                                   # visitor: a page that won't stop shouting
        rays = Image.new("RGBA", c.image.size)
        rd = ImageDraw.Draw(rays)
        cx, cy = c.p(w / 2, 175)
        far = c.px(400)
        for i in range(0, 24, 2):
            a0, a1 = math.radians(i * 15), math.radians((i + 1) * 15)
            rd.polygon([(cx, cy), (cx + far * math.cos(a0), cy + far * math.sin(a0)),
                        (cx + far * math.cos(a1), cy + far * math.sin(a1))], fill=(255, 186, 0, 255))
        keep = Image.new("L", c.image.size)
        ImageDraw.Draw(keep).rounded_rectangle(c.b(0, 69, w, h), radius=c.px(12), fill=255)
        ImageDraw.Draw(keep).rectangle(c.b(0, 69, w, 90), fill=255)
        from PIL import ImageChops
        rays.putalpha(ImageChops.multiply(rays.getchannel("A"), keep))
        c.image.alpha_composite(rays)
        c.text(w / 2, 98, spec["title"].strip("! "), 26, (225, 30, 40, 255), "mm", room=w - 30, stroke=1.5)
        c.text(w / 2, 128, count.replace("VISITOR", "YOU ARE VISITOR"), 15, INK, "mm", room=w - 30)
        gx, gy = w / 2, 188
        c.d.ellipse(c.b(gx - 19, gy - 36, gx - 2, gy - 20), outline=INK, width=c.edge * c.k, fill=(255, 230, 80, 255))
        c.d.ellipse(c.b(gx + 2, gy - 36, gx + 19, gy - 20), outline=INK, width=c.edge * c.k, fill=(255, 230, 80, 255))
        c.box(gx - 30, gy - 10, gx + 30, gy + 20, (225, 30, 40, 255), r=4)
        c.box(gx - 36, gy - 22, gx + 36, gy - 9, (240, 50, 60, 255), r=3)
        c.box(gx - 6, gy - 21, gx + 6, gy + 19, (255, 230, 80, 255), line=False)
        for x, y in ((60, 160), (340, 170), (90, 215), (310, 212)):
            _star(c, x, y, 10, (255, 255, 255, 255))
        c.text(w / 2, 221, line, 11, INK, "mm", _ui_bold, room=w - 40)
        c.box(110, 234, w - 110, 262, (225, 30, 40, 255), r=8)
        c.text(w / 2, 248, "CLAIM PRIZE", 16, white, "mm", stroke=1)
    c.outline()
    return c.finish(bar, inset=False)


def _banner(s: float, number: int, line: str, kind: str) -> tuple:
    """A wide advert."""
    spec = POPUPS[kind]
    one, many = spec["big"]
    count = (one if number == 1 else many).format(n=_number(number))
    w, h = 470, 104
    c = _Canvas(s, w, h)
    c.frame((*spec["head"], 255), r=10)
    c.ad()
    c.icon(spec["icon"], 62, 54, 0.95)
    c.text(110, 34, spec["title"], 20, (255, 255, 255, 255), room=225, stroke=1.5)
    c.text(110, 60, line, 12, INK, font=_ui_bold, room=225)
    c.text(110, 80, count + " ONLINE NOW", 11, (120, 40, 0, 255), font=_ui_bold, room=225)
    c.box(345, 30, w - 18, 74, (225, 40, 90, 255), r=22)
    c.text((345 + w - 18) / 2, 52, "CHAT NOW", 15, (255, 255, 255, 255), "mm", stroke=1)
    c.box(110, 90, 335, 97, (255, 255, 255, 160), r=3, line=False)
    c.outline(10)
    return c.finish((110, 90, 335, 97), inset=False)


def _tower(s: float, number: int, line: str, kind: str) -> tuple:
    """A tall advert down the side of a page."""
    spec = POPUPS[kind]
    one, many = spec["big"]
    count = (one if number == 1 else many).format(n=_number(number))
    w, h = 180, 330
    white, yellow = (255, 255, 255, 255), (255, 220, 60, 255)
    c = _Canvas(s, w, h)
    c.frame((*spec["head"], 255))
    c.ad()
    words = spec["title"].split()
    c.text(w / 2, 46, " ".join(words[:2]), 21, white, "mm", room=w - 20, stroke=1.5)
    c.text(w / 2, 72, " ".join(words[2:]), 17, yellow, "mm", room=w - 20, stroke=1.5)
    c.icon("warn", w / 2, 126, 1.0)
    half = line.split()
    split = max(1, len(half) // 2)
    c.text(w / 2, 172, " ".join(half[:split]), 12, white, "mm", _ui_bold, room=w - 20)
    c.text(w / 2, 189, " ".join(half[split:]), 12, white, "mm", _ui_bold, room=w - 20)
    c.text(w / 2, 216, count, 18, yellow, "mm", room=w - 20, stroke=1)
    c.text(w / 2, 240, "SCANNING...", 10, white, "mm", _ui_bold)
    c.box(16, 250, w - 16, 268, white)
    c.box(16, 280, w - 16, 312, (40, 190, 90, 255), r=10)
    c.text(w / 2, 296, "FIX NOW", 16, white, "mm", stroke=1)
    c.outline()
    return c.finish((16, 250, w - 16, 268))


def _toast(s: float, number: int, line: str, kind: str) -> tuple:
    """A notification in the corner, like a phone call."""
    spec = POPUPS[kind]
    one, many = spec["big"]
    count = (one if number == 1 else many).format(n=_number(number))
    w, h = 360, 112
    c = _Canvas(s, w, h)
    c.frame((36, 36, 42, 255), r=10)
    c.d.ellipse(c.b(14, 11, 22, 19), fill=(40, 200, 120, 255))
    c.text(28, 15, "Phone  -  now", 9.5, (170, 170, 180, 255), font=_ui)
    c.close(w - 14, 15, (200, 200, 210, 255))
    c.d.ellipse(c.b(18, 34, 66, 82), fill=(40, 200, 120, 255), outline=INK, width=c.edge * c.k)
    c.icon("phone", 42, 58, 0.55)
    c.text(80, 43, spec["title"], 12.5, (255, 255, 255, 255), font=_ui_bold, room=w - 96)
    c.text(80, 62, line, 11, (210, 210, 220, 255), font=_ui, room=w - 96)
    c.text(80, 80, count, 10.5, (255, 110, 110, 255), font=_ui_bold, room=w - 96)
    c.box(14, 96, w - 14, 101, (70, 70, 80, 255), r=2, line=False)
    c.outline(10)
    return c.finish((14, 96, w - 14, 101), inset=False)


def _popup(s: float, number: int, line: str, kind: str = "virus") -> tuple[Image.Image, tuple]:
    """A pop-up of this kind: the picture and where its bar fills."""
    style = POPUPS[kind].get("style", "box")
    if style == "site":
        return _site(s, number, line, kind)
    if style == "banner":
        return _banner(s, number, line, kind)
    if style == "tower":
        return _tower(s, number, line, kind)
    if style == "toast":
        return _toast(s, number, line, kind)
    return _error_box(s, number, line, kind)


def _fill_bar(image: Image.Image, bar: tuple, part: float, t: float,
              colours: tuple = POPUPS["virus"]["bar"]) -> bytes:
    """The bar filled this far, with stripes that move."""
    out = image.copy()
    x0, y0, x1, y1 = bar
    end = x0 + round((x1 - x0) * max(0.0, min(1.0, part)))
    if end > x0:
        strip = Image.new("RGBA", (end - x0 + 1, y1 - y0 + 1), (*colours[0], 255))
        d, high = ImageDraw.Draw(strip), y1 - y0 + 1
        step = max(6, high)
        for x in range(-2 * step + int(t * 40) % (2 * step), strip.width, 2 * step):
            d.polygon([(x, high), (x + step, 0), (x + 2 * step, 0), (x + step, high)], fill=(*colours[1], 255))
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

    def _kinds(self) -> list:
        """Which pop-up comes when: the virus three times to start with, then
        all sorts of junk, with the virus every fourth time or so."""
        others = [k for k in POPUPS if k != "virus"]
        self.rnd.shuffle(others)
        order = ["virus"] * 3
        for i, kind in enumerate(others * 3):
            order += [kind, "virus"] if i % 3 == 2 else [kind]
        return order

    def _flood(self):
        """Pop-ups until the screen is full: faster and faster, every one counts higher."""
        first, first_bar = _popup(self.s, 1, "DOWNLOADING VIRUS...")
        pw, ph = first.size
        cell = max(40, round(min(pw, ph) * 0.45))
        cols, rows = math.ceil(self.w / cell), math.ceil(self.h / cell)
        empty = {(c, r) for c in range(cols) for r in range(rows)}
        number, shown = 1, 0
        kinds = self._kinds()
        fx, fy = (self._file_spot() if self._file else (self.w / 2, self.h / 2))
        while empty and shown < MOST_POPUPS:
            if shown == 0:
                cx, cy = fx + 40 * self.s, fy - 60 * self.s
            else:
                c, r = self.rnd.choice(sorted(empty))
                cx, cy = (c + 0.5) * cell + self.rnd.uniform(-0.3, 0.3) * cell, (r + 0.5) * cell + self.rnd.uniform(-0.3, 0.3) * cell
            number = COUNTS[shown] if shown < len(COUNTS) else number * self.rnd.randint(3, 9)
            kind = kinds[shown % len(kinds)]
            line = self.rnd.choice(POPUPS[kind]["lines"])
            picture, bar = (first, first_bar) if shown == 0 else _popup(self.s, number, line, kind)
            pw, ph = picture.size
            x = max(-pw * 0.1, min(self.w - pw * 0.9, cx - pw / 2))
            y = max(-ph * 0.1, min(self.h - ph * 0.9, cy - ph / 2))
            colours = POPUPS[kind]["bar"]
            window = self._window(x, y, *picture.size)
            window.show_bytes(_fill_bar(picture, bar, 0, self.t, colours), *picture.size, 255)
            self._popups.append([window, picture, bar, self.t, colours])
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
                    wait = next(self._script)
                except StopIteration:
                    return self._destroy()
                # Late (a slow PC, all those pop-ups)? Start the wait from now, or the
                # lateness piles up and the ending runs all at once, unseen.
                self._wake = max(self._wake, self.t - LATE) + wait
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
            window, picture, bar, born, colours = popup
            if t - born < 1.6:
                window.show_bytes(_fill_bar(picture, bar, (t - born) / 1.3, t, colours), *picture.size, 255)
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
        self._note(thanks=answer)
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

    def _note(self, **events) -> None:
        """For the dashboard: how people answered (a real show only)."""
        try:
            from desktop_widgets.services import telemetry
            telemetry.note_show(getattr(self.mgr, "data", None), getattr(self.greeting, "year", None), **events)
        except Exception as exc:
            print(f"[thanks] {exc}")

    def _after_feedback(self, rating) -> None:
        """Feedback sent: the hacker has something to say about that score."""
        self._feedback_open = False
        if rating is not None:
            self._note(rating=rating)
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
