"""The Apps widget's Bento tiles: how they are packed and how they are drawn.

One app is shown big, some are wide and the rest are small. The packing always
fills a clean rectangle, whatever the number of apps and columns. Each tile
fades into its icon's own colour, like the media widget does with the cover.
"""
from __future__ import annotations

import colorsys
from collections import OrderedDict
from typing import NamedTuple

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageTk

from desktop_widgets import theme as th
from desktop_widgets.theme import is_light
from desktop_widgets.ui.drawing import root_cache
from desktop_widgets.ui.scaled import px, scale_of
from desktop_widgets.ui.tiles import icon_color, icon_image, _rgb

GAP = 8                 # between tiles
RADIUS = 14


def cols_for(units: int) -> int:
    """Two columns of tiles in every column of the desktop."""
    return 2 * units


def pitch(width: int, cols: int) -> float:
    """Tile plus gap, so that `cols` tiles fill a widget of this width."""
    return (width - 2 * th.PAD + GAP) / cols


# ── Packing ────────────────────────────────────────────────

class Slot(NamedTuple):
    col: int
    row: int
    w: int              # columns
    h: int              # rows

    @property
    def kind(self) -> str:
        return "big" if self.h > 1 else "wide" if self.w > 1 else "small"


def bento(count: int, cols: int, hug: bool = True, fill: int = 0) -> tuple[int, int, list[Slot]]:
    """(columns, rows, slots) for `count` apps, most important slot first.

    hug: use fewer columns than allowed when there are only a few apps, so
    tiles don't get stretched.
    fill: use up to this many rows by making more tiles wide, as long as none
    has to be wider than two columns."""
    cols = max(1, cols)
    if count <= 0:
        return cols, 1, []
    big = count >= 4 and cols >= 3
    if hug and cols > 3:
        cols = min(cols, max(3, -(-(count + 3) // 2) if big else count))
    rest = count - 1 if big else count
    least_rows = max(2, -(-(rest + 4) // cols)) if big else -(-count // cols)
    for rows in range(max(fill, least_rows), least_rows - 1, -1):
        room = [cols - 2] * 2 + [cols] * (rows - 2) if big else [cols] * rows
        if sum(-(-r // 2) for r in room) <= rest:
            break
    # Start with single tiles everywhere, then take tiles out row by row (their
    # neighbours grow wide) until the number is right.
    tiles, spare = list(room), sum(room) - rest
    for least in ([-(-r // 2) for r in room], [1] * rows, [0] * rows):
        while spare and any(n > m for n, m in zip(tiles, least)):
            for i in range(rows):
                if spare and tiles[i] > least[i]:
                    tiles[i] -= 1
                    spare -= 1
    slots = [Slot(0, 0, 2, 2)] if big else []
    for row, (n, space) in enumerate(zip(tiles, room)):
        if not n:
            continue
        widths = [space // n + (1 if i < space % n else 0) for i in range(n)]
        if row % 2:                         # wide tiles alternate sides
            widths.reverse()
        col = cols - space
        for w in widths:
            slots.append(Slot(col, row, w, 1))
            col += w
    return cols, rows, slots


def slot_box(slot: Slot, left: int, top: int, p: float) -> tuple[int, int, int, int]:
    """x, y, width, height of a slot in whole pixels, at pitch p."""
    x1, y1 = round(left + slot.col * p), round(top + slot.row * p)
    x2, y2 = round(left + (slot.col + slot.w) * p) - GAP, round(top + (slot.row + slot.h) * p) - GAP
    return x1, y1, x2 - x1, y2 - y1


# ── Colours ────────────────────────────────────────────────

def _blend(a, b, k):
    return tuple(round(a[i] + (b[i] - a[i]) * k) for i in range(3))


def app_tone(app: dict, t) -> tuple:
    """The icon's own colour as RGB, at a strength that suits the theme."""
    r, g, b = _rgb(icon_color(app, t.accent))
    h, _l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
    if 0.10 < h < 0.17:             # dark yellow turns olive: lean towards amber
        h = 0.10
    return tuple(round(v * 255) for v in
                 colorsys.hls_to_rgb(h, 0.45 if is_light(t) else 0.62, max(0.35, min(0.8, s))))


# ── Drawing ────────────────────────────────────────────────

def _rounded_mask(w, h, r, inset=0, width=0):
    k = 4
    m = Image.new("L", (w * k, h * k))
    box = (inset * k, inset * k, (w - inset) * k - 1, (h - inset) * k - 1)
    if width:
        ImageDraw.Draw(m).rounded_rectangle(box, radius=(r - inset) * k, outline=255, width=round(width * k))
    else:
        ImageDraw.Draw(m).rounded_rectangle(box, radius=(r - inset) * k, fill=255)
    return m.reduce(k)


class Card:
    """One tile, prepared once so that a hover frame only costs a blend and a resize."""

    def __init__(self, app, t, w, h, kind, running, k=1.0):
        """w and h in design units; the pictures are k times as large. cx and
        size stay in design units, for the label next to the icon."""
        size = round(min(th.ICON_SZ * 1.55, h * 0.46)) if kind == "big" else round(min(th.ICON_SZ * 0.88, h * 0.56))
        self.size, self.cx = size, 16 + size / 2 if kind == "wide" else w / 2
        self.icon, self.x = size * k, self.cx * k
        self.y = (h / 2 - (18 if kind == "big" else 0)) * k
        w, h = px(w * k), px(h * k)
        self.w, self.h, self.kind, self.k = w, h, kind, k
        tone = self.tone = app_tone(app, t)
        light = is_light(t)
        base = (255, 255, 255) if light else _blend(_rgb(t.bg), _rgb(t.txt), 0.05)
        top, bottom = (0.05, 0.26) if kind == "small" else (0.10, 0.42)
        ramp = Image.linear_gradient("L").resize((w, h))
        def gradient(a, b):
            return Image.composite(Image.new("RGB", (w, h), _blend(base, tone, b)),
                                   Image.new("RGB", (w, h), _blend(base, tone, a)), ramp)
        self.foot = _blend(base, tone, bottom + 0.16)       # colour behind a hover label
        self.rest, self.lit = gradient(top, bottom), gradient(top + 0.10, bottom + 0.20)
        self.mask = _rounded_mask(w, h, RADIUS * k)
        self.solid = 180 if t.clear else 255                # clear glass shows through its tiles too
        self.ring = _rounded_mask(w, h, RADIUS * k, 0, 2 * k)
        self.accent = _rgb(t.accent)
        self.running = running and kind != "big"            # the big tile says it in words
        self.dot = _blend(tone, (255, 255, 255), 0.0 if light else 0.15)
        # Icon and its soft shadow as one sprite, a bit larger than ever needed.
        pad = self.pad = round(8 * k)
        big = round(self.icon * 1.12)
        icon = icon_image(app, round(self.icon) * 2, t.accent).resize((big, big), Image.Resampling.LANCZOS)
        sprite = Image.new("RGBA", (big + 2 * pad,) * 2)
        shade = Image.new("L", sprite.size)
        shade.paste(icon.getchannel("A").point(lambda a: round(a * (0.22 if light else 0.38))), (pad, pad + round(3 * k)))
        sprite.putalpha(shade.filter(ImageFilter.GaussianBlur(2.5 * k)))
        sprite.alpha_composite(icon, (pad, pad))
        self.sprite, self.big = sprite, big

    def frame(self, lift: float = 0.0, state: str = "idle") -> Image.Image:
        h = max(0.0, min(1.0, lift))
        if state == "target":
            h = 1.0
        body = self.rest if h < 0.01 else self.lit if h > 0.99 else Image.blend(self.rest, self.lit, h)
        out = body.convert("RGBA")
        if self.solid < 255:
            out.putalpha(self.solid)
        size = self.icon * (1 + (0.02 if self.kind == "small" else 0.07) * lift)
        full = max(8, round(self.sprite.width * size / self.big))
        icon = self.sprite.resize((full, full), Image.Resampling.BICUBIC, reducing_gap=2.0)
        rise = (8 if self.kind == "small" else 2) * max(0.0, lift) * self.k      # small: room for the name
        out.alpha_composite(icon, (round(self.x - full / 2), max(0, round(self.y - rise - full / 2))))
        if self.running:
            side = round(6 * self.k) * 4
            dot = Image.new("L", (side, side))
            ImageDraw.Draw(dot).ellipse((0, 0, side - 1, side - 1), fill=255)
            out.paste(self.dot + (255,), (self.w - round(14 * self.k), round(8 * self.k)), dot.reduce(4))
        mask = self.mask
        if state == "target":
            out.paste(self.accent + (255,), (0, 0), self.ring)
        elif state == "drag":
            mask = mask.point(lambda a: a * 2 // 5)
        out.putalpha(ImageChops.multiply(out.getchannel("A"), mask))
        return out


_CARDS_MAX = 160


def card(master, app, t, w, h, kind, running=False) -> Card:
    """The prepared tile, kept with the Tk root so redraws are instant."""
    cache = root_cache(master, "_dw_cards")
    key = (app.get("path"), app.get("icon_path"), t.bg, t.txt, t.accent, w, h, kind, running, th.ICON_SZ, scale_of(master))
    if key not in cache:
        cache[key] = Card(app, t, w, h, kind, running, scale_of(master))
        while len(cache) > _CARDS_MAX:
            cache.popitem(last=False)
    cache.move_to_end(key)
    return cache[key]


def card_photo(master, made: Card, lift: float = 0.0, state: str = "idle"):
    """The tile as a PhotoImage; the resting look is reused between redraws."""
    if state == "idle" and not lift:
        if not hasattr(made, "photo"):
            made.photo = ImageTk.PhotoImage(made.frame(), master=master._root())
        return made.photo
    return ImageTk.PhotoImage(made.frame(lift, state), master=master._root())


def forget_app(widget, path: str) -> None:
    """Drop an app's tiles (its icon was changed)."""
    cache: OrderedDict = root_cache(widget, "_dw_cards")
    for key in [k for k in cache if k[0] == path]:
        del cache[key]
