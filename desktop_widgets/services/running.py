"""Which pinned apps are open right now (for the little pill under their icon).

A background thread lists running programs every few seconds and resolves
shortcuts (.lnk) to the program they start. Store apps are recognised by
their app id, and updates that move a program to a new version folder don't
matter. It only holds plain strings, never
Tk objects, so it can't free Tk things off the main thread. Widgets ask
is_running(path) while drawing and redraw when version() changes.
"""
from __future__ import annotations

import ctypes
import functools
import os
import re
import threading
import time

INTERVAL = 2.0
_look = threading.Event()           # look again now
_hurry_until = 0.0                  # an app was just closed: look often for a moment
_lock = threading.Lock()
_running: set[str] = set()          # normalised exe paths and Store app ids
_targets: dict[str, str | None] = {}  # app path -> what runs (None: unknown / not a program)
_wanted: set[str] = set()
_starts_more: set[str] = set()      # shortcuts that tell a program what to do
_version = 0
_thread: threading.Thread | None = None


STORE = "shell:appsfolder\\"
# Folders that change with every update: Discord\app-1.0.9275, Apps\8.3.0.3497
_VERSION_FOLDER = re.compile(r"\\(?:app-\d[\w.\-]*|version-[0-9a-f]{8,}|\d+(?:\.\d+)+)(?=\\)")
# Programs that only start another one, and then close
_STARTS = {"ealauncher.exe": "eadesktop.exe", "battle.net launcher.exe": "battle.net.exe",
           "robloxstudioinstaller.exe": "robloxstudiobeta.exe"}


def _norm(path: str) -> str:
    """The same for every version of a program."""
    return _VERSION_FOLDER.sub("", os.path.normcase(os.path.normpath(path)))


def _program(exe: str) -> str:
    """What to look for when this exe is pinned."""
    folder, name = os.path.split(_norm(exe))
    return os.path.join(folder, _STARTS.get(name, name))


def watch(paths) -> None:
    """Paths the widgets show; their targets get resolved in the background."""
    global _thread
    with _lock:
        _wanted.update(p for p in paths if p)
    if _thread is None:
        _thread = threading.Thread(target=_loop, name="running-apps", daemon=True)
        _thread.start()


def is_running(path: str) -> bool:
    with _lock:
        target = _targets.get(path)
        return bool(target) and target in _running


def target(path: str) -> str | None:
    """What runs when this app is open, as far as it is known."""
    with _lock:
        return _targets.get(path)


def hurry() -> None:
    """An app is closing: let its dot go soon."""
    global _hurry_until
    _hurry_until = time.monotonic() + 6
    _look.set()


def version() -> int:
    return _version


def _has_orders(path: str, target: str) -> bool:
    """Whether a shortcut asks for something of its own, like a game in a launcher
    or a browser profile. An updater that starts the app itself doesn't count."""
    import win32com.client
    link = win32com.client.Dispatch("WScript.Shell").CreateShortCut(path)
    return bool(link.Arguments) and os.path.normcase(link.TargetPath) == os.path.normcase(target)


def starts_more(path: str) -> bool:
    """Starting this always does something, also when its program is open."""
    return path in _starts_more


def _target(path: str) -> str | None:
    low = path.lower()
    if low.startswith(STORE):
        return low
    if low.endswith(".exe"):
        return _program(path)
    if low.endswith(".lnk"):
        try:
            from desktop_widgets.services.shortcuts import working
            from desktop_widgets.utils import resolve_lnk
            pinned, path = path, working(path)
            target = path and resolve_lnk(path)
            if target and _has_orders(path, target):
                _starts_more.add(pinned)
        except Exception:
            target = None
        if target and target.lower().endswith(".exe"):
            return _program(target)
    return None                       # links, files: not tracked


@functools.lru_cache(maxsize=1)
def _kernel():
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    return kernel


def _store_id(pid: int) -> str:
    """The Store app a process belongs to, as it is pinned ("" for none)."""
    kernel = _kernel()
    handle = kernel.OpenProcess(0x1000, False, pid)         # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        size, name = ctypes.c_uint(256), ctypes.create_unicode_buffer(256)
        failed = kernel.GetApplicationUserModelId(ctypes.c_void_p(handle), ctypes.byref(size), name)
        return "" if failed or not name.value else STORE + name.value.lower()
    finally:
        kernel.CloseHandle(handle)


def _asleep(proc) -> bool:
    """Windows keeps some closed Store apps in memory, suspended."""
    try:
        return proc.status() == "stopped"
    except Exception:
        return True                 # it is gone


def _snapshot(only=None) -> set[str]:
    """Everything that runs; of the Store apps only these, when given."""
    try:
        import psutil
    except ImportError:
        return set()
    found = set()
    for proc in psutil.process_iter(["exe"]):
        exe = proc.info.get("exe")
        if exe:
            found.add(_norm(exe))
            if "\\windowsapps\\" in exe.lower() or "\\systemapps\\" in exe.lower():
                app = _store_id(proc.pid)
                if app and app not in found and (only is None or app in only) and not _asleep(proc):
                    found.add(app)
    return found


def _loop() -> None:
    global _running, _version
    try:
        import pythoncom                   # resolve_lnk uses COM on this thread
        pythoncom.CoInitialize()
    except Exception:
        pass
    while True:
        with _lock:
            todo = [p for p in _wanted if p not in _targets]
        for path in todo:
            target = _target(path)
            with _lock:
                _targets[path] = target
        try:
            now = _snapshot(set(_targets.values()))
        except Exception:
            now = set()
        with _lock:
            # Only the apps on widgets matter: other programs coming and going
            # must not make widgets redraw.
            ours = {t for t in _targets.values() if t and t in now}
            if ours != _running:
                _running = ours
                _version += 1
        _look.wait(0.4 if time.monotonic() < _hurry_until else INTERVAL)
        _look.clear()
