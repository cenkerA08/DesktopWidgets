"""startup.py — A quick start at sign-in.

Task Scheduler runs its programs at "below normal" priority with slow disk
access, unless the task says otherwise. Tasks made by older versions didn't,
and also waited three seconds first.
"""
from __future__ import annotations

import ctypes
import subprocess
import sys
import threading
import time

_BELOW_NORMAL, _IDLE, _NORMAL = 0x4000, 0x40, 0x20


def run_at_full_speed() -> bool:
    """Back to normal speed when Windows started us slowed down."""
    try:
        kernel, me = ctypes.WinDLL("kernel32"), ctypes.c_void_p(-1)
        kernel.GetPriorityClass.argtypes = [ctypes.c_void_p]
        kernel.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        if kernel.GetPriorityClass(me) not in (_BELOW_NORMAL, _IDLE):
            return False
        kernel.SetPriorityClass(me, _NORMAL)
        normal = ctypes.c_ulong(2)
        ctypes.WinDLL("ntdll").NtSetInformationProcess(me, 33, ctypes.byref(normal), 4)     # disk access
        normal = ctypes.c_ulong(5)
        kernel.SetProcessInformation(me, 0, ctypes.byref(normal), 4)                        # memory
        return True
    except (AttributeError, OSError):
        return False


def wait_for_desktop(seconds: float = 5.0) -> None:
    """Right after sign-in the desktop itself may not be there yet."""
    try:
        there = ctypes.WinDLL("user32").GetShellWindow
        there.restype = ctypes.c_void_p
        end = time.monotonic() + seconds
        while not there() and time.monotonic() < end:
            time.sleep(0.05)
    except (AttributeError, OSError):
        pass


def needs_renewal(task_xml: str, exe_path: str) -> bool:
    """Is this our own sign-in task for this program, from an older version?"""
    return (exe_path.lower() in task_xml.lower()
            and ("<Priority>7</Priority>" in task_xml or "<Delay>" in task_xml))


def renew_task() -> None:
    """Replace an old, slow sign-in task, in the background. Never adds one."""
    if not getattr(sys, "frozen", False):
        return

    def run():
        try:
            found = subprocess.run(["schtasks", "/Query", "/TN", "DesktopWidget", "/XML"], capture_output=True,
                                   text=True, errors="replace", creationflags=0x08000000)
            if found.returncode == 0 and needs_renewal(found.stdout, sys.executable):
                from desktop_widgets.utils import create_task
                create_task(sys.executable)
        except OSError:
            pass
    threading.Thread(target=run, daemon=True, name="renew-task").start()
