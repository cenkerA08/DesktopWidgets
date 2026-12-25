"""Auto arrange picker: previews of each arrangement style on your own screen.

Each card is a small picture of the monitor and your widgets as they would
sit in that style. Clicking a card arranges the real
desktop right away so you can see it; Keep this keeps it, Cancel puts every
widget back where it was.
"""
from desktop_widgets.ui import scaled as tk

from PIL import Image, ImageDraw, ImageTk

from desktop_widgets import config
from desktop_widgets import theme as th
from desktop_widgets.theme import CHROMA, TYPE, mix
from desktop_widgets.services import arrange
from desktop_widgets.services.screens import area_for
from desktop_widgets.ui.components import RoundedButton, centred, paint_shell
from desktop_widgets.ui.drawing import rounded_rect
from desktop_widgets.ui import motion

THUMB_W = 224
CARD_GAP = 12
SIDE = 28


class ArrangeScreen:
    def __init__(self, mgr):
        self.mgr = mgr
        self.t = t = config.get_theme(mgr.data)
        self.chosen = None              # style currently tried on the desktop
        self.started = False            # whether the desktop has been changed yet
        self._photos = {}

        by_area = mgr.widgets_by_area()
        # Preview the monitor that holds the most widgets.
        self.area = max(by_area, key=lambda a: len(by_area[a])) if by_area else \
            area_for(mgr.root, 0, 0)
        self.widgets = by_area.get(self.area, [])
        al, at, ar, ab = self.area
        self.thumb_h = round(THUMB_W * (ab - at) / max(1, ar - al))
        self.scale = THUMB_W / max(1, ar - al)
        current = {w: {"x": w._win_x(), "y": w._win_y(), "rw": w.size_px[0], "rh": w.size_px[1]} for w in self.widgets}
        self.plans = [("current", "As it is now", "Your current arrangement", current)]
        for key, name, hint in arrange.STYLES:
            spots = mgr.plan_arrangement(key)
            self.plans.append((key, name, hint, {w: s for w, s in spots.items() if w in self.widgets}))

        cols = 3
        rows = -(-len(self.plans) // cols)
        card_h = self.thumb_h + 52
        self.W = W = 2 * SIDE + cols * THUMB_W + (cols - 1) * CARD_GAP
        self.H = H = 92 + rows * card_h + (rows - 1) * CARD_GAP + 84
        self.k, _w, _h, x, y = centred(mgr.root, W, H, margin=0)
        self.win = tk.Toplevel(mgr.root, scale=self.k)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.attributes("-transparentcolor", CHROMA)
        self.win.configure(bg=CHROMA)
        self.win.geometry(f"{W}x{H}+{x}+{y}")
        self.win.bind("<Escape>", lambda e: self.cancel())
        self.cv = cv = tk.Canvas(self.win, bg=CHROMA, highlightthickness=0)
        cv.pack(fill="both", expand=True)
        paint_shell(cv, W, H, t, "Arrange your desktop", self.cancel,
                    "Click a style to try it on your desktop")
        self._drag(cv)

        self.cards = {}
        for i, (key, name, hint, spots) in enumerate(self.plans):
            x = SIDE + (i % cols) * (THUMB_W + CARD_GAP)
            y = 88 + (i // cols) * (card_h + CARD_GAP)
            self.cards[key] = (x, y, card_h)
            photo = ImageTk.PhotoImage(self._preview(spots), master=cv)
            self._photos[key] = photo
            tag = f"card_{key}"
            cv.create_image(x, y, image=photo, anchor="nw", tags=tag)
            cv.create_text(x + 2, y + self.thumb_h + 18, text=name, anchor="w", fill=t.txt,
                           font=TYPE["strong"], tags=tag)
            cv.create_text(x + 2, y + self.thumb_h + 37, text=hint, anchor="w", fill=t.txt2,
                           font=TYPE["caption"], tags=tag)
            cv.tag_bind(tag, "<ButtonRelease-1>", lambda e, k=key: self.choose(k))
            cv.tag_bind(tag, "<Enter>", lambda e: cv.config(cursor="hand2"))
            cv.tag_bind(tag, "<Leave>", lambda e: cv.config(cursor=""))
        self._draw_rings()

        cv.create_line(1, H - 72, W - 1, H - 72, fill=t.border)
        self.status = tk.Label(cv, text="Nothing has changed yet.", bg=t.bg, fg=t.txt2,
                               font=TYPE["caption"])
        self.status.place(x=SIDE, y=H - 36, anchor="w")
        RoundedButton(cv, "Cancel", self.cancel, t, width=96, height=32).place(
            x=W - SIDE - 96 - 8 - 120, y=H - 52)
        self.keep_button = None
        self._footer()
        self.win.focus_force()

    # ── Previews ───────────────────────────────────────────

    def _app_colors(self, widget):
        from desktop_widgets.ui.tiles import icon_color
        apps = widget.group["apps"] if widget.KIND == "apps" else widget._items()
        colors = []
        for app in apps[:60]:
            try:
                colors.append(icon_color(app, self.t.txt2))
            except Exception:
                colors.append(self.t.txt2)
        return colors

    def _preview(self, spots):
        """The monitor in miniature with every widget as it would sit."""
        S, t = max(2, round(self.k * 2)), self.t
        k = self.scale * S
        al, at = self.area[0], self.area[1]
        screen = "#d5dde9" if th.is_light(t) else "#2c3a55"         # as in Add widget
        img = Image.new("RGBA", (THUMB_W * S, self.thumb_h * S), screen)
        d = ImageDraw.Draw(img)
        for widget, spot in spots.items():
            x1, y1 = (spot["x"] - al) * k, (spot["y"] - at) * k
            x2, y2 = x1 + spot["rw"] * k, y1 + spot["rh"] * k
            d.rounded_rectangle((x1, y1, x2, y2), radius=max(3, 18 * k * widget.k), fill=t.bg,
                                outline=mix(t.bg, t.txt, 0.18))
            own = widget.k                          # contents are laid out in design units
            self._contents(d, widget, x1, y1, spot["rw"] / own, spot["rh"] / own, k * own)
        w, h = tk.px(THUMB_W * self.k), tk.px(self.thumb_h * self.k)
        img = img.resize((w, h), Image.Resampling.LANCZOS)
        mask = Image.new("L", img.size)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=6 * self.k, fill=255)
        out = Image.new("RGBA", img.size, t.bg)
        out.paste(img, (0, 0), mask)
        return out

    def _contents(self, d, widget, x, y, w, h, k):
        """A hint of what is in a widget, in its own pixels times k."""
        t = self.t
        def box(x1, y1, x2, y2, r, fill):
            d.rounded_rectangle((x + x1 * k, y + y1 * k, x + x2 * k, y + y2 * k), radius=max(1, r * k), fill=fill)
        faint = mix(t.bg, t.txt, 0.35)
        kind = widget.KIND
        if kind in ("apps", "files"):
            colors = self._app_colors(widget)
            if hasattr(widget, "_centres"):                         # a dock
                size = widget._icon
                for color, (cx, cy) in zip(colors, widget._centres):
                    box(cx - size / 2, cy - size, cx + size / 2, cy, 12, color)
            elif getattr(widget, "style", "") == "tiles" and colors:
                from desktop_widgets.ui.app_cards import bento, pitch, slot_box
                order = widget._bento_order(widget.group)
                for i, slot in zip(order, bento(len(order), widget.cols, hug=False)[2]):
                    bx, by, bw, bh = slot_box(slot, th.PAD, th.PAD, pitch(w, widget.cols))
                    if i < len(colors) and by + bh <= h:
                        box(bx, by, bx + bw, by + bh, 12, mix(t.bg, colors[i], 0.6))
            else:
                top, size = getattr(widget, "body_top", th.HDR_H + 4), th.ICON_SZ
                box(16, 16, min(w - 16, 110), 28, 4, faint)
                cols, cell = widget.grid_cols_at(w), widget.cell_h()
                for i, color in enumerate(colors):
                    cx, cy = 10 + (w - 20) * (i % cols + 0.5) / cols, top + 4 + i // cols * cell
                    if cy + size > h:
                        break
                    box(cx - size / 2, cy, cx + size / 2, cy + size, 12, color)
        elif kind == "media":
            ax, ay, aw, ah = widget.geo.art
            box(ax, ay, ax + aw, ay + ah, 10, mix(t.accent, t.bg, 0.35))
            cx, r = widget.geo.controls["play_pause"]
            box(cx - r, widget.geo.controls_y - r, cx + r, widget.geo.controls_y + r, r, t.accent)
        elif kind == "steam" and widget.LOOK == "achievements":
            for i in range(4):
                cx = 14 + (w - 28) * (i + 0.5) / 4
                box(cx - 32, 20, cx + 32, 84, 32, mix(t.accent, t.bg, 0.55))
            box(14, 128, w - 14, 179, 10, mix(t.bg, t.txt, 0.15))
        elif kind == "steam" and widget.LOOK == "playtime":
            for i, tall in enumerate((24, 8, 44, 30, 8, 68, 52)):
                cx = 14 + (w - 28) * (i + 0.5) / 7
                box(cx - 13, 142 - tall, cx + 13, 142, 4, mix(t.accent, t.bg, 0.3))
        elif kind == "steam":
            box(14, 14, w - 14, min(h - 14, 164), 10, mix(t.accent, t.bg, 0.45))
            for i in range(4):
                if h > 200:
                    box(14 + i * 84, 176, 90 + i * 84, 290, 8, mix(t.accent, t.bg, 0.6))
        elif kind == "today":
            box(20, 32, 130, 66, 8, mix(t.bg, t.txt, 0.5))
            box(20, 86, 150, 98, 4, faint)
            box(w - 90, 26, w - 46, 70, 22, mix(t.warn, t.bg, 0.25))
        elif kind == "system":
            for i in range(3):
                cx = w * (i + 0.5) / 3
                box(cx - 28, 20, cx + 28, 76, 28, mix(t.bg, t.accent, 0.55))
        else:
            for i in range(int((h - 60) // 24)):
                box(16, 48 + i * 24, w - 24 - 30 * (i % 2), 54 + i * 24, 3, faint)

    def _draw_rings(self):
        self.cv.delete("ring")
        selected = self.chosen or "current"
        for key, (x, y, card_h) in self.cards.items():
            on = key == selected
            item = rounded_rect(self.cv, x - 3, y - 3, x + THUMB_W + 3, y + self.thumb_h + 3, 8,
                                outline=self.t.accent if on else self.t.border, width=2 if on else 1)
            self.cv.addtag_withtag("ring", item)
            self.cv.tag_lower(item)

    # ── Choosing ───────────────────────────────────────────

    def choose(self, key):
        if key == (self.chosen or "current"):
            return
        if key == "current":
            snap = self.mgr.data.get("arrange_undo")
            if self.started and snap:
                self.mgr.undo_auto_arrange(forget=False)
            self.chosen = None
        else:
            self.mgr.auto_arrange(key, keep_undo=self.started)
            self.started = True
            self.chosen = key
        self._draw_rings()
        self._footer()
        self.win.lift()

    def _footer(self):
        if self.keep_button:
            self.keep_button.destroy()
        trying = self.chosen is not None
        self.keep_button = RoundedButton(self.cv, "Keep this" if trying else "Done",
                                         self.keep, self.t, accent=trying, width=120, height=32)
        self.keep_button.place(x=self.W - SIDE - 120, y=self.H - 52)
        if trying:
            name = next(n for k, n, *_ in self.plans if k == self.chosen)
            self.status.configure(text=f"Trying “{name}”. Keep it, or pick another.")
        elif self.started:
            self.status.configure(text="Back to your own arrangement.")

    def keep(self):
        if self.chosen is None and self.started:
            self.mgr.data.pop("arrange_undo", None)        # back where it started: nothing to undo
            config.save(self.mgr.data)
        motion.vanish(self.win)

    def cancel(self):
        if self.started and self.chosen is not None:
            self.mgr.undo_auto_arrange()
        elif self.started:
            self.mgr.data.pop("arrange_undo", None)
            config.save(self.mgr.data)
        motion.vanish(self.win)

    def _drag(self, cv):
        def press(e):
            self._drag_from = ((e.x_root - self.win.winfo_x(), e.y_root - self.win.winfo_y())
                               if e.y < 76 and e.x < self.W - 60 else None)
        def move(e):
            if getattr(self, "_drag_from", None):
                dx, dy = self._drag_from
                self.win.geometry(f"+{e.x_root - dx}+{e.y_root - dy}")
        cv.bind("<ButtonPress-1>", press, add="+")
        cv.bind("<B1-Motion>", move, add="+")
