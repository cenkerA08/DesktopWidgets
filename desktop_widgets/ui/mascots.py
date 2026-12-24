"""Mascottes: little characters that peek over a widget and hold its edge.

Each mascot is drawn here (supersampled) from soft, rounded shapes with a light
gradient, a gentle rim shadow and a highlight, so it reads like a small 3D toy
rather than flat blocks. It is drawn in two layers: the body (head, shoulders,
arms) and the hands that grip the widget's top edge. When music plays the body
sways and bobs while the hands stay put on the edge.

The user picks one in Settings > Appearance > Mascotte (saved as data["mascot"]),
independent of the theme. `Companion` shows it in its own see-through window
(per-pixel alpha, see layered.py) at the top left of the media widget.
"""
from __future__ import annotations

import math
import random
import time

from PIL import Image, ImageChops, ImageDraw, ImageFilter

S = 4                       # supersampling
W, H = 116, 104             # mascot image size
EDGE = 88                   # y of the widget's top edge inside the image (hands overlap it)
OVERLAP = 2                 # px of the widget above which the edge line sits in the window
_cache: dict = {}


# ---------------------------------------------------------------- drawing helpers

def _size():
    return W * S, H * S


def _b(*values):
    """Scale coordinates to the supersampled canvas."""
    return tuple(round(v * S) for v in values)


def _w(v):
    """Line width in supersampled pixels (must be a whole number)."""
    return max(1, round(v * S))


def _mask(draw):
    m = Image.new("L", _size())
    draw(ImageDraw.Draw(m))
    return m


def _above_edge(mask, edge=EDGE):
    """Cut a mask at the widget edge: the body sits behind the widget."""
    mask.paste(0, (0, round(edge * S), W * S, H * S))
    return mask


def _blur(image, px):
    return image.filter(ImageFilter.GaussianBlur(px * S))


def _shade(color, f):
    return tuple(max(0, min(255, round(c * f))) for c in color[:3]) + (color[3] if len(color) > 3 else 255,)


def _solid(color):
    return Image.new("RGBA", _size(), color if len(color) == 4 else color + (255,))


def _tint(color, alpha):
    """`color` shown through an alpha mask (no dark fringe, unlike composite with clear)."""
    layer = _solid(color)
    a = color[3] if len(color) > 3 else 255
    layer.putalpha(alpha if a == 255 else alpha.point(lambda v: v * a // 255))
    return layer


def _paint(img, mask, top, bottom=None, rim=0.45, shine=None, shine_alpha=150, outline=None):
    """Fill a shape: vertical gradient top->bottom, darker rim at the lower right,
    an optional soft highlight (box in image units) and a thin outline."""
    box = mask.getbbox()
    if not box:
        return
    bottom = bottom or _shade(top, 0.86)
    x1, y1, x2, y2 = box
    if outline:
        ring = mask.filter(ImageFilter.MaxFilter(5))
        img.alpha_composite(_tint(outline, ring))
    ramp = Image.linear_gradient("L").resize((x2 - x1, y2 - y1))
    grad = Image.new("L", _size())
    grad.paste(ramp, (x1, y1))
    fill = Image.composite(_solid(bottom), _solid(top), grad)
    fill.putalpha(mask)
    img.alpha_composite(fill)
    if rim:
        # Edges facing down-right fall into shadow: the mask minus itself moved up-left.
        moved = _blur(ImageChops.offset(mask, -2 * S, -3 * S), 2.5)
        band = ImageChops.multiply(_blur(ImageChops.subtract(mask, moved), 1.4), mask)
        band = band.point(lambda v: round(v * rim))
        img.alpha_composite(_tint(_shade(bottom, 0.72), band))
    if shine:
        glint = _blur(_mask(lambda d: d.ellipse(_b(*shine), fill=shine_alpha)), 2.2)
        glint = ImageChops.multiply(glint, mask)
        img.alpha_composite(_tint((255, 255, 255), glint))


def _disc(img, x, y, rx, ry, top, bottom=None, outline=None, rim=0.45, shine=True):
    m = _mask(lambda d: d.ellipse(_b(x - rx, y - ry, x + rx, y + ry), fill=255))
    _paint(img, m, top, bottom, rim=rim, outline=outline,
           shine=(x - rx * .7, y - ry * .8, x + rx * .1, y - ry * .05) if shine else None)


def _stroke(img, points, width, top, bottom=None, outline=None):
    """A rounded tube (arms, sticks, antenna)."""
    def draw(d):
        pts = [_b(*p) for p in points]
        d.line(pts, fill=255, width=_w(width), joint="curve")
        r = width * S / 2
        for px, py in (pts[0], pts[-1]):
            d.ellipse((px - r, py - r, px + r, py + r), fill=255)
    _paint(img, _mask(draw), top, bottom, rim=0.35, outline=outline)


def _eyes(img, xs, y, rx, ry, blink, color=(44, 34, 64, 255)):
    """Big glossy eyes; closed they become happy little arcs."""
    d = ImageDraw.Draw(img)
    for x in xs:
        if blink:
            d.arc(_b(x - rx * 1.1, y - ry * .5, x + rx * 1.1, y + ry * 1.3), 200, 340,
                  fill=color, width=_w(1.7))
        else:
            d.ellipse(_b(x - rx, y - ry, x + rx, y + ry), fill=color)
            d.ellipse(_b(x + rx * .05, y - ry * .62, x + rx * .72, y - ry * .05), fill=(255, 255, 255, 240))
            d.ellipse(_b(x - rx * .55, y + ry * .3, x - rx * .2, y + ry * .62), fill=(255, 255, 255, 170))


def _cheeks(img, xs, y, color=(255, 140, 170, 120)):
    blush = Image.new("RGBA", _size())
    d = ImageDraw.Draw(blush)
    for x in xs:
        d.ellipse(_b(x - 4.5, y - 2.4, x + 4.5, y + 2.4), fill=color)
    img.alpha_composite(_blur(blush, 0.9))


def _smile(img, x, y, w, color=(44, 34, 64, 255), width=1.6):
    ImageDraw.Draw(img).arc(_b(x - w, y - w * .7, x + w, y + w * .7), 25, 155, fill=color, width=_w(width))


def _hand_shadows(img, xs):
    """Soft contact shadow where the hands rest on the widget."""
    shadow = Image.new("RGBA", _size())
    d = ImageDraw.Draw(shadow)
    for x in xs:
        d.ellipse(_b(x - 9, EDGE + 1, x + 9, EDGE + 10), fill=(0, 0, 0, 70))
    img.alpha_composite(_blur(shadow, 1.6))


HANDS = (30, 86)            # x of the two hands in the image


# ---------------------------------------------------------------- the mascottes

def _sheet_outline():
    """Silhouette of a draped bedsheet: a round head flowing into a sheet that
    flares out over the arms, down to the widget edge."""
    cx, cy, r = 58, 33, 24
    pts = [(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a)))
           for a in range(180, 361, 6)]                                  # the head
    def side(sign):
        # from the side of the head, curving out to the shoulders over the hands
        out = []
        for i in range(1, 21):
            t = i / 20
            x = cx + sign * (r + (44 - r) * t ** 1.7 - 3 * math.sin(math.pi * t) * (1 - t))
            out.append((x, cy + (EDGE + 6 - cy) * t))
        return out
    return pts + side(1) + side(-1)[::-1]


def _hem(x):
    """A loose cloth edge hanging over the widget, with two soft, uneven waves."""
    pts = [(x - 13, EDGE - 1)]
    for i in range(27):
        t = i / 26
        px = x - 13 + 26 * t
        py = EDGE + 5 + 3.2 * math.sin(t * math.pi * 2.3 + 0.4) + 2.5 * math.sin(t * math.pi)
        pts.append((px, py))
    pts.append((x + 13, EDGE - 1))
    return pts


def _veil(img, mask, alpha=0.93, halo=70):
    """Make a sheet slightly see-through, with a faint ghostly halo around it."""
    glow = _blur(mask, 3.5).point(lambda v: v * halo // 255)
    layer = _tint((235, 240, 255), glow)
    layer.alpha_composite(img)
    layer.putalpha(layer.getchannel("A").point(lambda v: round(v * alpha)))
    return layer


def _ghost(blink):
    """A classic bedsheet ghost: white sheet, soft folds, two hollow dark eyes."""
    body, hands = Image.new("RGBA", _size()), Image.new("RGBA", _size())
    top, bottom, line = (255, 255, 255), (206, 212, 230), (150, 156, 186, 110)
    shape = _above_edge(_mask(lambda d: d.polygon([_b(x, y) for x, y in _sheet_outline()], fill=255)))
    _paint(body, shape, top, bottom, rim=0.5, outline=line, shine=(38, 12, 60, 34), shine_alpha=170)
    # Folds: soft creases falling from under the head to the edge
    folds = Image.new("L", _size())
    fd = ImageDraw.Draw(folds)
    for (x0, y0), (x1, y1), width in (((47, 58), (38, EDGE), 2.4), ((58, 62), (57, EDGE), 2.0),
                                      ((69, 58), (79, EDGE), 2.4), ((40, 70), (28, EDGE), 1.6),
                                      ((76, 70), (88, EDGE), 1.6)):
        fd.line(_b(x0, y0, x1, y1), fill=120, width=_w(width))
    folds = ImageChops.multiply(_blur(folds, 1.6), shape)
    body.alpha_composite(_tint((150, 158, 190), folds))
    light = Image.new("L", _size())
    ld = ImageDraw.Draw(light)
    for (x0, y0), (x1, y1) in (((52, 62), (48, EDGE)), ((63, 62), (67, EDGE))):
        ld.line(_b(x0, y0, x1, y1), fill=150, width=_w(2.2))
    body.alpha_composite(_tint((255, 255, 255), ImageChops.multiply(_blur(light, 1.4), shape)))
    # Two hollow, slightly slanted eye holes
    eyes = Image.new("RGBA", _size())
    for x, tilt in ((48, 10), (68, -10)):
        hole = Image.new("RGBA", _size())
        ry = 1.6 if blink else 7.8
        ImageDraw.Draw(hole).ellipse(_b(x - 5, 36 - ry, x + 5, 36 + ry), fill=(22, 20, 30, 255))
        eyes.alpha_composite(hole.rotate(tilt, resample=Image.Resampling.BICUBIC, center=_b(x, 36)))
    body.alpha_composite(eyes)
    body = _veil(body, shape)
    # The sheet drapes over both hands on the edge, its hem hanging a little over
    _hand_shadows(hands, HANDS)
    for x in HANDS:
        drape = _mask(lambda d, x=x: (
            d.ellipse(_b(x - 13, EDGE - 7, x + 13, EDGE + 4), fill=255),
            d.polygon([_b(px, py) for px, py in _hem(x)], fill=255)))
        part = Image.new("RGBA", _size())
        _paint(part, drape, top, bottom, rim=0.5, outline=line, shine=(x - 9, EDGE - 6, x + 2, EDGE - 1))
        crease = _mask(lambda d, x=x: [d.line(_b(x + dx, EDGE - 3, x + dx * 1.4, EDGE + 8), fill=110,
                                              width=_w(1.4)) for dx in (-5, 4)])
        part.alpha_composite(_tint((150, 158, 190), ImageChops.multiply(_blur(crease, 0.8), drape)))
        hands.alpha_composite(_veil(part, drape, halo=40))
    return body, hands


def _robot(blink):
    body, hands = Image.new("RGBA", _size()), Image.new("RGBA", _size())
    shell, shell2, line = (248, 250, 253), (196, 204, 220), (120, 130, 156, 160)
    glow = (64, 224, 255, 255)
    # arms first, so the head and shoulders sit on top
    for x0, x in ((40, HANDS[0]), (76, HANDS[1])):
        _stroke(body, [(x0, 80), (x, EDGE + 1)], 5.5, (182, 190, 208), (140, 148, 170), outline=line)
    shoulders = _above_edge(_mask(lambda d: d.rounded_rectangle(_b(34, 70, 82, EDGE + 14), radius=_b(12)[0], fill=255)))
    _paint(body, shoulders, shell, shell2, outline=line, shine=(40, 72, 60, 78))
    ImageDraw.Draw(body).ellipse(_b(55, 77, 61, 83), fill=glow)                        # chest light
    _stroke(body, [(58, 9), (58, 24)], 2.6, (170, 178, 196), (130, 138, 160))           # antenna
    _disc(body, 58, 8, 5, 5, (255, 132, 140), (226, 72, 96), outline=(170, 60, 80, 150))
    for x in (24, 92):                                                                 # ears
        _disc(body, x, 47, 6.5, 8, (224, 230, 240), (170, 178, 198), outline=line)
    head = _mask(lambda d: d.rounded_rectangle(_b(26, 22, 90, 74), radius=_b(22)[0], fill=255))
    _paint(body, head, shell, shell2, outline=line, shine=(32, 26, 62, 40))
    face = _mask(lambda d: d.rounded_rectangle(_b(34, 32, 82, 64), radius=_b(14)[0], fill=255))
    _paint(body, face, (44, 50, 78), (18, 20, 36), rim=0.2, shine=(38, 34, 60, 42), shine_alpha=70)
    d = ImageDraw.Draw(body)
    for x in (47, 69):
        if blink:
            d.arc(_b(x - 5.5, 42, x + 5.5, 52), 200, 340, fill=glow, width=_w(2))
        else:
            d.rounded_rectangle(_b(x - 4, 40, x + 4, 52), radius=_b(4)[0], fill=glow)
            d.ellipse(_b(x - 1.6, 42, x + 1.4, 45), fill=(220, 252, 255, 255))
    d.arc(_b(53, 51, 63, 59), 25, 155, fill=glow, width=_w(1.8))
    _cheeks(body, (40, 76), 55, (255, 120, 170, 90))
    _hand_shadows(hands, HANDS)
    for x in HANDS:
        _disc(hands, x, EDGE + 1, 8, 7, shell, shell2, outline=line)
        hd = ImageDraw.Draw(hands)
        for f in (-3.5, 0, 3.5):                                                        # finger grooves
            hd.line(_b(x + f, EDGE + 3, x + f, EDGE + 7), fill=(150, 158, 182, 200), width=_w(1))
    return body, hands


def _snowman(blink):
    body, hands = Image.new("RGBA", _size()), Image.new("RGBA", _size())
    snow, snow2, line = (255, 255, 255), (208, 222, 242), (150, 172, 204, 160)
    red, red2 = (240, 82, 92), (186, 38, 58)
    for x0, x in ((32, HANDS[0]), (84, HANDS[1])):                                       # stick arms
        _stroke(body, [(x0, 80), ((x0 + x) / 2, 83), (x, EDGE + 1)], 3, (150, 100, 62), (104, 66, 38))
    ball = _above_edge(_mask(lambda d: d.ellipse(_b(20, 62, 96, 138), fill=255)))
    _paint(body, ball, snow, snow2, outline=line, shine=(28, 66, 52, 76))
    head = _mask(lambda d: d.ellipse(_b(32, 20, 84, 72), fill=255))
    _paint(body, head, snow, snow2, outline=line, shine=(38, 24, 58, 40))
    # beanie with a pompom
    hat = _mask(lambda d: d.chord(_b(33, 4, 83, 56), 180, 360, fill=255))
    hat.paste(0, (0, round(31 * S), W * S, H * S))
    _paint(body, hat, red, red2, shine=(40, 8, 58, 20))
    cuff = _mask(lambda d: d.rounded_rectangle(_b(31, 25, 85, 35), radius=_b(5)[0], fill=255))
    _paint(body, cuff, (252, 246, 244), (222, 212, 214), outline=(200, 150, 150, 140), shine=None)
    _disc(body, 58, 5, 6, 6, (255, 255, 255), (220, 228, 240), outline=line)
    _eyes(body, (49, 67), 45, 3.4, 4, blink, (38, 42, 56, 255))
    _cheeks(body, (41, 75), 54)
    nose = _mask(lambda d: d.polygon([_b(57, 49), _b(57, 55.5), _b(73, 53.5)], fill=255))
    _paint(body, nose, (255, 166, 64), (236, 112, 30), rim=0.2)
    d = ImageDraw.Draw(body)
    for i in range(5):                                                                 # coal smile
        a = math.radians(30 + i * 30)
        cx, cy = 58 + math.cos(a) * 8, 57 + math.sin(a) * 4.5
        d.ellipse(_b(cx - 1.1, cy - 1.1, cx + 1.1, cy + 1.1), fill=(38, 42, 56, 255))
    scarf = _mask(lambda d: (d.rounded_rectangle(_b(33, 66, 83, 76), radius=_b(5)[0], fill=255),
                             d.rounded_rectangle(_b(66, 70, 76, EDGE + 4), radius=_b(4)[0], fill=255)))
    _paint(body, _above_edge(scarf), red, red2, shine=(38, 66, 60, 70))
    stripes = Image.new("RGBA", _size())
    sd = ImageDraw.Draw(stripes)
    for y in (77, 83):
        sd.rectangle(_b(66, y, 76, y + 2), fill=(255, 255, 255, 220))
    stripes.putalpha(ImageChops.multiply(stripes.getchannel("A"), _above_edge(scarf)))
    body.alpha_composite(stripes)
    _hand_shadows(hands, HANDS)
    for x in HANDS:                                                                     # mittens
        _disc(hands, x, EDGE + 1, 8, 6.5, red, red2, outline=(150, 30, 50, 140))
    return body, hands


def _astronaut(blink):
    body, hands = Image.new("RGBA", _size()), Image.new("RGBA", _size())
    suit, suit2, line = (250, 251, 255), (204, 210, 230), (128, 138, 172, 160)
    for x0, x in ((38, HANDS[0]), (78, HANDS[1])):                                      # arms
        _stroke(body, [(x0, 80), (x, EDGE + 1)], 8, suit, suit2, outline=line)
    shoulders = _above_edge(_mask(lambda d: d.rounded_rectangle(_b(30, 68, 86, EDGE + 16), radius=_b(16)[0], fill=255)))
    _paint(body, shoulders, suit, suit2, outline=line, shine=(36, 70, 60, 78))
    _disc(body, 70, 80, 3.6, 3.6, (90, 130, 255), (60, 90, 210), rim=0.2, shine=False)  # mission patch
    for x in (22, 94):                                                                 # helmet ears
        _disc(body, x, 42, 5, 8, (220, 226, 240), (170, 178, 202), outline=line)
    helmet = _mask(lambda d: d.ellipse(_b(23, 6, 93, 76), fill=255))
    _paint(body, helmet, suit, suit2, outline=line, shine=(30, 12, 56, 34))
    visor = _mask(lambda d: d.rounded_rectangle(_b(32, 20, 84, 64), radius=_b(21)[0], fill=255))
    _paint(body, visor, (54, 70, 150), (14, 18, 52), rim=0.25)
    d = ImageDraw.Draw(body)
    for sx, sy, r in ((70, 26, .9), (77, 36, .7), (40, 54, .7)):                      # stars in the visor
        d.ellipse(_b(sx - r, sy - r, sx + r, sy + r), fill=(255, 255, 255, 170))
    _eyes(body, (49, 67), 42, 4, 5, blink, (240, 246, 255, 255))
    _smile(body, 58, 51, 3.6, (240, 246, 255, 255))
    reflection = _mask(lambda d: d.arc(_b(36, 23, 80, 70), 200, 255, fill=200, width=_w(3.4)))
    reflection = ImageChops.multiply(_blur(reflection, 0.6), visor)
    body.alpha_composite(_tint((255, 255, 255), reflection))
    _hand_shadows(hands, HANDS)
    for x in HANDS:                                                                     # gloves
        _disc(hands, x, EDGE - 4, 7.5, 4, (120, 150, 255), (80, 104, 220), rim=0.2, shine=False)  # cuff
        _disc(hands, x, EDGE + 1, 8.5, 7, suit, suit2, outline=line)
    return body, hands


def _cat(blink):
    body, hands = Image.new("RGBA", _size()), Image.new("RGBA", _size())
    fur, fur2, line = (252, 184, 104), (220, 132, 62), (170, 100, 50, 150)
    cream = (255, 244, 228)
    shoulders = _above_edge(_mask(lambda d: d.rounded_rectangle(_b(32, 66, 84, EDGE + 14), radius=_b(16)[0], fill=255)))
    _paint(body, shoulders, fur, fur2, outline=line, shine=(38, 70, 58, 78))
    for sign in (-1, 1):                                                               # ears
        ear = _mask(lambda d, sg=sign: d.polygon([_b(58 + sg * 14, 30), _b(58 + sg * 31, 8), _b(58 + sg * 33, 38)], fill=255))
        _paint(body, ear.filter(ImageFilter.MaxFilter(9)), fur, fur2, outline=line, rim=0.3)
        inner = _mask(lambda d, sg=sign: d.polygon([_b(58 + sg * 19, 30), _b(58 + sg * 29, 15), _b(58 + sg * 30, 34)], fill=255))
        _paint(body, inner.filter(ImageFilter.MaxFilter(5)), (255, 170, 180), (240, 130, 150), rim=0)
    head = _mask(lambda d: d.ellipse(_b(24, 20, 92, 76), fill=255))
    _paint(body, head, fur, fur2, outline=line, shine=(32, 24, 58, 40))
    stripes = _mask(lambda d: [d.line(_b(58 + dx, 21, 58 + dx * 0.6, 31), fill=150, width=_w(2.6)) for dx in (-7, 0, 7)])
    body.alpha_composite(_tint((196, 110, 48), ImageChops.multiply(_blur(stripes, 0.5), head)))
    muzzle = _mask(lambda d: (d.ellipse(_b(44, 50, 60, 66), fill=255), d.ellipse(_b(56, 50, 72, 66), fill=255)))
    _paint(body, muzzle, cream, (240, 226, 210), rim=0.15)
    _eyes(body, (45, 71), 44, 4.4, 5.4, blink, (46, 40, 36, 255))
    _cheeks(body, (35, 81), 54)
    d = ImageDraw.Draw(body)
    d.polygon([_b(55, 52), _b(61, 52), _b(58, 56)], fill=(236, 120, 140, 255))         # nose
    for cx in (55, 61):                                                                # "w" mouth
        d.arc(_b(cx - 3, 54, cx + 3, 60), 20, 160, fill=(90, 60, 50, 255), width=_w(1.3))
    for sign in (-1, 1):                                                               # whiskers
        for dy in (-1.5, 2):
            d.line(_b(58 + sign * 14, 57 + dy, 58 + sign * 27, 55 + dy * 2), fill=(120, 80, 60, 170), width=_w(0.9))
    _hand_shadows(hands, HANDS)
    for x in HANDS:                                                                     # paws with toe lines
        _disc(hands, x, EDGE + 1, 8.5, 7, cream, (236, 214, 196), outline=line)
        hd = ImageDraw.Draw(hands)
        for f in (-3, 3):
            hd.line(_b(x + f, EDGE + 3, x + f, EDGE + 7), fill=(200, 160, 140, 220), width=_w(1))
    return body, hands


def _penguin(blink):
    body, hands = Image.new("RGBA", _size()), Image.new("RGBA", _size())
    ink, ink2, line = (64, 74, 100), (30, 34, 50), (20, 22, 34, 150)
    snow = (255, 255, 255)
    shape = _above_edge(_mask(lambda d: (d.ellipse(_b(26, 12, 90, 78), fill=255),
                                         d.rounded_rectangle(_b(24, 46, 92, EDGE + 16), radius=_b(24)[0], fill=255))))
    _paint(body, shape, ink, ink2, outline=line, shine=(34, 16, 56, 34), shine_alpha=110)
    face = _mask(lambda d: (d.ellipse(_b(32, 28, 60, 62), fill=255), d.ellipse(_b(56, 28, 84, 62), fill=255),
                            d.ellipse(_b(36, 44, 80, 80), fill=255)))
    belly = _above_edge(_mask(lambda d: d.ellipse(_b(36, 56, 80, EDGE + 30), fill=255)))
    _paint(body, ImageChops.lighter(face, belly), snow, (222, 228, 240), rim=0.3)
    _eyes(body, (47, 69), 44, 4.2, 5.2, blink, (30, 32, 44, 255))
    _cheeks(body, (38, 78), 55)
    beak = _mask(lambda d: d.polygon([_b(51, 52), _b(65, 52), _b(58, 61)], fill=255))
    _paint(body, beak.filter(ImageFilter.MaxFilter(5)), (255, 186, 70), (240, 130, 40), rim=0.2)
    _hand_shadows(hands, HANDS)
    for x in HANDS:                                                                     # flippers
        _disc(hands, x, EDGE + 1, 9, 6.5, ink, ink2, outline=line)
    return body, hands


def _pumpkin(blink):
    body, hands = Image.new("RGBA", _size()), Image.new("RGBA", _size())
    orange, orange2, line = (255, 160, 60), (220, 100, 30), (160, 70, 20, 150)
    vine, vine2 = (120, 180, 90), (70, 130, 60)
    for x0, x in ((40, HANDS[0]), (76, HANDS[1])):                                     # vine arms
        _stroke(body, [(x0, 74), ((x0 + x) / 2, 84), (x, EDGE + 1)], 4, vine, vine2)
    for cx, w in ((40, 34), (76, 34), (58, 38)):                                       # three lobes
        lobe = _mask(lambda d, cx=cx, w=w: d.ellipse(_b(cx - w / 2 - 6, 22, cx + w / 2 + 6, 82), fill=255))
        _paint(body, lobe, orange, orange2, outline=line, rim=0.5, shine=(cx - 12, 28, cx, 44), shine_alpha=90)
    _stroke(body, [(58, 24), (60, 14), (66, 9)], 5, (130, 160, 80), (90, 110, 50))     # stem
    leaf = _mask(lambda d: d.ellipse(_b(64, 12, 82, 22), fill=255))
    _paint(body, leaf, vine, vine2, rim=0.3)
    d = ImageDraw.Draw(body)
    glow = (255, 214, 96, 255)
    for x in (45, 71):                                                                  # carved eyes
        if blink:
            d.line(_b(x - 6, 46, x + 6, 46), fill=(70, 30, 10, 255), width=_w(2.4))
        else:
            d.polygon([_b(x - 7, 51), _b(x + 7, 51), _b(x, 39)], fill=(70, 30, 10, 255))
            d.polygon([_b(x - 4, 50), _b(x + 4, 50), _b(x, 44)], fill=glow)
    mouth = [(40, 60), (46, 66), (52, 61), (58, 67), (64, 61), (70, 66), (76, 60), (70, 71), (58, 74), (46, 71)]
    d.polygon([_b(x, y) for x, y in mouth], fill=(70, 30, 10, 255))
    d.polygon([_b(x, y + 2) for x, y in mouth[1:6]] + [_b(58, 70)], fill=(255, 190, 80, 200))
    _hand_shadows(hands, HANDS)
    for x in HANDS:                                                                     # leafy mitts
        _disc(hands, x, EDGE + 1, 8.5, 6.5, vine, vine2, outline=(60, 100, 50, 150))
    return body, hands


def _frog(blink):
    body, hands = Image.new("RGBA", _size()), Image.new("RGBA", _size())
    green, green2, line = (150, 220, 110), (84, 170, 80), (60, 120, 60, 150)
    shape = _above_edge(_mask(lambda d: (d.ellipse(_b(20, 34, 96, 86), fill=255),
                                         d.rounded_rectangle(_b(26, 60, 90, EDGE + 14), radius=_b(18)[0], fill=255))))
    for x in (40, 76):                                                                  # eye bumps
        _disc(body, x, 32, 14, 13, green, green2, outline=line)
    _paint(body, shape, green, green2, outline=line, shine=(30, 38, 56, 52))
    for x in (40, 76):
        bump = _mask(lambda d, x=x: d.ellipse(_b(x - 14, 19, x + 14, 45), fill=255))
        _paint(body, bump, green, green2, rim=0.2, shine=(x - 9, 22, x, 30))
        _disc(body, x, 31, 9, 9, (255, 255, 255), (230, 236, 230), rim=0.2, shine=False)
    _eyes(body, (40, 76), 32, 5, 6, blink, (30, 40, 30, 255))
    belly = _above_edge(_mask(lambda d: d.ellipse(_b(38, 66, 78, EDGE + 22), fill=255)))
    _paint(body, belly, (230, 246, 190), (204, 230, 160), rim=0.2)
    _cheeks(body, (32, 84), 58)
    ImageDraw.Draw(body).arc(_b(36, 40, 80, 64), 30, 150, fill=(40, 90, 40, 255), width=_w(1.8))   # big smile
    _hand_shadows(hands, HANDS)
    for x in HANDS:                                                                     # webbed feet
        _disc(hands, x, EDGE + 1, 9, 6, green, green2, outline=line)
        hd = ImageDraw.Draw(hands)
        for f in (-5, 0, 5):
            hd.ellipse(_b(x + f - 2, EDGE + 4, x + f + 2, EDGE + 8), fill=(120, 200, 96, 255))
    return body, hands


_DRAW = {"ghost": _ghost, "robot": _robot, "snowman": _snowman, "astronaut": _astronaut,
         "cat": _cat, "penguin": _penguin, "pumpkin": _pumpkin, "frog": _frog}
# Settings order and names.
MASCOTS = [("", "None"), ("ghost", "Ghost"), ("cat", "Cat"), ("robot", "Robot"),
           ("penguin", "Penguin"), ("snowman", "Snowman"), ("pumpkin", "Pumpkin"),
           ("astronaut", "Astronaut"), ("frog", "Frog")]


def mascot_parts(name: str, blink: bool = False):
    """(body, hands) at W x H, or None for an unknown mascot."""
    key = ("parts", name, blink)
    if key not in _cache:
        draw = _DRAW.get(name)
        if draw is None:
            _cache[key] = None
        else:
            body, hands = (part.resize((W, H), Image.Resampling.LANCZOS) for part in draw(blink))
            body.paste((0, 0, 0, 0), (0, EDGE, W, H))      # the body is behind the widget
            _cache[key] = body, hands
    return _cache[key]


def mascot_image(name: str, size: int | None = None, blink: bool = False) -> Image.Image | None:
    """The mascot in its holding pose (W x H), or scaled to `size` wide for previews."""
    key = (name, size, blink)
    if key not in _cache:
        parts = mascot_parts(name, blink)
        if parts is None:
            _cache[key] = None
        else:
            image = parts[0].copy()
            image.alpha_composite(parts[1])
            if size:
                image = image.resize((size, round(size * H / W)), Image.Resampling.LANCZOS)
            _cache[key] = image
    return _cache[key]


def paint_mascot(canvas, x, y, name: str, size: int, bob: bool = False, tag: str = "mascot"):
    """A still preview (Settings card)."""
    from PIL import ImageTk
    image = mascot_image(name, size)
    if image is None:
        return None
    photo = ImageTk.PhotoImage(image, master=canvas)
    refs = canvas.__dict__.setdefault("_mascot_refs", [])
    refs.append(photo)
    del refs[:-8]
    return canvas.create_image(x, y, image=photo, tags=tag)


TOP = 34                    # room above the mascot in its window (hops, music notes)
HIDE = 92                   # sunk this far, the mascot is fully behind the widget
PEEK = 34                   # sunk this far, only the top of its head and eyes show
QUIET_S = 3.0               # music stopped this long: duck down behind the player


def wave(p: float) -> tuple[float, float]:
    """(lift in px, tilt in degrees) of a waving hand at progress p 0..1."""
    if not 0 <= p <= 1:
        return 0.0, 0.0
    up = min(1.0, p / 0.18, (1 - p) / 0.18)                # raise, wave, lower
    up = up * up * (3 - 2 * up)
    return -24 * up, math.sin(p * math.pi * 7) * 26 * up


NOTE_LIFE = 2.2             # seconds a music note floats
SLIP_S, BOO_S, SHIMMY_S, BOING_S = 2.0, 1.5, 0.8, 0.85
SLEEPY_S = 90.0             # quiet this long: it peeks half asleep


def slip(p: float) -> tuple[float, float, float]:
    """An almost-fall at progress p 0..1: (swing in degrees around the hand that
    still holds on, opacity of the hand that slipped, "!" opacity).
    The hand lets go, the body swings down like a pendulum and dangles, the
    hand grabs the edge again and it hauls itself back up."""
    from desktop_widgets.ui.motion import ease_out, ease_back
    A = 30.0
    if not 0 <= p <= 1:
        return 0.0, 1.0, 0.0
    mark = max(0.0, min(1.0, (p - 0.03) / 0.05, (0.66 - p) / 0.06))
    if p < 0.07:                                   # lets go
        k = p / 0.07
        return A * 0.35 * k * k, 1 - k, mark
    if p < 0.24:                                   # swings down
        return A * (0.35 + 0.65 * ease_out((p - 0.07) / 0.17)), 0.0, mark
    if p < 0.6:                                    # dangles
        q = p - 0.24
        return A + 7 * math.sin(q * 34) * math.exp(-q * 7), 0.0, mark
    if p < 0.72:                                   # grabs the edge again
        return A, min(1.0, (p - 0.6) / 0.06), mark
    k = (p - 0.72) / 0.28                          # hauls itself up, with a bounce
    return A * (1 - ease_back(k, 1.8)), 1.0, mark


def shimmy(p: float) -> tuple[float, float]:
    """A happy wiggle for a new song: (tilt, lift)."""
    if not 0 <= p <= 1:
        return 0.0, 0.0
    return math.sin(p * math.pi * 6) * 10 * (1 - p), -5 * math.sin(math.pi * p)


def boing(p: float) -> tuple[float, float, float]:
    """Squash and stretch jump: (x scale, y scale, lift)."""
    from desktop_widgets.ui.motion import ease_out
    if not 0 <= p <= 1:
        return 1.0, 1.0, 0.0
    if p < 0.2:                                    # crouch
        k = math.sin(p / 0.2 * math.pi / 2)
        return 1 + 0.1 * k, 1 - 0.14 * k, 0.0
    if p < 0.6:                                    # up, stretched
        k = (p - 0.2) / 0.4
        sq = 1 - abs(2 * k - 1)
        return 1 - 0.06 * sq, 1 + 0.12 * sq, -14 * math.sin(math.pi * k)
    if p < 0.78:                                   # land with a squash
        k = math.sin((p - 0.6) / 0.18 * math.pi)
        return 1 + 0.08 * k, 1 - 0.1 * k, 0.0
    return 1.0, 1.0, 0.0


def boo(p: float) -> tuple[float, float]:
    """Pop up from a peek: (sink, how much both hands are up)."""
    from desktop_widgets.ui.motion import ease_out
    if not 0 <= p <= 1:
        return PEEK, 0.0
    if p < 0.1:
        return PEEK * (1 - ease_out(p / 0.1)), ease_out(p / 0.1)
    if p < 0.62:
        return 0.0, 1.0
    k = min(1.0, (p - 0.62) / 0.2)
    return HIDE * k * k, 1 - k


def drum(seconds: float, energy: float) -> tuple[float, float]:
    """(left, right) hand lift in px: they tap the widget's edge in turn, on the beat."""
    beat = seconds * math.pi * 110 / 60
    left = -3.0 * max(0.0, math.sin(beat)) ** 2 * energy
    right = -3.0 * max(0.0, -math.sin(beat)) ** 2 * energy
    return left, right


def pose(seconds: float, energy: float) -> tuple[float, float]:
    """(tilt in degrees, vertical offset in px) at a moment in time.

    energy 0 = idle (slow breathing), 1 = dancing: a smooth side-to-side sway at
    about 110 bpm that lifts a little at each end, like stepping to the beat."""
    beat = seconds * math.pi * 110 / 60               # one sway (left and back) every two beats
    angle = math.sin(beat) * 4.0 * energy
    lift = -(1 - math.cos(2 * beat)) / 2 * 3.0 * energy
    breathe = math.sin(seconds * 2 * math.pi * 0.3) * 1.0 * (1 - energy)
    return angle, lift + breathe


class Companion:
    """The chosen mascot holding on to a widget (normally the media player)."""

    FRAME_MS = 33

    def __init__(self, mgr):
        self.mgr = mgr
        self.window = None
        self.name = ""
        self.energy = 0.0                # eases between idle (0) and dancing (1)
        self._t0 = time.perf_counter()
        self._blink_at = self._t0 + random.uniform(2, 5)
        self._blink_until = 0.0
        self._last = None
        self._after = None
        self._song = None
        self._hop_t0 = None
        self._notes: list = []
        self._next_note = 0.0
        self._font = None
        # Antics: it hides behind the player when the music stops, peeks over
        # now and then, waves when it comes up and sometimes almost falls.
        from desktop_widgets.ui.motion import Spring
        self.sink = Spring(HIDE, stiffness=70, damping=0.5)
        self._quiet_since = self._t0 - QUIET_S     # starts out tucked away
        self._peek_at = self._t0 + random.uniform(2.5, 5)
        self._peek_until = 0.0
        self._wave_t0 = None
        self._slip_t0 = None
        self._slip_side = 1
        self._next_slip = self._t0 + random.uniform(20, 40)   # the next trick while dancing
        self._trick = None                                     # ("slip"|"boing"|"shimmy", start)
        self._boo_t0 = None
        self._next_z = 0.0
        self._clock = self._t0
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
        # Hidden and still behind the player: check 4 times a second, not 30.
        resting = self.sink.target == HIDE and self.sink.value >= HIDE - 0.5
        fast = self.window is not None and motion.enabled() and not resting
        self._after = self.mgr.root.after(self.FRAME_MS if fast else 250, self._tick)

    @staticmethod
    def position(host):
        """Window position: top left of the host, hands on its top edge (the
        window has TOP px of extra room above the mascot for hops and notes)."""
        return host._win_x() + 4, host._win_y() - EDGE + OVERLAP - TOP

    def _note_font(self):
        if self._font is None:
            from PIL import ImageFont
            try:
                self._font = ImageFont.truetype("seguisym.ttf", 15)
            except OSError:
                self._font = ImageFont.load_default()
        return self._font

    def _music(self, host, now, playing):
        """Notice the song changing (a hop or a shimmy) and puff out music notes."""
        track = getattr(host, "_track", None)
        title = getattr(track, "title", "") if track is not None else ""
        if title and self._song is not None and title != self._song and self._trick is None:
            if random.random() < 0.5:
                self._hop_t0 = now
            else:
                self._trick = ("shimmy", now)
        self._song = title or self._song
        if playing and self.energy > 0.8 and now >= self._next_note:
            self._next_note = now + random.uniform(1.1, 1.9)
            self._notes.append((now, random.choice("\u266a\u266b"), random.uniform(-1, 1), None))
        self._notes = [n for n in self._notes if now - n[0] < NOTE_LIFE]

    def _sleepy(self, now):
        return self._quiet_since is not None and now - self._quiet_since > SLEEPY_S

    def _paint_notes(self, frame, now):
        from desktop_widgets import config
        try:
            accent = config.get_theme(self.mgr.data).accent
        except Exception:
            accent = "#60cdff"
        rgb = tuple(int(accent.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
        draw = ImageDraw.Draw(frame)
        for born, glyph, side, color in self._notes:
            p = (now - born) / NOTE_LIFE
            alpha = round(255 * min(1.0, p * 5) * min(1.0, (1 - p) * 2.5))
            x = W - 22 + side * 6 + math.sin(p * math.pi * 2 + side) * 5
            y = TOP + 26 - p * 44
            draw.text((x, y), glyph, font=self._note_font(), fill=(color or rgb) + (alpha,), anchor="mm")

    def _paint_word(self, frame, text, x, y, alpha, size=15):
        """A little comic word ("!", "Boo!") with a dark outline, readable anywhere."""
        if alpha <= 0.02:
            return
        from PIL import ImageFont
        key = ("word", size)
        font = _cache.get(key)
        if font is None:
            try:
                font = ImageFont.truetype("segoeuib.ttf", size)
            except OSError:
                font = ImageFont.load_default()
            _cache[key] = font
        layer = Image.new("RGBA", frame.size)
        ImageDraw.Draw(layer).text((x, y), text, font=font, fill=(255, 196, 60, 255), anchor="mm",
                                   stroke_width=2, stroke_fill=(40, 30, 20, 255))
        if alpha < 1:
            layer.putalpha(layer.getchannel("A").point(lambda v: round(v * alpha)))
        frame.alpha_composite(layer)

    def _antics(self, host, now, playing, animate):
        """Decide where the mascot should be and start waves, peeks and tricks."""
        dt, self._clock = min(0.1, now - self._clock), now
        media = hasattr(host, "_track")
        if playing or not media:
            self._quiet_since = None
            up = True
        else:
            if self._quiet_since is None:
                self._quiet_since = now
            up = now - self._quiet_since < QUIET_S
        if not animate:
            self.sink.snap(0.0 if up else HIDE)
            self._wave_t0 = self._slip_t0 = self._boo_t0 = self._trick = None
            return
        if self._trick is not None:
            name, start = self._trick
            if now - start > {"slip": SLIP_S, "boing": BOING_S, "shimmy": SHIMMY_S}[name]:
                self._trick = None
        if up:
            self._boo_t0 = None
            if self.sink.target != 0.0 and self.sink.value > 30:
                self._wave_t0 = now + 0.5                # say hi once it is up
            self.sink.target = 0.0
            busy = self._wave_t0 is not None or self._trick is not None or self._hop_t0 is not None
            if not busy and self.sink.value < 2 and now >= self._next_slip and playing:
                pick = random.choices(("slip", "boing", "shimmy"), (0.35, 0.4, 0.25))[0]
                self._trick = (pick, now)
                if pick == "slip":
                    self._slip_side = random.choice((-1, 1))
                self._next_slip = now + random.uniform(16, 34)
        else:
            self._trick = None
            peeking = now < self._peek_until
            if not peeking and self.sink.value > HIDE - 2 and now >= self._peek_at:
                self._peek_until = now + random.uniform(2.4, 3.8)
                self._peek_at = self._peek_until + random.uniform(8, 18)
                peeking = True
                if not self._sleepy(now) and random.random() < 0.35:
                    self._boo_t0 = now + 1.0             # peek... then BOO!
            if self.sink.target == 0.0:          # just ducked: wait a bit before peeking
                self._peek_at = max(self._peek_at, now + random.uniform(5, 10))
            self.sink.target = PEEK if peeking else HIDE
        if self._boo_t0 is not None and now >= self._boo_t0:
            p = (now - self._boo_t0) / BOO_S
            if p >= 1:
                self._boo_t0 = None
                self._peek_until = now
                self.sink.snap(HIDE)
            else:
                self.sink.snap(boo(p)[0])
                self.sink.target = self.sink.value
                return
        self.sink.step(dt)
        if self._wave_t0 is not None and now - self._wave_t0 > 1.7:
            self._wave_t0 = None

    def _update(self, animate: bool):
        name, host = self._mascot_name(), self._host()
        if not name or host is None:
            self._hide()
            return
        if name != self.name:
            self._hide()
            self.name = name
        x, y = self.position(host)
        self._watch(host)
        if self.window is None:
            from desktop_widgets.ui.layered import LayeredWindow
            self.window = LayeredWindow(self.mgr.root, x, y, W, H + TOP, click_through=True, topmost=False)
        now = time.perf_counter()
        if now >= self._blink_at:
            self._blink_until = now + 0.14
            self._blink_at = now + random.uniform(2.5, 6)
        blink = now < self._blink_until
        playing = self._playing(host)
        target = 1.0 if playing else 0.0
        self.energy += (target - self.energy) * 0.07       # ease into and out of dancing
        if abs(target - self.energy) < 0.01:
            self.energy = target
        self._antics(host, now, playing, animate)
        sink = self.sink.value
        look = {"angle": 0.0, "dy": 0.0, "hop": 0.0, "lift": [0.0, 0.0], "alpha": [1.0, 1.0],
                "wave": (0.0, 0.0), "both_up": 0.0, "pivot": W / 2, "scale": (1.0, 1.0),
                "words": []}
        if animate:
            self._music(host, now, playing)
            look["angle"], look["dy"] = pose(now - self._t0, self.energy)
            look["lift"] = list(drum(now - self._t0, self.energy))
            if self._hop_t0 is not None:
                p = (now - self._hop_t0) / 0.5
                if p >= 1:
                    self._hop_t0 = None
                else:
                    look["hop"] = -11 * math.sin(math.pi * p) * (1 - p * 0.3)
            if sink > PEEK - 4 and self._boo_t0 is None:        # peeking: look left and right
                look["angle"] += math.sin(now * 2.4) * 4
            if self._sleepy(now) and sink < HIDE - 10:
                blink = True                                     # half asleep...
                if now >= self._next_z:
                    self._next_z = now + 0.9
                    self._notes.append((now, "z", random.uniform(-1, 1), (170, 176, 196)))
            if self._wave_t0 is not None:
                look["wave"] = wave((now - self._wave_t0) / 1.6)
                look["lift"][1] = 0.0
            if self._boo_t0 is not None and now >= self._boo_t0:
                p = (now - self._boo_t0) / BOO_S
                look["both_up"] = boo(p)[1]
                look["words"].append(("Boo!", W / 2 + 30, TOP + 8, min(1.0, look["both_up"] * 2)))
                blink = False
            if self._trick is not None:
                trick, start = self._trick
                if trick == "slip":
                    swing, hand_alpha, mark = slip((now - start) / SLIP_S)
                    side = self._slip_side                  # +1: the right hand slips
                    look["angle"] = -swing * side
                    look["pivot"] = HANDS[0] if side > 0 else HANDS[1]
                    look["dy"] = 0.0
                    look["lift"] = [0.0, 0.0]
                    look["alpha"][1 if side > 0 else 0] = hand_alpha
                    look["words"].append(("!", W / 2 + 34 * side, TOP + 4, mark))
                    blink = False
                elif trick == "boing":
                    sx, sy, lift = boing((now - start) / BOING_S)
                    look["scale"], look["hop"] = (sx, sy), lift
                elif trick == "shimmy":
                    tilt, lift = shimmy((now - start) / SHIMMY_S)
                    look["angle"] += tilt
                    look["hop"] = lift
        else:
            self._notes = []
        if not playing and animate:
            self._notes = [n for n in self._notes if now - n[0] < NOTE_LIFE]
        # Hands let go as the body sinks below the edge (gone when hidden).
        grip = max(0.0, min(1.0, (62 - sink) / 14))
        notes = tuple((round(now - n[0], 2)) for n in self._notes)
        state = (name, blink, x, y, round(sink, 1), notes, round(grip, 2),
                 repr({k: (tuple(round(v, 2) for v in val) if isinstance(val, (list, tuple))
                           and val and isinstance(val[0], (int, float)) else val)
                       for k, val in look.items()}))
        if state != self._last:
            frame = self._compose(name, blink, sink, grip, look)
            if self._notes:
                self._paint_notes(frame, now)
            for text, wx, wy, alpha in look["words"]:
                self._paint_word(frame, text, wx, wy, alpha)
            self.window.show(frame, x, y)
            self._last = state
        self._keep_above(host)

    def _compose(self, name, blink, sink, grip, look):
        """One frame: body (squashed, swayed, sunk, cut at the edge) and both hands."""
        body, hands = mascot_parts(name, blink)
        # never higher than "fully up": the body's cut-off bottom must stay behind the edge
        angle, dy = look["angle"], look["dy"] + max(-1.0, sink)
        sx, sy = look["scale"]
        if sx != 1.0 or sy != 1.0 or angle or dy:
            body = body.convert("RGBa")
            if sx != 1.0 or sy != 1.0:              # squash and stretch from the edge line
                cx = W / 2
                body = body.transform((W, H), Image.Transform.AFFINE,
                                      (1 / sx, 0, cx * (1 - 1 / sx), 0, 1 / sy, EDGE * (1 - 1 / sy)),
                                      Image.Resampling.BICUBIC)
            # Sway (or swing from one hand), sub-pixel smooth and premultiplied.
            body = body.rotate(angle, resample=Image.Resampling.BICUBIC,
                               center=(look["pivot"], EDGE), translate=(0, dy)).convert("RGBA")
            body.paste((0, 0, 0, 0), (0, EDGE, W, H))        # nothing of the body over the widget
        frame = Image.new("RGBA", (W, H + TOP))
        hy = round(look["hop"])
        frame.alpha_composite(body, (0, TOP + hy))
        if grip <= 0.01:
            return frame
        half = W // 2
        wave_lift, wave_tilt = look["wave"]
        up = look["both_up"]
        for side in (0, 1):
            hand = hands.crop((side * half, 0, W if side else half, H))
            offset = round(look["lift"][side])
            tilt = 0.0
            if up:                                    # both hands up: "Boo!"
                offset, tilt = round(-22 * up), (18 if side else -18) * up
            elif side == 1 and wave_lift:             # waving hello
                offset, tilt = round(wave_lift), wave_tilt
            if tilt:
                hand = hand.convert("RGBa").rotate(tilt, resample=Image.Resampling.BICUBIC,
                                                   center=(HANDS[side] - side * half, EDGE)).convert("RGBA")
            a = look["alpha"][side] * grip
            if a < 0.99:
                hand.putalpha(hand.getchannel("A").point(lambda v, a=a: round(v * a)))
            frame.alpha_composite(hand, (side * half, max(0, TOP + hy + offset)))
        return frame

    def _watch(self, host):
        """Follow the host the moment it moves (drag, glide, reflow), not on
        the next animation frame, so the mascot never trails behind."""
        if getattr(self, "_watched", None) is host:
            return
        self._watched = host
        def moved(_event, host=host):
            if self.window is not None and self._watched is host:
                try:
                    self.window.move(*self.position(host))
                except Exception:
                    pass
        host.win.bind("<Configure>", moved, add="+")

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
