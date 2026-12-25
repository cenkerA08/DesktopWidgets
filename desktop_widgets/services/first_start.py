"""first_start.py — A ready-made desktop, for someone new or as a fresh look for
the widgets someone has: which widgets, with which of their own programs and
games, and where. Only plans; the welcome screen shows it and the manager makes it."""
from __future__ import annotations

import os

from desktop_widgets.services import catalog
from desktop_widgets.services.arrange import GAP, MARGIN, nearest_free
from desktop_widgets.services.catalog import plain

DOCK_APPS, GAMES = 8, 10
HALF = 174                              # a narrow widget; two make a column
LEFT = ("notes", "system", "media")

_BROWSERS = ("Google Chrome", "Firefox", "Mozilla Firefox", "Brave", "Opera GX", "Opera", "Vivaldi", "Zen", "Arc",
             "Microsoft Edge")
_POPULAR = ("File Explorer", "Spotify", "Discord", "WhatsApp", "Steam", "Telegram", "Telegram Desktop", "Signal",
            "Slack", "Microsoft Teams", "Zoom", "Zoom Workplace", "Outlook", "Outlook (classic)", "Thunderbird", "Word",
            "Excel", "PowerPoint", "OneNote", "Notion", "Obsidian", "Visual Studio Code", "Visual Studio 2022",
            "GitHub Desktop", "Claude", "ChatGPT", "Photos", "OBS Studio", "CapCut", "Blender", "GIMP",
            "VLC media player", "iTunes", "Apple Music")


def dock_apps(entries: list[dict]) -> list[dict]:
    """A browser, and the well-known programs on this PC; what is open now first."""
    by_name = {plain(e["name"]): e for e in reversed(entries) if e["kind"] != "game"}
    def known(names):
        found = [by_name[plain(n)] for n in names if plain(n) in by_name]
        return sorted(found, key=lambda e: not e.get("open"))
    picked = known(_BROWSERS)[:1] + known(_POPULAR)
    if len(picked) < 5:
        picked += [e for e in entries if e.get("open") and e["kind"] == "program" and e not in picked]
    return picked[:DOCK_APPS]


def games(entries: list[dict]) -> list[dict]:
    """The games played last; games of other launchers don't say when that was."""
    return sorted((e for e in entries if e["kind"] == "game"),
                  key=lambda e: (-(e.get("last_played") or 0), e["name"].casefold()))[:GAMES]


def left_side_free() -> bool:
    """Whether the icons on the desktop leave room at the bottom left."""
    count = 1                                                       # the recycle bin
    for root in (os.path.expanduser("~"), os.environ.get("PUBLIC", "")):
        for folder in ("Desktop", os.path.join("OneDrive", "Desktop")):
            try:
                count += sum(name.lower() != "desktop.ini" for name in os.listdir(os.path.join(root, folder)))
            except OSError:
                pass
    return count <= 4


def has_games(groups: list[dict], found: list[dict]) -> bool:
    """Whether there is a widget with games already."""
    known = {catalog.identity(e) for e in found}
    return any(sum(catalog.identity(a) in known for a in g["apps"]) >= 3 or
               ("game" in g["name"].casefold() and g["apps"]) for g in groups)


def _hit(x, y, w, h, boxes):
    """The first box this spot is on, or too close to."""
    return next((b for b in boxes if x < b[0] + b[2] + GAP and b[0] < x + w + GAP and
                 y < b[1] + b[3] + GAP and b[1] < y + h + GAP), None)


def layout(sizes: dict, width: float, height: float, left_free: bool = True, solid=None) -> dict:
    """{part: (x, y)} on a screen of this size, in design units. sizes: {part:
    (width, height)}, in the order they get a place. Notes, music and this PC go
    at the bottom left when no icons are there, the rest in columns from the
    right. solid: what stands still, (x, y, w, h); the corner bar if not given."""
    spots = {}
    placed = list([(width - MARGIN - 148, height - MARGIN - 44, 148, 44)] if solid is None else solid)

    def put(part, x, y):
        spots[part] = x, y
        placed.append((x, y, *sizes[part]))

    if "dock" in sizes:
        w, h = sizes["dock"]
        put("dock", (width - w) / 2, height - MARGIN - h)
    rest = [p for p in sizes if p != "dock" and p not in LEFT]
    left, y = [p for p in reversed(LEFT) if p in sizes], height - MARGIN
    for part in left:
        w, h = sizes[part]
        y -= h
        while left_free and (box := _hit(MARGIN, y, w, h, placed[:])) and y >= MARGIN:
            y = box[1] - GAP - h
        if left_free and y >= MARGIN:
            put(part, MARGIN, y)
            y -= GAP
        else:
            rest.append(part)
            y += h

    rows, half = [], None                                           # narrow ones go side by side
    for part in rest:
        if sizes[part][0] > HALF:
            rows.append([part])
        elif half is None:
            half = [part]
            rows.append(half)
        else:
            half.append(part)
            half = None
    if half:                                                        # one left over: below the rest
        rows.remove(half)
        rows.append(half)
    columns = [[width - MARGIN, 0]]                                 # right edge, width
    for row in rows:
        w = sum(sizes[p][0] for p in row) + GAP * (len(row) - 1)
        h = max(sizes[p][1] for p in row)
        for column in columns:
            x, y = column[0] - w, MARGIN
            if x < MARGIN:
                break
            while box := _hit(x, y, w, h, placed):
                y = box[1] + box[3] + GAP
            if y + h <= height - MARGIN:
                column[1] = max(column[1], w)
                for part in row:
                    put(part, x, y)
                    x += sizes[part][0] + GAP
                break
            if column is columns[-1]:
                columns.append([column[0] - max(column[1], 360) - GAP, 0])
    for part in rest:                                               # full columns: any hole will do
        if part not in spots:
            w, h = sizes[part]
            boxes = [{"x": b[0], "y": b[1], "w": b[2], "h": b[3]} for b in placed]
            put(part, *nearest_free({"x": MARGIN, "y": MARGIN, "w": w, "h": h}, boxes, (0, 0, width, height)))
    return spots


def crowded(sizes: dict, spots: dict) -> bool:
    """Whether there is more than fits on the screen."""
    return any(_hit(*spots[p], *(v - GAP - 2 for v in sizes[p]), [(*spots[o], *(v - 2 for v in sizes[o]))])
               for p in spots for o in spots if p < o)
