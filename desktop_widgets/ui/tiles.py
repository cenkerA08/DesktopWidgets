"""App tiles shared by folder widgets, stacks and the app picker.

Each tile (background, border, soft shadow and icon) is rendered as one
supersampled PIL image composited onto the widget background, the same way
the media widget draws its body. Labels stay Tk text so they get ClearType.
"""
from __future__ import annotations
import os
import re

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageTk

from desktop_widgets.utils import get_icon
from desktop_widgets.ui.drawing import root_cache
from desktop_widgets.ui.scaled import Font, px, scale_of

SCALE = 3
_icon_cache: dict[tuple, Image.Image | None] = {}
_TILE_CACHE_MAX = 480


def _rgb(color: str) -> tuple:
    color = color.lstrip('#')
    return tuple(int(color[i:i+2], 16) for i in (0, 2, 4))


def _mix(a: str, b: str, amount: float) -> tuple:
    ar, ag, ab = _rgb(a); br, bg, bb = _rgb(b)
    return (round(ar+(br-ar)*amount), round(ag+(bg-ag)*amount), round(ab+(bb-ab)*amount))


# ── Icons ──────────────────────────────────────────────────

def _steam_game_exe(appid: str) -> str | None:
    """The main executable of an installed Steam game, for its full-size icon."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as key:
            steam = winreg.QueryValueEx(key, 'SteamPath')[0]
        libraries = [steam]
        vdf = os.path.join(steam, 'steamapps', 'libraryfolders.vdf')
        if os.path.isfile(vdf):
            with open(vdf, encoding='utf-8', errors='ignore') as f:
                libraries += [p.replace('\\\\', '\\') for p in re.findall(r'"path"\s+"([^"]+)"', f.read())]
        for library in libraries:
            manifest = os.path.join(library, 'steamapps', f'appmanifest_{appid}.acf')
            if not os.path.isfile(manifest):
                continue
            with open(manifest, encoding='utf-8', errors='ignore') as f:
                found = re.search(r'"installdir"\s+"([^"]+)"', f.read())
            if not found:
                continue
            folder = os.path.join(library, 'steamapps', 'common', found.group(1))
            skip = ('unins', 'crash', 'setup', 'redist', 'report', 'helper', 'dotnet', 'vc_', 'ue4prereq',
                    'eosbootstrap', 'epiconline', 'start_protected', 'easyanticheat')
            best = None
            for parent, dirs, files in os.walk(folder):
                if parent.count(os.sep) - folder.count(os.sep) >= 3:
                    dirs[:] = []
                for name in files:
                    low = name.lower()
                    if low.endswith('.exe') and not any(s in low for s in skip):
                        path = os.path.join(parent, name)
                        size = os.path.getsize(path)
                        if best is None or size > best[0]:
                            best = (size, path)
            return best[1] if best else None
    except OSError:
        pass
    return None


def _upgrade_small_icon(app: dict, size: int) -> Image.Image | None:
    """Steam ships 32px icons for some games; the game's own .exe is sharper."""
    launch = app.get('launch', '') or ''
    found = re.match(r'steam://rungameid/(\d+)', launch)
    if not found:
        return None
    exe = _steam_game_exe(found.group(1))
    if not exe:
        return None
    photo = get_icon(exe, size)
    image = ImageTk.getimage(photo).convert('RGBA') if photo else None
    return image if image is not None and _content_size(image) >= size * 0.6 else None


def _file_type_icon(app: dict, size: int) -> Image.Image | None:
    """Documents: the high-resolution icon Explorer shows for the file type."""
    path = app.get('path', '')
    if not os.path.isfile(path):
        return None
    from desktop_widgets.utils import _shell_icon
    photo = _shell_icon(path, size)
    return ImageTk.getimage(photo).convert('RGBA') if photo else None


def _content_size(image: Image.Image) -> int:
    box = image.getchannel('A').getbbox()
    return max(box[2]-box[0], box[3]-box[1]) if box else 0


def letter_icon(name: str, size: int, accent: str) -> Image.Image:
    """Fallback artwork: a rounded gradient square with the first letter."""
    s = size * SCALE
    letter = (name.strip()[:1] or '?').upper()
    top, bottom = _mix(accent, '#ffffff', 0.18), _mix(accent, '#000000', 0.28)
    gradient = Image.new('RGBA', (1, s))
    for y in range(s):
        k = y / max(1, s-1)
        gradient.putpixel((0, y), tuple(round(top[i]+(bottom[i]-top[i])*k) for i in range(3)) + (255,))
    gradient = gradient.resize((s, s))
    mask = Image.new('L', (s, s))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, s-1, s-1), radius=int(s*0.24), fill=255)
    image = Image.new('RGBA', (s, s))
    image.paste(gradient, (0, 0), mask)
    try:
        font = ImageFont.truetype('segoeuib.ttf', int(s*0.5))
    except OSError:
        font = ImageFont.load_default()
    ImageDraw.Draw(image).text((s/2, s/2), letter, fill='white', font=font, anchor='mm')
    return image.resize((size, size), Image.Resampling.LANCZOS)


def _disk_key(app: dict, size: int) -> str:
    """Cache file name; changes when the app, its icon file or launch link change."""
    import hashlib
    stamp = []
    for path in (app.get('path', ''), app.get('icon_path') or ''):
        try:
            stamp.append(str(int(os.path.getmtime(path))))
        except (OSError, ValueError):
            stamp.append('-')
    raw = '|'.join([str(app.get('path')), str(app.get('icon_path')), str(app.get('launch')),
                    str(size), *stamp, 'v1'])
    return hashlib.sha1(raw.encode('utf-8', 'ignore')).hexdigest() + '.png'


def _disk_folder() -> str:
    from desktop_widgets.config import DATA_DIR
    return os.path.join(DATA_DIR, 'icon_cache')


def icon_image(app: dict, size: int, accent: str) -> Image.Image:
    """Best available RGBA icon for an app, normalised to fill `size`.

    Extracting icons from programs is slow (COM/GDI), so results are kept as
    small PNGs on disk and the next start reads those instead."""
    key = (app.get('path'), app.get('icon_path'), app.get('launch'), size)
    if key in _icon_cache:
        return _icon_cache[key] or letter_icon(app.get('name', '?'), size, accent)
    cached = os.path.join(_disk_folder(), _disk_key(app, size))
    try:
        with Image.open(cached) as stored:
            _icon_cache[key] = stored.convert('RGBA')
        return _icon_cache[key]
    except OSError:
        pass
    image = _photo_thumbnail(app.get('path', ''), size)
    if image is not None:
        _icon_cache[key] = image
        try:
            os.makedirs(_disk_folder(), exist_ok=True)
            image.save(cached, 'PNG')
        except OSError:
            pass
        return image
    try:
        photo = get_icon(app['path'], size, app.get('icon_path'))
        if photo is not None and not getattr(photo, '_letter_tile', False):
            image = ImageTk.getimage(photo).convert('RGBA')
    except Exception:
        image = None
    if image is None:          # no icon found: a Steam game's own .exe still has one,
        image = _upgrade_small_icon(app, size) or _file_type_icon(app, size)   # files their app's
    elif _content_size(image) < size * 0.75:
        image = _upgrade_small_icon(app, size) or _fill(image, size)
    _icon_cache[key] = image
    if image is not None:
        try:
            os.makedirs(_disk_folder(), exist_ok=True)
            image.save(cached, 'PNG')
        except OSError:
            pass
    return image or letter_icon(app.get('name', '?'), size, accent)


PHOTO_TYPES = ('.png', '.jpg', '.jpeg', '.gif', '.bmp', '.webp', '.tif', '.tiff')


def _photo_thumbnail(path: str, size: int) -> Image.Image | None:
    """Pictures show themselves: a rounded, cropped preview with a hairline edge."""
    if not path.lower().endswith(PHOTO_TYPES):
        return None
    try:
        if not os.path.isfile(path) or os.path.getsize(path) > 60 * 1024 * 1024:
            return None
        from PIL import ImageOps
        with Image.open(path) as source:
            source.draft('RGB', (size * 4, size * 4))     # fast JPEG decode at a smaller size
            picture = ImageOps.exif_transpose(source).convert('RGBA')
    except Exception:
        return None
    S = SCALE
    inner = round(size * 0.86) * S
    picture = ImageOps.fit(picture, (inner, inner), method=Image.Resampling.LANCZOS)
    mask = Image.new('L', (inner, inner))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, inner - 1, inner - 1), radius=inner // 7, fill=255)
    picture.putalpha(mask)
    edge = Image.new('RGBA', (inner, inner))
    ImageDraw.Draw(edge).rounded_rectangle((0, 0, inner - 1, inner - 1), radius=inner // 7,
                                           outline=(255, 255, 255, 70), width=S)
    picture.alpha_composite(edge)
    canvas = Image.new('RGBA', (size * S, size * S))
    canvas.alpha_composite(picture, ((size * S - inner) // 2, (size * S - inner) // 2))
    return canvas.resize((size, size), Image.Resampling.LANCZOS)


def _fill(image: Image.Image, size: int) -> Image.Image:
    """Scale a small icon's visible content up to the common size."""
    box = image.getchannel('A').getbbox()
    if not box:
        return image
    content = image.crop(box)
    scale = (size * 0.86) / max(content.size)
    content = content.resize((max(1, round(content.width*scale)), max(1, round(content.height*scale))),
                             Image.Resampling.LANCZOS)
    canvas = Image.new('RGBA', (size, size))
    canvas.alpha_composite(content, ((size-content.width)//2, (size-content.height)//2))
    return canvas


_color_cache: dict[tuple, str | None] = {}


def icon_color(app: dict, fallback: str) -> str:
    """The icon's most vivid colour, used as a tint colour."""
    import colorsys
    key = (app.get('path'), app.get('icon_path'))
    if key not in _color_cache:
        small = icon_image(app, 48, fallback).resize((16, 16), Image.Resampling.BILINEAR)
        best, score = None, 0.0
        buckets: dict[int, list] = {}
        for r, g, b, a in small.getdata():
            if a < 160:
                continue
            h, l, sat = colorsys.rgb_to_hls(r/255, g/255, b/255)
            if sat < 0.25 or not 0.18 < l < 0.85:
                continue                      # skip greys, black and white
            buckets.setdefault(int(h*12) % 12, []).append((r, g, b, sat))
        for pixels in buckets.values():
            weight = len(pixels) * sum(p[3] for p in pixels) / len(pixels)
            if weight > score:
                n = len(pixels)
                best = '#%02x%02x%02x' % tuple(sum(p[i] for p in pixels)//n for i in range(3))
                score = weight
        _color_cache[key] = best            # None: no colour of its own, follow the theme
    return _color_cache[key] or fallback


def clear_icon(path: str) -> None:
    for key in [k for k in _icon_cache if k[0] == path]:
        del _icon_cache[key]
    for key in [k for k in _color_cache if k[0] == path]:
        del _color_cache[key]


# ── Tiles ──────────────────────────────────────────────────

def tile_photo(master, app: dict, theme, width: int, height: int, icon_size: int,
               icon_y: int, state: str = 'idle', radius: int = 12, tint: str | None = None,
               transparent: bool = False, lift: float = 0.0, running: bool = False):
    """A finished tile as a PhotoImage. state: idle | hover | drag | target.
    tint: unused (kept for callers); tiles are neutral in the Windows 11 look.
    transparent: the tile has no background of its own outside its fill.
    lift: hover amount for animations (0 rest, 1 hovered; below 0 pressed in,
    above 1 the overshoot of a bounce): the fill fades in, the icon rises and grows.
    running: a small pill under the icon, like the taskbar, for open apps."""
    if state == 'hover' and not lift:
        lift = 1.0
    lift = round(max(-1.0, min(1.4, lift)), 2)
    if lift and state == 'hover':
        state = 'idle'                      # the lift draws the hover look
    k = scale_of(master)
    width, height, icon_size, icon_y = px(width*k), px(height*k), px(icon_size*k), px(icon_y*k)
    radius = round(radius*k, 2)
    key = (app.get('path'), app.get('icon_path'), width, height, icon_size, icon_y, state, radius,
           theme.bg, theme.btn, theme.txt, theme.accent, transparent, lift, running, round(k, 3), 'glass-2')
    tiles = root_cache(master, '_dw_tiles')
    if key in tiles:
        tiles.move_to_end(key)
        return tiles[key]
    stored = _stored_tile(app, key) if state == 'idle' and not lift else None
    if stored is not None:
        photo = ImageTk.PhotoImage(stored, master=master._root())
        _remember(tiles, key, photo)
        return photo
    S = SCALE
    U = S*k                                 # one design unit in the large drawing
    line = max(1, round(k))*S
    W, H = width*S, height*S
    base = theme.btn if transparent else theme.bg
    image = Image.new('RGBA', (W, H), _rgb(base) + (0,) if transparent else _rgb(theme.bg) + (255,))
    draw = ImageDraw.Draw(image)
    # Windows 11 grid items: flat at rest, a soft fill under the pointer and
    # an accent ring when selected or targeted by a drag.
    hover = state in ('hover', 'drag', 'selected_hover')
    selected = state in ('selected', 'selected_hover')
    fill = None
    def veil(amount):           # on glass: a see-through layer; elsewhere a solid step
        return _rgb(theme.txt) + (round(255 * amount),) if transparent else _mix(theme.bg, theme.txt, amount)
    h = max(0.0, min(1.0, lift)) if state == 'idle' else 0.0
    if hover or selected or state == 'target':
        fill = veil(0.09 if hover else 0.06)
    if state == 'drag':
        fill = veil(0.12)
    if fill:
        ring = selected or state == 'target'
        draw.rounded_rectangle((0, 0, W-1, H-1), radius=radius*S, fill=fill,
                               outline=_rgb(theme.accent) if ring else veil(0.14),
                               width=round(2*U) if ring else line)
    elif h > 0.02:          # hover fading in
        draw.rounded_rectangle((0, 0, W-1, H-1), radius=radius*S, fill=veil(0.10*h))
    if state == 'target':
        draw.rounded_rectangle((U*3, U*12, U*6, H-U*12), radius=U*2, fill=_rgb(theme.accent))

    size_px = round(icon_size * S * (1 + 0.08 * lift))       # grows on hover, shrinks when pressed
    icon = icon_image(app, icon_size*2, theme.accent).resize((size_px, size_px), Image.Resampling.LANCZOS)
    cx, cy = W//2, icon_y*S - round(2.5 * max(0.0, lift) * U)   # and rises a little
    # A soft contact shadow: it widens and fades as the icon lifts.
    shadow = Image.new('RGBA', (W//S, H//S))
    small_icon = icon.getchannel('A').resize((max(1, icon.width//S), max(1, icon.height//S)))
    shade = 0.26 + 0.08 * h
    shadow.paste((0, 0, 0, 255), (cx//S - small_icon.width//2, icon_y - small_icon.height//2 + round((2 + h)*k)),
                 small_icon.point(lambda a: a*shade))
    image.alpha_composite(shadow.filter(ImageFilter.GaussianBlur((2 + h)*k)).resize((W, H), Image.BILINEAR))
    image.alpha_composite(icon, (cx-icon.width//2, cy-icon.height//2))
    if running:             # open right now: a small pill under the icon, like the taskbar
        draw = ImageDraw.Draw(image)
        pw = (4 + 6 * h) * U
        py = (icon_y + icon_size // 2) * S + 2*U
        draw.rounded_rectangle((W//2 - pw/2, py, W//2 + pw/2, py + 4*U), radius=2*U,
                               fill=_rgb(theme.txt3))
    if selected:      # check badge in the top-right corner
        r = 8*U
        bx, by = W - 12*U, 12*U
        draw = ImageDraw.Draw(image)
        draw.ellipse((bx-r, by-r, bx+r, by+r), fill=_rgb(theme.accent))
        draw.line([(bx-4*U, by), (bx-1*U, by+3*U), (bx+4*U, by-3*U)],
                  fill=(0, 0, 0) if sum(_rgb(theme.accent)) > 450 else (255, 255, 255), width=int(1.6*U), joint='curve')

    # Owned by the Tk root so tiles are reused across windows.
    final = image.reduce(S)
    if state == 'idle':
        _store_tile(app, key, final)
    photo = ImageTk.PhotoImage(final, master=master._root())
    _remember(tiles, key, photo)
    return photo


def _remember(tiles, key, photo):
    tiles[key] = photo
    while len(tiles) > _TILE_CACHE_MAX:
        tiles.popitem(last=False)


def _tile_file(app, key):
    import hashlib
    raw = repr(key) + _disk_key(app, 0)     # includes the app/icon file timestamps
    return os.path.join(_disk_folder(), 'tile-' + hashlib.sha1(raw.encode('utf-8', 'ignore')).hexdigest() + '.png')


def _stored_tile(app, key):
    try:
        with Image.open(_tile_file(app, key)) as stored:
            return stored.convert('RGBA')
    except OSError:
        return None


def _store_tile(app, key, image):
    try:
        os.makedirs(_disk_folder(), exist_ok=True)
        image.save(_tile_file(app, key), 'PNG')
    except OSError:
        pass


def fit_label(widget, text: str, font, max_width: int) -> str:
    """Trim to the width actually available, not a fixed character count."""
    measure = Font(widget, font).measure
    if measure(text) <= max_width:
        return text
    while text and measure(text.rstrip() + '…') > max_width:
        text = text[:-1]
    return text.rstrip() + '…'


class TileMotion:
    """Hover lift and launch bounce for a grid of tiles, one spring per tile.

    The widget registers each drawn tile with bind(idx, item, label, render)
    during its draw; hover() and bounce() then animate just those canvas items
    (no full redraw), so moving the pointer across a grid stays smooth."""

    def __init__(self, widget, hover_fill: str, rest_fill: str):
        self.widget = widget
        self.colors = (rest_fill, hover_fill)
        self.springs: dict = {}
        self.items: dict = {}
        self.painted: dict = {}
        self.tints: dict = {}        # idx -> lift -> (label colour, visible)
        self.hovered = None
        self._after = None
        self._last = 0.0

    def lift(self, idx) -> float:
        spring = self.springs.get(idx)
        return spring.value if spring else 0.0

    def clear(self) -> None:
        """Call at the start of every full draw."""
        self.items, self.painted, self.tints = {}, {}, {}

    def bind(self, idx, item, label, render, tint=None) -> None:
        """tint(lift) -> (colour, visible) styles the label; without it the label
        just gets brighter under the pointer."""
        self.items[idx] = (item, label, render)
        if tint:
            self.tints[idx] = tint
        self.painted[idx] = round(self.lift(idx), 2)

    def _spring(self, idx):
        from desktop_widgets.ui import motion
        if idx not in self.springs:
            self.springs[idx] = motion.Spring(0.0, stiffness=380, damping=0.8)
        return self.springs[idx]

    def hover(self, idx) -> None:
        self.hovered = idx
        for key, spring in self.springs.items():
            spring.target = 0.0
        if idx is not None:
            self._spring(idx).target = 1.0
        self._kick()

    def bounce(self, idx) -> None:
        """Pressed in, then springs back up with a little overshoot (launching)."""
        spring = self._spring(idx)
        spring.value, spring.velocity = -0.9, 14.0
        spring.target = 1.0 if idx == self.hovered else 0.0
        self._kick()

    def _kick(self) -> None:
        from desktop_widgets.ui import motion
        if not motion.enabled():
            for spring in self.springs.values():
                spring.snap(spring.target)
            self._paint()
            return
        if self._after is None:
            import time
            self._last = time.perf_counter()
            motion._fine_timer(True)
            self._after = self.widget.win.after(motion.FRAME_MS, self._frame)

    def _frame(self) -> None:
        import time, tkinter as tk
        from desktop_widgets.ui import motion
        self._after = None
        try:
            now = time.perf_counter()
            dt, self._last = min(0.05, now - self._last), now
            moving = [spring.step(dt) for spring in self.springs.values()]
            self._paint()
            if any(moving) and self.widget.win.winfo_exists():
                self._after = self.widget.win.after(motion.FRAME_MS, self._frame)
                return
        except tk.TclError:
            pass
        motion._fine_timer(False)
        # drop settled springs at rest so the dict stays small
        self.springs = {k: v for k, v in self.springs.items() if v.value or v.target}

    def _paint(self) -> None:
        cv = self.widget.cv
        for idx, (item, label, render) in list(self.items.items()):
            value = round(self.lift(idx), 2)
            if self.painted.get(idx) == value:
                continue
            self.painted[idx] = value
            try:
                if not cv.type(item):
                    continue
                photo = render(value)
                refs = cv.__dict__.setdefault('_lift_refs', {})
                refs[idx] = photo
                cv.itemconfigure(item, image=photo)
                if label and idx in self.tints:
                    fill, visible = self.tints[idx](value)
                    cv.itemconfigure(label, fill=fill, state='normal' if visible else 'hidden')
                elif label:
                    cv.itemconfigure(label, fill=self.colors[1] if value > 0.5 else self.colors[0])
            except Exception:
                pass
