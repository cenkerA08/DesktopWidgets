"""
steam_widget.py — Your Steam games on the desktop.

The game you played last as a banner with a Play button. Below it the four
before that (Recent), your whole installed library as well (Library), or
nothing (Banner). Everything comes from Steam's own files on this PC
(services/steam.py): no account or key needed.
"""
from __future__ import annotations

import os
from typing import TYPE_CHECKING

from desktop_widgets.ui import scaled as tk
from PIL import Image, ImageDraw, ImageFilter, ImageOps, ImageTk

import desktop_widgets.theme as _th
from desktop_widgets.services import steam
from desktop_widgets.ui.tiles import TileMotion
from desktop_widgets.widgets.base_widget import BaseWidget

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

W_FIXED = _th.units_w(2)
SIDE = 14                        # the space around the contents
GAP = 10
HERO_H = 150                     # the banner
LIB_COLS = 4
LIB_W = (W_FIXED - 2 * SIDE - (LIB_COLS - 1) * GAP) // LIB_COLS
LIB_H = round(LIB_W * 1.5)       # covers are 2:3, like Steam's library
PAD_SHADOW = 8                   # room around a cover for its shadow and the hover lift
WATCH_MS = 10_000                # how often Steam's files are checked for changes
S = 3                            # supersampling for the covers

_covers: dict = {}


def _load(path: str, size: tuple) -> Image.Image | None:
    try:
        with Image.open(path) as source:
            source.draft("RGB", (size[0] * 2, size[1] * 2))
            return source.convert("RGB")
    except Exception:
        return None


def cover_art(game: dict, w: int, h: int, theme, k: float = 1.0) -> Image.Image:
    """The game's portrait cover at w x h pixels (times S; k is the screen's scale). Falls back to the wide header
    on its blurred hero art, then to a plain card with the game's name."""
    key = ("art", game["appid"], w, h, theme.btn)
    if key in _covers:
        return _covers[key]
    size = (w * S, h * S)
    found = steam.art(game["appid"])
    image = None
    if "portrait" in found:
        picture = _load(found["portrait"], size)
        if picture is not None:
            image = ImageOps.fit(picture, size, method=Image.Resampling.LANCZOS)
    if image is None and "header" in found:
        header = _load(found["header"], size)
        back = _load(found.get("hero_blur") or found.get("hero") or found["header"], size)
        if header is not None:
            image = ImageOps.fit(back or header, size, method=Image.Resampling.LANCZOS)
            if back is None or "hero_blur" not in found:
                image = image.filter(ImageFilter.GaussianBlur(10 * S * k))
            banner = ImageOps.contain(header, (size[0], size[1]), method=Image.Resampling.LANCZOS)
            image.paste(banner, (0, (size[1] - banner.height) // 2))
    if image is None:
        from desktop_widgets.theme import PIL_SEMI
        from PIL import ImageFont
        image = Image.new("RGB", size, theme.btn)
        try:
            font = ImageFont.truetype(PIL_SEMI, round(11 * S * k))
        except OSError:
            font = ImageFont.load_default()
        words, line, lines = game["name"].split(), "", []
        for word in words:
            test = f"{line} {word}".strip()
            if font.getlength(test) > size[0] - 16 * S * k and line:
                lines.append(line)
                line = word
            else:
                line = test
        lines.append(line)
        d = ImageDraw.Draw(image)
        for i, text in enumerate(lines[:4]):
            d.text((size[0] // 2, size[1] // 2 + (i - len(lines[:4]) / 2 + 0.5) * 15 * S * k), text,
                   fill=theme.txt, font=font, anchor="mm")
    # Never exactly the window's see-through key colour (#010203): that pixel would be a hole.
    image = image.point(lambda v: v if v > 3 else 4)
    _covers[key] = image
    return image


def hours_text(minutes: int) -> str:
    if not minutes:
        return ""
    return f"{minutes // 60:,} h".replace(",", ".") if minutes >= 60 else f"{minutes} min"


def _quantize(lift: float) -> float:
    """Hover frames in 10% steps: smooth to the eye, and each is made only once."""
    return round(max(-1.0, min(1.4, lift)) * 10) / 10


def _cover_parts(game: dict, w: int, h: int, theme, k: float):
    """Everything about a cover that doesn't change while it animates, made once:
    the rounded art (with a playtime pill) a little larger than needed, and the
    soft shadow at rest and lifted."""
    key = ("parts", game["appid"], w, h, theme.btn, game.get("minutes"))
    if key in _covers:
        return _covers[key]
    big = 1.08                                          # room for the hover zoom
    U, pad = S * k, round(PAD_SHADOW * k)               # U: a design unit in the large drawing
    bw, bh = round(w * big * S), round(h * big * S)
    art = cover_art(game, w, h, theme, k).resize((bw, bh), Image.Resampling.LANCZOS).convert("RGBA")
    mask = Image.new("L", (bw, bh))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, bw - 1, bh - 1), radius=round(9 * big * U), fill=255)
    art.putalpha(mask)
    d = ImageDraw.Draw(art)
    d.rounded_rectangle((0, 0, bw - 1, bh - 1), radius=round(9 * big * U), outline=(255, 255, 255, 46), width=round(U))
    label = hours_text(game.get("minutes") or 0)
    if label:                                           # playtime pill, bottom left
        font = _font("segoeuib.ttf", round(9 * big * U))
        tw = font.getlength(label)
        px, py, ph = round(6 * big * U), bh - round(22 * big * U), round(16 * big * U)
        d.rounded_rectangle((px, py, px + tw + round(12 * big * U), py + ph), radius=ph // 2, fill=(10, 12, 18, 175))
        d.text((px + round(6 * big * U), py + ph / 2), label, font=font, fill=(255, 255, 255, 235), anchor="lm")
    art = art.resize((round(w * big), round(h * big)), Image.Resampling.LANCZOS)
    full = (w + 2 * pad, h + 2 * pad)
    shadows = []
    for h01 in (0.0, 1.0):
        shadow = Image.new("L", full)
        ImageDraw.Draw(shadow).rounded_rectangle(
            (pad + 2 * k, pad + (3 + 3 * h01) * k, pad + w - 2 * k, pad + h + (2 + 3 * h01) * k),
            radius=8 * k, fill=round(90 + 50 * h01))
        shadows.append(shadow.filter(ImageFilter.GaussianBlur((3 + 2 * h01) * k)))
    _covers[key] = (art, shadows, big)
    return _covers[key]


def cover_photo(master, game: dict, w: int, h: int, theme, lift: float = 0.0):
    """A finished cover tile: rounded, a hairline edge, the playtime, and a soft
    shadow that grows as the cover lifts toward you on hover (lift 0..1; below 0
    pressed in). Frames are cheap: resize the prepared art, blend two shadows."""
    lift, k = _quantize(lift), tk.scale_of(master)
    w, h, pad = round(w * k), round(h * k), round(PAD_SHADOW * k)
    key = ("tile", id(master._root()), game["appid"], w, h, theme.btn, theme.bg, game.get("minutes"), lift)
    if key in _covers:
        return _covers[key]
    art, shadows, big = _cover_parts(game, w, h, theme, k)
    scale = 1 + 0.05 * lift
    aw, ah = round(w * scale), round(h * scale)
    art = art.resize((aw, ah), Image.Resampling.BICUBIC)
    full = (w + 2 * pad, h + 2 * pad)
    h01 = max(0.0, min(1.0, lift))
    tile = Image.new("RGBA", full, (0, 0, 0, 255))
    tile.putalpha(Image.blend(shadows[0], shadows[1], h01))
    tile.alpha_composite(art, ((full[0] - aw) // 2, (full[1] - ah) // 2 - round(3 * k * max(0.0, lift))))
    photo = ImageTk.PhotoImage(tile, master=master._root())
    if len(_covers) > 900:
        _covers.clear()
    _covers[key] = photo
    return photo


def _font(name, size):
    from PIL import ImageFont
    for candidate in (name, "segoeui.ttf"):
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _hero_parts(game: dict, w: int, h: int, theme, k: float):
    """The banner's still parts, made once: the artwork (a little larger, for the
    hover zoom), the fades + logo + text layer, the Play button (normal and
    bright) and the rounded mask with its hairline edge."""
    key = ("hero-parts", game["appid"], w, h, theme.accent, theme.btn, game.get("minutes"), game.get("last_played"))
    if key in _covers:
        return _covers[key]
    size = (w * S, h * S)
    found = steam.art(game["appid"])
    art = None
    for kind in ("hero", "header", "hero_blur", "portrait"):
        if kind in found:
            art = _load(found[kind], (size[0] * 2, size[1] * 2))
            if art is not None:
                break
    zoom_max = 1.04
    big = (round(w * zoom_max), round(h * zoom_max))
    if art is not None:
        art = ImageOps.fit(art, big, method=Image.Resampling.LANCZOS, centering=(0.5, 0.35))
    else:
        art = Image.new("RGB", big, theme.btn)
    layer = Image.new("RGBA", size)
    fade = Image.new("L", (1, 256))
    for y in range(256):
        fade.putpixel((0, y), round(215 * max(0.0, (y / 255 - 0.3) / 0.7) ** 1.4))
    shade = Image.new("RGBA", size, (8, 10, 16, 255))
    shade.putalpha(fade.resize(size))
    layer.alpha_composite(shade)
    side = Image.new("L", (256, 1))
    for x in range(256):
        side.putpixel((x, 0), round(110 * max(0.0, 1 - x / 150)))
    shade = Image.new("RGBA", size, (8, 10, 16, 255))
    shade.putalpha(side.resize(size))
    layer.alpha_composite(shade)
    d = ImageDraw.Draw(layer)
    U = S * k                               # a design unit in the large drawing
    pad = round(16 * U)
    logo_bottom = round(size[1] - 34 * U)
    logo = None
    if "logo" in found:
        try:
            with Image.open(found["logo"]) as source:
                logo = source.convert("RGBA")
        except Exception:
            logo = None
    if logo is not None and logo.getbbox():
        logo = logo.crop(logo.getbbox())
        logo = ImageOps.contain(logo, (round(size[0] * 0.5), round(size[1] * 0.36)), method=Image.Resampling.LANCZOS)
        placed = Image.new("RGBA", size)
        placed.alpha_composite(logo, (pad, logo_bottom - logo.height))
        dark = Image.new("RGBA", size, (0, 0, 0, 255))
        dark.putalpha(placed.getchannel("A").filter(ImageFilter.GaussianBlur(4 * U)).point(lambda v: v * 0.6))
        layer.alpha_composite(dark)
        layer.alpha_composite(placed)
    else:
        d.text((pad, logo_bottom), game["name"], font=_font("seguisb.ttf", round(17 * U)), fill=(255, 255, 255, 255),
               anchor="ls")
    d.text((pad, size[1] - 16 * U), steam.played_label(game) or "Ready to play",
           font=_font("segoeui.ttf", round(10 * U)), fill=(235, 238, 245, 215), anchor="ls")
    layer = layer.resize((w, h), Image.Resampling.LANCZOS)
    buttons = []
    for bright in (0.0, 1.0):
        r, B = 20 * U, round(56 * k) * S
        button = Image.new("RGBA", (B, B))
        bd = ImageDraw.Draw(button)
        c = B // 2
        bd.ellipse((c - r - 3 * U, c - r + U, c + r + 3 * U, c + r + 5 * U), fill=(0, 0, 0, 70))
        bd.ellipse((c - r, c - r, c + r, c + r), fill="#ffffff" if bright else "#eceef2")
        tri = 7 * U
        bd.polygon([(c - tri * 0.7, c - tri), (c - tri * 0.7, c + tri), (c + tri, c)], fill="#111318")
        buttons.append(button.resize((B // S, B // S), Image.Resampling.LANCZOS))
    mask = Image.new("L", size)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius=round(12 * U), fill=255)
    edge = Image.new("RGBA", size)
    ImageDraw.Draw(edge).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius=round(12 * U),
                                           outline=(255, 255, 255, 40), width=round(U))
    parts = (art, layer, buttons, mask.resize((w, h), Image.Resampling.LANCZOS),
             edge.resize((w, h), Image.Resampling.LANCZOS))
    _covers[key] = parts
    return parts


def hero_image(game: dict, w: int, h: int, theme, lift: float = 0.0, k: float = 1.0) -> Image.Image:
    """The banner: the game's wide artwork, its logo, when you played and your
    hours over a soft dark fade, and a round Play button. lift (hover) zooms
    the art in a touch and brightens the button. w and h in design units."""
    w, h = round(w * k), round(h * k)
    art, layer, buttons, mask, edge = _hero_parts(game, w, h, theme, k)
    zoom = 1 + 0.04 * lift
    zw, zh = round(w * zoom), round(h * zoom)
    image = art.resize((zw, zh), Image.Resampling.BICUBIC)
    image = image.crop(((zw - w) // 2, (zh - h) // 2, (zw - w) // 2 + w, (zh - h) // 2 + h)).convert("RGBA")
    image.alpha_composite(layer)
    button = Image.blend(buttons[0], buttons[1], lift) if lift else buttons[0]
    image.alpha_composite(button, (w - round(34 * k) - button.width // 2, h - round(32 * k) - button.height // 2))
    image.putalpha(mask)
    image.alpha_composite(edge)
    return image


def hero_photo(master, game: dict, w: int, h: int, theme, lift: float = 0.0):
    lift, k = max(0.0, min(1.0, _quantize(lift))), tk.scale_of(master)
    key = ("hero", id(master._root()), game["appid"], w, h, k, theme.accent, theme.bg,
           game.get("minutes"), game.get("last_played"), lift)
    if key not in _covers:
        if len(_covers) > 900:
            _covers.clear()
        _covers[key] = ImageTk.PhotoImage(hero_image(game, w, h, theme, lift, k), master=master._root())
    return _covers[key]


class SteamWidget(BaseWidget):
    KIND = "steam"

    def __init__(self, mgr: "Manager") -> None:
        self._motion = None
        self._hov = None
        self._games: list[dict] = []
        self._stamp = None
        self._found = steam.steam_path() is not None
        self._pending_play = self._play_spot = None
        self._reload()
        super().__init__(mgr)
        blk = self._home_block()
        self.place(blk.get("x", 120), blk.get("y", 120))
        self.cv.bind("<Double-Button-1>", self._dbl)
        self.win.after(WATCH_MS, self._watch)

    # ── Data ───────────────────────────────────────────────

    def _home_block(self):
        return self.mgr.data.setdefault("steam", {})

    @property
    def style(self) -> str:
        """"recent", "library" or "banner"."""
        return self._home_block().get("layout", "recent")

    @property
    def RESIZE_H(self):
        return self.style == "library" and bool(self._games)

    def _reload(self) -> None:
        self._stamp = steam.stamp()
        self._games = steam.games()

    @property
    def recent(self) -> list[dict]:
        return steam.recently_played(self._games, 5)

    @property
    def library(self) -> list[dict]:
        return sorted(self._games, key=lambda g: g["name"].casefold())

    def _watch(self) -> None:
        """New installs, uninstalls and play sessions show up by themselves."""
        try:
            if not self.win.winfo_exists():
                return
        except tk.TclError:
            return
        stamp = steam.stamp()
        if stamp != self._stamp and not self._mode:
            self._reload()
            if self._motion is not None:
                self._motion.springs.clear()
            self._refresh_size()
            self.redraw()
        self.win.after(WATCH_MS, self._watch)

    # ── Layout ─────────────────────────────────────────────

    @property
    def rows(self) -> int:
        return max(1, min(6, self._home_block().get("rows", 2)))

    @property
    def hero_game(self):
        """The last game played; without one, the first of the library."""
        return (self.recent or self.library or [None])[0]

    @property
    def more_recent(self) -> list[dict]:
        """Up to four more: games played before that, then others you have."""
        hero = self.hero_game
        more = [g for g in self.recent if g is not hero]
        more += [g for g in self.library if g is not hero and g not in more]
        return more[:LIB_COLS]

    @property
    def _covers_top(self) -> int:
        return SIDE + HERO_H + GAP + 2

    @property
    def _library_top(self) -> int:
        return self._covers_top + LIB_H + GAP

    @property
    def _natural_h(self) -> int:
        if not self._games:
            return 150
        if self.style == "banner":
            return HERO_H + 2 * SIDE
        if self.style == "library":
            return self._library_top + self.rows * (LIB_H + GAP) - GAP + SIDE
        return self._covers_top + (LIB_H if self.more_recent else -GAP - 2) + SIDE

    def _set_height(self, height: int) -> None:
        self._home_block()["rows"] = max(1, min(6, round((height - self._library_top) / (LIB_H + GAP))))

    # ── Draw ───────────────────────────────────────────────

    def _draw(self) -> None:
        t = self._theme()
        self._play_spot = None
        if not self._found:
            self.paint_empty("game", "Steam not found", "Install Steam and sign in once to see your games here.")
            return
        if not self._games:
            self.paint_empty("game", "No games installed", "Games you install in Steam show up here.")
            return
        if self._motion is None:
            self._motion = TileMotion(self, t.txt, t.txt2)
        self._motion.clear()
        hero = self.hero_game
        x, y, w = SIDE, SIDE, W_FIXED - 2 * SIDE

        def render_hero(value, game=hero):
            return hero_photo(self.cv, game, w, HERO_H, t, value)
        item = self.cv.create_image(x, y, image=render_hero(self._motion.lift("hero")), anchor="nw")
        self._motion.bind("hero", item, None, render_hero)
        self._spot("hero", hero, x, y, w, HERO_H)
        # The round Play button starts the game with one click.
        cx, cy = x + w - 34, y + HERO_H - 32
        self._play_spot = (cx - 22, cy - 22, cx + 22, cy + 22, hero)
        if self.style == "banner":
            return
        for i, game in enumerate(self.more_recent):
            self._cover(f"r{i}", game, SIDE + i * (LIB_W + GAP), self._covers_top, LIB_W, LIB_H, t)
        if self.style != "library":
            return
        library, top = self.library, self._library_top
        offset = self._scroll_rows(-(-len(library) // LIB_COLS), self.rows, top)
        first = offset * LIB_COLS
        for n, game in enumerate(library[first:first + self.rows * LIB_COLS]):
            self._cover(f"l{first + n}", game, SIDE + n % LIB_COLS * (LIB_W + GAP),
                        top + n // LIB_COLS * (LIB_H + GAP), LIB_W, LIB_H, t)

    def _spot(self, key, game, x, y, w, h) -> None:
        self._spots.append({"x1": x, "y1": y, "x2": x + w, "y2": y + h, "key": key, "game": game,
                            "right": lambda: self._game_menu(game, key)})

    def _cover(self, key, game, x, y, w, h, t) -> None:
        lift = self._motion.lift(key)

        def render(value, game=game, w=w, h=h):
            return cover_photo(self.cv, game, w, h, t, value)
        item = self.cv.create_image(x - PAD_SHADOW, y - PAD_SHADOW, image=render(lift), anchor="nw")
        self._motion.bind(key, item, None, render)
        self._spot(key, game, x, y, w, h)

    # ── Pointer ────────────────────────────────────────────

    def _on_cursor(self, e) -> None:
        if self._mode:
            return
        super()._on_cursor(e)
        key = (self._hit(e.x, e.y) or {}).get("key")
        if key != self._hov:
            self._hov = key
            if self._motion is not None:
                self._motion.hover(key)

    def _on_leave(self, _e=None) -> None:
        if self._hov is not None and self._motion is not None:
            self._hov = None
            self._motion.hover(None)

    def _on_press_extra(self, e) -> None:
        spot = self._play_spot
        self._pending_play = None
        if spot and spot[0] <= e.x <= spot[2] and spot[1] <= e.y <= spot[3]:
            self._pending_play = spot[4]
        elif not self._mode:
            self._mode = "drag"                   # covers fill the widget: they move it as well

    def _on_release_extra(self, e) -> None:
        game, self._pending_play = self._pending_play, None
        if game is not None and not self._moved:
            self.play(game, "hero")

    def _dbl(self, e) -> None:
        spot = self._hit(e.x, e.y)
        if spot:
            self.play(spot["game"], spot["key"])

    def play(self, game, key=None) -> None:
        if key is not None and self._motion is not None:
            self._motion.bounce(key)
        try:
            os.startfile(steam.launch_url(game["appid"]))
        except OSError:
            pass

    def _game_menu(self, game, key) -> None:
        self.mgr.popup([
            (f"Play {game['name']}", "play", lambda: self.play(game, key)),
            ("Show in Steam", "game", lambda: os.startfile(f"steam://nav/games/details/{game['appid']}")),
            ("Store page", "link", lambda: os.startfile(f"steam://store/{game['appid']}")),
            None, *self.mgr.widget_menu_items(self)])
