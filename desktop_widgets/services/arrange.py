"""Auto arrange: tidy layouts for whatever widgets are on a screen.

Every style keeps each widget at its own size and only moves it; nothing
overlaps or leaves the screen, and gaps are even.

Styles
- tidy:      your own arrangement, cleaned up: edges near each other line up,
             widgets near a screen edge sit on it, close gaps become even and
             overlaps are removed
- balanced:  widgets split over the left and right of the screen so both
             sides weigh about the same; the middle stays free
- dashboard: one compact block in the middle, shaped like the screen
- bottom:    centred rows along the bottom, like a dock

Pure planning only: no Tk. Input boxes are {key, x, y, w, h} in screen
pixels; each result is {key: {"x", "y", "rw", "rh"}}. k is the screen's
scale: the distances below are for a normal screen and grow along with it.
"""
from __future__ import annotations

import math
from functools import wraps

GAP = 12          # (theme.MARGIN) space between widgets
MARGIN = 24       # space to the screen edges
SNAP = 48         # edges closer than this are treated as meant to line up
EDGE_SNAP = 140   # widgets this close to a screen edge are moved onto it

STYLES = (
    ("tidy", "Tidy up", "Your layout, lined up and evenly spaced"),
    ("balanced", "Balanced", "Split over both sides, middle free"),
    ("dashboard", "Dashboard", "One neat block in the middle"),
    ("bottom", "Bottom rows", "Centred rows along the bottom"),
)


def _px(value):
    return math.floor(value + 0.5)


def _down(box, k):
    return dict(box, x=box["x"] / k, y=box["y"] / k, w=box["w"] / k, h=box["h"] / k)


def _scaled(plan):
    """Let a function that works in design units be called with screen pixels."""
    @wraps(plan)
    def run(*args, k=1.0, **kw):
        def down(value):
            if isinstance(value, dict):
                return _down(value, k)
            if isinstance(value, list):
                return [_down(b, k) for b in value]
            return tuple(v / k for v in value) if isinstance(value, tuple) else value
        return plan(*map(down, args), k=k, **kw)
    return run


def _result(boxes):
    return {b["key"]: {"x": b["x"], "y": b["y"], "rw": b["w"], "rh": b["h"]} for b in boxes}


def _overlap(a, b, gap=0):
    return (a["x"] < b["x"] + b["w"] + gap and b["x"] < a["x"] + a["w"] + gap and
            a["y"] < b["y"] + b["h"] + gap and b["y"] < a["y"] + a["h"] + gap)


def _clamp(b, area, margin=MARGIN):
    left, top, right, bottom = area
    b["x"] = max(left + margin, min(b["x"], right - margin - b["w"]))
    b["y"] = max(top + margin, min(b["y"], bottom - margin - b["h"]))


def _cluster(values, tolerance):
    """Groups of indexes whose values lie within `tolerance` of their neighbour."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    groups, current = [], []
    for i in order:
        if current and values[i] - values[current[-1]] > tolerance:
            groups.append(current)
            current = []
        current.append(i)
    if current:
        groups.append(current)
    return groups


# ── Tidy up ────────────────────────────────────────────────

def _tidy(boxes, area, close=SNAP):
    left, top, right, bottom = area
    for b in boxes:
        _clamp(b, area)
        b["anchor_r"] = right - (b["x"] + b["w"]) < EDGE_SNAP and b["x"] - left > EDGE_SNAP
        b["anchor_b"] = bottom - (b["y"] + b["h"]) < EDGE_SNAP and b["y"] - top > EDGE_SNAP
    # Line up edges that are almost in line (left edges, right edges, tops, bottoms).
    for edge in ("left", "right", "top", "bottom"):
        if edge == "left":
            free = [b for b in boxes if not b["anchor_r"]]
            values = [b["x"] for b in free]
        elif edge == "right":
            free = [b for b in boxes if b["anchor_r"]]
            values = [b["x"] + b["w"] for b in free]
        elif edge == "top":
            free = [b for b in boxes if not b["anchor_b"]]
            values = [b["y"] for b in free]
        else:
            free = [b for b in boxes if b["anchor_b"]]
            values = [b["y"] + b["h"] for b in free]
        for group in _cluster(values, SNAP):
            if len(group) < 2:
                continue
            target = (min if edge in ("left", "top") else max)(values[i] for i in group)
            for i in group:
                b = free[i]
                if edge == "left": b["x"] = target
                elif edge == "right": b["x"] = target - b["w"]
                elif edge == "top": b["y"] = target
                else: b["y"] = target - b["h"]
    # Then widgets near a screen edge move onto it (a lined-up row moves together).
    for b in boxes:
        if b["x"] - left < EDGE_SNAP:
            b["x"] = left + MARGIN
        elif b["anchor_r"]:
            b["x"] = right - MARGIN - b["w"]
        if b["y"] - top < EDGE_SNAP:
            b["y"] = top + MARGIN
        elif b["anchor_b"]:
            b["y"] = bottom - MARGIN - b["h"]
    # A widget that starts about where another one ends starts right after it.
    for b in boxes:
        if any(b is not a and a["x"] == b["x"] for a in boxes) or b["anchor_r"]:
            continue
        ends = [a["x"] + a["w"] + GAP for a in boxes if a is not b]
        near = min(ends, key=lambda x: abs(x - b["x"]), default=b["x"])
        if abs(near - b["x"]) < SNAP:
            b["x"] = near
    # Even gaps between neighbours that are close (or overlapping).
    for _ in range(3):
        for a in boxes:
            for b in boxes:
                if a is b:
                    continue
                x_overlap = a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"]
                y_overlap = a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]
                if x_overlap and a["y"] <= b["y"]:            # b below a
                    gap = b["y"] - (a["y"] + a["h"])
                    if -a["h"] < gap < close and gap != GAP:
                        if b["anchor_b"] and not a["anchor_b"]:
                            a["y"] = b["y"] - GAP - a["h"]
                        else:
                            b["y"] = a["y"] + a["h"] + GAP
                elif y_overlap and a["x"] <= b["x"]:          # b right of a
                    gap = b["x"] - (a["x"] + a["w"])
                    if -a["w"] < gap < SNAP and gap != GAP:
                        if b["anchor_r"] and not a["anchor_r"]:
                            a["x"] = b["x"] - GAP - a["w"]
                        else:
                            b["x"] = a["x"] + a["w"] + GAP
    for b in boxes:
        _clamp(b, area)
    _settle_overlaps(boxes, area)
    return _result(boxes)


def _nearest_free(b, placed, area, margin=MARGIN):
    """The closest spot for b next to the widgets already placed, or None."""
    spots = []
    for p in placed:
        spots += [(p["x"] + p["w"] + GAP, p["y"]), (p["x"] - GAP - b["w"], p["y"]),
                  (p["x"], p["y"] + p["h"] + GAP), (p["x"], p["y"] - GAP - b["h"]),
                  (b["x"], p["y"] + p["h"] + GAP), (b["x"], p["y"] - GAP - b["h"]),
                  (p["x"] + p["w"] + GAP, b["y"]), (p["x"] - GAP - b["w"], b["y"]),
                  (p["x"] + p["w"] - b["w"], p["y"] + p["h"] + GAP), (p["x"] + p["w"] - b["w"], p["y"] - GAP - b["h"])]
    best = None
    for x, y in spots:
        cand = dict(b, x=x, y=y)
        _clamp(cand, area, margin)
        if any(_overlap(cand, p, GAP - 1) for p in placed):
            continue
        dist = abs(cand["x"] - b["x"]) + abs(cand["y"] - b["y"])
        if best is None or dist < best[0]:
            best = (dist, cand["x"], cand["y"])
    return best and best[1:]


def _settle_overlaps(boxes, area):
    """Last resort: move anything still overlapping to the nearest free spot,
    trying only spots right next to widgets already placed."""
    placed = []
    for b in sorted(boxes, key=lambda b: (b["y"], b["x"])):
        if any(_overlap(b, p, GAP - 1) for p in placed):
            b["x"], b["y"] = _nearest_free(b, placed, area) or (b["x"], b["y"])
        placed.append(b)


@_scaled
def make_room(fixed: dict, boxes: list[dict], area: tuple, still: list = [], k: float = 1.0) -> dict:
    """`fixed` was put down or grew: the widgets it now covers move to the
    nearest free spot, clear of what stands `still`. Returns only those: {key: (x, y)}."""
    covered = [dict(b) for b in boxes if _overlap(fixed, b, GAP - 1)]
    placed = [fixed, *still] + [b for b in boxes if not _overlap(fixed, b, GAP - 1)]
    moved = {}
    for b in sorted(covered, key=lambda b: -b["w"] * b["h"]):       # the largest is hardest to fit
        spot = _nearest_free(b, placed, area, GAP)
        if spot:
            b["x"], b["y"] = spot
            moved[b["key"]] = (_px(b["x"] * k), _px(b["y"] * k))
        placed.append(b)
    return moved


@_scaled
def nearest_free(box: dict, boxes: list[dict], area: tuple, k: float = 1.0) -> tuple[int, int]:
    """Where `box` can go without covering a widget: its own spot, or the closest free one."""
    box = dict(box)
    _clamp(box, area, GAP)
    if not any(_overlap(box, p, GAP - 1) for p in boxes):
        return _px(box["x"] * k), _px(box["y"] * k)
    x, y = _nearest_free(box, boxes, area, GAP) or (box["x"], box["y"])
    return _px(x * k), _px(y * k)


def free_spot(w: int, h: int, boxes: list[dict], area: tuple, k: float = 1.0) -> tuple[int, int]:
    """A first place for a new widget: the first free spot going down the
    columns from the left, or the middle of a full screen."""
    w, h, boxes = w / k, h / k, [_down(b, k) for b in boxes]
    left, top, right, bottom = (v / k for v in area)
    xs = {left + MARGIN} | {b["x"] + b["w"] + GAP for b in boxes} | {b["x"] for b in boxes}
    ys = {top + MARGIN} | {b["y"] + b["h"] + GAP for b in boxes}
    for x in sorted(xs):
        for y in sorted(ys):
            if x < left + GAP or y < top + GAP or x + w > right - GAP or y + h > bottom - GAP:
                continue
            spot = {"x": x, "y": y, "w": w, "h": h}
            if not any(_overlap(spot, b, GAP - 1) for b in boxes):
                return _px(x * k), _px(y * k)
    return _px((left + right - w) / 2 * k), _px((top + bottom - h) / 2 * k)


# ── Column helpers (balanced) ──────────────────────────────

def _pack_columns(boxes, usable_h, max_columns):
    """Fewest columns (tallest first into the shortest) that fit the height."""
    for k in range(1, max(1, max_columns) + 1):
        cols, totals = [[] for _ in range(k)], [0] * k
        for b in sorted(boxes, key=lambda b: -b["h"]):
            i = totals.index(min(totals))
            totals[i] += (GAP if cols[i] else 0) + b["h"]
            cols[i].append(b)
        if max(totals) <= usable_h or k == max_columns:
            return [c for c in cols if c]
    return [boxes]


def _balanced(boxes, area):
    left, top, right, bottom = area
    usable_h = bottom - top - 2 * MARGIN
    sides = {"left": [], "right": []}
    weight = {"left": 0, "right": 0}
    # Biggest first onto the lighter side; start on the side it already leans to.
    mid = (left + right) / 2
    for b in sorted(boxes, key=lambda b: -(b["w"] * b["h"])):
        lean = "left" if b["x"] + b["w"] / 2 < mid else "right"
        side = lean if weight[lean] <= weight["left" if lean == "right" else "right"] else \
            ("left" if lean == "right" else "right")
        sides[side].append(b)
        weight[side] += b["w"] * b["h"]
    for side, items in sides.items():
        if not items:
            continue
        max_cols = max(1, int((right - left) / 2 // (max(b["w"] for b in items) + GAP)))
        columns = _pack_columns(items, usable_h, max_cols)
        x = left + MARGIN if side == "left" else right - MARGIN
        for column in columns:
            width = max(b["w"] for b in column)
            y = top + MARGIN
            for b in sorted(column, key=lambda b: -b["h"]):
                b["x"] = x if side == "left" else x - b["w"]
                b["y"] = y
                y += b["h"] + GAP
            x = x + width + GAP if side == "left" else x - width - GAP
    for b in boxes:
        _clamp(b, area)
    _settle_overlaps(boxes, area)
    return _result(boxes)


# ── Row helpers (dashboard, bottom) ────────────────────────

def _rows_for(boxes, max_w):
    rows, row, width = [], [], 0
    for b in boxes:
        if row and width + GAP + b["w"] > max_w:
            rows.append(row)
            row, width = [], 0
        width += (GAP if row else 0) + b["w"]
        row.append(b)
    if row:
        rows.append(row)
    return rows


def _row_width(row):
    return sum(b["w"] for b in row) + GAP * (len(row) - 1)


def _rows_height(rows):
    return sum(max(b["h"] for b in r) for r in rows) + GAP * (len(rows) - 1)


def _dashboard(boxes, area):
    left, top, right, bottom = area
    usable_w, usable_h = right - left - 2 * MARGIN, bottom - top - 2 * MARGIN
    ordered = sorted(boxes, key=lambda b: (b["y"] // 200, b["x"]))     # roughly reading order
    screen_ratio = usable_w / max(1, usable_h)
    best = None
    widest = max(b["w"] for b in boxes)
    for target in range(int(widest), int(usable_w) + 1, 40):
        rows = _rows_for(ordered, target)
        w = max(_row_width(r) for r in rows)
        h = _rows_height(rows)
        if h > usable_h:
            continue
        score = abs((w / max(1, h)) - screen_ratio)
        if best is None or score < best[0] - 0.01:
            best = (score, rows, w, h)
    if best is None:
        rows = _rows_for(ordered, usable_w)
        best = (0, rows, max(_row_width(r) for r in rows), _rows_height(rows))
    _, rows, w, h = best
    y = top + MARGIN + max(0, (usable_h - h) // 2)
    for row in rows:
        x = left + MARGIN + (usable_w - _row_width(row)) // 2
        for b in row:
            b["x"], b["y"] = x, y
            x += b["w"] + GAP
        y += max(b["h"] for b in row) + GAP
    for b in boxes:
        _clamp(b, area)
    return _result(boxes)


def _bottom(boxes, area):
    left, top, right, bottom = area
    usable_w = right - left - 2 * MARGIN
    rows = _rows_for(sorted(boxes, key=lambda b: b["x"]), usable_w)
    y_bottom = bottom - MARGIN
    for row in reversed(rows):
        x = left + MARGIN + (usable_w - _row_width(row)) // 2
        for b in row:
            b["x"], b["y"] = x, y_bottom - b["h"]
            x += b["w"] + GAP
        y_bottom -= max(b["h"] for b in row) + GAP
    for b in boxes:
        _clamp(b, area)
    _settle_overlaps(boxes, area)
    return _result(boxes)


def grow(boxes: list[dict], area: tuple, ratio: float) -> list[dict]:
    """The same arrangement for widgets that became `ratio` times as large:
    distances to the nearest side of the screen (or its middle) grow along."""
    out = []
    for b in boxes:
        b = dict(b)
        for at, size, low, high in (("x", "w", area[0], area[2]), ("y", "h", area[1], area[3])):
            middle, center = (low + high) / 2, b[at] + b[size] / 2
            new = b[size] * ratio
            if abs(center - middle) < (high - low) * 0.06:
                b[at] = middle + (center - middle) * ratio - new / 2
            elif center < middle:
                b[at] = low + (b[at] - low) * ratio
            else:
                b[at] = high - (high - b[at] - b[size]) * ratio - new
            b[size] = new
        out.append(b)
    return out


def crowded(plan: dict) -> bool:
    """Whether widgets in a plan still lie on each other: there is no room."""
    boxes = [{"x": s["x"], "y": s["y"], "w": s["rw"], "h": s["rh"]} for s in plan.values()]
    return any(_overlap(a, b, -2) for i, a in enumerate(boxes) for b in boxes[i + 1:])


def _level(boxes: list[dict], spots: dict) -> None:
    """Widgets next to each other whose tops are almost level: make them level."""
    for b in boxes:
        for other in boxes:
            off = other["y"] - b["y"]
            beside = min(abs(other["x"] - b["x"] - b["w"]), abs(b["x"] - other["x"] - other["w"])) <= 2 * GAP
            if beside and 0 < abs(off) <= 6:
                moved = dict(b, y=other["y"])
                if not any(o is not b and _overlap(moved, o, GAP - 2) for o in boxes):
                    b["y"] = other["y"]
                    spots[b["key"]] = dict(spots[b["key"]], y=b["y"])
                    break


def plan_style(style: str, area: tuple, boxes: list[dict], k: float = 1.0) -> dict:
    """Positions for one monitor. boxes: [{key, x, y, w, h}] (widget sizes are kept).
    "refit" is "tidy" for widgets that became smaller: it also closes larger gaps."""
    if not boxes:
        return {}
    sizes = {b["key"]: (b["w"], b["h"]) for b in boxes}
    boxes, area = [_down(b, k) for b in boxes], tuple(v / k for v in area)
    if style in ("balanced", "dashboard", "bottom"):
        spots = {"balanced": _balanced, "dashboard": _dashboard, "bottom": _bottom}[style](boxes, area)
    else:
        spots = _tidy(boxes, area, close=200 if style == "refit" else SNAP)
        _level([dict(b, **spots[b["key"]]) for b in boxes], spots)
    return {key: {"x": _px(s["x"] * k), "y": _px(s["y"] * k), "rw": sizes[key][0], "rh": sizes[key][1]}
            for key, s in spots.items()}
