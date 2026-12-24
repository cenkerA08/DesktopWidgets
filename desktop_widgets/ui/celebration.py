"""New Year fireworks, shown once per new year when the app opens.

A dimmed full-screen overlay with rockets that burst into fading sparks and a
greeting in the middle. Click or Esc closes it; it fades out by itself.
"""
from __future__ import annotations

import math
import random
import tkinter as tk
from datetime import datetime

from desktop_widgets import config
from desktop_widgets.theme import FONT_DISPLAY, FONT, mix

FRAME_MS = 16
DURATION_MS = 8000            # rockets stop launching a little before this
BACKDROP = "#05060a"
SPARK_COLORS = ("#ffd166", "#ff6b8b", "#60cdff", "#7cf29c", "#c792ff", "#ffffff", "#ff9f43")


def new_year_due(now: datetime | None = None) -> int | None:
    """The year to celebrate if `now` is New Year's Eve evening or the first week of January."""
    now = now or datetime.now()
    if now.month == 12 and now.day == 31 and now.hour >= 18:
        return now.year + 1
    if now.month == 1 and now.day <= 7:
        return now.year
    return None


def maybe_celebrate(mgr, now: datetime | None = None, force: bool = False) -> bool:
    """Show the fireworks if it is New Year and this user has not seen them yet."""
    year = new_year_due(now)
    if force:
        year = year or (datetime.now().year + (1 if datetime.now().month == 12 else 0))
    if not year:
        return False
    seen = mgr.data.setdefault("celebrations", {})
    if not force and seen.get("new_year") == year:
        return False
    seen["new_year"] = year
    config.save(mgr.data)
    Fireworks(mgr, year)
    return True


class _Spark:
    __slots__ = ("item", "halo", "x", "y", "vx", "vy", "life", "age", "shades", "halos", "size")


class Fireworks:
    def __init__(self, mgr, year: int):
        self.mgr, self.year = mgr, year
        root = mgr.root
        from desktop_widgets.services.screens import area_for
        left, top, right, bottom = area_for(root, root.winfo_pointerx(), root.winfo_pointery())
        self.w, self.h = right - left, bottom - top
        self.scale = max(0.6, min(1.6, self.h / 1080))
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.0)
        self.win.configure(bg=BACKDROP)
        self.win.geometry(f"{self.w}x{self.h}+{left}+{top}")
        self.cv = tk.Canvas(self.win, bg=BACKDROP, highlightthickness=0, width=self.w, height=self.h)
        self.cv.pack(fill="both", expand=True)
        for target in (self.win, self.cv):
            target.bind("<Button-1>", lambda e: self.close())
        self.win.bind("<Escape>", lambda e: self.close())

        self.rockets: list[_Spark] = []
        self.sparks: list[_Spark] = []
        self.elapsed = 0
        self.next_launch = 0
        self.closing = False
        self._after = None
        self._greeting()
        self.win.focus_force()
        self._fade_in(0)
        self._tick()

    # ── Greeting ───────────────────────────────────────────

    def _greeting(self):
        cx, cy = self.w // 2, self.h // 2
        s = self.scale
        self.cv.create_text(cx, cy - 40 * s, text="Happy New Year", fill="#ffffff",
                            font=(FONT_DISPLAY, int(40 * s)), tags="greeting")
        self.cv.create_text(cx, cy + 34 * s, text=str(self.year), fill="#ffd166",
                            font=(FONT_DISPLAY, int(64 * s)), tags="greeting")
        self.cv.create_text(cx, cy + 102 * s, text="Thanks for using DesktopWidgets",
                            fill=mix(BACKDROP, "#ffffff", 0.7), font=(FONT, int(13 * s)), tags="greeting")
        self.cv.create_text(cx, self.h - 40 * s, text="Click anywhere to continue",
                            fill=mix(BACKDROP, "#ffffff", 0.45), font=(FONT, int(10 * s)))

    # ── Animation ──────────────────────────────────────────

    def _fade_in(self, step):
        if self.closing or not self.win.winfo_exists():
            return
        self.win.attributes("-alpha", min(0.94, step * 0.085))
        if step < 11:
            self.win.after(FRAME_MS, lambda: self._fade_in(step + 1))

    def _launch(self):
        s = self.scale
        r = _Spark()
        r.x = random.uniform(self.w * 0.12, self.w * 0.88)
        r.y = self.h + 10
        r.vx = random.uniform(-1.2, 1.2) * s
        r.vy = -random.uniform(11, 15) * s          # bursts in the upper half
        r.size = 2.4 * s
        color = random.choice(SPARK_COLORS)
        r.shades = color
        r.item = self.cv.create_oval(0, 0, 0, 0, fill=color, outline="")
        r.life = r.age = 0
        self.rockets.append(r)
        self.cv.tag_raise("greeting")

    def _burst(self, rocket):
        s = self.scale
        color = rocket.shades
        # Precomputed fade from bright colour to the backdrop: no alpha in Tk.
        shades = [mix(color, BACKDROP, (k / 7) ** 1.6) for k in range(8)]   # stays bright longer
        halos = [mix(color, BACKDROP, 0.8 + 0.2 * k / 7) for k in range(8)]
        count = random.randint(64, 96)
        power = random.uniform(5.0, 7.4) * s
        for i in range(count):
            angle = 2 * math.pi * i / count + random.uniform(-0.08, 0.08)
            speed = power * random.uniform(0.55, 1.0)
            p = _Spark()
            p.x, p.y = rocket.x, rocket.y
            p.vx, p.vy = math.cos(angle) * speed, math.sin(angle) * speed
            p.life = random.randint(70, 100)
            p.age = 0
            p.size = random.uniform(2.4, 3.8) * s
            p.shades = shades
            p.halos = halos
            # A dim halo under each spark gives the burst a soft glow.
            p.halo = self.cv.create_oval(0, 0, 0, 0, fill=halos[0], outline="", tags="halo")
            p.item = self.cv.create_oval(0, 0, 0, 0, fill=shades[0], outline="", tags="spark")
            self.sparks.append(p)
        self.cv.delete(rocket.item)
        self.cv.tag_lower("halo")          # every halo under every spark: a glow, not beads
        self.cv.tag_raise("greeting")

    def _tick(self):
        if not self.win.winfo_exists():
            return
        self.elapsed += FRAME_MS
        if not self.closing and self.elapsed < DURATION_MS - 1500 and self.elapsed >= self.next_launch:
            for _ in range(random.choice((1, 1, 2))):
                self._launch()
            self.next_launch = self.elapsed + random.randint(260, 520)

        gravity = 0.18 * self.scale
        for r in self.rockets[:]:
            r.x += r.vx
            r.y += r.vy
            r.vy += gravity
            self.cv.coords(r.item, r.x - r.size, r.y - r.size * 2.2, r.x + r.size, r.y + r.size * 2.2)
            if r.vy >= -1.5:                       # near the top of its arc
                self.rockets.remove(r)
                self._burst(r)
        for p in self.sparks[:]:
            p.age += 1
            if p.age >= p.life:
                self.cv.delete(p.item)
                self.cv.delete(p.halo)
                self.sparks.remove(p)
                continue
            p.vx *= 0.965
            p.vy = p.vy * 0.965 + gravity * 0.45
            p.x += p.vx
            p.y += p.vy
            step = min(7, int(8 * p.age / p.life))
            size = p.size * (1 - 0.45 * p.age / p.life)
            glow = size * 1.9
            self.cv.coords(p.halo, p.x - glow, p.y - glow, p.x + glow, p.y + glow)
            self.cv.coords(p.item, p.x - size, p.y - size, p.x + size, p.y + size)
            self.cv.itemconfigure(p.item, fill=p.shades[step])
            self.cv.itemconfigure(p.halo, fill=p.halos[step])

        if self.elapsed >= DURATION_MS and not self.closing:
            self.close()
            return
        self._after = self.win.after(FRAME_MS, self._tick)

    def close(self):
        if self.closing:
            return
        self.closing = True
        def fade(step=0):
            if not self.win.winfo_exists():
                return
            alpha = max(0.0, 0.94 - step * 0.09)
            self.win.attributes("-alpha", alpha)
            if alpha <= 0:
                if self._after:
                    self.win.after_cancel(self._after)
                self.win.destroy()
                return
            self.win.after(FRAME_MS, lambda: fade(step + 1))
        fade()
