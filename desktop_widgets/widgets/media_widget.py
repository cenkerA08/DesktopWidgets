"""
media_widget.py — Now Playing widget.
PIL-rendered layout: album art, title, progress bar and controls on a soft wash
of the cover's own colours.
Uses Windows WinRT GlobalSystemMediaTransportControls API (pip install winsdk).
"""
from __future__ import annotations
import threading, time, io, os
from typing import TYPE_CHECKING

import tkinter as tk
from desktop_widgets.theme import HDR_H
from desktop_widgets.widgets.base_widget import BaseWidget
from desktop_widgets.ui import motion
from desktop_widgets.ui.tiles import _mix
import desktop_widgets.config as config

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

try:
    from PIL import Image, ImageChops, ImageTk, ImageDraw, ImageFilter, ImageFont
    PIL_OK = True
except ImportError:
    PIL_OK = False

WINSDK_OK = False
_winsdk_err = ""
try:
    import asyncio
    import winsdk.windows.media.control as wmc
    import winsdk.windows.storage.streams as wss
    WINSDK_OK = True
except Exception as e:
    _winsdk_err = str(e)

# ── Layout constants ───────────────────────────────────────
W_FIXED  = 360     # fixed widget width
SCALE    = 3       # PIL render scale for antialiasing

# Computed fixed height — must match _render_media layout exactly
_BODY_H  = 266
FIXED_H  = HDR_H + _BODY_H


class _Track:
    title:    str   = ""
    artist:   str   = ""
    album:    str   = ""
    position: float = 0.0   # 0.0–1.0 fraction at last poll
    duration: float = 0.0   # total seconds (0 = unknown)
    pos_secs: float = 0.0   # absolute seconds at last poll
    pos_time: float = 0.0   # time.time() at which pos_secs was true (from the app's own stamp)
    playing:  bool  = False
    art_img:  object = None
    source:   str   = ""


def _hex(c: str) -> tuple:
    c = c.lstrip("#")
    return (int(c[0:2],16), int(c[2:4],16), int(c[4:6],16))

def _hex_rgba(c: str, a: int = 255) -> tuple:
    c = c.lstrip("#")
    return (int(c[0:2],16), int(c[2:4],16), int(c[4:6],16), a)


# ── CJK-aware font loading ─────────────────────────────────
#
# PIL resolves bare font filenames against C:\Windows\Fonts on Windows.
# However, .ttc (font collection) files contain multiple faces and PIL
# defaults to index 0, which may not carry CJK glyphs.
#
# This implementation:
#   1. Builds an explicit list of (filename, ttc_index) candidates.
#   2. Resolves each against %WINDIR%\Fonts with the full path.
#   3. Validates CJK coverage by measuring a test glyph.
#   4. Caches results to avoid repeated disk access.
#
# All fonts listed ship with Windows 10/11 by default.

_WINFONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")

# (filename, ttc_index) — ordered by preference
_CJK_CANDIDATES: list[tuple[str, int]] = [
    ("meiryo.ttc",   0),   # Meiryo — Japanese, Win Vista+
    ("meiryo.ttc",   1),   # Meiryo UI
    ("msyh.ttc",     0),   # Microsoft YaHei — Simplified Chinese, Win 7+
    ("msyh.ttc",     1),   # Microsoft YaHei UI
    ("malgun.ttf",   0),   # Malgun Gothic — Korean, Win 7+
    ("yugothb.ttc",  0),   # Yu Gothic Bold — Japanese, Win 10+
    ("yugothm.ttc",  0),   # Yu Gothic Medium
    ("yugothr.ttc",  0),   # Yu Gothic Regular
    ("simsun.ttc",   0),   # SimSun — Simplified Chinese
    ("gulim.ttc",    0),   # Gulim — Korean
    ("msgothic.ttc", 0),   # MS Gothic — Japanese
    ("msgothic.ttc", 2),   # MS UI Gothic
]

# Test string that exercises JP / CN / KR simultaneously
_CJK_TEST = "あ字한"

# Cache: key → ImageFont or None
_font_cache: dict[tuple, object] = {}


def _load_cjk_candidate(filename: str, size: int, index: int):
    """
    Attempt to load a font by filename (tried both as full Windows path and
    bare name) and verify it actually renders CJK glyphs.
    Returns an ImageFont on success, None on failure.
    """
    for base in (os.path.join(_WINFONTS, filename), filename):
        try:
            f = ImageFont.truetype(base, size, index=index)
            bbox = f.getbbox(_CJK_TEST)
            # A real CJK glyph should be at least ~40% of the font size wide
            if bbox and (bbox[2] - bbox[0]) > size * 0.4:
                return f
        except Exception:
            continue
    return None


def _find_cjk_font(size: int):
    """Return the first available CJK-capable font at the given pixel size."""
    key = ("__cjk__", size)
    if key in _font_cache:
        return _font_cache[key]
    for filename, index in _CJK_CANDIDATES:
        f = _load_cjk_candidate(filename, size, index)
        if f is not None:
            _font_cache[key] = f
            return f
    _font_cache[key] = None
    return None


def _needs_cjk(text: str) -> bool:
    """Return True if the string contains CJK / Hangul / Kana codepoints."""
    for ch in text:
        cp = ord(ch)
        if (0x3000 <= cp <= 0x9FFF    # CJK unified, kana, bopomofo
                or 0xAC00 <= cp <= 0xD7AF    # Hangul syllables
                or 0xF900 <= cp <= 0xFAFF    # CJK compatibility
                or 0x20000 <= cp <= 0x2FA1F):  # CJK extensions B–F
            return True
    return False


def _try_font(name: str, size: int):
    """
    Load a PIL font by filename at the given size, using the Windows font dir.
    Falls back to PIL's default bitmap font if the file cannot be opened.
    Results are cached.
    """
    key = (name, size)
    if key in _font_cache:
        cached = _font_cache[key]
        return cached if cached is not None else ImageFont.load_default()

    for base in (os.path.join(_WINFONTS, name), name):
        try:
            f = ImageFont.truetype(base, size)
            _font_cache[key] = f
            return f
        except Exception:
            continue

    _font_cache[key] = None
    return ImageFont.load_default()


def _best_font(text: str, preferred_name: str, size: int):
    """
    Return the best available font for rendering `text`.
    Switches to a CJK-capable font automatically when the text contains
    Japanese, Chinese, or Korean characters.
    """
    if _needs_cjk(text):
        cjk = _find_cjk_font(size)
        if cjk is not None:
            return cjk
    return _try_font(preferred_name, size)


def _layout(w):
    """Body coordinates shared by rendering, seeking and playback hit targets."""
    return {"progress": (24, 176, w-24, 180), "controls_y": 226,
            "controls": {"prev": (w//2-66, 19),
                         "play_pause": (w//2, 23), "next": (w//2+66, 19)}}


def _time_label(seconds):
    seconds = max(0, int(seconds))
    minutes, seconds = divmod(seconds, 60)
    return f"{minutes}:{seconds:02d}"


def _rgb_luminance(rgb):
    def channel(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126*channel(rgb[0]) + 0.7152*channel(rgb[1]) + 0.0722*channel(rgb[2])


def _contrast(a, b):
    """WCAG contrast ratio of two RGB colours."""
    a, b = sorted((_rgb_luminance(a), _rgb_luminance(b)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def _icon_on(color):
    """Black or white, whichever reads better on this colour."""
    rgb = _hex(color)
    return '#000000' if _contrast(rgb, (0, 0, 0)) > _contrast(rgb, (255, 255, 255)) * 1.6 else '#ffffff'


# The last few covers' colours. The cover itself is kept beside each result, so
# its id() cannot be reused by another image while the entry lives.
_song_colours: dict = {}


def _remember(kind, art, extra, make):
    key = (kind, id(art), extra)
    if key not in _song_colours:
        while len(_song_colours) > 7:
            _song_colours.pop(next(iter(_song_colours)))
        _song_colours[key] = (art, make())
    return _song_colours[key][1]


def _song_accent(art, t) -> str:
    """The cover's main colour, light or dark enough to stand out on the widget.
    Covers without a real colour (black and white, grey) keep the theme's accent."""
    from desktop_widgets.theme import is_light
    if art is None:
        return t.accent
    light = is_light(t)

    def pick():
        import colorsys
        small = art.convert('RGB').resize((32, 32), Image.Resampling.BOX)
        votes: dict = {}                       # hue bucket -> [weight, r, g, b]
        for y in range(32):
            for x in range(32):
                r, g, b = small.getpixel((x, y))
                chroma = (max(r, g, b) - min(r, g, b)) / 255
                if chroma < 0.12:
                    continue
                hue = colorsys.rgb_to_hsv(r/255, g/255, b/255)[0]
                vote = votes.setdefault(int(hue*12 + 0.5) % 12, [0.0, 0.0, 0.0, 0.0])
                weight = chroma ** 2
                for i, v in enumerate((1, r, g, b)):
                    vote[i] += weight * v
        if not votes or sum(v[0] for v in votes.values()) < 4:
            return t.accent
        weight, *total = max(votes.values(), key=lambda v: v[0])
        h, l, sat = colorsys.rgb_to_hls(*(v / weight / 255 for v in total))
        sat = max(0.5, min(0.8, sat))
        l = 0.42 if light else 0.68
        bg = _hex(t.bg)
        while True:                            # step away from the card until it reads well
            rgb = tuple(round(v*255) for v in colorsys.hls_to_rgb(h, l, sat))
            if _contrast(rgb, bg) >= 4 or not 0.2 < l < 0.85:
                return '#%02x%02x%02x' % rgb
            l += -0.03 if light else 0.03
    return _remember('accent', art, (t.bg, t.accent), pick)


def _wash(art, size, t):
    """The cover, blurred into soft light and toned to the theme so text on it
    stays easy to read: it starts clear under the header and deepens downward."""
    from PIL import ImageEnhance, ImageOps
    from desktop_widgets.theme import is_light

    def make():
        w, h = size
        small = ImageOps.fit(art.convert('RGB'), (64, 48), method=Image.Resampling.BILINEAR)
        small = ImageEnhance.Color(small.filter(ImageFilter.GaussianBlur(10))).enhance(1.35)
        if is_light(t):
            small = small.point(lambda v: round(255 - (255 - v)*0.42))
        else:
            small = small.point(lambda v: round(v*0.42))
        colour = small.resize((w, h), Image.Resampling.BICUBIC)
        fade = Image.linear_gradient('L').resize((w, h), Image.Resampling.BILINEAR)
        fade = fade.point(lambda v: round(255*0.46*motion.ease_in_out(min(1.0, v/255/0.7))))
        return Image.composite(colour, Image.new('RGB', (w, h), t.bg), fade).convert('RGBA')
    return _remember('wash', art, (size, t.bg), make)


ART_X, ART_Y, ART_SIZE = 22, 14, 136       # album art inside the body
ART_RADIUS = 10
ART_PAD = 14                                 # room around it for the shadow and the bounce
VINYL_OUT = 30                               # how far the record slides out while playing
VINYL_D = ART_SIZE - 6                       # record diameter


def _vinyl_sprite(tr, active, S=3):
    """(record, gloss): a black vinyl with fine grooves and the album art as its
    label (record spins), plus the light reflections that stay put on top."""
    from PIL import ImageOps
    import math
    D = VINYL_D * S
    c = D / 2
    disc = Image.new("RGBA", (D, D))
    d = ImageDraw.Draw(disc)
    d.ellipse((0, 0, D - 1, D - 1), fill=(18, 18, 22, 255))
    for i in range(18):                                   # grooves
        r = c * (0.42 + 0.56 * i / 17)
        shade = 30 + (i % 3) * 6
        d.ellipse((c - r, c - r, c + r, c + r), outline=(shade, shade, shade + 4, 255), width=max(1, S // 2))
    d.ellipse((S, S, D - 1 - S, D - 1 - S), outline=(52, 52, 58, 255), width=S)   # rim
    import random
    rnd = random.Random(7)                                # a few brighter groove arcs: they
    for _ in range(9):                                    # make the spinning visible
        r = c * rnd.uniform(0.5, 0.94)
        start = rnd.uniform(0, 360)
        d.arc((c - r, c - r, c + r, c + r), start, start + rnd.uniform(25, 70),
              fill=(88, 88, 98, 255), width=S)
    label_r = c * 0.36
    if tr.art_img is not None and active:
        art = ImageOps.fit(tr.art_img.convert("RGBA"), (round(label_r * 2),) * 2,
                           method=Image.Resampling.LANCZOS)
    else:
        art = Image.new("RGBA", (round(label_r * 2),) * 2, (210, 70, 90, 255))
    mask = Image.new("L", art.size)
    ImageDraw.Draw(mask).ellipse((0, 0, art.width - 1, art.height - 1), fill=255)
    art.putalpha(mask)
    disc.alpha_composite(art, (round(c - label_r), round(c - label_r)))
    d.ellipse((c - label_r * 0.98, c - label_r * 0.98, c + label_r * 0.98, c + label_r * 0.98),
              outline=(0, 0, 0, 90), width=S)
    d.ellipse((c - 2.2 * S, c - 2.2 * S, c + 2.2 * S, c + 2.2 * S), fill=(12, 12, 14, 255))  # spindle hole
    # Gloss: two soft light wedges, like a lamp reflected in the record
    gloss = Image.new("L", (D, D))
    g = ImageDraw.Draw(gloss)
    for start in (-60, 120):
        g.pieslice((0, 0, D - 1, D - 1), start, start + 34, fill=40)
    gloss = gloss.filter(ImageFilter.GaussianBlur(4 * S))
    ring = Image.new("L", (D, D))
    ImageDraw.Draw(ring).ellipse((0, 0, D - 1, D - 1), fill=255)
    ImageDraw.Draw(ring).ellipse((c - label_r, c - label_r, c + label_r, c + label_r), fill=0)
    gloss = ImageChops.multiply(gloss, ring)
    shine = Image.new("RGBA", (D, D), (255, 255, 255, 255))
    shine.putalpha(gloss)
    size = (VINYL_D, VINYL_D)
    return disc.resize(size, Image.Resampling.LANCZOS), shine.resize(size, Image.Resampling.LANCZOS)


STRIP = (W_FIXED//2 - 110, 194, W_FIXED//2 + 110, 258)   # body area holding the controls


def _art_sprite(tr, t, active, S):
    """The album art (or a placeholder) with rounded corners and a soft shadow,
    ART_SIZE + 2*ART_PAD square at scale S."""
    from PIL import ImageOps
    from desktop_widgets.ui.drawing import widget_icon
    from desktop_widgets.theme import mix
    size, pad = ART_SIZE*S, ART_PAD*S
    real = tr.art_img is not None and active
    if real:
        art = ImageOps.fit(tr.art_img.convert("RGBA"), (size, size), method=Image.Resampling.LANCZOS)
    else:
        art = Image.new("RGBA", (size, size), mix(t.btn, t.txt, 0.06))
        icon = widget_icon('media', t.txt2, size=40*S)
        art.alpha_composite(icon, ((size-icon.width)//2, (size-icon.height)//2))
    mask = Image.new("L", art.size)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size-1, size-1), radius=ART_RADIUS*S, fill=255)
    art.putalpha(mask)
    sprite = Image.new("RGBA", (size + 2*pad,)*2)
    if real:      # a soft shadow lifts the cover off the card
        shadow = Image.new("L", sprite.size)
        ImageDraw.Draw(shadow).rounded_rectangle((pad+2*S, pad+4*S, pad+size-2*S, pad+size+1*S),
                                                 radius=ART_RADIUS*S, fill=95)
        shadow = shadow.filter(ImageFilter.GaussianBlur(4.5*S))
        dark = Image.new("RGBA", sprite.size, (0, 0, 0, 255))
        dark.putalpha(shadow)
        sprite.alpha_composite(dark)
    sprite.alpha_composite(art, (pad, pad))
    return sprite


def _solve_perspective(dst, src):
    """Coefficients for Image.transform(PERSPECTIVE) mapping dst corners to src."""
    rows, rhs = [], []
    for (x, y), (X, Y) in zip(dst, src):
        rows.append([x, y, 1, 0, 0, 0, -X * x, -X * y]); rhs.append(X)
        rows.append([0, 0, 0, x, y, 1, -Y * x, -Y * y]); rhs.append(Y)
    n = 8
    m = [row + [v] for row, v in zip(rows, rhs)]
    for col in range(n):                       # Gaussian elimination with pivoting
        pivot = max(range(col, n), key=lambda r: abs(m[r][col]))
        m[col], m[pivot] = m[pivot], m[col]
        div = m[col][col]
        if abs(div) < 1e-9:
            return None
        m[col] = [v / div for v in m[col]]
        for r in range(n):
            if r != col and m[r][col]:
                factor = m[r][col]
                m[r] = [a - factor * b for a, b in zip(m[r], m[col])]
    return [m[r][n] for r in range(n)]


def _perspective(img, yaw, pitch, depth=3.2):
    """Turn a flat card in 3D: yaw around its vertical axis, pitch around its
    horizontal one (degrees), seen with a gentle perspective."""
    import math
    w, h = img.size
    a, b = math.radians(yaw), math.radians(pitch)
    if abs(math.cos(a)) < 0.03 or abs(math.cos(b)) < 0.03:
        return Image.new(img.mode, img.size)   # edge-on: nothing to see
    f = depth * w
    dst = []
    for x, y in ((0, 0), (w, 0), (w, h), (0, h)):
        x, y = x - w / 2, y - h / 2
        x1, z1 = x * math.cos(a), x * math.sin(a)
        y2, z2 = y * math.cos(b) - z1 * math.sin(b), y * math.sin(b) + z1 * math.cos(b)
        k = f / (f + z2)
        dst.append((x1 * k + w / 2, y2 * k + h / 2))
    coeffs = _solve_perspective(dst, [(0, 0), (w, 0), (w, h), (0, h)])
    if coeffs is None:
        return img
    # premultiplied, so the card's soft edges don't pick up dark fringes
    return img.convert('RGBa').transform(img.size, Image.Transform.PERSPECTIVE, coeffs,
                                         Image.Resampling.BILINEAR).convert('RGBA')


_light_cache: dict = {}


def _glare_image(size):
    """A soft round highlight (L), brightest in the middle."""
    key = ('glare', size)
    if key not in _light_cache:
        ramp = Image.radial_gradient('L').resize((size, size), Image.Resampling.BILINEAR)
        _light_cache[key] = ramp.point(lambda v: round(255 * max(0.0, 1 - v / 255) ** 2))
    return _light_cache[key]


def _sheen_image(height):
    """A slanted soft band of light that sweeps across a new cover (L)."""
    key = ('sheen', height)
    if key not in _light_cache:
        width = height // 3
        band = Image.new('L', (width, height * 2))
        for x in range(width):
            v = round(150 * (1 - abs(x / (width - 1) * 2 - 1)) ** 2)
            band.paste(v, (x, 0, x + 1, band.height))
        _light_cache[key] = band.rotate(-22, resample=Image.Resampling.BICUBIC, expand=True)
    return _light_cache[key]


_font_cache: dict = {}


def _icon_font(px):
    from desktop_widgets.theme import PIL_ICONS
    if px not in _font_cache:
        try:
            _font_cache[px] = ImageFont.truetype(os.path.join(_WINFONTS, PIL_ICONS), px)
        except OSError:
            _font_cache[px] = None
    return _font_cache[px]


def _render_controls(w, t, active, morph, hover, press, S=SCALE, accent=None):
    """Transport controls (prev, play/pause, next) for the STRIP area, at scale S,
    on a transparent background. accent: the song's colour (default: the theme's).

    morph 0..1 turns the play icon into pause; hover/press map a command to
    0..1 and make its button light up, grow a touch or sink when pressed."""
    from desktop_widgets.theme import ICON, mix, is_light
    x0, y0, x1, y1 = STRIP
    accent = accent or t.accent
    img = Image.new("RGBA", ((x1-x0)*S, (y1-y0)*S), _hex_rgba(t.bg, 0))
    d = ImageDraw.Draw(img)
    layout = _layout(w)
    cy = layout['controls_y'] - y0

    def symbol(cx, name, px, color, amount=1.0):
        font = _icon_font(max(4, round(px*S)))
        layer = Image.new("RGBA", img.size)
        ld = ImageDraw.Draw(layer)
        if font:
            ld.text((cx*S, cy*S), ICON[name], fill=color, font=font, anchor='mm')
        else:
            label = {'play': '>', 'pause': '||', 'prev': '|<', 'next': '>|'}[name]
            ld.text((cx*S, cy*S), label, fill=color, anchor='mm')
        if amount < 1:
            layer.putalpha(layer.getchannel('A').point(lambda a: round(a*amount)))
        img.alpha_composite(layer)

    for command, (cx, radius) in layout['controls'].items():
        cx -= x0
        primary = command == 'play_pause'
        h = hover.get(command, 0.0) if active else 0.0
        p = press.get(command, 0.0) if active else 0.0
        scale = 1 + (0.05 if primary else 0.0)*h - 0.12*p
        r = radius*scale
        if primary:
            fill = mix(accent, '#000000' if is_light(t) else '#ffffff', 0.12*h) if active \
                else mix(t.btn, t.txt, 0.08)
            d.ellipse(((cx-r)*S, (cy-r)*S, (cx+r)*S, (cy+r)*S), fill=fill)
            color = _icon_on(accent) if active else t.txt2
            for name, amount in (('play', 1-morph), ('pause', morph)):
                if amount > 0.02:      # one icon shrinks and fades as the other grows in
                    symbol(cx, name, 17*scale*(0.55 + 0.45*amount), color, amount)
        else:
            if h > 0.01 or p > 0.01:
                d.ellipse(((cx-r)*S, (cy-r)*S, (cx+r)*S, (cy+r)*S),
                          fill=_hex_rgba(t.txt, round(26*min(1.0, h + p))))
            symbol(cx, command, 14*scale, t.txt if active else t.txt2)
    return img


def _render_media(w: int, h: int, tr: "_Track", t,
                  corner_r: int, hover=None, available=True, art=True,
                  controls=True) -> "Image.Image":
    """The widget body as one antialiased image: artwork card, timeline and controls.
    The widget itself passes art=False, controls=False and animates those as overlays."""
    from desktop_widgets.ui.drawing import card_image, key_out
    from desktop_widgets.theme import PIL_FONT, PIL_SEMI, mix
    S = SCALE
    active = bool(tr.title) and available
    cover = tr.art_img if active else None
    img = Image.new("RGBA", (w*S, h*S), t.bg)
    if cover is not None:
        img.paste(_wash(cover, (w, h), t).resize(img.size, Image.Resampling.BILINEAR), (0, 0))
    d = ImageDraw.Draw(img)
    if art:
        img.alpha_composite(_art_sprite(tr, t, active, S), ((ART_X-ART_PAD)*S, (ART_Y-ART_PAD)*S))

    # Text block, centred against the cover. (room for the record while a song is on)
    tx = ART_X + ART_SIZE + (VINYL_OUT + 18 if active else 20)
    tw = w - tx - 18
    rows = []                                   # (text, size, colour, semibold, line height)
    def add(value, size, color, semibold, line, limit):
        font = _best_font(value, PIL_SEMI if semibold else PIL_FONT, size*S)
        lines = _wrap(value, font, tw*S)
        if len(lines) > limit:                  # the last line we show says there is more
            lines[limit-1:] = [' '.join(lines[limit-1:])]
        rows.extend((_truncate(l, font, tw*S), font, color, line) for l in lines)
    quiet = mix(t.txt2, t.txt3, 0.5)            # a little stronger than usual: it sits on colour
    if active:
        artist = tr.artist or tr.album or 'Unknown artist'
        add(tr.title, 17, t.txt, True, 23, 2)
        rows.append(('', None, None, 5))
        add(artist, 12, t.txt3, False, 18, 1)
        if tr.album and tr.album not in (tr.title, artist):
            add(tr.album, 11, quiet, False, 17, 1)
        if tr.source:
            add(tr.source, 11, quiet, False, 17, 1)
    else:
        add('Nothing playing' if available else 'Media unavailable', 17, t.txt, True, 23, 2)
        rows.append(('', None, None, 5))
        add('Play something in your music app.' if available else 'Media integration could not start.',
            12, t.txt2, False, 18, 3)
    y = ART_Y + (ART_SIZE - sum(row[3] for row in rows)) / 2
    for value, font, color, line in rows:
        if value:
            d.text((tx*S, round((y + line/2)*S)), value, fill=color, font=font, anchor='lm')
        y += line

    if controls:
        strip = _render_controls(w, t, active, 1.0 if tr.playing and active else 0.0,
                                 {hover: 1.0} if hover else {}, {}, S, _song_accent(cover, t))
        img.alpha_composite(strip, (STRIP[0]*S, STRIP[1]*S))
    # Lay the body inside the widget's own card, so its soft border carries on
    # around the wash and the bottom corners stay round.
    card = card_image(w, h + HDR_H, corner_r, t.bg, t.border).crop((0, HDR_H, w, h + HDR_H))
    mask = Image.new('L', img.size)
    radius = max(0, corner_r-1)*S
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle((S, -radius-S, (w-1)*S-1, (h-1)*S-1), radius=radius, fill=255)
    card.paste(img.resize((w, h), Image.Resampling.LANCZOS), (0, 0),
               mask.resize((w, h), Image.Resampling.LANCZOS))
    return key_out(card)


def _wrap(text: str, font, max_px: int) -> list[str]:
    """Simple word-wrap for PIL text."""
    words = text.split()
    lines = []
    cur   = ""
    for w in words:
        test = (cur + " " + w).strip()
        try:
            bbox = font.getbbox(test)
            wide = bbox[2] - bbox[0]
        except Exception:
            wide = len(test) * 8
        if wide <= max_px:
            cur = test
        else:
            if cur: lines.append(cur)
            cur = w
    if cur: lines.append(cur)
    return lines or [""]


def _truncate(text: str, font, max_px: int) -> str:
    for i in range(len(text), 0, -1):
        t = text[:i] + ("…" if i < len(text) else "")
        try:
            bbox = font.getbbox(t)
            if bbox[2] - bbox[0] <= max_px:
                return t
        except Exception:
            return text[:max(1, max_px//8)]
    return ""


class _MediaPoller:
    """Reads the now-playing track on a background thread.

    Plain data only (no Tk objects): a thread holding the widget could release
    the last reference to a closed window off the main thread, and Tk then
    aborts with "Tcl_AsyncDelete".
    """

    def __init__(self) -> None:
        self._track          = _Track()
        self._art_img_raw    = None
        self._lock           = threading.Lock()
        self._running        = True
        self._poll_time      = 0.0   # time.time() when last poll completed
        self._dirty          = False
        self._last_art_bytes = None   # artwork is decoded again only when it changes

    def start(self) -> None:
        threading.Thread(target=self._poll_loop, daemon=True).start()

    def _poll_loop(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        while self._running:
            try:
                track = loop.run_until_complete(self._fetch())
                with self._lock:
                    old = self._track
                    # Only trigger a full redraw if something meaningful changed
                    changed = (track.title != old.title or
                               track.artist != old.artist or
                               track.album != old.album or
                               track.source != old.source or
                               track.duration != old.duration or
                               track.playing != old.playing or
                               track.art_img is not old.art_img)
                    self._track = track
                    self._poll_time = time.time()
                    self._dirty = self._dirty or changed
            except Exception:
                pass
            time.sleep(1.0)
        loop.close()

    async def _fetch(self) -> "_Track":
        tr = _Track()
        try:
            mgr_obj = await wmc.GlobalSystemMediaTransportControlsSessionManager\
                               .request_async()
            session = mgr_obj.get_current_session()
            if not session: return tr

            pb = session.get_playback_info()
            tr.playing = (pb.playback_status ==
                wmc.GlobalSystemMediaTransportControlsSessionPlaybackStatus.PLAYING)

            raw_src = session.source_app_user_model_id or ""
            # Clean up source: "Spotify.exe" → "Spotify", "com.spotify.client!App" → "Spotify"
            src = raw_src.split("!")[-1] if "!" in raw_src else raw_src
            src = src.replace(".exe","").replace(".EXE","")
            src = src.split(".")[-1] if "." in src else src
            tr.source = src[:20] if src.lower() not in ("app","main","") else ""

            try:
                tl    = session.get_timeline_properties()
                total = tl.end_time.total_seconds()
                pos   = tl.position.total_seconds()
                tr.duration = total
                tr.pos_secs = pos
                tr.pos_time = time.time()
                # Players report their position only every few seconds; the stamp
                # says when that position was true, so the bar doesn't jump back.
                try:
                    from datetime import datetime, timezone
                    stamp = tl.last_updated_time
                    if stamp is not None:
                        if stamp.tzinfo is None:
                            stamp = stamp.replace(tzinfo=timezone.utc)
                        age = (datetime.now(timezone.utc) - stamp).total_seconds()
                        if 0 <= age < 6 * 3600:
                            tr.pos_time = time.time() - age
                except Exception:
                    pass
                tr.position = max(0.0, min(1.0, pos/total)) if total > 0 else 0.0
            except Exception:
                pass

            info = await session.try_get_media_properties_async()
            if info:
                tr.title  = info.title  or ""
                tr.artist = info.artist or ""
                tr.album  = info.album_title or ""
                try:
                    thumb = info.thumbnail
                    if thumb and PIL_OK:
                        stream = await thumb.open_read_async()
                        sz     = stream.size
                        reader = wss.DataReader(stream)
                        await reader.load_async(sz)
                        buf = bytearray(sz)
                        reader.read_bytes(buf)
                        payload = bytes(buf)
                        if payload != self._last_art_bytes:
                            self._art_img_raw = Image.open(io.BytesIO(payload)).convert("RGBA")
                            self._last_art_bytes = payload
                        tr.art_img = self._art_img_raw
                except Exception:
                    pass
        except Exception:
            pass
        return tr



def _delegate(name):
    """Widget attribute that lives on its poller."""
    return property(lambda self: getattr(self._poller, name),
                    lambda self, value: setattr(self._poller, name, value))


class MediaWidget(BaseWidget):
    MIN_W = W_FIXED
    MAX_W = W_FIXED
    MIN_H = FIXED_H
    MAX_H = FIXED_H

    _track = _delegate('_track')
    _lock = _delegate('_lock')
    _running = _delegate('_running')
    _poll_time = _delegate('_poll_time')
    _dirty = _delegate('_dirty')

    def __init__(self, mgr: "Manager") -> None:
        self._poller = _MediaPoller()
        self._ctrl_hitboxes: dict = {}
        self._prog_hitbox:  tuple = (0, 0, 0, 0)   # x1,y1,x2,y2 of progress bar
        self._pending_cmd: str | None = None
        self._body_photo    = None   # keep ImageTk alive
        self._hover_control = None
        self._tick_id = None
        # Animated pieces, each a spring: the artwork shrinks a little while paused,
        # play turns into pause, buttons light up on hover and sink when pressed.
        self._art_scale = motion.Spring(1.0, stiffness=220, damping=0.6)
        self._morph = motion.Spring(0.0, stiffness=300, damping=1.0)
        self._hover = {c: motion.Spring(0.0, stiffness=420, damping=1.0) for c in ('prev', 'play_pause', 'next')}
        self._press = {c: motion.Spring(0.0, stiffness=900, damping=0.5) for c in ('prev', 'play_pause', 'next')}
        self._fx_items: dict = {}
        self._fx_painted: dict = {}
        self._fx_active = False
        self._strip_look = None
        self._strip_layer = None
        self._fx_after = None
        self._fx_last = 0.0
        self._sprite = None
        self._sprite_key = None
        self._eq_t0 = None
        # The cover: tilts toward the pointer with a glare, flips on a new song,
        # then a sheen of light sweeps across it.
        self._tilt_x = motion.Spring(0.0, stiffness=200, damping=0.75)
        self._tilt_y = motion.Spring(0.0, stiffness=200, damping=0.75)
        self._glare = motion.Spring(0.0, stiffness=260, damping=1.0)
        self._glare_pos = (0.5, 0.3)
        self._flip = None            # {'t0': start time, 'old': previous cover sprite}
        self._sheen_t0 = None
        self._cover_mask = None
        self._body_song = None
        # While a song plays, a record slides out from behind the cover and spins.
        self._vinyl_out = motion.Spring(0.0, stiffness=120, damping=0.85)
        self._spin = 0.0
        self._vinyl = None
        self._fx_playing = False
        self._fx_fine = False

        super().__init__(mgr)

        blk = self.mgr.data.get("media", {})
        self.place(
            x=blk.get("x", 100),
            y=blk.get("y", 100),
            w=W_FIXED,
            h=FIXED_H,          # always use computed height, ignore saved h
            collapsed=blk.get("collapsed", False),
        )
        self.cv.bind("<Button-3>", self._right_click)
        self.cv.bind("<Leave>", self._on_leave, add="+")

        if WINSDK_OK:
            self._poller.start()
            self._tick()   # start smooth progress interpolation
        else:
            self.redraw()

    # ── Polling ────────────────────────────────────────────

    def _tick(self) -> None:
        """Picks up new polls and moves the timeline smoothly in between."""
        if not self._running:
            return
        with self._lock:
            dirty = self._dirty
            self._dirty = False
        if dirty:
            self.redraw()
        if not self._collapsed:
            self._draw_progress_only(self._smooth_position())
        with self._lock:
            playing = self._track.playing
        self._tick_id = self.win.after(50 if playing and motion.enabled() else 500, self._tick)

    def _estimate(self):
        """Where the song is right now, in seconds (None: unknown length)."""
        with self._lock:
            tr = self._track
        if tr.duration <= 0 or not tr.title:
            return None
        base = tr.pos_time or self._poll_time
        elapsed = max(0.0, time.time() - base) if tr.playing and base else 0.0
        return max(0.0, min(tr.duration, tr.pos_secs + elapsed))

    def _smooth_position(self) -> float:
        """0..1 for the bar: moves at playback speed and eases out small
        differences with the player instead of jumping; seeks and new songs snap."""
        now = time.perf_counter()
        dt = min(0.5, now - getattr(self, '_prog_clock', now))
        self._prog_clock = now
        with self._lock:
            tr = self._track
        estimate = self._estimate()
        song = (tr.title, tr.duration)
        shown = getattr(self, '_prog_shown', None)
        if estimate is None:
            self._prog_shown = None
            return 0.0
        if shown is None or song != getattr(self, '_prog_song', None) or abs(estimate - shown) > 2.5:
            shown = estimate
        else:
            before = shown
            if tr.playing:
                shown += dt
            shown += (estimate - shown) * min(1.0, dt * 2.0)
            if tr.playing:
                shown = max(before, shown)       # ahead of the player: slow down, never step back
        self._prog_shown, self._prog_song = shown, song
        return max(0.0, min(1.0, shown / tr.duration))

    def _draw_progress_only(self, position: float) -> None:
        """The timeline. Built once per full draw, then only moved (no flicker)."""
        from desktop_widgets.ui.drawing import rounded_rect
        from desktop_widgets.theme import TYPE, mix
        if not self._body_photo or self._collapsed:
            return
        t = self._theme()
        x1, y1, x2, y2 = _layout(self.W)['progress']
        y1 += HDR_H
        y2 += HDR_H
        with self._lock:
            tr = self._track
        known = bool(tr.title) and tr.duration > 0
        accent = self._accent(t)
        fraction = max(0, min(1, position)) if known else 0
        items = getattr(self, '_prog_items', None)
        if not items or not self.cv.type(items['track']):
            self.cv.delete('prog_tick')
            # the empty part is a step away from the wash behind it, whatever its colour
            under = '#%02x%02x%02x' % self._body_shown.getpixel((self.W//2, y1 - HDR_H))[:3]
            items = self._prog_items = {
                'track': rounded_rect(self.cv, x1, y1, x2, y2, 2, fill=mix(under, t.txt, 0.18)),
                'fill': None, 'fill_w': -1,
                'dot': rounded_rect(self.cv, 0, 0, 12, 12, 6, fill=accent),
                'left': self.cv.create_text(x1, y2+17, text='', fill=t.txt3, font=TYPE['caption'], anchor='w'),
                'right': self.cv.create_text(x2, y2+17, text='', fill=t.txt3, font=TYPE['caption'], anchor='e'),
            }
            self.cv.itemconfigure(items['dot'], state='normal' if known else 'hidden')
            for item in ('track', 'dot', 'left', 'right'):
                self.cv.addtag_withtag('prog_tick', items[item])
        fill_w = int((x2-x1)*fraction)
        if fill_w != items['fill_w']:              # a new fill image only when it grows a pixel
            if items['fill']:
                self.cv.delete(items['fill'])
            items['fill'] = None
            if fill_w >= 4:
                items['fill'] = rounded_rect(self.cv, x1, y1, x1+fill_w, y2, 2, fill=accent)
                self.cv.addtag_withtag('prog_tick', items['fill'])
                self.cv.tag_raise(items['dot'])
            items['fill_w'] = fill_w
        tx = x1 + (x2 - x1) * fraction
        self.cv.coords(items['dot'], tx-6, (y1+y2)/2-6)
        left = _time_label(fraction*tr.duration) if known else '0:00'
        right = _time_label(tr.duration) if known else '0:00'
        if self.cv.itemcget(items['left'], 'text') != left:
            self.cv.itemconfigure(items['left'], text=left)
        if self.cv.itemcget(items['right'], 'text') != right:
            self.cv.itemconfigure(items['right'], text=right)

    def _send_command(self, cmd: str) -> None:
        if not WINSDK_OK: return
        # The worker thread gets plain values only, never `self`: if it held the
        # widget, a thread finishing after the window closed would free Tk
        # objects off the main thread and crash ("Tcl_AsyncDelete").
        with self._lock:
            dur = self._track.duration
        async def _run():
            try:
                mgr_obj = await wmc.GlobalSystemMediaTransportControlsSessionManager\
                                   .request_async()
                s = mgr_obj.get_current_session()
                if not s: return
                if cmd == "play_pause": await s.try_toggle_play_pause_async()
                elif cmd == "next":     await s.try_skip_next_async()
                elif cmd == "prev":     await s.try_skip_previous_async()
                elif cmd.startswith("seek:"):
                    import winsdk.windows.foundation as wf
                    frac = float(cmd.split(":")[1])
                    if dur > 0:
                        target_s = frac * dur
                        # TimeSpan in 100-nanosecond ticks
                        ticks = int(target_s * 10_000_000)
                        ts = wf.TimeSpan()
                        ts.duration = ticks
                        await s.try_change_playback_position_async(ticks)
            except Exception: pass
        def _t():
            loop = asyncio.new_event_loop()
            loop.run_until_complete(_run()); loop.close()
        threading.Thread(target=_t, daemon=True).start()

    # ── Theme ──────────────────────────────────────────────

    def _glow(self):
        return None   # the body draws its own album-art wash

    def _home_block(self):
        return self.mgr.data.get("media")

    def _theme(self):
        return config.get_theme(self.mgr.data,
                                self.mgr.data.get("media", {}).get("theme_override"))

    def _accent(self, t) -> str:
        """The play button and timeline take the cover's colour."""
        with self._lock:
            tr = self._track
        return _song_accent(tr.art_img if tr.title and WINSDK_OK else None, t)

    # ── Draw ───────────────────────────────────────────────

    def _draw(self) -> None:
        t = self._theme()
        self._ctrl_hitboxes = {}
        self._prog_hitbox = (0,0,0,0)
        with self._lock:
            tr = self._track
        playing = bool(tr.playing and tr.title)
        self.paint_header('Now playing',
                          meta='Playing' if playing else 'Paused' if tr.title else 'Ready')
        if playing and not self._collapsed and self._meta_left:
            self._paint_equalizer(t)
        elif not playing:
            self._eq_t0 = None
        if self._collapsed:
            self._pending_cmd = None
            return
        if not PIL_OK:
            self.cv.create_text(self.W//2, self.H//2, text='Media display unavailable', fill=t.txt2)
            return
        body_img = _render_media(self.W, self.H-HDR_H, tr, t,
                                 config.get_corner_radius(self.mgr.data), None, WINSDK_OK,
                                 art=False, controls=False)
        active = bool(tr.title) and WINSDK_OK
        self._fx_active = active
        sprite_key = (id(tr.art_img), active, t.bg, t.btn, t.txt, t.txt2)
        song = (tr.title, tr.artist, id(tr.art_img))
        if (motion.enabled() and self._sprite is not None and self._body_song is not None
                and song != self._body_song and tr.title):
            self._flip = {'t0': time.perf_counter(), 'old': self._sprite}
            self._sheen_t0 = None
        if sprite_key != self._sprite_key:
            self._sprite_key = sprite_key
            full = _art_sprite(tr, t, active, 2)
            if self._cover_mask is None:
                pad, size = ART_PAD*2, ART_SIZE*2
                self._cover_mask = Image.new('L', full.size)
                ImageDraw.Draw(self._cover_mask).rounded_rectangle(
                    (pad, pad, pad + size - 1, pad + size - 1), radius=ART_RADIUS*2, fill=255)
            n = ART_SIZE + 2*ART_PAD
            self._sprite = full                                # 2x, scaled down per frame
            self._vinyl = _vinyl_sprite(tr, active)
            self._sprite_1x = full.resize((n, n), Image.Resampling.LANCZOS)
        first = not self._fx_painted and self._body_photo is None
        self._morph.target = 1.0 if tr.playing and active else 0.0
        self._art_scale.target = 0.9 if active and not tr.playing else 1.0
        self._fx_playing = bool(active and tr.playing)
        self._vinyl_out.target = 1.0 if self._fx_playing else 0.0
        if first:
            self._morph.snap(self._morph.target)
            self._art_scale.snap(self._art_scale.target)
            self._vinyl_out.snap(self._vinyl_out.target)
        self._body_base = body_img.convert('RGBA')
        body_item = self.cv.create_image(0, HDR_H, anchor='nw')
        self._fx_items = {
            'art': self.cv.create_image(ART_X-ART_PAD, HDR_H+ART_Y-ART_PAD, anchor='nw'),
            'strip': self.cv.create_image(STRIP[0], HDR_H+STRIP[1], anchor='nw')}
        self._fx_painted = {}
        self._show_body(body_item, self._body_base, song)
        self._paint_fx()
        self._fx_kick()
        layout = _layout(self.W)
        if tr.title and WINSDK_OK:
            if tr.duration > 0:
                x1,y1,x2,y2 = layout['progress']
                self._prog_hitbox = (x1,y1+HDR_H,x2,y2+HDR_H)
            cy = HDR_H+layout['controls_y']
            self._ctrl_hitboxes = {cmd: (cx-radius,cy-radius,cx+radius,cy+radius)
                                  for cmd,(cx,radius) in layout['controls'].items()}
        else:
            self._pending_cmd = None
        self._prog_items = None                   # the full draw cleared the canvas
        self._draw_progress_only(self._smooth_position())

    # ── Motion ─────────────────────────────────────────────

    def _show_body(self, item, image, song) -> None:
        """On a new song the title and backdrop cross-fade while the cover flips
        (see _paint_fx); any other redraw swaps instantly."""
        previous, previous_song = getattr(self, '_body_shown', None), self._body_song
        self._body_shown, self._body_song = image, song
        self._body_photo = ImageTk.PhotoImage(image, master=self.cv)
        fade = (motion.enabled() and previous is not None and previous_song != song
                and previous.size == image.size and song[0])
        if not fade:
            self.cv.itemconfigure(item, image=self._body_photo)
            return
        old = previous.convert('RGB')
        new = image.convert('RGB')
        def show(photo, base):
            # The cover and buttons are drawn over a piece of the body: give them
            # the same moment of the fade, or they stand out as rectangles.
            self.cv.itemconfigure(item, image=photo)
            self._body_base = base
            self._fx_painted = {}
            self._paint_fx()
        def step(t, e):
            if not self.cv.type(item):           # redrawn meanwhile: that draw wins
                return
            frame = Image.blend(old, new, e)
            self._fade_photo = ImageTk.PhotoImage(frame, master=self.cv)
            show(self._fade_photo, frame.convert('RGBA'))
        def done():
            if self.cv.type(item):
                show(self._body_photo, image)
        step(0, 0)
        motion.animate(self.cv, 360, step, done, ease=motion.ease_in_out)

    def _art_frame(self, scale, yaw=0.0, pitch=0.0, glare=0.0, sheen=None, sprite=None):
        """The artwork area of the body with the cover drawn at `scale`, turned
        by yaw/pitch degrees, with an optional glare and sheen of light."""
        n = ART_SIZE + 2*ART_PAD
        x1, y1 = ART_X - ART_PAD, ART_Y - ART_PAD
        frame = self._body_base.crop((x1, y1, x1 + n + VINYL_OUT, y1 + n))
        out = max(0.0, min(1.0, self._vinyl_out.value))
        if out > 0.01 and self._vinyl is not None:
            disc, gloss = self._vinyl
            if self._spin:
                disc = disc.convert('RGBa').rotate(-self._spin, resample=Image.Resampling.BICUBIC).convert('RGBA')
            cx = ART_PAD + ART_SIZE / 2 + out * (ART_SIZE / 2 + VINYL_OUT - VINYL_D / 2)
            cy = ART_PAD + ART_SIZE / 2
            pos = (round(cx - VINYL_D / 2), round(cy - VINYL_D / 2))
            shadow = Image.new('RGBA', frame.size)
            ImageDraw.Draw(shadow).ellipse((pos[0] + 2, pos[1] + 4, pos[0] + VINYL_D + 2, pos[1] + VINYL_D + 4),
                                           fill=(0, 0, 0, 70))
            frame.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(4)))
            frame.alpha_composite(disc, pos)
            frame.alpha_composite(gloss, pos)
        scale = max(0.5, min(1.1, scale))
        plain = sprite is None and glare < 0.01 and sheen is None and abs(yaw) < 0.05 and abs(pitch) < 0.05
        sprite = sprite or self._sprite
        if plain and abs(scale - 1) < 0.002:
            frame.alpha_composite(self._sprite_1x)
            return frame
        if (glare >= 0.01 or sheen is not None) and self._cover_mask is not None:
            light = Image.new('L', sprite.size)
            if glare >= 0.01:
                size = round(sprite.width * 0.95)
                spot = _glare_image(size).point(lambda v: round(v * 0.32 * glare))
                gx, gy = self._glare_pos
                cx = ART_PAD*2 + gx * ART_SIZE*2
                cy = ART_PAD*2 + gy * ART_SIZE*2
                light.paste(spot, (round(cx - size / 2), round(cy - size / 2)))
            if sheen is not None:
                band = _sheen_image(sprite.height)
                bx = round(-band.width + (sprite.width + band.width) * sheen)
                layer = Image.new('L', sprite.size)
                layer.paste(band, (bx, (sprite.height - band.height) // 2))
                light = ImageChops.add(light, layer)
            light = ImageChops.multiply(light, self._cover_mask)
            white = Image.new('RGBA', sprite.size, (255, 255, 255, 255))
            white.putalpha(light)
            sprite = sprite.copy()
            sprite.alpha_composite(white)
        if abs(yaw) >= 0.05 or abs(pitch) >= 0.05:
            sprite = _perspective(sprite, yaw, pitch)
        size = round(n * scale)
        sprite = sprite.resize((size, size), Image.Resampling.BILINEAR)
        if size > n:                            # bouncing past full size: keep the middle
            cut = (size - n) // 2
            sprite = sprite.crop((cut, cut, cut + n, cut + n))
        off = (n - sprite.width) // 2
        frame.alpha_composite(sprite, (off, off))
        return frame

    def _cover_state(self, now):
        """(sprite or None, extra yaw, sheen progress or None) for this moment."""
        sprite, yaw, sheen = None, 0.0, None
        if self._flip:
            p = (now - self._flip['t0']) / 0.56
            if p >= 1:
                self._flip = None
                self._sheen_t0 = now
            elif p < 0.5:                         # old cover turns away...
                sprite, yaw = self._flip['old'], 90 * (p * 2) ** 2
            else:                                 # ...and the new one turns in
                yaw = -90 * (1 - motion.ease_out((p - 0.5) * 2))
        if self._sheen_t0 is not None:
            q = (now - self._sheen_t0) / 0.75
            if q >= 1:
                self._sheen_t0 = None
            else:
                sheen = motion.ease_in_out(q)
        return sprite, yaw, sheen

    def _cover_busy(self):
        return self._flip is not None or self._sheen_t0 is not None

    def _springs(self):
        return [self._art_scale, self._morph, self._tilt_x, self._tilt_y, self._glare, self._vinyl_out,
                *self._hover.values(), *self._press.values()]

    def _paint_fx(self) -> None:
        """Draw the animated overlays at the springs' current values."""
        items = self._fx_items
        if not items or not self.cv.type(items['art']):
            return
        sprite, flip_yaw, sheen = self._cover_state(time.perf_counter())
        scale = round(self._art_scale.value, 3)
        yaw = round(self._tilt_x.value * 9 + flip_yaw, 1)
        pitch = round(-self._tilt_y.value * 9, 1)
        glare = round(self._glare.value, 2)
        key = (scale, yaw, pitch, glare, self._glare_pos, id(sprite), sheen and round(sheen, 3),
               round(self._vinyl_out.value, 3), round(self._spin, 1))
        if self._fx_painted.get('art') != key:
            self._fx_painted['art'] = key
            frame = self._art_frame(scale, yaw, pitch, glare, sheen, sprite)
            self._art_photo = ImageTk.PhotoImage(frame, master=self.cv)
            self.cv.itemconfigure(items['art'], image=self._art_photo)
        hover = {c: round(sp.value, 3) for c, sp in self._hover.items()}
        press = {c: round(sp.value, 3) for c, sp in self._press.items()}
        state = (round(self._morph.value, 3), tuple(hover.values()), tuple(press.values()))
        if self._fx_painted.get('strip') != state:
            self._fx_painted['strip'] = state
            t = self._theme()
            x0, y0, x1, y1 = STRIP
            accent = self._accent(t)
            look = (state, accent, t.bg, t.txt, self._fx_active)
            if self._strip_look != look:         # while the body fades only the backdrop changes
                self._strip_look = look
                self._strip_layer = _render_controls(
                    self.W, t, self._fx_active, max(0.0, min(1.0, self._morph.value)),
                    hover, press, accent=accent).resize((x1 - x0, y1 - y0), Image.Resampling.LANCZOS)
            strip = self._body_base.crop(STRIP)
            strip.alpha_composite(self._strip_layer)
            strip = strip.convert('RGB')
            self._strip_photo = ImageTk.PhotoImage(strip, master=self.cv)
            self.cv.itemconfigure(items['strip'], image=self._strip_photo)

    def _spinning(self) -> bool:
        return (self._fx_playing and self._vinyl_out.value > 0.01 and not self._collapsed
                and motion.enabled())

    def _fx_kick(self) -> None:
        """Run the overlay animation loop while anything moves or the record spins."""
        if not self._cover_busy() and not self._spinning() and not any(
                sp.value != sp.target or sp.velocity for sp in self._springs()):
            return
        if not motion.enabled():
            self._flip = self._sheen_t0 = None
            for sp in self._springs():
                sp.snap(sp.target)
            self._paint_fx()
            return
        if self._fx_after is None:
            self._fx_last = time.perf_counter()
            self._fx_after = self.win.after(motion.FRAME_MS, self._fx_frame)

    def _fine(self, on: bool) -> None:
        if on != self._fx_fine:
            self._fx_fine = on
            motion._fine_timer(on)

    def _fx_frame(self) -> None:
        self._fx_after = None
        try:
            now = time.perf_counter()
            dt, self._fx_last = min(0.05, now - self._fx_last), now
            moving = any([sp.step(dt) for sp in self._springs()]) or self._cover_busy()
            if self._fx_playing:                   # 33 rpm, spinning up as it slides out
                self._spin = (self._spin + dt * 198 * max(0.0, self._vinyl_out.value)) % 360
            self._paint_fx()
            if self.win.winfo_exists() and (moving or self._spinning()):
                # Smooth 1 ms timing while things move; a calm 25 fps for just the record.
                self._fine(moving)
                self._fx_after = self.win.after(motion.FRAME_MS if moving else 40, self._fx_frame)
                return
        except tk.TclError:
            pass
        self._fine(False)

    def _ripple(self, cmd) -> None:
        """A ring that spreads from a pressed control."""
        if not motion.enabled() or cmd not in self._ctrl_hitboxes:
            return
        from desktop_widgets.theme import mix
        x1, y1, x2, y2 = self._ctrl_hitboxes[cmd]
        cx, cy, r0 = (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) / 2
        t = self._theme()
        accent = self._accent(t)
        # fades into the wash beside the button, not into the plain card colour
        around = '#%02x%02x%02x' % self._body_base.getpixel(
            (int(min(self.W - 3, cx + r0 + 8)), int(cy - HDR_H)))[:3]
        ring = self.cv.create_oval(cx - r0, cy - r0, cx + r0, cy + r0, outline=accent, width=3)
        def step(p, e):
            r = r0 + 14 * e
            self.cv.coords(ring, cx - r, cy - r, cx + r, cy + r)
            self.cv.itemconfigure(ring, outline=mix(accent, around, e), width=max(1, 3 - 2 * e))
        motion.animate(self.cv, 380, step, lambda: self.cv.delete(ring))

    def _paint_equalizer(self, t) -> None:
        """Four lively bars before "Playing", like a music app's live indicator."""
        import math
        right = self._meta_left - 7
        base = HDR_H // 2 + 6
        accent = self._accent(t)
        bars = [self.cv.create_rectangle(right - 19 + i * 5, base - 2, right - 16 + i * 5, base,
                                         fill=accent, outline='', tags='eq')
                for i in range(4)]
        if not motion.enabled():
            for i, bar in enumerate(bars):
                self.cv.coords(bar, right - 19 + i * 5, base - (4, 8, 6, 3)[i], right - 16 + i * 5, base)
            return
        if self._eq_t0 is None:
            self._eq_t0 = time.perf_counter()
        def bounce():
            # Each loop only drives the bars it drew; a redraw deletes them and its loop ends.
            try:
                if not self.cv.type(bars[0]):
                    return
            except tk.TclError:
                return
            s = time.perf_counter() - self._eq_t0
            grow = min(1.0, s / 0.35)               # bars rise in when playback starts
            for i, bar in enumerate(bars):
                fast = 0.5 + 0.5 * math.sin(s * (6.3 + i * 1.7) + i * 2.1)
                slow = 0.5 + 0.5 * math.sin(s * (2.2 + i * 0.9) + i * 1.3)
                height = 2 + 9 * grow * fast * (0.35 + 0.65 * slow)
                x1, _, x2, _ = self.cv.coords(bar)
                self.cv.coords(bar, x1, base - height, x2, base)
            self.cv.after(33, bounce)
        bounce()

    # ── Input ──────────────────────────────────────────────
    def _on_press_extra(self, e) -> None:
        self._pending_cmd = None
        if self._collapsed:
            return
        if self._mode not in ("", "drag"):
            return

        # Check progress bar click first (seek)
        if self._prog_hitbox:
            x1, y1, x2, y2 = self._prog_hitbox
            # Make the hit zone a bit taller so it's easy to click
            if x1 <= e.x <= x2 and y1 - 6 <= e.y <= y2 + 6:
                bar_w = x2 - x1
                if bar_w > 0:
                    frac = max(0.0, min(1.0, (e.x - x1) / bar_w))
                    self._pending_cmd = f"seek:{frac:.4f}"
                    self._mode = ""
                return

        # Check control buttons
        if not self._ctrl_hitboxes:
            return
        for cmd, (bx1, by1, bx2, by2) in self._ctrl_hitboxes.items():
            if bx1 <= e.x <= bx2 and by1 <= e.y <= by2:
                self._pending_cmd = cmd
                self._mode = ""
                self._press[cmd].target = 1.0
                self._fx_kick()
                return
        self._pending_cmd = None

    def _on_release_extra(self, e) -> None:
        cmd = getattr(self, "_pending_cmd", None)
        self._pending_cmd = None
        for spring in self._press.values():
            spring.target = 0.0
        if cmd and not self._moved:
            self._ripple(cmd)
            if cmd.startswith("seek:"):     # the bar goes there right away
                with self._lock:
                    tr = self._track
                    if tr.duration > 0:
                        tr.pos_secs = float(cmd.split(":")[1]) * tr.duration
                        tr.pos_time = time.time()
                self._prog_shown = None
            if cmd == "play_pause":         # answer right away; the next poll confirms
                playing = self._morph.target < 0.5
                self._morph.target = 1.0 if playing else 0.0
                self._art_scale.target = 1.0 if playing else 0.9
                self._vinyl_out.target = 1.0 if playing else 0.0
                self._fx_playing = playing
            self._send_command(cmd)
        self._fx_kick()

    def _tilt_to(self, e) -> None:
        """Lean the cover toward the pointer, with the glare under it."""
        x0, y0 = ART_X, HDR_H + ART_Y
        inside = (self._fx_active and not self._collapsed and e is not None
                  and x0 <= e.x <= x0 + ART_SIZE and y0 <= e.y <= y0 + ART_SIZE)
        if inside:
            gx, gy = (e.x - x0) / ART_SIZE, (e.y - y0) / ART_SIZE
            self._tilt_x.target, self._tilt_y.target = gx * 2 - 1, gy * 2 - 1
            self._glare.target = 1.0
            self._glare_pos = (round(gx, 2), round(gy, 2))
        else:
            self._tilt_x.target = self._tilt_y.target = self._glare.target = 0.0
        self._fx_kick()

    def _on_leave(self, _e=None) -> None:
        """Pointer left the widget: the cover and buttons settle back."""
        self._hover_control = None
        for spring in self._hover.values():
            spring.target = 0.0
        self._tilt_to(None)

    def _on_cursor(self, e: tk.Event) -> None:
        self._tilt_to(e)
        hovered = next((cmd for cmd,(x1,y1,x2,y2) in self._ctrl_hitboxes.items()
                        if x1 <= e.x <= x2 and y1 <= e.y <= y2), None)
        if hovered != self._hover_control:
            self._hover_control = hovered
            for cmd, spring in self._hover.items():
                spring.target = 1.0 if cmd == hovered else 0.0
            self._fx_kick()
        if e.y <= HDR_H:
            self.cv.config(cursor="hand2" if e.x <= HDR_H else "fleur")
            return
        if self._prog_hitbox:
            x1, y1, x2, y2 = self._prog_hitbox
            if x1 <= e.x <= x2 and y1 - 6 <= e.y <= y2 + 6:
                self.cv.config(cursor="hand2")
                return
        for bx1, by1, bx2, by2 in self._ctrl_hitboxes.values():
            if bx1 <= e.x <= bx2 and by1 <= e.y <= by2:
                self.cv.config(cursor="hand2")
                return
        self.cv.config(cursor="arrow")

    def _right_click(self, e) -> None:
        m = self.mgr._menu()
        m.add_command(label="Remove widget", command=self.mgr.remove_media)
        m.add_separator()
        m.add_command(label="⚙  Settings",   command=self.mgr.open_settings)
        self.mgr.root.focus_force()
        try: m.tk_popup(e.x_root, e.y_root)
        finally: m.grab_release()

    # ── No resize ──────────────────────────────────────────

    def _edge(self, x: int, y: int) -> str:
        return ""

    # ── Persist ────────────────────────────────────────────

    def _save_geometry(self) -> None:
        blk = self.mgr.data.setdefault("media", {})
        blk["x"] = self._win_x()
        blk["y"] = self._win_y()
        blk["w"] = self.W
        # h is not saved — always computed as FIXED_H
        config.save(self.mgr.data)

    def _notify_collapse_change(self) -> None:
        self.mgr.data.setdefault("media", {})["collapsed"] = self._collapsed
        config.save(self.mgr.data)

    def rect(self):
        return (self._win_x(), self._win_y(), self.W, self.H)

    def destroy(self) -> None:
        self._running = False
        if self._tick_id is not None:
            self.win.after_cancel(self._tick_id)
            self._tick_id = None
        super().destroy()
