"""New Year greeting: fireworks over the desktop and a card with a message.

Drawn in a per-pixel-alpha window (see layered.py), so there is no dark
backdrop: bursts glow straight over the wallpaper, confetti tumbles down and a
Windows 11 style card carries the greeting. Shown once per new year; click,
Esc or the timer closes it.
"""
from __future__ import annotations

import math
import random
from datetime import datetime

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from desktop_widgets import config

FRAME_MS = 33
DURATION_MS = 10500             # rockets stop a little before this
MESSAGE = "I wish you all a happy new year and thank you for using DesktopWidgets."
COLORS = ((255, 209, 102), (255, 107, 139), (96, 205, 255), (124, 242, 156),
          (199, 146, 255), (255, 159, 67), (255, 255, 255))
GOLD = (255, 200, 87)


def new_year_due(now: datetime | None = None) -> int | None:
    """The year to celebrate if `now` is New Year's Eve evening or the first week of January."""
    now = now or datetime.now()
    if now.month == 12 and now.day == 31 and now.hour >= 18:
        return now.year + 1
    if now.month == 1 and now.day <= 7:
        return now.year
    return None


def maybe_celebrate(mgr, now: datetime | None = None, force: bool = False) -> bool:
    """Show the greeting if it is New Year and this user has not seen it yet."""
    year = new_year_due(now)
    if force:
        today = datetime.now()
        year = year or (today.year + (1 if today.month == 12 else 0))
    if not year:
        return False
    seen = mgr.data.setdefault("celebrations", {})
    if not force and seen.get("new_year") == year:
        return False
    seen["new_year"] = year
    config.save(mgr.data)
    Fireworks(mgr, year)
    return True


def _font(name, size):
    for candidate in (name, "segoeui.ttf"):
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _glow_sprite(color, radius):
    """A soft round light: bright core, gentle falloff."""
    size = radius * 2 + 1
    img = Image.new("RGBA", (size, size))
    d = ImageDraw.Draw(img)
    for i in range(radius, 0, -1):
        k = i / radius
        alpha = int(255 * (1 - k) ** 2.2)
        tint = tuple(int(c + (255 - c) * max(0.0, 0.6 - k)) for c in color)
        d.ellipse((radius - i, radius - i, radius + i, radius + i), fill=tint + (alpha,))
    return img


class _Spark:
    __slots__ = ("x", "y", "vx", "vy", "life", "age", "color", "trail", "kind", "drag", "gravity")


class Fireworks:
    def __init__(self, mgr, year: int):
        from desktop_widgets.ui import layered, motion
        from desktop_widgets.services import screens
        self.mgr, self.year = mgr, year
        root = mgr.root
        left, top, right, bottom = screens.area_for(root, root.winfo_pointerx(), root.winfo_pointery())
        self.left, self.top, self.w, self.h = left, top, right - left, bottom - top
        self.scale = max(0.7, min(1.6, self.h / 1080))
        self.animate = motion.enabled()
        self.window = layered.LayeredWindow(root, left, top, self.w, self.h)
        self.win = self.window.win
        self.win.bind("<Button-1>", lambda e: self.close())
        self.win.bind("<Escape>", lambda e: self.close())
        self.rockets: list[_Spark] = []
        self.sparks: list[_Spark] = []
        self.confetti = self._make_confetti() if self.animate else []
        self.sprites: dict = {}
        self.elapsed = 0
        self.next_launch = 200
        self.closing = False
        self.fade = 0.0                       # card + scene opacity while opening/closing
        self.card, self.card_pos = self._make_card()
        self._after = None
        self.win.focus_force()
        self._tick()

    # ── Greeting card ──────────────────────────────────────

    def _make_card(self):
        """A Windows 11 style card in the user's theme with the greeting."""
        t = config.get_theme(getattr(self.mgr, "data", {}) or {})
        s = self.scale
        W, H = int(560 * s), int(330 * s)
        pad = int(40 * s)
        rgb = lambda c: tuple(int(c.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
        bg, fg, fg2, border = rgb(t.bg), rgb(t.txt), rgb(t.txt2), rgb(t.border)
        img = Image.new("RGBA", (W + 2 * pad, H + 2 * pad))
        shadow = Image.new("RGBA", img.size)
        ImageDraw.Draw(shadow).rounded_rectangle((pad, pad + 10 * s, pad + W, pad + H + 10 * s),
                                                 radius=int(18 * s), fill=(0, 0, 0, 110))
        img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(18 * s)))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((pad, pad, pad + W, pad + H), radius=int(18 * s), fill=bg + (255,),
                            outline=border + (255,), width=max(1, int(s)))
        cx = pad + W // 2
        d.text((cx, pad + 70 * s), "Happy New Year", fill=fg + (255,),
               font=_font("seguisb.ttf", int(34 * s)), anchor="mm")
        # The year in gold, with a soft glow behind it.
        year_font = _font("segoeuib.ttf", int(92 * s))
        year_at = (cx, pad + 152 * s)
        light = sum(bg) / 3 > 140
        glow = Image.new("RGBA", img.size)
        ImageDraw.Draw(glow).text(year_at, str(self.year), fill=GOLD + (90 if light else 170,),
                                  font=year_font, anchor="mm")
        img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(10 * s)))
        gold = Image.new("RGBA", img.size)
        gd = ImageDraw.Draw(gold)
        top_y, bottom_y = int(pad + 110 * s), int(pad + 195 * s)
        for y in range(top_y, bottom_y):                       # warm gold gradient
            k = (y - top_y) / max(1, bottom_y - top_y)
            if light:      # deeper amber reads on a light card
                gd.line((pad, y, pad + W, y), fill=(int(214 - 30 * k), int(140 - 50 * k), int(20 + 0 * k), 255))
            else:
                gd.line((pad, y, pad + W, y), fill=(255, int(226 - 60 * k), int(140 - 90 * k), 255))
        text_mask = Image.new("L", img.size)
        ImageDraw.Draw(text_mask).text(year_at, str(self.year), fill=255, font=year_font, anchor="mm")
        img.paste(gold, (0, 0), text_mask)
        d = ImageDraw.Draw(img)
        body = _font("segoeui.ttf", int(17 * s))
        lines, line = [], ""
        for word in MESSAGE.split():                             # wrap to the card
            test = (line + " " + word).strip()
            if body.getlength(test) <= W - 88 * s:
                line = test
            else:
                lines.append(line)
                line = word
        lines.append(line)
        for i, text in enumerate(lines):
            d.text((cx, pad + (236 + i * 26) * s), text, fill=fg2 + (255,), font=body, anchor="mm")
        # Close button, top-right.
        bx, by, br = pad + W - 26 * s, pad + 26 * s, 14 * s
        d.ellipse((bx - br, by - br, bx + br, by + br), fill=tuple(min(255, c + 14) for c in bg) + (255,))
        k = 5 * s
        d.line((bx - k, by - k, bx + k, by + k), fill=fg2 + (255,), width=max(1, int(1.6 * s)))
        d.line((bx - k, by + k, bx + k, by - k), fill=fg2 + (255,), width=max(1, int(1.6 * s)))
        return img, ((self.w - img.width) // 2, (self.h - img.height) // 2)

    # ── Fireworks ──────────────────────────────────────────

    def _sprite(self, color, radius):
        key = (color, radius)
        if key not in self.sprites:
            self.sprites[key] = _glow_sprite(color, radius)
        return self.sprites[key]

    def _make_confetti(self):
        return [[random.uniform(0, self.w), random.uniform(-self.h, 0), random.uniform(-0.6, 0.6),
                 random.uniform(1.2, 2.6) * self.scale, random.uniform(0, 6.28),
                 random.uniform(-0.15, 0.15), random.choice(COLORS)] for _ in range(70)]

    def _launch(self):
        s = self.scale
        r = _Spark()
        r.x = random.uniform(self.w * 0.12, self.w * 0.88)
        r.y = self.h + 10
        r.vx = random.uniform(-1.5, 1.5) * s
        r.vy = -random.uniform(17, 22) * s
        r.color = random.choice(COLORS)
        r.kind = random.choice(("peony", "peony", "ring", "willow"))
        r.trail, r.age, r.life = [], 0, 0
        self.rockets.append(r)

    def _burst(self, rocket):
        s = self.scale
        kind = rocket.kind
        count = {"peony": 70, "ring": 44, "willow": 56}[kind]
        power = random.uniform(8.5, 11.5) * s * (0.8 if kind == "willow" else 1)
        for i in range(count):
            angle = 2 * math.pi * i / count + random.uniform(-0.06, 0.06)
            speed = power * (1.0 if kind == "ring" else random.uniform(0.45, 1.0))
            p = _Spark()
            p.x, p.y = rocket.x, rocket.y
            p.vx, p.vy = math.cos(angle) * speed, math.sin(angle) * speed
            p.color = GOLD if kind == "willow" else rocket.color
            p.kind = kind
            p.life = random.randint(55, 75) if kind != "willow" else random.randint(85, 110)
            p.drag = 0.94 if kind == "willow" else 0.955
            p.gravity = (0.16 if kind == "willow" else 0.11) * s
            p.age, p.trail = 0, []
            self.sparks.append(p)

    def _step(self):
        if not self.closing and self.elapsed < DURATION_MS - 2500 and self.elapsed >= self.next_launch:
            for _ in range(random.choice((1, 1, 2))):
                self._launch()
            self.next_launch = self.elapsed + random.randint(380, 760)
        gravity = 0.32 * self.scale
        for r in self.rockets[:]:
            r.trail.append((r.x, r.y)); del r.trail[:-6]
            r.x += r.vx; r.y += r.vy; r.vy += gravity
            if r.vy >= -2.0:
                self.rockets.remove(r)
                self._burst(r)
        for p in self.sparks[:]:
            p.age += 1
            if p.age >= p.life:
                self.sparks.remove(p)
                continue
            p.trail.append((p.x, p.y)); del p.trail[:-(6 if p.kind == "willow" else 3)]
            p.vx *= p.drag
            p.vy = p.vy * p.drag + p.gravity
            p.x += p.vx; p.y += p.vy
        for c in self.confetti:
            c[0] += c[2] + math.sin(c[4]) * 0.6
            c[1] += c[3]
            c[4] += c[5]
            if c[1] > self.h + 20 and self.elapsed < DURATION_MS - 2000:
                c[0], c[1] = random.uniform(0, self.w), random.uniform(-80, -10)

    def _frame(self):
        frame = Image.new("RGBA", (self.w, self.h))
        s = self.scale
        for r in self.rockets:
            for i, (x, y) in enumerate(r.trail):
                spr = self._sprite((255, 220, 160), max(2, int((2 + i) * s)))
                frame.alpha_composite(spr, (int(x) - spr.width // 2, int(y) - spr.height // 2))
        for p in self.sparks:
            life = 1 - p.age / p.life
            twinkle = p.kind == "willow" and p.age > p.life * 0.6 and random.random() < 0.35
            radius = max(2, int((9 if not twinkle else 12) * s * (0.35 + 0.65 * life)))
            spr = self._sprite(p.color, radius)
            if life < 0.35:                                   # fade out
                spr = spr.copy()
                spr.putalpha(spr.getchannel("A").point(lambda a, k=life / 0.35: int(a * k)))
            frame.alpha_composite(spr, (int(p.x) - radius, int(p.y) - radius))
            for j, (x, y) in enumerate(p.trail):
                tr = max(1, int(radius * (j + 1) / (len(p.trail) + 2)))
                frame.alpha_composite(self._sprite(p.color, tr), (int(x) - tr, int(y) - tr))
        if self.confetti:
            d = ImageDraw.Draw(frame)
            for x, y, _vx, _vy, angle, _spin, color in self.confetti:
                if -10 < y < self.h + 10:
                    w, h = 5 * s, 10 * s * abs(math.cos(angle)) + 1
                    ca, sa = math.cos(angle * 0.7), math.sin(angle * 0.7)
                    pts = [(x + dx * ca - dy * sa, y + dx * sa + dy * ca)
                           for dx, dy in ((-w, -h), (w, -h), (w, h), (-w, h))]
                    d.polygon(pts, fill=color + (230,))
        # The card pops in: slightly smaller and transparent at first.
        ease = 1 - (1 - min(1.0, self.fade)) ** 3
        card = self.card
        if ease < 1:
            scale = 0.94 + 0.06 * ease
            card = card.resize((max(1, int(card.width * scale)), max(1, int(card.height * scale))),
                               Image.Resampling.BILINEAR)
            card.putalpha(card.getchannel("A").point(lambda a: int(a * ease)))
        frame.alpha_composite(card, (self.card_pos[0] + (self.card.width - card.width) // 2,
                                     self.card_pos[1] + (self.card.height - card.height) // 2))
        return frame

    def _tick(self):
        if not self.win.winfo_exists():
            return
        self.elapsed += FRAME_MS
        if self.closing:
            self.fade -= 0.12
        else:
            self.fade = min(1.0, self.fade + 0.08)
        if self.animate:
            self._step()
        opacity = 255 if not self.closing else max(0, int(255 * self.fade))
        self.window.show(self._frame(), opacity=opacity)
        if self.closing and self.fade <= 0:
            self._destroy()
            return
        if self.elapsed >= DURATION_MS and not self.closing:
            self.close()
        self._after = self.win.after(FRAME_MS, self._tick)

    def close(self):
        self.closing = True
        self.fade = min(self.fade, 1.0)

    def _destroy(self):
        if self._after:
            try:
                self.win.after_cancel(self._after)
            except Exception:
                pass
        self.window.destroy()
