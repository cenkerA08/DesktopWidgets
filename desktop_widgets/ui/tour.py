"""tour.py — What's new, in pictures: one new thing per page, and how to use it.

For a release worth showing, add its pages to TOURS and put its opening picture
(16:9) in assets/whats_new/<version>.jpg if a page is a "cover". The other pictures are drawn with the
user's own apps and wallpaper. Keep it to a title, one or two short sentences and
three steps; everything else belongs in release_notes/<version>.md.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageTk

from desktop_widgets import config
from desktop_widgets import theme as th
from desktop_widgets.services.release_notes import _version_key
from desktop_widgets.theme import ICON, R_WIN, TYPE
from desktop_widgets.ui import glass, motion, previews, scaled as tk
from desktop_widgets.ui.components import RoundedButton, close_button, open_window
from desktop_widgets.ui.drawing import rounded_rect
from desktop_widgets.ui.tiles import _rgb

W, H, SIDE = 880, 634, 28
COVER_H, PIC_H = 495, 288           # the opening picture (16:9), and the ones of the other pages
STEP_W, STEP_H, STEP_PIC = 264, 184, 128
MANY = 7                            # more pages than this are split up


@dataclass(frozen=True)
class Page:
    title: str
    text: str
    picture: str                    # "cover", or a painter: a widget type ("apps/dock") or one from _SCENES
    zoom: float = 1.0
    steps: tuple = ()               # ((picture, caption), ...)
    action: tuple = field(default=())   # (button text, what it opens)
    changed: str = ""               # only for who had this version: a change to something it brought
    big: bool = False               # shown first to who skipped many versions; keep these to about six


TOURS = {
    "1.1.27": [
        Page("The notch", "A black pill at the top of your screen. Point at it for your music, app volumes and more.",
             "notch", 1.0,
             (("bar:none", "Point at the top of your screen"), ("notch:music", "Your music, with its cover"),
              ("notch:mixer", "A volume for every app"), ("bar:add", "Add a widget, or open Settings")), big=True),
        Page("Focus and to-dos", "Count down 15 to 60 minutes, and keep a short list of what you want to get done.",
             "notch:timer", 1.0,
             (("notch:timer", "Pick the minutes and press play"), ("notch:todo", "Type a task, tick it off when done"))),
        Page("A shelf and quick actions", "Drop files on the notch to keep them close, or take a screenshot in one click.",
             "notch:shelf", 1.0,
             (("notch:shelf", "Drag files onto it, click one to open it"),
              ("notch:actions", "Screenshot, record, lock and more"))),
        Page("A clock made of dots", "A new look for Today: big digits made of dots, with the date below.",
             "today/dots", 0.62, (), ("Add the Dots clock", "today/dots")),
    ],
    "1.1.16": [
        Page("Three new music players", "A record that spins, a small square cover, or bars that move while your music plays.",
             "new_players", 0.85,
             (("bar:add", "Click + at the top"), ("nav:media", "Choose Media"),
              ("looks", "Pick the one you like")), ("Choose a player", "media/record")),
        Page("Tell us what you think", "Something not working, or an idea for a new widget? You can send it from the app now.",
             "feedback", 1.1,
             (("bar:settings", "Click the gear at the top"), ("send", "Click Send feedback"),
              ("write", "Write it down and press Send")), ("Open Settings", "settings")),
    ],
    "1.1.14": [
        Page("See what you are using", "The app you are using has a strip under it in the dock. Other open apps keep their dot.",
             "used", 1.0,
             (("strip:0", "A dot: the app is open"), ("strip:1", "A strip: you are using it"),
              ("strip:2", "Switch, and it moves along"))),
    ],
    "1.1.13": [
        Page("Show and close your apps", "Your dock does more with apps that are open: bring them to the front, or close them.",
             "open_app", 1.0,
             (("open:dot", "A dot shows what is open"), ("open:front", "Click it to bring it to the front"),
              ("open:close", "Right-click it to close it"))),
    ],
    "1.1.12": [
        Page("Clear glass", "See your wallpaper right through your widgets. The text stays easy to read, whatever is behind it.",
             "clear", 1.0,
             (("bar:settings", "Click the gear at the top"), ("colours", "Choose Clear at Colours"),
              ("see", "Your wallpaper shines through")), ("Open Settings", "settings"), big=True),
    ],
    "1.1.11": [
        Page("The dock on the side", "The dock can stand at the left or the right of your screen now. Drag it there, or "
             "choose its place.", "dock_side", 1.0,
             (("menu:apps", "Right-click the dock"), ("menu:edit", "Click Edit widget"),
              ("place", "Choose its place")), changed="1.1.5"),
        Page("Edit from Settings", "The picture of your desktop in Settings does more now. Click a widget there to change it.",
             "edit", 1.04,
             (("bar:settings", "Click the gear at the top"), ("pick", "Click a widget in the picture"),
              ("width", "Changes show right away")), ("Open Settings", "settings")),
    ],
    "1.1.10": [
        Page("Collections", "Your games in piles of covers. Click a pile and it opens in the same place.",
             "piles_pair", 0.86,
             (("pile:shut", "Click a pile to open it"), ("pile:open", "One click starts a game"),
              ("kinds", "Have Tabs? Switch in Edit widget")), ("Add Collections", "apps/piles"), big=True),
        Page("More from Steam", "See how far you are in your games, and how much you played. Put them side by side if you like.",
             "steam_pair", 1.0,
             (("nav:steam", "Click +, then choose Steam"), ("award", "Click a game for what is next"),
              ("week", "Look back at earlier weeks")), ("Choose from Steam", "steam/achievements")),
    ],
    "1.1.7": [
        Page("A fresh desktop", "Choose your widgets again and get them in a neat layout. You can always go back.",
             "desktop", 1.0,
             (("switches", "Turn on what you want"), ("neat", "Everything gets its place"),
              ("back", "Not better? Put it back")), ("Choose my widgets", "ready")),
        Page("Today", "The time, the date and the weather in one widget. The weather shows after you type your city.",
             "today/days", 1.05,
             (("bar:add", "Click + at the top"), ("nav:today", "Choose Today"),
              ("city", "Type your city")), ("Add Today", "today/days"), big=True),
        Page("Tick it off", "Notes can be a to-do list now. Click a box when something is done.",
             "notes/large", 1.1,
             (("todo:add", "Point at a note, click the list"), ("todo:type", "Type, and Enter for the next"),
              ("todo:done", "Click the box when it’s done"))),
    ],
    "1.1.6": [
        Page("All your games, found", "Steam, Epic, Xbox, EA and more: installed games show up by themselves. Pick, and see "
             "your widget fill up.", "adding", 1.08,
             (("menu:add", "Right-click a widget, Add apps"), ("find", "Type a few letters"),
              ("picker", "Pick as many as you like")), big=True),
        Page("The dock in its place", "There is one dock now, always in the middle of an edge of your screen. Drag it to another one.",
             "apps/dock", 1.85,
             (("menu:apps", "Right-click the dock"), ("menu:edit", "Click Edit widget"),
              ("place", "Choose its place")), changed="1.1.5"),
    ],
    "1.1.5": [
        Page("A whole new look", "Your widgets are made of glass now, in the colours of your wallpaper. Dark or light.",
             "cover", big=True),
        Page("The dock", "Your favourite apps in one slim bar, at any edge of your screen. "
             "Click to open or show one, right-click to close it.",
             "apps/dock", 1.85,
             (("bar:add", "Click + at the top"), ("cards:0", "Choose Apps, then Dock"),
              ("picker", "Pick your apps")), ("Add a dock", "apps/dock"), big=True),
        Page("Tiles", "The app you use most gets the biggest tile, and every tile has its app's colour.",
             "apps/tiles", 0.94,
             (("menu:apps", "Right-click an apps widget"), ("menu:edit", "Click Edit widget"),
              ("types", "Choose Tiles")), ("Add tiles", "apps/tiles")),
        Page("Music in colour", "The player takes on the colours of the album cover. There is a slim one too.",
             "media/player", 1.0,
             (("bar:add", "Click + at the top"), ("nav:media", "Choose Media"),
              ("players", "Player or Compact")), ("Choose a player", "media/player")),
        Page("Make it yours", "Type, name, width: everything about a widget is in one small panel next to it.",
             "edit", 1.04,
             (("menu:apps", "Right-click any widget"), ("menu:edit", "Click Edit widget"),
              ("width", "Changes show right away"))),
        Page("The right size", "Widgets grow with your screen now. Too small or too large? Change them all at once.",
             "sizes", 1.06,
             (("bar:settings", "Click the gear at the top"), ("size", "Pick a widget size"),
              ("layout", "Your layout moves along")), ("Open Settings", "settings")),
    ],
}


def pages_since(version: str, since: str = "") -> list:
    """The pages of every release after `since`, up to and with `version`, in the
    order they came: what is new is explained before what changed about it."""
    now, before = _version_key(version), _version_key(since)
    found = [v for v in TOURS if _version_key(v) <= now and (_version_key(v) > before if before else v == version)]
    return [(v, page) for v in sorted(found, key=_version_key) for page in TOURS[v]
            if not page.changed or before >= _version_key(page.changed)]


def split(pages: list) -> tuple[list, list]:
    """(what to show first, the rest). Nobody walks through many pages, so who
    skipped a lot of versions first gets only what changed most."""
    big = [entry for entry in pages if entry[1].big]
    if len(pages) <= MANY or not big:
        return pages, []
    return big, [entry for entry in pages if not entry[1].big]


def latest() -> str:
    return max(TOURS, key=_version_key)


def cover_path(version: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", "")) if hasattr(sys, "_MEIPASS") else Path(__file__).resolve().parents[2]
    return base / "desktop_widgets" / "assets" / "whats_new" / f"{version}.jpg"


# ── Pictures ───────────────────────────────────────────────

class Scene(previews.Stage):
    """A stage with what the small how-to pictures are made of."""

    def icon(self, name, cx, cy, size, color=None):
        from desktop_widgets.widgets.media_widget import _icon_font
        k = previews.K
        ImageDraw.Draw(self.im).text((cx * k, cy * k), ICON[name], fill=color or self.t.txt,
                                     font=_icon_font(round(size * k)), anchor="mm")

    def card(self, x, y, w, h, r=10, fill=None):
        """A piece of the app itself: a panel with a hairline and a soft shadow."""
        k = previews.K
        shade = Image.new("L", self.im.size)
        ImageDraw.Draw(shade).rounded_rectangle([v * k for v in (x, y + 3, x + w, y + h + 3)], radius=r * k, fill=70)
        self.im.paste((0, 0, 0, 255), (0, 0), shade.filter(ImageFilter.GaussianBlur(6 * k)))
        self.rect(x, y, w, h, r, self.t.border)
        self.rect(x + 1, y + 1, w - 2, h - 2, r - 1, fill or self.t.bg)

    def cursor(self, x, y):
        k, shape = previews.K * 2, ((0, 0), (0, 17), (4, 13.3), (7, 19.5), (9.8, 18.3), (7, 12.3), (12.5, 12.3))
        size = 24 * k
        mark = Image.new("RGBA", (size, size))
        points = [((px + 3) * k, (py + 2) * k) for px, py in shape]
        d = ImageDraw.Draw(mark)
        d.line(points + points[:2], fill="#101114", width=round(2.6 * k), joint="curve")
        d.polygon(points, fill="#ffffff")
        self.paste(mark.reduce(2), x - 3, y - 2)

    def segments(self, x, y, w, names, on, h=34):
        t = self.t
        self.rect(x, y, w, h, 10, t.border)
        self.rect(x + 1, y + 1, w - 2, h - 2, 9, t.btn)
        step = (w - 6) / len(names)
        for i, name in enumerate(names):
            if i == on:
                self.rect(x + 3 + i * step, y + 3, step, h - 6, 8, t.accent)
            self.text(x + 3 + (i + 0.5) * step, y + h / 2, name, 12, th.on_color(t.accent) if i == on else t.txt,
                      semi=i == on, anchor="mm")
        return x + 3 + (on + 0.5) * step


NOTCH_INK = {"night": "#08080a", "lit": "#2c2c31", "faint": "#3c3c42", "soft": "#b9bbc2", "white": "#ffffff"}
NOTCH_TABS = (("music", "music"), ("mixer", "volume"), ("timer", "timer"), ("todo", "checklist"),
              ("shelf", "folder"), ("actions", "grid"))
_DIGITS = {"2": ("111", "001", "111", "100", "111"), "5": ("111", "100", "111", "001", "111"),
           "0": ("111", "101", "101", "101", "111"), ":": ("0", "1", "0", "1", "0")}


def _notch(s, cx, w, h, on=None, tab=None):
    """The notch, open, hanging from the top: black, like the real one, whatever the
    colours. Its tabs as icons, + and the gear, and below them what the tab holds.
    Returns the middle of the button that is lit."""
    t, ink, at, tab = s.t, NOTCH_INK, None, tab or "mixer"
    s.rect(cx - w / 2, -20, w, h + 20, 14, ink["night"])
    size, y = 15, 13
    for i, name in enumerate(("settings", "add")):
        x = cx + w / 2 - 10 - size / 2 - i * (size + 4)
        lit = name == on
        if lit:
            s.rect(x - size / 2, y - size / 2, size, size, size / 2, t.accent)
            at = x, y
        s.icon(name, x, y, 6.5, th.on_color(t.accent) if lit else ink["soft"])
    left = cx - w / 2 + 8
    for name, glyph in NOTCH_TABS:
        if name == tab:
            s.rect(left, y - 7, 18, 14, 7, ink["lit"])
        s.icon(glyph, left + 9, y, 6.5, ink["white"] if name == tab else ink["soft"])
        left += 20
    x0, x1, top = cx - w / 2 + 10, cx + w / 2 - 10, y + 12
    {"music": _notch_music, "mixer": _notch_mixer, "timer": _notch_timer, "todo": _notch_todo,
     "shelf": _notch_shelf, "actions": _notch_actions}[tab](s, x0, x1, top, h)
    return at


def _notch_mixer(s, x0, x1, top, h):
    ink, step = NOTCH_INK, (h - top - 4) / 3
    for i in range(3):                                      # a few apps and their volumes
        ry = top + step * (i + 0.5)
        s.rect(x0, ry - 4, 8, 8, 2, (s.t.accent, "#1db954", "#e8743b")[i])
        s.rect(x0 + 14, ry - 1, x1 - x0 - 14, 2, 1, ink["faint"])
        s.rect(x0 + 14, ry - 1, (x1 - x0 - 14) * (0.8, 0.5, 0.65)[i], 2, 1, ink["white"])
        s.rect(x0 + 14 + (x1 - x0 - 14) * (0.8, 0.5, 0.65)[i] - 3, ry - 3, 6, 6, 3, ink["white"])


def _notch_music(s, x0, x1, top, h):
    ink, side = NOTCH_INK, min(30, h - top - 16)
    s.rect(x0, top + 2, side, side, 5, "#c2385a")
    s.rect(x0 + side * 0.3, top + 2 + side * 0.3, side * 0.4, side * 0.4, side * 0.2, "#ffd25e")
    s.text(x0 + side + 7, top + 2 + side * 0.36, "Midnight City", 7, ink["white"], semi=True)
    s.text(x0 + side + 7, top + 2 + side * 0.72, "M83", 6, ink["soft"])
    for i, name in enumerate(("next", "pause", "prev")):
        s.icon(name, x1 - 6 - i * 15, top + 2 + side / 2, 6.5, ink["white"])
    y = top + side + 9
    s.rect(x0, y - 1, x1 - x0, 2, 1, ink["faint"])
    s.rect(x0, y - 1, (x1 - x0) * 0.4, 2, 1, ink["white"])


def _notch_timer(s, x0, x1, top, h):
    ink, pitch, x = NOTCH_INK, 3.0, x0
    for ch in "25:00":
        rows = _DIGITS[ch]
        for r, line in enumerate(rows):
            for c, on in enumerate(line):
                s.rect(x + c * pitch, top + 3 + r * pitch, pitch * 0.72, pitch * 0.72, pitch * 0.36,
                       ink["white"] if on == "1" else ink["lit"])
        x += (len(rows[0]) + 1) * pitch
    s.text(x0, top + 24, "25 minute focus", 5.5, ink["soft"])
    cy = top + 9
    for i, minutes in enumerate((15, 25, 45)):
        mx = x + 12 + i * 15
        if minutes == 25:
            s.rect(mx - 6, cy - 6, 12, 12, 6, ink["faint"])
        s.text(mx, cy, str(minutes), 5.5, ink["white"] if minutes == 25 else ink["soft"], semi=True, anchor="mm")
    s.rect(x1 - 16, cy - 8, 16, 16, 8, ink["white"])
    s.icon("play", x1 - 8, cy, 6, "#111114")


def _notch_todo(s, x0, x1, top, h):
    ink = NOTCH_INK
    for i, (text, done) in enumerate((("Gym at six", False), ("Reply to Sam", True), ("Add a task", None))):
        ry = top + 5 + i * 11
        if done is None:
            s.icon("add", x0 + 4, ry, 5.5, ink["soft"])
        elif done:
            s.rect(x0, ry - 4, 8, 8, 4, ink["white"])
        else:
            s.rect(x0, ry - 4, 8, 8, 4, ink["soft"])
            s.rect(x0 + 1, ry - 3, 6, 6, 3, ink["night"])
        s.text(x0 + 13, ry, text, 6, ink["white"] if done is False else ink["soft"])
        if done:
            s.rect(x0 + 13, ry - 0.4, 40, 0.8, 0.4, ink["soft"])


def _notch_shelf(s, x0, x1, top, h):
    ink = NOTCH_INK
    for i, (glyph, name, colour) in enumerate((("document", "Notes", "#ffffff"), ("picture", "Photo", "#7fc4ff"),
                                               ("folder", "Work", "#ffc83d"))):
        x = x0 + i * 30
        s.icon(glyph, x + 12, top + 9, 10, colour)
        s.text(x + 12, top + 23, name, 5, ink["white"], anchor="mm")


def _notch_actions(s, x0, x1, top, h):
    ink = NOTCH_INK
    names = (("camera", "Shot"), ("record", "Record"), ("desktop", "Desktop"), ("lock", "Lock"))
    gap = 4
    bw = (x1 - x0 - gap * (len(names) - 1)) / len(names)
    for i, (glyph, label) in enumerate(names):
        x = x0 + i * (bw + gap)
        s.rect(x, top + 1, bw, 26, 7, ink["lit"])
        s.icon(glyph, x + bw / 2, top + 10, 7, ink["white"])
        s.text(x + bw / 2, top + 21, label, 4.8, ink["white"], anchor="mm")


def _bar(s, _data, which):
    """The top of the screen, with the notch: closed, or open with a button lit."""
    if which == "none":
        s.rect(s.w / 2 - 30, -14, 60, 26, 9, NOTCH_INK["night"])
        return s.cursor(s.w / 2 + 4, 6)
    x, y = _notch(s, s.w / 2, 196, 66, which)
    s.cursor(x + 3, y + 3)


def _notch_scene(s, _data, tab=None):
    """The notch open, on a tab or (the page's picture) on the volumes."""
    if tab:
        _notch(s, s.w / 2, 196, 66, tab=tab)
        s.cursor(s.w / 2 + 52, 52)
    else:
        _notch(s, s.w / 2, 196, 66, tab="mixer")


def _feedback(s, _data):
    """The window to write in."""
    t, w, h = s.t, 440, 226
    x, y = (s.w - w) / 2, (s.h - h) / 2
    s.card(x, y, w, h, 14)
    s.text(x + 20, y + 25, "Send feedback", 14, semi=True)
    s.segments(x + 20, y + 44, w - 40, ("Problem", "Idea", "Something else"), 1)
    s.rect(x + 20, y + 88, w - 40, 78, 10, t.border)
    s.rect(x + 21, y + 89, w - 42, 76, 9, t.btn)
    s.text(x + 34, y + 107, "A widget that shows my calendar, next to Today.", 12.5)
    s.rect(x + w - 104, y + h - 48, 84, 32, 9, t.accent)
    s.text(x + w - 62, y + h - 32, "Send", 12.5, th.on_color(t.accent), semi=True, anchor="mm")
    s.cursor(x + w - 46, y + h - 28)


def _send(s, _data):
    """The Feedback row of Settings."""
    t, x, w = s.t, 14, s.w - 28
    s.card(x, 32, w, 58, 12)
    s.text(x + 14, 52, "Feedback", 12.5)
    s.text(x + 14, 70, "A problem or an idea", 10, t.txt2)
    s.rect(x + w - 112, 46, 100, 30, 8, t.border)
    s.rect(x + w - 111, 47, 98, 28, 7, t.btn)
    s.text(x + w - 62, 61, "Send feedback", 11.5, anchor="mm")
    s.cursor(x + w - 44, 66)


def _write(s, _data):
    t, x, w = s.t, 14, s.w - 28
    s.card(x, 14, w, 100, 12)
    s.rect(x + 11, 25, w - 22, 44, 8, t.border)
    s.rect(x + 12, 26, w - 24, 42, 7, t.btn)
    s.text(x + 22, 39, "What would you like to see?", 11.5, t.txt2)
    s.rect(x + w - 79, 77, 68, 28, 8, t.accent)
    s.text(x + w - 45, 91, "Send", 12, th.on_color(t.accent), semi=True, anchor="mm")
    s.cursor(x + w - 32, 95)


def _new_players(s, data):
    """The three new types next to each other."""
    for look, dx in (("record", -283), ("album", 0), ("wave", 283)):
        previews._media(look, dx)(s, data)


def _looks(s, _data):
    x, w = 14, s.w - 28
    s.card(x, 26, w, 78, 12)
    s.text(x + 13, 43, "Type", 11, s.t.txt2)
    s.cursor(s.segments(x + 11, 56, w - 22, ("Record", "Album", "Wave"), 0) + 26, 81)


def _cards(s, data, on):
    """Add widget: four types, one of them chosen."""
    t, on = s.t, int(on)
    x, y = 14, 10
    s.card(x, y, s.w - 28, s.h + 20, 12)
    s.rect(x + 1, y + 1, 62, s.h + 18, 11, th.mix(t.bg, t.txt, 0.05))
    s.rect(x + 8, y + 12, 48, 18, 5, th.mix(t.bg, t.txt, 0.14))
    s.text(x + 14, y + 21, "Apps", 9.5)
    for i, name in enumerate(("Media", "Steam", "System")):
        s.text(x + 14, y + 43 + i * 22, name, 9.5, t.txt2)
    cw, ch = 78, 54
    for i, name in enumerate(("Dock", "Icons", "Tiles", "Tabs")):
        cx, cy = x + 72 + i % 2 * (cw + 7), y + 10 + i // 2 * (ch + 6)
        s.rect(cx, cy, cw, ch, 8, t.accent if i == on else t.border)
        edge = 2 if i == on else 1
        s.rect(cx + edge, cy + edge, cw - 2 * edge, ch - 2 * edge, 8 - edge, t.btn)
        s.text(cx + 8, cy + ch - 10, name, 9.5, semi=True)
        tint = th.mix(t.btn, t.txt, 0.2)
        shapes = {0: [(12, 14, 54, 14)], 1: [(14 + a * 13, 8 + b * 13, 9, 9) for a in range(4) for b in range(2)],
                  2: [(14, 7, 24, 24), (41, 7, 24, 11), (41, 20, 11, 11), (54, 20, 11, 11)],
                  3: [(14, 7, 20, 7)] + [(14 + a * 13, 20, 9, 9) for a in range(4)]}[i]
        for n, (a, b, sw, sh) in enumerate(shapes):
            s.rect(cx + a, cy + b, sw, sh, 3, t.accent if i == on and n == 0 else tint)
    s.cursor(x + 72 + on % 2 * (cw + 7) + 56, y + 10 + on // 2 * (ch + 6) + 32)


def _nav(s, _data, which):
    t = s.t
    x, y, w = 60, 10, 144
    s.card(x, y, w, s.h + 20, 12)
    s.text(x + 14, y + 19, "Add widget", 12.5, semi=True)
    kinds = [("apps", "Apps", "apps"), ("media", "Media", "music"), ("steam", "Steam", "game")]
    if which == "today":
        kinds[1:] = [("today", "Today", "calendar"), kinds[1]]
    for i, (key, name, icon) in enumerate(kinds):
        top = y + 36 + i * 28
        if key == which:
            s.rect(x + 8, top, w - 16, 26, 7, th.mix(t.bg, t.txt, 0.14))
            s.rect(x + 8, top + 6, 3, 14, 1, t.accent)
            at = x + 92, top + 14
        s.icon(icon, x + 24, top + 13, 13)
        s.text(x + 42, top + 13, name, 11.5)
    s.cursor(*at)


def _pick_tiles(s, apps, x, y, cell, cols, chosen, size, names=True):
    """Apps to choose from, some of them picked."""
    t = s.t
    for i, app in enumerate(apps):
        cx, top = x + (i % cols + 0.5) * cell, y + i // cols * (cell + 2)
        if i in chosen:
            s.rect(cx - cell / 2 + 2, top, cell - 4, cell - 2, 9, t.accent)
            s.rect(cx - cell / 2 + 3, top + 1, cell - 6, cell - 4, 8, th.mix(t.bg, t.accent, 0.24))
        s.app(app, cx, top + cell * (0.4 if names else 0.48), size)
        if names:
            s.text(cx, top + cell * 0.8, app["name"], 9.5, anchor="mm", room=cell - 12)
        if i in chosen:
            s.rect(cx + cell / 2 - 19, top + 5, 13, 13, 6.5, t.accent)
            s.icon("check", cx + cell / 2 - 12.5, top + 11.5, 7, th.on_color(t.accent))


def _picker(s, data):
    s.card(16, 10, s.w - 32, s.h + 20, 12)
    _pick_tiles(s, previews.sample_apps(data)[:8], 24, 18, (s.w - 48) / 4, 4, (0, 2), 28, names=False)
    s.cursor(24 + (s.w - 48) / 4 * 2.6, 58)


def _move(s, data):
    """A widget on its way to another place."""
    s.rect(30, 22, 104, 78, 14, th.mix(s.t.btn, s.t.txt, 0.12))
    x, y = 122, 32
    s.card(x, y, 104, 78, 14)
    for i, app in enumerate(previews.sample_apps(data)[:4]):
        s.app(app, x + 30 + i % 2 * 44, y + 23 + i // 2 * 33, 23)
    s.cursor(x + 84, y + 54)


def _mini(s, x, y, w, h):
    """A small screen with a neat desktop on it."""
    t = s.t
    s.card(x, y, w, h, 9, th.mix(t.btn, "#3a6ea5", 0.35))
    face, line, u = t.bg, th.mix(t.bg, t.txt, 0.35), w / 190
    wide = 50 * u
    right, left = x + w - 7 * u - wide, x + 7 * u
    s.rect(right, y + 7 * u, wide, 16 * u, 4 * u, face)
    s.rect(right + 5 * u, y + 11 * u, 18 * u, 7 * u, 2 * u, line)
    s.rect(right, y + 26 * u, wide, 27 * u, 4 * u, face)
    for i in range(8):
        s.rect(right + (6 + i % 4 * 10.5) * u, y + (31 + i // 4 * 10) * u, 7 * u, 7 * u, 2 * u,
               ("#4cc2ff", "#ff8a65", "#4ade80", "#a78bfa")[(i + i // 4) % 4])
    foot = y + h - 7 * u
    s.rect(left, foot - 30 * u, wide, 30 * u, 4 * u, face)
    s.rect(left + 5 * u, foot - 25 * u, 15 * u, 15 * u, 3 * u, "#d9775f")
    s.rect(left + 24 * u, foot - 21 * u, 19 * u, 3 * u, u, line)
    s.rect(left + 5 * u, foot - 6 * u, 38 * u, 2 * u, u, line)
    s.rect(x + w / 2 - 26 * u, foot - 12 * u, 52 * u, 12 * u, 4 * u, face)
    for i in range(5):
        s.rect(x + w / 2 + (-22 + i * 9.4) * u, foot - 9.4 * u, 7 * u, 7 * u, 2 * u,
               ("#f2c14e", "#4cc2ff", "#4ade80", "#ff8a65", "#a78bfa")[i])


def _switch(s, x, y, on):
    s.rect(x, y - 8, 30, 16, 8, s.t.accent if on else th.mix(s.t.bg, s.t.txt, 0.3))
    s.rect(x + (17 if on else 3), y - 5, 10, 10, 5, th.on_color(s.t.accent) if on else s.t.bg)


def _switches(s, _data):
    """The list with a switch for every widget."""
    x, w = 34, s.w - 68
    s.card(x, 12, w, s.h + 20, 12)
    for i, (name, on) in enumerate((("Today", True), ("Dock", True), ("Steam", False), ("Notes", True))):
        s.text(x + 16, 34 + i * 27, name, 12, semi=True)
        _switch(s, x + w - 46, 34 + i * 27, on)
    s.cursor(x + w - 26, 40)


def _neat(s, _data):
    _mini(s, (s.w - 184) / 2, 9, 184, 108)


def _back(s, _data):
    """The card that asks whether to keep the new desktop."""
    t, x, w = s.t, 24, s.w - 48
    s.card(x, 26, w, 78, 12)
    s.text(x + 14, 46, "Do you like it?", 12.5, semi=True)
    half = (w - 36) / 2
    s.rect(x + 14, 64, half, 28, 8, t.border)
    s.rect(x + 15, 65, half - 2, 26, 7, t.btn)
    s.text(x + 14 + half / 2, 78, "Put it back", 11.5, anchor="mm")
    s.rect(x + 22 + half, 64, half, 28, 8, t.accent)
    s.text(x + 22 + half * 1.5, 78, "Keep it", 11.5, th.on_color(t.accent), True, "mm")
    s.cursor(x + half - 4, 82)


def _desktop(s, _data):
    """The ready-made desktop next to its switches."""
    w = 420
    x, y, h = (s.w - w - 200) / 2, 26, s.h - 52
    _mini(s, x, y, w, h)
    s.card(x + w + 16, y, 184, h, 14)
    names = ("Today", "Dock", "Games", "Steam", "Music", "Notes")
    for i, name in enumerate(names):
        cy = y + (i + 0.5) * h / len(names)
        s.text(x + w + 34, cy, name, 13, semi=True)
        _switch(s, x + w + 152, cy, name != "Steam")


def _pick(s, _data):
    """A widget pointed at in the picture of the desktop."""
    x, y, w, h = 24, 12, s.w - 48, s.h - 24
    _mini(s, x, y, w, h)
    u = w / 190
    left, top, wide, tall = x + w - 57 * u, y + 26 * u, 50 * u, 27 * u
    im = s.im.copy()                                # the line goes around it, not over it
    s.rect(left - 2, top - 2, wide + 4, tall + 4, 4 * u + 2, s.t.accent)
    k = previews.K
    box = [round(v * k) for v in (left + .5, top + .5, left + wide - .5, top + tall - .5)]
    s.im.paste(im.crop(box), box[:2])
    s.cursor(left + wide * .55, top + tall * .6)


def _through(s) -> None:
    """From here on this picture's widgets are clear glass, over what it shows now."""
    s.t = th.for_mode("clear")
    s.light = th.is_light(s.t)
    size = s.im.size
    s.back = glass._clear(s.im.convert("RGB").reduce(4), s.light).resize(size, Image.Resampling.BILINEAR)


def _clear(s, data):
    """The same apps in the glass you know and in clear glass."""
    apps, w, h, gap = previews.sample_apps(data)[:6], 290, 206, 28
    x, y = (s.w - 2 * w - gap) / 2, (s.h - h) / 2
    wall = s.im.copy()
    for i, name in enumerate(("Light" if s.light else "Dark", "Clear")):
        if i:
            now, s.im = s.im, wall
            _through(s)
            s.im = now
        left = x + i * (w + gap)
        s.glass(left, y, w, h, 20)
        s.text(left + 16, y + 23, name, 13, semi=True)
        s.icons(left, y + 44, w, apps, 3)


def _app_window(s, app, x, y, w, h):
    """An app's window: its icon and name in the bar, and grey lines."""
    s.card(x, y, w, h, 10)
    s.app(app, x + 18, y + 16, 16)
    s.text(x + 32, y + 16, app["name"], 11, semi=True, room=w - 72)
    s.icon("close", x + w - 18, y + 16, 9)
    for i, part in enumerate((0.8, 0.6, 0.72, 0.45, 0.66, 0.5)):
        if 40 + i * 20 + 9 < h:
            s.rect(x + 16, y + 40 + i * 20, (w - 32) * part, 9, 4.5, s.t.btn_h)


def _with_dots(data):
    """Apps that can have a dot: not games that start from a link."""
    return sorted(previews.sample_apps(data), key=lambda a: a["path"].lower().endswith(".url"))


def _open_bar(s, apps, cx, y, size, is_open, on, used=None):
    """A lying dock with dots. Returns the middle of the app that is pointed at."""
    step = size * 1.24
    w, h = step * len(apps) + size * 0.4, size * 1.6
    x = cx - w / 2
    s.glass(x, y, w, h, h * 0.28)
    for i, app in enumerate(apps):
        at = x + size * 0.2 + step * (i + 0.5)
        s.app(app, at, y + h * 0.46, size * (1.14 if i == on else 1))
        if i == used:
            s.rect(at - size * 0.34, y + h - 7, size * 0.68, 4, 2, s.t.accent)
        elif i in is_open:
            s.rect(at - 2, y + h - 7, 4, 4, 2, s.t.txt)
    return x + size * 0.2 + step * ((on or 0) + 0.5)


def _close_menu(s, x, y):
    s.card(x, y, 116, 66, 10)
    s.rect(x + 5, y + 34, 106, 27, 6, s.t.accent)
    for i, (icon, name) in enumerate((("open", "Open"), ("close", "Close"))):
        color = th.on_color(s.t.accent) if i else s.t.txt
        s.icon(icon, x + 20, y + 19 + i * 28.5, 11, color)
        s.text(x + 38, y + 19 + i * 28.5, name, 11.5, color)
    s.cursor(x + 88, y + 50)


def _open_app(s, data):
    """An app in front, above the dock it was clicked in."""
    apps = _with_dots(data)[:7]
    y = s.h - 92
    _app_window(s, apps[3], s.w / 2 - 170, 26, 340, max(40, y - 48))
    at = _open_bar(s, apps, s.w / 2, y, 46, (0, 3, 4), 3)
    s.cursor(at + 4, y + 38)


def _used(s, data):
    """The app in use, with its strip in the dock."""
    apps, y = _with_dots(data)[:7], s.h - 92
    _app_window(s, apps[2], s.w / 2 - 170, 26, 340, max(40, y - 48))
    _open_bar(s, apps, s.w / 2, y, 46, (0, 2, 4), None, 2)


def _strip(s, data, which):
    used = {"0": None, "1": 1, "2": 2}[which]
    at = _open_bar(s, _with_dots(data)[:4], s.w / 2, 34, 38, (1, 2), 2 if used == 2 else None, used)
    if used == 2:
        s.cursor(at + 4, 66)


def _open(s, data, which):
    apps, mid = _with_dots(data)[:4], s.w / 2
    if which == "dot":
        at = _open_bar(s, apps, mid, 34, 38, (1,), 1)
        ring = 18
        s.rect(at - ring / 2, 34 + 60.8 - 5 - ring / 2, ring, ring, ring / 2, _rgb(s.t.accent) + (90,))
        s.rect(at - 3, 34 + 60.8 - 8, 6, 6, 3, s.t.accent)
        return
    if which == "front":
        _app_window(s, apps[1], mid - 88, 8, 176, 70)
        s.cursor(_open_bar(s, apps, mid, 84, 26, (1,), 1) + 3, 104)
        return
    at = _open_bar(s, apps, mid, 84, 26, (1,), 1)
    _close_menu(s, at + 4, 14)


def _colours(s, _data):
    x, w = 14, s.w - 28
    s.card(x, 26, w, 78, 12)
    s.text(x + 13, 43, "Colours", 11, s.t.txt2)
    s.cursor(s.segments(x + 11, 56, w - 22, ("Auto", "Light", "Dark", "Clear"), 3) + 16, 81)


def _see(s, data):
    """Shapes going on behind a widget."""
    for cx, cy, r, color in ((60, 30, 46, "#4cc2ff"), (s.w - 50, s.h - 26, 58, "#ff8a65"), (s.w - 80, 18, 26, "#a78bfa")):
        s.rect(cx - r, cy - r, 2 * r, 2 * r, r, color)
    _through(s)
    w, h = 176, 70
    x, y = (s.w - w) / 2, (s.h - h) / 2
    s.glass(x, y, w, h, 14)
    for i, app in enumerate(previews.sample_apps(data)[:3]):
        s.app(app, x + 36 + i * 52, y + h / 2, 38)


def _city(s, _data):
    """Typing a city."""
    t, x, w = s.t, 16, s.w - 32
    s.card(x, 10, w, s.h + 20, 12)
    s.rect(x + 10, 21, w - 20, 30, 8, t.accent)
    s.rect(x + 11, 22, w - 22, 28, 7, t.btn)
    s.rect(x + 25 + s.text(x + 22, 36, "Par", 12), 29, 1.5, 14, 0.5, t.accent)
    s.rect(x + 10, 57, w - 20, 28, 7, t.btn_h)
    for i, (name, area) in enumerate((("Paris", "France"), ("Parma", "Italy"))):
        wide = s.text(x + 22, 71 + i * 28, name, 12, semi=True)
        s.text(x + 30 + wide, 71 + i * 28, area, 11, t.txt2)
    s.cursor(x + 128, 72)


def _todo(s, _data, which):
    """A note with things to tick off."""
    t, x, w = s.t, 30, s.w - 60
    s.card(x, 12, w, s.h + 20, 14)
    s.text(x + 14, 31, "Notes", 12, semi=True)
    if which == "add":
        s.rect(x + w - 35, 18, 26, 26, 7, t.btn_h)
        s.icon("checklist", x + w - 22, 31, 13)
        s.cursor(x + w - 18, 36)
    for i, name in enumerate(("Buy bread", "Call the garage", "Game night")[:1 if which == "add" else 3]):
        y, done = 58 + i * 23, which == "done" and i == 0
        s.rect(x + 14, y - 7, 14, 14, 4, t.accent if done else t.txt2)
        if done:
            s.icon("check", x + 21, y, 9, th.on_color(t.accent))
        else:
            s.rect(x + 15, y - 6, 12, 12, 3, t.bg)
        wide = s.text(x + 36, y, name[:6] if which == "type" and i == 2 else name, 12, t.txt2 if done else t.txt)
        if done:
            s.rect(x + 36, y + 0.5, wide, 1, 0, t.txt2)
            s.cursor(x + 22, y + 2)
        if which == "type" and i == 2:
            s.rect(x + 38 + wide, y - 7, 1.5, 14, 0.5, t.accent)


def _find(s, data):
    """Typing in the search box."""
    t, x, w = s.t, 16, s.w - 32
    s.card(x, 10, w, s.h + 20, 12)
    s.rect(x + 10, 21, w - 20, 30, 8, t.border)
    s.rect(x + 11, 22, w - 22, 28, 7, t.btn)
    s.icon("search", x + 26, 36, 11, t.txt2)
    app = previews.sample_apps(data)[0]
    end = s.text(x + 42, 36, app["name"][:3].lower(), 12)
    s.rect(x + 44 + end, 29, 1.5, 14, 0.5, t.accent)
    _pick_tiles(s, [app], x + 8, 58, 66, 1, (0,), 28)


def _adding(s, data):
    """Add apps: the widget on the left, what you can pick on the right."""
    apps = previews.sample_apps(data)
    x, y, cell = (s.w - 640) / 2, (s.h - 230) / 2, 78
    s.glass(x, y + 12, 206, 206, 20)
    s.text(x + 16, y + 35, "Apps", 13, semi=True)
    s.icons(x, y + 56, 206, [apps[0], apps[2], apps[5], apps[6]], 2)
    s.card(x + 226, y, 414, 230, 14)
    t = s.t
    s.rect(x + 240, y + 13, 386, 32, 9, t.border)
    s.rect(x + 241, y + 14, 384, 30, 8, t.btn)
    s.icon("search", x + 258, y + 29, 12, t.txt2)
    s.text(x + 276, y + 29, "Search games and programs", 12, t.txt2)
    _pick_tiles(s, apps[:10], x + 238, y + 58, cell, 5, (0, 2, 5, 6), 36)
    s.cursor(x + 238 + cell * 1.7, y + 58 + cell * 1.6)


def _place(s, _data):
    x, w = 14, s.w - 28
    s.card(x, 26, w, 78, 12)
    s.text(x + 13, 43, "Place", 11, s.t.txt2)
    s.cursor(s.segments(x + 11, 56, w - 22, ("Left", "Bottom", "Top", "Right"), 0) + 16, 81)


def _dock_side(s, data):
    """A standing dock, with the name of the app that is pointed at."""
    apps = previews.sample_apps(data)[:4]
    height = len(apps) * 58 + 24
    x, y = 26, (s.h - height) / 2
    s.glass(x, y, 74, height, 20)
    for i, app in enumerate(apps):
        big, cy = 58 if i == 1 else 46, y + 12 + 58 * (i + 0.5)
        s.app(app, x + 14 + big / 2, cy, big)
        if i in (0, 1, 3):
            s.rect(x + 6, cy - 2, 4, 4, 2, s.t.txt3)
    cy, name = y + 12 + 58 * 1.5, apps[1]["name"]
    wide = min(170, s.text(0, -40, name, 13, semi=True) + 26)
    s.card(x + 86, cy - 15, wide, 30, 9)
    s.text(x + 99, cy, name, 13, semi=True, room=wide - 24)
    s.cursor(x + 50, cy + 8)


def _menu(s, data, which):
    """A widget with its right-click menu."""
    t = s.t
    x, y = 26, 14
    s.card(x, y, 118, 90, 14)
    for i, app in enumerate(previews.sample_apps(data)[:4]):
        s.app(app, x + 34 + i % 2 * 50, y + 26 + i // 2 * 38, 26)
    if which == "apps":
        s.cursor(x + 74, y + 48)
        s.rect(x + 134, y + 28, 78, 26, 13, th.mix(t.bg, t.txt, 0.12))
        s.text(x + 173, y + 41, "Right-click", 10.5, anchor="mm")
        return
    mx, my, w = x + 74, y + 8, 134
    s.card(mx, my, w, 98, 10)
    on = 0 if which == "add" else 1
    s.rect(mx + 5, my + 7.5 + on * 28.5, w - 10, 27, 6, t.accent)
    for i, (icon, name) in enumerate((("add", "Add apps"), ("edit", "Edit widget"), ("delete", "Remove"))):
        color = th.on_color(t.accent) if i == on else t.danger if i == 2 else t.txt
        s.icon(icon, mx + 20, my + 21 + i * 28.5, 12, color)
        s.text(mx + 38, my + 21 + i * 28.5, name, 11.5, color)
    s.cursor(mx + 106, my + 21.5 + on * 28.5)


def _types(s, _data):
    x, w = 14, s.w - 28
    s.card(x, 26, w, 78, 12)
    s.text(x + 13, 43, "Type", 11, s.t.txt2)
    s.cursor(s.segments(x + 11, 56, w - 22, ("Dock", "Icons", "Tiles", "Tabs"), 2) + 15, 81)


def _kinds(s, _data):
    x, w = 14, s.w - 28
    s.card(x, 26, w, 78, 12)
    s.text(x + 13, 43, "Type", 11, s.t.txt2)
    s.cursor(s.segments(x + 11, 56, w - 22, ("Tabs", "Collections"), 1) + 36, 81)


def _small(s, image, x, y, scale):
    """A widget drawn at its own size (previews.K), smaller on a card of its own."""
    k = previews.K
    size = round(image.width * scale), round(image.height * scale)
    s.card(x, y, size[0] / k, size[1] / k, 20 * scale)
    s.paste(image.resize(size, Image.Resampling.LANCZOS), x, y)


def _collections(s, data):
    from desktop_widgets.ui import piles
    groups, played = previews.game_groups(data)
    return piles.Scene(groups, [piles.order(g["apps"], played) for g in groups], played, s.t, 360,
                       piles.height(len(groups), 2), previews.K)


def _piles_pair(s, data):
    """The piles, and what a click makes of them."""
    scene, k = _collections(s, data), previews.K
    for open_, dx in ((0.0, -198), (1.0, 198)):
        s.paste(scene.draw(Image.new("RGBA", (360 * k, scene.H * k)), open_), *s.panel(360, scene.H, dx=dx))
    s.icon("chevron_right", s.w / 2, s.h / 2, 16, "#ffffff" if s.back or not s.light else None)


def _pile(s, data, state):
    """Collections, closed or with one open."""
    open_ = state == "open"
    scene = _collections(s, data)
    image = scene.draw(Image.new("RGBA", (360 * previews.K, scene.H * previews.K)), float(open_))
    scale = 0.6 if open_ else 0.62
    x, y = (s.w - 360 * scale) / 2, 10
    _small(s, image, x, y, scale)
    hx, hy, hw, hh = scene.hero if open_ else scene.boxes[0]
    s.cursor(x + (hx + hw * (0.955 if open_ else 0.62)) * scale, y + (hy + hh * (0.86 if open_ else 0.5)) * scale)


def _award(s, data):
    from desktop_widgets.ui import steam_cards as cards
    scene, k = previews.awards_scene(s.t), previews.K
    which = scene.next_game or 0
    image = scene.draw(Image.new("RGBA", (360 * k, cards.H * k)), 1.0, which)
    _small(s, image, (s.w - 360 * 0.62) / 2, 10, 0.62)


def _week(s, data):
    from desktop_widgets.ui import steam_cards as cards
    k, x = previews.K, (s.w - 360 * 0.62) / 2
    _small(s, previews.week_scene(s.t).draw(Image.new("RGBA", (360 * k, cards.H * k))), x, 10, 0.62)
    s.cursor(x + 306 * 0.62, 10 + 32 * 0.62)


def _steam_pair(s, data):
    """Achievements and Playtime next to each other."""
    from desktop_widgets.ui import steam_cards as cards
    k = previews.K
    for scene, dx in ((previews.awards_scene(s.t), -187), (previews.week_scene(s.t), 187)):
        s.paste(scene.draw(Image.new("RGBA", (360 * k, cards.H * k))), *s.panel(360, cards.H, dx=dx))


def _size(s, _data):
    x, w = 14, s.w - 28
    s.card(x, 26, w, 78, 12)
    s.text(x + 13, 43, "Widget size", 11, s.t.txt2)
    s.cursor(s.segments(x + 11, 56, w - 22, ("Small", "Normal", "Large"), 1) + 22, 81)


def _width(s, _data):
    t = s.t
    x, w = 14, s.w - 28
    s.card(x, 32, w, 64, 12)
    s.text(x + 16, 64, "Width", 12.5)
    bx = x + w - 122
    s.rect(bx, 47, 108, 34, 9, t.border)
    s.rect(bx + 1, 48, 106, 32, 8, t.btn)
    s.rect(bx + 74, 50, 31, 28, 7, t.btn_h)
    s.icon("remove", bx + 18, 64, 10)
    s.text(bx + 54, 64, "3", 13, semi=True, anchor="mm")
    s.icon("add", bx + 89, 64, 10)
    s.cursor(bx + 92, 67)


def _players(s, _data):
    t, art = s.t, previews._sunset()
    def cover(x, y, n):
        s.rect(x, y, n, n, 6, "#000000")
        k = previews.K
        mask = Image.new("L", (round(n * k * 2),) * 2)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, mask.height - 1), radius=12 * k, fill=255)
        image = art.resize((round(n * k),) * 2).convert("RGBA")
        image.putalpha(mask.resize(image.size))
        s.paste(image, x, y)
    pink = "#f2a07b"
    s.card(18, 14, 96, 100, 12, th.mix(t.bg, "#a35a5a", 0.35))
    cover(28, 24, 42)
    s.rect(28, 76, 76, 3, 1, th.mix(t.bg, t.txt, 0.3))
    s.rect(28, 76, 34, 3, 1, pink)
    s.rect(57, 86, 18, 18, 9, pink)
    s.card(126, 42, 120, 44, 12, th.mix(t.bg, "#a35a5a", 0.35))
    cover(133, 49, 30)
    s.rect(171, 56, 38, 4, 2, t.txt)
    s.rect(171, 71, 44, 3, 1, th.mix(t.bg, t.txt, 0.3))
    s.rect(171, 71, 20, 3, 1, pink)
    s.rect(220, 55, 18, 18, 9, pink)
    s.cursor(100, 98)


def _layout(s, _data):
    """The same arrangement, a size larger."""
    t = s.t
    for x, k in ((14, 0.8), (142, 1.1)):
        s.rect(x, 28, 108, 68, 8, th.mix(t.bg, "#3a6ea5", 0.4))
        for right, y, w, h in ((False, 8, 18, 12), (False, 24, 18, 14), (True, 8, 18, 20), (True, 32, 18, 14)):
            s.rect(x + 108 - 5 - w * k if right else x + 5, 28 + y * k, w * k, h * k, 3, t.txt3)
        s.rect(x + 54 - 25 * k, 90 - 9 * k, 50 * k, 9 * k, 3, t.txt3)
    s.icon("chevron_right", 132, 62, 11, t.txt2)


def _edit(s, data):
    """A widget with its Edit widget panel."""
    t = s.t
    x, y = s.panel(360, 206, dx=-172)
    s.text(x + 16, y + 23, "Apps", 13, semi=True)
    s.icons(x, y + 44, 360, previews.sample_apps(data), 5)
    px, py, w = x + 376, y - 10, 330
    s.card(px, py, w, 226, 14)
    s.text(px + 20, py + 28, "Edit widget", 15, semi=True)
    s.text(px + 20, py + 56, "Name", 11, t.txt2)
    s.rect(px + 20, py + 67, w - 40, 34, 9, t.border)
    s.rect(px + 21, py + 68, w - 42, 32, 8, t.btn)
    s.text(px + 32, py + 84, "Apps", 12.5)
    s.text(px + 20, py + 121, "Type", 11, t.txt2)
    s.cursor(s.segments(px + 20, py + 132, w - 40, ("Dock", "Icons", "Tiles", "Tabs"), 1) + 20, py + 157)
    s.text(px + 20, py + 197, "Width", 12.5)
    s.rect(px + w - 122, py + 181, 102, 32, 9, t.btn)
    s.icon("remove", px + w - 104, py + 197, 10)
    s.text(px + w - 71, py + 197, "2", 13, semi=True, anchor="mm")
    s.icon("add", px + w - 38, py + 197, 10)


def _sizes(s, data):
    """One dock in the three sizes."""
    apps = previews.sample_apps(data)[:5]
    y = 18
    for name, k in (("Small", 0.85), ("Normal", 1.05), ("Large", 1.3)):
        w, h = (5 * 58 + 24) * k, 58 * k
        x = (s.w - w) / 2
        s.glass(x, y, w, h, 16 * k)
        for i, app in enumerate(apps):
            s.app(app, x + (12 + 58 * (i + 0.5)) * k, y + h / 2, 40 * k)
        s.text(x - 18, y + h / 2, name, 13.5, "#ffffff" if not s.light or s.back else s.t.txt, semi=True, anchor="rm")
        y += h + 18


_SCENES = {"new_players": _new_players, "looks": _looks, "feedback": _feedback, "send": _send, "write": _write,
           "used": _used, "strip": _strip, "open_app": _open_app, "open": _open, "clear": _clear, "colours": _colours, "see": _see, "pick": _pick, "dock_side": _dock_side, "move": _move, "city": _city, "desktop": _desktop, "switches": _switches,
           "neat": _neat, "back": _back, "todo": _todo, "adding": _adding, "find": _find, "place": _place, "bar": _bar, "notch": _notch_scene, "cards": _cards, "nav": _nav, "picker": _picker, "menu": _menu, "types": _types,
           "kinds": _kinds, "piles_pair": _piles_pair, "pile": _pile, "award": _award, "week": _week, "steam_pair": _steam_pair, "size": _size,
           "width": _width, "players": _players, "layout": _layout, "edit": _edit, "sizes": _sizes}


def paint(what: str, data: dict, t, w: int, h: int, zoom: float = 1.0, back=None) -> Image.Image:
    """A picture at previews.K times w x h."""
    k = previews.K
    stage = Scene(w / zoom, h / zoom, t, back)
    if "/" in what:
        previews._PAINTERS[tuple(what.split("/"))][0](stage, data)
    else:
        if back is None:
            stage.im.paste(th.mix(t.btn, "#3a6ea5", 0.10 if stage.light else 0.16), (0, 0, *stage.im.size))
        name, _, detail = what.partition(":")
        _SCENES[name](stage, data, *([detail] if detail else []))
    return stage.im.convert("RGB").resize((w * k, h * k), Image.Resampling.LANCZOS)


# ── The window ─────────────────────────────────────────────

class Tour:
    def __init__(self, mgr, version: str, since: str = "", notes=(), everything: bool = False):
        self.mgr, self.notes, self.version = mgr, notes, version
        self.pages, self.rest = pages_since(version, since) or pages_since(version), []
        if not everything:
            self.pages, self.rest = split(self.pages)
        self.t, self.at, self.closed = config.get_theme(mgr.data), 0, False
        self._images: dict = {}
        self.win, self.cv = open_window(mgr, W, H, self.t)
        self.k = tk.scale_of(self.win)
        for key, step in (("<Right>", 1), ("<Return>", 1), ("<Left>", -1)):
            self.win.bind(key, lambda e, s=step: self.go(self.at + s))
        self.win.bind("<Escape>", lambda e: self.close())
        self.cv.bind("<ButtonPress-1>", self._grab, add="+")
        self.cv.bind("<B1-Motion>", self._drag, add="+")
        self.show()
        self.win.focus_force()

    # ── Pictures, ready for the screen ─────────────────────

    def _wallpaper(self):
        """The user's own wallpaper, softly out of focus."""
        rects = glass.monitors()
        if not rects:
            return None
        x, y = motion._position(self.win)
        rect = next((r for r in rects if r[0] <= x + 40 < r[2] and r[1] <= y + 40 < r[3]), rects[0])
        w = W * previews.K
        h = round(w * (rect[3] - rect[1]) / (rect[2] - rect[0]))
        image = glass.wallpaper(rect, (w, h), self.t)
        top = max(0, (h - PIC_H * previews.K) // 2)
        return image.crop((0, top, w, top + PIC_H * previews.K)).filter(ImageFilter.GaussianBlur(3))

    def _photo(self, key, make, w, h, radius=0, top_only=False):
        if key not in self._images:
            size = tk.px(w * self.k), tk.px(h * self.k)
            try:
                image = make().convert("RGB").resize(size, Image.Resampling.LANCZOS)
            except Exception as exc:                # a picture must never stop the tour
                print(f"[tour] {key}: {exc}")
                image = Image.new("RGB", size, self.t.btn_h)
            mask = Image.new("L", (size[0] * 3, size[1] * 3))
            below = radius * self.k * 3 if top_only else 0
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, mask.height - 1 + below),
                                                   radius=radius * self.k * 3, fill=255)
            image.putalpha(mask.reduce(3))
            self._images[key] = ImageTk.PhotoImage(image, master=self.cv)
        return self._images[key]

    def _big(self, version, page):
        if page.picture == "cover":
            return self._photo(("cover", version), lambda: Image.open(cover_path(version)), W - 2, COVER_H,
                               R_WIN - 1, True)
        return self._photo((page.picture, "big"), lambda: paint(page.picture, self.mgr.data, self.t, W - 2, PIC_H,
                                                                page.zoom, self._wallpaper()),
                           W - 2, PIC_H, R_WIN - 1, True)

    def _step(self, picture):
        return self._photo(picture, lambda: paint(picture, self.mgr.data, self.t, STEP_W - 2, STEP_PIC),
                           STEP_W - 2, STEP_PIC, 12, True)

    # ── Pages ──────────────────────────────────────────────

    def go(self, index: int) -> None:
        if index >= len(self.pages):
            self.close()
        elif index >= 0 and index != self.at:
            self.at = index
            self.show()

    def show(self) -> None:
        t, cv = self.t, self.cv
        version, page = self.pages[self.at]
        big, steps = self._big(version, page), [self._step(p) for p, _c in page.steps]
        for child in cv.winfo_children():
            child.destroy()
        cv.delete("all")
        rounded_rect(cv, 0, 0, W, H, R_WIN, fill=t.bg, outline=t.border, hard=True)
        cv.create_image(1, 1, image=big, anchor="nw")
        y = COVER_H if page.picture == "cover" else PIC_H
        cv.create_text(SIDE, y + 32, text=page.title, anchor="w", font=TYPE["display"], fill=t.txt)
        cv.create_text(SIDE, y + 61, text=page.text, anchor="w", font=TYPE["body"], fill=t.txt2)
        for i, ((_picture, caption), photo) in enumerate(zip(page.steps, steps)):
            x, top = SIDE + i * (STEP_W + 16), y + 86
            rounded_rect(cv, x, top, x + STEP_W, top + STEP_H, 13, fill=t.btn, outline=t.border)
            cv.create_image(x + 1, top + 1, image=photo, anchor="nw")
            cy = top + STEP_PIC + (STEP_H - STEP_PIC) // 2
            rounded_rect(cv, x + 14, cy - 11, x + 36, cy + 11, 11, fill=t.accent)
            cv.create_text(x + 25, cy, text=str(i + 1), font=TYPE["strong"], fill=th.on_color(t.accent))
            cv.create_text(x + 46, cy, text=caption, anchor="w", font=TYPE["strong"], fill=t.txt, width=STEP_W - 56)
        self._footer(page)
        if page.picture == "cover":                 # nothing on top of the picture itself
            close_button(cv, W - SIDE - 32, COVER_H + 16, t, self.close)
        else:
            self._close_mark()
        if self.at + 1 < len(self.pages):
            self.win.after(60, self._prepare, self.at + 1)      # so the next page is there at once

    def _prepare(self, index: int) -> None:
        if not self.closed:
            version, page = self.pages[index]
            self._big(version, page)
            for picture, _caption in page.steps:
                self._step(picture)

    def _footer(self, page) -> None:
        t, cv, y = self.t, self.cv, H - 34 if page.picture != "cover" else H - 32
        last = self.at == len(self.pages) - 1
        x = W - SIDE
        buttons = [("Done" if last else "Next", lambda: self.go(self.at + 1), True)]
        if last and self.rest:
            buttons.append((f"See {len(self.rest)} more", self._see_rest, False))
        if page.action:
            buttons.append((page.action[0], lambda: self._open(page.action[1]), False))
        for text, command, accent in buttons:
            button = RoundedButton(cv, text, command, t, accent=accent, height=36, padx=20)
            cv.create_window(x, y, window=button, anchor="e")
            x -= int(button.cget("width")) + 8
        n = len(self.pages)
        for i in range(n):
            cx, tag = SIDE + 5 + i * 18, f"dot{i}"
            if i == self.at:
                rounded_rect(cv, cx - 5, y - 4, cx + 9, y + 4, 4, fill=t.accent)
            else:
                shift = 4 if i > self.at else 0
                cv.addtag_withtag(tag, rounded_rect(cv, cx - 4 + shift, y - 4, cx + 4 + shift, y + 4, 4,
                                                    fill=th.mix(t.bg, t.txt, 0.25)))
                cv.tag_bind(tag, "<ButtonRelease-1>", lambda e, i=i: self.go(i))
        if self.notes:
            link = cv.create_text(SIDE + n * 18 + 18, y, text="All changes", anchor="w", font=TYPE["body"], fill=t.txt2)
            cv.tag_bind(link, "<ButtonRelease-1>", lambda e: self._all_changes())
            cv.tag_bind(link, "<Enter>", lambda e: (cv.itemconfigure(link, fill=t.txt), cv.config(cursor="hand2")))
            cv.tag_bind(link, "<Leave>", lambda e: (cv.itemconfigure(link, fill=t.txt2), cv.config(cursor="")))

    def _close_mark(self) -> None:
        """The cross, on a dark dot so it shows on any picture."""
        cv, x, y = self.cv, W - 28, 28
        cv.create_oval(x - 15, y - 15, x + 15, y + 15, fill="#1c1d22", outline="#55575e", tags=("x", "x-dot"))
        cv.create_text(x, y, text=ICON["close"], font=(th.ICON_FONT, -10), fill="#ffffff", tags="x")
        cv.tag_bind("x", "<ButtonRelease-1>", lambda e: self.close())
        cv.tag_bind("x", "<Enter>", lambda e: (cv.itemconfigure("x-dot", fill="#c42b1c"), cv.config(cursor="hand2")))
        cv.tag_bind("x", "<Leave>", lambda e: (cv.itemconfigure("x-dot", fill="#1c1d22"), cv.config(cursor="")))

    # ── Leaving ────────────────────────────────────────────

    def _open(self, what: str) -> None:
        self.close()
        if what == "settings":
            self.mgr.open_settings()
        elif what == "ready":
            self.mgr.open_ready_made()
        else:
            self.mgr.show_add_picker(*what.split("/"))

    def _see_rest(self) -> None:
        self.pages, self.rest = self.pages + self.rest, []
        self.go(self.at + 1)

    def _all_changes(self) -> None:
        from desktop_widgets.ui.changelog_screen import ChangelogScreen
        self.close()
        ChangelogScreen(self.mgr, self.version, self.notes)

    def _grab(self, e) -> None:
        x, y = motion._position(self.win)
        self._from = (e.x_root - x, e.y_root - y) if e.y < PIC_H and e.x < W - 60 else None

    def _drag(self, e) -> None:
        if getattr(self, "_from", None):
            self.win.geometry(f"+{e.x_root - self._from[0]}+{e.y_root - self._from[1]}")

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            motion.vanish(self.win)
