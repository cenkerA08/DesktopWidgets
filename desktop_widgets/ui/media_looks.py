"""media_looks.py — The media types that draw more than a cover: Record (a large
record that rolls in and out), Album (a square cover with buttons that slide up)
and Wave (sound bars as the timeline).

Only pictures here, all in real pixels (k of them for each design unit). When
they change is decided in widgets/media_widget.py.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from desktop_widgets import theme as th
from desktop_widgets.ui import motion
from desktop_widgets.widgets import media_widget as mw

FINE = 3                        # drawn this much larger, for smooth edges


# ── Record ─────────────────────────────────────────────────

DISC = 212                      # its diameter; the widget shows most of it
DISC_X, DISC_Y = 290, 87        # its middle
RECORD_AREA = (172, 0, 188, 174)
ROLL_S = 0.95                   # out with the old one, in with the new one


@dataclass
class Disc:
    record: Image.Image
    gloss: Image.Image
    shadow: Image.Image


def disc(track, active: bool, k: float) -> Disc:
    record, gloss = mw._vinyl_sprite(track, active, DISC, k=k)
    room = round(12 * k)
    shade = Image.new("L", (record.width + 2 * room,) * 2)
    ImageDraw.Draw(shade).ellipse((room, room, shade.width - room, shade.height - room), fill=105)
    shadow = Image.new("RGBA", shade.size, (0, 0, 0, 0))
    shadow.putalpha(shade.filter(ImageFilter.GaussianBlur(5 * k)))
    return Disc(record, gloss, shadow)


def _lay(frame, image, x: int, y: int) -> None:
    """alpha_composite for a picture that may stick out on any side."""
    left, top = max(0, -x), max(0, -y)
    right, bottom = min(image.width, frame.width - x), min(image.height, frame.height - y)
    if right > left and bottom > top:
        frame.alpha_composite(image, (x + left, y + top), (left, top, right, bottom))


def record_frame(frame, now: Disc, old: Disc | None, roll: float, spin: float, k: float) -> None:
    """Draw the record on the RECORD_AREA of the widget. roll: 0 to 1 while a
    new song takes over; the old record rolls out first, turning as it goes."""
    away = 200                                      # far enough to be out of sight
    if old is not None and roll < 0.5:
        shown, off = old, away * (roll * 2) ** 2
    else:
        shown, off = now, away * (1 - motion.ease_out(roll * 2 - 1)) if old is not None else 0
    if off >= away - 1:
        return
    cx, cy = (DISC_X - RECORD_AREA[0] + off) * k, DISC_Y * k
    half = shown.record.width / 2
    x, y = round(cx - half), round(cy - half)
    room = (shown.shadow.width - shown.record.width) // 2
    _lay(frame, shown.shadow, x - room, y - room + round(4 * k))
    angle = spin + math.degrees(off / (DISC / 2))
    if angle % 360:
        turned = shown.record.convert("RGBa").rotate(-angle, Image.Resampling.BICUBIC).convert("RGBA")
    else:
        turned = shown.record
    _lay(frame, turned, x, y)
    _lay(frame, shown.gloss, x, y)


class Turning:
    """The record in its place, on this piece of the widget. All that stays the
    same while it turns is done once, because this is drawn 25 times a second."""

    def __init__(self, frame, now: Disc, edge, k: float) -> None:
        self.now = now
        still = Image.new("RGBA", frame.size)
        record_frame(still, now, None, 1, 0, k)
        self.back = frame.copy()
        self.back.alpha_composite(still)            # with the shadow around it
        self.back = trimmed(self.back, still.getchannel("A"), edge).convert("RGB")
        size = now.record.width
        x, y = (round(v * k - size / 2) for v in (DISC_X - RECORD_AREA[0], DISC_Y))
        def here(alpha):
            out = Image.new("L", frame.size)
            out.paste(alpha, (x, y))
            return out
        self.shape = here(now.record.getchannel("A"))
        self.shape.paste(0, (0, 0), edge[0].point(lambda a: 0 if a >= 128 else 255))
        self.gloss, self.edge = here(now.gloss.getchannel("A")), edge[1].getchannel("A")
        self.middle = x + size / 2, y + size / 2
        solid = Image.new("RGBA", now.record.size, "#121216")
        solid.alpha_composite(now.record)
        self.record = solid.convert("RGB")

    def frame(self, spin: float) -> Image.Image:
        a, (cx, cy), r = math.radians(spin), self.middle, self.record.width / 2
        c, s = math.cos(a), math.sin(a)
        turned = self.record.transform(self.back.size, Image.Transform.AFFINE,
                                       (c, s, r - c * cx - s * cy, -s, c, r + s * cx - c * cy),
                                       Image.Resampling.BICUBIC)
        for light in (self.gloss, self.edge):
            turned.paste((255, 255, 255), (0, 0), light)
        out = self.back.copy()
        out.paste(turned, (0, 0), self.shape)
        return out


# ── Wave ───────────────────────────────────────────────────

BAR, STEP = 3.5, 6              # width of a bar, and from one to the next
_shapes: dict = {}


def wave_shape(song: str, count: int) -> list[float]:
    """The bars of a song, 0 to 1: always the same for the same title."""
    key = song, count
    if key not in _shapes:
        while len(_shapes) > 7:
            _shapes.pop(next(iter(_shapes)))
        rnd = random.Random(song)
        swell = [rnd.uniform(0.5, 1) for _ in range(count // 6 + 3)]      # calm and loud parts
        def loud(i):
            at = i / 6
            part = motion.ease_in_out(at % 1)
            return swell[int(at)] * (1 - part) + swell[int(at) + 1] * part
        _shapes[key] = [loud(i) * rnd.uniform(0.45, 1) for i in range(count)]
    return _shapes[key]


def wave(frame, song: str, part: float, live: float, clock: float, accent: str, rest: str, k: float) -> None:
    """Draw the bars over the whole of `frame`. part: how far the song is;
    live: 1 while playing, 0 when paused; clock: seconds, moves the bars."""
    w, h = frame.size
    count = max(1, int((w / k + STEP - BAR) // STEP))
    shape = wave_shape(song, count) if song else [0] * count
    done, todo = Image.new("L", (w * FINE, h * FINE)), Image.new("L", (w * FINE, h * FINE))
    draws = ImageDraw.Draw(done), ImageDraw.Draw(todo)
    f, middle, tall = k * FINE, h * FINE / 2, h / k
    for i, size in enumerate(shape):
        at = (i + 0.5) / count
        near = math.exp(-((at - part) * 7) ** 2)                # livelier where the song is
        beat = math.sin(clock * (5 + i % 4) + i * 1.9)
        size = max(BAR, tall * min(1, size * (0.62 + 0.26 * live) * (1 + live * beat * (0.16 + 0.34 * near))))
        x = i * STEP * f
        box = (x, middle - size / 2 * f, x + BAR * f - 1, middle + size / 2 * f - 1)
        for draw, shade in zip(draws, (played := max(0, min(1, part * count - i)), 1 - played)):
            if shade > 0:
                draw.rounded_rectangle(box, radius=BAR / 2 * f, fill=round(255 * shade))
    frame.paste(mw._hex(accent) + (255,), (0, 0), done.reduce(FINE))
    frame.paste(mw._hex(rest) + (255,), (0, 0), todo.reduce(FINE))


# ── Album ──────────────────────────────────────────────────

SIDE = 174
LOW, HIGH = 52, 110             # how much of the cover is under the text: at rest, and with the buttons
PUSH_S = 0.5                    # the new cover pushes the old one away


@dataclass
class Album:
    face: Image.Image | None    # the cover (None: no picture, so it stays glass)
    soft: Image.Image | None    # the same, blurred and dark, for under the text
    text: Image.Image           # title and artist
    t: object                   # its colours: always light text on a cover
    accent: str


def album(track, active: bool, available: bool, t, k: float) -> Album:
    size = round(SIDE * k)
    face = soft = None
    if active and track.art_img is not None:
        t = th.for_mode("dark")
        face = ImageOps.fit(track.art_img.convert("RGB"), (size, size), Image.Resampling.LANCZOS)
        small = ImageOps.fit(face, (48, 48), Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(5))
        soft = small.point(lambda v: round(v * 0.4)).resize((size, size), Image.Resampling.BICUBIC)
    title, detail = (track.title, track.artist or track.album or "Unknown artist") if active else \
        ("Nothing playing", "Play some music") if available else ("Media unavailable", "Could not start")
    text = Image.new("RGBA", (size * 2, round(44 * k) * 2), mw._hex(t.txt) + (0,))
    draw = ImageDraw.Draw(text)
    room = (SIDE - 28) * k * 2
    for value, px, y, name, color in ((title, 14, 12, th.PIL_SEMI, t.txt), (detail, 11.5, 31, th.PIL_FONT, t.txt3)):
        font = mw._best_font(value, name, round(px * k * 2))
        draw.text((14 * k * 2, y * k * 2), mw._truncate(value, font, room), fill=color, font=font, anchor="lm")
    return Album(face, soft, text.reduce(2), t, mw._song_accent(track.art_img if active else None, t))


def _faded(image, amount: float):
    if amount >= 1:
        return image
    out = image.copy()
    out.putalpha(image.getchannel("A").point(lambda v: round(v * max(0, amount))))
    return out


def album_frame(glass, now: Album, old: Album | None, push: float, way: int, lift: float, part: float | None,
                controls, k: float) -> Image.Image:
    """The whole widget. glass: what it is made of; push: 0 to 1 while a new song
    comes in, from the right (way 1) or the left (-1); lift: 0 to 1 while the
    buttons slide up; part: how far the song is, None when that is unknown.
    controls: the buttons, drawn for ALBUM's strip."""
    from desktop_widgets.ui.drawing import widget_icon
    size = glass.width
    e = motion.ease_in_out(push) if old is not None else 1.0

    def layer(which):
        out = Image.new("RGB", glass.size)
        for one, x in ((old, -way * size * e), (now, way * size * (1 - e))):
            if one is None or abs(x) >= size:
                continue
            image = getattr(one, which)
            if image is None:
                image = glass.convert("RGB")
                if which == "face":
                    icon = widget_icon("media", one.t.txt2, size=round(40 * k))
                    image.paste(icon, ((size - icon.width) // 2, round(56 * k) - icon.height // 2), icon)
            out.paste(image, (round(x), 0))
        return out

    height = LOW + (HIGH - LOW) * lift
    top = SIDE - height
    face, soft = layer("face"), layer("soft")
    ramp = Image.new("L", (1, glass.height))
    ramp.putdata([round(255 * motion.ease_in_out(max(0, min(1, (y / k - top + 46) / 56)))) for y in range(glass.height)])
    face.paste(soft, (0, 0), ramp.resize(glass.size))
    out = face.convert("RGBA")
    for one, seen in ((old, 1 - 2 * e), (now, 2 * e - 1 if old is not None else 1)):
        if one is not None and seen > 0:
            _lay(out, _faded(one.text, seen), 0, round((top + 2) * k))
    if lift > 0.02 and controls is not None:
        shift = 16 * (1 - lift)
        x0, y0 = mw.ALBUM.strip[:2]
        _lay(out, _faded(controls, lift), round(x0 * k), round((y0 + shift) * k))
        x1, y1, x2, y2 = mw.ALBUM.progress
        line = Image.new("RGBA", (round((x2 - x1 + 12) * k) * FINE, round(12 * k) * FINE), mw._hex(now.t.txt) + (0,))
        draw, f = ImageDraw.Draw(line), k * FINE
        def bar(a, b, color):
            draw.rounded_rectangle((a * f, 4 * f, b * f, 8 * f), radius=2 * f, fill=color)
        bar(6, 6 + x2 - x1, mw._hex(now.t.txt) + (70,))
        if part is not None:
            at = 6 + (x2 - x1) * part
            bar(6, max(at, 8), now.accent)
            draw.ellipse(((at - 5) * f, f, (at + 5) * f, 11 * f), fill=now.accent)
        _lay(out, _faded(line.reduce(FINE), lift), round((x1 - 6) * k), round((y1 - 4 + shift) * k))
    return out


# ── Edges ──────────────────────────────────────────────────

def edge_at(area, size, t, k: float):
    """(shape, fine light edge) of the part `area` of a widget of this size."""
    from desktop_widgets.ui import glass
    mask, edge = glass._frame(*size, glass.RADIUS * k, glass._look(t))
    return mask.crop(area), edge.crop(area)


def trimmed(frame, over, edge):
    """Something was drawn up to the edge of the widget: put back its light edge
    and round corners. over: where the edge is gone (L); None for everywhere."""
    mask, edge = edge[0], edge[1].copy()
    if over is not None:
        edge.putalpha(ImageChops.multiply(edge.getchannel("A"), over))
    frame.alpha_composite(edge)
    frame.paste(mw._hex(th.CHROMA) + (255,), (0, 0), mask.point(lambda a: 0 if a >= 128 else 255))
    return frame
