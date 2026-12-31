"""previews.py — Small pictures of every widget type, for Add widget.

They are drawn with your own apps, games and theme by the same code as the
widgets where that is possible, so what you pick is what you get.
"""
from __future__ import annotations


from PIL import Image, ImageDraw, ImageFilter, ImageOps

from desktop_widgets import theme as th
from desktop_widgets.ui import app_cards
from desktop_widgets.ui.tiles import _rgb, icon_image

K = 2                           # drawn this much larger, for crisp edges
_SAMPLES = ("Browser", "Music", "Photos", "Mail", "Chat", "Games", "Videos", "Maps", "Code", "Files")


class Stage:
    """A piece of plain desktop to draw a widget on, in widget pixels."""

    def __init__(self, w, h, t, back=None):
        self.t, self.light, self.back = t, th.is_light(t), None
        self.im = Image.new("RGBA", (round(w * K), round(h * K)), "#d5dde9" if self.light else "#2c3a55")
        self.w, self.h = w, h
        if back is not None:                    # a wallpaper: widgets on it are glass
            from desktop_widgets.ui import glass
            wall = back.convert("RGB").resize(self.im.size, Image.Resampling.BILINEAR)
            self.im.paste(wall)
            soft = wall.reduce(8).filter(ImageFilter.GaussianBlur(5)).resize(wall.size, Image.Resampling.BILINEAR)
            self.back = glass._clear(wall.reduce(4), self.light).resize(wall.size, Image.Resampling.BILINEAR) if t.clear else \
                glass._tint(soft)["light" if self.light else "dark"]

    def rect(self, x, y, w, h, r, fill):
        """A rounded shape; fill may be see-through (RGBA)."""
        if isinstance(fill, str):
            fill = _rgb(fill) + (255,)
        size = (max(1, round(w * K)), max(1, round(h * K)))
        mask = Image.new("L", (size[0] * 2, size[1] * 2))
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, mask.height - 1), radius=r * K * 2, fill=fill[3])
        layer = Image.new("RGBA", size, fill[:3] + (0,))
        layer.putalpha(mask.reduce(2))
        self.paste(layer, x, y)

    def paste(self, image, x, y):
        self.im.alpha_composite(image, (max(0, round(x * K)), max(0, round(y * K))))

    def surface(self, x, y, w, h):
        """What a widget at this spot is made of (RGB)."""
        if self.back is None:
            return Image.new("RGB", (round(w * K), round(h * K)), self.t.bg)
        left, top = round(x * K), round(y * K)
        return self.back.crop((left, top, left + round(w * K), top + round(h * K)))

    def panel(self, w, h, dx=0):
        """The widget itself, in the middle. Returns its top left corner."""
        x, y = round((self.w - w) / 2 + dx), round((self.h - h) / 2)
        self.glass(x, y, w, h, 20)
        return x, y

    def glass(self, x, y, w, h, r):
        shade = Image.new("L", self.im.size)
        ImageDraw.Draw(shade).rounded_rectangle([v * K for v in (x, y + 5, x + w, y + h + 5)], radius=r * K, fill=90)
        self.im.paste((0, 0, 0, 255), (0, 0), shade.filter(ImageFilter.GaussianBlur(10 * K)))
        if self.back is None:
            self.rect(x, y, w, h, r, self.t.bg)
            return
        self.rect(x, y, w, h, r, (255, 255, 255, 60))           # a fine light edge
        face = self.surface(x + 0.5, y + 0.5, w - 1, h - 1).convert("RGBA")
        mask = Image.new("L", (face.width * 2, face.height * 2))
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, mask.width - 1, mask.height - 1), radius=r * K * 2, fill=255)
        face.putalpha(mask.reduce(2))
        self.paste(face, x + 0.5, y + 0.5)

    def text(self, x, y, value, size, color=None, semi=False, anchor="lm", room=0):
        from desktop_widgets.widgets.media_widget import _best_font, _truncate
        font = _best_font(value, th.PIL_SEMI if semi else th.PIL_FONT, round(size * K))
        if room:
            value = _truncate(value, font, round(room * K))
        ImageDraw.Draw(self.im).text((x * K, y * K), value, fill=color or self.t.txt, font=font, anchor=anchor)
        return font.getlength(value) / K

    def app(self, app, cx, cy, size):
        n = round(size * K)
        self.paste(icon_image(app, 96, self.t.accent).resize((n, n), Image.Resampling.LANCZOS),
                   cx - size / 2, cy - size / 2)

    def icons(self, x, y, w, apps, cols, labels=True):
        cell = (w - 20) / cols
        for i, app in enumerate(apps):
            cx, cy = x + 10 + cell * (i % cols + 0.5), y + 76 * (i // cols) + 23
            self.app(app, cx, cy, 46)
            if labels:
                self.text(cx, cy + 35, app["name"], 10.5, self.t.txt3, anchor="mm", room=cell - 6)


def sample_apps(data: dict) -> list[dict]:
    """Your own most used apps, filled up with made-up ones."""
    usage = data.get("usage", {})
    apps = {a["path"]: a for g in data.get("groups", []) for a in g["apps"]}
    own = sorted(apps.values(), key=lambda a: -usage.get(a["path"], {}).get("count", 0))[:10]
    return own + [{"name": n, "path": ""} for n in _SAMPLES[:10 - len(own)]]


def draw(kind: str, look: str, data: dict, t, w: int, h: int) -> Image.Image:
    """The preview at K times w x h."""
    painter, scale = _PAINTERS[kind, look]
    scale *= min(1, w / 296)                    # narrower cards show the same, smaller
    stage = Stage(w / scale, h / scale, t)
    painter(stage, data)
    return stage.im.convert("RGB").resize((w * K, h * K), Image.Resampling.LANCZOS)


def fill(s, x, y, width, height, look, group, apps, tabs, groups=None) -> None:
    """Draw an apps widget with its apps at this spot. groups: the piles of a
    closed collections widget; without them it is drawn open."""
    t = s.t
    from desktop_widgets.widgets.base_widget import BaseWidget
    cols, top = BaseWidget.grid_cols_at(width), 50 if look == "tabs" else 44
    if look == "tiles":
        cols = app_cards.cols_for(group.get("units", 2))
        pitch = app_cards.pitch(width, cols)
        slots = app_cards.bento(max(1, len(apps)), cols, hug=False)[2]
    s.glass(x, y, width, height, 20)
    if look == "piles":
        _collection(s, x, y, width, height, groups or [dict(group, apps=apps)], open_=groups is None)
    elif not apps:
        s.text(x + width / 2, y + height / 2, "Pick your apps", 13, t.txt2, anchor="mm")
    elif look == "dock":
        for i, app in enumerate(apps):
            along = 12 + 58 * (i + 0.5)
            s.app(app, *((x + 37, y + along) if height > width else (x + along, y + 37)), 46)
    elif look == "tiles":
        for app, slot in zip(apps, slots):
            bx, by, bw, bh = app_cards.slot_box(slot, x + th.PAD, y + th.PAD, pitch)
            s.paste(app_cards.Card(app, t, bw, bh, slot.kind, False, K).frame(), bx, by)
            if slot.kind == "big":
                s.text(bx + 14, by + bh - 24, app["name"], 17, semi=True, room=bw - 28)
            elif slot.kind == "wide":
                s.text(bx + 70, by + bh / 2, app["name"], 13, semi=True, room=bw - 78)
    else:
        at = x + 12
        for name in tabs if look == "tabs" else ():
            size = s.text(0, -40, name, 13, semi=True) + 22
            if at + size > x + width - 8:
                break
            if name == group["name"]:
                s.rect(at, y + 12, size, 28, 14, t.txt)
            s.text(at + 11, y + 26, name, 13, t.bg if name == group["name"] else t.txt2, True)
            at += size + 2
        if look != "tabs":
            s.text(x + 16, y + 23, group["name"], 13, semi=True, room=width - 32)
        s.icons(x, y + top, width, apps, cols)


def widget(look: str, group: dict, apps: list, tabs, t, w: int, h: int) -> Image.Image:
    """An apps widget as it will look with these apps, on your own wallpaper, at
    K times w x h. Of a widget too large for the picture you see the end, where
    new apps go."""
    from desktop_widgets.ui import glass
    from desktop_widgets.widgets.base_widget import BaseWidget
    width, count = th.units_w(group.get("units", 2)), max(1, len(apps))
    cols, top = BaseWidget.grid_cols_at(width), 50 if look == "tabs" else 44
    least = 0.5                                     # any smaller and you can't see what is in it
    if look == "dock":
        apps = apps[-int(((w - 28) / least - 24) // 58):]
        width, height = max(1, len(apps)) * 58 + 24, 74
    elif look == "tiles":
        cols = app_cards.cols_for(group.get("units", 2))
        pitch = app_cards.pitch(width, cols)
        most = int((h - 28) / least / pitch) * cols - 4
        if count > most:
            apps, count = apps[:1] + apps[1 - most:], most
        _c, rows, slots = app_cards.bento(count, cols, hug=False)
        height = round(rows * pitch) - app_cards.GAP + 2 * th.PAD
    elif look == "piles":
        from desktop_widgets.ui import piles
        height = piles.MIN_H
        if count > 6:
            apps = apps[:1] + apps[-5:]
    else:
        rows, fit = -(-count // cols), int(((h - 28) / least - top - 10) // 76)
        if rows > fit:
            apps, rows = apps[(rows - fit) * cols:], fit
        height = top + rows * 76 + 10
    scale = min(0.86, (w - 28) / width, (h - 28) / height)
    screens, back = glass.monitors(), None
    if screens:
        left, y1, right, y2 = screens[0]
        tall = h * K
        back = glass.wallpaper(screens[0], (max(w * K, round(tall * (right - left) / (y2 - y1))), tall), t)
        side = (back.width - w * K) // 2            # the middle of your screen
        back = back.crop((side, 0, side + w * K, tall))
    s = Stage(w / scale, h / scale, t, back)
    x, y = (s.w - width) / 2, (s.h - height) / 2
    fill(s, x, y, width, height, look, group, apps, tabs)
    return s.im.convert("RGB").resize((w * K, h * K), Image.Resampling.LANCZOS)


# ── Apps ───────────────────────────────────────────────────

def _dock(s, data):
    apps = sample_apps(data)[:6]
    x, y = s.panel(6 * 58 + 24, 74)
    for i, app in enumerate(apps):
        big = 58 if i == 2 else 46
        cx = x + 12 + 58 * (i + 0.5)
        s.app(app, cx, y + 60 - big / 2, big)
        if i in (0, 2, 3):
            s.rect(cx - 2, y + 64, 4, 4, 2, s.t.txt3)


def _icons(s, data):
    x, y = s.panel(360, 206)
    s.text(x + 16, y + 23, "Apps", 13, semi=True)
    s.icons(x, y + 44, 360, sample_apps(data), 5)


def _tiles(s, data):
    apps = sample_apps(data)[:7]
    pitch = app_cards.pitch(360, 4)
    _cols, rows, slots = app_cards.bento(len(apps), 4, hug=False)
    x, y = s.panel(360, round(rows * pitch) - app_cards.GAP + 2 * th.PAD)
    for app, slot in zip(apps, slots):
        bx, by, bw, bh = app_cards.slot_box(slot, x + th.PAD, y + th.PAD, pitch)
        face = app_cards.Card(app, s.t, bw, bh, slot.kind, False, K).frame()
        s.paste(face, bx, by)
        if slot.kind == "big":
            s.text(bx + 14, by + bh - 24, app["name"], 17, semi=True, room=bw - 28)
        elif slot.kind == "wide":
            s.text(bx + 70, by + bh / 2, app["name"], 13, semi=True, room=bw - 78)


def _tabs(s, data):
    x, y = s.panel(360, 212)
    names = []
    for group in data.get("groups", []):
        if len(group["apps"]) >= 3 and len(group["name"]) < 14:
            names.append(group["name"])
    left = x + 12
    for i, name in enumerate((names + ["Work", "Games", "Create"])[:4]):
        width = s.text(0, -40, name, 13, semi=True) + 22
        if left + width > x + 350:
            break
        if i == 0:
            s.rect(left, y + 12, width, 28, 14, s.t.txt)
        s.text(left + 11, y + 26, name, 13, s.t.bg if i == 0 else s.t.txt2, True)
        left += width + 2
    s.icons(x, y + 50, 360, sample_apps(data)[::-1], 5)


def _collection(s, x, y, w, h, groups, open_=False):
    from desktop_widgets.services import steam
    from desktop_widgets.ui import piles
    try:
        games = {g["appid"]: g for g in steam.games()}
    except Exception:
        games = {}
    def played(app):
        return games.get(piles.appid(app), {})
    orders = [list(range(len(g["apps"]))) if open_ else piles.order(g["apps"], played) for g in groups]
    scene = piles.Scene(groups, orders, played, s.t, w, h, K, max(1, round(w / 186)))
    s.paste(scene.draw(Image.new("RGBA", (round(w * K), round(h * K))), float(open_)), x, y)


def game_groups(data) -> tuple:
    """(your own groups of games, or else your installed games; when they were played)."""
    from desktop_widgets.services import steam
    from desktop_widgets.ui import piles
    try:
        known = {g["appid"]: g for g in steam.games()}
    except Exception:
        known = {}
    groups = [g for g in data.get("groups", []) if sum(bool(piles.appid(a)) for a in g["apps"]) >= 3][:4]
    if not groups:
        try:
            games = [{"name": g["name"], "path": steam.launch_url(g["appid"])} for g in steam.games()[:12]]
        except Exception:
            games = []
        games += sample_apps(data)[:12 - len(games)]
        games += [{"name": n, "path": ""} for n in _SAMPLES[:12 - len(games)]]
        groups = [{"name": name, "apps": games[i::4]} for i, name in enumerate(("Favourites", "Racing", "Shooters", "With friends"))]
    return groups, lambda app: known.get(piles.appid(app), {})


def _piles(s, data):
    from desktop_widgets.ui import piles
    groups = game_groups(data)[0]
    h = piles.height(len(groups), 2)
    _collection(s, *s.panel(360, h), 360, h, groups)


# ── Media, Steam, System ───────────────────────────────────

def _sunset() -> Image.Image:
    top, low = Image.new("RGB", (300, 300), "#4a2a63"), Image.new("RGB", (300, 300), "#ee8a5c")
    art = Image.composite(low, top, Image.linear_gradient("L").resize((300, 300)))
    d = ImageDraw.Draw(art)
    d.ellipse((95, 100, 205, 210), fill="#ffd591")
    d.polygon([(0, 215), (90, 185), (190, 220), (300, 180), (300, 300), (0, 300)], fill="#8c4a4f")
    d.polygon([(0, 255), (120, 225), (300, 262), (300, 300), (0, 300)], fill="#4c2436")
    return art


def _album(s, x, y, track):
    from desktop_widgets.ui import media_looks as looks
    from desktop_widgets.widgets import media_widget as mw
    side, piece = looks.SIDE, looks.album(track, True, True, s.t, K)
    controls = mw._render_controls(mw.ALBUM, piece.t, True, 1.0, {}, {}, K, piece.accent)
    image = looks.album_frame(s.surface(x, y, side, side), piece, None, 1, 1, 1, 0.42, controls, K)
    mask = Image.new("L", image.size)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, image.width - 1, image.height - 1), radius=20 * K, fill=255)
    image.putalpha(mask)
    s.paste(image, x, y)


def _media(look, dx=0):
    def paint(s, _data):
        from desktop_widgets.widgets import media_widget as mw
        from desktop_widgets.ui import media_looks as looks
        geo = mw.geometry(look)
        w = geo.width
        x, y = s.panel(w, geo.height, dx)
        track = mw._Track()
        track.title, track.artist, track.art_img = "Midnight Coastline", "Harbour Lights", _sunset()
        accent = mw._song_accent(track.art_img, s.t)
        if look == "album":
            _album(s, x, y, track)
            return
        body = mw._body(s.surface(x, y, w, geo.height), geo, track, s.t, mw._text_layer(geo, track, s.t, k=K))
        if look == "record":
            left, frame = looks.RECORD_AREA[0] * K, body.crop((looks.RECORD_AREA[0] * K, 0, body.width, body.height))
            looks.record_frame(frame, looks.disc(track, True, K), None, 1, 20, K)
            body.paste(frame, (left, 0))
        elif look == "wave":
            box = [v * K for v in geo.progress]
            frame = body.crop(box)
            looks.wave(frame, track.title, 0.42, 1, 0.4, accent, th.mix(s.t.bg, s.t.txt, 0.35), K)
            body.paste(frame, box[:2])
        mask = Image.new("L", body.size)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, body.width - 1, body.height - 1), radius=20 * K, fill=255)
        body.putalpha(mask)
        s.paste(body, x, y)
        ax, ay, size, _h = geo.art
        if geo.vinyl_out and look != "record":
            for part in mw._vinyl_sprite(track, True, size - 6, k=K):
                s.paste(part.convert("RGBA"),
                        x + ax + geo.vinyl_out, y + ay + 3)
        if size:
            s.paste(mw._art_sprite(track, s.t, True, K, geo), x + ax - mw.ART_PAD, y + ay - mw.ART_PAD)
        x1, y1, x2, y2 = geo.progress
        if look != "wave":
            s.rect(x + x1, y + y1, x2 - x1, y2 - y1, 2, _rgb(s.t.txt) + (55,))
            s.rect(x + x1, y + y1, (x2 - x1) * 0.42, y2 - y1, 2, accent)
        buttons = mw._render_controls(geo, s.t, True, 1.0, {}, {}, K, accent)
        s.paste(buttons, x + geo.strip[0], y + geo.strip[1])
    return paint


def _steam(s, data):
    from desktop_widgets.services import steam
    from desktop_widgets.widgets import steam_widget as sw
    inner = sw.W_FIXED - 2 * sw.SIDE
    block = data.get("steam", {})
    rows = max(0, min(sw.MOST_ROWS, block.get("rows", 1))) if block.get("enabled") else 1
    height = sw.height_for(rows)
    x, y = s.panel(sw.W_FIXED, height)
    try:
        games = steam.games()
        games = steam.recently_played(games, 5) or games[:5]
        games += [g for g in steam.games() if g not in games]
    except Exception:
        games = []
    if games:
        hero = sw.hero_image(games[0], inner, sw.HERO_H, s.t, k=K)
        s.paste(hero, x + sw.SIDE, y + sw.SIDE)
    else:
        s.rect(x + sw.SIDE, y + sw.SIDE, inner, sw.HERO_H, 12, "#31506f")
    for i in range(rows * sw.LIB_COLS):
        cx = x + sw.SIDE + i % sw.LIB_COLS * (sw.LIB_W + sw.GAP)
        cy = y + sw.SIDE + sw.HERO_H + sw.GAP + 2 + i // sw.LIB_COLS * (sw.LIB_H + sw.GAP)
        if i + 1 < len(games):
            art = sw.cover_art(games[i + 1], sw.LIB_W * K, sw.LIB_H * K, s.t, K)
            art = ImageOps.fit(art.convert("RGB"), (sw.LIB_W * K, sw.LIB_H * K), Image.Resampling.LANCZOS)
            mask = Image.new("L", art.size)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, art.width - 1, art.height - 1), radius=9 * K, fill=255)
            art.putalpha(mask)
            s.paste(art, cx, cy)
        else:
            s.rect(cx, cy, sw.LIB_W, sw.LIB_H, 9, th.mix(s.t.bg, ("#4cc2ff", "#a78bfa", "#ff8a65", "#4ade80")[i % 4], 0.45))


def awards_scene(t):
    from desktop_widgets.services import steam, steam_awards
    from desktop_widgets.ui import steam_cards as cards
    try:
        installed = steam.games()
        games = steam_awards.recent(installed)
    except Exception:
        installed = games = []
    return cards.Awards(games or cards.sample_games(), sum(g["update"] for g in installed), t, 360, K)


def _awards(s, _data):
    from desktop_widgets.ui import steam_cards as cards
    scene = awards_scene(s.t)
    s.paste(scene.draw(Image.new("RGBA", (360 * K, cards.H * K))), *s.panel(360, cards.H))


def week_scene(t):
    from desktop_widgets.services import steam, steam_time
    from desktop_widgets.ui import steam_cards as cards
    try:
        played = steam_time.sessions()
        days, names = steam_time.week(played), {g["appid"]: g["name"] for g in steam.games()}
    except Exception:
        played, days, names = [], [], {}
    if sum(d["seconds"] for d in days) < 3600:          # a quiet week says little: an example
        days, names = cards.sample_week()
    return cards.Week(days, names, 0, True, t, 360, K)


def _playtime(s, _data):
    from desktop_widgets.ui import steam_cards as cards
    scene = week_scene(s.t)
    s.paste(scene.draw(Image.new("RGBA", (360 * K, cards.H * K))), *s.panel(360, cards.H))


def _today(look):
    def paint(s, _data):
        import datetime
        from desktop_widgets.widgets import today_widget as td
        image = td.picture(look, 360, K, s.t, datetime.datetime.now().replace(hour=10, minute=24), td.SAMPLE, "Your city",
                           "", td.region_uses_fahrenheit())
        x, y = s.panel(360, image.height // K)
        s.paste(image, x, y)
    return paint


def _rings(s, _data):
    from desktop_widgets.widgets import statsplus_widget as st
    x, y = s.panel(360, 124)
    values = zip(("CPU", "Memory", "GPU"), (0.23, 0.61, 0.47), st.RING_COLORS[s.light])
    rings = st._render_rings(360 - 2 * th.PAD, 104, list(values), s.t, K)
    s.paste(rings, x + th.PAD, y + 10)


def _graphs(s, _data):
    from desktop_widgets.widgets import statsplus_widget as st
    wave = [0.2, 0.24, 0.22, 0.35, 0.3, 0.42, 0.38, 0.55, 0.46, 0.5, 0.36, 0.4, 0.3, 0.34, 0.28, 0.23]
    def item(label, disp, frac, sub=None):
        return {"label": label, "disp": disp, "sub": sub, "frac": frac, "color": st._metric_color(frac, s.t),
                "history": wave, "kind": "bar"}
    h = st.HERO_H + st.CARD_H + st.GAP
    x, y = s.panel(360, h + 2 * th.PAD)
    image = st._render_stats(360 - 2 * th.PAD, h, item("CPU", "23%", 0.23),
                             [item("Memory", "61%", 0.61), item("GPU", "47%", 0.47)], s.t, K)
    s.paste(image, x + th.PAD, y + th.PAD)


# ── Notes, Files ───────────────────────────────────────────

def _note(width, height, lines):
    def paint(s, _data):
        x, y = s.panel(width, height)
        s.text(x + 16, y + 23, "Notes", 13, semi=True)
        for i, line in enumerate(lines):
            middle, left = y + 54 + i * 21, x + 16
            if line.startswith(("☐ ", "☑ ")):                       # something to tick off
                done, line = line[0] == "☑", line[2:]
                s.rect(left, middle - 6.5, 13, 13, 4, s.t.accent if done else s.t.txt2)
                if done:
                    from desktop_widgets.widgets.media_widget import _icon_font
                    ImageDraw.Draw(s.im).text(((left + 6.5) * K, middle * K), th.ICON["check"], anchor="mm",
                                              fill=th.on_color(s.t.accent), font=_icon_font(9 * K))
                else:
                    s.rect(left + 1, middle - 5.5, 11, 11, 3, s.t.bg)
                left += 21
                wide = s.text(left, middle, line, 13, s.t.txt2 if done else s.t.txt3)
                if done:
                    s.rect(left, middle + 0.5, wide, 1, 0, s.t.txt2)
                continue
            s.text(left, middle, line, 13, s.t.txt3)
    return paint


def _files(name, entries):
    def paint(s, _data):
        x, y = s.panel(360, 206)
        s.text(x + 16, y + 23, name, 13, semi=True)
        color = {"folder": "#f2c14e", "picture": "#5aa9e6", "document": "#8a94a6", "music": "#d977a8", "play": "#7b6ee6"}
        cell = 340 / 5
        for i, (label, icon) in enumerate(entries):
            cx, cy = x + 10 + cell * (i % 5 + 0.5), y + 67 + 76 * (i // 5)
            s.rect(cx - 22, cy - 22, 44, 44, 11, th.mix(s.t.bg, color[icon], 0.85))
            from desktop_widgets.widgets.media_widget import _icon_font
            ImageDraw.Draw(s.im).text((cx * K, cy * K), th.ICON[icon], fill="#ffffff", font=_icon_font(20 * K), anchor="mm")
            s.text(cx, cy + 35, label, 10.5, s.t.txt3, anchor="mm", room=cell - 6)
    return paint


_PAINTERS = {
    ("apps", "dock"): (_dock, .68), ("apps", "icons"): (_icons, .7),
    ("apps", "tiles"): (_tiles, .56), ("apps", "tabs"): (_tabs, .7),
    ("apps", "piles"): (_piles, .6),
    ("today", "clock"): (_today("clock"), .72), ("today", "days"): (_today("days"), .7),
    ("today", "dots"): (_today("dots"), .72),
    ("media", "player"): (_media("player"), .6), ("media", "compact"): (_media("compact"), .72),
    ("media", "record"): (_media("record"), .72), ("media", "album"): (_media("album"), .8),
    ("media", "wave"): (_media("wave"), .72),
    ("steam", "games"): (_steam, .5), ("steam", "achievements"): (_awards, .66), ("steam", "playtime"): (_playtime, .66),
    ("system", "rings"): (_rings, .72), ("system", "graphs"): (_graphs, .56),
    ("notes", "small"): (_note(174, 210, ("Finish the dock", "Call the garage", "Game night", "Friday, 8 pm")), .72),
    ("notes", "large"): (_note(360, 206, ("Weekend", "☑ Clean up the desktop", "☑ Call the garage about Tuesday",
                                          "☐ Game night on Friday, 8 pm", "☐ Book the train")), .72),
    ("files", "folder"): (_files("Downloads", [
        ("Holiday", "folder"), ("beach.jpg", "picture"), ("invoice.pdf", "document"), ("setup.zip", "folder"),
        ("song.mp3", "music"), ("clip.mp4", "play"), ("notes.txt", "document"), ("map.png", "picture")]), .7),
    ("files", "shortcuts"): (_files("Files", [
        ("Budget", "document"), ("Schedule", "document"), ("House plan", "picture"), ("Playlist", "music")]), .7),
}
