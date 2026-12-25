"""
config.py — Loads, saves, and validates all persisted application data.
No tkinter imports here — pure data.
"""
from __future__ import annotations
import json, os, sys, copy
from desktop_widgets.theme import Theme, MODES, OLD_LIGHT, for_mode
from desktop_widgets.services.safe_io import atomic_write_json

# ── Data file location ─────────────────────────────────────
if getattr(sys, "frozen", False):
    _BASE = os.path.dirname(sys.executable)
else:
    _BASE = os.path.dirname(os.path.abspath(__file__))

DATA_DIR  = os.path.join(os.environ.get("APPDATA", _BASE), "DesktopWidget")
os.makedirs(DATA_DIR, exist_ok=True)
DATA_FILE = os.path.join(DATA_DIR, "data.json")

# ── URL/launcher app registry (populated at load time) ─────
URL_APPS: dict[str, dict] = {}   # path -> {launch, icon_path}

# ── Default data structure ─────────────────────────────────
def _default() -> dict:
    return {
        "version":  3,
        "next_id":  1,
        "mode":     "auto",       # auto (as Windows), light or dark
        "groups": [],         # list of {id, name, apps, x, y, units, layout}
        "stats": {
            "enabled":  False,
            "x": 300, "y": 60, "w": 240, "h": 280,
            "metrics": ["cpu", "ram", "gpu", "disk"],
        },
        "statsplus": {
            "enabled": False,
            "x": 460, "y": 60, "w": 260, "h": 310,
            "metrics": ["cpu_pct", "cpu_temp", "ram_pct", "gpu_pct", "gpu_temp"],
        },
        "notes": {
            "enabled": False,
            "x": 620, "y": 60, "w": 240, "h": 300,
            "text": "",
        },
        "docs_widgets": [],   # list of {id, name, files, x, y, units}
        "stacks": [],         # list of {id, name, look: "tabs" or "piles", groups: [group ids], active, units, x, y}
        "network": {
            "enabled":  False,
            "x": 300, "y": 360, "w": 240, "h": 120,
        },
        "media": {
            "enabled":  False,
            "x": 100, "y": 100, "w": 300,
        },
        "steam": {
            "enabled":  False,
            "x": 140, "y": 140, "layout": "games", "rows": 1,
        },
        "steam_awards": {
            "enabled":  False,
            "x": 160, "y": 160,
        },
        "steam_time": {
            "enabled":  False,
            "x": 180, "y": 160,
        },
        "today": {
            "enabled":  False,
            "x": 180, "y": 180,
        },
        "design_revision": 10,
        "tray_corner": "bottom_right",
        "bar_used": 0,        # clicks on the corner bar; after a few it rests as a line
    }


def _to_design_5(d: dict) -> None:
    """The simpler app (1.1.5): light or dark only, no title bars, collapsing or
    saved layouts, and widgets that are a whole number of columns wide."""
    from desktop_widgets.theme import units_for
    theme = d.pop("theme", None) or {}
    name = d.pop("theme_preset", None)
    if name == "Wallpaper":
        bg = str(theme.get("bg", "#000000")).lstrip("#")
        light = sum(int(bg[i:i + 2], 16) for i in (0, 2, 4)) > 384
    else:
        light = name in OLD_LIGHT
    d["mode"] = "light" if light else "dark"
    for old in ("mascot", "mascot_offered", "corner_radius", "resize_enabled", "cell_size", "layouts",
                "active_layout", "organize_undo", "arrange_undo", "make_room"):
        d.pop(old, None)
    if d.get("icon_size") == 52:
        d["icon_size"] = 48
    apps = {g.get("id"): len(g.get("apps", [])) for g in d.get("groups", [])}
    for g in d.get("groups", []):
        layout = g.get("layout")
        g["layout"] = layout if layout == "dock" else "tiles" if layout == "bento" else "icons"
        g["units"] = units_for(max(2, min(g.pop("cols", 5), max(apps[g.get("id")], 2))) * 72 + 20)
    for st in d.get("stacks", []):
        most = max([apps.get(gid, 0) for gid in st.get("groups", [])] + [4])
        st["units"] = max(2, units_for(min(st.pop("cols", 5), most) * 72 + 20))
        st.pop("layout", None)
    for dw in d.get("docs_widgets", []):
        dw["units"] = max(2, units_for(dw.pop("cols", 4) * 72 + 20))
    if isinstance(d.get("notes"), dict):
        d["notes"]["units"] = units_for(d["notes"].pop("w", 240))
    if isinstance(d.get("statsplus"), dict):
        d["statsplus"].pop("cols", None)
        d["statsplus"].setdefault("layout", "graphs")
    singles = [d[k] for k in ("statsplus", "notes", "media", "steam") if isinstance(d.get(k), dict)]
    for blk in d.get("groups", []) + d.get("stacks", []) + d.get("docs_widgets", []) + singles:
        blk.pop("collapsed", None)
        blk.pop("theme_override", None)
    d["tidy_once"] = bool(apps or singles)      # sizes changed: line everything up at the next start
    d["design_revision"] = 5


def _migrate(d: dict) -> dict:
    """Bring old data format up to current version."""
    if d.get("design_revision", 0) < 5:
        _to_design_5(d)
    if d["design_revision"] < 7:                # widgets now grow with the screen: 1440p, 4K
        d["grow_once"] = True
        if d["design_revision"] == 6:           # a test build grew them too much: what was Small is now Normal
            d["grow_once"] = {"size": d.get("widget_size", 1.0)}
            d["widget_size"] = 1.0 if d.get("widget_size", 1.0) < 1 else d.get("widget_size", 1.0)
        if d.get("notes", {}).get("h") == 174:  # small notes are now as high as two rows of icons
            del d["notes"]["h"]
        d["design_revision"] = 7
    if d["design_revision"] < 8:                # one dock, always in the middle: the fullest one stays
        docks = sorted((g for g in d.get("groups", []) if g.get("layout") == "dock"),
                       key=lambda g: -len(g.get("apps", [])))
        for g in docks[1:]:
            g.update(layout="icons", units=2)
        if docks:
            d["dock_once"] = [g["id"] for g in docks]
        d["design_revision"] = 8
    if d["design_revision"] < 9:                # the corner bar rests as a line for who knows it already
        singles = ("statsplus", "notes", "media", "steam", "today")
        has = any(d.get(key) for key in ("groups", "stacks", "docs_widgets")) or \
            any(d[key].get("enabled") for key in singles if isinstance(d.get(key), dict))
        d["bar_used"] = 3 if has else 0
        d["design_revision"] = 9
    if d["design_revision"] < 10:               # Recent, Library and Banner are now one type: Games
        for blk in (d.get("steam"), (d.get("desktop_before") or {}).get("singles", {}).get("steam")):
            if isinstance(blk, dict):
                old = blk.get("layout", "recent")
                blk["rows"] = {"banner": 0, "library": 1 + max(1, min(6, blk.get("rows", 2)))}.get(old, 1)
                blk["layout"] = "games"
        d["design_revision"] = 10
    # Apps dropped from Explorer were saved with forward slashes, which
    # broke their icons. Normalise them once on load.
    from desktop_widgets.services.apps import normalize_path
    for g in d.get("groups", []):
        for app in g.get("apps", []):
            for key in ("path", "icon_path"):
                if app.get(key):
                    app[key] = normalize_path(app[key])
    for dw in d.get("docs_widgets", []):
        for f in dw.get("files", []):
            if f.get("path"):
                f["path"] = normalize_path(f["path"])

    for g in d.get("groups", []):
        g.setdefault("apps", [])
        g.setdefault("x", 60)
        g.setdefault("y", 60)
        g.setdefault("units", 2)
        g.setdefault("layout", "icons")

    # Add stats / network blocks if missing
    if "stats" not in d:
        d["stats"] = _default()["stats"]
        # migrate old keys
        if d.get("show_stats"):
            d["stats"]["enabled"] = True
            pos = d.get("stats_pos", {})
            d["stats"].update({"x": pos.get("x", 300), "y": pos.get("y", 60),
                                "w": pos.get("w", 240), "h": pos.get("h", 280)})

    if "network" not in d:
        d["network"] = _default()["network"]
        if d.get("show_network"):
            d["network"]["enabled"] = True
            pos = d.get("net_pos", {})
            d["network"].update({"x": pos.get("x", 300), "y": pos.get("y", 360),
                                  "w": pos.get("w", 240), "h": pos.get("h", 120)})

    for blk in ("stats", "network"):
        d[blk].setdefault("metrics", ["cpu", "ram", "gpu", "disk"])

    # v2 → v3: statsplus, notes, docs_widgets
    if "statsplus" not in d:
        d["statsplus"] = _default()["statsplus"]
    if "notes" not in d:
        d["notes"] = _default()["notes"]
    if "docs_widgets" not in d:
        d["docs_widgets"] = []
    for dw in d["docs_widgets"]:
        dw.setdefault("files", [])
        dw.setdefault("units", 2)

    if d.get("mode") not in MODES:
        d["mode"] = "auto"
    d.setdefault("next_id", 3)
    from desktop_widgets.services.screens import CORNERS
    if d.get("tray_corner") not in CORNERS:
        d["tray_corner"] = "bottom_right"
    for key in ("steam", "steam_awards", "steam_time", "today"):
        if key not in d:
            d[key] = _default()[key]
    if "media" not in d:
        d["media"] = _default()["media"]
    # Folder stacks: keep only folders that still exist, each in one stack.
    ids, seen = {g.get("id") for g in d.get("groups", [])}, set()
    stacks = []
    for st in d.get("stacks", []):
        st["groups"] = [gid for gid in st.get("groups", []) if gid in ids and gid not in seen]
        seen.update(st["groups"])
        if st["groups"]:
            for key, value in (("name", "Stack"), ("active", 0), ("units", 2), ("x", 60), ("y", 60)):
                st.setdefault(key, value)
            stacks.append(st)
    d["stacks"] = stacks
    d["version"] = 3
    return d


def load() -> dict:
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
            d = _migrate(d)
            # Populate URL_APPS registry
            for g in d["groups"]:
                for app in g["apps"]:
                    if "launch" in app and app.get("path"):
                        URL_APPS[app["path"]] = {
                            "launch":    app["launch"],
                            "icon_path": app.get("icon_path"),
                        }
            return d
        except Exception as e:
            print(f"[config] load error: {e}")
            # Starting fresh would save over the user's folders on the next
            # save; keep the unreadable file so it can be recovered.
            try:
                import shutil, time
                shutil.copy2(DATA_FILE, f"{DATA_FILE}.unreadable-{time.strftime('%Y%m%d-%H%M%S')}")
            except OSError:
                pass
    return _default()


def save(data: dict) -> None:
    try:
        atomic_write_json(DATA_FILE, data, indent=2)
    except Exception as e:
        print(f"[config] save error: {e}")


def get_theme(data: dict) -> Theme:
    """The light or dark colours, as chosen in Settings."""
    return for_mode(data.get("mode", "auto"))
