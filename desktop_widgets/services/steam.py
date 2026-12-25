"""Your Steam library, read from Steam's own files on this PC.

No account, key or network: Steam keeps everything locally.
- steamapps/libraryfolders.vdf: the folders games are installed in
- <library>/steamapps/appmanifest_<id>.acf: one per installed game (name)
- userdata/<you>/config/localconfig.vdf: last played time and playtime
- appcache/librarycache/<id>/...: the cover art Steam shows in its library
"""
from __future__ import annotations

import glob
import os
import re
import time
from datetime import date

# Steam installs these next to games; they are not games.
_NOT_GAMES = re.compile(r"redistributable|steamworks|proton|steam linux runtime|steamvr|"
                        r"directx|vcredist|dedicated server|soundtrack|sdk\b", re.I)
_TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|([{}])')


def parse_vdf(text: str) -> dict:
    """Steam's KeyValues text format -> nested dicts (keys as written)."""
    root: dict = {}
    stack = [root]
    key = None
    for quoted, brace in ((m.group(1), m.group(2)) for m in _TOKEN.finditer(text)):
        if brace == "{":
            child: dict = {}
            stack[-1][key if key is not None else ""] = child
            stack.append(child)
            key = None
        elif brace == "}":
            if len(stack) > 1:
                stack.pop()
            key = None
        elif key is None:
            key = quoted
        else:
            stack[-1][key] = quoted
            key = None
    return root


def _read_vdf(path: str) -> dict:
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            return parse_vdf(f.read())
    except OSError:
        return {}


def _lower(d: dict) -> dict:
    return {k.lower(): v for k, v in d.items()} if isinstance(d, dict) else {}


def steam_path() -> str | None:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            path = winreg.QueryValueEx(key, "SteamPath")[0]
        return os.path.normpath(path) if path and os.path.isdir(path) else None
    except OSError:
        return None


def library_folders(steam: str) -> list[str]:
    folders = [steam]
    data = _lower(_read_vdf(os.path.join(steam, "steamapps", "libraryfolders.vdf")))
    for entry in _lower(data.get("libraryfolders", {})).values():
        path = _lower(entry).get("path") if isinstance(entry, dict) else None
        if path:
            path = os.path.normpath(path.replace("\\\\", "\\"))
            if os.path.isdir(path) and path.lower() not in {f.lower() for f in folders}:
                folders.append(path)
    return folders


def _play_stats(steam: str) -> dict:
    """appid -> (last played unix time, minutes played), from the newest Steam user."""
    configs = glob.glob(os.path.join(steam, "userdata", "*", "config", "localconfig.vdf"))
    if not configs:
        return {}
    newest = max(configs, key=lambda p: os.path.getmtime(p))
    data = _read_vdf(newest)
    node = data
    for key in ("userlocalconfigstore", "software", "valve", "steam", "apps"):
        node = _lower(node).get(key, {})
    stats = {}
    for appid, info in (node or {}).items():
        info = _lower(info)
        try:
            stats[appid] = (int(info.get("lastplayed", 0) or 0), int(info.get("playtime", 0) or 0))
        except (TypeError, ValueError):
            continue
    return stats


def games(steam: str | None = None) -> list[dict]:
    """Installed games: [{appid, name, last_played, minutes, update}], newest played first."""
    steam = steam or steam_path()
    if not steam:
        return []
    stats = _play_stats(steam)
    found = {}
    for folder in library_folders(steam):
        for manifest in glob.glob(os.path.join(folder, "steamapps", "appmanifest_*.acf")):
            state = _lower(_lower(_read_vdf(manifest)).get("appstate", {}))
            appid, name = state.get("appid"), state.get("name")
            if not appid or not name or _NOT_GAMES.search(name):
                continue
            last, minutes = stats.get(appid, (0, 0))
            flags = state.get("stateflags", "")             # its second bit: an update is waiting
            found[appid] = {"appid": appid, "name": name, "last_played": last, "minutes": minutes,
                            "update": flags.isdigit() and bool(int(flags) & 2)}
    return sorted(found.values(), key=lambda g: (-g["last_played"], g["name"].casefold()))


def recently_played(all_games: list[dict], count: int = 3) -> list[dict]:
    return [g for g in all_games if g["last_played"]][:count]


def stamp(steam: str | None = None) -> tuple:
    """Changes when games are installed/removed or played (cheap to check)."""
    steam = steam or steam_path()
    if not steam:
        return ()
    paths = [os.path.join(steam, "steamapps")] + glob.glob(
        os.path.join(steam, "userdata", "*", "config", "localconfig.vdf"))
    out = []
    for path in paths:
        try:
            out.append(os.stat(path).st_mtime_ns)
        except OSError:
            out.append(0)
    return tuple(out)


def art(appid: str, steam: str | None = None) -> dict:
    """Paths of the cover art Steam has cached: portrait, header, hero_blur."""
    steam = steam or steam_path()
    found = {}
    if not steam:
        return found
    base = os.path.join(steam, "appcache", "librarycache")
    wanted = {"library_600x900.jpg": "portrait", "library_capsule.jpg": "portrait",
              "library_header.jpg": "header", "header.jpg": "header",
              "library_hero_blur.jpg": "hero_blur", "library_hero.jpg": "hero", "logo.png": "logo"}
    folder = os.path.join(base, appid)
    for root, _dirs, files in os.walk(folder):
        for name in files:
            kind = wanted.get(name.lower())
            if kind and kind not in found:
                found[kind] = os.path.join(root, name)
    for name, kind in wanted.items():           # older Steam: flat files <id>_<name>
        flat = os.path.join(base, f"{appid}_{name}")
        if kind not in found and os.path.isfile(flat):
            found[kind] = flat
    return found


def played_label(game: dict, now: float | None = None) -> str:
    """"Today · 12 h", "3 days ago · 40 min"."""
    now = now or time.time()
    last = game.get("last_played") or 0
    parts = []
    if last:
        days = (date.fromtimestamp(now) - date.fromtimestamp(last)).days     # by the calendar
        if days <= 0:
            parts.append("Today")
        elif days == 1:
            parts.append("Yesterday")
        elif days < 14:
            parts.append(f"{days} days ago")
        elif days < 60:
            parts.append(f"{days // 7} weeks ago")
        else:
            parts.append(time.strftime("%b %Y", time.localtime(last)))
    minutes = game.get("minutes") or 0
    if minutes:
        parts.append(f"{minutes // 60} h" if minutes >= 60 else f"{minutes} min")
    return " · ".join(parts)


def launch_url(appid: str) -> str:
    return f"steam://rungameid/{appid}"
