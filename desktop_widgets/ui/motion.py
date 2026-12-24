"""Small Windows 11 style animations: fade + slight rise in, fade out.

Everything is skipped when Windows' "Animation effects" setting is off (or
DESKTOPWIDGETS_REDUCED_MOTION is set), so windows then simply appear and close.
"""
from __future__ import annotations

import os
import tkinter as tk

FRAME_MS = 15
_enabled: bool | None = None


def enabled() -> bool:
    global _enabled
    if os.environ.get("DESKTOPWIDGETS_REDUCED_MOTION"):
        return False
    if _enabled is None:
        _enabled = True
        try:
            import ctypes
            value = ctypes.c_int(1)
            SPI_GETCLIENTAREAANIMATION = 0x1042
            if ctypes.windll.user32.SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0,
                                                          ctypes.byref(value), 0):
                _enabled = bool(value.value)
        except (AttributeError, OSError):
            pass
    return _enabled


def ease_out(t: float) -> float:
    return 1 - (1 - t) ** 3


def animate(widget, ms: int, step, done=None) -> None:
    """Call step(progress 0..1, eased) every frame for `ms`, then done()."""
    frames = max(1, ms // FRAME_MS)

    def tick(i=1):
        try:
            if not widget.winfo_exists():
                return
        except tk.TclError:
            return
        t = i / frames
        try:
            step(t, ease_out(t))
        except tk.TclError:
            return
        if i < frames:
            widget.after(FRAME_MS, lambda: tick(i + 1))
        elif done:
            done()
    tick()


def _position(win):
    """Window x, y from its geometry ("WxH+X+Y"; X/Y may be negative on other monitors)."""
    import re
    match = re.match(r"\d+x\d+\+(-?\d+)\+(-?\d+)", win.geometry())
    if match:
        return int(match.group(1)), int(match.group(2))
    return win.winfo_x(), win.winfo_y()


def appear(win, rise: int = 0, ms: int = 220, alpha: float = 1.0) -> None:
    """Fade a window in. Call before the window is first drawn: it starts fully
    invisible, so there is no flash. (rise is accepted for old callers; the window
    no longer moves, which made see-through windows stutter.)"""
    if getattr(win, "_motion_shown", False):
        return
    win._motion_shown = True
    if not enabled():
        return
    win.attributes("-alpha", 0.0)
    def step(t, e):
        win.attributes("-alpha", alpha * e)
    # Start one frame later, so the first paint happens fully invisible.
    win.after(FRAME_MS, lambda: animate(win, ms, step, lambda: win.attributes("-alpha", alpha)))


def vanish(win, then=None, drop: int = 0, ms: int = 170) -> None:
    """Fade a window out, then destroy it and call then()."""
    def finish():
        try:
            win.destroy()
        except tk.TclError:
            pass
        if then:
            then()
    try:
        if not win.winfo_exists():
            return finish()
    except tk.TclError:
        return finish()
    if getattr(win, "_motion_closing", False):
        return                                # already fading out
    if not enabled():
        return finish()
    win._motion_closing = True
    try:
        start = float(win.attributes("-alpha"))
    except (tk.TclError, ValueError):
        start = 1.0
    win.attributes("-disabled", True)        # no clicks on a window that is going away
    try:
        win.grab_release()
    except tk.TclError:
        pass
    def step(t, e):
        win.attributes("-alpha", start * (1 - t) ** 1.5)
    animate(win, ms, step, finish)


def resize_height(win, canvas, h0: int, h1: int, ms: int = 150, done=None) -> None:
    """Grow or shrink a window's height smoothly (content stays as drawn)."""
    if not enabled() or h0 == h1:
        win.geometry(f"{win.winfo_width()}x{h1}")
        canvas.config(height=h1)
        if done:
            done()
        return
    width = int(win.geometry().split("x")[0])
    canvas.config(height=max(h0, h1))         # draw area covers the whole animation
    def step(t, e):
        win.geometry(f"{width}x{round(h0 + (h1 - h0) * e)}")
    def finish():
        win.geometry(f"{width}x{h1}")
        canvas.config(height=h1)
        if done:
            done()
    animate(win, ms, step, finish)
