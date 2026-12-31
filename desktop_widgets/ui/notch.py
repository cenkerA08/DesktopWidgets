"""notch.py — A black pill at the top of the screen that opens up.

Closed it is a slim pill hanging from the top edge, in the middle, with the
song that plays. With the mouse on it, it opens: Add widget and Settings at
the top, and tabs below them: the music, a volume for every app, a focus
timer, a list of things to do, a shelf for files and a row of quick actions.

It is one window that never moves or changes size (layered.py); only the
picture in it does, and where that is see-through the clicks go through.
Everything Windows is asked (what plays, the app volumes) is asked on threads
of their own: the main thread only draws.
"""
from __future__ import annotations

import asyncio
import os
import threading
import time
from typing import TYPE_CHECKING

from PIL import Image, ImageChops, ImageDraw

import desktop_widgets.config as config
from desktop_widgets import theme as th
from desktop_widgets.services.screens import area_for, widget_scale
from desktop_widgets.ui import motion, scaled as tk
from desktop_widgets.ui.drawing import icon_glyph_image
from desktop_widgets.ui.layered import LayeredWindow
from desktop_widgets.ui.motion import Spring

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

PILL = (150, 28)                # closed: width, height (design units)
PLAYING_PILL = (310, 30)        # closed, while music plays: the cover, the song, bars
PEEK = (380, 80)                # saying the timer is done
OPEN_W = 470                    # open
TAB_H = 44                      # open: the row of icons at the top
TIMER_H, ACTIONS_H, SHELF_H = 92, 84, 104
TODO_ROW, TODO_ROWS = 36, 6         # tasks on view at once (the last row adds one)
TIMES = (15, 25, 45, 60)            # minutes the timer offers
MIXER_ROW = 38
ROWS = 5                        # apps in the mixer at once
ROOM = (OPEN_W + 8, TAB_H + max(ROWS * MIXER_ROW + 14, TODO_ROWS * TODO_ROW + 16) + 8)   # as large as it gets
RADIUS = 22
PAD = 18
WATCH_MS = 50
FRAME_MS = 8
OPEN_AFTER = 0.12               # seconds on it before it opens
CLOSE_AFTER = 0.45              # seconds away before it closes
SAY_LONG = {"timer": 8.0}
TABS = ("Music", "Mixer", "Timer", "Todo", "Shelf", "Actions")
TAB_ICONS = {"Music": "music", "Mixer": "volume", "Timer": "timer", "Todo": "checklist", "Shelf": "folder",
             "Actions": "grid"}
ACTIONS = (("shot", "Screenshot", "camera"), ("record", "Record", "record"), ("desktop", "Desktop", "desktop"),
           ("search", "Search", "search"), ("lock", "Lock", "lock"))
WHITE, SOFT, FAINT = "#ffffff", "#b9bbc2", "#ffffff38"
NIGHT = (8, 8, 10)              # it is black, like the notch of a phone, and melts into the top edge


def _ease(v: float) -> float:
    v = max(0.0, min(1.0, v))
    return v * v * (3 - 2 * v)


def _clock(seconds: float) -> str:
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    return (f"{hours}:" if hours else "") + f"{rest // 60:{'02' if hours else ''}}:{rest % 60:02}"


def _button_down() -> bool:
    """The left mouse button is held (something may be dragged)."""
    try:
        import ctypes
        return bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)
    except Exception:
        return False


def _copy_files(paths: list) -> None:
    """Files on the clipboard, as Explorer puts them there: paste them anywhere."""
    try:
        import struct
        import win32clipboard
        import win32con
        data = struct.pack("IiiII", 20, 0, 0, 0, 1) + ("\0".join(paths) + "\0\0").encode("utf-16-le")
        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardData(win32con.CF_HDROP, data)
        finally:
            win32clipboard.CloseClipboard()
    except Exception as exc:
        print(f"[notch] {exc}")


def _keys(*codes: int) -> None:
    import ctypes
    for vk in codes:
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
    for vk in reversed(codes):
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)


def _do_action(name: str, mgr) -> None:
    """One of the quick actions on the Actions tab."""
    import ctypes
    try:
        if name == "shot":
            os.startfile("ms-screenclip:")
        elif name == "record":
            _keys(0x5B, 0x10, ord("R"))             # Win+Shift+R: the Snipping Tool records the screen
        elif name == "desktop":
            _keys(0x5B, ord("D"))
        elif name == "search":
            getattr(mgr, "toggle_launcher", lambda: None)()
        elif name == "lock":
            ctypes.windll.user32.LockWorkStation()
    except Exception as exc:
        print(f"[notch] {exc}")


def media_command(cmd: str) -> None:
    """play_pause, next or prev, to whatever plays now (on a thread of its own)."""
    async def run():
        try:
            from desktop_widgets.widgets.media_widget import _load_winsdk
            _load_winsdk()
            from desktop_widgets.widgets import media_widget as mw
            manager = await mw.wmc.GlobalSystemMediaTransportControlsSessionManager.request_async()
            session = manager.get_current_session()
            if session is None:
                return
            await {"play_pause": session.try_toggle_play_pause_async, "next": session.try_skip_next_async,
                   "prev": session.try_skip_previous_async}[cmd]()
        except Exception as exc:
            print(f"[notch] {exc}")
    threading.Thread(target=lambda: asyncio.run(run()), daemon=True, name="notch media").start()


class _Worker:
    """One thread for the app volumes: reads them now and then, and sets them.
    The newest wish for an app wins, so dragging a slider never piles up."""

    def __init__(self) -> None:
        self.apps: list = []
        self.wanted: dict = {}          # exe -> volume, still to set
        self.mute: dict = {}            # exe -> mute, still to set
        self.awake = threading.Event()
        self.reading = False            # the mixer is open: read them every second
        self._stop = False
        threading.Thread(target=self._run, daemon=True, name="notch mixer").start()

    def _run(self) -> None:
        from desktop_widgets.services import mixer
        while not self._stop:
            try:
                wanted, self.wanted = self.wanted, {}
                mute, self.mute = self.mute, {}
                for exe, volume in wanted.items():
                    mixer.set_volume(exe, volume)
                for exe, on in mute.items():
                    mixer.set_mute(exe, on)
                if self.reading or wanted or mute:
                    self.apps = mixer.apps()
            except Exception as exc:
                print(f"[notch] {exc}")
            self.awake.wait(0.15 if self.wanted or self.mute else 1.0)
            self.awake.clear()

    def stop(self) -> None:
        self._stop = True
        self.awake.set()


class Notch:
    def __init__(self, mgr: "Manager", start: bool = True) -> None:
        self.mgr = mgr
        self.tab = "Music"
        self.hover = self.held = None
        self.drag = None                    # (exe, x0, width) while a volume is dragged
        self.saying = None                  # ("timer", None): the timer is done
        self.said_at = 0.0
        self._came = self._left = None
        self._job = self._time = None
        self._boxes: list = []              # (key, (x0, y0, x1, y1)) in design units, of what can be clicked
        self._last_song = None
        self._dot = False
        self._picture_key = None
        self._content = None
        self.w = Spring(PILL[0], 260, 0.97)
        self.h = Spring(PILL[1], 260, 1.0)
        self.seen = Spring(1.0, 220, 1.0)   # what is in it (the old fades into the new while it changes)
        self._old = None                    # what was in it before the change
        self.timer = {"length": 25 * 60, "left": 25 * 60, "ends": None}    # ends: time.time() it rings, running
        self.typing = None                  # the task being typed, on the Todo tab
        self.todo_top = 0                   # the first task on view
        self.window = LayeredWindow(mgr.root, 0, 0, 1, 1, topmost=True)
        self.win = self.window.win
        self.win.configure(cursor="hand2")
        self.win.bind("<Motion>", lambda e: self._point(e.x / self.k, e.y / self.k))
        self.win.bind("<ButtonPress-1>", lambda e: self._press(e.x / self.k, e.y / self.k))
        self.win.bind("<B1-Motion>", lambda e: self._dragging(e.x / self.k))
        self.win.bind("<ButtonRelease-1>", lambda e: self._release(e.x / self.k, e.y / self.k))
        self.win.bind("<MouseWheel>", lambda e: self._wheel(1 if e.delta > 0 else -1, e.x / self.k, e.y / self.k))
        self.win.bind("<Key>", self._key)
        if start:
            try:
                from desktop_widgets.utils import allow_dnd_from_explorer, setup_wmdrop
                for hwnd in {self.window.hwnd, self.win.winfo_id()}:
                    allow_dnd_from_explorer(hwnd)
                    setup_wmdrop(hwnd, mgr.root, self._dropped)
            except Exception as exc:
                print(f"[notch] {exc}")
        from desktop_widgets.widgets.media_widget import _MediaPoller
        self.music = _MediaPoller()
        self.mixer = _Worker() if start else None
        if start:
            self.music.start()
        self.reposition()
        self._watch_job = self.win.after(WATCH_MS, self._watch)

    # ── Where ──────────────────────────────────────────────

    @property
    def k(self) -> float:
        return tk.scale_of(self.win)

    def reposition(self) -> None:
        root = self.mgr.root
        self._area = area_for(root, root.winfo_screenwidth() // 2, 0)
        tk.set_scale(self.win, widget_scale(self._area, self.mgr.data))
        left, top, right, _bottom = self._area
        w, h = tk.px(ROOM[0] * self.k), tk.px(ROOM[1] * self.k)
        self._full = (left + (right - left - w) // 2, top, w, h)
        self.win.geometry(f"{w}x{h}+{self._full[0]}+{self._full[1]}")
        self.redraw()

    def rect(self) -> tuple:
        """Where the pill is, on the screen."""
        k, x, y, w, _h = self.k, *self._full
        pw, ph = tk.px(self._closed()[0] * k), tk.px(self._closed()[1] * k)
        return (x + (w - pw) // 2, y, pw, ph)

    @property
    def image(self) -> Image.Image:
        """The pill as it is, for the picture in Settings."""
        return self._shape(*self._closed(), self._pill_content())

    # ── What it shows ──────────────────────────────────────

    def _closed(self) -> tuple:
        track = self._track()
        return PLAYING_PILL if track.title else PILL

    def _tabs(self) -> tuple:
        return TABS

    def _tab_h(self) -> int:
        """How tall the open notch is on its tab."""
        extra = {"Timer": TIMER_H, "Actions": ACTIONS_H, "Shelf": SHELF_H}
        if self.tab in extra:
            return TAB_H + extra[self.tab]
        if self.tab == "Todo":
            return TAB_H + min(TODO_ROWS, len(self._todos()) + 1) * TODO_ROW + 16
        if self.tab not in ("Mixer",):
            return TAB_H + 136
        rows = len(self.mixer.apps) if self.mixer else 0       # the mixer
        return TAB_H + max(2, min(ROWS, rows)) * MIXER_ROW + 14

    def _size(self) -> tuple:
        if self._open():
            return OPEN_W, self._tab_h()
        if self.saying:
            return PEEK
        return self._closed()

    def _open(self) -> bool:
        return self._came is not None and self._left is None and time.perf_counter() - self._came >= OPEN_AFTER \
            or self.drag is not None or self.held is not None

    def _track(self):
        with self.music._lock:
            return self.music._track

    # ── Watching ───────────────────────────────────────────

    def _watch(self) -> None:
        self._watch_job = self.win.after(WATCH_MS, self._watch)
        try:
            self._look(time.perf_counter())
        except Exception as exc:
            print(f"[notch] {exc}")

    def _look(self, now: float) -> None:
        from desktop_widgets.ui.celebration import _fullscreen_app_in_front
        hidden = _fullscreen_app_in_front()
        if hidden != getattr(self, "_hidden", False):
            self._hidden = hidden
            self._play()
        track = self._track()
        song = (track.title, track.artist) if track.title else None
        if song != self._last_song:
            self._last_song = song
            self._redo()
        if self.saying and time.time() - self.said_at > SAY_LONG[self.saying[0]]:
            self.saying = None
            self._redo()
        if self.timer["ends"] is not None and time.time() >= self.timer["ends"]:
            self.timer.update(ends=None, left=self.timer["length"])
            self._say("timer", None)
            try:
                import winsound
                winsound.MessageBeep(winsound.MB_ICONASTERISK)
            except Exception:
                pass
        x, y = self.mgr.root.winfo_pointerxy()
        was = getattr(self, "_was_open", False)
        near = self._near(x, y)
        if near and not was and self.held is None and _button_down():
            self.tab = "Shelf"                  # something is being dragged here
        if not near:
            self._gone = False
        if near and not getattr(self, "_gone", False):
            self._came, self._left = self._came or now, None
        else:
            self._left = self._left or now
            if self._came is not None and now - self._left >= (CLOSE_AFTER if was else 0):
                self._came = None
        if self.mixer is not None:
            self.mixer.reading = self._open() and self.tab == "Mixer"
        self._was_open = self._open()
        if was and not self._open() and self.typing is not None:
            self._typed()
        if self._open() != was:
            if self._open():
                self.saying = None
                if self.mixer is not None and self.tab == "Mixer":
                    self.mixer.awake.set()
            self._redo()
        elif self._open():
            self._redo(quiet=True)          # the timer, the song's progress, the volumes
        self._paint_if_changed()

    def _near(self, x: int, y: int) -> bool:
        """The mouse is on it (or, open, close around it)."""
        if getattr(self, "_hidden", False):
            return False
        k, (fx, fy, fw, _fh) = self.k, self._full
        w, h = self.w.value * k, self.h.value * k
        margin = (14 if self._open() else 0) * k
        left = fx + (fw - w) / 2
        return left - margin <= x <= left + w + margin and fy <= y <= fy + h + margin

    def _say(self, kind: str, what) -> None:
        self.saying, self.said_at = (kind, what), time.time()
        self._redo()

    # ── Clicks ─────────────────────────────────────────────

    def _key_at(self, x: float, y: float):
        ox = (ROOM[0] - self.w.target) / 2                  # the picture's left, in the window
        for key, (x0, y0, x1, y1) in reversed(self._boxes):
            if x0 <= x - ox <= x1 and y0 <= y <= y1:
                return key
        return None

    def _point(self, x, y) -> None:
        key = self._key_at(x, y)
        if key != self.hover:
            self.hover = key
            self._redo()

    def _press(self, x, y) -> None:
        self.held = key = self._key_at(x, y)
        if isinstance(key, tuple) and key[0] == "slider":
            self.drag = key[1:]
            self._dragging(x)
        self._redo()

    def _dragging(self, x) -> None:
        if self.drag is None or self.mixer is None:
            return
        exe, x0, width = self.drag
        volume = max(0.0, min(1.0, (x - (ROOM[0] - self.w.target) / 2 - x0) / width))
        self.mixer.wanted[exe] = volume
        for app in self.mixer.apps:
            if os.path.basename(app.path).lower() == exe:
                app.volume, app.muted = volume, app.muted and volume == 0
        self.mixer.awake.set()
        self._redo()

    def _release(self, x, y) -> None:
        held, self.held, dragged, self.drag = self.held, None, self.drag, None
        if dragged is None and held is not None and held == self._key_at(x, y):
            self._click(held)
        self._redo()

    def _wheel(self, step: int, x, y) -> None:
        if self._open() and self.tab == "Todo":
            self.todo_top = max(0, self.todo_top - step)
            self._redo()
            return
        key = self._key_at(x, y)
        if isinstance(key, tuple) and key[0] in ("slider", "app") and self.mixer is not None:
            exe = key[1]
            app = next((a for a in self.mixer.apps if os.path.basename(a.path).lower() == exe), None)
            if app is not None:
                app.volume = max(0.0, min(1.0, round(app.volume * 20 + step) / 20))
                self.mixer.wanted[exe] = app.volume
                self.mixer.awake.set()
                self._redo()

    def _click(self, key) -> None:
        if key != "todo_add" and self.typing is not None:
            self._typed()
        if isinstance(key, str) and key in TAB_ICONS:
            self.tab = key
            if self.mixer is not None:
                self.mixer.reading = key == "Mixer"
                self.mixer.awake.set()
        elif key in ("add", "settings"):
            self._came, self._gone = None, True            # closed until the mouse has left it
            (self.mgr.show_add_picker if key == "add" else self.mgr.open_settings)()
        elif key in ("play_pause", "next", "prev"):
            media_command(key)
        elif isinstance(key, tuple) and key[0] == "app" and self.mixer is not None:
            app = next((a for a in self.mixer.apps if os.path.basename(a.path).lower() == key[1]), None)
            if app is not None:
                app.muted = not app.muted
                self.mixer.mute[key[1]] = app.muted
                self.mixer.awake.set()
        elif self._click_more(key):
            pass
        elif key == "pill":
            self._came = time.perf_counter() - OPEN_AFTER
        self._redo()

    # ── Drawing ────────────────────────────────────────────

    def mark_update(self) -> None:
        """A dot at Settings while a new version waits there."""
        updates = getattr(self.mgr, "updates", None)
        dot = updates is not None and updates.state in ("ready", "failed") and updates.card is None
        if dot != self._dot:
            self._dot = dot
            self._redo()

    def redraw(self) -> None:
        """Everything again, after a change of place, wallpaper or colours."""
        self.t = th.PRESETS["Dark"]         # white on black, whatever the widgets look like
        self._tints: dict = {}
        self._glyphs: dict = {}
        self._fonts: dict = {}
        self._redo()

    def _redo(self, quiet: bool = False) -> None:
        """Something changed: draw it again (quiet: only what is in it, no new size)."""
        self._dirty = True
        w, h = self._size()
        if not quiet and (self.w.target, self.h.target) != (w, h):
            self.w.target, self.h.target = w, h
            self._old = self._content
            self.seen.snap(0.0)
            self.seen.target = 1.0
        self._play()

    def _paint_if_changed(self) -> None:
        if getattr(self, "_dirty", False) and self._job is None:
            self._paint()

    def _play(self) -> None:
        if not motion.enabled():
            for spring in (self.w, self.h, self.seen):
                spring.snap(spring.target)
            self._paint()
        elif self._job is None:
            motion._fine_timer(True)
            self._time = time.perf_counter() - FRAME_MS / 1000
            self._frame()

    def _frame(self) -> None:
        now = time.perf_counter()
        passed, self._time = min(0.04, now - self._time), now
        moving = any([spring.step(passed) for spring in (self.w, self.h, self.seen)])
        self._paint()
        if moving:
            spent = (time.perf_counter() - now) * 1000
            self._job = self.win.after(max(1, round(FRAME_MS - spent)), self._frame)
        else:
            self._job = None
            motion._fine_timer(False)

    def _font(self, size: float, semi: bool = False, text: str = ""):
        from desktop_widgets.widgets.media_widget import _best_font
        key = (round(size * self.k), semi, any(ord(c) > 0x2e80 for c in text))
        if key not in self._fonts:
            self._fonts[key] = _best_font(text or "A", th.PIL_SEMI if semi else th.PIL_FONT, key[0])
        return self._fonts[key]

    def _glyph(self, name: str, size: float, colour: str) -> Image.Image:
        key = (name, round(size * self.k), colour)
        if key not in self._glyphs:
            self._glyphs[key] = icon_glyph_image(name, colour, key[1])
        return self._glyphs[key]

    def _paint(self) -> None:
        self._dirty = False
        self.window.show(self._picture(), *self._full[:2])

    def _picture(self) -> Image.Image:
        k = self.k
        out = Image.new("RGBA", (tk.px(ROOM[0] * k), tk.px(ROOM[1] * k)))
        if getattr(self, "_hidden", False):
            self._boxes = []
            return out
        w, h = self.w.value, self.h.value
        self._boxes = []
        content = self._content_for(w, h)
        body = self._shape(w, h, content)
        out.alpha_composite(body, ((out.width - body.width) // 2, 0))
        return out

    def _content_for(self, w: float, h: float) -> Image.Image:
        """What is in it, drawn for the size it is going to; faded in as it gets there."""
        k, tw, th_ = self.k, self.w.target, self.h.target
        image = Image.new("RGBA", (tk.px(tw * k), tk.px(th_ * k)))
        d = ImageDraw.Draw(image)
        if self._open():
            self._draw_open(image, d, tw, th_)
        elif self.saying:
            self._draw_saying(image, d, tw, th_)
        else:
            image = self._pill_content()
            self._boxes.append(("pill", (0, 0, tw, th_)))
        self._content = image
        seen = self.seen.value
        if seen >= 0.999 or self._old is None:
            self._old = None
            return image
        out = Image.new("RGBA", (max(image.width, self._old.width), max(image.height, self._old.height)))
        for part, alpha in ((self._old, 1 - _ease(min(1.0, seen * 2))), (image, _ease(max(0.0, seen * 1.4 - 0.4)))):
            if alpha > 0.01:
                faded = part.copy()
                faded.putalpha(faded.getchannel("A").point(lambda v, a=alpha: round(v * a)))
                out.alpha_composite(faded, ((out.width - part.width) // 2, 0))
        return out

    def _shape(self, w: float, h: float, content: Image.Image) -> Image.Image:
        """Black, hanging from the top edge: square at the top, round below. Open on a
        song, the black turns into the colour of its cover towards the bottom."""
        k = self.k
        pw, ph = max(2, tk.px(w * k)), max(2, tk.px(h * k))
        tint = self._tint() if self._open() else None
        if tint is None:
            body = Image.new("RGBA", (pw, ph), NIGHT + (250,))
        else:
            ramp = Image.linear_gradient("L").resize((1, ph))
            ramp = ramp.point(lambda v: round(255 * max(0.0, (v / 255 - 0.25) / 0.75) ** 1.3))
            body = Image.composite(Image.new("RGBA", (1, ph), tint + (250,)), Image.new("RGBA", (1, ph), NIGHT + (250,)),
                                   ramp).resize((pw, ph))
        r = min(RADIUS * k, ph / 2)
        big = Image.new("L", (pw * 3, (ph + round(r) + 2) * 3))
        ImageDraw.Draw(big).rounded_rectangle((0, 0, big.width - 1, big.height - 1), radius=r * 3, fill=255)
        shape = big.reduce(3).crop((0, round(r) + 2, pw, ph + round(r) + 2))
        ox = (pw - content.width) // 2          # clipped while it grows
        part = content.crop((max(0, -ox), 0, max(0, -ox) + min(pw, content.width), min(ph, content.height)))
        body.alpha_composite(part, (max(0, ox), 0))
        body.putalpha(ImageChops.darker(body.getchannel("A"), shape))
        return body

    def _tint(self):
        """The cover's colour, deep enough for white text on it; None without a cover."""
        art = self._track().art_img
        return None if art is None else self._colour_of(art, id(art))

    def _colour_of(self, art, key):
        """A picture's own colour, deep enough for white text on it."""
        if key not in self._tints:
            import colorsys
            small = art.convert("RGB").resize((24, 24), Image.Resampling.BOX)
            best, weight = (0.0, 0.0, 0.0), 0.0
            for r, g, b in small.getdata():
                lit = (max(r, g, b) - min(r, g, b)) / 255
                best = tuple(v + c * (lit + 0.05) for v, c in zip(best, (r, g, b)))
                weight += lit + 0.05
            hue, light, sat = colorsys.rgb_to_hls(*(v / weight / 255 for v in best))
            colour = colorsys.hls_to_rgb(hue, 0.3, min(0.55, sat))
            if len(self._tints) > 8:
                self._tints.clear()
            self._tints[key] = tuple(round(v * 255) for v in colour)
        return self._tints[key]

    # ── The pill, closed ───────────────────────────────────

    def _pill_content(self) -> Image.Image:
        k = self.k
        w, h = self._closed()
        image = Image.new("RGBA", (tk.px(w * k), tk.px(h * k)))
        d = ImageDraw.Draw(image)
        cy = h / 2 * k
        track = self._track()
        if track.title:
            side = round(20 * k)
            if track.art_img is not None:
                image.alpha_composite(self._round(track.art_img, side, 5 * k), (round(8 * k), round(cy - side / 2)))
            line = " · ".join(v for v in (track.title, track.artist) if v)
            font = self._font(12, True, line)
            d.text((36 * k, cy), self._fit(line, font, round((w - 36 - 40) * k)), fill=WHITE, anchor="lm", font=font)
            for i in range(4):                      # sound bars
                level = 0.35 + 0.65 * abs(((time.time() * (1.7 + i * 0.4)) % 2) - 1) if track.playing else 0.25
                x = image.width - round((14 + (3 - i) * 4.5) * k)
                bar = 11 * k * level
                d.rounded_rectangle((x, cy - bar / 2, x + 2.5 * k, cy + bar / 2), radius=1.2 * k,
                                    fill=WHITE if track.playing else SOFT)
        if self._dot:
            r = 2.5 * k
            d.ellipse((image.width / 2 - r, image.height - 5 * k - r, image.width / 2 + r, image.height - 5 * k + r),
                      fill=self.t.accent)
        return image

    def _accent(self, track) -> str:
        from desktop_widgets.widgets.media_widget import _song_accent
        return _song_accent(track.art_img, self.t)

    @staticmethod
    def _round(art: Image.Image, side: int, r: float) -> Image.Image:
        picture = art.convert("RGBA").resize((side * 2, side * 2), Image.Resampling.LANCZOS)
        mask = Image.new("L", picture.size)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, side * 2 - 1, side * 2 - 1), radius=r * 2, fill=255)
        picture.putalpha(mask)
        return picture.resize((side, side), Image.Resampling.LANCZOS)

    # ── Saying what came in ────────────────────────────────

    def _draw_saying(self, image, d, w, h) -> None:
        """The timer is done."""
        k = self.k
        glyph = self._glyph("timer", 22, WHITE)
        image.alpha_composite(glyph, (round(PAD * k), round(h / 2 * k - glyph.height / 2)))
        d.text(((PAD + 36) * k, (h / 2 - 9) * k), "Time's up", fill=WHITE, anchor="lm", font=self._font(15, True))
        d.text(((PAD + 36) * k, (h / 2 + 11) * k), f"{self.timer['length'] // 60} minutes of focus done",
               fill="#dcdde2", anchor="lm", font=self._font(13))
        self._boxes.append(("Timer", (0, 0, w, h)))

    @staticmethod
    def _fit(text: str, font, room: int) -> str:
        from desktop_widgets.widgets.media_widget import _truncate
        return _truncate(" ".join((text or "").split()), font, max(10, room))

    # ── Open ───────────────────────────────────────────────

    def _button(self, image, d, key, cx, cy, glyph_name, r=15, filled=None, colour=None, size=None) -> None:
        """A glyph to click; a soft round light behind it under the mouse (or always: filled)."""
        k = self.k
        lit = self.hover == key or self.held == key
        if filled or lit:
            d.ellipse((cx * k - r * k, cy * k - r * k, cx * k + r * k, cy * k + r * k),
                      fill=filled or ("#ffffff2e" if self.held == key else "#ffffff1c"))
        glyph = self._glyph(glyph_name, size or (14 if r >= 14 else 12), colour or WHITE)
        image.alpha_composite(glyph, (round(cx * k - glyph.width / 2), round(cy * k - glyph.height / 2)))
        self._boxes.append((key, (cx - r, cy - r, cx + r, cy + r)))

    def _draw_open(self, image, d, w, h) -> None:
        k = self.k
        top = 8
        cy, x = top + 16, PAD + 2
        for name in self._tabs():               # the tabs, as icons, left
            on = name == self.tab
            if on:
                d.rounded_rectangle(((x - 4) * k, (cy - 14) * k, (x + 32) * k, (cy + 14) * k), radius=14 * k, fill="#ffffff26")
            self._button(image, d, name, x + 14, cy, TAB_ICONS[name], r=14, colour=WHITE if on else SOFT, size=13)
            x += 40
        self._button(image, d, "settings", w - PAD - 12, cy, "settings", r=14, colour=SOFT, size=13)
        if self._dot:
            r = 3.5 * k
            d.ellipse(((w - PAD - 3) * k - r, (cy - 9) * k - r, (w - PAD - 3) * k + r, (cy - 9) * k + r), fill=self.t.accent)
        self._button(image, d, "add", w - PAD - 12 - 36, cy, "add", r=14, colour=SOFT, size=13)
        body = top + TAB_H
        {"Music": self._draw_music, "Mixer": self._draw_mixer,
         "Timer": self._draw_timer, "Todo": self._draw_todo, "Shelf": self._draw_shelf,
         "Actions": self._draw_actions}.get(self.tab, self._draw_music)(image, d, w, body, h - 10)

    def _dots(self, d, value: str, right: float, top: float, pitch: float, dim="#ffffff12") -> float:
        """Digits made of dots, like the Dots clock, ending at `right`; their left edge."""
        from desktop_widgets.widgets.today_widget import dot_digits
        k = self.k
        dots, pitch = dot_digits(value, 400, pitch)
        cols = max((c for c, _r, _on in dots), default=0) + 1
        left = right - cols * pitch
        rr = pitch * 0.36 * k
        for c, row, on in dots:
            cx, cy = (left + (c + 0.5) * pitch) * k, (top + (row + 0.5) * pitch) * k
            d.ellipse((cx - rr, cy - rr, cx + rr, cy + rr), fill=WHITE if on else dim)
        return left

    # ── Timer ──────────────────────────────────────────────

    def _time_left(self) -> float:
        t = self.timer
        return max(0.0, t["ends"] - time.time()) if t["ends"] is not None else t["left"]

    def _draw_timer(self, image, d, w, top, bottom) -> None:
        k, t = self.k, self.timer
        running = t["ends"] is not None
        left = self._time_left()
        value = f"{int(left // 60):02d}:{int(left % 60):02d}"
        self._dots(d, value, PAD + 150, top + 12, 5.8)
        state = "Focus" if running else ("Paused" if left < t["length"] else f"{t['length'] // 60} minute focus")
        d.text((PAD * k, (top + 70) * k), state, fill=SOFT, anchor="lm", font=self._font(12))
        cy = top + 34
        if not running and left >= t["length"]:
            x = w - PAD - 78 - len(TIMES) * 40
            for minutes in TIMES:
                key = ("minutes", minutes)
                on = t["length"] == minutes * 60
                lit = self.hover == key
                r = 16
                if on or lit:
                    d.ellipse(((x - r) * k, (cy - r) * k, (x + r) * k, (cy + r) * k),
                              fill="#ffffff38" if on else "#ffffff1c")
                d.text((x * k, cy * k), str(minutes), fill=WHITE if on else SOFT, anchor="mm", font=self._font(13, True))
                self._boxes.append((key, (x - r, cy - r, x + r, cy + r)))
                x += 40
        else:
            self._button(image, d, "timer_stop", w - PAD - 74, cy, "stop", r=18, size=14)
        self._button(image, d, "timer_go", w - PAD - 22, cy, "pause" if running else "play", r=22,
                     filled="#ffffff" if self.hover != "timer_go" else "#e6e7ea", colour="#111114", size=16)

    def _click_more(self, key) -> bool:
        """The new tabs' clicks; False when it is none of theirs."""
        t = self.timer
        if isinstance(key, tuple) and key[0] == "minutes":
            t.update(length=key[1] * 60, left=key[1] * 60, ends=None)
        elif key == "timer_go":
            if t["ends"] is None:
                t["ends"] = time.time() + (t["left"] or t["length"])
            else:
                t.update(left=self._time_left(), ends=None)
        elif key == "timer_stop":
            t.update(left=t["length"], ends=None)
        elif key == "todo_add":
            if self.typing is None:
                self.typing = ""
                self.win.focus_force()
        elif isinstance(key, tuple) and key[0] in ("todo", "todo_line"):
            todos = self._todos()
            if key[1] < len(todos):
                todos[key[1]]["done"] = not todos[key[1]]["done"]
                self._save()
        elif isinstance(key, tuple) and key[0] == "todo_del":
            todos = self._todos()
            if key[1] < len(todos):
                del todos[key[1]]
                self.todo_top = max(0, min(self.todo_top, len(todos) - TODO_ROWS + 1))
                self._save()
        elif key == "todo_clear":
            self._notch_data()["todos"] = [x for x in self._todos() if not x["done"]]
            self.todo_top = 0
            self._save()
        elif isinstance(key, tuple) and key[0] == "file":
            try:
                os.startfile(key[1])
            except OSError:
                pass
        elif isinstance(key, tuple) and key[0] == "file_copy":
            _copy_files([key[1]])
        elif isinstance(key, tuple) and key[0] == "file_del":
            shelf = self._shelf()
            if key[1] in shelf:
                shelf.remove(key[1])
                self._save()
        elif key == "shelf_clear":
            self._notch_data()["shelf"] = []
            self._save()
        elif isinstance(key, tuple) and key[0] == "do":
            self._came, self._gone = None, True             # out of the way first (and out of the screenshot)
            self._paint_now()
            self.win.after(250, lambda: _do_action(key[1], self.mgr))
        else:
            return False
        return True

    def _paint_now(self) -> None:
        for spring in (self.w, self.h, self.seen):
            spring.snap(spring.target)
        self._redo()
        w, h = self._size()
        self.w.snap(w)
        self.h.snap(h)
        self._paint()

    # ── To-dos ─────────────────────────────────────────────

    def _notch_data(self) -> dict:
        return self.mgr.data.setdefault("notch", {})

    def _todos(self) -> list:
        return self._notch_data().setdefault("todos", [])

    def _save(self) -> None:
        try:
            config.save(self.mgr.data)
        except Exception as exc:
            print(f"[notch] {exc}")

    def _typed(self) -> None:
        """The task being typed goes on the list (nothing, when it is empty)."""
        text, self.typing = (self.typing or "").strip(), None
        if text:
            self._todos().append({"text": text[:120], "done": False})
            self.todo_top = max(0, len(self._todos()) - TODO_ROWS + 1)
            self._save()
        self._redo()

    def _key(self, event) -> None:
        if self.typing is None:
            return
        if event.keysym in ("Return", "KP_Enter"):
            self._typed()
            self.typing = ""                    # ready for the next one
        elif event.keysym == "Escape":
            self.typing = None
        elif event.keysym == "BackSpace":
            self.typing = self.typing[:-1]
        elif event.char and event.char.isprintable() and len(self.typing) < 120:
            self.typing += event.char
        self._redo()

    def _draw_todo(self, image, d, w, top, bottom) -> None:
        k = self.k
        todos = self._todos()
        self.todo_top = max(0, min(self.todo_top, len(todos) - TODO_ROWS + 1))
        shown = todos[self.todo_top:self.todo_top + TODO_ROWS - 1]
        row = TODO_ROW
        for i, todo in enumerate(shown):
            n = self.todo_top + i
            cy = top + row * (i + 0.5)
            self._boxes.append((("todo_line", n), (PAD - 6, cy - row / 2, w - PAD + 6, cy + row / 2)))
            r = 8
            if todo["done"]:
                d.ellipse(((PAD + 10 - r) * k, (cy - r) * k, (PAD + 10 + r) * k, (cy + r) * k), fill=WHITE)
                glyph = self._glyph("check", 10, "#111114")
                image.alpha_composite(glyph, (round((PAD + 10) * k - glyph.width / 2), round(cy * k - glyph.height / 2)))
            else:
                d.ellipse(((PAD + 10 - r) * k, (cy - r) * k, (PAD + 10 + r) * k, (cy + r) * k),
                          outline=WHITE if self.hover == ("todo", n) else SOFT, width=max(1, round(1.5 * k)))
            self._boxes.append((("todo", n), (PAD - 4, cy - row / 2, PAD + 26, cy + row / 2)))
            font = self._font(14, False, todo["text"])
            text = self._fit(todo["text"], font, round((w - PAD * 2 - 72) * k))
            d.text(((PAD + 30) * k, cy * k), text, fill=SOFT if todo["done"] else WHITE, anchor="lm", font=font)
            if todo["done"]:
                length = font.getlength(text)
                d.line(((PAD + 30) * k, cy * k, (PAD + 30) * k + length, cy * k), fill=SOFT, width=max(1, round(k)))
            if self.hover in (("todo_del", n), ("todo_line", n)):
                self._button(image, d, ("todo_del", n), w - PAD - 10, cy, "close", r=12, colour=SOFT, size=10)
            else:
                self._boxes.append((("todo_del", n), (w - PAD - 22, cy - 12, w - PAD + 2, cy + 12)))
        cy = top + row * (len(shown) + 0.5)
        typing = self.typing is not None
        if typing:
            d.rounded_rectangle(((PAD - 6) * k, (cy - 15) * k, (w - PAD + 6) * k, (cy + 15) * k), radius=10 * k,
                                fill="#ffffff1c")
            font = self._font(14, False, self.typing or "A")
            shown_text = self.typing[-60:]
            d.text(((PAD + 4) * k, cy * k), shown_text or "", fill=WHITE, anchor="lm", font=font)
            if not shown_text:
                d.text(((PAD + 4) * k, cy * k), "Type a task, Enter to add", fill=SOFT, anchor="lm", font=font)
            if int(time.time() * 2) % 2 == 0:
                cx = (PAD + 5) * k + (font.getlength(shown_text) if shown_text else 0)
                d.line((cx, (cy - 9) * k, cx, (cy + 9) * k), fill=WHITE, width=max(1, round(1.4 * k)))
        else:
            lit = self.hover == "todo_add"
            glyph = self._glyph("add", 12, WHITE if lit else SOFT)
            image.alpha_composite(glyph, (round((PAD + 10) * k - glyph.width / 2), round(cy * k - glyph.height / 2)))
            d.text(((PAD + 30) * k, cy * k), "Add a task", fill=WHITE if lit else SOFT, anchor="lm", font=self._font(14))
        self._boxes.append(("todo_add", (PAD - 6, cy - row / 2, w - PAD - 90 if not typing else w - PAD + 6, cy + row / 2)))
        if not typing and any(x["done"] for x in todos):
            lit = self.hover == "todo_clear"
            d.text(((w - PAD) * k, cy * k), "Clear done", fill=WHITE if lit else SOFT, anchor="rm", font=self._font(12))
            self._boxes.append(("todo_clear", (w - PAD - 80, cy - 12, w - PAD, cy + 12)))

    # ── Shelf ──────────────────────────────────────────────

    def _shelf(self) -> list:
        shelf = self._notch_data().setdefault("shelf", [])
        shelf[:] = [p for p in shelf if os.path.exists(p)]
        return shelf

    def _dropped(self, paths: list) -> None:
        shelf = self._shelf()
        for path in paths:
            if path not in shelf:
                shelf.append(path)
        del shelf[:-12]
        self.tab = "Shelf"
        self._came, self._left = self._came or time.perf_counter() - OPEN_AFTER, None
        self._save()
        self._redo()

    def _draw_shelf(self, image, d, w, top, bottom) -> None:
        from desktop_widgets.ui import tiles
        k = self.k
        shelf = self._shelf()
        if not shelf:
            glyph = self._glyph("folder", 22, SOFT)
            image.alpha_composite(glyph, (round(w / 2 * k - glyph.width / 2), round((top + 22) * k)))
            d.text((w / 2 * k, (top + 64) * k), "Drag files here to keep them close", fill=SOFT, anchor="mm",
                   font=self._font(13))
            return
        tile, gap = 66, 8
        on_view = int((w - PAD * 2 + gap) // (tile + gap))
        for i, path in enumerate(shelf[-on_view:]):
            x0 = PAD + i * (tile + gap)
            y0 = top + 4
            key = ("file", path)
            lit = self.hover in (key, ("file_copy", path), ("file_del", path))
            if lit:
                d.rounded_rectangle((x0 * k, y0 * k, (x0 + tile) * k, (y0 + 86) * k), radius=12 * k, fill="#ffffff1c")
            side = round(40 * k)
            name = os.path.basename(path.rstrip("\\/")) or path
            try:
                icon = tiles.icon_image({"path": path, "name": name}, side, self.t.accent)
            except Exception:
                icon = tiles.letter_icon(name, side, self.t.accent)
            image.alpha_composite(icon, (round((x0 + tile / 2) * k - side / 2), round((y0 + 10) * k)))
            font = self._font(11, False, name)
            d.text(((x0 + tile / 2) * k, (y0 + 64) * k), self._fit(name, font, round((tile - 6) * k)), fill=WHITE,
                   anchor="mm", font=font)
            self._boxes.append((key, (x0, y0, x0 + tile, y0 + 86)))
            if lit:
                self._button(image, d, ("file_copy", path), x0 + 11, y0 + 11, "copy", r=10, filled="#000000aa", size=9)
                self._button(image, d, ("file_del", path), x0 + tile - 11, y0 + 11, "close", r=10, filled="#000000aa",
                             size=9)
        lit = self.hover == "shelf_clear"
        d.text(((w - PAD) * k, (bottom - 2) * k), "Clear", fill=WHITE if lit else SOFT, anchor="rs", font=self._font(12))
        self._boxes.append(("shelf_clear", (w - PAD - 44, bottom - 18, w - PAD, bottom)))

    # ── Actions ────────────────────────────────────────────

    def _draw_actions(self, image, d, w, top, bottom) -> None:
        k = self.k
        gap = 10
        bw = (w - PAD * 2 - gap * (len(ACTIONS) - 1)) / len(ACTIONS)
        for i, (name, label, glyph_name) in enumerate(ACTIONS):
            x0 = PAD + i * (bw + gap)
            y0, y1 = top + 4, top + 70
            key = ("do", name)
            lit = self.hover == key or self.held == key
            d.rounded_rectangle((x0 * k, y0 * k, (x0 + bw) * k, y1 * k), radius=16 * k,
                                fill="#ffffff38" if lit else "#ffffff1c")
            glyph = self._glyph(glyph_name, 18, WHITE)
            image.alpha_composite(glyph, (round((x0 + bw / 2) * k - glyph.width / 2), round((y0 + 24) * k - glyph.height / 2)))
            d.text(((x0 + bw / 2) * k, (y0 + 50) * k), label, fill=WHITE, anchor="mm", font=self._font(12))
            self._boxes.append((key, (x0, y0, x0 + bw, y1)))

    def _draw_music(self, image, d, w, top, bottom) -> None:
        k = self.k
        track = self._track()
        if not track.title:
            glyph = self._glyph("music", 22, SOFT)
            image.alpha_composite(glyph, (round(w / 2 * k - glyph.width / 2), round(((top + bottom) / 2 - 22) * k)))
            d.text((w / 2 * k, ((top + bottom) / 2 + 14) * k), "Nothing is playing", fill=SOFT, anchor="mm", font=self._font(13))
            return
        side, y = 78, top + 4
        if track.art_img is not None:
            image.alpha_composite(self._round(track.art_img, round(side * k), 12 * k), (round(PAD * k), round(y * k)))
        else:
            d.rounded_rectangle((PAD * k, y * k, (PAD + side) * k, (y + side) * k), radius=12 * k, fill="#ffffff1c")
            glyph = self._glyph("music", 24, SOFT)
            image.alpha_composite(glyph, (round((PAD + side / 2) * k - glyph.width / 2), round((y + side / 2) * k - glyph.height / 2)))
        tx = PAD + side + 18
        controls = w - PAD - 132
        room = round((controls - tx - 8) * k)
        d.text((tx * k, (y + side / 2 - 3) * k), self._fit(track.title, self._font(18, True, track.title), room),
               fill=WHITE, anchor="ls", font=self._font(18, True, track.title))
        d.text((tx * k, (y + side / 2 + 4) * k), self._fit(track.artist, self._font(14, False, track.artist), room),
               fill=SOFT, anchor="lt", font=self._font(14, False, track.artist))
        mid = y + side / 2
        self._button(image, d, "prev", w - PAD - 108, mid, "prev", r=17, size=15)
        self._button(image, d, "play_pause", w - PAD - 62, mid, "pause" if track.playing else "play", r=20, size=19)
        self._button(image, d, "next", w - PAD - 16, mid, "next", r=17, size=15)
        y = top + side + 30                     # how far it is
        if track.duration > 0:
            at = min(track.duration, track.pos_secs + (time.time() - track.pos_time if track.playing else 0))
            part = max(0.0, min(1.0, at / track.duration))
            font = self._font(12)
            d.text((PAD * k, y * k), _clock(at), fill=SOFT, anchor="lm", font=font)
            d.text(((w - PAD) * k, y * k), _clock(track.duration), fill=SOFT, anchor="rm", font=font)
            x0, x1 = PAD + 44, w - PAD - 44
            d.rounded_rectangle((x0 * k, (y - 2) * k, x1 * k, (y + 2) * k), radius=2 * k, fill=FAINT)
            d.rounded_rectangle((x0 * k, (y - 2) * k, max(x0, x0 + (x1 - x0) * part) * k, (y + 2) * k), radius=2 * k, fill=WHITE)

    def _draw_mixer(self, image, d, w, top, bottom) -> None:
        k = self.k
        apps = self.mixer.apps if self.mixer else []
        if not apps:
            d.text((w / 2 * k, (top + bottom) / 2 * k), "No app is playing sound", fill=SOFT, anchor="mm", font=self._font(13))
            return
        from desktop_widgets.ui.tiles import icon_image
        row = MIXER_ROW
        for i, app in enumerate(apps[:ROWS]):
            cy = top + row * (i + 0.5)
            exe = os.path.basename(app.path).lower()
            side = round(22 * k)
            try:
                icon = icon_image({"path": app.path, "name": app.name}, side, self.t.accent)
            except Exception:
                icon = None
            if icon is not None:
                if app.muted:
                    icon = icon.copy()
                    icon.putalpha(icon.getchannel("A").point(lambda v: v // 3))
                image.alpha_composite(icon, (round(PAD * k), round(cy * k - icon.height / 2)))
            self._boxes.append((("app", exe), (PAD - 4, cy - row / 2, PAD + 26, cy + row / 2)))
            d.text(((PAD + 34) * k, cy * k), self._fit(app.name, self._font(13), round(104 * k)),
                   fill=SOFT if app.muted else WHITE, anchor="lm", font=self._font(13))
            x0, x1 = PAD + 150, w - PAD - 44
            level = 0 if app.muted else max(0.0, min(1.0, app.volume or 0.0))
            d.rounded_rectangle((x0 * k, (cy - 2.5) * k, x1 * k, (cy + 2.5) * k), radius=2.5 * k, fill=FAINT)
            d.rounded_rectangle((x0 * k, (cy - 2.5) * k, (x0 + (x1 - x0) * level) * k, (cy + 2.5) * k), radius=2.5 * k,
                                fill=WHITE)
            knob = x0 + (x1 - x0) * level
            r = (7.5 if self.hover == ("slider", exe, x0, x1 - x0) or (self.drag and self.drag[0] == exe) else 6) * k
            d.ellipse((knob * k - r, cy * k - r, knob * k + r, cy * k + r), fill=WHITE)
            d.text(((w - PAD) * k, cy * k), "Muted" if app.muted else f"{round(app.volume * 100)}", fill=SOFT,
                   anchor="rm", font=self._font(12))
            self._boxes.append((("slider", exe, x0, x1 - x0), (x0 - 8, cy - row / 2, x1 + 8, cy + row / 2)))

    def destroy(self) -> None:
        try:
            self.music._running = False
            getattr(self.mixer, "stop", lambda: None)()
            for job in (self._watch_job, self._job):
                if job is not None:
                    self.win.after_cancel(job)
            if self._job is not None:
                motion._fine_timer(False)
            self.window.destroy()
        except tk.TclError:
            pass

