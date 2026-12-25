"""make_icon.py — draws the app's icon (exe, tray, windows): python tools/make_icon.py

The sizes Windows uses in the taskbar corner are laid out pixel by pixel, so the
tiles stay sharp there; the larger ones get a soft shadow and a light rim.
"""
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

ICON = Path(__file__).resolve().parents[1] / "desktop_widgets" / "assets" / "icon.ico"
COLORS = (0x38, 0xC6, 0xFF), (0x3F, 0x7B, 0xFF), (0x7A, 0x4D, 0xFF)
# size: (start, end of the wide tile, start of the small ones, end, height of a small one, corner)
SMALL = {16: (3, 8, 10, 13, 4, 1), 20: (4, 10, 12, 16, 5, 1.2), 24: (5, 12, 14, 19, 6, 1.5),
         28: (6, 14, 16, 22, 7, 1.8), 32: (7, 16, 18, 25, 8, 2)}
LARGE = (40, 48, 64, 96, 128, 256)


def _box(size, box, radius, k):
    mask = Image.new("L", (size * k, size * k))
    x1, y1, x2, y2 = (v * k for v in box)
    ImageDraw.Draw(mask).rounded_rectangle((x1, y1, x2 - 1, y2 - 1), radius * k, fill=255)
    return mask


def _gradient(side):
    down = Image.linear_gradient("L").resize((side, side))
    slant = ImageChops.add(down, down.transpose(Image.Transpose.ROTATE_90), 2)
    tables = []
    for c in range(3):
        a, b, z = (color[c] for color in COLORS)
        tables.append([round(a + (b - a) * v / 127.5 if v < 128 else b + (z - b) * (v - 127.5) / 127.5)
                       for v in range(256)])
    return Image.merge("RGB", [slant.point(t) for t in tables])


def draw(size: int) -> Image.Image:
    small = size in SMALL
    k = 16 if small else max(4, 1024 // size)
    side = size * k
    image = Image.new("RGBA", (side, side))

    def fill(mask, color, alpha=1.0):
        nonlocal image
        layer = (color if isinstance(color, Image.Image) else Image.new("RGB", image.size, color)).convert("RGBA")
        layer.putalpha(mask.point(lambda v: round(v * alpha)))
        image = Image.alpha_composite(image, layer)

    if small:
        a, wide, right, z, tall, corner = SMALL[size]
        edge, radius = 0, size * 0.24
        tiles = (a, a, wide, z), (right, a, z, a + tall), (right, z - tall, z, z)
    else:
        snap = (lambda v: round(v * size)) if size <= 48 else (lambda v: v * size)
        edge, radius, corner = 0.04 * size, 0.215 * size, 0.07 * size
        tiles = [tuple(snap(v) for v in b) for b in ((0.235, 0.235, 0.535, 0.765), (0.585, 0.235, 0.765, 0.475),
                                                     (0.585, 0.525, 0.765, 0.765))]
    body = _box(size, (edge, edge, size - edge, size - edge), radius, k)
    fill(body, _gradient(side))
    if not small:
        w = 0.008 * size
        inner = _box(size, (edge + w, edge + w, size - edge - w, size - edge - w), radius - w, k)
        fade = Image.linear_gradient("L").resize((side, side)).point(lambda v: 255 - round(v * 0.75))
        fill(ImageChops.multiply(ImageChops.subtract(body, inner), fade), "#ffffff", 0.55)
    for tile, alpha in zip(tiles, (1, 0.9, 0.72) if small else (1, 0.82, 0.6)):
        mask = _box(size, tile, corner, k)
        if not small:
            shade = ImageChops.offset(mask, 0, round(0.02 * side)).filter(ImageFilter.GaussianBlur(0.025 * side))
            fill(ImageChops.multiply(shade, body), "#000020", 0.32)
        fill(mask, "#ffffff", alpha)
    return image.resize((size, size), Image.Resampling.BOX if size <= 48 else Image.Resampling.LANCZOS)


if __name__ == "__main__":
    images = [draw(s) for s in (*SMALL, *LARGE)]
    images[-1].save(ICON, sizes=[i.size for i in images], append_images=images[:-1])
    print(ICON, f"{ICON.stat().st_size // 1024} KB")
