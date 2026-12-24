"""Little characters for the character themes (Spooky, Cyberpunk, Winter, Space).

All drawn here with simple shapes, supersampled for smooth edges. A theme names
its mascot in Theme.mascot; widgets show it next to their title, screens next
to their heading, and the theme picker on the preview card.
"""
from __future__ import annotations

import math

from PIL import Image, ImageDraw, ImageFilter, ImageTk

S = 4                                    # supersampling
_cache: dict = {}


def _canvas(size):
    n = size * S
    return Image.new("RGBA", (n, n)), n


def _ghost(size):
    img, n = _canvas(size)
    d = ImageDraw.Draw(img)
    body = (236, 232, 255, 255)
    x1, x2, top, bottom = n * 0.16, n * 0.84, n * 0.08, n * 0.86
    d.ellipse((x1, top, x2, top + (x2 - x1)), fill=body)                   # round head
    d.rectangle((x1, top + (x2 - x1) / 2, x2, bottom - n * 0.08), fill=body)
    wave = (x2 - x1) / 3                                                     # wavy hem
    for i in range(3):
        cx = x1 + wave * (i + 0.5)
        d.ellipse((cx - wave / 2, bottom - n * 0.16, cx + wave / 2, bottom), fill=body)
    eye = n * 0.075
    for ex in (0.39, 0.61):
        d.ellipse((n * ex - eye, n * 0.40 - eye * 1.3, n * ex + eye, n * 0.40 + eye * 1.3), fill=(40, 30, 60, 255))
    d.ellipse((n * 0.45, n * 0.54, n * 0.55, n * 0.64), fill=(40, 30, 60, 255))  # "o" mouth
    for cx in (0.29, 0.71):
        d.ellipse((n * cx - eye, n * 0.52, n * cx + eye, n * 0.57), fill=(255, 150, 180, 160))
    return img


def _robot(size):
    img, n = _canvas(size)
    d = ImageDraw.Draw(img)
    d.line((n * 0.5, n * 0.06, n * 0.5, n * 0.22), fill=(150, 150, 190, 255), width=int(n * 0.05))
    glow = Image.new("RGBA", img.size)
    ImageDraw.Draw(glow).ellipse((n * 0.38, 0, n * 0.62, n * 0.2), fill=(255, 43, 214, 150))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(n * 0.04)))
    d = ImageDraw.Draw(img)
    d.ellipse((n * 0.44, n * 0.03, n * 0.56, n * 0.15), fill=(255, 43, 214, 255))     # antenna light
    for ex in (0.08, 0.84):                                                          # ear bolts
        d.rounded_rectangle((n * ex, n * 0.42, n * (ex + 0.08), n * 0.62), radius=n * 0.03, fill=(110, 110, 150, 255))
    d.rounded_rectangle((n * 0.14, n * 0.22, n * 0.86, n * 0.86), radius=n * 0.16, fill=(52, 48, 82, 255),
                        outline=(120, 112, 180, 255), width=int(n * 0.03))
    visor = (n * 0.22, n * 0.38, n * 0.78, n * 0.58)
    d.rounded_rectangle(visor, radius=n * 0.1, fill=(10, 8, 20, 255))
    for i in range(int(visor[2] - visor[0])):                                       # neon gradient eyes
        t = i / (visor[2] - visor[0])
        color = (int(255 * (1 - t) + 0 * t), int(43 * (1 - t) + 229 * t), int(214 * (1 - t) + 255 * t), 255)
        x = visor[0] + i
        if abs(t - 0.28) < 0.1 or abs(t - 0.72) < 0.1:
            d.line((x, n * 0.43, x, n * 0.53), fill=color)
    d.rounded_rectangle((n * 0.36, n * 0.68, n * 0.64, n * 0.74), radius=n * 0.03, fill=(0, 229, 255, 255))
    return img


def _snowman(size):
    img, n = _canvas(size)
    d = ImageDraw.Draw(img)
    snow, coal = (250, 252, 255, 255), (40, 44, 56, 255)
    outline = (190, 205, 225, 255)
    d.ellipse((n * 0.16, n * 0.46, n * 0.84, n * 0.98), fill=snow, outline=outline, width=int(n * 0.02))
    d.ellipse((n * 0.26, n * 0.16, n * 0.74, n * 0.60), fill=snow, outline=outline, width=int(n * 0.02))
    d.rectangle((n * 0.30, n * 0.10, n * 0.70, n * 0.16), fill=coal)            # hat brim
    d.rectangle((n * 0.38, 0, n * 0.62, n * 0.12), fill=coal)
    d.rectangle((n * 0.38, n * 0.06, n * 0.62, n * 0.09), fill=(214, 40, 57, 255))
    for ex in (0.42, 0.58):
        d.ellipse((n * ex - n * 0.035, n * 0.30, n * ex + n * 0.035, n * 0.37), fill=coal)
    d.polygon([(n * 0.49, n * 0.39), (n * 0.49, n * 0.45), (n * 0.68, n * 0.43)], fill=(255, 140, 40, 255))
    d.rounded_rectangle((n * 0.24, n * 0.52, n * 0.76, n * 0.60), radius=n * 0.04, fill=(214, 40, 57, 255))  # scarf
    d.rounded_rectangle((n * 0.60, n * 0.56, n * 0.70, n * 0.76), radius=n * 0.03, fill=(214, 40, 57, 255))
    for by in (0.70, 0.82):
        d.ellipse((n * 0.47, n * by, n * 0.53, n * (by + 0.06)), fill=coal)
    return img


def _rocket(size):
    img, n = _canvas(size)
    flame = Image.new("RGBA", img.size)
    ImageDraw.Draw(flame).ellipse((n * 0.38, n * 0.68, n * 0.62, n * 1.0), fill=(255, 170, 60, 230))
    img.alpha_composite(flame.filter(ImageFilter.GaussianBlur(n * 0.03)))
    d = ImageDraw.Draw(img)
    d.ellipse((n * 0.43, n * 0.72, n * 0.57, n * 0.9), fill=(255, 236, 150, 255))
    fin = (230, 70, 90, 255)
    d.polygon([(n * 0.34, n * 0.52), (n * 0.18, n * 0.78), (n * 0.36, n * 0.74)], fill=fin)
    d.polygon([(n * 0.66, n * 0.52), (n * 0.82, n * 0.78), (n * 0.64, n * 0.74)], fill=fin)
    d.ellipse((n * 0.32, n * 0.04, n * 0.68, n * 0.80), fill=(236, 240, 255, 255))   # body
    # Red nose: the top of the body, cut off where the cone ends.
    nose = Image.new("L", img.size)
    ImageDraw.Draw(nose).ellipse((n * 0.32, n * 0.04, n * 0.68, n * 0.80), fill=255)
    ImageDraw.Draw(nose).rectangle((0, n * 0.22, n, n), fill=0)
    img.paste(Image.new("RGBA", img.size, fin), (0, 0), nose)
    d = ImageDraw.Draw(img)
    d.ellipse((n * 0.40, n * 0.30, n * 0.60, n * 0.50), fill=(70, 80, 140, 255))
    d.ellipse((n * 0.43, n * 0.33, n * 0.57, n * 0.47), fill=(120, 220, 255, 255))     # window
    d.ellipse((n * 0.45, n * 0.35, n * 0.50, n * 0.40), fill=(235, 250, 255, 255))
    return img


_DRAW = {"ghost": _ghost, "robot": _robot, "snowman": _snowman, "rocket": _rocket}


def mascot_image(name: str, size: int) -> Image.Image | None:
    key = (name, size)
    if key not in _cache:
        draw = _DRAW.get(name)
        _cache[key] = draw(size).resize((size, size), Image.Resampling.LANCZOS) if draw else None
    return _cache[key]


def paint_mascot(canvas, x, y, name: str, size: int, bob: bool = True, tag: str = "mascot"):
    """Place a mascot centred on (x, y); it floats gently if animations are on."""
    image = mascot_image(name, size)
    if image is None:
        return None
    photo = ImageTk.PhotoImage(image, master=canvas)
    refs = canvas.__dict__.setdefault("_mascot_refs", [])
    refs.append(photo)
    del refs[:-4]
    item = canvas.create_image(x, y, image=photo, tags=tag)
    from desktop_widgets.ui import motion
    if bob and motion.enabled():
        def float_(frame=0):
            try:
                if not canvas.winfo_exists() or not canvas.type(item):
                    return                       # redrawn or closed: this loop ends
            except Exception:
                return
            canvas.coords(item, x, y + 2.2 * math.sin(frame / 9))
            canvas.after(60, lambda: float_(frame + 1))
        float_()
    return item
