"""Makes the sound effects of the hacker joke before the New Year show, from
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


if __name__ == "__main__":
    _save("type", typing(), 0.32)
    _save("pop", popup(), 0.3)
    _save("slurp", slurp(), 0.34)
    _save("thud", thud(), 0.5)
    _save("off", power_off(), 0.4)
    _save("tada", tada(), 0.4)
    _save("dread", dread(), 0.5)
    print("made", ", ".join(sorted(p.name for p in OUT.glob("*.wav"))))
