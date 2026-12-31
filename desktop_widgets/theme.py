"""
theme.py — Single source of truth for all colors, fonts, and layout sizes.
Everything else imports from here. Change a value here, it changes everywhere.

The look follows Windows 11 (Fluent): neutral layered surfaces, hairline
borders, one accent colour, Segoe UI Variable type and Segoe Fluent Icons.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict

CHROMA = "#010203"

MARGIN      = 12      # between widgets, and to the screen edges
HDR_H       = 40      # a widget's title line
RSZ         = 10      # how close to an edge resizing starts
PAD         = 14      # inside a widget
ICON_SZ     = 48

# Every widget is one or more columns wide, so their edges always line up:
# 174, 360, 546, 732... pixels, with MARGIN between two neighbours.
UNIT        = 174
MAX_UNITS   = 6


def units_w(units: int) -> int:
    """Width in pixels of a widget that is `units` columns wide."""
    return units * (UNIT + MARGIN) - MARGIN


def units_for(width: float) -> int:
    """The number of columns closest to a width in pixels."""
    return max(1, min(MAX_UNITS, round((width + MARGIN) / (UNIT + MARGIN))))


def apply_sizes(data: dict) -> None:
    """Apply the saved icon size."""
    global ICON_SZ
    ICON_SZ = max(36, min(64, int(data.get("icon_size", 48))))


# ── Type ramp (Windows 11) ─────────────────────────────────
# Families are resolved against what is installed in init_fonts(): Segoe UI
# Variable on Windows 11, plain Segoe UI on Windows 10.
FONT = "Segoe UI"
FONT_SEMI = "Segoe UI Semibold"
FONT_DISPLAY = "Segoe UI Semibold"
ICON_FONT = "Segoe MDL2 Assets"

TYPE = {
    "display": (FONT_DISPLAY, 20),   # screen titles
    "title":   (FONT_SEMI, 13),      # card titles inside screens
    "subtitle": (FONT_SEMI, 11),     # group headings in settings
    "header":  (FONT_SEMI, 10),      # widget header title
    "body":    (FONT, 10),
    "strong":  (FONT_SEMI, 10),
    "label":   (FONT, 9),            # small button text
    "caption": (FONT, 9),
    "tiny":    (FONT, -11),          # names under icons
}

# PIL font files for images rendered off-screen (stats, media, focus hero).
PIL_FONT = "segoeui.ttf"
PIL_SEMI = "seguisb.ttf"
PIL_ICONS = "segmdl2.ttf"

R_WIN   = 16     # screens, dialogs, menus
R_PANEL = 12     # cards inside a widget or screen
R_TILE  = 6      # app / file tiles
R_CTRL  = 8      # buttons, inputs
INSET   = 10     # gap between widget edge and its inset panel
ACTION_R = 14    # header button half-size

# Segoe Fluent Icons / MDL2 code points (same in both fonts).
ICON = {
    "add": "\uE710", "settings": "\uE713", "close": "\uE8BB", "search": "\uE721",
    "chevron_down": "\uE70D", "chevron_up": "\uE70E", "chevron_right": "\uE76C",
    "chevron_left": "\uE76B", "check": "\uE73E", "play": "\uE768", "pause": "\uE769",
    "prev": "\uE892", "next": "\uE893", "edit": "\uE70F", "delete": "\uE74D",
    "folder": "\uE8B7", "document": "\uE8A5", "note": "\uE70B", "stats": "\uE9D9",
    "music": "\uEC4F", "open": "\uE8A7", "power": "\uE7E8", "clear": "\uE894",
    "desktop": "\uE7F4", "picture": "\uE8B9", "remove": "\uE738", "rename": "\uE8AC",
    "palette": "\uE790", "apps": "\uE71D", "info": "\uE946", "sync": "\uE895",
    "heart": "\uEB51", "emoji": "\uE76E", "game": "\uE7FC", "link": "\uE71B",
    "focus": "\uE740", "grip": "\uE784", "copy": "\uE8C8", "stack": "\uE8F1", "sparkle": "\uE945", "more": "\uE712",
    "up": "\uE74A", "down": "\uE74B", "pin": "\uE718", "calendar": "\uE787", "checklist": "\uE9D5", "split": "\uE8E3",
    "phone": "\uE717", "volume": "\uE767",
    "timer": "\uE916", "camera": "\uE722", "record": "\uE7C8", "lock": "\uE72E", "stop": "\uE71A", "grid": "\uF0E2",
}


def icon_font(size: int) -> tuple:
    return (ICON_FONT, size)


_fonts_ready = False


def init_fonts(root) -> None:
    """Pick the best installed families once a Tk root exists."""
    global FONT, FONT_SEMI, FONT_DISPLAY, ICON_FONT, PIL_ICONS, _fonts_ready
    if _fonts_ready:
        return
    try:
        import tkinter.font as tkfont
        families = set(tkfont.families(root))
    except Exception:
        return
    def pick(*names):
        return next((n for n in names if n in families), names[-1])
    FONT = pick("Segoe UI Variable Text", "Segoe UI")
    FONT_SEMI = pick("Segoe UI Variable Text Semibold", "Segoe UI Semibold")
    FONT_DISPLAY = pick("Segoe UI Variable Display Semib", "Segoe UI Variable Display Semibold",
                        "Segoe UI Semibold")
    ICON_FONT = pick("Segoe Fluent Icons", "Segoe MDL2 Assets")
    import os
    fonts = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    if os.path.exists(os.path.join(fonts, "SegoeIcons.ttf")):
        PIL_ICONS = "SegoeIcons.ttf"
    TYPE.update({
        "display": (FONT_DISPLAY, 20), "title": (FONT_SEMI, 13), "subtitle": (FONT_SEMI, 11),
        "header": (FONT_SEMI, 10), "body": (FONT, 10), "strong": (FONT_SEMI, 10),
        "label": (FONT, 9), "caption": (FONT, 9), "tiny": (FONT, -11),
    })
    _fonts_ready = True


def on_color(color: str) -> str:
    """Readable text colour on a filled accent surface."""
    c = color.lstrip("#")
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    return "#000000" if (r*299 + g*587 + b*114) / 1000 > 150 else "#ffffff"


def mix(a: str, b: str, amount: float) -> str:
    """Blend two hex colours; amount 0 → a, 1 → b."""
    a, b = a.lstrip("#"), b.lstrip("#")
    out = []
    for i in (0, 2, 4):
        x, y = int(a[i:i+2], 16), int(b[i:i+2], 16)
        out.append(round(x + (y - x) * amount))
    return "#%02x%02x%02x" % tuple(out)


def is_light(t) -> bool:
    c = t.bg.lstrip("#")
    return (int(c[0:2], 16)*299 + int(c[2:4], 16)*587 + int(c[4:6], 16)*114) / 1000 > 128


@dataclass
class Theme:
    # bg is the window or widget, btn the cards and controls on it.
    bg:       str = "#1c1d22"
    hdr:      str = "#1c1d22"
    border:   str = "#393b43"
    hov:      str = "#282a30"
    btn:      str = "#292b32"
    btn_h:    str = "#33363e"
    txt:      str = "#ffffff"
    txt2:     str = "#b2b4bc"
    txt3:     str = "#d8dae0"
    accent:   str = "#4cc2ff"
    ok:       str = "#6ccb5f"
    warn:     str = "#fce100"
    danger:   str = "#ff99a4"
    up_col:   str = "#4cc2ff"
    dn_col:   str = "#6ccb5f"
    clear:    bool = False          # widgets of see-through glass; windows stay solid

    def copy(self) -> "Theme":
        return Theme(**asdict(self))

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Theme":
        t = cls()
        for k, v in d.items():
            if hasattr(t, k):
                setattr(t, k, v)
        return t


PRESETS: dict[str, Theme] = {
    "Dark":  Theme(),
    "Light": Theme(bg="#f5f6f9", hdr="#f5f6f9", border="#d9dbe1", hov="#eaebef", btn="#ffffff", btn_h="#f0f1f5",
                   txt="#1a1b1f", txt2="#585b64", txt3="#35373e", accent="#0067c0", ok="#0f7b0f",
                   warn="#9d5d00", danger="#c42b1c", up_col="#0067c0", dn_col="#0f7b0f"),
    # White text on most wallpapers, dark text on bright ones (ui/glass.py picks)
    "Clear": Theme(bg="#1b1c21", hdr="#1b1c21", txt2="#dcdee5", txt3="#eceef3", clear=True),
    "Clear light": Theme(bg="#f6f7fa", hdr="#f6f7fa", border="#d9dbe1", hov="#eaebef", btn="#ffffff", btn_h="#f0f1f5",
                         txt="#101114", txt2="#2e3037", txt3="#22242a", accent="#0058a6", ok="#0b660b",
                         warn="#7d4a00", danger="#a8210f", up_col="#0058a6", dn_col="#0b660b", clear=True),
}

# What earlier versions called their light themes; all others were dark.
OLD_LIGHT = {"Light", "Mist", "Sand", "Winter", "Porcelain", "Silver", "Ice", "Parchment"}
MODES = ("auto", "light", "dark", "clear")
_windows = [0.0, False]     # when we last asked Windows, and whether apps are light


def windows_is_light() -> bool:
    """The app mode chosen in Windows' own settings."""
    import time
    if time.monotonic() - _windows[0] > 2 or not _windows[0]:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
                _windows[1] = bool(winreg.QueryValueEx(key, "AppsUseLightTheme")[0])
        except OSError:
            _windows[1] = False
        _windows[0] = time.monotonic()
    return _windows[1]


def for_mode(mode: str) -> Theme:
    if mode == "clear":
        from desktop_widgets.ui import glass
        return PRESETS["Clear light" if glass.is_bright() else "Clear"]
    light = windows_is_light() if mode == "auto" else mode == "light"
    return PRESETS["Light" if light else "Dark"]


def ui_font(data: dict) -> str:
    """The user's chosen font for note text; Segoe UI means the system font."""
    name = data.get("ui_font") or "Segoe UI"
    return FONT if name == "Segoe UI" else name
