"""
today_widget.py — The Today widget: the time, the date and the weather.

Clock is one row; Forecast has the coming days below it; Dots writes the time
in large digits made of dots, with only the date under it. Time and date are
written the way Windows is set. The weather only appears for a city someone
typed in (services/weather.py).
"""
from __future__ import annotations

import ctypes
import datetime
import math
import time
from typing import TYPE_CHECKING

from PIL import Image, ImageDraw, ImageTk

from desktop_widgets import config
from desktop_widgets import theme as th
from desktop_widgets.services import weather
from desktop_widgets.theme import PAD, is_light
from desktop_widgets.widgets.base_widget import BaseWidget

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

TOP_H, DAYS_H, DOTS_H = 124, 82, 146
DAYS = 5


# ── The way Windows writes it ──────────────────────────────

class _SystemTime(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ushort) for n in ("year", "month", "weekday", "day", "hour", "minute", "second", "ms")]


def _format(what: str, when: datetime.datetime, flags: int, pattern: str | None, fallback: str) -> str:
    try:
        moment = _SystemTime(when.year, when.month, when.isoweekday() % 7, when.day, when.hour, when.minute, 0, 0)
        text = ctypes.create_unicode_buffer(80)
        rest = (None,) if what == "GetDateFormatEx" else ()
        done = getattr(ctypes.windll.kernel32, what)(None, flags, ctypes.byref(moment), pattern, text, 80, *rest)
        return text.value if done and text.value else when.strftime(fallback)
    except (AttributeError, OSError):
        return when.strftime(fallback)


def time_text(when) -> str:
    return _format("GetTimeFormatEx", when, 2, None, "%H:%M")               # no seconds


def date_text(when) -> str:
    """Friday 25 December, or Friday, December 25: as in the user's region."""
    day = _format("GetDateFormatEx", when, 0x80, None, "%d %B").lstrip("0")  # month and day
    comma = "," if not day[:1].isdigit() else ""
    return f"{_format('GetDateFormatEx', when, 0, 'dddd', '%A')}{comma} {day}"


def day_name(when) -> str:
    return _format("GetDateFormatEx", when, 0, "ddd", "%a")


def region_uses_fahrenheit() -> bool:
    try:
        text = ctypes.create_unicode_buffer(4)
        ctypes.windll.kernel32.GetLocaleInfoEx(None, 0x0D, text, 4)         # 1: US measures
        return text.value == "1"
    except (AttributeError, OSError):
        return False


def degrees(celsius: float, fahrenheit: bool) -> str:
    return f"{math.floor((celsius * 9 / 5 + 32 if fahrenheit else celsius) + 0.5)}°"


# ── Weather pictures ───────────────────────────────────────

_pictures: dict = {}


def weather_icon(kind: str, size: int, light: bool, day: bool = True) -> Image.Image:
    """A small drawing, `size` pixels square."""
    key = kind, size, light, day
    if key in _pictures:
        return _pictures[key]
    n = 256
    im = Image.new("RGBA", (n, n))
    d = ImageDraw.Draw(im)
    cloud, back = ("#a9b8cc", "#c5d0de") if light else ("#e9eef6", "#aebcd0")
    sun, moon = "#f7b21a" if light else "#ffc93c", "#8d9bd6" if light else "#dfe4ff"

    def star(cx, cy, r, rays=True):
        if not day:
            shape = Image.new("L", (n, n))
            s = ImageDraw.Draw(shape)
            s.ellipse((cx - r, cy - r, cx + r, cy + r), fill=255)
            s.ellipse((cx - r * 0.35, cy - r * 1.25, cx + r * 1.45, cy + r * 0.55), fill=0)
            im.paste(moon, (0, 0), shape)
            return
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=sun)
        for i in range(8 if rays else 0):
            a = i * math.pi / 4
            x1, y1, x2, y2 = (c + f(a) * r * m for m in (1.36, 1.72) for c, f in ((cx, math.cos), (cy, math.sin)))
            d.line((x1, y1, x2, y2), fill=sun, width=round(r * 0.24))
            for x, y in ((x1, y1), (x2, y2)):
                e = r * 0.12
                d.ellipse((x - e, y - e, x + e, y + e), fill=sun)

    def puff(x, y, w, color):
        """A cloud: its left, its flat bottom and its width."""
        h = w * 0.3
        d.rounded_rectangle((x, y - h, x + w, y), h / 2, fill=color)
        d.ellipse((x + w * 0.14, y - w * 0.46, x + w * 0.52, y - w * 0.08), fill=color)
        d.ellipse((x + w * 0.36, y - w * 0.62, x + w * 0.86, y - w * 0.12), fill=color)

    if kind == "clear":
        star(128, 128, 62 if day else 84)
    elif kind == "partly":
        star(158, 92, 46 if day else 60)
        puff(20, 212, 178, cloud)
    elif kind == "cloudy":
        puff(92, 150, 150, back)
        puff(16, 214, 186, cloud)
    elif kind == "fog":
        puff(38, 150, 180, cloud)
        for i, (x1, x2) in enumerate(((40, 216), (66, 190))):
            d.rounded_rectangle((x1, 174 + i * 32, x2, 190 + i * 32), 8, fill=back)
    else:
        puff(34, 160, 188, cloud)
        if kind == "rain":
            for x in (86, 134, 182):
                d.line((x, 182, x - 18, 226), fill="#3d9bff" if light else "#5db4ff", width=16)
                for px, py in ((x, 182), (x - 18, 226)):
                    d.ellipse((px - 8, py - 8, px + 8, py + 8), fill="#3d9bff" if light else "#5db4ff")
        elif kind == "snow":
            for x, y in ((80, 192), (128, 214), (176, 192)):
                d.ellipse((x - 13, y - 13, x + 13, y + 13), fill="#7fb8e8" if light else "#ffffff")
        else:
            d.polygon([(136, 150), (92, 206), (124, 206), (108, 248), (166, 186), (132, 186), (154, 150)], fill=sun)
    out = im.resize((size, size), Image.Resampling.LANCZOS)
    if len(_pictures) > 80:
        _pictures.clear()
    _pictures[key] = out
    return out


# ── Digits made of dots ────────────────────────────────────

# Five dots wide, seven high; the colon is one wide.
GLYPHS = {
    "0": ("01110", "10001", "10011", "10101", "11001", "10001", "01110"),
    "1": ("00100", "01100", "00100", "00100", "00100", "00100", "01110"),
    "2": ("01110", "10001", "00001", "00010", "00100", "01000", "11111"),
    "3": ("11110", "00001", "00001", "01110", "00001", "00001", "11110"),
    "4": ("00010", "00110", "01010", "10010", "11111", "00010", "00010"),
    "5": ("11111", "10000", "11110", "00001", "00001", "10001", "01110"),
    "6": ("00110", "01000", "10000", "11110", "10001", "10001", "01110"),
    "7": ("11111", "00001", "00010", "00100", "01000", "01000", "01000"),
    "8": ("01110", "10001", "10001", "01110", "10001", "10001", "01110"),
    "9": ("01110", "10001", "10001", "01111", "00001", "00010", "01100"),
    ":": ("0", "0", "1", "0", "1", "0", "0"),
}


def dot_digits(value: str, room: float, most: float = 11.0) -> tuple[list, float]:
    """([(column, row, lit)], pitch): every dot of `value`, the dark ones too, and
    the distance between dots so that it fits in `room`."""
    chars = [c for c in value if c in GLYPHS]
    cols = sum(len(GLYPHS[c][0]) for c in chars) + max(0, len(chars) - 1)
    pitch = min(most, room / max(1, cols))
    dots, x = [], 0
    for c in chars:
        rows = GLYPHS[c]
        for row, line in enumerate(rows):
            for col, on in enumerate(line):
                dots.append((x + col, row, on == "1"))
        x += len(rows[0]) + 1
    return dots, pitch


# ── The whole picture ──────────────────────────────────────

def picture(look: str, w: int, k: float, t, when, forecast, city: str, hint: str, fahrenheit: bool) -> Image.Image:
    """The contents at k times w wide. forecast: from weather.now(), or None;
    hint: what the weather's place says without one."""
    from desktop_widgets.widgets.media_widget import _best_font, _truncate
    h, light = DOTS_H if look == "dots" else TOP_H + (DAYS_H if look == "days" else 0), is_light(t)
    im = Image.new("RGBA", (round(w * k), round(h * k)))
    d = ImageDraw.Draw(im)

    def text(x, y, value, size, color=t.txt, semi=False, anchor="lm", room=0.0):
        font = _best_font(value, th.PIL_SEMI if semi else th.PIL_FONT, round(size * k))
        if room:
            value = _truncate(value, font, round(room * k))
        d.text((x * k, y * k), value, fill=color, font=font, anchor=anchor)
        return font.getlength(value) / k

    def icon(kind, cx, cy, size, day=True):
        art = weather_icon(kind, round(size * k), light, day)
        im.alpha_composite(art, (round((cx - size / 2) * k), round((cy - size / 2) * k)))

    left, right = PAD + 4, w - PAD - 4
    if look == "dots":
        clock = time_text(when)
        part = "".join(c for c in clock if not (c.isdigit() or c in ": "))
        dots, pitch = dot_digits(clock, right - left - (34 if part.strip() else 0))
        r = pitch * 0.34
        faint = (*(int(t.txt[i:i + 2], 16) for i in (1, 3, 5)), 22)
        for col, row, on in dots:
            cx, cy = (left + (col + 0.5) * pitch) * k, (18 + (row + 0.5) * pitch) * k
            d.ellipse((cx - r * k, cy - r * k, cx + r * k, cy + r * k), fill=t.txt if on else faint)
        if part.strip():                                    # AM, PM: small, after the digits
            cols = max(col for col, _row, _on in dots) + 1
            text(left + cols * pitch + 6, 18 + 7 * pitch - 6, part.strip(), 13, t.txt2, semi=True)
        text(left, 18 + 7 * pitch + 24, date_text(when), 14, t.txt3, room=right - left)
        return im
    clock = time_text(when)
    used = text(left, 50, clock, 46 if len(clock) < 6 else 36, semi=True)
    if forecast:
        temp = degrees(forecast["temp"], fahrenheit)
        wide = text(right, 50, temp, 34, semi=True, anchor="rm")
        if right - wide - 60 > left + used + 8:
            icon(forecast["kind"], right - wide - 34, 49, 50, forecast["day"])
        under = text(right, 93, city, 13, t.txt2, anchor="rm", room=(right - left) * 0.42)
    else:
        under = text(right, 93, hint, 13, t.txt2, anchor="rm") if hint else 0
    text(left, 93, date_text(when), 14, t.txt3, room=right - left - under - 14)
    if look == "days":
        d.line((left * k, TOP_H * k, right * k, TOP_H * k), fill=(*(int(t.txt[i:i + 2], 16) for i in (1, 3, 5)), 28),
               width=max(1, round(k)))
        coming = [day for day in (forecast or {}).get("days", ()) if day["date"] > when.date().isoformat()][:DAYS]
        step = (right - left) / DAYS
        for i, day in enumerate(coming):
            cx = left + step * (i + 0.5)
            text(cx, TOP_H + 14, day_name(datetime.datetime.fromisoformat(day["date"])), 11, t.txt2, anchor="mm")
            icon(day["kind"], cx, TOP_H + 36, 28)
            high, low = degrees(day["high"], fahrenheit), degrees(day["low"], fahrenheit)
            text(cx - 2, TOP_H + 62, high, 12.5, semi=True, anchor="rm")
            text(cx + 3, TOP_H + 62, low, 12.5, t.txt2, anchor="lm")
        if not coming:
            text(w / 2, TOP_H + 38, "The coming days show here", 13, t.txt2, anchor="mm")
    return im


SAMPLE = {"temp": 18.0, "kind": "partly", "day": True, "days": [
    {"date": f"2999-01-0{i + 4}", "kind": kind, "high": high, "low": high - 7}
    for i, (kind, high) in enumerate((("clear", 21), ("partly", 19), ("rain", 16), ("cloudy", 17), ("clear", 20)))]}


class TodayWidget(BaseWidget):
    KIND = "today"

    def __init__(self, mgr: "Manager") -> None:
        self._photo = None
        self._shown = None
        self._tick_job = None
        super().__init__(mgr)
        blk = self._home_block()
        self.place(blk.get("x", 60), blk.get("y", 60))
        self._tick()

    def _home_block(self):
        return self.mgr.data.setdefault("today", {})

    @property
    def style(self) -> str:
        return self._home_block().get("layout", "clock")

    @property
    def city(self) -> dict | None:
        """The chosen place; None when none was chosen, or none is wanted."""
        return self._home_block().get("place") or None

    @property
    def fahrenheit(self) -> bool:
        unit = self._home_block().get("unit")
        return region_uses_fahrenheit() if unit is None else unit == "f"

    @property
    def _natural_h(self) -> int:
        return DOTS_H if self.style == "dots" else TOP_H + (DAYS_H if self.style == "days" else 0)

    # ── Time goes on ───────────────────────────────────────

    def _tick(self) -> None:
        """A look every now and then, right after the minute changes."""
        now = datetime.datetime.now()
        if self.city:
            weather.now(self.city)                          # asks again when it is time
        if not self._mode and self._shown != self._state(now):
            self._show(now)
        busy = self.city and weather.now(self.city) is None
        wait = min(60.0 - time.time() % 60 + 0.05, 2.0 if busy else 60.0)
        self._tick_job = self.win.after(max(50, round(wait * 1000)), self._tick)

    def _state(self, now):
        return now.strftime("%Y%m%d%H%M"), weather.version, bool(self.city and weather.now(self.city))

    def _show(self, now) -> None:
        blk, city = self._home_block(), self.city
        hint = "Weather soon" if city else "" if blk.get("place") is False else "Add your city"
        image = picture(self.style, self.W, self.k, self._theme(), now, weather.now(city) if city else None,
                        city["name"] if city else "", hint, self.fahrenheit)
        self._photo = ImageTk.PhotoImage(image, master=self.cv)
        self._shown = self._state(now)
        if self.cv.find_withtag("today"):
            self.cv.itemconfigure("today", image=self._photo)
        else:
            self.cv.create_image(0, 0, image=self._photo, anchor="nw", tags="today")

    def _draw(self) -> None:
        self._show(datetime.datetime.now())
        if self._home_block().get("place") is None:         # nothing chosen yet
            if self.style == "dots":                         # no weather in this one
                return
            top = 74 if self.style == "clock" else TOP_H
            self._spots.append({"x1": self.W * 0.6, "y1": 74, "x2": self.W, "y2": 110, "click": self.choose_city})
            if top == TOP_H:
                self._spots.append({"x1": 0, "y1": TOP_H, "x2": self.W, "y2": self.H, "click": self.choose_city})

    # ── Choosing ───────────────────────────────────────────

    def choose_city(self) -> None:
        from desktop_widgets.ui.city_picker import CityPicker
        self.mgr.close_editor()
        self.mgr._editor = CityPicker(self.mgr, self)

    def set_city(self, place) -> None:
        """A place, or False for no weather."""
        self._home_block()["place"] = place
        config.save(self.mgr.data)
        self.redraw()
        if self._tick_job:
            self.win.after_cancel(self._tick_job)
        self._tick()

    def menu_items(self) -> list:
        if self.style == "dots":
            return []
        return [("Change city" if self.city else "Add your city", "pin", self.choose_city)]

    def destroy(self) -> None:
        if self._tick_job:
            self.win.after_cancel(self._tick_job)
            self._tick_job = None
        super().destroy()
