"""steam_time.py — When you played what, from Steam's own log on this PC.

Steam writes down when a game starts and stops (logs/gameprocess_log.txt), for
months back, so nothing has to be counted here. Nothing leaves this PC.
"""
from __future__ import annotations

import datetime
import os
import re
import time

from desktop_widgets.services import steam

# Always on in the background, so not time spent playing: Wallpaper Engine,
# Lossless Scaling, SteamVR, OBS, DisplayFusion, Borderless Gaming, XSOverlay,
# OVR Advanced Settings, OVR Toolkit, VTube Studio, Steamworks redistributables.
NOT_PLAYING = {"431960", "993090", "250820", "1905180", "227260", "388080", "1173510", "1009850", "1068820",
               "1325860", "228980"}
_LINE = re.compile(rb"^\[(\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d)\] "
                   rb"(?:AppID (\d+) (?:adding|no longer tracking) PID|Remove (\d+) from running list|(Client version))", re.M)
_read: dict = {}                # file -> (its size and time, what is in it)


def _events(path: str) -> list[tuple]:
    """[(time, appid or "", stopped)] in a log; "" is Steam itself starting."""
    try:
        info = os.stat(path)
        stamp = info.st_size, info.st_mtime_ns
        if _read.get(path, (None,))[0] == stamp:
            return _read[path][1]
        with open(path, "rb") as f:
            text = f.read()
    except OSError:
        return []
    events, last, value = [], None, 0.0
    for found in _LINE.finditer(text):
        parts = found.groups()
        if parts[:6] != last:                       # the same second needs no new sum
            last = parts[:6]
            try:
                value = datetime.datetime(*map(int, last)).timestamp()
            except (ValueError, OSError):
                continue
        events.append((value, (parts[6] or parts[7] or b"").decode(), parts[7] is not None))
    _read[path] = stamp, events
    return events


def _files(root: str) -> list[str]:
    return [os.path.join(root, "logs", name) for name in ("gameprocess_log.previous.txt", "gameprocess_log.txt")]


def stamp(root: str | None = None) -> tuple:
    """Changes when a game starts or stops (cheap to check)."""
    out = []
    for path in _files(root or steam.steam_path() or ""):
        try:
            info = os.stat(path)
            out.append((info.st_size, info.st_mtime_ns))
        except OSError:
            out.append(None)
    return tuple(out)


def running_app() -> str:
    """The Steam number of the game that is open now, or ""."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            app = winreg.QueryValueEx(key, "RunningAppID")[0]
        return str(app) if app else ""
    except OSError:
        return ""


def sessions(root: str | None = None, running: str | None = None, now: float | None = None) -> list[tuple]:
    """[(appid, start, end)], oldest first. A game that is open now ends now."""
    root = root or steam.steam_path()
    if not root:
        return []
    running = running_app() if running is None else running
    done, open_ = [], {}                            # appid -> [start, last sign of life]

    def close(app, end=None):
        start, seen = open_.pop(app)
        if app not in NOT_PLAYING:
            done.append((app, start, max(start, seen if end is None else end)))

    for path in _files(root):
        for at, app, stopped in _events(path):
            if not app:                             # Steam started again: what was open did not end neatly
                for left in list(open_):
                    close(left)
            elif stopped:
                if app in open_:
                    close(app, at)
            elif app in open_:
                open_[app][1] = at
            else:
                open_[app] = [at, at]
    for app in list(open_):
        close(app, (now or time.time()) if app == running else None)
    return sorted(done, key=lambda s: s[1])


def week(played: list[tuple], back: int = 0, today: datetime.date | None = None) -> list[dict]:
    """Seven days, the last one today (or `back` times seven days earlier):
    [{date, seconds, apps: {appid: seconds}}]. A night of playing counts for both days."""
    last = (today or datetime.date.today()) - datetime.timedelta(days=7 * back)
    days = []
    for i in range(6, -1, -1):
        date = last - datetime.timedelta(days=i)
        begin = datetime.datetime.combine(date, datetime.time()).timestamp()
        end = datetime.datetime.combine(date + datetime.timedelta(days=1), datetime.time()).timestamp()
        apps: dict = {}
        for app, a, b in played:
            spent = min(b, end) - max(a, begin)
            if spent > 0:
                apps[app] = apps.get(app, 0) + spent
        days.append({"date": date, "seconds": sum(apps.values()), "apps": apps})
    return days


def weeks_back(played: list[tuple], today: datetime.date | None = None) -> int:
    """How many weeks before this one there is something to show."""
    if not played:
        return 0
    first = datetime.date.fromtimestamp(played[0][1])
    return max(0, ((today or datetime.date.today()) - first).days // 7)
