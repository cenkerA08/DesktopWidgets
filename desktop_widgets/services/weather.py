"""weather.py — The weather of one city, from Open-Meteo (free, no account).

Nothing is asked until someone types a city. What is sent is that text, and
after that the city's coordinates. Everything here runs without Tk objects:
widgets ask for `now()` while drawing and look again when `version` changes.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request

SEARCH = "https://geocoding-api.open-meteo.com/v1/search?"
FORECAST = "https://api.open-meteo.com/v1/forecast?"
FRESH, RETRY, OLD = 30 * 60, 2 * 60, 4 * 3600       # seconds: ask again, after a failure, too old to show

version = 0                     # goes up with every new forecast
_lock = threading.Lock()
_state: dict = {"place": None, "data": None, "at": 0.0, "next": 0.0, "busy": False}


def kind(code: int) -> str:
    """The picture for a WMO weather code."""
    if code in (0, 1):
        return "clear"
    if code == 2:
        return "partly"
    if code in (45, 48):
        return "fog"
    if code in range(51, 68) or code in range(80, 83):
        return "rain"
    if code in range(71, 78) or code in (85, 86):
        return "snow"
    return "storm" if code >= 95 else "cloudy"


NAMES = {"clear": "Clear", "partly": "Partly cloudy", "cloudy": "Cloudy", "fog": "Fog", "rain": "Rain",
         "snow": "Snow", "storm": "Thunder"}


def _get(url: str, **query) -> dict:
    request = urllib.request.Request(url + urllib.parse.urlencode(query), headers={"User-Agent": "DesktopWidget"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.loads(response.read(500_000))


def search(name: str) -> list[dict]:
    """Cities with this name: [{name, area, lat, lon}]. Raises OSError without a connection."""
    found = _get(SEARCH, name=name.strip()[:80], count=5, language="en", format="json").get("results") or []
    places = []
    for r in found:
        area = ", ".join(dict.fromkeys(p for p in (r.get("admin1"), r.get("country")) if p and p != r["name"]))
        places.append({"name": r["name"], "area": area, "lat": round(r["latitude"], 2), "lon": round(r["longitude"], 2)})
    return places


def parse(raw: dict) -> dict:
    now, days = raw["current"], raw["daily"]
    return {"temp": now["temperature_2m"], "kind": kind(int(now["weather_code"])), "day": bool(now["is_day"]),
            "days": [{"date": date, "kind": kind(int(code)), "high": high, "low": low} for date, code, high, low in
                     zip(days["time"], days["weather_code"], days["temperature_2m_max"], days["temperature_2m_min"])
                     if None not in (code, high, low)]}


def now(place: dict) -> dict | None:
    """The latest forecast, or None while there is none. Starts a new request
    in the background when it is time."""
    key, clock = (place["lat"], place["lon"]), time.time()
    with _lock:
        if _state["place"] != key:
            _state.update(place=key, data=None, at=0.0, next=0.0, busy=False)
        if clock >= _state["next"] and not _state["busy"]:
            _state["busy"] = True
            threading.Thread(target=_fetch, args=(key,), name="weather", daemon=True).start()
        return _state["data"] if clock - _state["at"] < OLD else None


def _fetch(key) -> None:
    global version
    try:
        data = parse(_get(FORECAST, latitude=key[0], longitude=key[1], timezone="auto", forecast_days=7,
                          current="temperature_2m,weather_code,is_day",
                          daily="weather_code,temperature_2m_max,temperature_2m_min"))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"[weather] {type(exc).__name__}")
        data = None
    with _lock:
        if _state["place"] != key:              # another city was chosen in the meantime
            return
        _state["busy"], _state["next"] = False, time.time() + (FRESH if data else RETRY)
        if data:
            _state.update(data=data, at=time.time())
            version += 1
