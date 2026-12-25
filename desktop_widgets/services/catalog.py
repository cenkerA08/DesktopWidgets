"""Everything on this PC you could put in a widget: games and programs.

Games come from what each launcher itself keeps on this PC (Steam, Epic, EA,
GOG, Ubisoft, Xbox, Battle.net, Riot), so a game needs no Start menu shortcut
to be found. Programs come from the Start menu and the desktop, without the
manuals, uninstallers and websites that are in there too. Nothing is looked up
online and nothing leaves this PC.

find_all() gives plain dicts: {name, path, kind, source} and maybe launch,
icon_path, last_played, minutes, target. kind is game, launcher (Steam itself),
program or tool (parts of Windows and helpers: only shown when searched for).
"""
from __future__ import annotations

import glob
import json
import os
import re

GAME, LAUNCHER, PROGRAM, TOOL = "game", "launcher", "program", "tool"
_SAVED = ("name", "path", "launch", "icon_path")

LAUNCHERS = {"steam", "epic games launcher", "battle.net", "ea", "ea app", "riot client", "ubisoft connect",
             "rockstar games launcher", "gog galaxy", "xbox", "itch", "playnite", "heroic games launcher"}
_GAMES_BY_NAME = re.compile(r"^(minecraft\b(?!.*education)|roblox player|osu!)", re.I)
# In the Start menu, but nothing you would open from your desktop.
_NOT_APPS = re.compile(r"\buninstall|\bmanuals?\b|module docs|release notes|documentation|\bfaqs?\b|read ?me\b|"
                       r"\bwebsite\b|on the web\b|support center|\blicen[cs]e\b|changelog", re.I)
_NOT_APP_FILES = (".html", ".htm", ".chm", ".pdf", ".txt", ".rtf", ".md", ".url", ".xps")
_TOOLS = re.compile(r"command prompt|powershell|\bupdater\b|error reporter|bug report|app recovery|language preferences|"
                    r"telemetry log|recording manager|configurator|install additional|background service|"
                    r"certificate manager|package manager|application verifier|sample (desktop|uwp) apps|"
                    r"tools for (desktop|uwp)|cert kit|native tools|odbc|spreadsheet compare|command line client|"
                    r"^(get started|click to do|feedback hub|family|quick assist|windows backup|"
                    r"windows tools|dynamic analyzer|run|control panel|task manager)$", re.I)
_TOOL_FOLDERS = {"administrative tools", "system tools", "accessories", "accessibility", "windows kits",
                 "windows powershell", "visual studio tools", "microsoft office tools", "maintenance"}
_GAME_FOLDERS = ("\\steamapps\\common\\", "\\xboxgames\\", "\\riot games\\", "\\gog games\\", "\\ea games\\")
_GAME_LINKS = ("steam://", "com.epicgames.launcher://", "uplay://", "origin://", "origin2://", "battlenet://",
               "riotclient://", "heroic://", "goggalaxy://")


def plain(name) -> str:
    """A name without capitals, spaces and signs, to compare with."""
    return "".join(ch for ch in str(name).casefold() if ch.isalnum())


def identity(entry: dict) -> str:
    """The same for two entries that open the same thing."""
    return (entry.get("launch") or os.path.normcase(entry.get("path") or "")).casefold()


def saved(entry: dict) -> dict:
    """What a widget keeps of an entry."""
    return {k: entry[k] for k in _SAVED if entry.get(k)}


def clean_name(name: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[™®©]", "", name)).strip()


# ── Reading the registry ───────────────────────────────────

def _subkeys(root: str, path: str):
    """(name, values) of every key under a registry path, 32 and 64 bit."""
    import winreg
    hive = {"HKLM": winreg.HKEY_LOCAL_MACHINE, "HKCU": winreg.HKEY_CURRENT_USER}[root]
    seen = set()
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(hive, path, 0, winreg.KEY_READ | view) as key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    name = winreg.EnumKey(key, i)
                    if name in seen:
                        continue
                    seen.add(name)
                    try:
                        with winreg.OpenKey(key, name) as sub:
                            values = [winreg.EnumValue(sub, j) for j in range(winreg.QueryInfoKey(sub)[1])]
                    except OSError:
                        continue
                    yield name, {n: v for n, v, _t in values}
        except OSError:
            continue


def _installed() -> dict:
    """What Windows lists under Installed apps: {key: values}."""
    path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    return {**dict(_subkeys("HKCU", path)), **dict(_subkeys("HKLM", path))}


def _icon_file(value) -> str | None:
    path = re.sub(r",-?\d+$", "", str(value or "").strip()).strip('"')
    path = os.path.normpath(os.path.expandvars(path)) if path else ""
    return path if path and os.path.isfile(path) else None


def _game(name, path, source, **more) -> dict:
    return {"name": clean_name(name), "path": path, "kind": GAME, "source": source,
            **{k: v for k, v in more.items() if v}}


# ── Games, launcher by launcher ────────────────────────────

def steam_games(installed: dict) -> list[dict]:
    from desktop_widgets.services import steam
    found = []
    for g in steam.games():
        icon = _icon_file(installed.get(f"Steam App {g['appid']}", {}).get("DisplayIcon"))
        link = steam.launch_url(g["appid"])
        found.append(_game(g["name"], link, "Steam", launch=link, icon_path=icon,
                           last_played=g["last_played"], minutes=g["minutes"]))
    return found


def epic_games(folder: str | None = None) -> list[dict]:
    folder = folder or os.path.join(os.environ.get("PROGRAMDATA", ""), "Epic", "EpicGamesLauncher", "Data", "Manifests")
    found = []
    for item in glob.glob(os.path.join(glob.escape(folder), "*.item")):
        try:
            with open(item, encoding="utf-8", errors="ignore") as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        app = d.get("AppName")
        if not app or not d.get("DisplayName") or d.get("bIsIncompleteInstall") or \
                "games" not in d.get("AppCategories", ["games"]) or d.get("MainGameAppName", app) not in (app, ""):
            continue                                # a tool, an add-on or half a download
        exe = os.path.normpath(os.path.join(d.get("InstallLocation", ""), d.get("LaunchExecutable", "")))
        key = "%3A".join(filter(None, (d.get("CatalogNamespace"), d.get("CatalogItemId"), app)))
        link = f"com.epicgames.launcher://apps/{key}?action=launch&silent=true"
        found.append(_game(d["DisplayName"], link, "Epic Games", launch=link, target=exe,
                           icon_path=exe if os.path.isfile(exe) else None))
    return found


def ea_games(installed: dict) -> list[dict]:
    """EA keeps, next to each game, which file starts it."""
    found = []
    for name, values in _subkeys("HKLM", r"SOFTWARE\EA Games"):
        folder = values.get("Install Dir") or ""
        try:
            with open(os.path.join(folder, "__Installer", "installerdata.xml"), encoding="utf-8", errors="ignore") as f:
                starts = re.findall(r"<launcher\b.*?</launcher>", f.read(), re.S | re.I)
        except OSError:
            continue
        for part in starts:
            exe = re.search(r"<filePath>\s*(?:\[[^\]]*\])?([^<]+?)\s*</filePath>", part, re.I)
            path = os.path.normpath(os.path.join(folder, exe.group(1).lstrip("\\/"))) if exe else ""
            if os.path.isfile(path) and not re.search(r"<trial>\s*1", part, re.I):
                shown = values.get("DisplayName") or name
                icon = next((_icon_file(v.get("DisplayIcon")) for v in installed.values()
                             if v.get("DisplayName") == shown), None)
                found.append(_game(shown, path, "EA", icon_path=icon, folder=folder))
                break
    return found


def gog_games() -> list[dict]:
    return [_game(v["gameName"], os.path.normpath(v["exe"]), "GOG", folder=v.get("path"))
            for _id, v in _subkeys("HKLM", r"SOFTWARE\GOG.com\Games")
            if v.get("gameName") and not v.get("dependsOn") and os.path.isfile(str(v.get("exe", "")))]


def ubisoft_games(installed: dict) -> list[dict]:
    found = []
    for game_id, v in _subkeys("HKLM", r"SOFTWARE\Ubisoft\Launcher\Installs"):
        folder = os.path.normpath(v["InstallDir"]) if v.get("InstallDir") else ""
        if not os.path.isdir(folder):
            continue
        listed = installed.get(f"Uplay Install {game_id}", {})
        link = f"uplay://launch/{game_id}/0"
        found.append(_game(listed.get("DisplayName") or os.path.basename(folder), link, "Ubisoft Connect", launch=link,
                           icon_path=_icon_file(listed.get("DisplayIcon")), folder=folder))
    return found


def xbox_packages() -> set[str]:
    """Package names of the games installed with the Xbox app."""
    found = set()
    for drive in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        root = f"{drive}:\\XboxGames"
        if not os.path.isdir(root):
            continue
        for path in glob.glob(os.path.join(root, "*", "Content", "MicrosoftGame.config")):
            try:
                with open(path, encoding="utf-8", errors="ignore") as f:
                    name = re.search(r'<Identity\b[^>]*?\bName="([^"]+)"', f.read())
            except OSError:
                continue
            if name:
                found.add(name.group(1).casefold())
    return found


def _game_folders(installed: dict) -> dict:
    """{folder: launcher} of games that only have a shortcut (Battle.net, Riot)."""
    found = {}
    for values in installed.values():
        how, folder = str(values.get("UninstallString")), values.get("InstallLocation")
        if folder and "Blizzard Uninstaller" in how and clean_name(str(values.get("DisplayName"))) != "Battle.net":
            found[os.path.normcase(os.path.normpath(folder)) + "\\"] = "Battle.net"
    return found


# ── Programs ───────────────────────────────────────────────

def _shortcut_folders() -> list[tuple[str, bool]]:
    """(folder, is it a desktop) with shortcuts to programs."""
    import winreg
    start = os.path.join("Microsoft", "Windows", "Start Menu", "Programs")
    out = [(os.path.join(os.environ.get(v, ""), start), False) for v in ("APPDATA", "PROGRAMDATA")]
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as key:
            desktop = os.path.expandvars(winreg.QueryValueEx(key, "Desktop")[0])     # it may be in OneDrive
    except OSError:
        pass
    return out + [(desktop, True), (os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "Desktop"), True)]


def _shortcuts() -> list[dict]:
    """Every shortcut there: {name, path, folder (in the menu), desktop}."""
    found = []
    for root, desktop in _shortcut_folders():
        if not os.path.isdir(root):
            continue
        for parent, folders, files in os.walk(root):
            if desktop:
                folders.clear()                     # only what lies on the desktop itself
            inside = os.path.relpath(parent, root)
            for name in files:
                stem, ext = os.path.splitext(name)
                if ext.lower() in (".lnk", ".url", ".appref-ms"):
                    found.append({"name": stem, "path": os.path.join(parent, name), "desktop": desktop,
                                  "folder": "" if inside == "." else inside})
    return found


def classify(entry: dict, target: str = "", folder: str = "", app_id: str = "", xbox=frozenset(),
             game_folders: dict | None = None) -> str | None:
    """What a shortcut or Store app is; None for things that are no app at all."""
    name, launch = entry["name"], (entry.get("launch") or "").casefold()
    low, link = os.path.normcase(target or ""), launch or (target or "").casefold()
    if _NOT_APPS.search(name) or link.startswith(("http://", "https://")) or \
            (low.endswith(_NOT_APP_FILES) and not launch) or (entry["path"].lower().endswith(".url") and not launch):
        return None
    if name.casefold() in LAUNCHERS:
        return LAUNCHER
    if _TOOLS.search(name) or any(part.casefold() in _TOOL_FOLDERS for part in folder.split("\\")) or \
            app_id.startswith(("{1AC14E77", "Microsoft.M365Companions", "Microsoft.OneDrive.Photos")) or "\\windows\\system32\\" in low or "\\windows\\syswow64\\" in low:
        return TOOL
    if link.startswith(_GAME_LINKS) or _GAMES_BY_NAME.search(name) or app_id.partition("_")[0].casefold() in xbox or \
            folder.split("\\")[0].casefold() == "riot games" or any(d in low for d in _GAME_FOLDERS) or \
            any(low.startswith(d) for d in game_folders or ()):
        return GAME
    return PROGRAM


def _source(entry: dict, target: str, app_id: str, xbox, game_folders: dict) -> str:
    low, launch = os.path.normcase(target or ""), (entry.get("launch") or target or "").casefold()
    if app_id.partition("_")[0].casefold() in xbox:
        return "Xbox"
    for mark, name in (("\\riot games\\", "Riot Games"), ("\\steamapps\\", "Steam"), ("\\gog games\\", "GOG")):
        if mark in low or mark in os.path.normcase(entry["path"]):
            return name
    for link, name in (("battlenet:", "Battle.net"), ("steam:", "Steam"), ("com.epicgames", "Epic Games"), ("uplay:", "Ubisoft Connect")):
        if launch.startswith(link):
            return name
    return next((source for folder, source in game_folders.items() if low.startswith(folder)), "")


def _windows_apps(shell) -> list[dict]:
    """What Windows shows in the Start menu: {name, app_id, target}."""
    folder = shell.NameSpace("shell:AppsFolder")
    out = []
    for item in folder.Items() if folder is not None else ():
        name, app_id = str(item.Name or ""), item.ExtendedProperty("System.AppUserModel.ID")
        if name:
            out.append({"name": name, "app_id": str(app_id or ""), "path": str(item.Path or ""),
                        "target": str(item.ExtendedProperty("System.Link.TargetParsingPath") or "")})
    return out


def programs(installed: dict) -> list[dict]:
    """Start menu, Store apps and the desktop, each thing once."""
    import win32com.client
    from desktop_widgets.services.apps import app_entry
    shell, script = (win32com.client.Dispatch(n) for n in ("Shell.Application", "WScript.Shell"))
    xbox, game_folders = xbox_packages(), _game_folders(installed)
    links: dict = {}
    for link in _shortcuts():
        links.setdefault(link["name"].casefold(), link)
    found, targets, names = [], set(), set()

    def gone(link) -> bool:
        """Battle.net leaves its shortcut behind when a game is removed."""
        try:
            icon = re.sub(r",-?\d+$", "", script.CreateShortcut(link["path"]).IconLocation or "").strip('"')
            return not os.path.isfile(os.path.expandvars(icon))
        except Exception:
            return True

    def add(name, link, app_id="", target="", path=""):
        if link and target.lower().startswith("battlenet:") and gone(link):
            return
        try:
            entry = app_entry(link["path"], name) if link else {"name": name, "path": path}
        except ValueError:
            return
        folder = link["folder"] if link else ""
        kind = classify(entry, target, folder, app_id, xbox, game_folders)
        if kind is None or plain(name) == "desktopwidget":       # that is this app
            return
        entry.update(name=clean_name(name), kind=kind, target=target,
                     source=_source(entry, target, app_id, xbox, game_folders) if kind == GAME else "")
        found.append(entry)
        names.add(plain(name))
        if target:
            targets.add(os.path.normcase(target))

    for item in _windows_apps(shell):
        link = links.pop(item["name"].casefold(), None)
        path = "shell:AppsFolder\\" + item["app_id"] if item["app_id"] else item["path"]
        if link or path:
            add(item["name"], link, item["app_id"], item["target"], path)
    for link in links.values():                     # on the desktop, or not in Windows' own list yet
        target = ""
        if link["path"].lower().endswith(".lnk"):
            try:
                target = os.path.expandvars(script.CreateShortcut(link["path"]).TargetPath or "")
            except Exception:                       # a broken shortcut
                continue
            if link["desktop"] and not target.lower().endswith(".exe"):
                continue                            # a document or a folder
        if plain(link["name"]) not in names and os.path.normcase(target) not in targets | \
                {os.path.normcase(os.sys.executable)}:
            add(link["name"], link, "", target)
    return found


# ── All together ───────────────────────────────────────────

def merge(games: list[dict], others: list[dict]) -> list[dict]:
    """One list without doubles: a launcher's own record beats a shortcut."""
    out, names, ids, folders = [], set(), set(), []
    for g in games:
        if plain(g["name"]) in names or identity(g) in ids:
            continue
        names.add(plain(g["name"]))
        ids.add(identity(g))
        folder = g.pop("folder", None)
        if folder:
            folders.append(os.path.normcase(os.path.normpath(folder)) + "\\")
        out.append(g)
    for e in others:
        inside = any(os.path.normcase(e.get("target") or "").startswith(f) for f in folders)
        if identity(e) in ids or (e["kind"] == GAME and plain(e["name"]) in names) or inside:
            continue
        ids.add(identity(e))
        out.append(e)
    return sorted(out, key=lambda e: e["name"].casefold())


def find_all() -> list[dict]:
    """Every game and program. A launcher that can't be read is skipped."""
    import pythoncom
    pythoncom.CoInitialize()
    try:
        def attempt(find, *args):
            try:
                return find(*args)
            except Exception as exc:
                print(f"[catalog] {find.__name__}: {exc}")
                return []
        installed = attempt(_installed) or {}
        games = attempt(steam_games, installed) + attempt(epic_games) + attempt(ea_games, installed) + attempt(gog_games) + \
            attempt(ubisoft_games, installed)
        return merge(games, attempt(programs, installed))
    finally:
        pythoncom.CoUninitialize()
