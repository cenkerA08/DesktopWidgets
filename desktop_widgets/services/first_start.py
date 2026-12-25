"""first_start.py — A ready-made desktop for someone new: which widgets, with
which of their own programs and games, and where. Only plans; the welcome
screen shows it and the manager makes it."""
from __future__ import annotations

import os

from desktop_widgets.services.arrange import GAP, MARGIN
from desktop_widgets.services.catalog import plain

DOCK_APPS, GAMES = 8, 10
BAR = 44 + GAP                          # the small bar in the bottom right corner
WIDTH = 360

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


def layout(sizes: dict, width: float, height: float, left_free: bool = True) -> dict:
    """{part: (x, y)} on a screen of this size, in design units. sizes: {part:
    (width, height)}. Games and the time go on the right, the rest at the
    bottom left, or next to the right column when icons are there."""
    spots, x, y = {}, width - MARGIN - WIDTH, MARGIN
    right = [p for p in ("today", "games", "steam") if p in sizes]
    left = [p for p in ("notes", "system", "media") if p in sizes]
    if left_free:
        bottom = height - MARGIN
        for part in reversed(left):
            if bottom - sizes[part][1] < MARGIN:
                right.append(part)                                  # no room left there
                continue
            bottom -= sizes[part][1]
            spots[part] = MARGIN, bottom
            bottom -= GAP
    else:
        right += reversed(left)
    foot = MARGIN + BAR
    for part in right:
        if y > MARGIN and y + sizes[part][1] > height - foot:       # the next column
            x, y, foot = x - WIDTH - GAP, MARGIN, MARGIN + 74 + GAP
        spots[part] = x, y
        y += sizes[part][1] + GAP
    if "dock" in sizes:
        spots["dock"] = (width - sizes["dock"][0]) / 2, height - MARGIN - sizes["dock"][1]
    return spots
