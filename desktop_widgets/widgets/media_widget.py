"""
media_widget.py — Now Playing widget.
The cover, title, timeline and buttons on glass that takes on the cover's own
colours. Types: Player (cover with a spinning record), Record (one large record),
Album (a square cover), Wave (sound bars as the timeline) and Compact (a slim row).
Videos get a wide picture that stays still: no record, no flipping cover.
Uses Windows WinRT GlobalSystemMediaTransportControls API (pip install winsdk).
"""
from __future__ import annotations
import asyncio, io, math, os, re, threading, time
from dataclasses import dataclass, replace
from importlib.util import find_spec
from typing import TYPE_CHECKING

from desktop_widgets.ui import scaled as tk
import desktop_widgets.theme as _th
from desktop_widgets.widgets.base_widget import BaseWidget
from desktop_widgets.ui import media_looks as looks, motion
from desktop_widgets.ui.drawing import show_photo

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

try:
    from PIL import Image, ImageChops, ImageTk, ImageDraw, ImageFilter, ImageFont
    PIL_OK = True
except ImportError:
    PIL_OK = False

WINSDK_OK = find_spec("winsdk") is not None
wmc = wss = None                # loaded by the first thread that needs them: they are large


def _load_winsdk() -> None:
    global wmc, wss
    if wmc is None or wss is None:
        import winsdk.windows.media.control as control
        import winsdk.windows.storage.streams as streams
        wmc, wss = control, streams


SCALE = 3          # PIL render scale for antialiasing
W_FIXED = _th.units_w(2)


# ── Where everything sits, per type ────────────────────────
@dataclass(frozen=True)
class Geo:
    height: int
    art: tuple                  # x, y, width, height of the cover
    radius: int
    vinyl_out: int              # how far the record slides out while playing (0: no record)
    text: tuple                 # x (without / with record), right edge, middle line
    title: tuple                # size, line height, lines
    progress: tuple             # x1, y1, x2, y2
    times: bool                 # song position and length under the timeline
    controls: dict              # command -> (centre x, radius)
    controls_y: int
    strip: tuple                # the area the buttons animate in
    width: int = W_FIXED
    look: str = ""              # "record", "album" or "wave": drawn by ui/media_looks.py


_W = W_FIXED
PLAYER = Geo(height=258, art=(18, 18, 136, 136), radius=11, vinyl_out=30, text=(172, 202, _W - 18, 86),
             title=(17, 23, 2), progress=(20, 173, _W - 20, 177), times=True,
             controls={"prev": (_W // 2 - 66, 19), "play_pause": (_W // 2, 23), "next": (_W // 2 + 66, 19)},
             controls_y=221, strip=(_W // 2 - 110, 189, _W // 2 + 110, 253))
COMPACT = Geo(height=92, art=(16, 16, 60, 60), radius=9, vinyl_out=0, text=(92, 92, _W - 138, 37),
              title=(14, 19, 1), progress=(92, 70, _W - 20, 74), times=False,
              controls={"prev": (_W - 114, 15), "play_pause": (_W - 74, 18), "next": (_W - 34, 15)},
              controls_y=37, strip=(_W - 134, 12, _W - 14, 62))
def _buttons(middle: int, apart: int) -> dict:
    return {"prev": (middle - apart, 17), "play_pause": (middle, 21), "next": (middle + apart, 17)}


RECORD = Geo(height=174, art=(0, 0, 0, 0), radius=0, vinyl_out=1, text=(20, 20, 178, 50), title=(16, 21, 2),
             progress=(20, 96, 170, 100), times=False, controls=_buttons(95, 52), controls_y=137,
             strip=(16, 112, 172, 162), look="record")
ALBUM = Geo(height=174, art=(0, 0, 0, 0), radius=0, vinyl_out=0, text=(14, 14, 160, 0), title=(14, 19, 1),
            progress=(14, 113, 160, 117), times=False, controls=_buttons(87, 46), controls_y=145,
            strip=(12, 121, 162, 169), width=_th.units_w(1), look="album")
WAVE = Geo(height=124, art=(16, 16, 52, 52), radius=9, vinyl_out=0, text=(82, 82, _W - 140, 42), title=(15, 20, 1),
           progress=(16, 82, _W - 16, 110), times=False, controls=_buttons(_W - 76, 42), controls_y=42,
           strip=(_W - 138, 16, _W - 14, 68), look="wave")
# A video: its picture is wide, and nothing spins.
PLAYER_VIDEO = replace(PLAYER, art=(18, 41, 160, 90), vinyl_out=0, text=(196, 196, _W - 18, 86))
COMPACT_VIDEO = replace(COMPACT, art=(16, 24, 78, 44), text=(108, 108, _W - 138, 37), progress=(108, 70, _W - 20, 74))
RECORD_VIDEO = replace(RECORD, art=(196, 46, 146, 82), radius=11, vinyl_out=0, look="")
WAVE_VIDEO = replace(WAVE, art=(16, 19, 82, 46), text=(112, 112, _W - 140, 42))
TYPES = {"player": (PLAYER, PLAYER_VIDEO), "record": (RECORD, RECORD_VIDEO), "album": (ALBUM, ALBUM),
         "wave": (WAVE, WAVE_VIDEO), "compact": (COMPACT, COMPACT_VIDEO)}
ART_PAD = 14                    # room around the cover for its shadow and the bounce


def geometry(layout, video=False) -> Geo:
    return TYPES.get(layout, TYPES["player"])[bool(video)]


_BROWSERS = ("chrome", "msedge", "firefox", "308046b0af4a39cb", "opera", "brave", "vivaldi", "arc", "chromium", "zen")


def looks_like_video(app_id: str, artist: str, album: str, art, says_video: bool) -> bool:
    """Is this a film or a video rather than a song? Browsers call everything
    music, but the picture gives it away: videos are wide, covers square."""
    if says_video:
        return True
    if album:
        return False
    if art is not None and art.width >= art.height * 1.3:
        return True
    if not any(name in app_id.lower() for name in _BROWSERS):
        return False
    # A page that says nothing about itself gets its address as the artist, and
    # its own logo as the picture (Netflix and most players on websites).
    return art is None or bool(re.fullmatch(r"[\w-]+(\.[\w-]+)+", artist.strip()))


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
    video:    bool  = False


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
    stays easy to read. It starts clear at the top and deepens downward (RGBA)."""
    from PIL import ImageEnhance, ImageOps

    def make():
        w, h = size
        small = ImageOps.fit(art.convert('RGB'), (64, 48), method=Image.Resampling.BILINEAR)
        small = ImageEnhance.Color(small.filter(ImageFilter.GaussianBlur(9))).enhance(1.35)
        if _th.is_light(t):
            small = small.point(lambda v: round(255 - (255 - v)*0.46))
        else:
            small = small.point(lambda v: round(v*0.58))
        colour = small.resize((w, h), Image.Resampling.BICUBIC).convert('RGBA')
        fade = Image.linear_gradient('L').resize((w, h), Image.Resampling.BILINEAR)
        colour.putalpha(fade.point(lambda v: round(255*0.56*motion.ease_in_out(min(1.0, v/255/0.8)))))
        return colour
    return _remember('wash', art, (size, t.bg), make)


def _vinyl_sprite(tr, active, size, S=3, k=1.0):
    """(record, gloss): a black vinyl with fine grooves and the album art as its
    label (record spins), plus the light reflections that stay put on top.
    size is in design units; the pictures are k times as large."""
    from PIL import ImageOps
    import math
    size = round(size * k)
    D, S = size * S, round(S * k)           # S: one design unit in the large drawing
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
    size = (size, size)
    return disc.resize(size, Image.Resampling.LANCZOS), shine.resize(size, Image.Resampling.LANCZOS)


def _art_sprite(tr, t, active, S, geo=PLAYER):
    """The album art (or a placeholder) with rounded corners and a soft shadow,
    geo.art's size + 2*ART_PAD on every side, at scale S."""
    from PIL import ImageOps
    from desktop_widgets.ui.drawing import widget_icon
    from desktop_widgets.theme import mix
    w, h, pad = round(geo.art[2]*S), round(geo.art[3]*S), round(ART_PAD*S)
    real = tr.art_img is not None and active
    if real and w > h and tr.art_img.width < tr.art_img.height * 1.3:
        # A logo instead of a picture of the video: whole, on its own blurred colours
        art = ImageOps.fit(tr.art_img.convert("RGB"), (32, 18)).filter(ImageFilter.GaussianBlur(5))
        art = art.resize((w, h), Image.Resampling.BICUBIC).convert("RGBA")
        logo = ImageOps.contain(tr.art_img.convert("RGBA"), (round(h*0.6),)*2, Image.Resampling.LANCZOS)
        art.alpha_composite(logo, ((w-logo.width)//2, (h-logo.height)//2))
    elif real:
        art = ImageOps.fit(tr.art_img.convert("RGBA"), (w, h), method=Image.Resampling.LANCZOS)
    else:
        art = Image.new("RGBA", (w, h), mix(t.btn, t.txt, 0.06))
        icon = widget_icon('media', t.txt2, size=round(geo.art[3]*0.3*S))
        art.alpha_composite(icon, ((w-icon.width)//2, (h-icon.height)//2))
    mask = Image.new("L", art.size)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w-1, h-1), radius=geo.radius*S, fill=255)
    art.putalpha(mask)
    sprite = Image.new("RGBA", (w + 2*pad, h + 2*pad))
    if real:      # a soft shadow lifts the cover off the card
        shadow = Image.new("L", sprite.size)
        ImageDraw.Draw(shadow).rounded_rectangle((pad+2*S, pad+4*S, pad+w-2*S, pad+h+1*S),
                                                 radius=geo.radius*S, fill=95)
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


def _render_controls(geo, t, active, morph, hover, press, S=SCALE, accent=None):
    """Transport controls (prev, play/pause, next) for geo.strip at scale S,
    on a transparent background. accent: the song's colour (default: the theme's).

    morph 0..1 turns the play icon into pause; hover/press map a command to
    0..1 and make its button light up, grow a touch or sink when pressed."""
    from desktop_widgets.theme import ICON, mix, is_light
    x0, y0, x1, y1 = geo.strip
    accent = accent or t.accent
    img = Image.new("RGBA", ((x1-x0)*S, (y1-y0)*S), _hex_rgba(t.bg, 0))
    d = ImageDraw.Draw(img)
    cy = geo.controls_y - y0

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

    for command, (cx, radius) in geo.controls.items():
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


def _text_layer(geo, tr: "_Track", t, available=True, k=1.0) -> "Image.Image":
    """Title, artist, album and player as one antialiased RGBA layer, at scale k."""
    from desktop_widgets.theme import PIL_FONT, PIL_SEMI
    S, w = SCALE if k <= 1.5 else 2*math.ceil(k), geo.width
    active = bool(tr.title) and available
    img = Image.new("RGBA", (w*S, geo.height*S), _hex_rgba(t.txt, 0))
    d = ImageDraw.Draw(img)
    # Beside the cover (with room for the record while a song is on).
    plain, beside, right, middle = geo.text
    tx = beside if active else plain
    tw = right - tx
    size, line, most = geo.title
    rows = []                                   # (text, font, colour, line height)
    def add(value, size, color, semibold, line, limit):
        font = _best_font(value, PIL_SEMI if semibold else PIL_FONT, size*S)
        lines = _wrap(value, font, tw*S)
        if len(lines) > limit:                  # the last line we show says there is more
            lines[limit-1:] = [' '.join(lines[limit-1:])]
        rows.extend((_truncate(l, font, tw*S), font, color, line) for l in lines)
    big = geo.times
    if active:
        artist = tr.artist or tr.album or 'Unknown artist'
        add(tr.title, size, t.txt, True, line, most)
        if big:
            rows.append(('', None, None, 5))
        add(artist, 12, t.txt3, False, 18, 1)
        if big and tr.album and tr.album not in (tr.title, artist):
            add(tr.album, 11, t.txt3, False, 17, 1)
        if big and tr.source:
            add(tr.source, 11, t.txt2, False, 17, 1)
    else:
        add('Nothing playing' if available else 'Media unavailable', size, t.txt, True, line, most)
        if big:
            rows.append(('', None, None, 5))
        add(('Play something in your music app.' if big else 'Play some music') if available
            else 'Media integration could not start.', 12, t.txt2, False, 18, 3 if big else 1)
    y = middle - sum(row[3] for row in rows) / 2
    for value, font, color, line in rows:
        if value:
            d.text((tx*S, round((y + line/2)*S)), value, fill=color, font=font, anchor='lm')
        y += line
    return img.resize((tk.px(w*k), tk.px(geo.height*k)), Image.Resampling.LANCZOS)


def _body(base, geo, tr, t, text) -> "Image.Image":
    """The still part of the widget: the cover's colours and the text on `base`."""
    img = base.convert('RGBA')
    if tr.title and tr.art_img is not None and WINSDK_OK:
        img.alpha_composite(_wash(tr.art_img, img.size, t))
    img.alpha_composite(text)
    return img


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
        global WINSDK_OK
        try:
            _load_winsdk()
        except Exception as exc:
            print(f"[media] {exc}")
            WINSDK_OK = False                   # the widget says so on its next look
            with self._lock:
                self._dirty = True
            return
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
                               track.video != old.video or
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
                tr.video = looks_like_video(raw_src, tr.artist, tr.album, tr.art_img,
                                            getattr(info, 'playback_type', None) == 2)
        except Exception:
            pass
        return tr



def _delegate(name):
    """Widget attribute that lives on its poller."""
    return property(lambda self: getattr(self._poller, name),
                    lambda self, value: setattr(self._poller, name, value))


class MediaWidget(BaseWidget):
    KIND = "media"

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
        self._hover_control = None
        self._tick_id = None
        self._video = False          # what the widget is laid out for now
        # Animated pieces, each a spring: the artwork shrinks a little while paused,
        # play turns into pause, buttons light up on hover and sink when pressed.
        self._art_scale = motion.Spring(1.0, stiffness=220, damping=0.6)
        self._morph = motion.Spring(0.0, stiffness=300, damping=1.0)
        self._hover = {c: motion.Spring(0.0, stiffness=900, damping=1.0) for c in ('prev', 'play_pause', 'next')}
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
        # The cover: tilts toward the pointer with a glare, flips on a new song,
        # then a sheen of light sweeps across it.
        self._tilt_x = motion.Spring(0.0, stiffness=200, damping=0.75)
        self._tilt_y = motion.Spring(0.0, stiffness=200, damping=0.75)
        self._glare = motion.Spring(0.0, stiffness=260, damping=1.0)
        self._glare_pos = (0.5, 0.3)
        self._flip = None            # {'t0': start time, 'old': previous cover sprite}
        self._sheen_t0 = None
        self._cover_mask = None
        self._body_song = self._body_shown = self._body_base = self._body_raw = None
        # While a song plays, a record slides out from behind the cover and spins.
        self._vinyl_out = motion.Spring(0.0, stiffness=120, damping=0.85)
        self._spin = 0.0
        self._vinyl = None
        self._fx_playing = False
        self._fx_fine = False
        # Record, Album and Wave (ui/media_looks.py)
        self._piece = None           # the Disc or Album shown
        self._turning = None         # (the body it is on, the record in its place)
        self._live = motion.Spring(0.0, stiffness=60, damping=1.0)      # the bars wake up and calm down
        self._lift = motion.Spring(0.0, stiffness=260, damping=0.9)     # Album's buttons slide up
        self._way, self._way_at = 1, 0.0                                # new covers come from the right, or left
        self._part = 0.0             # how far the song is, 0 to 1

        super().__init__(mgr)

        blk = self._home_block()
        self.place(blk.get("x", 100), blk.get("y", 100))

        if WINSDK_OK:
            self._poller.start()
            self._tick()   # start smooth progress interpolation
        else:
            self.redraw()

    def _home_block(self):
        return self.mgr.data.setdefault("media", {})

    @property
    def geo(self) -> Geo:
        return geometry(self._home_block().get("layout"), self._video)

    @property
    def units(self) -> int:
        return 1 if self.geo.look == "album" else 2

    @property
    def _natural_h(self) -> int:
        return self.geo.height

    # ── Polling ────────────────────────────────────────────

    def _tick(self) -> None:
        """Picks up new polls and moves the timeline smoothly in between."""
        if not self._running:
            return
        with self._lock:
            dirty = self._dirty
            self._dirty = False
            video = self._track.video and bool(self._track.title)
        if dirty:
            self._video = video
            self.redraw()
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
        if self._body_base is None:
            return
        self._part = position
        if self.geo.look in ("album", "wave"):      # part of their picture
            if self._fx_after is None:
                self._paint_fx()
            return
        t = self._theme()
        x1, y1, x2, y2 = self.geo.progress
        with self._lock:
            tr = self._track
        known = bool(tr.title) and tr.duration > 0
        accent = self._accent(t)
        fraction = max(0, min(1, position)) if known else 0
        items = getattr(self, '_prog_items', None)
        if not items or not self.cv.type(items['track']):
            self.cv.delete('prog_tick')
            # the empty part is a step away from the wash behind it, whatever its colour
            body = self._body_shown or self._body_base      # not the last song's, while that still fades
            under = '#%02x%02x%02x' % body.getpixel((round((x1 + x2)*self.k/2), round((y1 - 4)*self.k)))[:3]
            items = self._prog_items = {
                'track': rounded_rect(self.cv, x1, y1, x2, y2, 2, fill=mix(under, t.txt, 0.2)),
                'fill': None, 'fill_w': -1,
                'dot': rounded_rect(self.cv, 0, 0, 12, 12, 6, fill=accent),
                'left': self.cv.create_text(x1, y2+16, text='', fill=t.txt3, font=TYPE['caption'], anchor='w'),
                'right': self.cv.create_text(x2, y2+16, text='', fill=t.txt3, font=TYPE['caption'], anchor='e'),
            }
            self.cv.itemconfigure(items['dot'], state='normal' if known else 'hidden')
            if not self.geo.times:
                for side in ('left', 'right'):
                    self.cv.itemconfigure(items[side], state='hidden')
            for item in ('track', 'dot', 'left', 'right'):
                self.cv.addtag_withtag('prog_tick', items[item])
        k = self.k
        fill_w = int((x2-x1)*fraction*k)/k          # in whole screen pixels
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
                _load_winsdk()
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

    def _accent(self, t) -> str:
        """The play button and timeline take the cover's colour."""
        with self._lock:
            tr = self._track
        return _song_accent(tr.art_img if tr.title and WINSDK_OK else None, t)

    # ── Draw ───────────────────────────────────────────────

    def _tone(self, image, t):
        """The cover's colours and the text are worked into the glass."""
        if self.geo.look == "album":                # all of it is in its picture (_paint_album)
            self._body_raw = image.convert('RGBA')
            return image
        with self._lock:
            tr = self._track
        key = (tr.title, tr.artist, tr.album, tr.source, self.geo, t.bg, self.k)
        if key != getattr(self, '_text_key', None):
            self._text_key, self._text = key, _text_layer(self.geo, tr, t, WINSDK_OK, self.k)
        if image.size != self._text.size:           # squeezed onto a very small screen
            self._text = self._text.resize(image.size)
        return _body(image, self.geo, tr, t, self._text)

    def _glass_image(self):
        self._body_base = super()._glass_image().convert('RGBA')
        return self._body_base

    def _follow_glass(self) -> None:
        before = self._body_base
        super()._follow_glass()
        if self._body_base is not before:           # moved: the overlays sit on the new glass
            self._body_shown = self._body_base
            self._fx_painted = {}
            self._paint_fx()

    def _draw(self) -> None:
        t, geo = self._theme(), self.geo
        self._ctrl_hitboxes = {}
        self._prog_hitbox = (0,0,0,0)
        with self._lock:
            tr = self._track
        active = bool(tr.title) and WINSDK_OK
        self._fx_active = active
        k = self.k
        sprite_key = (id(tr.art_img), active, t.bg, t.btn, t.txt, t.txt2, k, geo)
        song = (tr.title, tr.artist, id(tr.art_img))
        if geo.look in ("record", "album"):
            self._take_piece(tr, t, active, song, sprite_key)
        elif (motion.enabled() and self._sprite is not None and self._body_song is not None
                and song != self._body_song and tr.title and sprite_key[-1] == self._sprite_key[-1]):
            self._flip = {'t0': time.perf_counter(), 'old': self._sprite, 'fade': self._video}
            self._sheen_t0 = None
        if sprite_key != self._sprite_key and geo.look not in ("record", "album"):
            self._sprite_key = sprite_key
            full = _art_sprite(tr, t, active, 2*k, geo)
            pad, w, h = round(ART_PAD*2*k), round(geo.art[2]*2*k), round(geo.art[3]*2*k)
            self._cover_mask = Image.new('L', full.size)
            ImageDraw.Draw(self._cover_mask).rounded_rectangle(
                (pad, pad, pad + w - 1, pad + h - 1), radius=geo.radius*2*k, fill=255)
            n = round((geo.art[2] + 2*ART_PAD)*k), round((geo.art[3] + 2*ART_PAD)*k)
            self._sprite = full                                # 2x, scaled down per frame
            self._vinyl = _vinyl_sprite(tr, active, geo.art[2] - 6, k=k) if geo.vinyl_out else None
            self._sprite_1x = full.resize(n, Image.Resampling.LANCZOS)
            if self._flip and self._flip['old'].size != full.size:     # another shape halfway: just show it
                self._flip = None
        first = self._body_song is None
        self._live.target = 1.0 if active and tr.playing else 0.0
        self._morph.target = 1.0 if tr.playing and active else 0.0
        self._art_scale.target = 0.92 if active and not tr.playing and not self._video else 1.0
        self._fx_playing = bool(active and tr.playing)
        self._vinyl_out.target = 1.0 if self._fx_playing else 0.0
        if first:
            self._morph.snap(self._morph.target)
            self._art_scale.snap(self._art_scale.target)
            self._vinyl_out.snap(self._vinyl_out.target)
            self._live.snap(self._live.target)
        at = {"record": looks.RECORD_AREA[:2], "album": (0, 0)}.get(
            geo.look, (geo.art[0]-ART_PAD, geo.art[1]-ART_PAD))
        self._fx_items = {
            'art': self.cv.create_image(*at, anchor='nw'),
            'strip': self.cv.create_image(geo.strip[0], geo.strip[1], anchor='nw')}
        if geo.look == "wave":
            self._fx_items['wave'] = self.cv.create_image(geo.progress[0], geo.progress[1], anchor='nw')
        self._fx_painted = {}
        self._fade_body(self.cv.find_withtag('glass')[0], self._body_base, song)
        self._paint_fx()
        self._fx_kick()
        if active:
            x1, y1, x2, y2 = geo.progress
            if tr.duration > 0:
                self._prog_hitbox = (x1, y1, x2, y2)
                self._spots.append({'x1': x1, 'y1': y1-7, 'x2': x2, 'y2': y2+7})
            self._ctrl_hitboxes = {cmd: (cx-radius, geo.controls_y-radius, cx+radius, geo.controls_y+radius)
                                   for cmd, (cx, radius) in geo.controls.items()}
            for x1, y1, x2, y2 in self._ctrl_hitboxes.values():
                self._spots.append({'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2})
        else:
            self._pending_cmd = None
        self._prog_items = None                   # the full draw cleared the canvas
        self._draw_progress_only(self._smooth_position())

    def _take_piece(self, tr, t, active, song, key) -> None:
        """The record or album of this song; the one before it makes way."""
        if key == self._sprite_key and self.geo.look != "album" and self._piece is not None:
            return                                  # only paused, or another title with the same cover
        old, old_key, self._sprite_key = self._piece, self._sprite_key, key
        self._piece = looks.disc(tr, active, self.k) if self.geo.look == "record" else \
            looks.album(tr, active, WINSDK_OK, t, self.k)
        self._sprite = self._sheen_t0 = None
        same = old_key is not None and old_key[-1] == key[-1] and old_key[-2] == key[-2]
        if same and motion.enabled() and old is not None and tr.title and self._body_song not in (None, song):
            if time.perf_counter() - self._way_at > 4:
                self._way = 1
            self._flip = {'t0': time.perf_counter(), 'old': old}
        elif not same or song != self._body_song:
            self._flip = None

    # ── Motion ─────────────────────────────────────────────

    def _fade_body(self, item, image, song) -> None:
        """On a new song the title and backdrop cross-fade while the cover flips
        (see _paint_fx); any other redraw swaps instantly."""
        previous, previous_song = self._body_shown, self._body_song
        self._body_shown, self._body_song = image, song
        if self.geo.look == "album":                 # its picture covers everything
            return
        if not (motion.enabled() and previous is not None and previous_song != song
                and previous.size == image.size and song[0]):
            return
        old, new, final = previous.convert('RGB'), image.convert('RGB'), self._glass_photo
        def show(photo, base):
            # The cover and buttons are drawn over a piece of the body: give them
            # the same moment of the fade, or they stand out as rectangles.
            self.cv.itemconfigure(item, image=photo)
            self._body_base = base
            self._fx_painted = {}
            self._paint_fx()
        def current():                           # redrawn or moved meanwhile: that draw wins
            return self.cv.type(item) and self._glass_photo is final
        def step(t, e):
            if current():
                frame = Image.blend(old, new, e)
                self._fade_photo = ImageTk.PhotoImage(frame, master=self.cv)
                show(self._fade_photo, frame.convert('RGBA'))
        def done():
            if current():
                show(final, image)
        step(0, 0)
        motion.animate(self.cv, 360, step, done, ease=motion.ease_in_out)

    def _art_frame(self, scale, yaw=0.0, pitch=0.0, glare=0.0, sheen=None, sprite=None):
        """The artwork area of the body with the cover drawn at `scale`, turned
        by yaw/pitch degrees, with an optional glare and sheen of light."""
        geo, k = self.geo, self.k               # everything here is in real pixels
        art_x, art_y, art_w, art_h = geo.art
        n, m = round((art_w + 2*ART_PAD)*k), round((art_h + 2*ART_PAD)*k)
        x1, y1 = tk.px((art_x - ART_PAD)*k), tk.px((art_y - ART_PAD)*k)
        art_w, art_h, art_pad, vinyl_out = art_w*k, art_h*k, ART_PAD*k, geo.vinyl_out*k
        frame = self._body_base.crop((x1, y1, x1 + n + round(vinyl_out), y1 + m))
        out = max(0.0, min(1.0, self._vinyl_out.value))
        if out > 0.01 and self._vinyl is not None:
            disc, gloss = self._vinyl
            disc_d = disc.width
            if self._spin:
                disc = disc.convert('RGBa').rotate(-self._spin, resample=Image.Resampling.BICUBIC).convert('RGBA')
            cx = art_pad + art_w / 2 + out * (art_w / 2 + vinyl_out - disc_d / 2)
            cy = art_pad + art_h / 2
            pos = (round(cx - disc_d / 2), round(cy - disc_d / 2))
            shadow = Image.new('RGBA', frame.size)
            ImageDraw.Draw(shadow).ellipse((pos[0] + 2*k, pos[1] + 4*k, pos[0] + disc_d + 2*k, pos[1] + disc_d + 4*k),
                                           fill=(0, 0, 0, 70))
            frame.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(4*k)))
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
                cx = art_pad*2 + gx * art_w*2
                cy = art_pad*2 + gy * art_h*2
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
        w, h = round(n * scale), round(m * scale)
        sprite = sprite.resize((w, h), Image.Resampling.BILINEAR)
        if w > n:                               # bouncing past full size: keep the middle
            cut, top = (w - n) // 2, (h - m) // 2
            sprite = sprite.crop((cut, top, cut + n, top + m))
        frame.alpha_composite(sprite, ((n - sprite.width) // 2, (m - sprite.height) // 2))
        return frame

    def _cover_state(self, now):
        """(sprite or None, extra yaw, sheen progress or None) for this moment."""
        sprite, yaw, sheen = None, 0.0, None
        if self._flip and self._flip['fade']:     # a new video: one picture fades into the other
            p = (now - self._flip['t0']) / 0.36
            if p < 1:
                return Image.blend(self._flip['old'], self._sprite, motion.ease_in_out(p)), yaw, sheen
            self._flip = None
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
                self._live, self._lift, *self._hover.values(), *self._press.values()]

    def _show_item(self, name, frame) -> None:
        photo = show_photo(getattr(self, f'_{name}_photo', None), frame.convert('RGB'), self.cv)
        setattr(self, f'_{name}_photo', photo)
        self.cv.itemconfigure(self._fx_items[name], image=photo)

    def _changing(self, seconds):
        """(what makes way for the new song or None, how far that is 0 to 1)"""
        if self._flip is None:
            return None, 1.0
        p = (time.perf_counter() - self._flip['t0']) / seconds
        if p >= 1:
            self._flip = None
            return None, 1.0
        return self._flip['old'], p

    def _paint_record(self) -> None:
        old, roll = self._changing(looks.ROLL_S)
        key = (round(self._spin, 1), round(roll, 3), id(self._piece))
        if self._fx_painted.get('art') == key:
            return
        self._fx_painted['art'] = key
        base, k = self._body_base, self.k
        area = tk.px(looks.RECORD_AREA[0]*k), 0, *base.size
        if old is None and self._turning and self._turning[0] is base and self._turning[1].now is self._piece:
            self._show_item('art', self._turning[1].frame(self._spin))
            return
        frame, edge = base.crop(area), looks.edge_at(area, base.size, self._theme(), k)
        if old is None:
            self._turning = base, looks.Turning(frame, self._piece, edge, k)
            self._show_item('art', self._turning[1].frame(self._spin))
            return
        record = Image.new('RGBA', frame.size)
        looks.record_frame(record, self._piece, old, roll, self._spin, k)
        frame.alpha_composite(record)
        self._show_item('art', looks.trimmed(frame, record.getchannel('A'), edge))

    def _paint_wave(self) -> None:
        with self._lock:
            tr = self._track
        t, k = self._theme(), self.k
        moving = self._live.value > 0.01 and motion.enabled()
        key = (round(self._part * self.W * k), round(self._live.value, 2), tr.title, t.bg,
               time.perf_counter() if moving else 0)
        if self._fx_painted.get('wave') == key:
            return
        self._fx_painted['wave'] = key
        x1, y1, x2, y2 = (tk.px(v*k) for v in self.geo.progress)
        frame = self._body_base.crop((x1, y1, x2, y2))
        under = '#%02x%02x%02x' % self._body_base.getpixel((self._body_base.width // 2, max(0, y1 - 2)))[:3]
        looks.wave(frame, tr.title if self._fx_active else '', self._part, max(0.0, self._live.value),
                   time.perf_counter() if moving else 0.0, self._accent(t), _th.mix(under, t.txt, 0.3), k)
        self._show_item('wave', frame)

    def _paint_album(self, hover, press) -> None:
        old, push = self._changing(looks.PUSH_S)
        lift = max(0.0, min(1.05, self._lift.value)) if self._fx_active else 0.0
        with self._lock:
            known = self._track.duration > 0
        buttons = (round(self._morph.value, 3), tuple(hover.values()), tuple(press.values()))
        key = (round(push, 3), round(lift, 3), id(self._piece),
               lift > 0.02 and (buttons, known and round(self._part * self.W * self.k)))
        if self._fx_painted.get('art') == key:
            return
        self._fx_painted['art'] = key
        k, piece, controls = self.k, self._piece, None
        if lift > 0.02:
            x0, y0, x1, y1 = self.geo.strip
            controls = _render_controls(self.geo, piece.t, True, max(0.0, min(1.0, self._morph.value)), hover, press,
                                        SCALE if k <= 1.5 else 2*math.ceil(k), piece.accent
                                        ).resize((tk.px((x1-x0)*k), tk.px((y1-y0)*k)), Image.Resampling.LANCZOS)
        frame = looks.album_frame(self._body_raw, piece, old, push, self._way, lift, self._part if known else None,
                                  controls, k)
        self._show_item('art', looks.trimmed(frame, None, looks.edge_at((0, 0, *frame.size), frame.size, self._theme(), k)))

    def _pointer_inside(self, inside: bool) -> None:
        super()._pointer_inside(inside)
        self._lift.target = 1.0 if inside else 0.0
        if self.geo.look == "album":
            self._fx_kick()

    def _paint_fx(self) -> None:
        """Draw the animated overlays at the springs' current values."""
        items = self._fx_items
        if not items or not self.cv.type(items['art']):
            return
        hover = {c: round(sp.value, 3) for c, sp in self._hover.items()}
        press = {c: round(sp.value, 3) for c, sp in self._press.items()}
        look = self.geo.look
        if look == "album":
            self._paint_album(hover, press)
            return
        if look == "record":
            self._paint_record()
        else:
            self._paint_cover(items)
        if look == "wave":
            self._paint_wave()
        self._paint_controls(items, hover, press)

    def _paint_cover(self, items) -> None:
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
            self._art_photo = show_photo(getattr(self, '_art_photo', None), frame, self.cv)
            self.cv.itemconfigure(items['art'], image=self._art_photo)

    def _paint_controls(self, items, hover, press) -> None:
        state = (round(self._morph.value, 3), tuple(hover.values()), tuple(press.values()))
        if self._fx_painted.get('strip') != state:
            self._fx_painted['strip'] = state
            t = self._theme()
            k = self.k
            x0, y0, x1, y1 = (tk.px(v*k) for v in self.geo.strip)
            accent = self._accent(t)
            look = (state, accent, t.bg, t.txt, self._fx_active, x0, k)
            if self._strip_look != look:         # while the body fades only the backdrop changes
                self._strip_look = look
                self._strip_layer = _render_controls(
                    self.geo, t, self._fx_active, max(0.0, min(1.0, self._morph.value)),
                    hover, press, SCALE if k <= 1.5 else 2*math.ceil(k),
                    accent).resize((x1 - x0, y1 - y0), Image.Resampling.LANCZOS)
            strip = self._body_base.crop((x0, y0, x1, y1))
            strip.alpha_composite(self._strip_layer)
            strip = strip.convert('RGB')
            self._strip_photo = show_photo(getattr(self, '_strip_photo', None), strip, self.cv)
            self.cv.itemconfigure(items['strip'], image=self._strip_photo)

    def _spinning(self) -> bool:
        """Something keeps moving for as long as the song plays."""
        if self.geo.look == "wave":
            return bool(self._fx_playing and motion.enabled())
        return bool(self._fx_playing and self.geo.vinyl_out and self._vinyl_out.value > 0.01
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
            self._fx_after = motion.next_frame(self.win, self._fx_frame)

    def _fine(self, on: bool) -> None:
        if on != self._fx_fine:
            self._fx_fine = on
            motion._fine_timer(on)

    def _fx_frame(self) -> None:
        self._fx_after = None
        try:
            now = time.perf_counter()
            if motion.dragging:                    # drawing the cover takes time the dragging needs
                self._fx_last = now
                self._fx_after = self.win.after(60, self._fx_frame)
                return
            dt, self._fx_last = min(0.05, now - self._fx_last), now
            moving = any([sp.step(dt) for sp in self._springs()]) or self._cover_busy()
            if self._fx_playing or self.geo.look == "record":      # 33 rpm, spinning up as it slides out
                self._spin = (self._spin + dt * 198 * max(0.0, self._vinyl_out.value)) % 360
            self._paint_fx()
            if self.win.winfo_exists() and (moving or self._spinning()):
                # As smooth as it gets while things move; a calm 40 a second for just the record.
                self._fine(moving)
                self._fx_after = (motion.next_frame(self.win, self._fx_frame, now) if moving else
                                  self.win.after(24, self._fx_frame))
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
            (int(min(self.W - 3, cx + r0 + 8)*self.k), int(cy*self.k)))[:3]
        ring = self.cv.create_oval(cx - r0, cy - r0, cx + r0, cy + r0, outline=accent, width=3)
        def step(p, e):
            r = r0 + 14 * e
            self.cv.coords(ring, cx - r, cy - r, cx + r, cy + r)
            self.cv.itemconfigure(ring, outline=mix(accent, around, e), width=max(1, 3 - 2 * e))
        motion.animate(self.cv, 380, step, lambda: self.cv.delete(ring))

    # ── Input ──────────────────────────────────────────────
    def _on_press_extra(self, e) -> None:
        self._pending_cmd = None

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
                self._art_scale.target = 1.0 if playing or self._video else 0.92
                self._vinyl_out.target = 1.0 if playing else 0.0
                self._fx_playing = playing
                self._live.target = 1.0 if playing else 0.0
            elif cmd in ("prev", "next"):
                self._way, self._way_at = (1 if cmd == "next" else -1), time.perf_counter()
            self._send_command(cmd)
        self._fx_kick()

    def _tilt_to(self, e) -> None:
        """Lean the cover toward the pointer, with the glare under it."""
        x0, y0, w, h = self.geo.art
        inside = (self._fx_active and e is not None and w > 0
                  and x0 <= e.x <= x0 + w and y0 <= e.y <= y0 + h)
        if inside:
            gx, gy = (e.x - x0) / w, (e.y - y0) / h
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
        super()._on_cursor(e)

    def destroy(self) -> None:
        self._running = False
        if self._tick_id is not None:
            self.win.after_cancel(self._tick_id)
            self._tick_id = None
        super().destroy()
