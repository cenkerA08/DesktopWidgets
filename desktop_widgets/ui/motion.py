"""Small Windows 11 style animations: fades, slides and smooth resizes.

Everything is skipped when Windows' "Animation effects" setting is off (or
DESKTOPWIDGETS_REDUCED_MOTION is set), so windows then simply appear and close.

Three things keep motion smooth:
- A new frame comes as often as the screen can show it, up to about 140 a second,
  and the time it took to draw one is part of that (next_frame).
- Progress comes from the real clock, not from counting frames, so a slow frame
  never stretches or stalls an animation; it just skips ahead.
- While something animates, Windows' timer runs at 1 ms. With the default ~15.6 ms
  tick, Tk timers fire after 15 or 31 ms at random, which looks like stutter.
"""
from __future__ import annotations

import os
import time
import tkinter as tk

FRAME_MS = 15                    # on a 60 Hz screen; _fine_timer() makes it fit the real one
_measured = False
_enabled: bool | None = None
dragging = False                 # a widget is being moved: what plays on its own can wait
_running = 0                     # animations in progress (for the timer resolution)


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


def _fit_screen() -> None:
    """Screens that show more than 60 pictures a second get more."""
    global FRAME_MS, _measured
    _measured = True
    try:
        import ctypes
        user, gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
        user.GetDC.restype = ctypes.c_void_p
        user.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        gdi.GetDeviceCaps.argtypes = [ctypes.c_void_p, ctypes.c_int]
        screen = user.GetDC(None)
        rate = gdi.GetDeviceCaps(screen, 116)               # VREFRESH; 0 or 1: Windows does not say
        user.ReleaseDC(None, screen)
        if rate > 65:
            FRAME_MS = max(7, 1000 // rate)
    except (AttributeError, OSError):
        pass


def next_frame(widget, frame, began: float | None = None):
    """Plan the next frame. began: when drawing this one started. A frame that
    takes long leaves some time after it, so clicks never have to wait for many."""
    if began is None:
        return widget.after(1, frame)                       # the first one: at once
    widget.update_idletasks()                               # Tk would only draw when nothing else is going on
    spent = (time.perf_counter() - began) * 1000
    return widget.after(max(1, round(max(FRAME_MS - spent, spent / 3))), frame)


def busy() -> bool:
    """Something is moving right now."""
    return _running > 0


def _fine_timer(on: bool) -> None:
    """1 ms timer resolution while at least one animation runs."""
    global _running
    if not _measured:
        _fit_screen()
    _running += 1 if on else -1
    if (on and _running == 1) or (not on and _running == 0):
        try:
            import ctypes
            winmm = ctypes.WinDLL("winmm")
            (winmm.timeBeginPeriod if on else winmm.timeEndPeriod)(1)
        except (AttributeError, OSError):
            pass


def ease_out(t: float) -> float:
    return 1 - (1 - t) ** 3


def ease_in_out(t: float) -> float:
    return 4 * t ** 3 if t < 0.5 else 1 - (-2 * t + 2) ** 3 / 2


def animate(widget, ms: int, step, done=None, ease=ease_out) -> None:
    """Call step(progress 0..1, eased) every frame for `ms`, then done()."""
    _fine_timer(True)
    start = [None]
    finished = [False]

    def stop():
        if not finished[0]:
            finished[0] = True
            _fine_timer(False)

    def tick():
        try:
            if not widget.winfo_exists():
                return stop()
        except tk.TclError:
            return stop()
        now = time.perf_counter()
        if start[0] is None:
            start[0] = now - FRAME_MS / 1000     # the first frame already shows motion
        t = min(1.0, (now - start[0]) * 1000 / max(1, ms))
        try:
            step(t, ease(t))
        except tk.TclError:
            return stop()
        if t < 1.0:
            next_frame(widget, tick, now)
        else:
            stop()
            if done:
                done()
    tick()


class Spring:
    """A value that follows its target like a soft spring (time-based).

    damping ~1 settles without overshoot; lower values bounce a little, which
    makes presses and pops feel physical rather than linear."""

    def __init__(self, value: float = 0.0, stiffness: float = 260.0, damping: float = 0.7):
        self.value = self.target = value
        self.velocity = 0.0
        self.k = stiffness
        self.c = 2 * damping * stiffness ** 0.5

    def snap(self, value: float) -> None:
        self.value = self.target = value
        self.velocity = 0.0

    def step(self, dt: float) -> bool:
        """Advance dt seconds; returns True while still moving."""
        steps = max(1, int(dt / 0.004))
        h = dt / steps
        for _ in range(steps):
            accel = self.k * (self.target - self.value) - self.c * self.velocity
            self.velocity += accel * h
            self.value += self.velocity * h
        if abs(self.target - self.value) < 0.002 and abs(self.velocity) < 0.02:
            self.snap(self.target)
            return False
        return True


def _position(win):
    """Window x, y from its geometry ("WxH+X+Y"; X/Y may be negative on other monitors)."""
    import re
    match = re.match(r"\d+x\d+\+(-?\d+)\+(-?\d+)", win.geometry())
    if match:
        return int(match.group(1)), int(match.group(2))
    return win.winfo_x(), win.winfo_y()


def glide(win, x: int, y: int, ms: int = 200, done=None) -> None:
    """Move a window smoothly to (x, y). A newer glide of the same window wins."""
    def land():
        win.geometry(f"+{x}+{y}")
        if done:
            done()
    try:
        x0, y0 = _position(win)
    except tk.TclError:
        return
    if not enabled() or (x0, y0) == (x, y):
        return land()
    token = object()
    win._motion_glide = token

    def step(t, e):
        if getattr(win, "_motion_glide", None) is token:
            win.geometry(f"+{round(x0 + (x - x0) * e)}+{round(y0 + (y - y0) * e)}")

    def finish():
        if getattr(win, "_motion_glide", None) is token:
            land()
            win.after(40, check)

    def check():
        """A window shown for the first time while it slides can be put back
        by Windows: make sure it really arrived."""
        if getattr(win, "_motion_glide", None) is token:
            win._motion_glide = None
            if _position(win) != (x, y):
                win.geometry(f"+{x}+{y}")
    animate(win, ms, step, finish, ease=ease_out)


def _alpha(win, value: float) -> None:
    """Set a window's opacity, and its drop shadow's with it."""
    win.attributes("-alpha", value)
    shadow = getattr(win, "_dw_shadow", None)
    if shadow is not None:
        shadow.set_opacity(value)


def appear(win, rise: int = 0, ms: int = 130, alpha: float = 1.0) -> None:
    """Fade a window in. Call before the window is first drawn: it starts fully
    invisible, so there is no flash. (rise is accepted for old callers; moving
    see-through windows while they fade makes them stutter.)"""
    if getattr(win, "_motion_shown", False):
        return
    win._motion_shown = True
    if not enabled():
        return
    _alpha(win, 0.0)

    def start():
        # Let the window finish building and painting while it is still invisible;
        # otherwise the content shifts into place halfway through the fade.
        try:
            win.update_idletasks()
        except tk.TclError:
            return
        animate(win, ms, lambda t, e: _alpha(win, alpha * e),
                lambda: _alpha(win, alpha))
    win.after(1, start)


def vanish(win, then=None, drop: int = 0, ms: int = 100) -> None:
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
        begin = float(win.attributes("-alpha"))
    except (tk.TclError, ValueError):
        begin = 1.0
    win.attributes("-disabled", True)        # no clicks on a window that is going away
    try:
        win.grab_release()
    except tk.TclError:
        pass
    animate(win, ms, lambda t, e: _alpha(win, begin * (1 - e)), finish,
            ease=lambda t: t * t)               # accelerate away, like Windows

