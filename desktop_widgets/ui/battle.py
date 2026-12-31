"""The battle after "no thanks".

Give feedback (or say no to it) and the hacker comes back: the screen goes
dark, and he is cross about it. A low score hurts his feelings; a high one he
doesn't believe. He talks to you in his comic bubble. You answer him with
buttons, and then it's a battle with big pixels, a box at the bottom where the
text is typed, and moves to pick with the arrow keys or the mouse. It looks like the handheld games of the
early 2000s: bright colours, round boxes, HP bars that go from green to red. Each turn: fight, the bag, your widgets
or run (you can't: he hacked it). He throws viruses at you; your brick cat,
kung fu cat, chair and dog hardly scratch him. With 1 HP left your PC
learns one more move: a black cat that spins round and round to the song and
blows up on him at its drop. The hacker changes, his face comes close... and he
explodes. You win.

Some of it plays real GIFs from Tenor: the kung fu cat, the spinning
cat of the last move (it blows up on the drop), the cat that explodes when
he does, and him lying in his crater after. They are not in the app: they are fetched from Tenor when the battle
starts, kept only while it runs, and if they can't be had (offline, gone) our
own drawings take their place. All the rest is our own: the tune, the sounds,
the pixel letters and pictures.
Esc ends it at any moment. Like the joke, it is drawn in windows of its own on
the main thread, and its sounds play on a thread of their own.
"""
from __future__ import annotations

import io
import math
import queue
import random
import threading
import time
import urllib.request
import wave

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps, ImageSequence, ImageStat

from desktop_widgets.ui.celebration import _asset, _photo, _ready, _soft
from desktop_widgets.ui.prank import BOB, _Bubble, _button, _dark

W, H = 240, 160                                 # the game's own pixels
INK = (40, 40, 48)
WHITE = (248, 248, 248)
SKY = ((216, 232, 248), (248, 248, 240))        # the backdrop, top to bottom
PAD, PAD_RIM, PAD_TOP = (144, 200, 240), (104, 160, 224), (184, 224, 248)      # what they stand on
BOX, BOX_EDGE, BOX_SHADE = (248, 248, 224), (64, 72, 64), (168, 176, 144)       # the HP boxes
BAR_BACK, HP_TAG, HP_LETTERS = (80, 88, 80), (72, 64, 56), (248, 200, 48)
HP_COLOURS = ((88, 208, 120), (248, 200, 48), (232, 72, 56))                    # plenty, half, little
EXP = (64, 152, 240)
SAY, SAY_EDGE, SAY_FRAME, SAY_SHADOW = (40, 88, 112), (56, 56, 64), (216, 184, 104), (96, 112, 128)
MENU_EDGE, MENU_LINE, MENU_TEXT, MENU_SHADOW = (72, 80, 96), (200, 200, 216), (64, 64, 72), (208, 208, 216)
SPECIAL = (216, 64, 160)
CPS = 30                                        # letters typed per second in the box
WAIT_READ = 2.2                                 # a line goes on by itself after this
IDLE = 120.0                                    # nobody picks anything: it ends
RISER, DROP = 30.2, 33.885                      # in the song: the build-up, and the drop
BEAT = 60 / 150

# Each turn: what will your PC do? Fight is the moves; the bag and your widgets
# are jokes that cost no turn; and you can't run: he hacked it.
TOP = ("FIGHT", "BAG", "WIDGETS", "RUN")
MOVES = ("BRICK CAT", "KUNG FU CAT", "CHAIR SPIN", "HAYMAKER")    # one each turn, each once
BAG = ("COFFEE", "MORE RAM", "USB STICK", "BACK")          # each once; back to what you do
ITEMS = {"COFFEE": ("slurp", ("YOUR PC DRANK A HOT COFFEE!", "ITS FANS ARE SPINNING AT 9000 RPM!")),
         "MORE RAM": ("powerup", ("YOU DOWNLOADED MORE RAM!", "...NOTHING HAPPENED.")),
         "USB STICK": ("select", ("YOU PLUGGED IN THE USB STICK.", "IT WAS UPSIDE DOWN. AGAIN."))}
WIDGETS_SAY = ("YOUR WIDGETS ARE TOO SCARED TO COME OUT!", "THEY ARE HIDING ON THE DESKTOP.")
RUNS = (("YOU TRIED TO RUN AWAY...", "HACKERMAN HACKED YOUR PC! YOU CAN'T RUN!"),
        ("YOU TRIED TO RUN AGAIN...", "HACKERMAN: I DELETED YOUR RUN BUTTON. LOL."),
        ("HACKERMAN: THERE IS NO RUNNING FROM HACKERMAN.",))
TURNS = 4
KINDS = {"BRICK CAT": ("BRICK", "THROW IT"), "FIREWALL": ("FIRE", "BLOCK HIM"),
         "FIGHT": ("", "ATTACK!"), "BAG": ("", "ITEMS"), "WIDGETS": ("", "YOUR TEAM"), "RUN": ("", "GET AWAY"),
         "COFFEE": ("", "WAKE UP"), "MORE RAM": ("", "GO FASTER"), "USB STICK": ("", "PLUG IN"), "BACK": ("", ""),
         "KUNG FU CAT": ("FIST", "PUNCH HIM"), "CHAIR SPIN": ("SPIN", "DIZZY HIM"), "HAYMAKER": ("DOG", "FISTS!!!"),
         "OIIA OIIA": ("CAT", "???!!!"), "-": ("", "")}
HITS = {"BRICK CAT": (12, "BONK! RIGHT ON THE HEAD!"),
        "FIREWALL": (11, "HE GOT A LITTLE TOASTY!"),
        "KUNG FU CAT": (9, "WA-TAAA! A FLURRY OF PAWS!"),
        "CHAIR SPIN": (8, "HACKERMAN GOT SO DIZZY!"),
        "HAYMAKER": (13, "THE DOG THREW HAYMAKERS! OOF!")}
# His attacks, one a turn: name, your HP after it, what flies at you, and what it did.
ATTACKS = (("TROJAN HORSE", 72, "horse", "IT WAS FULL OF BUGS!"),
           ("SPAM FLOOD", 47, "mail", "YOUR INBOX EXPLODED!"),
           ("RANSOMWARE", 21, "lock", "YOUR FILES ARE LOCKED!"),
           ("POP-UP STORM", 1, "window", "SO. MANY. POP-UPS."))
CAST = 0.4                                      # his laptop sends it off, before each of his attacks
STRIKES = {"horse": (1.55, 2.4), "mail": (1.05, 2.1), "lock": (0.95, 2.4), "window": (1.4, 2.3)}  # hit, and all of it
PUNCHES, FU_LONG = (0.45, 1.35), 1.8           # the kung fu cat: punching from, until; all of it
FU_GIF = (0.3, 2.8, 3.1)                        # the same, when it is the GIF
FLIES = 1.2                                     # the spinning cat flies at him this long before the drop
FU_SPEED = 1.25                                 # the GIF a bit faster: more punches
# Moves that are a GIF: which one, (hits from, until, all of it), how many hits, how fast it plays.
# Without the GIF (offline) the battle draws them itself, as long as DRAWN says.
CLIP_MOVES = {"KUNG FU CAT": ("kung_fu", FU_GIF, 10, FU_SPEED),
              "CHAIR SPIN": ("chair", (1.2, 3.3, 3.7), 4, 1.0),
              "HAYMAKER": ("dog", (0.4, 3.4, 3.8), 9, 1.1)}
DRAWN = {"KUNG FU CAT": (*PUNCHES, FU_LONG), "CHAIR SPIN": (0.8, 1.9, 2.2), "HAYMAKER": (0.5, 1.6, 1.9)}
GIFS = {"kung_fu": "https://media.tenor.com/uzCw1a_IdXgAAAAM/cat-ai.gif",          # tenor.com/view/...-13488475315798308216
        "spin": "https://media.tenor.com/OQ8a2F1KMzwAAAAj/maxwell-cat.gif",        # tenor.com/view/...-4111534501392954172
        "boom": "https://media.tenor.com/u2V-6uqJTaoAAAAd/cat-explode.gif",        # tenor.com/view/...-13503338605162614186
        "chair": "https://media.tenor.com/BuzOisM4vwkAAAAj/cat-chair.gif",         # tenor.com/view/...-499000754107367177
        "dog": "https://media.tenor.com/IybTwovgJQIAAAAM/dog-dawg.gif",            # tenor.com/view/...-2532944672966321410
        "yamcha": "https://media.tenor.com/81qX_d9U9GQAAAAM/yamcha-yamcha-death-pose.gif"}     # tenor.com/view/...-15816799
KO_AFTER = 1.2                                  # the smoke of him clears: there he lies
KO_SIZE = (104, 76)                             # a hole in the ground where he stood, not over all of it
MOST_BYTES = 6_000_000
TAUNTS = {1: "HACKERMAN: HAHA! IS THAT ALL YOU'VE GOT?", 2: "HACKERMAN: I AM UNHACKABLE!"}
# What he says about the score you gave: hurt by a low one, and a high one is a lie.
SCORES = {1: ("WHAT?! 'NOT GREAT'?!", "I STOLE YOUR WIDGETS WITH LOVE, AND YOU GIVE ME ONE STAR?!"),
          2: ("'MEH'?! DID YOU SAY MEH?!", "NOBODY CALLS HACKERMAN MEH."),
          3: ("'OKAY'?! JUST OKAY?!", "OKAY IS WHAT YOU SAY ABOUT SOUP."),
          4: ("'GOOD'... ONLY GOOD?", "WHY NOT 'LOVE IT'? WHAT ARE YOU HIDING?"),
          5: ("'LOVE IT'?! LIAR!", "NOBODY IS THAT HAPPY. I HAVE SEEN YOUR DESKTOP.")}
ANSWERS = (("BRING IT ON!", "HAHA! BRAVE... AND FOOLISH."),
           ("UMM... SORRY?", "TOO LATE FOR SORRY!"),
           ("WHO ARE YOU?", "I AM HACKERMAN! AND I CHALLENGE YOU!"))

# ── Pixel letters: 5 by 7, our own ─────────────────────────

_LETTERS = """
A .###. #...# #...# ##### #...# #...# #...#
B ####. #...# #...# ####. #...# #...# ####.
C .###. #...# #.... #.... #.... #...# .###.
D ####. #...# #...# #...# #...# #...# ####.
E ##### #.... #.... ####. #.... #.... #####
F ##### #.... #.... ####. #.... #.... #....
G .###. #...# #.... #.### #...# #...# .####
H #...# #...# #...# ##### #...# #...# #...#
I .###. ..#.. ..#.. ..#.. ..#.. ..#.. .###.
J ..### ...#. ...#. ...#. ...#. #..#. .##..
K #...# #..#. #.#.. ##... #.#.. #..#. #...#
L #.... #.... #.... #.... #.... #.... #####
M #...# ##.## #.#.# #.#.# #...# #...# #...#
N #...# #...# ##..# #.#.# #..## #...# #...#
O .###. #...# #...# #...# #...# #...# .###.
P ####. #...# #...# ####. #.... #.... #....
Q .###. #...# #...# #...# #.#.# #..#. .##.#
R ####. #...# #...# ####. #.#.. #..#. #...#
S .#### #.... #.... .###. ....# ....# ####.
T ##### ..#.. ..#.. ..#.. ..#.. ..#.. ..#..
U #...# #...# #...# #...# #...# #...# .###.
V #...# #...# #...# #...# #...# .#.#. ..#..
W #...# #...# #...# #.#.# #.#.# #.#.# .#.#.
X #...# #...# .#.#. ..#.. .#.#. #...# #...#
Y #...# #...# .#.#. ..#.. ..#.. ..#.. ..#..
Z ##### ....# ...#. ..#.. .#... #.... #####
0 .###. #...# #..## #.#.# ##..# #...# .###.
1 ..#.. .##.. ..#.. ..#.. ..#.. ..#.. .###.
2 .###. #...# ....# ...#. ..#.. .#... #####
3 ##### ...#. ..#.. ...#. ....# #...# .###.
4 ...#. ..##. .#.#. #..#. ##### ...#. ...#.
5 ##### #.... ####. ....# ....# #...# .###.
6 ..##. .#... #.... ####. #...# #...# .###.
7 ##### ....# ...#. ..#.. .#... .#... .#...
8 .###. #...# #...# .###. #...# #...# .###.
9 .###. #...# #...# .#### ....# ...#. .##..
. ..... ..... ..... ..... ..... .##.. .##..
, ..... ..... ..... ..... .##.. ..#.. .#...
! ..#.. ..#.. ..#.. ..#.. ..#.. ..... ..#..
? .###. #...# ....# ...#. ..#.. ..... ..#..
' ..#.. ..#.. .#... ..... ..... ..... .....
: ..... .##.. .##.. ..... .##.. .##.. .....
- ..... ..... ..... ##### ..... ..... .....
+ ..... ..#.. ..#.. ##### ..#.. ..#.. .....
/ ....# ....# ...#. ..#.. .#... #.... #....
( ...#. ..#.. .#... .#... .#... ..#.. ...#.
) .#... ..#.. ...#. ...#. ...#. ..#.. .#...
> .#... .##.. .###. .#### .###. .##.. .#...
~ ..... ..... ##### .###. ..#.. ..... .....
"""
GLYPHS = {}
for _row in _LETTERS.strip().splitlines():
    _char, *_lines = _row.split(" ")
    GLYPHS[_char] = [(x, y) for y, line in enumerate(_lines) for x, c in enumerate(line) if c == "#"]


def _text(d: ImageDraw.ImageDraw, x: int, y: int, text: str, colour=INK, shadow=None) -> None:
    for i, char in enumerate(text):
        dots = GLYPHS.get(char)
        if dots:
            if shadow:
                d.point([(x + 6 * i + dx + 1, y + dy + 1) for dx, dy in dots], fill=shadow)
            d.point([(x + 6 * i + dx, y + dy) for dx, dy in dots], fill=colour)


def _pages(text: str, wide: int = 34) -> list[list[str]]:
    """The text in lines that fit the box, two lines a page."""
    lines = [""]
    for word in text.split(" "):
        if lines[-1] and len(lines[-1]) + 1 + len(word) > wide:
            lines.append(word)
        else:
            lines[-1] = f"{lines[-1]} {word}".strip()
    return [lines[i:i + 2] for i in range(0, len(lines), 2)]


# ── Pixel pictures ─────────────────────────────────────────

def _pixel(image: Image.Image, size: int, colours: int = 24, evil: bool = False) -> Image.Image:
    """A picture in big pixels and few colours, with a dark outline."""
    from PIL import ImageEnhance
    image = image.convert("RGBA")
    image.thumbnail((size, size), Image.Resampling.LANCZOS)
    pad = Image.new("RGBA", (image.width + 2, image.height + 2))
    pad.paste(image, (1, 1))
    alpha = pad.getchannel("A").point(lambda v: 255 if v >= 110 else 0)
    rgb = ImageEnhance.Contrast(ImageEnhance.Color(pad.convert("RGB")).enhance(1.35)).enhance(1.12)
    if evil:                                    # powered up: all red and purple
        rgb = ImageOps.colorize(ImageOps.grayscale(rgb), (40, 0, 56), (255, 120, 96), mid=(184, 24, 96))
    rgb = rgb.quantize(colours, method=Image.Quantize.MEDIANCUT).convert("RGB")
    edge = ImageChops.subtract(alpha.filter(ImageFilter.MaxFilter(3)), alpha)
    rgb.paste(INK, mask=edge)
    return Image.merge("RGBA", (*rgb.split(), ImageChops.lighter(alpha, edge)))


_SMALL = {
    "horse": ((176, 112, 56), ("......##", ".....###", "#######.", "#######.", "#.#..#..", "#.#..#..", "#.#..#..")),
    "mail": ((248, 248, 248), ("########", "##....##", "#.#..#.#", "#..##..#", "#......#", "#......#", "########")),
    "lock": ((240, 184, 40), ("..####..", ".#....#.", ".#....#.", "########", "###..###", "###..###", "########")),
    "window": ((72, 136, 232), ("########", "#####.##", "#......#", "#.####.#", "#......#", "#.###..#", "########")),
    "bug": ((96, 200, 80), ("..#..#..", "...##...", ".######.", "#.####.#", ".######.", "#.####.#", "#..##..#")),
}


def _small(name: str) -> Image.Image:
    """Something he throws: a little picture, twice the size, outlined."""
    colour, rows = _SMALL[name]
    image = Image.new("RGBA", (len(rows[0]) + 2, len(rows) + 2))
    d = ImageDraw.Draw(image)
    for y, row in enumerate(rows):
        for x, c in enumerate(row):
            if c == "#":
                d.point((x + 1, y + 1), fill=colour)
    alpha = image.getchannel("A")
    rim = ImageChops.subtract(alpha.filter(ImageFilter.MaxFilter(3)), alpha)
    image.paste(INK + (255,), mask=rim)
    return image.resize((image.width * 2, image.height * 2), Image.Resampling.NEAREST)


def _outlined(image: Image.Image) -> Image.Image:
    alpha = image.getchannel("A")
    rim = ImageChops.subtract(alpha.filter(ImageFilter.MaxFilter(3)), alpha)
    image.paste(INK + (255,), mask=rim)
    return image


def _horse(open_: bool) -> Image.Image:
    """The Trojan horse: wood, on wheels, with a hatch in its side. Faces left."""
    image = Image.new("RGBA", (38, 34))
    d = ImageDraw.Draw(image)
    wood, dark, light = (184, 120, 60), (120, 72, 32), (224, 168, 104)
    d.line((8, 13, 3, 20), fill=dark, width=2)                         # tail
    d.rectangle((7, 11, 28, 21), fill=wood)                             # body
    d.line((8, 12, 27, 12), fill=light)
    d.polygon([(22, 12), (26, 3), (31, 3), (29, 14)], fill=wood)         # neck
    d.rectangle((26, 1, 35, 7), fill=wood)                              # head
    d.polygon([(27, 1), (28, -2), (30, 1)], fill=dark)                  # ear
    d.point((32, 3), fill=INK)                                          # eye
    for x in (23, 25, 27):
        d.point((x, 6 + (x - 23)), fill=dark)                           # mane
    d.rectangle((9, 21, 11, 26), fill=dark)                             # legs
    d.rectangle((24, 21, 26, 26), fill=dark)
    d.rectangle((5, 26, 31, 27), fill=dark)                             # the plank it stands on
    for cx in (9, 27):
        d.ellipse((cx - 3, 26, cx + 3, 32), fill=(96, 96, 108))         # wheels
        d.point((cx, 29), fill=(200, 200, 210))
    if open_:
        d.rectangle((13, 13, 20, 19), fill=(40, 20, 10))                # the hatch, open
        d.line((13, 13, 13, 19), fill=light)
    else:
        d.rectangle((13, 13, 20, 19), fill=dark)
        d.point((19, 16), fill=(240, 200, 64))
    return ImageOps.mirror(_outlined(image))


def _chair() -> Image.Image:
    """A gaming chair with a cat in it, for CHAIR SPIN without its GIF."""
    image = Image.new("RGBA", (30, 36))
    d = ImageDraw.Draw(image)
    black, red = (44, 44, 52), (200, 40, 48)
    d.rounded_rectangle((7, 0, 23, 20), radius=4, fill=black)            # the back
    d.line((10, 2, 10, 18), fill=red)
    d.line((20, 2, 20, 18), fill=red)
    d.ellipse((9, 6, 21, 16), fill=(240, 160, 72))                       # the cat
    d.polygon([(9, 8), (10, 3), (13, 7)], fill=(240, 160, 72))
    d.polygon([(21, 8), (20, 3), (17, 7)], fill=(240, 160, 72))
    d.point([(13, 10), (17, 10)], fill=INK)
    d.rounded_rectangle((4, 19, 26, 24), radius=2, fill=black)           # the seat
    d.rectangle((14, 24, 16, 29), fill=(120, 120, 130))
    for x in (4, 10, 20, 26):
        d.line((15, 30, x, 32), fill=(120, 120, 130))
        d.ellipse((x - 2, 31, x + 1, 34), fill=black)
    return _outlined(image)


def _fist() -> Image.Image:
    """A dog's paw, thrown hard."""
    image = Image.new("RGBA", (22, 16))
    d = ImageDraw.Draw(image)
    fur = (150, 120, 120)
    d.rectangle((0, 5, 9, 11), fill=fur)
    d.rounded_rectangle((7, 2, 20, 14), radius=4, fill=fur)
    for y in (5, 8, 11):
        d.line((16, y, 19, y), fill=(100, 76, 76))
    d.line((1, 3, 5, 3), fill=WHITE)                                    # speed lines
    d.line((0, 13, 4, 13), fill=WHITE)
    return _outlined(image)


def _padlock() -> Image.Image:
    """A big padlock for the ransomware."""
    image = Image.new("RGBA", (32, 36))
    d = ImageDraw.Draw(image)
    d.arc((7, 1, 25, 21), 180, 360, fill=(176, 176, 188), width=4)
    d.line((7, 11, 7, 15), fill=(176, 176, 188), width=4)
    d.line((24, 11, 24, 15), fill=(176, 176, 188), width=4)
    d.rectangle((2, 14, 29, 34), fill=(240, 184, 40))
    d.line((3, 15, 28, 15), fill=(252, 224, 120))
    d.rectangle((2, 30, 29, 34), fill=(200, 136, 24))
    d.ellipse((13, 19, 18, 24), fill=INK)
    d.rectangle((15, 23, 16, 28), fill=INK)
    return _outlined(image)


def _mini_popup(kind: int) -> Image.Image:
    """A little window, like the ones in the joke before."""
    heads = ((232, 56, 40), (72, 136, 232), (240, 70, 150), (40, 180, 90), (255, 176, 0))
    image = Image.new("RGBA", (28, 20))
    d = ImageDraw.Draw(image)
    d.rectangle((0, 0, 27, 19), fill=(240, 240, 244))
    d.rectangle((0, 0, 27, 4), fill=heads[kind % len(heads)])
    d.rectangle((23, 1, 26, 3), fill=WHITE)
    if kind % 3 == 0:
        d.polygon([(6, 16), (10, 8), (14, 16)], fill=(248, 208, 0))
        d.point((10, 12), fill=INK)
        d.line((17, 9, 25, 9), fill=(120, 120, 130))
        d.line((17, 13, 23, 13), fill=(120, 120, 130))
    elif kind % 3 == 1:
        d.line((4, 9, 23, 9), fill=(120, 120, 130))
        d.rectangle((4, 13, 18, 16), fill=heads[kind % len(heads)])
    else:
        d.rectangle((4, 8, 23, 11), fill=WHITE)
        d.rectangle((4, 8, 4 + kind % 17, 11), fill=(232, 56, 40))
        d.line((4, 15, 16, 15), fill=(120, 120, 130))
    big = Image.new("RGBA", (30, 22))
    big.paste(image, (1, 1))
    return _outlined(big)


# Your PC's screen has a face of its own, and now and then one of your photos:
# each once, at its own moment (see PHOTO_AT). Where the face is in each photo
# (its middle, as parts of the width and height) and how much of the width to show.
MOODS = {"ready": ("mood_ready.png", 0.6, 0.55, 0.9),           # helmet on: here we go
         "happy": ("mood_happy.png", 0.5, 0.5, 1.0),            # your first hit, and the win
         "confused": ("mood_confused.png", 0.5, 0.5, 1.0),      # what is he doing?
         "scared": ("mood_scared.png", 0.5, 0.33, 1.0),         # his first attack landed
         "stressed": ("mood_stressed.png", 0.5, 0.5, 1.0),      # half your HP gone
         "sad": ("mood_banana.png", 0.5, 0.45, 1.0),            # nearly gone
         "crying": ("crying_cat.png", 0.5, 0.45, 1.0),          # 1 HP
         "locked_in": ("mood_locked_in.png", 0.5, 0.5, 1.0)}    # the final move: dead serious
FACES = ("fine", "worried")                     # drawn on the screen between the photos
SCREEN = (9, 6, 68, 52)                         # where the screen is on your PC
PC_AT = (18, 38)                                # and where your PC stands
YOU = (56, 70)                                  # the middle of your screen: where his attacks go
PHOTO_LONG = 2.6                                # how long a photo stays
# The end: the results card (its parts come at these seconds, with these sounds), then off.
RESULT_SOUNDS = ((0.1, "select"), (0.55, "start"), (0.95, "blip"), (1.3, "blip"), (1.65, "blip"),
                 (2.0, "powerup"), (3.4, "blip"), (4.5, "select"))
RESULTS_LONG, OFF_LONG = 6.0, 0.95


def _mood_photo(name: str) -> Image.Image:
    """A mood photo the size of your screen, nearly all of it, a little pixely."""
    file, cx, cy, part = MOODS[name]
    w, h = SCREEN[2] - SCREEN[0], SCREEN[3] - SCREEN[1]
    photo = _photo(file).convert("RGBA")
    back = Image.new("RGBA", photo.size, (40, 44, 56, 255))
    back.alpha_composite(photo)
    pw, ph = back.size
    cw = min(pw * part, ph * w / h)
    ch = cw * h / w
    x0 = max(0.0, min(pw - cw, pw * cx - cw / 2))
    y0 = max(0.0, min(ph - ch, ph * cy - ch / 2))
    face = back.crop((round(x0), round(y0), round(x0 + cw), round(y0 + ch)))
    face = face.resize((w, h), Image.Resampling.LANCZOS).convert("RGB")
    return face.quantize(64, dither=Image.Dither.NONE).convert("RGB")


def _screen_face(mood: str) -> Image.Image:
    """The PC's own face: two eyes and a mouth on a blue screen."""
    w, h = SCREEN[2] - SCREEN[0], SCREEN[3] - SCREEN[1]
    image = Image.new("RGB", (w, h), (64, 136, 216) if mood == "fine" else (64, 112, 196))
    d = ImageDraw.Draw(image)
    for row in range(0, h, 3):
        d.line((0, row, w, row), fill=(72, 146, 226) if mood == "fine" else (70, 120, 204))
    for cx in (w // 2 - 11, w // 2 + 8):
        d.rectangle((cx, 13, cx + 3, 21), fill=WHITE)
    if mood == "fine":
        d.arc((w // 2 - 12, 16, w // 2 + 12, 34), 20, 160, fill=WHITE, width=2)
    else:
        d.line((w // 2 - 9, 31, w // 2 + 9, 28), fill=WHITE, width=2)
        d.ellipse((w - 12, 9, w - 8, 15), fill=(160, 210, 255))       # a drop of sweat
    return image


def _pc_model(screen: Image.Image | None) -> Image.Image:
    """Your PC: a monitor with a bezel, a stand, a keyboard and a mouse.
    screen: what is on it (None: switched off)."""
    image = Image.new("RGBA", (80, 74))
    d = ImageDraw.Draw(image)
    body, light, shade, deep = (220, 222, 232), (246, 246, 252), (164, 166, 184), (112, 114, 132)
    d.rounded_rectangle((29, 56, 48, 65), radius=2, fill=shade, outline=INK)            # the stand
    d.line((31, 57, 31, 64), fill=body)
    d.rounded_rectangle((19, 62, 58, 66), radius=2, fill=body, outline=INK)
    d.rounded_rectangle((3, 0, 74, 59), radius=6, fill=body, outline=INK)               # the monitor
    d.line((8, 1, 69, 1), fill=light)
    d.line((4, 6, 4, 53), fill=light)
    d.rounded_rectangle((6, 3, 71, 56), radius=3, fill=deep)                            # the bezel
    x0, y0, x1, y1 = SCREEN
    if screen is not None:
        image.paste(screen, (x0, y0))
        d.line((x0, y0, x1 - 1, y0), fill=(255, 255, 255))                             # a shine on the glass
        d.line((x0, y0 + 1, x0 + 14, y0 + 1), fill=(230, 236, 255))
    else:
        d.rectangle((x0, y0, x1 - 1, y1 - 1), fill=(24, 26, 34))
    d.rectangle((x0 - 1, y0 - 1, x1, y1), outline=INK)
    d.rectangle((63, 54, 65, 55), fill=(72, 232, 112))                                 # the power light
    d.rounded_rectangle((3, 66, 67, 73), radius=2, fill=body, outline=INK)              # the keyboard
    for row, y in enumerate((68, 70)):
        for x in range(6 + row * 2, 64, 4):
            d.rectangle((x, y, x + 2, y), fill=shade)
    d.rectangle((24, 72, 46, 72), fill=shade)                                          # space bar
    d.rounded_rectangle((70, 65, 77, 73), radius=3, fill=body, outline=INK)             # the mouse
    d.line((71, 68, 76, 68), fill=shade)
    return image


def _kung_fu(pose: str) -> Image.Image:
    """The kung fu cat, our own: orange and white, on its back legs, a red band
    round its head. pose: "guard", or the "left" or "right" paw out."""
    image = Image.new("RGBA", (44, 38))
    d = ImageDraw.Draw(image)
    orange, stripe, white, pink, band = (240, 144, 48), (200, 96, 32), WHITE, (240, 128, 150), (224, 48, 48)
    d.arc((1, 16, 13, 32), 90, 270, fill=orange, width=3)                  # tail
    d.rectangle((12, 27, 16, 35), fill=orange)                            # legs and feet
    d.rectangle((20, 27, 24, 35), fill=orange)
    d.rectangle((10, 34, 17, 36), fill=white)
    d.rectangle((19, 34, 26, 36), fill=white)
    d.ellipse((9, 13, 27, 31), fill=orange)                               # body
    d.ellipse((13, 16, 23, 30), fill=white)
    for y in (17, 21, 25):
        d.line((9, y, 12, y + 1), fill=stripe)
    reach = {"guard": (0, 0), "left": (0, 10), "right": (10, 0)}[pose]
    for side, out in ((0, reach[0]), (1, reach[1])):                      # arms and paws
        y = 15 if side else 18
        x0 = 24
        d.rectangle((x0 - 2, y, x0 + 3 + out, y + 3), fill=orange)
        d.ellipse((x0 + 1 + out, y - 2, x0 + 7 + out, y + 4), fill=white)
    d.polygon([(10, 6), (11, 0), (15, 3)], fill=orange)                   # ears
    d.polygon([(20, 3), (25, 0), (26, 6)], fill=orange)
    d.ellipse((8, 2, 28, 17), fill=orange)                                # head
    d.line((12, 3, 16, 3), fill=stripe)
    d.ellipse((14, 9, 26, 16), fill=white)                                # face
    d.rectangle((8, 5, 28, 6), fill=band)                                 # headband, its ends flying
    d.line((8, 6, 3, 10), fill=band, width=2)
    d.line((8, 6, 2, 6), fill=band, width=2)
    d.rectangle((17, 8, 18, 10), fill=INK)                                # eyes: it means it
    d.rectangle((23, 8, 24, 10), fill=INK)
    d.line((16, 7, 19, 8), fill=INK)
    d.line((22, 8, 25, 7), fill=INK)
    d.rectangle((20, 11, 21, 12), fill=pink)
    d.line((19, 14, 22, 14), fill=INK)
    alpha = image.getchannel("A")
    rim = ImageChops.subtract(alpha.filter(ImageFilter.MaxFilter(3)), alpha)
    image.paste(INK + (255,), mask=rim)
    return image


def _black_cat(back: bool) -> Image.Image:
    """The cat of the last move, our own: black, white whiskers, sitting. From
    the front, or from behind (tail and all) for when it spins round."""
    image = Image.new("RGBA", (44, 46))
    d = ImageDraw.Draw(image)
    fur, sheen, paw = (34, 34, 42), (78, 78, 96), (52, 52, 64)
    d.ellipse((6, 19, 38, 44), fill=fur)                                  # body
    d.ellipse((11, 39, 20, 45), fill=paw)                                 # paws
    d.ellipse((24, 39, 33, 45), fill=paw)
    d.polygon([(6, 11), (8, 0), (17, 6)], fill=fur)                       # ears
    d.polygon([(27, 6), (36, 0), (38, 11)], fill=fur)
    d.ellipse((4, 3, 40, 31), fill=fur)                                   # head
    d.arc((10, 5, 30, 15), 200, 300, fill=sheen)
    if back:
        d.arc((26, 16, 44, 40), 280, 80, fill=fur, width=4)               # the tail comes round
        d.line((14, 26, 30, 26), fill=sheen)
    else:
        d.polygon([(8, 4), (9, 1), (13, 5)], fill=(96, 56, 72))
        d.polygon([(31, 5), (35, 1), (36, 4)], fill=(96, 56, 72))
        for x in (11, 26):                                                # eyes
            d.ellipse((x, 11, x + 7, 18), fill=(196, 216, 72))
            d.rectangle((x + 3, 12, x + 4, 17), fill=(16, 16, 20))
            d.point((x + 5, 12), fill=WHITE)
        d.rectangle((21, 19, 23, 20), fill=(232, 128, 150))               # nose
        d.line((22, 21, 22, 22), fill=sheen)
        for y0, y1 in ((20, 19), (23, 24)):                               # whiskers
            d.line((1, y1, 14, y0 + 1), fill=WHITE)
            d.line((30, y0 + 1, 43, y1), fill=WHITE)
    alpha = image.getchannel("A")
    rim = ImageChops.subtract(alpha.filter(ImageFilter.MaxFilter(3)), alpha)
    image.paste(INK + (255,), mask=rim)
    return image


CRATER_AT = (188, 66)                           # where he lies when it's over
SKIN, SHIRT, STRIPE, PANTS, SHOE = (112, 68, 44), (236, 236, 240), (72, 136, 208), (52, 60, 84), (36, 36, 44)


def _knocked_out() -> Image.Image:
    """Him, out cold on his side: knees up, one arm under him, his white
    glasses still on. In big pixels."""
    body = Image.new("RGBA", (72, 52))
    d = ImageDraw.Draw(body)
    d.line((42, 30, 56, 36), fill=PANTS, width=8)           # the leg at the back: thigh, shin
    d.line((56, 36, 50, 47), fill=PANTS, width=7)
    d.rectangle((46, 45, 53, 49), fill=SHOE)
    d.line((40, 24, 58, 22), fill=PANTS, width=9)           # the leg in front, knee up
    d.line((58, 22, 66, 38), fill=PANTS, width=7)
    d.rectangle((63, 36, 70, 41), fill=SHOE)
    d.polygon(((18, 18), (38, 14), (46, 30), (24, 36)), fill=SHIRT)         # his shirt
    for i in range(3):
        d.line((22 + 7 * i, 16 - i, 28 + 7 * i, 34 - i), fill=STRIPE, width=2)
    d.line((22, 22, 12, 34), fill=SHIRT, width=6)           # the arm, bent under him
    d.line((12, 34, 24, 42), fill=SKIN, width=5)
    d.ellipse((22, 39, 28, 45), fill=SKIN)
    d.ellipse((3, 5, 23, 25), fill=SKIN)                    # his head, the top of it to the left
    d.chord((3, 5, 23, 25), 125, 235, fill=(24, 22, 26))     # short black hair
    d.rectangle((12, 7, 16, 23), fill=(244, 244, 248))       # the white glasses, across his face
    d.rectangle((13, 9, 15, 13), fill=(28, 28, 36))
    d.rectangle((13, 17, 15, 21), fill=(28, 28, 36))
    d.line((17, 14, 22, 14), fill=(84, 48, 32))              # his nose
    pad = Image.new("RGBA", (body.width + 2, body.height + 2))
    pad.paste(body, (1, 1))
    alpha = pad.getchannel("A").point(lambda v: 255 if v >= 110 else 0)
    edge = ImageChops.subtract(alpha.filter(ImageFilter.MaxFilter(3)), alpha)
    rgb = pad.convert("RGB")
    rgb.paste(INK, mask=edge)
    return Image.merge("RGBA", (*rgb.split(), ImageChops.lighter(alpha, edge)))


def _crater(him: Image.Image) -> Image.Image:
    """Where he stood, after: a crater blown into the ground, seen from above,
    with him in it. Our own drawing of it."""
    rnd = random.Random(11)
    image = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(image)
    cx, cy = CRATER_AT
    for rx, ry, colour, rough in ((56, 36, (248, 214, 150), 0.12), (48, 31, (240, 176, 96), 0.08),
                                  (40, 26, (208, 124, 56), 0.06), (30, 19, (160, 84, 36), 0.05),
                                  (19, 12, (112, 56, 28), 0.04)):
        points = []
        for i in range(40):                     # rough at its edge
            a = i / 40 * 2 * math.pi
            reach = 1 + rnd.uniform(-rough, rough) + (rough * 1.5 if i % 5 == 0 else 0)
            points.append((cx + math.cos(a) * rx * reach, cy + math.sin(a) * ry * reach))
        d.polygon(points, fill=colour)
    for _ in range(40):                         # streaks blown out of it, all round
        a = rnd.uniform(0, 2 * math.pi)
        r0, r1 = rnd.uniform(0.62, 0.85), rnd.uniform(0.98, 1.18)
        d.line((cx + math.cos(a) * 56 * r0, cy + math.sin(a) * 36 * r0,
                cx + math.cos(a) * 56 * r1, cy + math.sin(a) * 36 * r1),
               fill=rnd.choice(((208, 124, 56), (248, 232, 184))), width=1)
    for _ in range(30):                         # bits of rock
        a, r = rnd.uniform(0, 2 * math.pi), rnd.uniform(0.3, 1.1)
        x, y = round(cx + math.cos(a) * 54 * r), round(cy + math.sin(a) * 34 * r)
        size = rnd.choice((1, 1, 2))
        d.rectangle((x, y, x + size, y + size), fill=rnd.choice(((72, 40, 24), (48, 32, 24), (120, 72, 36))))
    shadow = Image.new("RGBA", him.size, (64, 28, 12, 0))
    shadow.putalpha(him.getchannel("A").point(lambda v: 120 if v else 0))
    x, y = cx - him.width // 2, cy - him.height // 2 - 2
    image.alpha_composite(shadow, (x + 3, y + 3))
    image.alpha_composite(him, (x, y))
    lx, ly = cx - 18, cy + 22                   # and his laptop, out of his hands
    d.polygon(((lx, ly), (lx + 10, ly - 3), (lx + 13, ly + 4), (lx + 3, ly + 7)), fill=(56, 128, 216), outline=INK)
    d.rectangle((lx + 5, ly, lx + 7, ly + 2), fill=(240, 240, 240))
    return image


def _backdrop() -> Image.Image:
    """Sky that fades down, with faint lines across like an old screen."""
    image = Image.new("RGBA", (W, H))
    d = ImageDraw.Draw(image)
    for y in range(H):
        p = min(1.0, y / 112)
        colour = tuple(round(a + (b - a) * p) for a, b in zip(*SKY))
        if y % 4 == 0 and y < 96:
            colour = tuple(max(0, v - 10) for v in colour)
        d.line((0, y, W, y), fill=colour)
    return image


def _box(d: ImageDraw.ImageDraw, box: tuple, fill, edge, inner=None, radius: int = 4) -> None:
    x0, y0, x1, y1 = box
    d.rounded_rectangle(box, radius=radius, fill=edge)
    d.rounded_rectangle((x0 + 2, y0 + 2, x1 - 2, y1 - 2), radius=max(1, radius - 2), fill=inner or fill)
    if inner:
        d.rounded_rectangle((x0 + 4, y0 + 4, x1 - 4, y1 - 4), radius=max(1, radius - 3), fill=fill)


# ── Sounds and music ───────────────────────────────────────

class _Player:
    """Sounds, the battle tune on a loop, and the song: by Windows (MCI), on a
    thread of their own. silent: for the tests, which only note what would sound."""

    VOICES = {"type": 3, "pop": 2, "dread": 1, "blip": 3, "select": 2, "hit": 4, "hurt": 2,
              "start": 1, "powerup": 1, "boom": 2, "battle": 1, "off": 1, "slurp": 1}

    def __init__(self, silent: bool = False):
        self.played: list = []
        self.silent = silent
        self._queue: queue.Queue = queue.Queue()
        self._name = f"dwbattle{id(self) % 100000}"
        try:
            with wave.open(str(_asset("battle.wav"))) as tune:
                self.loop_long = tune.getnframes() / tune.getframerate()
        except (OSError, wave.Error):
            self.loop_long = 0.0
        if not silent:
            threading.Thread(target=self._run, name="battle sounds", daemon=True).start()

    def play(self, name: str) -> None:
        self._say(("play", name))

    def music(self, on: bool) -> None:
        self._say(("music", on))

    def song(self, at: float | None, volume: float = 1.0) -> None:
        """Start the song at this second (None stops it), or only set how loud."""
        self._say(("song", at, volume))

    def _say(self, what) -> None:
        if self.silent or self._queue.qsize() < 10 or what[0] != "play":
            self.played.append(what if what[0] != "play" else what[1])
            if not self.silent:
                self._queue.put(what)

    def close(self) -> None:
        if not self.silent:
            self._queue.put(None)

    def _run(self) -> None:
        try:
            import ctypes
            send = ctypes.WinDLL("winmm").mciSendStringW
        except (OSError, AttributeError):
            return
        opened, turn, looping, began = [], {}, False, 0.0
        for name, voices in self.VOICES.items():
            for i in range(voices):
                alias = f"{self._name}_{name}{i}"
                if send(f'open "{_asset(name + ".wav")}" type waveaudio alias {alias}', None, 0, None) == 0:
                    opened.append(alias)
        song = f"{self._name}_song"
        try:
            while True:
                try:
                    what = self._queue.get(timeout=0.05)
                except queue.Empty:
                    what = ()
                if what is None:
                    break
                if looping and self.loop_long and time.perf_counter() - began >= self.loop_long:
                    began += self.loop_long
                    send(f"play {self._name}_battle0 from 0", None, 0, None)
                if not what:
                    continue
                if what[0] == "play":
                    if what[1] not in self.VOICES:      # never let one unknown sound stop them all
                        continue
                    i = turn.get(what[1], 0)
                    turn[what[1]] = (i + 1) % self.VOICES[what[1]]
                    send(f"play {self._name}_{what[1]}{i} from 0", None, 0, None)
                elif what[0] == "music":
                    looping, began = what[1], time.perf_counter()
                    send(f"play {self._name}_battle0 from 0" if looping else f"stop {self._name}_battle0", None, 0, None)
                elif what[0] == "song":
                    _, at, volume = what
                    if at is None:
                        send(f"close {song}", None, 0, None)
                        continue
                    if at >= 0:
                        send(f"close {song}", None, 0, None)
                        if send(f'open "{_asset("song.mp3")}" type mpegvideo alias {song}', None, 0, None) == 0:
                            opened.append(song)
                            send(f"set {song} time format milliseconds", None, 0, None)
                    send(f"setaudio {song} volume to {round(500 * max(0.0, min(1.0, volume)))}", None, 0, None)
                    if at >= 0:
                        send(f"play {song} from {round(at * 1000)}", None, 0, None)
        finally:
            for alias in opened:
                send(f"close {alias}", None, 0, None)


# ── The GIFs from Tenor ────────────────────────────────────

class _Clip:
    """The frames of a GIF, ready to draw. burst: when its explosion starts
    (spin) or it goes white (boom); big: the frames where the cat is large."""

    def __init__(self, frames: list, times: list, long: float):
        self.frames, self.times, self.long = frames, times, long
        self.burst, self.big = None, list(range(len(frames)))

    def at(self, t: float) -> Image.Image:
        """The frame at this second; past the end, the last one."""
        i = 0
        while i + 1 < len(self.times) and self.times[i + 1] <= t:
            i += 1
        return self.frames[i]


def _round_hole() -> tuple:
    """The shape of the hole the crater GIF is seen through: an oval lying on
    the ground, rough at its edge. Gives (the hole, its rim, the dust round it,
    the shade on its far side)."""
    rnd = random.Random(5)
    w, h = KO_SIZE

    def oval(grow: float) -> Image.Image:
        mask = Image.new("L", KO_SIZE, 0)
        cx, cy, points = w / 2, h / 2, []
        for i in range(44):
            a = i / 44 * 2 * math.pi
            r = grow * (1 + rnd.uniform(-0.05, 0.05))
            points.append((cx + math.cos(a) * (w / 2 - 6) * r, cy + math.sin(a) * (h / 2 - 5) * r))
        ImageDraw.Draw(mask).polygon(points, fill=255)
        return mask
    hole = oval(0.86)
    rim = ImageChops.subtract(hole.filter(ImageFilter.MaxFilter(3)), hole)
    dust = ImageChops.subtract(oval(1.0), hole)
    shade = ImageChops.multiply(ImageChops.subtract(hole, ImageChops.offset(hole, 0, 4)), Image.new("L", KO_SIZE, 110))   # its far wall
    far = Image.new("L", KO_SIZE, 0)
    return hole, rim, dust, ImageChops.lighter(shade, ImageChops.multiply(far, hole))


def _ko_frames(frames: list) -> list:
    """The crater GIF made part of the game: in its big pixels and few colours
    (the same few in every frame), flat on the ground in a rough hole, with a
    dark rim, its far side in shade and blown out dust round it."""
    from PIL import ImageEnhance
    hole, rim, dust, shade = _round_hole()
    def ready(picture: Image.Image) -> Image.Image:
        w, h = picture.size
        part = picture.convert("RGB").crop((round(w * 0.22), round(h * 0.16), round(w * 0.8), round(h * 0.9)))
        part = part.resize(KO_SIZE, Image.Resampling.LANCZOS)
        return ImageEnhance.Contrast(ImageEnhance.Color(part).enhance(1.25)).enhance(1.05)
    palette = ready(frames[-1]).quantize(32, method=Image.Quantize.MEDIANCUT)      # from the end: him, clear
    out = []
    for picture in frames:
        part = ready(picture).quantize(palette=palette, dither=Image.Dither.NONE).convert("RGB")
        part.paste((72, 36, 16), mask=shade)
        frame = Image.new("RGBA", KO_SIZE)
        frame.paste((236, 196, 128, 255), mask=dust)            # dust thrown out round it
        frame.paste(part, mask=hole)
        frame.paste((88, 44, 20, 255), mask=rim)
        out.append(frame)
    return out


def _clip(data: bytes, name: str) -> _Clip:
    """A GIF in the sizes the battle wants: the kung fu cat in its box (only
    its punching), the spinning cat, and the explosion as wide as the screen."""
    with Image.open(io.BytesIO(data)) as gif:
        if gif.format != "GIF" or max(gif.size) > 1200:
            raise ValueError("not a GIF we want")
        frames, times, t, first, end = [], [], 0.0, None, 0.0
        for frame in ImageSequence.Iterator(gif):
            long = max(0.02, (frame.info.get("duration") or 100) / 1000)
            if name == "kung_fu" and not 1.0 <= t < 4.6:
                t += long
                continue
            picture = frame.convert("RGBA")
            if name == "chair":                 # see-through: it rolls over by itself, no box
                picture = picture.resize((72, round(72 * picture.height / picture.width)), Image.Resampling.LANCZOS)
            elif name in ("kung_fu", "dog"):
                if name == "dog":               # it punches to the left in the GIF: turned round, at him
                    picture = ImageOps.mirror(picture)
                w, h = picture.size
                side = min(w, h)
                picture = picture.crop(((w - side) // 2, (h - side) // 2, (w + side) // 2, (h + side) // 2))
                picture = picture.resize((96, 96), Image.Resampling.LANCZOS)
            elif name == "spin":
                picture = picture.resize((104, 104), Image.Resampling.LANCZOS)
            elif name == "yamcha":              # made part of the game below, all its frames at once
                pass
            else:
                w, h = picture.size
                tall = min(h, round(w * 112 / W))
                top = (h - tall) // 2 if name == "yamcha" else min(h - tall, round(h * 0.3))    # its face; him in the middle
                picture = picture.crop((0, top, w, top + tall)).resize((W, 112), Image.Resampling.LANCZOS)
            first = t if first is None else first
            frames.append(picture)
            times.append(t - first)
            t += long
            end = t - first
    if not frames:
        raise ValueError("no frames")
    if name == "yamcha":
        frames = _ko_frames(frames)
    clip = _Clip(frames, times, end)
    if name == "spin":                          # where it blows up: light, after it spun
        sizes = []
        for i, picture in enumerate(frames):
            alpha = picture.getchannel("A")
            box = alpha.getbbox()
            sizes.append((box[2] - box[0]) * (box[3] - box[1]) if box else 0)
            if clip.burst is None and box and i > len(frames) * 0.4:
                if ImageStat.Stat(picture.convert("L"), mask=alpha.point(lambda v: 255 if v > 128 else 0)).mean[0] > 120:
                    clip.burst = times[i]
        if clip.burst is None:
            raise ValueError("no explosion in it")
        most = max(sizes)
        clip.big = [i for i, size in enumerate(sizes) if times[i] < clip.burst and size >= 0.55 * most]
    elif name == "boom":
        clip.burst = next((times[i] for i, picture in enumerate(frames)
                           if ImageStat.Stat(picture.convert("L")).mean[0] > 200), clip.long / 2)
    return clip


class _Gifs:
    """Fetches the GIFs from Tenor on a thread of its own; get() gives a clip
    once it is there, else None (and the battle draws its own)."""

    def __init__(self, fetch: bool = True):
        self.clips: dict = {}
        if fetch:
            threading.Thread(target=self._run, name="battle gifs", daemon=True).start()

    def get(self, name: str):
        return self.clips.get(name)

    def _run(self) -> None:
        for name, url in GIFS.items():
            try:
                request = urllib.request.Request(url, headers={"User-Agent": "DesktopWidgets"})
                with urllib.request.urlopen(request, timeout=15) as response:
                    data = response.read(MOST_BYTES + 1)
                if len(data) > MOST_BYTES:
                    raise ValueError("too big")
                self.clips[name] = _clip(data, name)
            except Exception as exc:
                print(f"[battle] {name}: {exc}")


# ── The battle ─────────────────────────────────────────────

class Battle:
    """The hacker's comeback and the battle, over the screen the greeting was
    on. on_done: called once it is over, however it ended."""

    def __init__(self, mgr, greeting, on_done=None, threaded: bool = True, player: _Player | None = None,
                 gifs: _Gifs | None = None, rating: int | None = None):
        """rating: the score just sent as feedback; None when you said no thanks."""
        from desktop_widgets.ui import layered, motion
        self.mgr, self.on_done, self.threaded, self._motion = mgr, on_done, threaded, motion
        self.rating = rating if rating in SCORES else None
        self.left, self.top, self.w, self.h, self.s = greeting.left, greeting.top, greeting.w, greeting.h, greeting.scale
        self._window_class = layered.LayeredWindow
        self.sounds = player or _Player(silent=not threaded)
        self.gifs = gifs or _Gifs(fetch=threaded)      # from now on: they have till the moves to come
        self.spin = self.boom_clip = self.ko = None
        self.rnd = random.Random(8)
        self._windows: list = []
        self.t, self.done, self.won = 0.0, False, False
        self.turn, self.results_at, self.runs = 0, None, 0
        self.picked = None                      # what was chosen last
        self._wait = None                       # what the story waits for: a number, or ("line"/"menu"/"choice", ...)
        self._pressed = False
        self._touched = 0.0                     # when anybody last did something

        # The comeback, in comic style, like the joke
        self._dark = self._window(0, 0, self.w, self.h, through=True)
        self._dark_data, self._dark_shown = _dark(self.w, self.h), -1
        self._dark.show_bytes(self._dark_data, self.w, self.h, 0)
        self._dark_in, self._dark_out = 0.0, None
        hacker = _photo("hackerman.png")
        tall = round(min(self.h * 0.44, self.w * 0.42 * hacker.height / hacker.width))
        big = hacker.resize((round(hacker.width * tall / hacker.height), tall), Image.Resampling.LANCZOS)
        self.hacker_size = big.size
        self._hacker = self._window(0, self.h, *big.size, through=True)
        self._hacker.show_bytes(_ready(big), *big.size, 255)
        self._hacker_in, self._hacker_out = 0.0, None
        self._head = 0.3 * big.width, self.h - 0.76 * big.height
        self._talk = None                       # [bubble, window, start, letters shown]
        self._said: list = []                   # all he said in his bubble
        self.buttons: list = []

        # The game's pictures, ready before they are needed
        mirrored = ImageOps.mirror(hacker)
        self.enemy = _pixel(mirrored, 70)
        self.enemy_turned = _pixel(mirrored, 70, evil=True)
        self.enemy_shocked = _pixel(_photo("hackerman_shocked.png"), 92)     # when the last move comes at him
        face = mirrored.crop((round(hacker.width * 0.67), round(hacker.height * 0.13),
                              hacker.width, round(hacker.height * 0.73)))
        self.face = _pixel(face, 112, 28)
        self.faces = {name: _pc_model(_screen_face(name)) for name in FACES}
        for name in MOODS:                      # your PC with each photo on its screen
            try:
                self.faces[name] = _pc_model(_mood_photo(name))
            except Exception as exc:            # a photo that can't be read: its own face instead
                print(f"[battle] {name}: {exc}")
                self.faces[name] = self.faces["fine"]
        self.react = ("fine", -1.0)             # a photo for a moment: (which, until)
        self._face_was, self._face_at = "fine", -9.0
        self.brick = _pixel(_photo("brick_cat.png"), 78, 32)
        self.spinner = (_black_cat(False), _black_cat(True))
        self.smalls = {name: _small(name) for name in _SMALL}
        self.horses = (_horse(False), _horse(True))
        self.padlock = _padlock()
        self.chair, self.fist = _chair(), _fist()
        self.minis = [_mini_popup(i) for i in range(10)]
        self.fu = [_kung_fu(pose) for pose in ("guard", "left", "right", "guard")]
        self.backdrop = _backdrop()
        self.crater = _crater(_knocked_out())
        self.debris = [(self.rnd.uniform(0, 2 * math.pi), self.rnd.uniform(50, 160),
                        self.rnd.choice(((248, 144, 32), (248, 224, 64), (120, 120, 128), (232, 56, 40))))
                       for _ in range(70)]

        self.k = max(2, int(min(self.h * 0.74 / (H + 8), self.w * 0.6 / (W + 8))))
        self._screen = None
        self.scene = None                       # None (comic), "wipe", "battle", "results" or "off"
        self.hp = {"me": 100.0, "him": 100.0}
        self.shown_hp = dict(self.hp)
        self.lines, self._line_at, self._typed, self._typed_at = [], 0.0, 0, 0.0
        self.slide_at = self.wipe_at = self.out_at = 0.0
        self.menu, self.cursor = None, 0
        self.used: set = set()                  # moves used already
        self.fx: list = []                      # [kind, start, ...]
        self.blink = {"me": -9.0, "him": -9.0}
        self.shake = (-9.0, 0.0, 0.0)           # (start, how far, how long)
        self.flash = (-9.0, 0.0)                # (start, how long)
        self.cat_at = self.hit_at = self.change_at = self.close_at = self.boom_at = self.glow_at = None

        self._start = time.perf_counter()
        self._script = self._story()
        self._wake = 0.0
        self._after = None
        self._hacker.win.focus_force()
        self._tick()

    # ── Windows ────────────────────────────────────────────

    def _window(self, x, y, w, h, through=False):
        window = self._window_class(self.mgr.root, round(self.left + x), round(self.top + y), w, h, click_through=through)
        window.win.bind("<Escape>", lambda e: self.close())
        self._windows.append(window)
        return window

    def _drop(self, window) -> None:
        if window in self._windows:
            self._windows.remove(window)
            window.destroy()

    # ── What happens ───────────────────────────────────────

    def _story(self):
        """Yields a wait: seconds, or ("line", text), ("menu", moves) or ("choice", answers)."""
        self.sounds.play("dread")
        yield 0.9
        if self.rating is None:
            yield self._say("WHAT?!") + 0.7
            yield self._say("NO THANKS?! AFTER ALL THE FUN WE HAD?!") + 0.6
            yield self._say("NOBODY SAYS NO TO HACKERMAN.") + 0.2
        else:
            yield self._say("I SAW THAT FEEDBACK...") + 0.6
            first, then = SCORES[self.rating]
            yield self._say(first) + 0.6
            yield self._say(then) + 0.2
        yield ("choice", tuple(answer for answer, _ in ANSWERS))
        yield self._say(ANSWERS[self.picked][1]) + 0.6
        yield self._say("THEN LET'S SETTLE THIS... IN A BATTLE!") + 0.6
        self._to_battle()
        yield 1.0
        self.scene, self.slide_at = "battle", self.t
        self._drop_comic()
        self.sounds.music(True)
        yield 1.1
        yield ("line", "HACKERMAN CHALLENGES YOU!")
        self.react = ("ready", math.inf)        # helmet on: until your first move
        yield ("line", "GO, YOUR PC! YOU CAN DO IT!")
        for turn, (name, after_hp, thing, what) in enumerate(ATTACKS):
            self.turn = turn
            move = yield from self._what_will_you_do()
            if turn == 0:
                self.react = ("fine", -1.0)
            self.used.add(move)                 # each move once: four turns, four moves
            yield ("line", f"YOUR PC USED {move}!")
            yield from self._your_move(move)
            yield ("line", HITS[move][1])
            if turn in TAUNTS:
                yield ("line", TAUNTS[turn])
            if turn == 0:                       # his first attack: what is that?
                self.react = ("confused", math.inf)
            yield ("line", f"HACKERMAN USED {name}!")
            yield from self._his_move(thing, after_hp)
            yield ("line", what)
        yield ("line", "YOUR PC HAS ONLY 1 HP LEFT!")
        self.sounds.music(False)
        yield 0.5
        yield ("line", "HACKERMAN: GIVE UP! YOUR WIDGETS ARE MINE!")
        yield 0.6
        yield ("line", "WAIT... SOMETHING IS HAPPENING!")
        self.sounds.play("powerup")
        self.glow_at = self.t
        self.react = ("locked_in", math.inf)
        yield 1.5
        yield ("line", "YOUR PC LEARNED OIIA OIIA!")
        yield ("menu", ("OIIA OIIA", "-", "-", "-"))
        yield from self._finale()

    def _what_will_you_do(self):
        """The first menu, until you fight: then the move you picked. The bag,
        your widgets and running cost no turn."""
        while True:
            yield ("menu", TOP)
            choice = TOP[self.picked]
            if choice == "FIGHT":
                yield ("menu", MOVES)
                return MOVES[self.picked]
            if choice == "BAG":
                yield ("menu", BAG)
                item = BAG[self.picked]
                if item == "BACK":
                    continue
                self.used.add(item)
                sound, lines = ITEMS[item]
                yield ("line", f"YOU USED {item}!")
                self.sounds.play(sound)
                if item == "COFFEE":
                    self.shake = (self.t, 1.5, 0.6)
                for line in lines:
                    yield ("line", line)
            elif choice == "WIDGETS":
                for line in WIDGETS_SAY:
                    yield ("line", line)
            else:                               # run: he won't let you
                lines = RUNS[min(self.runs, len(RUNS) - 1)]
                self.runs += 1
                yield ("line", lines[0])
                self.sounds.play("type")
                self.fx.append(["HACKED", self.t])
                self.shake = (self.t, 2.5, 0.5)
                yield 0.9
                for line in lines[1:]:
                    yield ("line", line)

    def _your_move(self, move: str):
        name, timing, punches, _speed = CLIP_MOVES.get(move, (None, None, 0, 1))
        clip = self.gifs.get(name) if name else None
        timing = timing if clip else DRAWN.get(move)
        self.fx.append([move, self.t, clip, timing])
        self.sounds.play("select")
        if move in CLIP_MOVES:                  # it goes at him: hit after hit
            punches = punches if clip else 6
            yield timing[0]
            for _ in range(punches):
                self.sounds.play("hit")
                yield (timing[1] - timing[0]) / punches
            self.blink["him"] = self.t
            yield timing[2] - timing[1]
        else:
            when = 0.55 if move == "BRICK CAT" else 1.0
            yield when
            self.sounds.play("hit")
            self.blink["him"] = self.t
            self.shake = (self.t, 2.0, 0.3) if move == "BRICK CAT" else self.shake
            yield 1.0 - when
        damage = HITS[move][0]
        if damage:
            self.hp["him"] = max(40.0, self.hp["him"] - damage)
        if self.turn == 0:                      # your first hit: that felt good
            self.react = ("happy", self.t + PHOTO_LONG)
        yield 0.9

    def _his_move(self, thing: str, after_hp: float):
        """Every attack its own: it goes off from his laptop, and lands on you."""
        hit, long = STRIKES[thing]
        self.fx.append(["attack", self.t, thing, self.rnd.randrange(1 << 30)])
        self.sounds.play("select")
        yield CAST
        steps = {"horse": (0.9, 1.05, 1.2, 1.35), "mail": (0.45, 0.6, 0.75, 0.9),
                 "lock": (), "window": (0.5, 0.7, 0.85, 1.0, 1.1, 1.2, 1.3)}[thing]
        before = 0.0
        for at in steps:                        # little sounds as it comes: the bugs, the mail, the windows
            yield at - before
            self.sounds.play("blip")
            before = at
        yield hit - before
        self.sounds.play("hit")
        yield 0.12
        self.sounds.play("hurt")
        self.hp["me"] = after_hp
        self.blink["me"] = self.t
        self.shake = (self.t, 3.0, 0.4)
        photo = ("scared", "stressed", "sad", "crying")[min(self.turn, 3)]      # a new one each time
        self.react = (photo, math.inf if photo == "crying" else self.t + PHOTO_LONG)
        yield max(0.6, long - hit + 0.3)

    def _finale(self):
        """The cat, on the song: the hit on its drop, the change, and the end of him."""
        self.menu, self.glow_at = None, None
        self.spin = self.gifs.get("spin")
        self.sounds.song(RISER)
        self.cat_at = self.t
        self.lines, self._line_at, self._typed = _pages("YOUR PC USED OIIA OIIA!")[0], self.t, 0
        self._typed_at = math.inf
        yield DROP - RISER
        self.hit_at = self.t
        self.sounds.play("boom")
        self.flash = (self.t, 0.3 if self.spin else 0.5)
        self.shake = (self.t, 6.0, 0.8)
        self.hp["him"] = 0.0
        self.blink["him"] = self.t
        if self.spin is None:                   # the GIF has an explosion of its own
            self.fx.append(["blast", self.t])
        yield 1.0
        yield ("line", "A CRITICAL HIT!!!")
        yield ("line", "HACKERMAN IS... CHANGING?!")
        self.change_at = self.t
        self.sounds.play("powerup")
        yield 3.2
        self.close_at = self.t
        yield ("line", "HACKERMAN: NOOOOOOOOOOOOO!")
        yield 0.3
        boom = self.gifs.get("boom")
        if boom:                                # the cat close up, then white: there it goes
            self.boom_clip = (boom, self.t)
            yield boom.burst
        self.boom_at = self.t
        self.ko = self.gifs.get("yamcha")       # how he ends up: the GIF, else our own drawing of it
        self.sounds.play("boom")
        self.flash = (self.t, 0.9)
        self.shake = (self.t, 8.0, 1.4)
        yield 2.8
        self.won = True
        self.react = ("happy", math.inf)
        yield ("line", "HACKERMAN WAS DELETED!")
        yield ("line", "YOU WIN! YOUR PC GAINED 9999 EXP!")
        yield ("line", "YOUR WIDGETS ARE SAFE. HAPPY NEW YEAR!")
        yield from self._the_end()

    def _the_end(self):
        """How it closes: the results, it saves, and the screen switches off like an old TV."""
        self.sounds.song(-1, 0.5)
        self.scene, self.results_at = "results", self.t
        self.lines = []
        before = 0.0
        for at, sound in RESULT_SOUNDS:
            yield at - before
            self.sounds.play(sound)
            before = at
        yield RESULTS_LONG - before
        self.sounds.song(-1, 0.2)
        self.sounds.play("off")
        self.scene, self.out_at = "off", self.t
        yield OFF_LONG * 0.7
        self._dark_out = self.t
        yield OFF_LONG * 0.3 + 0.9
        self._destroy()
        yield 1.0

    def _say(self, text: str) -> float:
        """A line in his comic bubble; gives how long it takes to type."""
        if self._talk:
            self._drop(self._talk[1])
        bubble = _Bubble(text, self.s, min(0.36 * self.w, 560 * self.s))
        window = self._window(0, 0, *bubble.size, through=True)
        window.show_bytes(bubble.picture(0), *bubble.size, 255)
        self._talk = [bubble, window, self.t, 0]
        self._said.append(text)
        return bubble.long

    def _add_buttons(self, answers) -> None:
        x = self.hacker_size[0] + 24 * self.s
        y = self.h - 0.62 * self.hacker_size[1]
        for i, text in enumerate(answers):
            image = _button(text, self.s, i == 0, False)
            looks = [_ready(image), _ready(_button(text, self.s, i == 0, True))]
            window = self._window(x, y, *image.size)
            window.show_bytes(looks[0], *image.size, 255)
            window.win.configure(cursor="hand2")
            item = [window, looks, image.size]
            window.win.bind("<Button-1>", lambda e, n=i: self.pick(n))
            window.win.bind("<Enter>", lambda e, it=item: it[0].show_bytes(it[1][1], *it[2], 255))
            window.win.bind("<Leave>", lambda e, it=item: it[0].show_bytes(it[1][0], *it[2], 255))
            for n in range(len(answers)):
                window.win.bind(str(n + 1), lambda e, n=n: self.pick(n))
            self.buttons.append(item)
            y += image.size[1] + 12 * self.s
        self.buttons[0][0].win.focus_force()
        self.sounds.play("pop")

    def _drop_buttons(self) -> None:
        for item in self.buttons:
            self._drop(item[0])
        self.buttons = []

    def _drop_comic(self) -> None:
        if self._talk:
            self._drop(self._talk[1])
            self._talk = None

    def _to_battle(self) -> None:
        """The screen of the game, in the middle; stripes wipe it in."""
        self._drop_comic()
        self._hacker_out = self.t
        k = self.k
        self.size = ((W + 8) * k, (H + 8) * k)
        self._screen = self._window((self.w - self.size[0]) / 2, (self.h - self.size[1]) / 2, *self.size)
        self.screen_at = ((self.w - self.size[0]) / 2, (self.h - self.size[1]) / 2)
        for key in ("<Left>", "<Right>", "<Up>", "<Down>"):
            self._screen.win.bind(key, lambda e, key=key: self.arrow(key.strip("<>").lower()))
        for key in ("<Return>", "<space>", "z", "<KP_Enter>"):
            self._screen.win.bind(key, lambda e: self.press())
        self._screen.win.bind("<Motion>", lambda e: self._point(e.x, e.y, False))
        self._screen.win.bind("<Button-1>", lambda e: self._point(e.x, e.y, True))
        self.scene, self.wipe_at = "wipe", self.t
        self.sounds.play("start")
        self._screen.win.focus_force()

    # ── Answers ────────────────────────────────────────────

    def pick(self, n: int) -> None:
        """A button or a move is chosen."""
        self._touched = self.t
        if not self._wait or self._wait[0] not in ("choice", "menu") or self.picked is not None:
            return
        if self._wait[0] == "menu" and not self._open(n):
            return
        self.picked = n
        self.sounds.play("select")
        self._drop_buttons()

    def press(self) -> None:
        """Enter, space or a click: the text goes on, or the move under the arrow."""
        self._touched = self.t
        if self.menu is not None:
            self.pick(self.cursor)
        elif self.lines:
            if self._typed < self._letters():
                self._line_at = -99.0           # all at once
            else:
                self._pressed = True

    def _open(self, n: int) -> bool:
        """Can this move still be picked? Not an empty slot, nor one used before."""
        return self.menu is not None and self.menu[n] != "-" and self.menu[n] not in self.used

    def arrow(self, way: str) -> None:
        self._touched = self.t
        if self.menu is None:
            return
        rows = (len(self.menu) + 1) // 2
        col, row = self.cursor % 2, self.cursor // 2
        if way in ("left", "right"):
            tries = [(1 - col, row)] + [(1 - col, r) for r in sorted(range(rows), key=lambda r: abs(r - row))]
        else:
            step = -1 if way == "up" else 1
            tries = [(c, r) for r in range(row + step, -1 if step < 0 else rows, step) for c in (col, 1 - col)]
        for c, r in tries:                      # the nearest move that is still there, that way
            n = c + 2 * r
            if n < len(self.menu) and self._open(n):
                if n != self.cursor:
                    self.cursor = n
                    self.sounds.play("blip")
                return

    def _point(self, x: int, y: int, click: bool) -> None:
        gx, gy = x // self.k - 4, y // self.k - 4
        if self.menu is not None and gy >= 112:
            if gx >= 166:
                return
            n = (1 if gx >= 86 else 0) + 2 * min((len(self.menu) + 1) // 2 - 1, max(0, (gy - 114) // 13))
            if n < len(self.menu) and self._open(n):
                if n != self.cursor:
                    self.cursor = n
                    self.sounds.play("blip")
                if click:
                    self.pick(n)
            return
        if click:
            self.press()

    def _letters(self) -> int:
        return sum(len(line) for line in self.lines)

    # ── Every frame ────────────────────────────────────────

    def _tick(self) -> None:
        self._after = None
        began = time.perf_counter()
        try:
            if self.done:
                return
            self.t = began - self._start if self.threaded else self.t + 1 / 30
            while not self.done and self._ready_to_go_on():
                try:
                    self._begin(next(self._script))
                except StopIteration:
                    return self._destroy()
            if self.done:
                return
            if self._wait and self._wait[0] in ("menu", "choice") and self.t - self._touched > IDLE:
                return self.close()
            self._draw()
            self._after = self._motion.next_frame(self.mgr.root, self._tick, began)
        except Exception as exc:
            print(f"[battle] {exc}")
            self.close()

    def _begin(self, wait) -> None:
        if isinstance(wait, (int, float)):
            self._wait, self._wake = None, self.t + wait
            return
        self._wait, self.picked, self._pressed = wait, None, False
        self._touched = self.t
        if wait[0] == "line":
            self._wait = ("line", _pages(wait[1]))
            self._next_page()
        elif wait[0] == "menu":
            self.menu, self.lines = wait[1], []
            self.cursor = next((n for n in range(len(self.menu)) if self._open(n)), 0)
        elif wait[0] == "choice":
            self._add_buttons(wait[1])

    def _next_page(self) -> None:
        self.lines, self._line_at, self._typed, self._pressed = self._wait[1].pop(0), self.t, 0, False
        self._typed_at = math.inf

    def _ready_to_go_on(self) -> bool:
        wait = self._wait
        if wait is None:
            return self.t >= self._wake
        if wait[0] in ("menu", "choice"):
            if self.picked is None:
                return False
            self.menu = None
            return True
        typed = self._typed >= self._letters()
        if typed and (self._pressed or self.t - self._typed_at > WAIT_READ):
            if wait[1]:
                self._next_page()
                return False
            return True
        return False

    def bob(self) -> int:
        talking = self._talk and self.t - self._talk[2] < self._talk[0].long
        return -round(7 * self.s) if talking and int(self.t / BOB) % 2 else 0

    def _draw(self) -> None:
        t = self.t
        if self._dark is not None:
            opacity = round(255 * _soft((t - self._dark_in) / 1.0))
            if self._dark_out is not None:
                opacity = round(opacity * (1 - _soft((t - self._dark_out) / 0.9)))
            if opacity != self._dark_shown:
                self._dark_shown = opacity
                self._dark.show_bytes(self._dark_data, self.w, self.h, opacity)
        if self._hacker is not None:
            age = t - self._hacker_in
            up = min(1.05, 1 - math.exp(-7 * age) * math.cos(6 * age))
            if self._hacker_out is not None:
                up -= 1.3 * _soft((t - self._hacker_out) / 0.6)
                if t - self._hacker_out > 0.7:
                    self._drop(self._hacker)
                    self._hacker = None
            if self._hacker is not None:
                self._hacker.move(self.left, round(self.top + self.h - self.hacker_size[1] * up + self.bob()))
        if self._talk:
            bubble, window, start, before = self._talk
            n = bubble.typed(t - start)
            if n != before:
                for _ in range(bubble.word_starts(before, n)):
                    self.sounds.play("type")
                self._talk[3] = n
                window.show_bytes(bubble.picture(n), *bubble.size, 255)
            x, y = self._head[0], self._head[1] + self.bob()
            window.move(round(self.left + x - bubble.tip[0]), round(self.top + y - bubble.tip[1]))
        if self._screen is not None:
            self._draw_screen()

    def _draw_screen(self) -> None:
        t, k = self.t, self.k
        if self.scene == "wipe":
            image = self._wipe((t - self.wipe_at) / 0.8)
        else:
            image = self._frame()
            if self.scene in ("results", "off"):
                self._draw_results(image, t - self.results_at)
            if self.scene == "off":
                image = self._switch_off(image, t - self.out_at)
        big = image.resize((image.width * k, image.height * k), Image.Resampling.NEAREST)
        start, far, long = self.shake
        dx = dy = 0
        if 0 <= t - start < long:
            reach = far * k * (1 - (t - start) / long)
            dx, dy = round(reach * math.sin(t * 71)), round(reach * math.cos(t * 53))
        self._screen.x = round(self.left + self.screen_at[0] + dx)
        self._screen.y = round(self.top + self.screen_at[1] + dy)
        self._screen.show_bytes(_ready(big), *big.size, 255)

    def _draw_results(self, image: Image.Image, age: float) -> None:
        """You won: a card over the battle with how it went, that fills up, and saves."""
        scene = Image.new("RGBA", (W, H))
        d = ImageDraw.Draw(scene)
        d.rectangle((0, 0, W, H), fill=(16, 16, 28, round(150 * _soft(age / 0.3))))
        drop = round(-150 * (1 - _soft(age / 0.35)) + 4 * math.sin(min(1.0, age / 0.5) * math.pi) * (age < 0.5))
        x0, y0, x1, y1 = 14, 8 + drop, W - 14, H - 8 + drop
        _box(d, (x0, y0, x1, y1), WHITE, MENU_EDGE, None, radius=5)
        if age >= 0.55:                         # YOU WIN!, twice as big
            title = Image.new("RGBA", (6 * 8 + 1, 8))
            gold = (248, 192, 40) if int(age * 4) % 2 else (240, 160, 32)
            _text(ImageDraw.Draw(title), 0, 0, "YOU WIN!", gold, (128, 72, 16))
            title = title.resize((title.width * 2, title.height * 2), Image.Resampling.NEAREST)
            pop = 1 + 0.3 * (1 - _soft((age - 0.55) / 0.2))
            title = title.resize((round(title.width * pop), round(title.height * pop)), Image.Resampling.NEAREST)
            scene.alpha_composite(title, (W // 2 - title.width // 2, y0 + 14 - (title.height - 16) // 2))
            for i, (sx, sy) in enumerate(((52, 16), (186, 14), (64, 34), (176, 36))):
                if int(age * 5 + i) % 3:
                    r = 4 if (int(age * 5) + i) % 2 else 2
                    d.polygon([(sx + math.cos(j * math.pi / 4) * (r if j % 2 == 0 else r / 2.5),
                                sy + y0 + math.sin(j * math.pi / 4) * (r if j % 2 == 0 else r / 2.5)) for j in range(8)],
                              fill=(248, 224, 64))
        scene.alpha_composite(self.faces["happy"], (24, y0 + 38 - (1 if int(age * 3) % 2 else 0)))
        rows = (("FOE", "HACKERMAN"), ("RESULT", "DELETED"), ("WIDGETS", "ALL SAFE"))
        for i, (label, value) in enumerate(rows):
            if age >= 0.95 + 0.35 * i:
                y = y0 + 46 + 14 * i
                _text(d, 112, y, label, MENU_LINE)
                _text(d, 160, y, value, MENU_TEXT, MENU_SHADOW)
        if age >= 2.0:                          # the EXP, counting up
            fill = _soft((age - 2.0) / 1.1)
            y = y0 + 88
            _text(d, 112, y, "EXP", MENU_LINE)
            _text(d, 160, y, f"+{round(9999 * fill)}", MENU_TEXT, MENU_SHADOW)
            d.rectangle((112, y + 11, 214, y + 15), fill=INK)
            d.rectangle((113, y + 12, 113 + round(100 * fill), y + 14), fill=EXP)
            if fill >= 1 and int(age * 4) % 2:
                _text(d, 176, y + 18, "LV UP!", (232, 56, 40))
        if age >= 3.4:                          # it saves
            y = y1 - 18
            if age < 4.5:
                text = "SAVING" + "." * (int(age * 4) % 4)
            else:
                text = "SAVED! HAPPY NEW YEAR!"
            _text(d, W // 2 - 3 * len(text), y, text, MENU_TEXT, MENU_SHADOW)
        image.alpha_composite(scene, (4, 4))

    def _switch_off(self, image: Image.Image, age: float) -> Image.Image:
        """Like an old TV: it goes white and flat, then a line, then a dot, then nothing."""
        out = Image.new("RGBA", image.size)
        w, h = image.size
        white = Image.new("RGBA", image.size, (255, 255, 255, 255))
        if age < 0.3:
            p = _soft(age / 0.3)
            tall = max(2, round(h * (1 - p)))
            picture = Image.blend(image, white, min(1.0, p * 1.4)).resize((w, tall), Image.Resampling.NEAREST)
            out.paste(picture, (0, (h - tall) // 2))
        elif age < 0.5:
            wide = max(2, round(w * (1 - _soft((age - 0.3) / 0.2))))
            ImageDraw.Draw(out).rectangle(((w - wide) // 2, h // 2 - 1, (w + wide) // 2, h // 2), fill=(255, 255, 255, 255))
        elif age < OFF_LONG:
            fade = round(255 * (1 - _soft((age - 0.5) / (OFF_LONG - 0.5))))
            d = ImageDraw.Draw(out)
            r = 1
            d.ellipse((w // 2 - 3 * r, h // 2 - 3 * r, w // 2 + 3 * r, h // 2 + 3 * r), fill=(200, 230, 255, fade // 3))
            d.rectangle((w // 2 - r, h // 2 - r, w // 2 + r, h // 2 + r), fill=(255, 255, 255, fade))
        return out

    def _wipe(self, p: float) -> Image.Image:
        """Stripes from both sides, in turn: a battle begins."""
        image = Image.new("RGBA", (W + 8, H + 8))
        d = ImageDraw.Draw(image)
        bands = 8
        tall = (H + 8) / bands
        for i in range(bands):
            reach = round((W + 8) * _soft(p * 1.4 - i * 0.05))
            y0, y1 = round(i * tall), round((i + 1) * tall) - 1
            if reach > 0:
                d.rectangle((0, y0, reach, y1) if i % 2 == 0 else (W + 8 - reach, y0, W + 8, y1), fill=(16, 16, 24, 255))
        return image

    def _frame(self) -> Image.Image:
        """One picture of the game, at its own size, with a frame round it."""
        t = self.t
        outer = Image.new("RGBA", (W + 8, H + 8))
        ImageDraw.Draw(outer).rounded_rectangle((0, 0, W + 7, H + 7), radius=5, fill=(30, 32, 40, 255))
        scene = self.backdrop.copy()
        d = ImageDraw.Draw(scene)
        slide = _soft((t - self.slide_at) / 1.0)
        away = 110 * (1 - slide)
        for x0, y0, x1, y1 in ((142 + away, 64, 236 + away, 88), (-6 - away, 98, 122 - away, 126)):
            d.ellipse((x0, y0, x1, y1), fill=PAD_RIM)
            d.ellipse((x0 + 4, y0 + 3, x1 - 4, y1 - 3), fill=PAD)
            d.ellipse((x0 + 16, y0 + 5, x1 - 30, y0 + 11), fill=PAD_TOP)
        close = self.close_at is not None and self.boom_at is None      # his face fills it all
        self._draw_him(scene, t, slide)
        if not close:
            self._draw_you(scene, t, slide)
        if slide >= 1 and not close and self.boom_at is None:      # not over him in his crater
            self._draw_boxes(d)
        for item in self.fx[:]:
            if not self._draw_fx(scene, d, item, t):
                self.fx.remove(item)
        self._draw_cat(scene, t)
        if self.boom_clip is not None:          # the exploding cat GIF, over all of the top
            clip, start = self.boom_clip
            if t - start < clip.long:
                scene.paste(clip.at(t - start), (0, 0))
        if self.boom_at is not None:
            self._draw_boom(d, t - self.boom_at)
        self._draw_text(d, t)
        start, long = self.flash
        if 0 <= t - start < long:
            scene = Image.blend(scene, Image.new("RGBA", (W, H), WHITE + (255,)), 0.9 * (1 - (t - start) / long))
        outer.paste(scene, (4, 4))
        return outer

    def _hp(self, who: str) -> float:
        """The bar runs down to where it should be."""
        goal = self.hp[who]
        speed = 14 if (who == "him" and self.hit_at is not None) else 45
        shown = self.shown_hp[who]
        step = speed / 30
        self.shown_hp[who] = goal if abs(goal - shown) <= step else shown - step if shown > goal else shown + step
        return self.shown_hp[who]

    def _draw_boxes(self, d: ImageDraw.ImageDraw) -> None:
        if self.boom_at is None:                # his box, top left
            d.rounded_rectangle((12, 14, 114, 42), radius=5, fill=BOX_SHADE)
            _box(d, (10, 12, 112, 40), BOX, BOX_EDGE, radius=5)
            _text(d, 18, 17, "HACKERMAN", INK, BOX_SHADE)
            _text(d, 82, 17, "LV99", INK, BOX_SHADE)
            self._bar(d, 28, 27, self._hp("him"))
        d.rounded_rectangle((126, 74, 234, 112), radius=5, fill=BOX_SHADE)     # yours, right
        _box(d, (124, 72, 232, 110), BOX, BOX_EDGE, radius=5)
        _text(d, 132, 77, "YOUR PC", INK, BOX_SHADE)
        _text(d, 202, 77, "LV5", INK, BOX_SHADE)
        hp = self._hp("me")
        self._bar(d, 144, 86, hp)
        number = f"{max(0, math.ceil(hp))}/100"
        _text(d, 225 - 6 * len(number), 96, number, INK, BOX_SHADE)
        d.rectangle((140, 105, 226, 107), fill=BAR_BACK)
        d.rectangle((141, 106, 141 + (84 if self.won else 26), 106), fill=EXP)

    def _bar(self, d: ImageDraw.ImageDraw, x: int, y: int, hp: float) -> None:
        d.rounded_rectangle((x, y, x + 78, y + 8), radius=2, fill=HP_TAG)
        _text(d, x + 3, y + 1, "HP", HP_LETTERS)
        d.rectangle((x + 16, y + 2, x + 76, y + 6), fill=BAR_BACK)
        d.rectangle((x + 17, y + 3, x + 75, y + 5), fill=WHITE)
        fill = round(58 * max(0.0, hp) / 100)
        if fill > 0:
            colour = HP_COLOURS[0 if hp > 50 else 1 if hp > 20 else 2]
            d.rectangle((x + 17, y + 3, x + 17 + fill, y + 5), fill=colour)
            d.line((x + 17, y + 3, x + 17 + fill, y + 3), fill=tuple(min(255, v + 50) for v in colour))

    def _draw_him(self, scene: Image.Image, t: float, slide: float) -> None:
        if self.boom_at is not None:
            if t - self.boom_at > KO_AFTER:     # what's left of him, where he stood: in a crater, out cold
                if self.ko is not None:         # the GIF, in its round hole
                    frame = self.ko.at(t - self.boom_at - KO_AFTER)
                    scene.alpha_composite(frame, (CRATER_AT[0] - frame.width // 2, CRATER_AT[1] - frame.height // 2))
                else:
                    scene.alpha_composite(self.crater)
            return
        if self.close_at is not None:           # his face, close: about to blow
            p = _soft((t - self.close_at) / 0.5)
            grow = 0.3 + 0.7 * p
            face = self.face.resize((max(2, round(self.face.width * grow)), max(2, round(self.face.height * grow))),
                                    Image.Resampling.NEAREST)
            d = ImageDraw.Draw(scene)
            for i in range(28):                 # lines rushing out from behind him
                a = i / 28 * 2 * math.pi + t * 2
                r0 = 40 + (t * 150 + i * 13) % 90
                d.line((120 + math.cos(a) * r0, 56 + math.sin(a) * r0, 120 + math.cos(a) * (r0 + 18),
                        56 + math.sin(a) * (r0 + 18)), fill=(232, 72, 56) if i % 2 else (248, 176, 48), width=2)
            tremble = (t - self.close_at) * 2.5
            x = round(120 - face.width / 2 + self.rnd.uniform(-tremble, tremble))
            y = round(58 - face.height / 2 + self.rnd.uniform(-tremble, tremble))
            scene.alpha_composite(face, (x, max(0, y)))
            return
        sprite = self.enemy
        x, y = round(189 - sprite.width / 2 + 110 * (1 - slide)), 78 - sprite.height
        if self.change_at is not None:          # he changes: red and purple, bigger, power all round
            age = t - self.change_at
            if int(age / (2 * BEAT)) % 2 == 0:
                sprite = self.enemy_turned
            grow = 1 + 0.2 * _soft(age / 2.5)
            sprite = sprite.resize((round(sprite.width * grow), round(sprite.height * grow)), Image.Resampling.NEAREST)
            x, y = round(186 - sprite.width / 2), round(80 - sprite.height - 3 * _soft(age / 2.5))
            d = ImageDraw.Draw(scene)
            for i in range(14):
                a = i / 14 * 2 * math.pi + age * 1.5
                r = 46 + 7 * math.sin(age * 9 + i)
                d.line((186 + math.cos(a) * 26, 44 + math.sin(a) * 26, 186 + math.cos(a) * r, 44 + math.sin(a) * r),
                       fill=(184, 24, 96) if i % 2 else (248, 120, 96), width=2)
        elif self.cat_at is not None and t - self.cat_at >= self._flight():     # the cat comes at him: he can't believe it
            sprite = self.enemy_shocked
            x, y = round(189 - sprite.width / 2 + self.rnd.uniform(-1, 1)), 80 - sprite.height
            if self.hit_at is not None:         # and on every beat of the drop
                age = t - self.hit_at
                x += round(3 * math.sin(age * 40) * (1 - (age % BEAT) / BEAT))
        if self._blinking("him", t):
            return
        scene.alpha_composite(sprite, (x, max(-30, y)))

    def _draw_you(self, scene: Image.Image, t: float, slide: float) -> None:
        if self._blinking("me", t):
            return
        x = round(PC_AT[0] - 110 * (1 - slide))
        top = PC_AT[1]
        if self.glow_at is not None:            # powered up: it glows
            d = ImageDraw.Draw(scene)
            r = 46 + 3 * math.sin((t - self.glow_at) * 8)
            d.ellipse((x + 38 - r, 74 - r * 0.8, x + 38 + r, 74 + r * 0.8), outline=SPECIAL, width=2)
            d.ellipse((x + 38 - r + 5, 74 - r * 0.8 + 4, x + 38 + r - 5, 74 + r * 0.8 - 4), outline=(248, 200, 48))
        face = self.mood_now(t)
        if face != self._face_was:              # a new mood: a little hop, and the screen blinks
            self._face_was, self._face_at = face, t
        hop = 1 if t - self._face_at < 0.12 else 0
        scene.alpha_composite(self.faces[face], (x, top - hop))
        if t - self._face_at < 0.07:
            x0, y0, x1, y1 = SCREEN
            ImageDraw.Draw(scene).rectangle((x + x0, top - hop + y0, x + x1 - 1, top - hop + y1 - 1), fill=WHITE)

    def mood_now(self, t: float) -> str:
        """What is on your screen: a photo for a moment, else its own face."""
        mood, until = self.react
        if t < until:
            return mood
        return "fine" if self.hp["me"] > 50 else "worried"

    def _blinking(self, who: str, t: float) -> bool:
        age = t - self.blink[who]
        return 0 <= age < 0.6 and int(age / 0.1) % 2 == 0

    def _dizzy(self, d, age: float) -> None:
        """Stars going round his head."""
        for i in range(4):
            a = age * 7 + i * math.pi / 2
            x, y = 186 + math.cos(a) * 18, 14 + math.sin(a) * 5
            r = 5 if math.sin(a) > 0 else 3
            d.polygon([(x + math.cos(j * math.pi / 5) * (r if j % 2 else r / 2.2),
                        y + math.sin(j * math.pi / 5) * (r if j % 2 else r / 2.2)) for j in range(10)],
                      fill=(248, 224, 64), outline=(232, 72, 56))
        if int(age * 3) % 2:
            _text(d, 168, 2, "DIZZY!", (232, 56, 40), WHITE)

    def _draw_attack(self, scene, d, thing: str, age: float, rnd: random.Random) -> bool:
        """His attacks. First his laptop sends it off: code spraying out of it."""
        if age < CAST + 0.2:
            p = age / (CAST + 0.2)
            for i in range(14):
                q = (p * 1.6 + i / 14) % 1
                a = math.radians(200 + 70 * ((i * 37) % 14) / 14)
                x, y = 212 + math.cos(a) * 52 * q, 52 + math.sin(a) * 40 * q
                _text(d, round(x), round(y), "10"[(i + int(age * 20)) % 2], (72, 232, 112) if i % 3 else (200, 255, 210))
            r = 8 + 4 * math.sin(age * 30)
            d.ellipse((212 - r, 52 - r * 0.7, 212 + r, 52 + r * 0.7), outline=(72, 232, 112), width=2)
        a, hit, long = age - CAST, *STRIKES[thing]
        if a < 0:
            return True
        you = YOU
        if thing == "horse":                    # it jumps out of his laptop, rolls up to you, opens: bugs!
            if a < 0.45:                        # over the boxes, in a jump
                p = a / 0.45
                x, y = 204 + (126 - 204) * p, 66 + (108 - 66) * p - math.sin(math.pi * p) * 34
                roll = 0.0
            else:
                roll = _soft(min(1.0, (a - 0.45) / 0.4))
                x = 126 - 16 * roll
                y = 108 - (1 if roll < 1 and int(a * 14) % 2 else 0)
                if a < 0.55:                    # it lands with a bump
                    y += 1
            sprite = self.horses[1 if a > 0.85 else 0]
            if a < long - 0.25 or int(a * 20) % 2:
                scene.alpha_composite(sprite, (round(x - sprite.width / 2), round(y - sprite.height)))
            if 0 < roll < 1:
                for i in range(3):              # dust behind the wheels
                    dx = 22 + i * 7 + (a * 40 % 7)
                    d.point((round(x + dx), round(y - 2 - i)), fill=(200, 184, 150))
            bug = self.smalls["bug"]
            for i in range(9):
                b = a - 0.9 - i * 0.07
                if b < 0:
                    continue
                tx, ty = you[0] + rnd.uniform(-30, 26), you[1] + rnd.uniform(-26, 14)
                sx, sy = x - 3, y - 17
                p = min(1.0, b / 0.35)
                bx = sx + (tx - sx) * p + (math.sin(b * 30 + i) * 2 if p >= 1 else 0)
                by = sy + (ty - sy) * p - math.sin(math.pi * p) * 14 + (math.cos(b * 26 + i) * 2 if p >= 1 else 0)
                scene.alpha_composite(bug, (round(bx - bug.width / 2), round(by - bug.height / 2)))
            return a < long
        if thing == "mail":                     # it rains mail on you, and the inbox counts up
            mail = self.smalls["mail"]
            landed = 0
            for i in range(30):
                b = a - i * 0.035
                if b < 0:
                    continue
                fall = b / 0.5
                x0 = you[0] + rnd.uniform(-44, 44)
                if fall >= 1:
                    landed += 1
                    if fall < 1.3:              # a puff where it lands
                        r = round(3 + 6 * (fall - 1) / 0.3)
                        d.ellipse((x0 - r, 104 - r / 2, x0 + r, 104 + r / 2), outline=WHITE)
                    continue
                x = x0 + math.sin(b * 12 + i) * 5
                y = -12 + (104 + 12) * fall * fall
                scene.alpha_composite(mail, (round(x - mail.width / 2), round(y - mail.height / 2)))
            if landed and a < long - 0.1:
                label = "999+" if landed > 24 else str(landed * 7 if landed > 4 else landed)
                w = 6 * len(label) + 5
                x0, y0 = 90 - w // 2, 32
                d.rounded_rectangle((x0, y0, x0 + w, y0 + 11), radius=5, fill=(232, 56, 40), outline=INK)
                _text(d, x0 + 3, y0 + 2, label, WHITE)
            return a < long
        if thing == "lock":                     # a padlock slams on you, chains round it, and the note
            lock = self.padlock
            p = min(1.0, a / hit)
            y = -40 + (you[1] + 4 + 40) * p * p
            squash = 1.0
            if a >= hit:
                squash = 1 - 0.25 * max(0.0, 1 - (a - hit) / 0.2)
                y = you[1] + 4
            if a >= hit:                        # the chains, across your PC
                grow = min(1.0, (a - hit) / 0.3)
                for sx, sy, ex, ey in ((18, 40, 96, 110), (96, 40, 18, 110)):
                    steps = round(13 * grow)
                    for k in range(steps):
                        q = k / 12
                        cx, cy = sx + (ex - sx) * q, sy + (ey - sy) * q
                        rx, ry = (4, 3) if k % 2 else (3, 4)
                        d.ellipse((cx - rx - 1, cy - ry - 1, cx + rx + 1, cy + ry + 1), outline=INK, width=1)
                        d.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), outline=(200, 200, 212) if k % 2 else (150, 150, 166), width=2)
            sprite = lock.resize((round(lock.width * (2 - squash)), round(lock.height * squash)), Image.Resampling.NEAREST)
            scene.alpha_composite(sprite, (round(you[0] - sprite.width / 2), round(y - sprite.height / 2)))
            if a >= hit + 0.35 and int((a - hit) * 6) % 3:      # the ransom note, blinking
                x0, y0 = 104, 6
                d.rectangle((x0, y0, x0 + 100, y0 + 30), fill=WHITE, outline=(232, 56, 40), width=2)
                _text(d, x0 + 8, y0 + 5, "PAY 1 BITCOIN", (232, 56, 40))
                _text(d, x0 + 8, y0 + 17, "OR LOSE IT ALL", INK)
            return a < long
        # the pop-up storm: windows everywhere, faster and faster, then gone
        many = 26
        for i in range(many):
            born = 0.5 * (1 - (1 - i / many) ** 1.6) * 2
            b = a - born
            if b < 0:
                continue
            gone = a - (long - 0.5) - i * 0.012
            if gone > 0.12:
                continue
            sprite = self.minis[i % len(self.minis)]
            x = rnd.uniform(0, 150) if i % 3 else rnd.uniform(10, 110)
            y = rnd.uniform(0, 96)
            grow = min(1.0, b / 0.06) * (1 - max(0.0, gone) / 0.12)
            if grow < 1:
                sprite = sprite.resize((max(1, round(sprite.width * grow)), max(1, round(sprite.height * grow))),
                                       Image.Resampling.NEAREST)
            scene.alpha_composite(sprite, (round(x + 15 - sprite.width / 2), round(y + 11 - sprite.height / 2)))
        return a < long

    def _draw_fx(self, scene: Image.Image, d: ImageDraw.ImageDraw, item: list, t: float) -> bool:
        kind, age = item[0], t - item[1]
        if kind == "attack":
            return self._draw_attack(scene, d, item[2], age, random.Random(item[3]))
        if kind == "volley":                    # five of a thing fly at you
            sprite = self.smalls[item[2]]
            for i in range(5):
                p = (age - i * 0.12) / 0.55
                if 0 <= p <= 1:
                    x = 184 + (60 - 184) * p
                    y = 44 + (86 - 44) * p - math.sin(math.pi * p) * 34 + (i - 2) * 6
                    scene.alpha_composite(sprite, (round(x - sprite.width / 2), round(y - sprite.height / 2)))
            return age < 1.2
        if kind == "HACKED":                    # you try to run: his code all over your PC
            for i in range(9):
                y = 40 + (i * 11 + round(age * 90)) % 62           # over your PC only
                x = YOU[0] - 44 + (i * 23) % 60
                _text(d, x, y, ("0101", "ERROR", "1100", "NO", "HACK", "0110", "LOL", "1001", "RUN?")[i], (48, 200, 96), INK)
            if age > 0.3 and int(age * 6) % 2:
                _text(d, YOU[0] - 39, YOU[1] - 26, "ACCESS DENIED", (232, 56, 40), WHITE)
            return age < 1.4
        if kind == "FIREWALL":                  # a wall of bricks comes up before him, and burns
            up = round(34 * _soft(age / 0.4))
            top = 80 - up
            d.rectangle((148, top, 228, 80), fill=(184, 72, 48), outline=INK)
            for row, y in enumerate(range(top + 6, 80, 6)):
                d.line((148, y, 228, y), fill=(232, 200, 168))
                for x in range(148 + (row % 2) * 6, 228, 12):
                    d.line((x, y - 6, x, y), fill=(232, 200, 168))
            for i in range(10):
                flame = 9 + round(5 * math.sin(age * 25 + i * 2))
                cx = 152 + i * 8
                d.polygon([(cx - 4, top), (cx, top - flame), (cx + 4, top)], fill=(248, 144, 32), outline=(232, 56, 40))
                d.polygon([(cx - 2, top), (cx, top - flame // 2), (cx + 2, top)], fill=(248, 224, 64))
            return age < 1.0
        if kind == "BRICK CAT":                 # up it comes, and the brick goes at his head
            if age < 0.35:
                p = _soft(age / 0.35)
                x, y, size, turn = 40 + 70 * p, 120 - 62 * p, 0.6 + 0.4 * p, 0
            elif age < 0.6:
                p = (age - 0.35) / 0.25
                x, y, size, turn = 110 + 50 * p * p, 58 - 12 * p * p, 1.0 + 0.2 * p, -18 * p
            else:
                p = (age - 0.6) / 0.5
                x, y, size, turn = 160 - 90 * p, 46 + 70 * p * p, 1.2 - 0.4 * p, -18 + 40 * p
            sprite = self.brick.resize((round(self.brick.width * size), round(self.brick.height * size)),
                                       Image.Resampling.NEAREST)
            if turn:
                sprite = sprite.rotate(turn, resample=Image.Resampling.NEAREST, expand=True)
            scene.alpha_composite(sprite, (round(x - sprite.width / 2), round(y - sprite.height / 2)))
            if 0.55 <= age < 0.9:
                sx, sy = 180, 30
                d.polygon([(sx + math.cos(a * math.pi / 5) * (14 if a % 2 else 6),
                            sy + math.sin(a * math.pi / 5) * (14 if a % 2 else 6)) for a in range(10)],
                          fill=(248, 224, 64), outline=(232, 72, 56))
                _text(d, 168, 2, "BONK!", (232, 56, 40), WHITE)
            return age < 1.1
        if kind in CLIP_MOVES and item[2] is not None:          # the real one, in a box between you
            clip, (start, until, long) = item[2], item[3]
            speed = CLIP_MOVES[kind][3]
            if kind == "CHAIR SPIN":            # no box: the chair rolls up to him and spins right there
                frame = clip.at(age * speed)
                if age < 0.45:
                    p = _soft(age / 0.45)
                    x, y = YOU[0] + (138 - YOU[0]) * p, YOU[1] + (50 - YOU[1]) * p - math.sin(math.pi * p) * 16
                elif age < long - 0.35:
                    x, y = 138 + math.sin(age * 9) * 1.5, 50
                else:
                    p = (age - (long - 0.35)) / 0.35
                    x, y = 138 - 150 * p * p, 50 + 30 * p
                scene.alpha_composite(frame, (round(x - frame.width / 2), round(y - frame.height / 2)))
                if age >= start:
                    self._dizzy(d, age - start)
                return age < long
            grow = _soft(age / 0.2) * (1 - _soft((age - (long - 0.2)) / 0.2))
            size = max(2, round(84 * grow))
            x0, y0 = 94 + (84 - size) // 2, 4 + (84 - size) // 2
            d.rectangle((x0 - 3, y0 - 3, x0 + size + 2, y0 + size + 2), fill=INK)
            d.rectangle((x0 - 2, y0 - 2, x0 + size + 1, y0 + size + 1), outline=(248, 200, 48))
            frame = clip.at(age * speed).resize((size, size), Image.Resampling.NEAREST)
            back = Image.new("RGBA", frame.size, WHITE + (255,))
            back.alpha_composite(frame)
            scene.paste(back, (x0, y0))
            n = int((age - start) / ((until - start) / 20))
            if start <= age < until and n % 2:  # where a paw lands
                sx, sy = 182 + self.rnd.randint(-6, 10), 34 + self.rnd.randint(-12, 12)
                d.polygon([(sx + math.cos(a * math.pi / 4) * (9 if a % 2 else 4),
                            sy + math.sin(a * math.pi / 4) * (9 if a % 2 else 4)) for a in range(8)],
                          fill=(248, 224, 64), outline=(232, 72, 56))
                _text(d, 176, 2, ("POW!", "WHAM!", "BAM!")[n // 2 % 3], (232, 56, 40), WHITE)
            return age < long
        if kind == "CHAIR SPIN":                # a chair spins over to him, round and round: he gets dizzy
            start, until, long = DRAWN[kind]
            p = min(1.0, age / start)
            x, y = 70 + (176 - 70) * _soft(p), 78 + (66 - 78) * p - math.sin(math.pi * p) * 18
            sprite = self.chair if int(age * 14) % 2 else ImageOps.mirror(self.chair)
            if age < start + 0.25:
                scene.alpha_composite(sprite, (round(x - sprite.width / 2), round(y - sprite.height / 2)))
            if age >= start:
                self._dizzy(d, age - start)
            return age < long
        if kind == "HAYMAKER":                  # fist after fist, from the side
            start, until, long = DRAWN[kind]
            for i in range(8):
                b = age - start - i * (until - start) / 8
                if 0 <= b < 0.22:
                    p = b / 0.22
                    x, y = 110 + (184 - 110) * p, 30 + (i % 3) * 8 - math.sin(math.pi * p) * 6
                    fist = self.fist if i % 2 else ImageOps.flip(self.fist)
                    scene.alpha_composite(fist, (round(x - fist.width / 2), round(y - fist.height / 2)))
                    if p > 0.75:
                        _text(d, 172, 2, ("POW!", "WHAM!", "BAM!")[i % 3], (232, 56, 40), WHITE)
            return age < long
        if kind == "KUNG FU CAT":               # it leaps in, boxes him, flips back out
            if age < PUNCHES[0]:
                p = age / PUNCHES[0]
                x, y, frame = 40 + (150 - 40) * p, 82 + (52 - 82) * p - math.sin(math.pi * p) * 34, 0
            elif age < PUNCHES[1]:
                n = int((age - PUNCHES[0]) / ((PUNCHES[1] - PUNCHES[0]) / 12))
                x, y, frame = 150 + (n % 2) * 3, 52 - (n % 4 == 1) * 2, 1 + n % 2
                if n % 2:                       # where a paw lands
                    sx, sy = 176 + self.rnd.randint(-4, 8), 34 + self.rnd.randint(-10, 10)
                    d.polygon([(sx + math.cos(a * math.pi / 4) * (9 if a % 2 else 4),
                                sy + math.sin(a * math.pi / 4) * (9 if a % 2 else 4)) for a in range(8)],
                              fill=(248, 224, 64), outline=(232, 72, 56))
                    _text(d, 168, 4, ("POW!", "WHAM!", "BAM!")[n // 2 % 3], (232, 56, 40), WHITE)
            else:
                p = (age - PUNCHES[1]) / (FU_LONG - PUNCHES[1])
                x, y, frame = 150 - 140 * p, 52 - math.sin(math.pi * p) * 40 + 40 * p, 3
            sprite = self.fu[frame]
            if frame == 3:                      # the flip
                sprite = sprite.rotate(-360 * min(1.0, p * 1.5), resample=Image.Resampling.NEAREST, expand=True)
            scene.alpha_composite(sprite, (round(x - sprite.width / 2), round(y - sprite.height / 2)))
            return age < FU_LONG
        if kind == "blast":                     # the cat blows up on him
            if age < 0.7:
                for i, colour in enumerate(((232, 56, 40), (248, 144, 32), (248, 224, 64), (255, 255, 232))):
                    r = (age * 110 - i * 7) * (1 - _soft((age - 0.45) / 0.25))
                    if r > 0:
                        d.ellipse((186 - r, 44 - r * 0.85, 186 + r, 44 + r * 0.85), fill=colour)
                _text(d, 160, 2, "KA-BOOM!", (232, 56, 40), WHITE)
            return age < 0.7
        return False

    def _draw_cat(self, scene: Image.Image, t: float) -> None:
        """The black cat: it comes up from your PC and spins round like a 3D
        model, faster and faster, flies at him and blows up on the drop. Then
        it is back, spinning to the beat."""
        if self.cat_at is None:
            return
        age = t - self.cat_at
        to_drop = DROP - RISER
        if self.spin is not None:
            return self._draw_spin(scene, t, age, to_drop)
        turns = age * (1.0 + 1.6 * min(1.0, age / to_drop)) if age < to_drop else age * 1.2
        if age < to_drop - 0.3:                 # up from your PC
            p = _soft(age / 1.2)
            x, y = 60, 92 - 50 * p - 3 * math.sin(age * 8)
            size = 0.5 + 0.7 * p
        elif age < to_drop:                     # at him
            p = (age - (to_drop - 0.3)) / 0.3
            x, y, size = 60 + (186 - 60) * p * p, 42 + (44 - 42) * p * p, 1.2
        elif age < to_drop + 0.7:               # it blew up on him
            return
        elif self.boom_at is None:              # back out of the smoke, and on the beat
            p = _soft((age - to_drop - 0.7) / 0.4)
            beat = ((age - to_drop) % BEAT) / BEAT
            x, y = 104, 66 - 8 * (1 - beat)
            size = 1.2 * p
        else:                                   # it won: in the middle, big
            p = _soft((t - self.boom_at - 1.6) / 0.8)
            beat = ((age - to_drop) % BEAT) / BEAT
            x, y = 104 + (120 - 104) * p, 66 + (54 - 66) * p - 6 * (1 - beat)
            size = 1.2 + 0.3 * p
        if self.close_at is not None and self.boom_at is None:
            return                              # his face fills the screen
        turn = math.cos(2 * math.pi * turns)
        sprite = self.spinner[0 if turn >= 0 else 1]
        if turn < 0:
            sprite = ImageOps.mirror(sprite)
        wide = max(2, round(sprite.width * size * max(0.12, abs(turn))))
        tall = max(2, round(sprite.height * size))
        frame = sprite.resize((wide, tall), Image.Resampling.NEAREST)
        scene.alpha_composite(frame, (round(x - wide / 2), round(y - tall / 2)))

    def _flight(self) -> float:
        """How long after the last move begins the cat flies at him."""
        return DROP - RISER - (FLIES if self.spin is not None else 0.3)

    def _draw_spin(self, scene: Image.Image, t: float, age: float, to_drop: float) -> None:
        """The spinning cat GIF: it plays from your PC over to him so that its
        own explosion is on the drop. Then its big spinning goes round on a
        loop, as a dance."""
        clip = self.spin
        speed = clip.burst / to_drop
        if age * speed < clip.long:             # over your PC, then at him, and the blast
            p = min(1.0, max(0.0, (age - (to_drop - FLIES)) / FLIES)) ** 1.6
            x, y = 60 + (186 - 60) * p, 52 + (44 - 52) * p - math.sin(math.pi * p) * 16
            frame, size = clip.at(age * speed), 1.0
        else:
            if self.close_at is not None and self.boom_at is None:
                return                          # his face fills the screen
            beat = ((age - to_drop) % BEAT) / BEAT
            loop = clip.big or [len(clip.frames) - 1]
            frame = clip.frames[loop[int((age - clip.long / speed) * 20) % len(loop)]]
            if self.boom_at is None:
                p = _soft((age - clip.long / speed) / 0.4)
                x, y, size = 104, 64 - 6 * (1 - beat), 0.75 * p
            else:
                p = _soft((t - self.boom_at - 1.6) / 0.8)
                x, y, size = 104 + (120 - 104) * p, 64 + (54 - 64) * p - 5 * (1 - beat), 0.75 + 0.2 * p
        if size != 1.0:
            if size <= 0.02:
                return
            frame = frame.resize((max(2, round(frame.width * size)), max(2, round(frame.height * size))),
                                 Image.Resampling.NEAREST)
        scene.alpha_composite(frame, (round(x - frame.width / 2), round(y - frame.height / 2)))

    def _draw_boom(self, d: ImageDraw.ImageDraw, age: float) -> None:
        """He explodes: rings of fire that grow, bits flying everywhere, then smoke."""
        cx, cy = 120, 56
        if age < 1.6:
            fade = 1 - _soft((age - 1.1) / 0.5)
            for i, colour in enumerate(((232, 56, 40), (248, 144, 32), (248, 224, 64), (255, 255, 232))):
                r = (age * 200 - i * 12) * fade
                if r > 0:
                    r *= 1 + 0.08 * math.sin(age * 30 + i)
                    d.ellipse((cx - r, cy - r * 0.8, cx + r, cy + r * 0.8), fill=colour)
        for a, speed, colour in self.debris:
            r = speed * age
            x, y = cx + math.cos(a) * r, cy + math.sin(a) * r * 0.8 + 40 * age * age
            if -4 < x < W + 4 and -4 < y < 112:
                d.rectangle((round(x) - 1, round(y) - 1, round(x) + 1, round(y) + 1), fill=colour)
        if age > 1.0 and self.ko is None:       # smoke that drifts up and goes, where he stood (the GIF has its own)
            fade = max(0.0, 1 - (age - 1.0) / 2.5)
            for i in range(7):
                r = round((10 + 3 * i) * fade + 2)
                x = 188 + (i - 3) * 11 + 3 * math.sin(age * 2 + i)
                y = 60 - (age - 1.0) * (7 + i) - (i % 2) * 7
                if r > 2:
                    d.ellipse((x - r, y - r, x + r, y + r), fill=(184, 184, 192), outline=(128, 128, 140))

    def _draw_text(self, d: ImageDraw.ImageDraw, t: float) -> None:
        if self.menu is not None:               # the moves on the left, about the one under the arrow on the right
            _box(d, (0, 112, 165, H - 1), WHITE, MENU_EDGE, MENU_LINE, radius=4)
            _box(d, (166, 112, W - 1, H - 1), WHITE, MENU_EDGE, MENU_LINE, radius=4)
            for i, move in enumerate(self.menu):
                x, y = (18 if i % 2 == 0 else 92), 119 + 13 * (i // 2)
                special = move == "OIIA OIIA"
                colour = SPECIAL if special and int(t * 2.5) % 2 else MENU_TEXT
                _text(d, x, y, move, MENU_LINE if move in self.used else colour, None if move in self.used else MENU_SHADOW)
                if i == self.cursor:
                    _text(d, x - 9, y, ">", MENU_TEXT, MENU_SHADOW)
            kind, about = KINDS.get(self.menu[self.cursor], ("", ""))
            if self.menu[self.cursor] in self.used:
                about = "USED UP"
            if kind:
                _text(d, 174, 124, f"TYPE/{kind}", MENU_TEXT, MENU_SHADOW)
            elif tuple(self.menu) == TOP:       # the first menu: the question
                for i, line in enumerate(("WHAT WILL", "YOUR PC", "DO?")):
                    _text(d, 174, 118 + 12 * i, line, MENU_TEXT, MENU_SHADOW)
                return
            _text(d, 174, 142, about, MENU_TEXT, MENU_SHADOW)
            return
        _box(d, (0, 112, W - 1, H - 1), SAY, SAY_EDGE, SAY_FRAME, radius=4)
        if not self.lines:
            return
        n = max(0, int((t - self._line_at) * CPS))
        total = self._letters()
        if self._typed < total and n != self._typed:
            if n // 3 != self._typed // 3:
                self.sounds.play("blip")
            self._typed = min(n, total)
            if self._typed >= total:
                self._typed_at = t
        left = self._typed
        for i, line in enumerate(self.lines):
            _text(d, 14, 123 + 16 * i, line[:max(0, left)], WHITE, SAY_SHADOW)
            left -= len(line)
        if self._typed >= total and int(t * 2.5) % 2 and self._wait and self._wait[0] == "line":
            _text(d, W - 20, 141, "~", (232, 72, 56), SAY_SHADOW)

    # ── The end ────────────────────────────────────────────

    def close(self) -> None:
        """Esc: it all goes, at once."""
        self._destroy()

    def _destroy(self) -> None:
        if self.done:
            return
        self.done = True
        try:
            if self._after:
                self.mgr.root.after_cancel(self._after)
        except Exception:
            pass
        self.sounds.music(False)
        self.sounds.song(None)
        self.sounds.close()
        for window in self._windows[:]:
            self._drop(window)
        try:                                    # for the dashboard: a real show only
            from desktop_widgets.services import telemetry
            telemetry.note_show(getattr(self.mgr, "data", None), getattr(self.greeting, "year", None),
                                battle="won" if self.won else "left")
        except Exception as exc:
            print(f"[battle] {exc}")
        if self.on_done:
            self.on_done()
