"""steam_awards.py — Your achievements, from Steam's own files on this PC.

Steam keeps them per game and writes them again when you stop playing. Only the
small pictures are not on the PC: each is fetched once from Steam's own picture
server, without saying anything about you, and kept next to the settings.
Everything here runs without Tk objects; widgets look again when `version` changes.
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import threading
import urllib.parse
import urllib.request

from desktop_widgets import config
from desktop_widgets.services import steam

LEAST = 5                       # games with fewer achievements say nothing
version = 0                     # goes up with every picture that arrived
_read: dict = {}                # file -> (its time, what is in it)
_lock = threading.Lock()
_asked: set[str] = set()
_queue: list[str] = []
_busy = False


def _folder(root: str | None = None) -> str | None:
    """The files of the account that was used last."""
    root = root or steam.steam_path()
    configs = glob.glob(os.path.join(root, "userdata", "*", "config", "localconfig.vdf")) if root else []
    return os.path.join(os.path.dirname(max(configs, key=os.path.getmtime)), "librarycache") if configs else None


def _award(raw: dict) -> dict:
    return {"name": str(raw.get("strName") or ""), "text": str(raw.get("strDescription") or ""),
            "image": str(raw.get("strImage") or ""), "rate": float(raw.get("flAchieved") or 0),
            "now": float(raw.get("flCurrentProgress") or 0), "goal": float(raw.get("flMaxProgress") or 0),
            "at": int(raw.get("rtUnlocked") or 0)}


def of(appid: str, folder: str | None = None) -> dict | None:
    """{done, total, todo: [the easiest first], got: [the rarest first]} of a game."""
    folder = folder or _folder()
    path = os.path.join(folder or "", f"{appid}.json")
    try:
        stamp = os.stat(path).st_mtime_ns
        if _read.get(path, (None,))[0] == stamp:
            return _read[path][1]
        with open(path, encoding="utf-8") as f:
            data = next((part[1].get("data") or {} for part in json.load(f) if part[0] == "achievements"), {})
        total = int(data.get("nTotal") or 0)
        found = None if not total else {
            "done": min(total, int(data.get("nAchieved") or 0)), "total": total,
            "todo": sorted(map(_award, data.get("vecUnachieved") or []), key=lambda a: -a["rate"]),
            "got": sorted(map(_award, data.get("vecHighlight") or []), key=lambda a: a["rate"])}
    except (OSError, ValueError, TypeError, AttributeError, IndexError, KeyError):
        return None
    _read[path] = stamp, found
    return found


def recent(games: list[dict], count: int = 4, root: str | None = None) -> list[dict]:
    """The games played last that have achievements: [{**game, awards}]."""
    folder, out = _folder(root), []
    for game in games:
        if folder and game.get("last_played"):
            awards = of(game["appid"], folder)
            if awards and awards["total"] >= LEAST:
                out.append(dict(game, awards=awards))
                if len(out) == count:
                    break
    return out


def stamp(games: list[dict], root: str | None = None) -> tuple:
    """Changes when one of these games was played."""
    folder, out = _folder(root), []
    for game in games:
        try:
            out.append(os.stat(os.path.join(folder or "", f"{game['appid']}.json")).st_mtime_ns)
        except OSError:
            out.append(0)
    return tuple(out)


# ── The small pictures ─────────────────────────────────────

def _ours(url: str) -> bool:
    """Only pictures from Steam's own server are fetched."""
    parts = urllib.parse.urlsplit(url)
    return parts.scheme == "https" and (parts.hostname or "").endswith(".steamstatic.com")


def _file(url: str) -> str:
    return os.path.join(config.DATA_DIR, "steam_pictures", hashlib.sha1(url.encode()).hexdigest() + ".img")


def picture(url: str) -> str | None:
    """The file with this picture; None while it is on its way."""
    global _busy
    if not _ours(url):
        return None
    path = _file(url)
    if os.path.isfile(path):
        return path
    with _lock:
        if url not in _asked:
            _asked.add(url)
            _queue.append(url)
            if not _busy:
                _busy = True
                threading.Thread(target=_fetch, name="steam-pictures", daemon=True).start()
    return None


def _fetch() -> None:
    global _busy, version
    while True:
        with _lock:
            if not _queue:
                _busy = False
                return
            url = _queue.pop(0)
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "DesktopWidget"})
            with urllib.request.urlopen(request, timeout=10) as response:
                data = response.read(2_000_000)
            path = _file(url)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".part", "wb") as f:
                f.write(data)
            os.replace(path + ".part", path)
            version += 1
        except (OSError, ValueError) as exc:            # no connection: tried again at the next start
            print(f"[steam] picture: {exc}")
