"""
steam_widget.py — Your Steam games on the desktop.

Top: the games you played most recently, as big covers with when you last
played and your total hours. Below: your installed library as a grid of
covers (scroll for more). Double-click a cover to play. Everything comes from
Steam's own files on this PC (services/steam.py): no account or key needed.
"""
from __future__ import annotations

import os
from typing import TYPE_CHECKING

import tkinter as tk
from PIL import Image, ImageDraw, ImageFilter, ImageOps, ImageTk

import desktop_widgets.config as config
import desktop_widgets.theme as _th
from desktop_widgets.theme import HDR_H, TYPE
from desktop_widgets.services import steam
from desktop_widgets.ui.tiles import TileMotion
from desktop_widgets.widgets.base_widget import BaseWidget

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

W_FIXED = 380
SIDE = 18                        # left/right margin of the cover rows
HERO_H = 164                     # "Continue playing" banner
LIB_COLS, LIB_GAP = 4, 10
LIB_W = (W_FIXED - 2 * SIDE - (LIB_COLS - 1) * LIB_GAP) // LIB_COLS
LIB_H = round(LIB_W * 1.5)       # covers are 2:3, like Steam's library
RECENT_CAPTION = 20              # "Yesterday" under the recent covers
LABEL_H = 30                     # "Recently played" / "Library"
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


def cover_art(game: dict, w: int, h: int, theme) -> Image.Image:
    """The game's portrait cover at w x h (scale S). Falls back to the wide header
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
                image = image.filter(ImageFilter.GaussianBlur(10 * S))
            banner = ImageOps.contain(header, (size[0], size[1]), method=Image.Resampling.LANCZOS)
            image.paste(banner, (0, (size[1] - banner.height) // 2))
    if image is None:
        from desktop_widgets.theme import PIL_SEMI
        from PIL import ImageFont
        image = Image.new("RGB", size, theme.btn)
        try:
            font = ImageFont.truetype(PIL_SEMI, 11 * S)
        except OSError:
            font = ImageFont.load_default()
        words, line, lines = game["name"].split(), "", []
        for word in words:
            test = f"{line} {word}".strip()
            if font.getlength(test) > size[0] - 16 * S and line:
                lines.append(line)
                line = word
            else:
                line = test
        lines.append(line)
        d = ImageDraw.Draw(image)
        for i, text in enumerate(lines[:4]):
            d.text((size[0] // 2, size[1] // 2 + (i - len(lines[:4]) / 2 + 0.5) * 15 * S), text,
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


def _cover_parts(game: dict, w: int, h: int, theme):
    """Everything about a cover that doesn't change while it animates, made once:
    the rounded art (with a playtime pill) a little larger than needed, and the
    soft shadow at rest and lifted."""
    key = ("parts", game["appid"], w, h, theme.btn, game.get("minutes"))
    if key in _covers:
        return _covers[key]
    big = 1.08                                          # room for the hover zoom
    bw, bh = round(w * big * S), round(h * big * S)
    art = cover_art(game, w, h, theme).resize((bw, bh), Image.Resampling.LANCZOS).convert("RGBA")
    mask = Image.new("L", (bw, bh))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, bw - 1, bh - 1), radius=round(7 * big * S), fill=255)
    art.putalpha(mask)
    d = ImageDraw.Draw(art)
    d.rounded_rectangle((0, 0, bw - 1, bh - 1), radius=round(7 * big * S), outline=(255, 255, 255, 46), width=S)
    label = hours_text(game.get("minutes") or 0)
    if label:                                           # playtime pill, bottom left
        font = _font("segoeuib.ttf", round(9 * big * S))
        tw = font.getlength(label)
        px, py, ph = round(6 * big * S), bh - round(22 * big * S), round(16 * big * S)
        d.rounded_rectangle((px, py, px + tw + round(12 * big * S), py + ph), radius=ph // 2, fill=(10, 12, 18, 175))
        d.text((px + round(6 * big * S), py + ph / 2), label, font=font, fill=(255, 255, 255, 235), anchor="lm")
    art = art.resize((round(w * big), round(h * big)), Image.Resampling.LANCZOS)
    full = (w + 2 * PAD_SHADOW, h + 2 * PAD_SHADOW)
    shadows = []
    for h01 in (0.0, 1.0):
        shadow = Image.new("L", full)
        ImageDraw.Draw(shadow).rounded_rectangle(
            (PAD_SHADOW + 2, PAD_SHADOW + 3 + 3 * h01, PAD_SHADOW + w - 2, PAD_SHADOW + h + 2 + 3 * h01),
            radius=8, fill=round(90 + 50 * h01))
        shadows.append(shadow.filter(ImageFilter.GaussianBlur(3 + 2 * h01)))
    _covers[key] = (art, shadows, big)
    return _covers[key]


def cover_photo(master, game: dict, w: int, h: int, theme, lift: float = 0.0):
    """A finished cover tile: rounded, a hairline edge, the playtime, and a soft
    shadow that grows as the cover lifts toward you on hover (lift 0..1; below 0
    pressed in). Frames are cheap: resize the prepared art, blend two shadows."""
    lift = _quantize(lift)
    key = ("tile", id(master._root()), game["appid"], w, h, theme.btn, theme.bg, game.get("minutes"), lift)
    if key in _covers:
        return _covers[key]
    art, shadows, big = _cover_parts(game, w, h, theme)
    scale = 1 + 0.05 * lift
    aw, ah = round(w * scale), round(h * scale)
    art = art.resize((aw, ah), Image.Resampling.BICUBIC)
    full = (w + 2 * PAD_SHADOW, h + 2 * PAD_SHADOW)
    h01 = max(0.0, min(1.0, lift))
    tile = Image.new("RGBA", full, (0, 0, 0, 255))
    tile.putalpha(Image.blend(shadows[0], shadows[1], h01))
    tile.alpha_composite(art, ((full[0] - aw) // 2, (full[1] - ah) // 2 - round(3 * max(0.0, lift))))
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


def _hero_parts(game: dict, w: int, h: int, theme):
    """The banner's still parts, made once: the artwork (a little larger, for the
    hover zoom), the fades + logo + text layer, the Play button (normal and
    bright) and the rounded mask with its hairline edge."""
    from desktop_widgets.theme import mix, on_color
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
    pad = 16 * S
    logo_bottom = size[1] - 34 * S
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
        dark.putalpha(placed.getchannel("A").filter(ImageFilter.GaussianBlur(4 * S)).point(lambda v: v * 0.6))
        layer.alpha_composite(dark)
        layer.alpha_composite(placed)
    else:
        d.text((pad, logo_bottom), game["name"], font=_font("seguisb.ttf", 17 * S), fill=(255, 255, 255, 255),
               anchor="ls")
    d.text((pad, size[1] - 16 * S), steam.played_label(game) or "Ready to play",
           font=_font("segoeui.ttf", 10 * S), fill=(235, 238, 245, 215), anchor="ls")
    layer = layer.resize((w, h), Image.Resampling.LANCZOS)
    buttons = []
    for bright in (0.0, 1.0):
        r, B = 20 * S, 56 * S
        button = Image.new("RGBA", (B, B))
        bd = ImageDraw.Draw(button)
        c = B // 2
        bd.ellipse((c - r - 3 * S, c - r + S, c + r + 3 * S, c + r + 5 * S), fill=(0, 0, 0, 70))
        bd.ellipse((c - r, c - r, c + r, c + r), fill=mix(theme.accent, "#ffffff", 0.18 * bright))
        tri = 7 * S
        bd.polygon([(c - tri * 0.7, c - tri), (c - tri * 0.7, c + tri), (c + tri, c)], fill=on_color(theme.accent))
        buttons.append(button.resize((B // S, B // S), Image.Resampling.LANCZOS))
    mask = Image.new("L", size)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius=10 * S, fill=255)
    edge = Image.new("RGBA", size)
    ImageDraw.Draw(edge).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius=10 * S,
                                           outline=(255, 255, 255, 40), width=S)
    parts = (art, layer, buttons, mask.resize((w, h), Image.Resampling.LANCZOS),
             edge.resize((w, h), Image.Resampling.LANCZOS))
    _covers[key] = parts
    return parts


def hero_photo(master, game: dict, w: int, h: int, theme, lift: float = 0.0):
    """The "Continue playing" banner: the game's wide artwork, its logo, when you
    played and your hours over a soft dark fade, and a round Play button.
    lift (hover) zooms the art in a touch and brightens the button."""
    lift = max(0.0, min(1.0, _quantize(lift)))
    key = ("hero", id(master._root()), game["appid"], w, h, theme.accent, theme.bg,
           game.get("minutes"), game.get("last_played"), lift)
    if key in _covers:
        return _covers[key]
    art, layer, buttons, mask, edge = _hero_parts(game, w, h, theme)
    zoom = 1 + 0.04 * lift
    zw, zh = round(w * zoom), round(h * zoom)
    image = art.resize((zw, zh), Image.Resampling.BICUBIC)
    image = image.crop(((zw - w) // 2, (zh - h) // 2, (zw - w) // 2 + w, (zh - h) // 2 + h)).convert("RGBA")
    image.alpha_composite(layer)
    button = Image.blend(buttons[0], buttons[1], lift) if lift else buttons[0]
    image.alpha_composite(button, (w - 34 - button.width // 2, h - 32 - button.height // 2))
    image.putalpha(mask)
    image.alpha_composite(edge)
    photo = ImageTk.PhotoImage(image, master=master._root())
    if len(_covers) > 900:
        _covers.clear()
    _covers[key] = photo
    return photo


class SteamWidget(BaseWidget):
    MIN_W = MAX_W = W_FIXED
    MIN_H = HDR_H + 120
    MAX_H = 1200

    def __init__(self, mgr: "Manager") -> None:
        self._spots: list[dict] = []
        self._motion = None
        self._hov = None
        self._games: list[dict] = []
        self._stamp = None
        self._found = steam.steam_path() is not None
        self._lib_offset = 0
        self._reload()
        super().__init__(mgr)
        blk = self._home_block()
        self.place(x=blk.get("x", 120), y=blk.get("y", 120), w=W_FIXED, h=self._natural_h,
                   collapsed=blk.get("collapsed", False))
        self.cv.bind("<Double-Button-1>", self._dbl)
        self.cv.bind("<Button-3>", self._right_click)
        self.cv.bind("<Leave>", self._on_leave, add="+")
        self.cv.bind("<MouseWheel>", self._wheel)
        self.win.after(WATCH_MS, self._watch)

    # ── Data ───────────────────────────────────────────────

    def _home_block(self):
        return self.mgr.data.setdefault("steam", {})

    def _theme(self):
        return config.get_theme(self.mgr.data, self._home_block().get("theme_override"))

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
            self.redraw()
        self.win.after(WATCH_MS, self._watch)

    # ── Layout ─────────────────────────────────────────────

    @property
    def rows(self) -> int:
        return max(1, min(6, self._home_block().get("rows", 1)))

    @property
    def hero_game(self):
        recent = self.recent
        return recent[0] if recent else None

    @property
    def more_recent(self) -> list[dict]:
        return steam.recently_played(self._games, 5)[1:]

    @property
    def _recent_top(self) -> int:
        top = HDR_H + 2
        if self.hero_game:
            top += HERO_H + 6
        return top + LABEL_H

    @property
    def _library_top(self) -> int:
        top = self._recent_top
        if self.more_recent:
            top += LIB_H + RECENT_CAPTION + 6
        else:
            top -= LABEL_H
        return top + LABEL_H

    @property
    def _natural_h(self) -> int:
        if not self._found or not self._games:
            return HDR_H + 190
        return self._library_top + self.rows * (LIB_H + LIB_GAP) + _th.PAD - LIB_GAP + 4

    def _on_resize_extra(self, nw: int, nh: int) -> None:
        rows = round((nh - self._library_top - _th.PAD + LIB_GAP) / (LIB_H + LIB_GAP))
        self._home_block()["rows"] = max(1, min(6, rows))

    def _save_geometry(self) -> None:
        blk = self._home_block()
        blk["x"], blk["y"] = self._win_x(), self._win_y()
        config.save(self.mgr.data)

    def _notify_collapse_change(self) -> None:
        self._home_block()["collapsed"] = self._collapsed
        config.save(self.mgr.data)

    def rect(self):
        return (self._win_x(), self._win_y(), self.W, self.H)

    # ── Draw ───────────────────────────────────────────────

    def _draw(self) -> None:
        self._spots = []
        t = self._theme()
        count = len(self._games)
        self.paint_header("Steam", meta=f"{count} game{'s' if count != 1 else ''}" if count else "")
        if self._collapsed:
            return
        if not self._found:
            self.paint_empty("steam", "Steam not found", "Install Steam and sign in once to see your games here.")
            return
        if not self._games:
            self.paint_empty("steam", "No games installed", "Games you install in Steam show up here.")
            return
        if self._motion is None:
            self._motion = TileMotion(self, t.txt, t.txt2)
        self._motion.clear()
        caption = TYPE["caption"]

        hero = self.hero_game
        if hero:
            hx, hy, hw = SIDE - 4, HDR_H + 2, W_FIXED - 2 * (SIDE - 4)
            def render_hero(value, game=hero):
                return hero_photo(self.cv, game, hw, HERO_H, t, value)
            item = self.cv.create_image(hx, hy, image=render_hero(self._motion.lift("hero")), anchor="nw")
            self._motion.bind("hero", item, None, render_hero)
            self._spots.append({"x1": hx, "y1": hy, "x2": hx + hw, "y2": hy + HERO_H, "key": "hero", "game": hero})
            # The round Play button starts the game with one click.
            self._play_spot = (hx + hw - 34 - 22, hy + HERO_H - 32 - 22, hx + hw - 34 + 22, hy + HERO_H - 32 + 22, hero)
        else:
            self._play_spot = None
        more = self.more_recent
        if more:
            top = self._recent_top
            self.cv.create_text(SIDE, top - LABEL_H // 2 + 2, text="Recently played", anchor="w",
                                fill=t.txt2, font=caption)
            for i, game in enumerate(more):
                x = SIDE + i * (LIB_W + LIB_GAP)
                self._cover(f"r{i}", game, x, top, LIB_W, LIB_H, t)
                label = steam.played_label(game).split(" · ")[0]
                self.cv.create_text(x + LIB_W // 2, top + LIB_H + 11, text=label, fill=t.txt3, font=caption)

        top = self._library_top
        self.cv.create_text(SIDE, top - LABEL_H // 2 + 2, text="Library", anchor="w", fill=t.txt2, font=caption)
        library = self.library
        total_rows = -(-len(library) // LIB_COLS)
        self._lib_offset = max(0, min(self._lib_offset, total_rows - self.rows))
        start = self._lib_offset * LIB_COLS
        for n, game in enumerate(library[start:start + self.rows * LIB_COLS]):
            col, row = n % LIB_COLS, n // LIB_COLS
            x = SIDE + col * (LIB_W + LIB_GAP)
            y = top + row * (LIB_H + LIB_GAP)
            self._cover(f"l{start + n}", game, x, y, LIB_W, LIB_H, t)
        if total_rows > self.rows:
            more = "Scroll for more" if self._lib_offset == 0 else f"Row {self._lib_offset + 1} of {total_rows}"
            self.cv.create_text(W_FIXED - SIDE, top - LABEL_H // 2 + 2, text=more,
                                anchor="e", fill=t.txt3, font=caption)

    def _cover(self, key, game, x, y, w, h, t) -> None:
        lift = self._motion.lift(key)

        def render(value, game=game, w=w, h=h):
            return cover_photo(self.cv, game, w, h, t, value)
        item = self.cv.create_image(x - PAD_SHADOW, y - PAD_SHADOW, image=render(lift), anchor="nw")
        self._motion.bind(key, item, None, render)
        self._spots.append({"x1": x, "y1": y, "x2": x + w, "y2": y + h, "key": key, "game": game})

    # ── Pointer ────────────────────────────────────────────

    def _hit(self, x, y):
        return next((s for s in self._spots if s["x1"] <= x <= s["x2"] and s["y1"] <= y <= s["y2"]), None)

    def _on_cursor(self, e) -> None:
        super()._on_cursor(e)
        if self._mode:
            return
        spot = self._hit(e.x, e.y)
        key = spot["key"] if spot else None
        if spot and not self._edge(e.x, e.y):
            self.cv.config(cursor="hand2")
        if key != self._hov:
            self._hov = key
            if self._motion is not None:
                self._motion.hover(key)

    def _on_leave(self, _e=None) -> None:
        if self._hov is not None and self._motion is not None:
            self._hov = None
            self._motion.hover(None)

    def _wheel(self, e):
        if self._collapsed or self._mode or not e.delta:
            return None
        before = self._lib_offset
        self._lib_offset = max(0, self._lib_offset + (-1 if e.delta > 0 else 1))
        self.redraw()
        if self._lib_offset != before and self._motion is not None:
            self._motion.springs.clear()
        return "break"

    def _on_press_extra(self, e) -> None:
        spot = getattr(self, "_play_spot", None)
        self._pending_play = None
        if spot and spot[0] <= e.x <= spot[2] and spot[1] <= e.y <= spot[3] and not self._collapsed:
            self._pending_play = spot[4]
            self._mode = ""                       # a click on Play, not a drag

    def _on_release_extra(self, e) -> None:
        game = getattr(self, "_pending_play", None)
        self._pending_play = None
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

    def _right_click(self, e) -> None:
        spot = self._hit(e.x, e.y)
        m = self.mgr._menu()
        if spot:
            game = spot["game"]
            m.add_command(label=f"Play {game['name']}", command=lambda: self.play(game, spot["key"]))
            m.add_command(label="Show in Steam",
                          command=lambda: os.startfile(f"steam://nav/games/details/{game['appid']}"))
            m.add_command(label="Store page", command=lambda: os.startfile(f"steam://store/{game['appid']}"))
            m.add_separator()
        m.add_command(label="Refresh", command=lambda: (self._reload(), self.redraw()))
        m.add_command(label="Remove widget", command=self.mgr.remove_steam)
        m.add_separator()
        m.add_command(label="⚙  Settings", command=self.mgr.open_settings)
        self.mgr.root.focus_force()
        m.tk_popup(e.x_root, e.y_root)
