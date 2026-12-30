"""Makes the sound effects of the hacker joke before the New Year show (and the
battle after "no thanks"), from
nothing but sums: desktop_widgets/assets/new_year/*.wav. Run again after a change:

    python tools/make_prank_sounds.py
"""
import math
import random
import struct
import wave
from pathlib import Path

RATE = 22050
OUT = Path(__file__).resolve().parents[1] / "desktop_widgets" / "assets" / "new_year"


def _save(name: str, samples: list[float], loud: float = 0.4) -> None:
    peak = max(abs(v) for v in samples) or 1
    with wave.open(str(OUT / f"{name}.wav"), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(b"".join(struct.pack("<h", round(v / peak * loud * 32767)) for v in samples))


def _envelope(i: int, n: int, attack: float = 0.01, release: float = 0.05) -> float:
    t, a, r = i / RATE, attack, release
    left = (n - i) / RATE
    return min(1.0, t / a if a else 1.0, left / r if r else 1.0)


def typing() -> list[float]:
    """drrr: a buzz that rolls, and keys that click in it."""
    n, rnd, out, phase = int(0.17 * RATE), random.Random(1), [], 0.0
    for i in range(n):
        t = i / RATE
        phase += (120 + 25 * math.sin(t * 40)) / RATE
        saw = 2 * (phase % 1) - 1
        roll = 0.35 + 0.65 * (1 if (t * 34) % 1 < 0.55 else 0)        # the "rrr"
        click = rnd.uniform(-1, 1) * math.exp(-((t * 34) % 1) * 30)
        out.append((0.7 * saw * roll + 0.5 * click) * _envelope(i, n, 0.004, 0.03))
    return out


def popup() -> list[float]:
    """A cartoon error: bwo-omp."""
    out = []
    for f, length in ((620, 0.07), (410, 0.15)):
        n = int(length * RATE)
        for i in range(n):
            t = i / RATE
            square = 1 if math.sin(2 * math.pi * f * t) > 0 else -1
            out.append((0.6 * square + 0.4 * math.sin(2 * math.pi * f * t)) * math.exp(-t * 9) * _envelope(i, n, 0.003, 0.02))
    return out


def slurp() -> list[float]:
    """Sucked up: a whistle that rises and wobbles."""
    n, out, phase = int(0.45 * RATE), [], 0.0
    for i in range(n):
        t = i / RATE
        phase += (180 + 1300 * (t / 0.45) ** 2 + 60 * math.sin(t * 110)) / RATE
        out.append(math.sin(2 * math.pi * phase) * math.sin(math.pi * t / 0.45) ** 0.7)
    return out


def thud() -> list[float]:
    n, rnd, out, phase = int(0.3 * RATE), random.Random(2), [], 0.0
    for i in range(n):
        t = i / RATE
        phase += (90 - 50 * t / 0.3) / RATE
        out.append((math.sin(2 * math.pi * phase) + 0.4 * rnd.uniform(-1, 1) * math.exp(-t * 60)) * math.exp(-t * 11))
    return out


def power_off() -> list[float]:
    """The screen goes off: a fall from high to nothing."""
    n, rnd, out, phase = int(1.0 * RATE), random.Random(3), [], 0.0
    for i in range(n):
        t = i / RATE
        phase += 1400 * math.exp(-t * 4.5) / RATE + 25 / RATE
        square = 1 if (phase % 1) < 0.5 else -1
        out.append((0.6 * square + 0.25 * rnd.uniform(-1, 1)) * math.exp(-t * 2.6) * _envelope(i, n, 0.002, 0.2))
    return out


def tada() -> list[float]:
    """Just kidding: four notes up, then all together."""
    n, out = int(1.1 * RATE), []
    notes = (523.25, 659.25, 783.99, 1046.5)
    for i in range(n):
        t, v = i / RATE, 0.0
        for k, f in enumerate(notes):
            start = k * 0.09
            if t >= start:
                age = t - start
                tri = 2 / math.pi * math.asin(math.sin(2 * math.pi * f * age))
                v += tri * math.exp(-age * (2.2 if k == 3 else 3.5)) * min(1.0, age / 0.005)
        out.append(v * _envelope(i, n, 0.0, 0.25))
    return out


def dread() -> list[float]:
    """Something scary is here: a deep hum that beats, a rumble under it, and a
    hit at the start."""
    n, rnd, out, rumble = int(4.0 * RATE), random.Random(4), [], 0.0
    for i in range(n):
        t = i / RATE
        rumble += 0.02 * (rnd.uniform(-1, 1) - rumble)          # noise, low only
        hum = math.sin(2 * math.pi * 55 * t) + 0.8 * math.sin(2 * math.pi * 58.5 * t) + 0.3 * math.sin(2 * math.pi * 110.4 * t)
        hit = math.sin(2 * math.pi * (48 - 20 * min(t, 1)) * t) * math.exp(-t * 3.5) * 1.6
        swell = min(1.0, t / 0.6) * min(1.0, (4.0 - t) / 1.5)
        out.append((0.45 * hum + 5 * rumble) * swell + hit * min(1.0, t / 0.01))
    return out


# ── The battle after "no thanks": old handheld game sounds ──

def _square(f: float, t: float, duty: float = 0.5) -> float:
    return 1.0 if (f * t) % 1 < duty else -1.0


def blip() -> list[float]:
    """A letter box goes on, or the arrow moves."""
    n = int(0.045 * RATE)
    return [_square(1760, i / RATE, 0.25) * _envelope(i, n, 0.001, 0.015) for i in range(n)]


def select() -> list[float]:
    """Chosen: two notes up."""
    out = []
    for f, length in ((988, 0.05), (1319, 0.09)):
        n = int(length * RATE)
        out += [_square(f, i / RATE, 0.5) * _envelope(i, n, 0.001, 0.02) for i in range(n)]
    return out


def hit() -> list[float]:
    """Something lands: a crunch of noise that falls."""
    n, rnd, out, hold, v = int(0.28 * RATE), random.Random(5), [], 0, 0.0
    for i in range(n):
        t = i / RATE
        step = 1 + int(t * 60)                     # coarser and coarser: lower
        if hold <= 0:
            v, hold = rnd.uniform(-1, 1), step
        hold -= 1
        out.append(v * math.exp(-t * 9) * _envelope(i, n, 0.001, 0.05))
    return out


def hurt() -> list[float]:
    """Hit: a square that drops down."""
    n, out, phase = int(0.35 * RATE), [], 0.0
    for i in range(n):
        t = i / RATE
        phase += (620 * math.exp(-t * 6) + 80) / RATE
        out.append((1 if phase % 1 < 0.5 else -1) * _envelope(i, n, 0.002, 0.08))
    return out


def _notes(tune, pace: float, duty: float = 0.5, decay: float = 3.0) -> list[float]:
    """(note, beats) one after the other; note 0 is a rest, else a MIDI number."""
    out = []
    for note, beats in tune:
        n = int(beats * pace * RATE)
        f = 440 * 2 ** ((note - 69) / 12) if note else 0
        out += [(_square(f, i / RATE, duty) * math.exp(-i / RATE * decay) if f else 0.0) * _envelope(i, n, 0.002, 0.02)
                for i in range(n)]
    return out


def start() -> list[float]:
    """A battle begins: a fast run up and a long note."""
    return _notes([(n, 0.5) for n in (57, 60, 64, 69, 72, 76, 81, 84)] + [(81, 4)], 0.06, 0.5, 1.2)


def powerup() -> list[float]:
    """A new move: a sweep up that sparkles."""
    n, out, phase = int(1.3 * RATE), [], 0.0
    for i in range(n):
        t = i / RATE
        phase += (300 * 2 ** (t * 3.2) * (1 + 0.04 * math.sin(t * 90))) / RATE
        out.append((1 if phase % 1 < 0.35 else -1) * _envelope(i, n, 0.01, 0.3))
    return out


def boom() -> list[float]:
    """The big one: a deep blast and noise that rolls on."""
    n, rnd, out, low, hold, v = int(2.2 * RATE), random.Random(6), [], 0.0, 0, 0.0
    for i in range(n):
        t = i / RATE
        if hold <= 0:
            v, hold = rnd.uniform(-1, 1), 1 + int(t * 14)
        hold -= 1
        low += 0.08 * (rnd.uniform(-1, 1) - low)
        thump = math.sin(2 * math.pi * (70 - 30 * min(1, t)) * t) * math.exp(-t * 3)
        out.append((0.6 * v + 3 * low + 1.2 * thump) * math.exp(-t * 1.6) * min(1.0, t / 0.003))
    return out


def battle() -> list[float]:
    """The battle music: a loop of eight bars, a tune of our own in A minor
    (lead, bass and a noise drum), 168 beats a minute."""
    eighth = 60 / 168 / 2
    lead = [76, 0, 76, 74, 76, 0, 79, 76,  74, 72, 74, 0, 71, 0, 69, 0,
            72, 0, 72, 71, 72, 0, 76, 74,  72, 71, 69, 0, 68, 0, 71, 0,
            76, 0, 76, 74, 76, 0, 79, 81,  83, 81, 79, 0, 76, 0, 74, 0,
            72, 74, 76, 0, 74, 72, 71, 0,  69, 0, 68, 0, 69, 0, 0, 0]
    roots = [45, 45, 43, 43, 41, 41, 40, 40]
    bass = []
    for root in roots:
        bass += [root, root + 12, root, root + 12, root, root + 12, root + 7, root + 12]
    n = int(len(lead) * eighth * RATE)
    rnd, out, hold, v = random.Random(7), [], 0, 0.0
    for i in range(n):
        t = i / RATE
        step = int(t / eighth)
        age = t - step * eighth
        lf = 440 * 2 ** ((lead[step] - 69) / 12) if lead[step] else 0
        bf = 440 * 2 ** ((bass[step] - 69) / 12)
        voice = (_square(lf, t, 0.25) * math.exp(-age * 2.5) if lf else 0.0)
        low = 2 / math.pi * math.asin(math.sin(2 * math.pi * bf * t))
        if hold <= 0:
            v, hold = rnd.uniform(-1, 1), 2
        hold -= 1
        drum = v * math.exp(-age * (40 if step % 2 else 18)) * (1.0 if step % 4 == 0 else 0.6 if step % 2 == 0 else 0.35)
        click = min(1.0, age / 0.002) * min(1.0, (eighth - age) / 0.004)
        out.append((0.45 * voice + 0.5 * low + 0.35 * drum) * click)
    return out


def _save8(name: str, samples: list[float], loud: float) -> None:
    """8 bits a sample, like the old games: half the size."""
    peak = max(abs(v) for v in samples) or 1
    with wave.open(str(OUT / f"{name}.wav"), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(1)
        out.setframerate(RATE)
        out.writeframes(bytes(max(0, min(255, round(128 + v / peak * loud * 127))) for v in samples))


if __name__ == "__main__":
    _save("type", typing(), 0.32)
    _save("pop", popup(), 0.3)
    _save("slurp", slurp(), 0.34)
    _save("thud", thud(), 0.5)
    _save("off", power_off(), 0.4)
    _save("tada", tada(), 0.4)
    _save("dread", dread(), 0.5)
    _save8("blip", blip(), 0.25)
    _save8("select", select(), 0.3)
    _save8("hit", hit(), 0.5)
    _save8("hurt", hurt(), 0.35)
    _save8("start", start(), 0.32)
    _save8("powerup", powerup(), 0.3)
    _save("boom", boom(), 0.6)
    _save8("battle", battle(), 0.28)
    print("made", ", ".join(sorted(p.name for p in OUT.glob("*.wav"))))
