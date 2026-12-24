"""Mascottes: little characters that peek over a widget and hold its edge.

Each mascot is drawn here with simple shapes (supersampled), in a "holding on"
pose: head and shoulders above the widget, two hands gripping its top edge.
The user picks one in Settings > Appearance > Mascotte (saved as data["mascot"]),
independent of the theme. `Companion` shows it in its own see-through window
(per-pixel alpha, see layered.py) on the media widget and follows it around.
"""
from __future__ import annotations

import math
import random

from PIL import Image, ImageDraw, ImageFilter

S = 4                       # supersampling
W, H = 116, 104             # mascot image size
EDGE = 88                   # y of the widget's top edge inside the image (hands overlap it)
_cache: dict = {}


def _new():
    return Image.new("RGBA", (W * S, H * S)), W * S, H * S


def _px(v):
    return v * S


def _w(v):
    """Line width in supersampled pixels (must be a whole number)."""
    return max(1, round(v * S))


def _eyes(d, xs, y, r, color, blink):
    for x in xs:
        if blink:
            d.line((_px(x - r), _px(y), _px(x + r), _px(y)), fill=color, width=_w(1.6))
        else:
            d.ellipse((_px(x - r * .75), _px(y - r), _px(x + r * .75), _px(y + r)), fill=color)
            d.ellipse((_px(x - r * .2), _px(y - r * .6), _px(x + r * .15), _px(y - r * .15)), fill=(255, 255, 255, 230))


def _mitt(d, x, y, r, fill, outline=None):
    d.ellipse((_px(x - r), _px(y - r * .8), _px(x + r), _px(y + r * .8)), fill=fill,
              outline=outline, width=_w(1) if outline else 0)


def _ghost(blink):
    img, w, h = _new()
    d = ImageDraw.Draw(img)
    body = (240, 236, 255, 255)
    d.ellipse((_px(28), _px(10), _px(88), _px(70)), fill=body)
    d.rectangle((_px(28), _px(40), _px(88), _px(EDGE)), fill=body)
    _eyes(d, (48, 68), 40, 5, (45, 32, 66, 255), blink)
    d.ellipse((_px(54), _px(52), _px(62), _px(60)), fill=(45, 32, 66, 255))           # "o"
    for x in (39, 77):
        d.ellipse((_px(x - 5), _px(50), _px(x + 5), _px(55)), fill=(255, 150, 185, 170))
    for x in (30, 86):                                                                # little arms
        _mitt(d, x, EDGE + 2, 9, body, (210, 204, 236, 255))
    return img


def _robot(blink):
    img, w, h = _new()
    d = ImageDraw.Draw(img)
    glow = Image.new("RGBA", img.size)
    ImageDraw.Draw(glow).ellipse((_px(50), _px(0), _px(66), _px(16)), fill=(255, 43, 214, 170))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(_px(3))))
    d = ImageDraw.Draw(img)
    d.line((_px(58), _px(8), _px(58), _px(22)), fill=(150, 150, 190, 255), width=_w(3))
    d.ellipse((_px(53), _px(3), _px(63), _px(13)), fill=(255, 43, 214, 255))
    d.rectangle((_px(46), _px(66), _px(70), _px(EDGE)), fill=(70, 66, 110, 255))      # neck
    for x in (24, 86):                                                                 # ear bolts
        d.rounded_rectangle((_px(x), _px(36), _px(x + 7), _px(54)), radius=_px(2), fill=(110, 110, 150, 255))
    d.rounded_rectangle((_px(28), _px(20), _px(88), _px(72)), radius=_px(13), fill=(52, 48, 82, 255),
                        outline=(126, 118, 190, 255), width=_w(2))
    d.rounded_rectangle((_px(35), _px(34), _px(81), _px(52)), radius=_px(8), fill=(10, 8, 20, 255))
    if blink:
        for x in (47, 69):
            d.line((_px(x - 6), _px(43), _px(x + 6), _px(43)), fill=(0, 229, 255, 255), width=_w(2))
    else:
        d.rounded_rectangle((_px(41), _px(38), _px(53), _px(48)), radius=_px(2), fill=(255, 43, 214, 255))
        d.rounded_rectangle((_px(63), _px(38), _px(75), _px(48)), radius=_px(2), fill=(0, 229, 255, 255))
    d.rounded_rectangle((_px(48), _px(59), _px(68), _px(63)), radius=_px(2), fill=(0, 229, 255, 255))
    for x0, x in ((46, 26), (70, 90)):                                                  # arms
        d.line((_px(x0), _px(76), _px(x), _px(EDGE - 2)), fill=(110, 104, 160, 255), width=_w(4))
    for x in (26, 90):                                                                 # gripper hands
        d.rounded_rectangle((_px(x - 9), _px(EDGE - 6), _px(x + 9), _px(EDGE + 9)), radius=_px(4),
                            fill=(96, 90, 140, 255), outline=(150, 142, 205, 255), width=_w(1))
        for f in (-4, 0, 4):
            d.line((_px(x + f), _px(EDGE + 2), _px(x + f), _px(EDGE + 9)), fill=(60, 56, 92, 255), width=_w(1))
    return img


def _snowman(blink):
    img, w, h = _new()
    d = ImageDraw.Draw(img)
    snow, coal, edge = (250, 252, 255, 255), (40, 44, 56, 255), (196, 210, 230, 255)
    d.ellipse((_px(22), _px(60), _px(94), _px(132)), fill=snow, outline=edge, width=_w(1))   # body (cut by edge)
    d.ellipse((_px(34), _px(18), _px(82), _px(66)), fill=snow, outline=edge, width=_w(1))    # head
    d.rectangle((_px(36), _px(13), _px(80), _px(19)), fill=coal)                               # hat
    d.rectangle((_px(44), _px(0), _px(72), _px(15)), fill=coal)
    d.rectangle((_px(44), _px(8), _px(72), _px(12)), fill=(214, 40, 57, 255))
    _eyes(d, (50, 66), 36, 3.4, coal, blink)
    d.polygon([(_px(57), _px(43)), (_px(57), _px(49)), (_px(76), _px(47))], fill=(255, 140, 40, 255))
    d.rounded_rectangle((_px(32), _px(60), _px(84), _px(68)), radius=_px(4), fill=(214, 40, 57, 255))
    d.rounded_rectangle((_px(68), _px(64), _px(77), _px(82)), radius=_px(3), fill=(214, 40, 57, 255))
    for side in (-1, 1):                                                                       # stick arms
        x0 = 58 + side * 30
        d.line((_px(x0), _px(74), _px(58 + side * 44), _px(EDGE + 2)), fill=(120, 78, 44, 255), width=_w(3))
        hx = 58 + side * 44
        _mitt(d, hx, EDGE + 3, 7, (214, 40, 57, 255))
    return img


def _astronaut(blink):
    img, w, h = _new()
    d = ImageDraw.Draw(img)
    suit, trim = (236, 240, 252, 255), (178, 186, 214, 255)
    d.rounded_rectangle((_px(26), _px(66), _px(90), _px(EDGE + 14)), radius=_px(16), fill=suit, outline=trim,
                        width=_w(1))                                                          # shoulders
    d.ellipse((_px(26), _px(6), _px(90), _px(70)), fill=suit, outline=trim, width=_w(2))       # helmet
    d.ellipse((_px(34), _px(18), _px(82), _px(58)), fill=(28, 36, 82, 255))                     # visor
    shine = Image.new("RGBA", img.size)
    ImageDraw.Draw(shine).ellipse((_px(40), _px(22), _px(60), _px(34)), fill=(170, 190, 255, 120))
    img.alpha_composite(shine.filter(ImageFilter.GaussianBlur(_px(1.5))))
    d = ImageDraw.Draw(img)
    _eyes(d, (50, 66), 40, 4, (255, 255, 255, 255), blink)
    d.arc((_px(51), _px(44), _px(65), _px(52)), 20, 160, fill=(255, 255, 255, 255), width=_w(1.5))
    d.rectangle((_px(52), _px(70), _px(64), _px(78)), fill=(230, 70, 90, 255))                 # patch
    for x in (26, 90):                                                                          # gloves
        _mitt(d, x, EDGE + 2, 9, suit, trim)
        d.rectangle((_px(x - 8), _px(EDGE + 6), _px(x + 8), _px(EDGE + 9)), fill=(154, 166, 255, 255))
    return img


_DRAW = {"ghost": _ghost, "robot": _robot, "snowman": _snowman, "astronaut": _astronaut}
# Settings order and names.
MASCOTS = [("", "None"), ("ghost", "Ghost"), ("robot", "Robot"), ("snowman", "Snowman"),
           ("astronaut", "Astronaut")]


def mascot_image(name: str, size: int | None = None, blink: bool = False) -> Image.Image | None:
    """The mascot in its holding pose (W x H), or scaled to fit `size` square for previews."""
    key = (name, size, blink)
    if key not in _cache:
        draw = _DRAW.get(name)
        if draw is None:
            _cache[key] = None
        else:
            image = draw(blink).resize((W, H), Image.Resampling.LANCZOS)
            if size:
                image = image.crop((0, 0, W, H)).resize((size, round(size * H / W)), Image.Resampling.LANCZOS)
            _cache[key] = image
    return _cache[key]


def paint_mascot(canvas, x, y, name: str, size: int, bob: bool = False, tag: str = "mascot"):
    """A still preview (theme picker card)."""
    from PIL import ImageTk
    image = mascot_image(name, size)
    if image is None:
        return None
    photo = ImageTk.PhotoImage(image, master=canvas)
    refs = canvas.__dict__.setdefault("_mascot_refs", [])
    refs.append(photo)
    del refs[:-8]
    return canvas.create_image(x, y, image=photo, tags=tag)


class Companion:
    """The theme's mascot holding on to a widget (normally the media player)."""

    FRAME_MS = 50

    def __init__(self, mgr):
        self.mgr = mgr
        self.window = None
        self.name = ""
        self.frame = 0
        self.blink_until = 0
        self.next_blink = random.randint(60, 120)
        self._last = None
        self._after = None
        self._tick()

    def _host(self):
        """The widget to hold: the media player, else the first app folder."""
        host = getattr(self.mgr, "media_win", None)
        if host is None:
            wins = getattr(self.mgr, "wins", {})
            host = next(iter(wins.values()), None)
        if host is None or getattr(host, "_collapsed", False):
            return None
        try:
            return host if host.win.winfo_exists() and host.win.winfo_viewable() else None
        except Exception:
            return None

    def _mascot_name(self):
        name = self.mgr.data.get("mascot", "")
        return name if name in _DRAW else ""

    def _playing(self, host):
        track = getattr(host, "_track", None)
        return bool(track is not None and getattr(track, "playing", False) and getattr(track, "title", ""))

    def _tick(self):
        from desktop_widgets.ui import motion
        try:
            self._update(motion.enabled())
        except Exception as exc:          # never let a decoration break the app
            print(f"[mascot] {exc}")
        self._after = self.mgr.root.after(self.FRAME_MS, self._tick)

    def _update(self, animate: bool):
        name, host = self._mascot_name(), self._host()
        if not name or host is None:
            self._hide()
            return
        if name != self.name:
            self._hide()
            self.name = name
        x0, y0 = host._win_x(), host._win_y()
        x = x0 + host.W - W - 104                     # between the title and the status text
        y = y0 - EDGE + 6                                   # hands rest on the widget's top edge
        if self.window is None:
            from desktop_widgets.ui.layered import LayeredWindow
            self.window = LayeredWindow(self.mgr.root, x, y, W, H, click_through=True, topmost=False)
        self.frame += 1
        playing = self._playing(host)
        if self.frame >= self.next_blink:
            self.blink_until = self.frame + 3
            self.next_blink = self.frame + random.randint(60, 140)
        blink = self.frame < self.blink_until
        # Idle: slow breathing. Music: bounce and sway to it.
        if not animate:
            dy, angle = 0.0, 0.0
        elif playing:
            dy = -abs(math.sin(self.frame * 0.42)) * 5
            angle = math.sin(self.frame * 0.21) * 6
        else:
            dy = math.sin(self.frame * 0.09) * 1.6
            angle = 0.0
        state = (name, round(dy, 1), round(angle, 1), blink, x, y)
        if state != self._last:
            image = mascot_image(name, blink=blink)
            if angle:
                # Sway around the hands (bottom centre), so they stay on the edge.
                image = image.rotate(angle, resample=Image.Resampling.BICUBIC, center=(W / 2, EDGE))
            frame = Image.new("RGBA", (W, H))
            frame.alpha_composite(image, (0, max(-6, min(6, round(dy)))))
            self.window.show(frame, x, y)
            self._last = state
        self._keep_above(host)

    def _keep_above(self, host):
        """Widgets live at the bottom of the desktop; stay just above our host."""
        import ctypes
        user32 = ctypes.windll.user32
        widget = user32.GetAncestor(host.win.winfo_id(), 2)
        # SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE: put the widget directly below the mascot.
        user32.SetWindowPos(widget, self.window.hwnd, 0, 0, 0, 0, 0x0002 | 0x0001 | 0x0010)

    def _hide(self):
        if self.window is not None:
            self.window.destroy()
            self.window = None
            self._last = None

    def destroy(self):
        if self._after:
            try:
                self.mgr.root.after_cancel(self._after)
            except Exception:
                pass
        self._hide()
