"""The windows of pinned apps: bringing them to the front, and closing them.

To close an app, its windows are asked to close, exactly as the taskbar and the X do, so an app
can still ask to save. Many apps then go on without a window, next to the clock;
those have nothing left to ask, and are ended when the user chooses Quit.
"""
from __future__ import annotations

import ctypes
import os
import subprocess
from ctypes import wintypes

from desktop_widgets.services import running
from desktop_widgets.services.running import STORE
from desktop_widgets.utils import bring_forward

WM_CLOSE = 0x0010
_HOST = "ApplicationFrameWindow"        # Windows draws these around a Store app of another process
_user = ctypes.WinDLL("user32", use_last_error=True)
_CALLBACK = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user.GetWindow.restype = wintypes.HWND
_user.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
_user.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
_user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_user.IsWindowVisible.argtypes = [wintypes.HWND]
_user.EnumWindows.argtypes = [_CALLBACK, wintypes.LPARAM]
_user.EnumChildWindows.argtypes = [wintypes.HWND, _CALLBACK, wintypes.LPARAM]
for _name in ("IsIconic", "SetForegroundWindow"):
    getattr(_user, _name).argtypes = [wintypes.HWND]
_user.GetForegroundWindow.restype = wintypes.HWND
_user.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
_user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]


def _pid(hwnd) -> int:
    pid = wintypes.DWORD()
    _user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _class(hwnd) -> str:
    name = ctypes.create_unicode_buffer(128)
    _user.GetClassNameW(hwnd, name, 128)
    return name.value


def _cloaked(hwnd) -> int:
    """1: hidden by the app itself, 2: by Windows (also on another virtual desktop)."""
    value = wintypes.DWORD()
    ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(value), 4)
    return value.value


def _in_use(hwnd) -> bool:
    """A window the user works in: no tooltips, overlays or hidden helpers."""
    if not _user.IsWindowVisible(hwnd) or _user.GetWindow(hwnd, 4):         # GW_OWNER: a dialog of another one
        return False
    style = _user.GetWindowLongW(hwnd, -20)                                 # GWL_EXSTYLE
    if not style & 0x00040000 and style & (0x00000080 | 0x08000000):        # tool window / never active
        return False
    rect = wintypes.RECT()
    _user.GetWindowRect(hwnd, ctypes.byref(rect))
    if rect.right <= rect.left or rect.bottom <= rect.top:
        return False
    return not _cloaked(hwnd) & 1


def _owner(hwnd, kind: str) -> int:
    """The process a window belongs to."""
    host = _pid(hwnd)
    if kind != _HOST:
        return host
    inside = []

    def look(child, _):
        if _pid(child) != host:
            inside.append(_pid(child))
        return not inside
    _user.EnumChildWindows(hwnd, _CALLBACK(look), 0)
    return inside[0] if inside else host


def _exe(pid: int) -> str:
    kernel = running._kernel()
    handle = kernel.OpenProcess(0x1000, False, pid)         # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        size, path = wintypes.DWORD(1024), ctypes.create_unicode_buffer(1024)
        done = kernel.QueryFullProcessImageNameW(ctypes.c_void_p(handle), 0, path, ctypes.byref(size))
        return path.value if done else ""
    finally:
        kernel.CloseHandle(handle)


def _is(pid: int, target: str) -> bool:
    if target.startswith(STORE):
        return running._store_id(pid) == target
    exe = _exe(pid)
    return bool(exe) and running._norm(exe) == target


def _all() -> list[int]:
    found: list[int] = []
    _user.EnumWindows(_CALLBACK(lambda hwnd, _: found.append(hwnd) or True), 0)
    return found


def windows(path: str) -> list[int]:
    """The open windows of a pinned app, the one used last first."""
    target = running.target(path)
    if not target:
        return []
    known: dict[int, bool] = {os.getpid(): False}
    explorer = os.path.basename(target) == "explorer.exe"
    found = []
    for hwnd in _all():
        if not _in_use(hwnd):
            continue
        kind = _class(hwnd)
        if explorer and kind != "CabinetWClass":            # never the desktop or the taskbar
            continue
        pid = _owner(hwnd, kind)
        if pid not in known:
            known[pid] = _is(pid, target)
        if known[pid]:
            found.append(hwnd)
    return found


def _always_on_top(hwnd) -> bool:
    return bool(_user.GetWindowLongW(hwnd, -20) & 0x00000008)


def _in_front(hwnd: int) -> bool:
    """Whether no other app's window lies over it. Our widgets don't count: one was just clicked."""
    return hwnd == next((w for w in _all() if _in_use(w) and _pid(w) != os.getpid()
                         and not _always_on_top(w)), None)


def show(path: str) -> bool:
    """Bring an open app to the front, as the taskbar does. With more windows, the
    next click shows the next one. False when there is nothing to show: start it."""
    if running.starts_more(path):
        return False
    ours = windows(path)
    if not ours:
        return False
    hwnd = ours[-1] if len(ours) > 1 and _in_front(ours[0]) else ours[0]
    if _user.IsIconic(hwnd):
        _user.ShowWindowAsync(hwnd, 9)                      # SW_RESTORE, maximised if it was
    _user.SetForegroundWindow(hwnd)
    # Windows only does that for the program that was clicked last, and doesn't always say so.
    return _user.GetForegroundWindow() == hwnd or _always_on_top(hwnd) or bring_forward(hwnd)


def foreground() -> int:
    """The window that has the keyboard now; 0 while Windows is switching."""
    return _user.GetForegroundWindow() or 0


def is_away(hwnd: int) -> bool:
    """Whether a window was closed, hidden or minimised."""
    return not _user.IsWindowVisible(hwnd) or bool(_user.IsIconic(hwnd))


def apps_of(hwnd: int, paths) -> set | None:
    """Which of these pinned apps a window belongs to. None: it is one of our own,
    or a Store app that is still coming up."""
    kind = _class(hwnd)
    pid = _owner(hwnd, kind)
    if pid == os.getpid() or kind == _HOST and pid == _pid(hwnd):
        return None
    exe = running._norm(_exe(pid) or "?")
    if os.path.basename(exe) == "explorer.exe" and kind != "CabinetWClass":     # the desktop, the taskbar
        return set()
    store = None
    found = set()
    for path in paths:
        target = running.target(path) or ""
        if target.startswith(STORE):
            store = running._store_id(pid) if store is None else store
            if store == target:
                found.add(path)
        elif target == exe:
            found.add(path)
    return found


def close(path: str) -> bool:
    """Ask every window of the app to close. False when Windows doesn't let us."""
    asked = [bool(_user.PostMessageW(hwnd, WM_CLOSE, 0, 0)) for hwnd in windows(path)]
    running.hurry()
    return any(asked) or not asked


def can_quit(path: str) -> bool:
    """Whether an app without a window may be ended. Never a part of Windows:
    its programs (PowerShell, Explorer) also run for others."""
    target = running.target(path) or ""
    windir = os.path.normcase(os.environ.get("WINDIR", r"C:\Windows")) + "\\"
    return running.is_running(path) and not target.startswith(windir)


def quit_app(path: str) -> bool:
    """End an app that runs on without a window. False when Windows doesn't let us."""
    import psutil
    target = running.target(path)
    if not target or not can_quit(path) or windows(path):   # it opened one meanwhile: that is for close()
        return True
    ours = []
    for proc in psutil.process_iter():
        try:
            if proc.pid != os.getpid() and _is(proc.pid, target):
                ours.append(proc)
        except psutil.Error:
            continue
    try:
        if ours and os.path.basename(target) == "steam.exe":        # Steam has its own way out
            subprocess.Popen([ours[0].exe(), "-shutdown"])
            return True
        ended = 0
        for proc in ours:
            try:
                proc.terminate()
                ended += 1
            except psutil.NoSuchProcess:            # it went along with the one before
                ended += 1
            except psutil.AccessDenied:
                pass
        return bool(ended) or not ours
    except (psutil.Error, OSError):
        return False
    finally:
        running.hurry()
