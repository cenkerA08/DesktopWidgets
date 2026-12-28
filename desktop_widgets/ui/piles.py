"""piles.py — The pictures of the Collections type (widgets/piles_widget.py).

Closed: every group is a small pile of covers. Open: the game played last as a
large picture with a button, the others in a row below it. A Scene draws both,
and everything in between, onto a piece of glass. It knows nothing of windows,
so Add widget uses it for its preview too. Sizes are in design units, times k.
"""
from __future__ import annotations

import math
import os
from collections import OrderedDict

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

from desktop_widgets import theme as th
from desktop_widgets.services import steam
from desktop_widgets.theme import PAD, is_light
from desktop_widgets.ui.tiles import _rgb, icon_image

GAP = 8
TILE_H = 139                # a pile
FOOT = 38                   # its name, below the covers
MIN_H = 2 * TILE_H + GAP + 2 * PAD
HEAD = 44                   # open: back, and the name
COVER_W, COVER_H = 58, 87   # open: the row of covers
COVER_GAP = 7
SHADE = 6                   # room around a cover for its shadow
DARK = 0.3                  # the covers at the back of a pile
#        turn, right, down: the front one, then the two behind it
POSES = ((0, 0, 0), (9, -0.66, 0.09), (-9, 0.66, 0.09))


class _Cache(OrderedDict):
    """The pictures that were used last."""

    def __init__(self, most):
        super().__init__()
        self.most = most

    def get_or(self, key, make):
        if key in self:
            self.move_to_end(key)
            return self[key]
        self[key] = value = make()
        while len(self) > self.most:
            self.popitem(last=False)
        return value


_art, _texts = _Cache(260), _Cache(300)


# ── What there is to show ──────────────────────────────────

def appid(app: dict) -> str:
    """The Steam number of a game; "" for everything else."""
    mark, link = "steam://rungameid/", (app.get("launch") or app.get("path") or "")
    return link[len(mark):].strip("/") if link.lower().startswith(mark) else ""


def own_picture(app: dict) -> str:
    """A picture chosen with Edit name and icon, when it is shaped like a cover."""
    path = app.get("icon_path") or ""
    if "own_icon" not in app or os.path.splitext(path)[1].lower() not in (".png", ".jpg", ".jpeg", ".webp"):
        return ""
    try:
        with Image.open(path) as image:
            return path if image.height >= image.width * 1.2 else ""
    except OSError:
        return ""


def order(apps: list, played) -> list[int]:
    """App indexes, the one played last first; the rest as they were arranged."""
    return sorted(range(len(apps)), key=lambda i: -played(apps[i]).get("last_played", 0))


def layout(count: int, units: int) -> list[int]:
    """How many piles there are in every row; the last row may have fewer,
    which are wider. Always two rows or more, so a pile is never very tall."""
    if count < 2:
        return [1]
    cols = max(1, min(units, math.ceil(count / 2)))
    return [min(cols, count - i) for i in range(0, count, cols)]


def height(count: int, units: int) -> int:
    rows = len(layout(count, units))
    return max(MIN_H, rows * TILE_H + (rows - 1) * GAP + 2 * PAD)


def _open(path: str, size) -> Image.Image | None:
    try:
        with Image.open(path) as source:
            source.draft("RGB", (size[0] * 2, size[1] * 2))
            return ImageOps.fit(source.convert("RGB"), size, Image.Resampling.LANCZOS)
    except (OSError, ValueError):
        return None


def _solid(image: Image.Image) -> Image.Image:
    """Never exactly the window's see-through colour (#010203): that would be a hole."""
    return image.point(lambda v: v if v > 3 else 4)


def _icon_card(app, w, h, t, k, name=True, at=None) -> Image.Image:
    """For what has no cover: its icon on a card in the icon's own colours."""
    icon = icon_image(app, 96, t.accent).convert("RGBA")
    back = Image.new("RGBA", icon.size, "#1e2229")
    back.alpha_composite(icon)
    back = back.convert("RGB").resize((8, 8), Image.Resampling.BOX).resize((w, h), Image.Resampling.BICUBIC)
    back = ImageEnhance.Brightness(back.filter(ImageFilter.GaussianBlur(max(w, h) / 6))).enhance(0.5)
    size = round(min(w * 0.6, h * 0.5))
    icon = icon.resize((size, size), Image.Resampling.LANCZOS)
    x, y = at or ((w - size) // 2, round((h - size) * (0.36 if name else 0.5)))
    back.paste(icon, (x, y), icon)
    if name:
        text = _text(app["name"], 9.5 * k, "#ffffff", room=w - 8 * k)
        back.paste(text, ((w - text.width) // 2, round(h - 13 * k - text.height / 2)), text)
    return back


def cover(app: dict, w: int, h: int, t, k: float, name=True) -> Image.Image:
    """The cover of a game (RGB, w x h pixels); name: write it on cards with an icon."""
    def make():
        own, game = own_picture(app), appid(app)
        art = steam.art(game) if game and not own else {}
        path = own or art.get("portrait")
        image = _open(path, (w, h)) if path else None
        if image is None and "header" in art:           # wide: whole, on a blurred copy
            image = _open(art["header"], (w, h))
            wide = _open(art["header"], (w, round(w * 0.467)))
            if image is not None and wide is not None:
                image = ImageEnhance.Brightness(image.filter(ImageFilter.GaussianBlur(w / 7))).enhance(0.7)
                image.paste(wide, (0, (h - wide.height) // 2))
        return _solid(image or _icon_card(app, w, h, t, k, name))
    return _art.get_or(("cover", *_id(app), w, h, t.bg, name), make)


def _id(app) -> tuple:
    return app.get("path"), app.get("launch"), app.get("icon_path"), app.get("name")


def _rounded(size, r) -> Image.Image:
    def make():
        big = Image.new("L", (size[0] * 3, size[1] * 3))
        ImageDraw.Draw(big).rounded_rectangle((0, 0, big.width - 1, big.height - 1), radius=r * 3, fill=255)
        return big.reduce(3)
    return _art.get_or(("round", size, round(r, 1)), make)


def _edge(size, r) -> Image.Image:
    """A fine light line, so dark covers don't melt into the glass."""
    def make():
        big = Image.new("L", (size[0] * 3, size[1] * 3))
        ImageDraw.Draw(big).rounded_rectangle((0, 0, big.width - 1, big.height - 1), radius=r * 3, outline=38, width=3)
        line = Image.new("RGBA", size, (255, 255, 255, 0))
        line.putalpha(big.reduce(3))
        return line
    return _art.get_or(("edge", size, round(r, 1)), make)


def _sprite(app, w: int, t, k: float, name=True) -> Image.Image:
    """A cover with round corners and a soft shadow around it (RGBA)."""
    def make():
        h, pad = round(w * 1.5), round(SHADE * k)
        face, r = cover(app, w, h, t, k, name).convert("RGBA"), 6 * k * w / (COVER_W * k)
        face.alpha_composite(_edge((w, h), r))
        face.putalpha(_rounded((w, h), r))
        out = Image.new("RGBA", (w + 2 * pad, h + 2 * pad))
        shade = Image.new("L", out.size)
        shade.paste(face.getchannel("A").point(lambda a: a * (70 if is_light(t) else 110) // 255), (pad, pad + round(2 * k)))
        out.putalpha(shade.filter(ImageFilter.GaussianBlur(2.4 * k)))
        out.alpha_composite(face, (pad, pad))
        return out
    return _art.get_or(("sprite", *_id(app), w, t.bg, name), make)


def _hero(app, w, h, t, k) -> tuple:
    """(the large picture, its logo or name) of a game."""
    def make():
        art = steam.art(appid(app)) if appid(app) else {}
        image = None
        for kind in ("hero", "header"):
            if image is None and kind in art:
                image = _open(art[kind], (w, h))
        logo = None
        if image is None:
            size = round(min(w * 0.6, h * 0.5))
            image = _icon_card(app, w, h, t, k, name=False, at=(w - size - round(26 * k), round((h - size) * 0.32)))
        elif "logo" in art:
            try:
                with Image.open(art["logo"]) as source:
                    logo = source.convert("RGBA")
                logo = logo.crop(logo.getchannel("A").getbbox())
                logo.thumbnail((round(150 * k), round(58 * k)), Image.Resampling.LANCZOS)
            except (OSError, ValueError):
                logo = None
        low = Image.linear_gradient("L").resize((w, h)).point(lambda v: round(max(0, v - 70) * 0.95))
        image.paste((8, 10, 14), (0, 0), low)               # darker below, for the words
        return _solid(image), logo or _text(app["name"], 19 * k, "#ffffff", semi=True, room=w - 28 * k)
    return _art.get_or(("hero", *_id(app), w, h, t.bg), make)


def _text(text, size, color, semi=False, room=0.0) -> Image.Image:
    """Words as a picture, as tall as the line."""
    def make():
        from desktop_widgets.widgets.media_widget import _best_font, _truncate
        font = _best_font(text, th.PIL_SEMI if semi else th.PIL_FONT, max(1, round(size)))
        shown = _truncate(text, font, int(room)) if room else text
        out = Image.new("RGBA", (max(1, math.ceil(font.getlength(shown))) + 2, math.ceil(size * 1.5)), _rgb(color) + (0,))
        ImageDraw.Draw(out).text((1, out.height / 2), shown, font=font, fill=_rgb(color) + (255,), anchor="lm")
        return out
    return _texts.get_or((text, round(size), color, semi, round(room)), make)


def _glyph(name, size, color) -> Image.Image:
    def make():
        from desktop_widgets.widgets.media_widget import _icon_font
        out = Image.new("RGBA", (round(size * 1.6),) * 2, _rgb(color) + (0,))
        ImageDraw.Draw(out).text((out.width / 2, out.height / 2), th.ICON[name], font=_icon_font(round(size)),
                                 fill=_rgb(color) + (255,), anchor="mm")
        return out
    return _texts.get_or((name, "icon", round(size), color), make)


# ── Putting pictures down ──────────────────────────────────

def _put(out, image, x, y, alpha=1.0) -> None:
    x, y = round(x), round(y)
    if alpha <= 0.004:
        return
    if alpha < 0.996:
        image = image.copy()
        image.putalpha(image.getchannel("A").point(lambda a: round(a * alpha)))
    left, top = max(0, -x), max(0, -y)
    if left < image.width and top < image.height and x < out.width and y < out.height:
        out.alpha_composite(image, (x + left, y + top), (left, top))


def _turned(out, image, cx, cy, scale, angle, alpha=1.0) -> None:
    """A picture around a point, turned and at another size, smoothly in between pixels."""
    if abs(scale - 1) < 0.002 and abs(angle) < 0.05:
        return _put(out, image, cx - image.width / 2, cy - image.height / 2, alpha)
    a = math.radians(angle)
    cos, sin = math.cos(a), math.sin(a)
    w = math.ceil((image.width * abs(cos) + image.height * abs(sin)) * scale) + 2
    h = math.ceil((image.width * abs(sin) + image.height * abs(cos)) * scale) + 2
    x, y = math.floor(cx - w / 2), math.floor(cy - h / 2)
    u, v = cx - x, cy - y                       # the middle in the new picture
    m = (cos / scale, -sin / scale, 0, sin / scale, cos / scale, 0)
    m = (*m[:2], image.width / 2 - m[0] * u - m[1] * v, *m[3:5], image.height / 2 - m[3] * u - m[4] * v)
    _put(out, image.transform((w, h), Image.Transform.AFFINE, m, Image.Resampling.BICUBIC), x, y, alpha)


def _mix(a, b, p):
    return a + (b - a) * p


class Scene:
    """What the widget shows. groups: [{name, apps}]; orders: the app indexes
    of each, the game played last first; played(app) -> {last_played, minutes}."""

    def __init__(self, groups, orders, played, t, w, h, k, units=2):
        self.groups, self.orders, self.played = groups, orders, played
        self.t, self.W, self.H, self.k = t, w, h, k
        self.boxes = []
        rows = layout(len(groups), units)
        tall = (h - 2 * PAD - (len(rows) - 1) * GAP) / len(rows)
        for r, count in enumerate(rows):
            wide = (w - 2 * PAD - (count - 1) * GAP) / count
            self.boxes += [(PAD + c * (wide + GAP), PAD + r * (tall + GAP), wide, tall) for c in range(count)]
        self.boxes = self.boxes[:len(groups)]
        wide = min(b[2] for b in self.boxes) if self.boxes else 100
        self.pile_w = min((tall - FOOT - 20) / 1.5, wide / 2.7, COVER_W * 1.5)
        self.src = round(max(self.pile_w, COVER_W) * k)     # every cover is made once, this wide
        extra = max(0, h - MIN_H)
        self.rows = 1 + int(extra // (COVER_H + COVER_GAP))
        self.strip_y = h - PAD - self.rows * COVER_H - (self.rows - 1) * COVER_GAP
        self.hero = (PAD, HEAD, w - 2 * PAD, self.strip_y - COVER_GAP - HEAD)

    # ── Where things are ───────────────────────────────────

    def columns(self, which) -> int:
        return math.ceil(max(0, len(self.orders[which]) - 1) / self.rows)

    def furthest(self, which) -> float:
        """How far the row of covers can move."""
        return max(0.0, self.columns(which) * (COVER_W + COVER_GAP) - COVER_GAP - (self.W - 2 * PAD))

    def slot(self, which, place, offset=0.0):
        """Top left corner of cover `place` (1 is the first in the row)."""
        cols = max(1, self.columns(which))
        return (PAD + (place - 1) % cols * (COVER_W + COVER_GAP) - offset,
                self.strip_y + (place - 1) // cols * (COVER_H + COVER_GAP))

    def _pose(self, box, j, hover):
        """(middle x, y, width, turn) of cover j of a pile; pointing at it spreads it a little."""
        x, y, w, h = box
        turn, right, down = POSES[j]
        width = self.pile_w * (1 + 0.04 * hover * (j == 0))
        return (x + w / 2 + right * self.pile_w * (1 + 0.16 * hover),
                y + (h - FOOT + 10) / 2 + down * self.pile_w - 2 * hover, width, turn * (1 + 0.25 * hover))

    # ── Drawing ────────────────────────────────────────────

    def draw(self, out: Image.Image, p: float = 0.0, which: int = 0, offset: float = 0.0,
             hover=lambda key: 0.0, faded: int | None = None, still: dict | None = None) -> Image.Image:
        """Onto glass (RGBA). p: 0 closed … 1 open; which: the open one;
        faded: an app that is being dragged away. still: remembers the closed
        piles nobody points at, for as long as the glass is the same."""
        p = max(0.0, min(1.0, p))
        if p == 0 and still is not None:
            if "all" not in still:
                still["glass"], still["all"] = out.copy(), self.draw(out.copy(), 0.0)
            lit = [i for i in range(len(self.boxes)) if abs(hover(("pile", i))) > 0.002]
            out.paste(still["all"])
            for i in lit:
                box = self._around(i, out.size)
                out.paste(still["glass"].crop(box), box)
                self._pile(out, i, hover(("pile", i)), 1, cards=1)
        elif p < 1:
            for i in range(len(self.boxes)):
                seen = 1 - min(1.0, p * 2.2)
                self._pile(out, i, hover(("pile", i)), seen, cards=seen if i != which or not p else 0)
        if p > 0 and which < len(self.groups):
            self._opened(out, p, which, offset, hover, faded)
        return out

    def _around(self, i, size) -> tuple:
        """The pixels a pile can cover, up to halfway its neighbours."""
        (x, y, w, h), k, room = self.boxes[i], self.k, GAP / 2
        return (max(0, math.floor((x - room) * k)), max(0, math.floor((y - room) * k)),
                min(size[0], math.ceil((x + w + room) * k)), min(size[1], math.ceil((y + h + room) * k)))

    def _pile(self, out, i, hover, seen, cards) -> None:
        k, t, (x, y, w, h), apps = self.k, self.t, self.boxes[i], self.groups[i]["apps"]
        if seen > 0:
            size = (round(w * k), round(h * k))
            level = _mix(95, 140, hover) if is_light(t) else _mix(20, 36, hover)
            face = Image.new("RGBA", size, (255, 255, 255, 0))
            face.putalpha(_rounded(size, 13 * k).point(lambda a: round(a * level / 255)))
            _put(out, face, x * k, y * k, seen)
            foot = (y + h - 20) * k
            count = _text(str(len(apps)), 12 * k, t.txt2)
            name = _text(self.groups[i]["name"], 13 * k, t.txt, semi=True, room=(w - 32) * k - count.width)
            _put(out, name, (x + 12) * k, foot - name.height / 2, seen)
            _put(out, count, (x + w - 12) * k - count.width, foot - count.height / 2, seen)
        if not apps and seen > 0:
            plus = _glyph("add", 20 * k, t.txt2)
            _put(out, plus, (x + w / 2) * k - plus.width / 2, (y + (h - FOOT + 10) / 2) * k - plus.height / 2, seen)
        for j in reversed(range(min(3, len(apps)))):
            self._card(out, apps[self.orders[i][j]], self._pose(self.boxes[i], j, hover), DARK if j else 0, cards, name=False)

    def _card(self, out, app, pose, dark=0.0, alpha=1.0, name=True) -> None:
        if alpha <= 0:
            return
        cx, cy, width, turn = pose
        image = _sprite(app, self.src, self.t, self.k, name)
        if dark > 0.01:
            black = Image.new("RGBA", image.size, (6, 8, 12, 0))
            black.putalpha(image.getchannel("A"))
            image = Image.blend(image, black, dark)
        _turned(out, image, cx * self.k, cy * self.k, width * self.k / self.src, turn, alpha)

    def _opened(self, out, p, which, offset, hover, faded) -> None:
        k, t, group = self.k, self.t, self.groups[which]
        apps, places = group["apps"], self.orders[which]
        late = max(0.0, p * 1.8 - 0.8)                      # words come in last
        lit = hover("back")
        back = _glyph("chevron_left", 12 * k, t.txt if lit > 0.5 else t.txt2)
        _put(out, back, (PAD + 7 - 2 * lit) * k - back.width / 2, 23 * k - back.height / 2, late)
        name = _text(group["name"], 14 * k, t.txt, semi=True, room=(self.W - 120) * k)
        _put(out, name, (PAD + 20) * k, 23 * k - name.height / 2, late)
        if not apps:
            text = _text("Add apps", 14 * k, t.txt2, semi=True)
            _put(out, text, (self.W * k - text.width) / 2, (self.H * k - text.height) / 2, late)
            return
        pile = self.boxes[which]
        row, plain = out, p < 1
        top = round((self.strip_y - 8) * k)
        if not plain:                                       # it moves out of sight at both sides
            row = out.crop((0, top, out.width, out.height))
        for place in reversed(range(1, len(places))):
            x, y = self.slot(which, place, offset)
            if x > self.W or x + COVER_W < 0:
                continue
            app, lift = apps[places[place]], hover(("app", places[place]))
            pose = (x + COVER_W / 2, y + COVER_H / 2 - 2 * lift, COVER_W * (1 + 0.05 * lift), 0)
            if place < 3:
                pose = tuple(_mix(a, b, p) for a, b in zip(self._pose(pile, place, 0), pose))
                self._card(row, app, pose if plain else (pose[0], pose[1] - top / k, *pose[2:]), DARK * (1 - p),
                           0.4 if places[place] == faded else 1, name=p > 0.5)
            else:
                pose = (pose[0] + 26 * (1 - p), pose[1] - (0 if plain else top / k), *pose[2:])
                self._card(row, app, pose, 0, 0.4 if places[place] == faded else max(0.0, p * 1.5 - 0.5))
        if not plain:
            out.paste(row, (0, top), self._sides(row.size, offset > 1, offset < self.furthest(which) - 1))
        self._large(out, p, which, pile, apps[places[0]], late, hover(("app", places[0])), places[0] == faded)

    def _sides(self, size, left, right) -> Image.Image:
        """The row fades out at the side where there is more."""
        def make():
            mask, wide = Image.new("L", size, 255), round(18 * self.k)
            fade = Image.linear_gradient("L").rotate(90).resize((wide, size[1]))
            if left:
                mask.paste(fade, (0, 0))
            if right:
                mask.paste(ImageOps.mirror(fade), (size[0] - wide, 0))
            return mask
        return _art.get_or(("sides", size, left, right), make)

    def _large(self, out, p, which, pile, app, late, lift, faded) -> None:
        """The game played last: its cover on the pile grows into the large picture."""
        k, t = self.k, self.t
        x, y, w, h = self.hero
        size = (round(w * k), round(h * k))
        art, logo = _hero(app, *size, t, k)
        if p < 1:
            cx, cy, cw, _turn = self._pose(pile, 0, 0)
            box = [_mix(a, b, p) * k for a, b in zip((cx - cw / 2, cy - cw * 0.75, cw, cw * 1.5), (x, y, w, h))]
            now = (max(2, round(box[2])), max(2, round(box[3])))
            small = cover(app, self.src, round(self.src * 1.5), t, k, name=False)
            fast = Image.Resampling.BILINEAR
            turn = max(0.0, min(1.0, p * 1.6 - 0.1))
            face = Image.blend(ImageOps.fit(small, now, fast), ImageOps.fit(art, now, fast), turn).convert("RGBA")
        else:
            box, now, face = [x * k, y * k], size, art.convert("RGBA")
        if late > 0:                                        # they keep to the lower corners
            note = _text(steam.played_label(self.played(app)), 12 * k, "#e3e7ee")
            _put(face, logo, 14 * k, now[1] - 34 * k - logo.height, late)
            _put(face, note, 13 * k, now[1] - 17 * k - note.height / 2, late)
            self._button(face, app, now, lift, late)
        r = _mix(6, 11, p) * k
        face.alpha_composite(_edge(now, r))
        face.putalpha(_rounded(now, r))
        _put(out, face, box[0], box[1], 0.4 if faded else 1)

    def _button(self, out, app, size, lift, seen) -> None:
        k = self.k
        text = _text("Play" if appid(app) or app.get("kind") == "game" else "Open", 13 * k, "#15181e", semi=True)
        icon = _glyph("play", 11 * k, "#15181e")
        w, h = round(text.width + 40 * k), round(30 * k)
        pill = Image.new("RGBA", (w, h), (255, 255, 255, 255) if lift > 0.5 else (240, 242, 246, 255))
        pill.putalpha(_rounded((w, h), h / 2))
        _put(pill, icon, 19 * k - icon.width / 2, (h - icon.height) / 2)
        _put(pill, text, 29 * k, (h - text.height) / 2 - 0.5 * k)
        _put(out, pill, size[0] - w - 12 * k, size[1] - h - 12 * k, seen)

    def prepare(self):
        """Makes the pictures one by one (a generator), so opening is instant."""
        for group, places in zip(self.groups, self.orders):
            for i in places:
                if ("sprite", *_id(group["apps"][i]), self.src, self.t.bg, True) not in _art:
                    yield _sprite(group["apps"][i], self.src, self.t, self.k)
            if places:
                size = (round(self.hero[2] * self.k), round(self.hero[3] * self.k))
                yield _hero(group["apps"][places[0]], *size, self.t, self.k)
