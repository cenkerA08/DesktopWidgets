"""Makes the tune of the New Year greeting (assets/new_year/tune.wav).

An original one, made from nothing but sums, so nobody else has rights to it.
The greeting follows it: 128 beats a minute, the thumb comes up on the drop at
beat 8 and the cats leave at beat 28 (see BEAT in ui/celebration.py).

    python tools/make_new_year_tune.py
"""
import array
import math
import random
import wave
from pathlib import Path

RATE, BEAT = 32000, 60 / 128
LENGTH = 15.6
LOUD = 0.42                     # of what is possible: it comes unasked
OUT = Path(__file__).resolve().parents[1] / "desktop_widgets" / "assets" / "new_year" / "tune.wav"

CHORDS = ((57, 60, 64), (53, 57, 60), (60, 64, 67), (55, 59, 62))       # Am F C G, a bar each
# The melody of two bars, in halves of a beat: (when, steps of the scale, how long)
HOOK = ((0, 4, 1), (1.5, 4, .5), (2, 7, 1), (3, 6, .5), (3.5, 4, .5), (4, 5, 1), (5.5, 2, .5), (6, 4, 1), (7, 2, .5), (7.5, 1, .5),
        (8, 2, 1), (9.5, 2, .5), (10, 4, 1), (11, 7, .5), (11.5, 6, .5), (12, 8, 1.5), (13.5, 6, .5), (14, 4, 1), (15, 2, 1))
SCALE = (0, 3, 5, 7, 10)        # five notes that always sound well together

mix = array.array("d", bytes(8 * round(RATE * LENGTH)))
rnd = random.Random(2027)


def pitch(note):
    return 440 * 2 ** ((note - 69) / 12)


def put(at, long, make):
    """Add make(seconds) from beat `at` on."""
    first = round(at * BEAT * RATE)
    for i in range(min(round(long * RATE), len(mix) - first)):
        mix[first + i] += make(i / RATE)


def tone(at, beats, note, loud, colour, fade=8.0, wobble=0.0):
    """A soft-edged saw: a few overtones, the high ones die first."""
    f, long = pitch(note), beats * BEAT
    parts = [(2 * math.pi * f * n, 1 / n, fade * (0.4 + 0.25 * n)) for n in range(1, colour + 1) if f * n < RATE * 0.4]

    def make(t):
        edge = min(1.0, t / 0.004, max(0.0, (long + 0.05 - t) / 0.05))
        bend = t + wobble * math.sin(t * 34) / 34
        return loud * edge * sum(a * math.exp(-d * t) * math.sin(w * bend) for w, a, d in parts)
    put(at, long + 0.05, make)


def kick(at, loud=0.75):
    put(at, 0.28, lambda t: loud * math.exp(-11 * t) * math.sin(2 * math.pi * (48 * t + 5.2 * (1 - math.exp(-32 * t)))))


def noise(at, long, loud, fade, high=True):
    before = [0.0]

    def make(t):
        now = rnd.uniform(-1, 1)
        out, before[0] = (now - before[0]) / 2 if high else (now + before[0]) / 2, now
        return loud * math.exp(-fade * t) * out
    put(at, long, make)


def rise(at, beats, loud):
    """Noise that swells towards the drop."""
    long = beats * BEAT
    put(at, long, lambda t: loud * (t / long) ** 2.5 * rnd.uniform(-1, 1))


def main():
    for beat in range(33):
        bar, drop, end = beat // 4, 8 <= beat < 28, beat >= 28
        chord = CHORDS[(bar + 2) % 4]
        if drop or beat in (4, 5, 6):
            kick(beat)
        if beat == 7:                                       # a roll into the drop
            for i in range(4):
                noise(beat + i / 4, 0.12, 0.10 + 0.06 * i, 26, high=False)
        if drop:
            noise(beat + 0.5, 0.09, 0.22, 42)
            for quarter in (0.25, 0.75):
                noise(beat + quarter, 0.04, 0.09, 80)
            if beat % 2:
                noise(beat, 0.18, 0.30, 20, high=False)
            for half in (0.25, 0.5, 0.75):                  # bass in between the kicks
                tone(beat + half, 0.2, chord[0] - 24, 0.34, 5, 5)
            for note in chord:
                tone(beat + 0.5, 0.4, note + 12, 0.075, 6, 5)
        if not end:                                         # little bells, running up and down
            for i in range(4):
                note = (chord + (chord[0] + 12,))[(i, 3 - i)[beat % 2]]
                tone(beat + i / 4, 0.24, note + 12, 0.09, 3, 12)
    rise(4, 4, 0.16)
    for start in (8, 16):
        for at, step, long in HOOK:
            tone(start + at / 2, long / 2, 69 + step // 5 * 12 + SCALE[step % 5], 0.20, 7, 4, 0.006)
    for at, step, long in HOOK[:9]:                         # the last bar before the end, higher
        tone(24 + at / 2, long / 2, 81 + step // 5 * 12 + SCALE[step % 5], 0.15, 5, 4, 0.006)
    kick(28)
    noise(28, 1.6, 0.20, 2.6)
    for note in (45, 57, 60, 64, 69, 76):                   # one long last chord
        tone(28, 4.6, note, 0.13, 5, 1.1)
    loudest = max(abs(v) for v in mix)
    fade = round(0.5 * RATE)
    out = array.array("h", (round(32767 * LOUD * math.tanh(1.6 * v / loudest) / math.tanh(1.6) *
                                  min(1.0, (len(mix) - i) / fade)) for i, v in enumerate(mix)))
    with wave.open(str(OUT), "wb") as file:
        file.setparams((1, 2, RATE, 0, "NONE", ""))
        file.writeframes(out.tobytes())
    print(OUT, OUT.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
