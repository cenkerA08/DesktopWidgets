"""snapping.py — Where a dragged widget clicks into place, and the lines that show why.

Everything is in screen pixels; k is how much larger a pixel of the design is.
"""
from __future__ import annotations

from desktop_widgets.services.arrange import GAP, MARGIN

GRAB = 12           # this close to a good spot, a widget goes there
HOLD = 20           # and this far it has to be pulled to let go again
FAR = 5             # lining up with something far away grabs less, up to this much
MARK = 40           # how far the marks of the middle stick out


def _spots(size, across, boxes, low, high, k):
    """Good starts along one axis: [(start, how much harder it grabs)].
    boxes: (start, size, other axis start, other axis size)."""
    gap, edge = round(GAP * k), round(MARGIN * k)
    a, b = across
    found = [(low + edge, 0), (high - edge - size, 0), (low + (high - low - size) // 2, 3 * k)]
    for start, length, o, o_size in boxes:
        away = max(0, o - b, a - (o + o_size))
        if away == 0:                               # next to each other: one gap apart
            found += [(start - gap - size, 0), (start + length + gap, 0)]
        far = min(FAR, away / (60 * k)) * k
        found += [(start, far), (start + length - size, far)]
    return found


def _pick(at, spots, k, held):
    best, start = None, None
    for spot, penalty in spots:
        away = abs(at - spot)
        cost = away - 8 * k if spot == held else away + penalty
        if (away <= HOLD * k if spot == held else cost <= GRAB * k) and (best is None or cost < best):
            best, start = cost, spot
    return start


def snap(x, y, w, h, others, area, k=1.0, held=(None, None)):
    """(x or None, y or None): the spot it clicks to on each axis. held is what
    it said the last time; that is kept until the widget is really pulled away."""
    left, top, right, bottom = area
    along = [(ox, ow, oy, oh) for ox, oy, ow, oh in others]
    sx = _pick(x, _spots(w, (y, y + h), along, left, right, k), k, held[0])
    at = x if sx is None else sx
    flipped = [(oy, oh, ox, ow) for ox, oy, ow, oh in others]
    sy = _pick(y, _spots(h, (at, at + w), flipped, top, bottom, k), k, held[1])
    return sx, sy


def _line(start, size, a, b, boxes, low, high, k):
    """(place, from, to) of the line along the edge most others share, or None.
    None as well at the edge of the screen: that speaks for itself."""
    edge, best = round(MARGIN * k), None
    if abs(2 * start + size - low - high) <= 1:
        return (low + high) // 2, None, None
    for mine, offset, skip in ((start, 0, low + edge), (start + size, 1, high - edge)):
        if abs(mine - skip) <= 1:
            continue
        same = [(o, o + o_size) for s, length, o, o_size in boxes if abs(s + offset * length - mine) <= 1]
        if same and (best is None or len(same) > best[0]):
            best = len(same), (mine, min(a, *(s[0] for s in same)), max(b, *(s[1] for s in same)))
    return best and best[1]


def lines(x, y, w, h, others, area, k=1.0, snapped=(True, True)) -> dict:
    """{"v": (x, from, to, hole), "h": (y, from, to, hole)}: at most one line each
    way, only as long as the widgets it joins. In the middle of the screen it is
    two short marks sticking out of the widget; hole is how long the part between
    them is (otherwise 0)."""
    left, top, right, bottom = area
    found, out = {}, round(MARK * k)
    if snapped[0]:
        line = _line(x, w, y, y + h, [(ox, ow, oy, oh) for ox, oy, ow, oh in others], left, right, k)
        found["v"] = line and ((line[0], y - out, y + h + out, h) if line[1] is None else (*line, 0))
    if snapped[1]:
        line = _line(y, h, x, x + w, [(oy, oh, ox, ow) for ox, oy, ow, oh in others], top, bottom, k)
        found["h"] = line and ((line[0], x - out, x + w + out, w) if line[1] is None else (*line, 0))
    return {way: line for way, line in found.items() if line}
