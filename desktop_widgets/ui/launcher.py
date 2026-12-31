"""Quick launcher: a search box that opens over everything with a shortcut.

Type part of a name, initials ("rdr") or a few letters in order, then press
Enter. Searches the apps in your folders and stacks, files in Files widgets,
every installed app and a couple of commands. With nothing typed it shows what
you opened most recently. It is glass, like the widgets. The search button
at the end of the dock opens it too.
"""
from __future__ import annotations

from PIL import Image, ImageColor, ImageDraw

from desktop_widgets import config
from desktop_widgets import theme as th
from desktop_widgets.services.screens import area_for, area_scale
from desktop_widgets.ui import glass, motion, scaled as tk
from desktop_widgets.ui.finder import Finder
from desktop_widgets.ui.layered import LayeredWindow

W, FIELD_H, ROW_H, PAD = 560, 56, 48, 8
RADIUS = 24


class Launcher:
    def __init__(self, mgr):
        self.mgr, self.t = mgr, config.get_theme(mgr.data)
        left, top, right, bottom = area = area_for(mgr.root, mgr.root.winfo_pointerx(), mgr.root.winfo_pointery())
        self.k = k = area_scale(area)
        w = tk.px(W * k)
        self.x, self.y = left + (right - left - w) // 2, top + int((bottom - top) * 0.2)
        self._closing, self._seen = False, 0.0
        self.finder = None
        self.window = LayeredWindow(mgr.root, self.x, self.y, w, tk.px(FIELD_H * k))
        self.win = self.window.win
        self.finder = Finder(mgr, self.win, self.draw, self.close)
        self.query = self.finder.query
        self.win.bind("<Motion>", self._hover)
        self.win.bind("<ButtonRelease-1>", self._click)
        self.win.bind("<MouseWheel>", lambda e: self.finder.move(-1 if e.delta > 0 else 1))
        if motion.enabled():
            motion.animate(self.win, 130, self._fade)
        else:
            self._fade(1, 1)
        self.finder.take_focus()

    @property
    def results(self) -> list[dict]:
        return self.finder.results

    def open(self) -> None:
        self.finder.open()

    def _fade(self, _t, seen) -> None:
        if not self._closing:
            self._seen = seen
            self.draw()

    def close(self) -> None:
        if self._closing:
            return
        self._closing = True
        self.finder.done()
        if getattr(self.mgr, "launcher", None) is self:
            self.mgr.launcher = None
        if not motion.enabled():
            return self.window.destroy()
        last = self._picture()
        motion.animate(self.win, 110, lambda _t, gone: self.window.show(last, opacity=round(255 * (1 - gone))),
                       self.window.destroy)

    def _row_at(self, y: int):
        i = int((y / self.k - FIELD_H - PAD) // ROW_H)
        return i if 0 <= i < len(self.results) else None

    def _hover(self, e) -> None:
        i = self._row_at(e.y)
        self.win.config(cursor="hand2" if i is not None else "")
        self.finder.point(i)

    def _click(self, e) -> None:
        i = self._row_at(e.y)
        if i is not None:
            self.finder.selected = i
            self.open()

    # ── Drawing ────────────────────────────────────────────

    def draw(self) -> None:
        if self.finder is None or self._closing:
            return
        picture = self._picture()
        size = f"{picture.width}x{picture.height}+{self.x}+{self.y}"
        if self.win.geometry() != size:
            self.win.geometry(size)
        self.window.show(picture, self.x, self.y, opacity=round(255 * self._seen))

    def _picture(self) -> Image.Image:
        from desktop_widgets.ui.drawing import icon_glyph_image
        from desktop_widgets.widgets.media_widget import _best_font, _truncate
        k, t, find = self.k, self.t, self.finder
        px = lambda v: round(v * k)
        rows, ink = find.results, ImageColor.getrgb(t.txt)
        w, h = tk.px(W * k), tk.px((FIELD_H + (2 * PAD + len(rows) * ROW_H if rows else 44)) * k)
        # The glass of the largest size, so it does not shift while results come and go
        image = glass.surface(self.x, self.y, w, tk.px((FIELD_H + 2 * PAD + find.most * ROW_H) * k), t).crop((0, 0, w, h))
        d = ImageDraw.Draw(image)

        def words(x, y, text, size, color, semi=False, anchor="lm", room=None):
            font = _best_font(text, th.PIL_SEMI if semi else th.PIL_FONT, px(size))
            d.text((px(x), px(y)), _truncate(text, font, px(room)) if room else text, font=font, fill=color, anchor=anchor)

        glyph = icon_glyph_image("search", t.txt2, px(18))
        image.paste(glyph, (px(28) - glyph.width // 2, px(FIELD_H / 2) - glyph.height // 2), glyph)
        field = find.text((px(W - 52 - 110), px(36)), t, px(16), k, "Search apps, games and files")
        image.paste(field, (px(52), px(FIELD_H / 2 - 18)), field)
        shortcut = self.mgr.data.get("launcher_hotkey") or ""
        if shortcut != "Off":
            words(W - 22, FIELD_H / 2, shortcut, 11.5, t.txt2, anchor="rm")
        image.paste(ink, (px(18), px(FIELD_H)), Image.new("L", (w - 2 * px(18), max(1, round(k))), 36))
        if not rows:
            words(W / 2, FIELD_H + 21, "No matches. Try fewer letters or the first letters of each word."
                  if find.query.get().strip() else "Type to search your apps, files and everything installed.",
                  12, t.txt2, anchor="mm")
        for i, item in enumerate(rows):
            y = FIELD_H + PAD + i * ROW_H
            chosen = i == find.selected
            if chosen:
                veil = Image.new("L", (px(W - 2 * PAD) * 3, px(ROW_H - 2) * 3))
                ImageDraw.Draw(veil).rounded_rectangle((0, 0, veil.width - 1, veil.height - 1), px(14) * 3, fill=34)
                image.paste(ink, (px(PAD), px(y + 1)), veil.reduce(3))
            icon = find.icon(item, px(32), t)
            image.paste(icon, (px(36) - icon.width // 2, px(y + ROW_H / 2) - icon.height // 2), icon)
            words(64, y + ROW_H / 2, item["name"], 14, t.txt, chosen, room=270)
            words(W - 24, y + ROW_H / 2, item["sub"], 12, t.txt2, anchor="rm", room=170)
        shape, edge = glass.outline(w, h, RADIUS * k, t)
        out = image.convert("RGBA")
        out.alpha_composite(edge)
        out.putalpha(shape)
        return out
