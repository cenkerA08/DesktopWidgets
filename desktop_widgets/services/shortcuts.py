"""shortcuts.py — Shortcuts that keep working when their file goes away.

An app dragged in from the desktop is known by its shortcut there, and people
throw that file away once the app is in a widget. So we keep our own copy of
such shortcuts, and use that when the original is gone: to open the app, for
its icon, and to put it back on the desktop. An app going back to the desktop
gets a shortcut to the program itself, never one to another (missing) shortcut.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import threading

from desktop_widgets import config

FILES = (".lnk", ".url", ".appref-ms")


def _same_path(a: str, b: str) -> bool:
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def desktop_folder() -> str:
    """Where the user's desktop really is (it may be in OneDrive)."""
    try:
        import ctypes
        buffer = ctypes.create_unicode_buffer(260)
        ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buffer)   # CSIDL_DESKTOPDIRECTORY
        if buffer.value:
            return buffer.value
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


# ── Reading and writing ────────────────────────────────────

def _shell():
    import win32com.client
    return win32com.client.Dispatch("WScript.Shell")


def _link(path: str) -> tuple[str, str]:
    """(target, arguments) of a .lnk; the target is "" for Store apps."""
    link = _shell().CreateShortcut(path)
    return os.path.expandvars(link.TargetPath or ""), link.Arguments or ""


def _url(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            return next((line.strip()[4:] for line in f if line.strip().upper().startswith("URL=")), "")
    except OSError:
        return ""


def _dead(path: str) -> bool:
    """A .lnk that points at itself, or at a shortcut that is gone."""
    if not path.lower().endswith(".lnk"):
        return False
    try:
        target = _link(path)[0]
    except Exception:
        return False                                # can't tell: leave it be
    return target.lower().endswith(FILES) and (_same_path(target, path) or not os.path.exists(target))


def _write_link(at: str, target: str, arguments: str = "", icon: str = "") -> None:
    # Windows' own writer can't handle every name (日本, emoji): save under a plain one first
    os.makedirs(_folder(), exist_ok=True)
    draft = os.path.join(_folder(), "new.lnk")
    if os.path.exists(draft):
        os.remove(draft)
    link = _shell().CreateShortcut(draft)
    link.TargetPath = target
    link.Arguments = arguments
    if ":" in target[:2]:                           # a program, not a Store app
        link.WorkingDirectory = os.path.dirname(target)
    if icon:
        link.IconLocation = f"{icon},0"
    link.Save()
    shutil.move(draft, at)


# ── Our own copies ─────────────────────────────────────────

def _folder() -> str:
    return os.path.join(config.DATA_DIR, "shortcuts")


def _copy_of(path: str) -> str:
    name = hashlib.sha1(os.path.normcase(path).encode("utf-8")).hexdigest()[:24]
    return os.path.join(_folder(), name + os.path.splitext(path)[1].lower())


def keep(path: str) -> None:
    """Keep a copy of a shortcut that works, for when it is thrown away."""
    if not path.lower().endswith(FILES) or "://" in path or not os.path.isfile(path) or _dead(path):
        return
    try:
        os.makedirs(_folder(), exist_ok=True)
        shutil.copyfile(path, _copy_of(path))
    except OSError as exc:
        print(f"[shortcuts] {exc!a}")


def _in_start_menu(name: str) -> str | None:
    """The shortcut with this name in the Start menu."""
    for root in (os.environ.get("APPDATA", ""), os.environ.get("PROGRAMDATA", "")):
        for parent, _folders, files in os.walk(os.path.join(root, r"Microsoft\Windows\Start Menu\Programs")):
            for file in files:
                stem, ext = os.path.splitext(file)
                if ext.lower() in FILES and stem.casefold() == name.casefold():
                    return os.path.join(parent, file)
    return None


def working(path: str) -> str | None:
    """The file to use for a shortcut: itself, our copy when it is gone, or the
    one with its name in the Start menu."""
    if os.path.isfile(path) and not _dead(path):
        return path
    copy = _copy_of(path)
    if os.path.isfile(copy):
        return copy
    return _in_start_menu(os.path.splitext(os.path.basename(path))[0])


# ── Back to the desktop ────────────────────────────────────

def _free_name(folder: str, name: str, ext: str, same) -> tuple[str, bool]:
    """(path to write, whether the same shortcut is there already). Something
    else with this name is never overwritten."""
    stem = "".join(c for c in name if c not in '\\/:*?"<>|' and ord(c) > 31).strip(" .") or "Shortcut"
    for n in range(1, 100):
        path = os.path.join(folder, (stem if n == 1 else f"{stem} ({n})") + ext)
        if not os.path.exists(path) or _dead(path):
            return path, False
        try:
            if same(path):
                return path, True
        except Exception:
            pass
    raise OSError(f"too many shortcuts named {stem}")


def _program(path: str) -> tuple[str, str, str]:
    """(target, arguments, icon) for an exe or folder. Programs that move to a
    new folder with every update (Discord) are started by their updater."""
    if not os.path.exists(path):
        from desktop_widgets.utils import _find_versioned_app
        path = _find_versioned_app(path) or ""
        if not path:
            raise OSError("the program is gone")
    folder, exe = os.path.split(path)
    home = os.path.dirname(folder)
    updater, icon = os.path.join(home, "Update.exe"), os.path.join(home, "app.ico")
    if os.path.basename(folder).lower().startswith("app-") and os.path.isfile(updater):
        return updater, f"--processStart {exe}", icon if os.path.isfile(icon) else path
    return path, "", ""


def put_on_desktop(app: dict, replace: bool = False) -> bool:
    """A shortcut on the desktop that opens this app. replace: write over what
    has its name."""
    folder, path, name = desktop_folder(), app["path"], app["name"]
    known = config.URL_APPS.get(path) or {}
    launch = app.get("launch") or known.get("launch") or (path if "://" in path else "")
    try:
        if launch and not launch.lower().startswith("shell:"):          # a game: its launcher's link
            at, there = _free_name(folder, name, ".url", lambda p: _url(p) == launch)
            old = os.path.splitext(at)[0] + ".lnk"
            if os.path.isfile(old) and _dead(old):  # what older versions made of it
                os.remove(old)
            if not there:
                icon = app.get("icon_path") or known.get("icon_path")
                with open(at, "w", encoding="utf-8") as f:
                    f.write(f"[InternetShortcut]\nURL={launch}\n" + (f"IconIndex=0\nIconFile={icon}\n" if icon else ""))
            return True
        if not launch and path.lower().endswith(FILES):
            source = working(path)
            if source is None:
                return False
            if _same_path(os.path.dirname(source), folder):             # it never left
                return True
            ext = os.path.splitext(source)[1].lower()
            read = _link if ext == ".lnk" else _url
            mine = read(source)
            at, there = _free_name(folder, name, ext, lambda p: read(p) == mine)
            if not there:
                shutil.copyfile(source, at)
            return True
        target, arguments, icon = (launch or path, "", "") if (launch or path).lower().startswith("shell:") \
            else _program(path)
        at, there = (os.path.join(folder, name + ".lnk"), False) if replace else \
            _free_name(folder, name, ".lnk", lambda p: (_link(p)[0].casefold(), _link(p)[1]) == (target.casefold(), arguments))
        if not there:
            _write_link(at, target, arguments, icon)
        return True
    except Exception as exc:
        print(f"[shortcuts] {name!a}: {exc!a}")
        return False


# ── Once per start, in the background ──────────────────────

def _repair_desktop() -> None:
    """Older versions left shortcuts on the desktop that lead nowhere. The ones
    of an installed app get a working one in their place."""
    folder = desktop_folder()
    try:
        broken = [f for f in os.listdir(folder) if f.lower().endswith(".lnk") and _dead(os.path.join(folder, f))
                  and _same_path(os.path.dirname(_link(os.path.join(folder, f))[0]), folder)]
    except OSError:
        return
    if not broken:
        return
    from desktop_widgets.services.catalog import find_all, plain
    apps = {plain(app["name"]): app for app in find_all()}
    for file in broken:
        name, path = os.path.splitext(file)[0], os.path.join(folder, file)
        app = apps.get(plain(name))
        if app:
            put_on_desktop(dict(app, name=name))


def _look_after(paths: list[str]) -> None:
    try:
        import pythoncom
        pythoncom.CoInitialize()
    except ImportError:
        return
    try:
        for path in paths:
            if path.lower().endswith(FILES) and "://" not in path:
                source = working(path)
                copy = _copy_of(path)
                if source == path:
                    keep(path)
                elif source and source != copy:     # found in the Start menu
                    os.makedirs(_folder(), exist_ok=True)
                    shutil.copyfile(source, copy)
        _repair_desktop()
    except Exception as exc:
        print(f"[shortcuts] {exc!a}")
    finally:
        pythoncom.CoUninitialize()


def look_after(data: dict) -> None:
    """Keep copies of the shortcuts in widgets, and mend what is broken."""
    paths = [a["path"] for g in data.get("groups", []) for a in g.get("apps", []) if a.get("path") and not a.get("launch")]
    threading.Thread(target=_look_after, args=(paths,), name="shortcuts", daemon=True).start()
