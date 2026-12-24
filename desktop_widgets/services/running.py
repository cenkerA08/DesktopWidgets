"""Which pinned apps are open right now (for the little pill under their icon).

A background thread lists running programs every few seconds and resolves
shortcuts (.lnk) to the program they start. It only holds plain strings, never
Tk objects, so it can't free Tk things off the main thread. Widgets ask
is_running(path) while drawing and redraw when version() changes.
"""
from __future__ import annotations

import os
import threading
import time

INTERVAL = 4.0
_lock = threading.Lock()
_running: set[str] = set()          # normalised exe paths
_targets: dict[str, str | None] = {}  # app path -> exe path (None: unknown / not a program)
_wanted: set[str] = set()
_version = 0
_thread: threading.Thread | None = None


def _norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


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


def version() -> int:
    return _version


def _target(path: str) -> str | None:
    low = path.lower()
    if low.endswith(".exe"):
        return _norm(path)
    if low.endswith(".lnk"):
        try:
            from desktop_widgets.utils import resolve_lnk
            target = resolve_lnk(path)
        except Exception:
            target = None
        if target and target.lower().endswith(".exe"):
            return _norm(target)
    return None                       # store apps, links, files: not tracked


def _snapshot() -> set[str]:
    try:
        import psutil
    except ImportError:
        return set()
    found = set()
    for proc in psutil.process_iter(["exe"]):
        exe = proc.info.get("exe")
        if exe:
            found.add(_norm(exe))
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
            now = _snapshot()
        except Exception:
            now = set()
        with _lock:
            # Only the apps on widgets matter: other programs coming and going
            # must not make widgets redraw.
            ours = {t for t in _targets.values() if t and t in now}
            if ours != _running:
                _running = ours
                _version += 1
        time.sleep(INTERVAL)
