"""
manager.py — The application orchestrator.
Creates and keeps track of every widget, moves neighbours aside, and opens the
menus and screens.
"""
from __future__ import annotations
import ctypes, os, threading, time
import tkinter as tk

import desktop_widgets.config as config
import desktop_widgets.theme as th
from desktop_widgets.services import app_windows, arrange, running
from desktop_widgets.services.screens import area_for, area_scale, clamp, widget_scale, work_areas
from desktop_widgets.theme import MARGIN
from desktop_widgets.utils import ask_string, ask_confirm, launch_app
from desktop_widgets.widgets.group_widget import GroupWidget
from desktop_widgets.widgets.dock_widget import DockWidget
from desktop_widgets.widgets.piles_widget import PilesWidget
from desktop_widgets.widgets.stack_widget import StackWidget
from desktop_widgets.widgets.statsplus_widget import StatsPlusWidget
from desktop_widgets.widgets.notes_widget import NotesWidget
from desktop_widgets.widgets.docs_widget import DocsWidget
from desktop_widgets.widgets.media_widget import MediaWidget
from desktop_widgets.widgets.steam_card_widgets import AwardsWidget, PlaytimeWidget
from desktop_widgets.widgets.steam_widget import SteamWidget
from desktop_widgets.widgets.today_widget import TodayWidget
from desktop_widgets.ui import glass, motion
from desktop_widgets.ui.context_menu import ContextMenu
from desktop_widgets.services.updates import Updates
from desktop_widgets.ui.settings_screen import SettingsScreen
from desktop_widgets.ui.tray_bar import TrayBar

try:
    from tkinterdnd2 import TkinterDnD
    DND_OK = True
except ImportError:
    DND_OK = False

try:
    import pystray
    from PIL import Image
    TRAY_OK = True
except ImportError:
    TRAY_OK = False

# Widgets there is one of: their block in the data, and what draws them.
SINGLES = {"statsplus": StatsPlusWidget, "notes": NotesWidget, "media": MediaWidget, "steam": SteamWidget,
           "steam_awards": AwardsWidget, "steam_time": PlaytimeWidget, "today": TodayWidget}
STEAM = {"games": "steam", "achievements": "steam_awards", "playtime": "steam_time"}   # its types: one of each
LOOK_MS = 3000          # how often the wallpaper and Windows' light/dark setting are checked
SEVERAL = ("tabs", "piles")         # types with several groups of apps in one widget


class Manager:
    def __init__(self) -> None:
        self.data = config.load()
        th.apply_sizes(self.data)
        from desktop_widgets.services.apps import repair_missing_shortcuts
        if repair_missing_shortcuts(self.data):     # game shortcuts deleted from the desktop
            for group in self.data["groups"]:
                for app in group["apps"]:
                    if app.get("launch"):
                        config.URL_APPS[app["path"]] = {"launch": app["launch"],
                                                        "icon_path": app.get("icon_path")}
            config.save(self.data)
        self.wins:       dict[int, GroupWidget] = {}
        self.stack_wins: dict[int, StackWidget] = {}
        self.docs_wins:  dict[int, DocsWidget]  = {}
        self.statsplus_win: StatsPlusWidget | None = None
        self.notes_win:     NotesWidget | None     = None
        self.media_win:     MediaWidget | None     = None
        self.steam_win:     SteamWidget | None     = None
        self.steam_awards_win: AwardsWidget | None = None
        self.steam_time_win: PlaytimeWidget | None = None
        self.today_win:     TodayWidget | None     = None
        self.settings_screen: SettingsScreen | None = None
        self._made_way: dict = {}               # widget -> [where it was, where it went for the dock]
        self._size_spots: dict = {}             # the arrangement at each widget size tried
        self.tray = None
        self.tray_bar: TrayBar | None = None
        self._add_picker: tk.Toplevel | None = None
        self._editor = None
        self.write_screen = None                # Send feedback, while it is open
        self.practice = None                    # the card of the first start

        # Root window (invisible)
        self.root = TkinterDnD.Tk() if DND_OK else tk.Tk()
        self.root.withdraw()
        if TRAY_OK:
            from desktop_widgets.ui.tray import icon_path
            try:
                self.root.iconbitmap(default=str(icon_path()))      # for windows with a title bar
            except tk.TclError:
                pass
        th.init_fonts(self.root)
        self._read_wallpaper()

        self._create_all()
        self.updates = Updates(self)
        self.tray_bar = TrayBar(self)
        self.updates.watch(self.tray_bar.mark_update)
        self.root.update_idletasks()            # windows exist now, still invisible
        self._tidy_after_update()

        # System tray icon
        if TRAY_OK:
            threading.Thread(target=self._tray_loop, daemon=True).start()

        # Quick launcher on a system-wide shortcut
        from desktop_widgets.services.hotkey import Hotkey, DEFAULT
        self.launcher = None
        self.hotkey = Hotkey(self.root, self.toggle_launcher)
        self.hotkey.set(self.data.setdefault("launcher_hotkey", DEFAULT))
        self._screen_areas = work_areas(self.root)
        self.root.after(2000, self._check_screens)
        self._shown_theme = config.get_theme(self.data).bg
        self.root.after(LOOK_MS, self._check_look)

    # ── Screens, wallpaper and theme ───────────────────────

    def widget_scale(self, area) -> float:
        return widget_scale(area, self.data)

    def set_widget_size(self, size: float) -> bool:
        """All widgets smaller or larger; their arrangement grows along. False
        (and nothing changes) when larger ones don't fit on the desktop."""
        def spots():
            return {w: (w._home_block().get("x"), w._home_block().get("y")) for w in self.all_widgets()}
        def put_back(known):
            for w, (x, y) in known.items():
                w._home_block().update(x=x, y=y)
            self._go_home()
        old, start = self.data.get("widget_size", 1.0), spots()
        if start != self._size_spots.get("last"):       # something moved since: start over
            self._size_spots = {}
        self._size_spots[old] = start
        areas = set(self.widgets_by_area())
        was_full = any(arrange.crowded(self._plan_on(a, "refit")) for a in areas)
        before = {a: self.widget_scale(a) for a in areas}
        self.data["widget_size"] = size
        if size in self._size_spots:                    # back to a size: exactly as it was
            put_back(self._size_spots[size])
        else:
            self._regrow({a: self.widget_scale(a) / before[a] for a in areas if self.widget_scale(a) != before[a]})
        fits = size <= old or was_full or not any(arrange.crowded(self._plan_on(a, "refit")) for a in areas)
        if not fits:
            self.data["widget_size"] = old
            put_back(start)
        self._size_spots["last"] = spots()
        config.save(self.data)
        if self.tray_bar:
            self.tray_bar.reposition()
        return fits

    def _regrow(self, ratios: dict) -> None:
        """Widgets on these screens became `ratio` times as large: move them
        apart by as much, then line them up again."""
        for area, ratio in ratios.items():
            boxes, before = self._boxes(area), self.widget_scale(area) / ratio
            for b in boxes:                         # as they were saved: they may be redrawn already
                widget, blk = b["key"], b["key"]._home_block()
                b.update(x=blk["x"], y=blk["y"], w=widget.W * before, h=widget.H * before)
            for b in arrange.grow(boxes, area, ratio):
                blk = b["key"]._home_block()
                blk["x"], blk["y"] = round(b["x"]), round(b["y"])
        self._go_home()
        for area in ratios:
            for widget, spot in self._plan_on(area, "refit").items():
                widget._home_block().update(x=spot["x"], y=spot["y"])
        self._go_home()

    def _go_home(self) -> None:
        for widget in self.all_widgets():
            widget.win._motion_glide = None
            widget.restore_home()

    def _check_screens(self) -> None:
        """Recover widgets after a display is removed or its work area changes."""
        areas = work_areas(self.root)
        widgets = self.all_widgets()
        if areas != self._screen_areas and not any(w._mode for w in widgets):
            # Displays changed (often right after sign-in, before the real
            # resolution or second monitor is ready). Put every widget back at
            # its saved spot; never save the squeezed positions.
            self._screen_areas = areas
            self._read_wallpaper()
            if self.tray_bar:
                self.tray_bar.reposition()
            for widget in widgets:
                widget.restore_home()
            self._tidy_after_update()
        self.root.after(2000, self._check_screens)

    def _tidy_after_update(self) -> None:
        """An update changed the widgets' sizes: line them up again, once. Not
        while a widget's screen is missing (common right after sign-in), or
        the squeezed positions would be kept."""
        if not any(self.data.get(key) is not None for key in ("tidy_once", "grow_once", "dock_once")):
            return
        areas = work_areas(self.root)
        homes = [w._home_block() for w in self.all_widgets()]
        if all(any(a[0] - 40 <= b["x"] < a[2] and a[1] - 40 <= b["y"] < a[3] for a in areas) for b in homes):
            tidy = self.data.pop("tidy_once", False)
            grown = {}
            grow = self.data.pop("grow_once", False)
            if isinstance(grow, dict):
                grown = {a: self.widget_scale(a) / ((2 * area_scale(a) - 1) * grow["size"])
                         for a in areas if area_scale(a) > 1}
            elif grow:                              # widgets used to be 1:1 on every screen
                grown = {a: self.widget_scale(a) for a in areas if self.widget_scale(a) != 1}
            if grown:
                self._regrow(grown)
                if any(arrange.crowded(self._plan_on(a, "refit")) for a in grown):
                    self.set_widget_size(0.85)      # a full desktop: as much larger as fits
            elif tidy:
                self.auto_arrange("refit")
                self.data.pop("arrange_undo", None)
            for gid in self.data.pop("dock_once", None) or []:      # the dock moved, or is icons now
                if gid in self.wins:
                    widget = self.wins[gid]
                    self.make_room(widget, self._rest(widget))
            config.save(self.data)

    @staticmethod
    def _read_wallpaper() -> bool:
        try:
            return glass.refresh()
        except Exception as exc:
            print(f"[glass] {exc}")
            return False

    def _check_look(self) -> None:
        """Follow a new wallpaper, and Windows switching between light and dark."""
        busy = any(w._mode for w in self.all_widgets())
        if not busy:
            bg = config.get_theme(self.data).bg
            if self._read_wallpaper() or bg != self._shown_theme:
                self.apply_theme()
        self.root.after(LOOK_MS, self._check_look)

    def apply_theme(self) -> None:
        """Redraw everything after a change of colours."""
        self._shown_theme = config.get_theme(self.data).bg
        for w in self.all_widgets():
            w.redraw()
        if self.tray_bar:
            self.tray_bar.redraw()

    # ── Widgets ────────────────────────────────────────────

    def _create_all(self) -> None:
        """A window for every widget in the settings."""
        stacked = self.stacked_ids()                # groups in tabs are shown by their tabs widget
        for g in self.data["groups"]:
            if g["id"] not in stacked:
                self._create_group(g)
        for st in self.data.get("stacks", []):
            self._create_stack(st)
        for blk in self.data.get("docs_widgets", []):
            try:
                self.docs_wins[blk["id"]] = DocsWidget(self, blk)
            except Exception as exc:
                print(f"[manager] files error: {exc}")
        for key in SINGLES:
            if self.data.get(key, {}).get("enabled"):
                try:
                    self._create_single(key)
                except Exception as exc:
                    print(f"[manager] {key} error: {exc}")

    def _create_group(self, g: dict) -> GroupWidget:
        gw = (DockWidget if g.get("layout") == "dock" else GroupWidget)(self, g)
        self.wins[g["id"]] = gw
        return gw

    def _create_stack(self, st: dict) -> StackWidget:
        sw = (PilesWidget if st.get("look") == "piles" else StackWidget)(self, st)
        self.stack_wins[st["id"]] = sw
        return sw

    def _create_single(self, key: str):
        widget = SINGLES[key](self)
        setattr(self, f"{key}_win", widget)
        return widget

    def all_widgets(self) -> list:
        """Every widget window on the desktop."""
        return (list(self.wins.values()) + list(self.stack_wins.values()) +
                [w for w in (getattr(self, f"{key}_win", None) for key in SINGLES) if w] +
                list(self.docs_wins.values()))

    @property
    def dock(self) -> DockWidget | None:
        """The dock; there is only one."""
        return next((w for w in self.wins.values() if isinstance(w, DockWidget)), None)

    def all_rects(self, exclude=None) -> list[tuple[int, int, int, int]]:
        return [self._rest(w) for w in self.all_widgets() if w is not exclude]

    def _new_id(self) -> int:
        self.data["next_id"] += 1
        return self.data["next_id"] - 1

    def add_widget(self, kind: str, look: str):
        """Put a new widget on the desktop, as picked in Add widget. A widget
        there is only one of just switches to the other look."""
        if kind == "apps" and look == "dock" and self.dock:
            self.add_app(self.dock.group["id"])     # there is one already: more apps for it
            return self.dock
        if kind == "apps":
            widget = self._add_apps(look)
        elif kind == "files":
            widget = self._add_files(look)
            if widget is None:                      # no folder was picked
                return None
        else:
            key = {"system": "statsplus", "steam": STEAM.get(look)}.get(kind, kind)
            blk = self.data.setdefault(key, {})
            if kind == "notes":
                blk["units"], blk["h"] = (1, NotesWidget.height_for(2)) if look == "small" else \
                                         (2, NotesWidget.height_for(4))
            else:
                blk["layout"] = look
            widget = getattr(self, f"{key}_win")
            if widget is not None:
                self._reshape(widget)
                config.save(self.data)
                return widget
            blk["enabled"] = True
            widget = self._create_single(key)
        self._place_free(widget)
        config.save(self.data)
        if kind == "apps":
            self.add_app(widget.group["id"])        # straight on to choosing the apps
        return widget

    def furnish(self, parts: list, dock_apps: list, games: list, left_free: bool, own: dict | None = None) -> None:
        """Make the desktop chosen in the welcome screen. own: {part: widget},
        the widgets that were there; those not in parts leave the desktop."""
        from desktop_widgets.services import first_start
        area = area_for(self.root, 0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        own, made, first_id = own or {}, {}, self.data["next_id"]
        if own:
            self._remember_desktop()
            for part, widget in own.items():
                if part not in parts:
                    self.remove_widget(widget, ask=False)
        for part in parts:
            if part in own:
                made[part] = own[part]
            elif part in ("dock", "games"):
                group = self._new_group("Apps" if part == "dock" else "Games", "dock" if part == "dock" else "icons")
                group.update(x=area[2] - 500, y=area[1] + 60)
                self.add_app_entries(group["id"], dock_apps if part == "dock" else games)
                made[part] = self._create_group(group)
            else:
                key = "statsplus" if part == "system" else part
                blk = self.data.setdefault(key, {})
                blk.update(enabled=True, x=area[2] - 500, y=area[1] + 60)
                if part == "notes" and not blk.get("text"):
                    blk.update(units=1, h=NotesWidget.height_for(2))
                made[part] = self._create_single(key)
        if own:
            self.data["desktop_before"]["made"] = list(range(first_id, self.data["next_id"]))
        k, solid = self.widget_scale(area), self.standing(area)
        spots = first_start.layout({p: (w.W, w.H) for p, w in made.items() if w is not own.get("dock")},
                                   (area[2] - area[0]) / k, (area[3] - area[1]) / k, left_free, solid)
        for part, (x, y) in spots.items():
            widget = made[part]
            blk = widget._home_block()
            blk["x"], blk["y"] = area[0] + round(x * k), area[1] + round(y * k)
            if part in own:
                motion.glide(widget.win, blk["x"], blk["y"], ms=300)
            else:
                widget.restore_home()
                widget._save_geometry()
        config.save(self.data)

    def standing(self, area) -> list[tuple]:
        """What does not move on this screen, the dock and the search bar, in
        design units from its corner."""
        k = self.widget_scale(area)
        boxes = [b for b in self._bar() + self._dock_box(area)
                 if area[0] <= b["x"] < area[2] and area[1] <= b["y"] < area[3]]
        return [((b["x"] - area[0]) / k, (b["y"] - area[1]) / k, b["w"] / k, b["h"] / k) for b in boxes]

    # What a widget there is only one of gets back; what you wrote in it is never touched
    _LOOKS = ("enabled", "x", "y", "layout", "units", "h", "rows")

    def _remember_desktop(self) -> None:
        import copy
        self.data.pop("arrange_undo", None)
        self.data["desktop_before"] = {
            **{key: copy.deepcopy(self.data.get(key, [])) for key in ("groups", "stacks", "docs_widgets")},
            "singles": {key: {k: v for k, v in self.data.get(key, {}).items() if k in self._LOOKS} for key in SINGLES}}

    def desktop_back(self) -> None:
        """Put back the desktop from before the ready-made one. Apps, files and
        widgets added since then stay."""
        before = self.data.pop("desktop_before", None)
        if not before:
            return
        self.close_editor()
        for widget in self.all_widgets():
            self._forget(widget)
        made = set(before.get("made", ()))
        for key in ("groups", "docs_widgets"):
            now = {b["id"]: b for b in self.data.get(key, [])}
            places = ("x", "y", "units", "layout", "rows", "edge")
            old = [dict(now.get(b["id"], b), **{k: b[k] for k in places if k in b}) for b in before[key]]
            known = {b["id"] for b in old}
            self.data[key] = old + [b for i, b in now.items() if i not in known and i not in made]
        docks = [g for g in self.data["groups"] if g.get("layout") == "dock"]
        for group in docks[1:]:                     # there is only one
            group["layout"] = "icons"
        ids, taken, stacks = {g["id"] for g in self.data["groups"]}, set(), []
        known = {st["id"] for st in before["stacks"]}
        for st in before["stacks"] + [s for s in self.data.get("stacks", []) if s["id"] not in known]:
            st["groups"] = [gid for gid in st["groups"] if gid in ids and gid not in taken]
            taken.update(st["groups"])
            if st["groups"]:
                stacks.append(st)
        self.data["stacks"] = stacks
        for key, saved in before["singles"].items():
            self.data.setdefault(key, {}).update({"enabled": False, **saved})
        self._create_all()
        config.save(self.data)

    def open_ready_made(self) -> None:
        from desktop_widgets.ui.welcome_screen import WelcomeScreen
        self.close_editor()
        if self.root.grab_current() is None:
            WelcomeScreen(self, on_done=lambda: None)

    def did(self, what: str) -> None:
        """Something the first-start card asks people to try was done."""
        if self.practice:
            self.practice.did(what)

    def _free_name(self, name: str, blocks: list) -> str:
        taken = {b["name"].casefold() for b in blocks}
        new, n = name, 2
        while new.casefold() in taken:
            new, n = f"{name} {n}", n + 1
        return new

    def _new_group(self, name: str, layout: str = "icons") -> dict:
        g = {"id": self._new_id(), "name": self._free_name(name, self.data["groups"]), "apps": [],
             "x": 60, "y": 60, "units": 2, "layout": layout}
        self.data["groups"].append(g)
        return g

    def _add_apps(self, look: str):
        g = self._new_group("Games" if look == "piles" else "Apps", "icons" if look in SEVERAL else look)
        if look not in SEVERAL:
            return self._create_group(g)
        return self._create_stack(self._new_stack([g], look))

    def _add_files(self, look: str):
        """Files you pick yourself, or a folder (Downloads to start with)."""
        blk = {"x": 60, "y": 60, "units": 2}
        if look == "folder":
            folder = self.ask_folder()
            if not folder:
                return None
            blk.update(name=os.path.basename(folder) or folder, folder=folder, sort="newest", rows=2)
        else:
            blk.update(name="Files", files=[])
        blk["id"] = self._new_id()
        self.data.setdefault("docs_widgets", []).append(blk)
        widget = self.docs_wins[blk["id"]] = DocsWidget(self, blk)
        return widget

    def ask_folder(self, start: str = "") -> str | None:
        from tkinter import filedialog
        home = os.path.expanduser("~")
        start = next(p for p in (start, os.path.join(home, "Downloads"), home) if p and os.path.isdir(p))
        folder = filedialog.askdirectory(title="Pick a folder to show on your desktop", parent=self.root,
                                         initialdir=start)
        return os.path.normpath(folder) if folder else None

    def _place_free(self, widget) -> None:
        """A new widget starts on the first free spot of the screen in use."""
        area = area_for(self.root, self.root.winfo_pointerx(), self.root.winfo_pointery())
        if widget is self.dock:                     # it has its own place: others move aside
            widget._home_block().update(x=(area[0] + area[2]) // 2, y=area[3] - 1, edge="bottom")
            widget.restore_home()
            widget._save_geometry()
            self.make_room(widget, widget.rect())
            return
        k = self.widget_scale(area)
        w, h = round(widget.W * k), round(widget.H * k)
        x, y = arrange.free_spot(w, h, self._boxes(area, widget) + self._bar(), area, k)
        blk = widget._home_block()
        blk["x"], blk["y"] = x, y
        widget.restore_home()

    def remove_widget(self, widget, ask: bool = True) -> bool:
        """Take a widget off the desktop. What you wrote or set up yourself is
        asked about first; notes, media and the rest keep their contents."""
        blk = widget._home_block()
        groups = widget._groups() if widget.KIND == "apps" and widget in self.stack_wins.values() else \
            [blk] if widget.KIND == "apps" else []
        filled = any(g["apps"] for g in groups) or bool(blk.get("files"))
        if ask and filled and not ask_confirm(
                self.root, f"Remove “{blk['name']}” from your desktop?\nYour apps and files are not deleted.",
                theme=config.get_theme(self.data)):
            return False
        self.close_editor()
        if groups:
            gone = {g["id"] for g in groups}
            self.data["groups"] = [g for g in self.data["groups"] if g["id"] not in gone]
            self.data["stacks"] = [s for s in self.data.get("stacks", []) if s is not blk]
        elif widget.KIND == "files":
            self.data["docs_widgets"] = [b for b in self.data["docs_widgets"] if b is not blk]
        else:
            blk["enabled"] = False
        self._forget(widget)
        config.save(self.data)
        return True

    def _forget(self, widget) -> None:
        """Close a widget's window."""
        for wins in (self.wins, self.stack_wins, self.docs_wins):
            for key in [k for k, w in wins.items() if w is widget]:
                del wins[key]
        for key in SINGLES:
            if getattr(self, f"{key}_win") is widget:
                setattr(self, f"{key}_win", None)
        widget.destroy()

    def _reshape(self, widget) -> None:
        """A choice changed what the widget shows or how large it is."""
        widget._refresh_size()
        widget.redraw()

    def set_look(self, widget, look: str):
        """Change a widget's type, in its place. Returns the widget (apps
        widgets get a new window when they become a dock, tabs or collections)."""
        blk = widget._home_block()
        tabbed = widget in self.stack_wins.values()
        if (blk.get("look", "tabs") if tabbed else blk.get("layout")) == look or (look == "dock" and self.dock):
            return widget
        if widget.KIND == "steam":
            return self._other_steam(widget, look)
        if widget.KIND != "apps":
            blk["layout"] = look
            self._reshape(widget)
            config.save(self.data)
            return widget
        old = widget.rect()
        if tabbed and look in SEVERAL:              # the same groups, shown differently
            blk["look"] = look
            self._forget(widget)
            new = self._create_stack(blk)
            self.after_resize(new, old)
            config.save(self.data)
            return new
        if tabbed:                                  # only offered with a single tab
            group = widget._groups()[0]
            group.update(x=blk["x"], y=blk["y"], units=blk["units"], name=blk.get("name") or group["name"])
            self.data["stacks"].remove(blk)
        else:
            group = blk
        kinds = ("dock", *SEVERAL)
        if look not in SEVERAL:
            group["layout"] = look
        if not tabbed and look not in kinds and widget.__class__ is GroupWidget:
            self._reshape(widget)                   # icons and tiles share a window
            config.save(self.data)
            return widget
        self._forget(widget)
        if look in SEVERAL:
            new = self._create_stack(self._new_stack([group], look))
        else:
            new = self._create_group(group)
        if look == "dock" or widget.__class__ is DockWidget:
            # A dock and a card differ a lot in shape: keep the middle in place.
            w, h = new.size_px
            x = old[0] + (old[2] - w) // 2
            y = old[1] + old[3] - h if old[1] > area_for(self.root, *old)[3] / 2 else old[1]
            blk = new._home_block()
            blk["x"], blk["y"] = clamp(x, y, w, h, area_for(self.root, *old))
            new.restore_home()
            new._save_geometry()
        self.make_room(new, new.rect())
        config.save(self.data)
        return new

    def _other_steam(self, widget, look: str):
        """Another type of Steam in the place of this one."""
        key = STEAM[look]
        if getattr(self, f"{key}_win") is not None:         # there is one of each
            return widget
        old, blk = widget.rect(), widget._home_block()
        self.data.setdefault(key, {}).update(enabled=True, x=blk["x"], y=blk["y"])
        blk["enabled"] = False
        self._forget(widget)
        new = self._create_single(key)
        self.after_resize(new, old)
        config.save(self.data)
        return new

    def set_big_tile(self, group: dict, path: str | None) -> None:
        """Keep one app as the big tile, or (None) go back to the most used one."""
        if path:
            group["pinned"] = path
        else:
            group.pop("pinned", None)
        gw = self.group_widget(group["id"])
        if gw:
            gw._top_app.pop(group["id"], None)
            gw.redraw()
        config.save(self.data)

    # ── Keeping widgets clear of each other ────────────────

    def _boxes(self, area, exclude=None) -> list[dict]:
        """The other widgets on one screen."""
        return [{"key": w, "x": x, "y": y, "w": width, "h": height}
               for w in self.all_widgets() if w is not exclude
               for x, y, width, height in [self._rest(w)] if area_for(self.root, x, y, width, height) == area]

    @staticmethod
    def _rest(widget) -> tuple[int, int, int, int]:
        """Where a widget is, or where it is sliding to."""
        x, y, w, h = widget.rect()
        if getattr(widget.win, "_motion_glide", None) is not None:
            blk = widget._home_block()
            x, y = blk["x"], blk["y"]
        return x, y, w, h

    def _bar(self) -> list[dict]:
        """The search bar, which new and arranged widgets keep clear of."""
        if self.tray_bar is None:
            return []
        x, y, w, h = self.tray_bar.rect()
        return [{"x": x, "y": y, "w": w, "h": h}]

    def _move(self, spots: dict) -> None:
        """Slide widgets to {widget: (x, y)} and remember it. The dock stays."""
        for widget, (x, y) in spots.items():
            if widget is self.dock:
                continue
            blk = widget._home_block()
            blk["x"], blk["y"] = x, y
            motion.glide(widget.win, x, y, ms=220)
        if spots:
            config.save(self.data)

    def make_room(self, widget, rect) -> None:
        """`widget` now covers `rect`: whatever it lies on moves aside."""
        x, y, w, h = rect
        area = area_for(self.root, x, y, w, h)
        fixed = []
        if widget is self.dock:
            self._dock_left(rect)
        if self.dock and widget is not self.dock:   # never the dock: then the widget itself does
            fixed = self._dock_box(area)
            x, y = self.beside_dock(rect, area)
            if (x, y) != tuple(rect[:2]):
                self._move({widget: (x, y)})
        boxes = [b for b in self._boxes(area, widget) if b["key"] is not self.dock]
        moved = arrange.make_room({"x": x, "y": y, "w": w, "h": h}, boxes, area, fixed, k=self.widget_scale(area))
        if widget is self.dock:
            for w in moved:
                blk = w._home_block()
                self._made_way.setdefault(w, [(blk["x"], blk["y"]), None])[1] = moved[w]
        self._move(moved)

    def _dock_left(self, rect) -> None:
        """The dock goes to `rect`: widgets that made way for it go back, unless
        they were moved since or their spot is taken."""
        x, y, w, h = rect
        here, back = set(self.all_widgets()), {}
        for widget, (before, after) in list(self._made_way.items()):
            blk = widget._home_block() if widget in here else {}
            if (blk.get("x"), blk.get("y")) == after:
                back[widget] = before
            else:
                del self._made_way[widget]
        taken = [dict(zip("xywh", self._rest(o))) for o in here if o not in back and o is not self.dock]
        taken.append({"x": x, "y": y, "w": w, "h": h})
        for widget, spot in list(back.items()):
            box = dict(zip("xywh", (*spot, *widget.size_px)))
            if any(arrange._overlap(box, t) for t in taken):
                del back[widget]
        for widget in back:
            del self._made_way[widget]
        self._move(back)

    def _dock_box(self, area) -> list[dict]:
        return [b for b in self._boxes(area) if b["key"] is self.dock] if self.dock else []

    def beside_dock(self, rect, area) -> tuple[int, int]:
        """The spot closest to `rect` that leaves the dock free."""
        x, y, w, h = rect
        dock, box = self._dock_box(area), {"x": x, "y": y, "w": w, "h": h}
        if not any(arrange._overlap(box, d) for d in dock):
            return x, y
        return arrange.nearest_free(box, dock, area, k=self.widget_scale(area))

    def after_resize(self, widget, old) -> None:
        """A widget became taller or shorter: the ones touching it from below
        move along with its lower edge, and nothing ends up overlapping."""
        x, y, w, h = self._rest(widget)
        area = area_for(self.root, x, y, w, h)
        boxes, gap = self._boxes(area, widget), round(MARGIN * widget_scale(area, self.data))
        sliding = widget.rect()[1] != y
        bottom = (y if sliding else old[1]) + old[3]         # its lower edge before
        delta = y + h - bottom
        if delta:
            chain, edge = [], bottom
            for b in sorted(boxes, key=lambda b: b["y"]):
                if b["key"] is not self.dock and b["x"] < x + w and b["x"] + b["w"] > x and edge <= b["y"] <= edge + gap + 4:
                    chain.append(b)
                    edge = max(edge, b["y"] + b["h"])
            moved = [dict(b, y=b["y"] + delta) for b in chain]
            rest = [b for b in boxes if b not in chain]
            fits = all(b["y"] + b["h"] <= area[3] - gap and not any(arrange._overlap(b, o) for o in rest)
                       for b in moved)
            if moved and fits:
                self._move({b["key"]: (b["x"], b["y"]) for b in moved})
                return
        if w > old[2] or h > old[3]:
            self.make_room(widget, (x, y, w, h))

    # ── Tabs ───────────────────────────────────────────────

    def stacked_ids(self) -> set:
        return {gid for st in self.data.get("stacks", []) for gid in st.get("groups", [])}

    def stack_of(self, gid: int) -> dict | None:
        return next((st for st in self.data.get("stacks", []) if gid in st.get("groups", [])), None)

    def group(self, gid: int) -> dict | None:
        return next((g for g in self.data["groups"] if g["id"] == gid), None)

    def group_widget(self, gid):
        """The widget showing group `gid`: its own window or the tabs holding it."""
        if gid in self.wins:
            return self.wins[gid]
        st = self.stack_of(gid)
        return self.stack_wins.get(st["id"]) if st else None

    def _refresh_group(self, gid) -> None:
        gw = self.group_widget(gid)
        if gw:
            self._reshape(gw)

    def _new_stack(self, groups: list[dict], look: str = "tabs") -> dict:
        first = groups[0]
        st = {"id": self._new_id(), "name": first["name"], "look": look, "groups": [g["id"] for g in groups], "active": 0,
              "units": max(2, first.get("units", 2)), "x": first.get("x", 60), "y": first.get("y", 60)}
        self.data.setdefault("stacks", []).append(st)
        return st

    def add_tab(self, st: dict, gid: int | None = None) -> None:
        """A new tab: empty, or an apps widget that moves in."""
        if gid is None:
            what = "collection" if st.get("look") == "piles" else "tab"
            name = ask_string(self.root, f"New {what}", f"{what.capitalize()} name", theme=config.get_theme(self.data))
            if not name or not name.strip():
                return
            gid = self._new_group(name.strip())["id"]
        elif gid in self.stacked_ids():
            return
        else:
            self._forget(self.wins[gid])
            self.group(gid)["layout"] = "icons"
        st["groups"].append(gid)
        st["active"] = len(st["groups"]) - 1
        config.save(self.data)
        self._refresh_group(gid)

    def take_out_tab(self, gid: int) -> None:
        """Give a tab its own widget again, next to where it was."""
        st, group = self.stack_of(gid), self.group(gid)
        if not st or len(st["groups"]) < 2:
            return
        sw = self.stack_wins[st["id"]]
        self._drop_tab(st, gid)
        group.update(layout="icons", units=min(2, st["units"]))
        widget = self._create_group(group)
        x, y, w, h = sw.rect()
        area = area_for(self.root, x, y, w, h)
        k = self.widget_scale(area)
        spot = arrange.nearest_free({"x": x + w + round(MARGIN * k), "y": y, "w": round(widget.W * k),
                                     "h": round(widget.H * k)}, self._boxes(area, widget) + self._bar(), area, k=k)
        group["x"], group["y"] = spot
        widget.restore_home()
        config.save(self.data)

    def delete_tab(self, gid: int) -> None:
        st, group = self.stack_of(gid), self.group(gid)
        if not st or len(st["groups"]) < 2:
            return
        if group["apps"] and not ask_confirm(
                self.root, f"Remove “{group['name']}” from this widget?\nYour apps are not deleted.",
                theme=config.get_theme(self.data)):
            return
        self._drop_tab(st, gid)
        self.data["groups"].remove(group)
        config.save(self.data)

    def _drop_tab(self, st: dict, gid: int) -> None:
        st["groups"].remove(gid)
        st["active"] = max(0, min(st.get("active", 0), len(st["groups"]) - 1))
        self._reshape(self.stack_wins[st["id"]])

    def move_tab(self, gid: int, step: int) -> None:
        st = self.stack_of(gid)
        ids = st["groups"]
        i = ids.index(gid)
        j = max(0, min(len(ids) - 1, i + step))
        ids[i], ids[j] = ids[j], ids[i]
        st["active"] = j
        config.save(self.data)
        self._refresh_group(gid)

    # ── Apps ───────────────────────────────────────────────

    def add_app(self, gid: int) -> None:
        from desktop_widgets.ui.app_picker import AppPicker
        group, widget = self.group(gid), self.group_widget(gid)
        if group is None:
            return
        stack = self.stack_of(gid)
        shown = group
        if stack:                                   # one tab: show it as such, the open one first
            names = [group["name"]] + [g["name"] for g in map(self.group, stack["groups"]) if g and g is not group]
            shown, look = dict(group, units=stack["units"]), stack.get("look", "tabs")
        else:
            names, look = (), group.get("layout", "icons")
            if look == "tiles" and widget and group["apps"]:
                shown = dict(group, apps=[group["apps"][i] for i in widget._bento_order(group)])
        AppPicker(self, lambda entries: self.add_app_entries(gid, entries), shown, look, names)

    def add_app_entries(self, gid, entries) -> None:
        from desktop_widgets.services.apps import cache_store_icon
        group = self.group(gid)
        if group is None:
            return
        from desktop_widgets.services.catalog import identity
        from desktop_widgets.services.shortcuts import keep
        existing = {identity(a) for a in group["apps"]}
        for entry in entries:
            key = identity(entry)
            if key not in existing:
                group["apps"].append(cache_store_icon(dict(entry)))
                keep(entry["path"])                 # the shortcut may be thrown away later
                if entry.get("launch"):
                    config.URL_APPS[entry["path"]] = {"launch": entry["launch"],
                                                      "icon_path": entry.get("icon_path")}
                existing.add(key)
        config.save(self.data)
        self._refresh_group(gid)

    def remove_app(self, path: str, gid: int) -> None:
        group = self.group(gid)
        app = next((a for a in group["apps"] if a["path"] == path), None) if group else None
        if app is None or not ask_confirm(
                self.root, f"Remove “{app['name']}” from this widget?\nThe app itself is not deleted.",
                theme=config.get_theme(self.data)):
            return
        group["apps"].remove(app)
        config.save(self.data)
        self._refresh_group(gid)

    def edit_app(self, path: str, gid: int) -> None:
        from desktop_widgets.ui.edit_widget import EditApp
        group = self.group(gid)
        app = next((a for a in group["apps"] if a["path"] == path), None) if group else None
        if app is not None:
            EditApp(self, app, lambda: self.group_widget(gid) and self.group_widget(gid).redraw())

    def find_group_widget_at(self, x_root: int, y_root: int, exclude_gid: int | None = None):
        """The apps widget under a point on the screen (for dragging apps around)."""
        for gw in list(self.wins.values()) + list(self.stack_wins.values()):
            if hasattr(gw, "aim"):
                gw.aim(x_root, y_root)
            if gw.group.get("id") in (None, exclude_gid):
                continue
            x, y, w, h = gw.rect()
            if x <= x_root <= x + w and y <= y_root <= y + h:
                return gw
        return None

    def move_app_to_group(self, app: dict, src_gid: int, dst_gw: GroupWidget) -> None:
        src = self.group(src_gid)
        if not src:
            return
        src["apps"] = [a for a in src["apps"] if a["path"] != app["path"]]
        if all(a["path"] != app["path"] for a in dst_gw.group["apps"]):
            dst_gw.group["apps"].append(app)
        config.save(self.data)
        self._refresh_group(src_gid)
        self._reshape(dst_gw)

    def send_app_to_desktop(self, app: dict, src_gid: int) -> None:
        """Create a desktop shortcut and remove the app from its widget."""
        from desktop_widgets.services.shortcuts import put_on_desktop
        if not put_on_desktop(app):                 # it stays in the widget
            import tkinter.messagebox as mb
            mb.showerror("Not found", f"{app['name']} can't be found on this PC anymore, so it can't go on the desktop.")
            return
        src = self.group(src_gid)
        if src:
            src["apps"] = [a for a in src["apps"] if a["path"] != app["path"]]
        config.save(self.data)
        self._refresh_group(src_gid)

    # ── Quick launcher ─────────────────────────────────────

    def toggle_launcher(self) -> None:
        if self.launcher:
            self.launcher.close()
            return
        from desktop_widgets.ui.launcher import Launcher
        self.launcher = Launcher(self)

    def set_launcher_hotkey(self, label: str) -> bool:
        self.data["launcher_hotkey"] = label
        config.save(self.data)
        return self.hotkey.set(None if label == "Off" else label)

    def launch(self, path: str) -> None:
        """Start an app and remember it for Recent and ranking in the launcher."""
        from desktop_widgets.services.search import record_launch
        record_launch(self.data, path)
        config.save(self.data)
        launch_app(path)

    def open_app(self, path: str) -> None:
        """A click on an app: show it when it is open, start it when it is not."""
        if app_windows.show(path):
            from desktop_widgets.services.search import record_launch
            record_launch(self.data, path)
            config.save(self.data)
        else:
            self.launch(path)

    # ── Auto arrange ───────────────────────────────────────

    def widgets_by_area(self) -> dict:
        """Every widget, grouped by the monitor it is on."""
        by_area: dict = {}
        for widget in self.all_widgets():
            by_area.setdefault(area_for(self.root, *widget.rect()), []).append(widget)
        return by_area

    def plan_arrangement(self, style: str) -> dict:
        """{widget: placement} for every widget, monitor by monitor. Sizes are kept."""
        spots = {}
        for area in self.widgets_by_area():
            spots.update(self._plan_on(area, style))
        return spots

    def _plan_on(self, area, style: str) -> dict:
        k, dock, room = self.widget_scale(area), self._dock_box(area), area
        if dock and (style in ("dashboard", "bottom") or self.dock.upright):
            # These use the middle, and every style uses the sides: keep off the dock's strip
            d, spare = dock[0], round((arrange.MARGIN - arrange.GAP) * k)
            left, top, right, bottom = area
            room = {"bottom": (left, top, right, d["y"] + spare), "top": (left, d["y"] + d["h"] - spare, right, bottom),
                    "left": (d["x"] + d["w"] - spare, top, right, bottom),
                    "right": (left, top, d["x"] + spare, bottom)}[self.dock.edge]
        plan = arrange.plan_style(style, room, [b for b in self._boxes(area) if b["key"] is not self.dock], k)
        boxes = {w: {"x": s["x"], "y": s["y"], "w": s["rw"], "h": s["rh"]} for w, s in plan.items()}
        fixed = self._bar() + dock
        for w, box in boxes.items():
            if any(arrange._overlap(box, f) for f in fixed):
                others = [b for b in boxes.values() if b is not box]
                box["x"], box["y"] = arrange.nearest_free(box, others + fixed, area, k=k)
                plan[w].update(x=box["x"], y=box["y"])
        for d in dock:
            plan[self.dock] = {"x": d["x"], "y": d["y"], "rw": d["w"], "rh": d["h"]}
        return plan

    @staticmethod
    def _key(widget) -> str:
        return f"{getattr(widget, 'KEY', widget.KIND)}{widget._home_block().get('id', '')}"

    def auto_arrange(self, style: str = "tidy", keep_undo: bool = False) -> None:
        """Move every widget into `style`. Where everything was is kept in
        data["arrange_undo"] (unless that is there already, while trying styles
        in the picker) so it can be put back."""
        if not (keep_undo and self.data.get("arrange_undo")):
            self.data["arrange_undo"] = {self._key(w): list(w.rect()[:2]) for w in self.all_widgets()}
        self._move({w: (spot["x"], spot["y"]) for w, spot in self.plan_arrangement(style).items()})
        config.save(self.data)

    def undo_auto_arrange(self, forget: bool = True) -> None:
        before = self.data.get("arrange_undo") or {}
        if forget:
            self.data.pop("arrange_undo", None)
        self._move({w: tuple(before[self._key(w)]) for w in self.all_widgets() if self._key(w) in before})
        config.save(self.data)

    def open_arranger(self) -> None:
        from desktop_widgets.ui.arrange_screen import ArrangeScreen
        ArrangeScreen(self)

    # ── Screens ────────────────────────────────────────────

    def open_settings(self) -> None:
        if self.settings_screen:
            try:
                self.settings_screen.win.lift()
                return
            except tk.TclError:
                pass
        try:
            self.settings_screen = SettingsScreen(self)
        except Exception:
            import traceback
            traceback.print_exc()
            self.settings_screen = None

    def show_add_picker(self, kind: str = "apps", look: str | None = None) -> None:
        self.did("add")
        if self._add_picker and self._add_picker.winfo_exists():
            self._add_picker.lift()
            return
        from desktop_widgets.ui.add_widget_screen import AddWidgetScreen
        self._add_picker = AddWidgetScreen(self, kind, look).win

    def open_feedback(self) -> None:
        from desktop_widgets.ui.write_screen import WriteScreen
        if self.write_screen is None:
            self.write_screen = WriteScreen(self)
        else:
            self.write_screen.win.lift()

    def open_tour(self) -> None:
        """What's new, with the releases before it."""
        from desktop_widgets.services.release_notes import load_notes
        from desktop_widgets.ui import tour
        version = tour.latest()
        tour.Tour(self, version, "0.0.1", notes=load_notes(version, config.DATA_DIR), everything=True)

    def edit_widget(self, widget, front: bool = False) -> None:
        """front: show the widget over other windows while it is edited."""
        from desktop_widgets.ui.edit_widget import EditWidget
        self.close_editor()
        self._editor = EditWidget(self, widget, front)

    def close_editor(self) -> None:
        editor, self._editor = self._editor, None
        if editor is not None:
            editor.close()

    # ── Right-click menus ──────────────────────────────────

    def popup(self, items: list) -> None:
        """Show a menu at the pointer. items: (label, icon, command), or None for a line."""
        ContextMenu(self.root, config.get_theme(self.data), items).show(
            self.root.winfo_pointerx(), self.root.winfo_pointery())

    def widget_menu_items(self, widget) -> list:
        return widget.menu_items() + [("Edit widget", "edit", lambda: self.edit_widget(widget)), None,
                                      ("Remove", "delete", lambda: self.remove_widget(widget))]

    def widget_menu(self, widget) -> None:
        self.popup(self.widget_menu_items(widget))

    def app_ctx(self, path: str, name: str, gid: int) -> None:
        again = app_windows.windows(path) and not running.starts_more(path)
        self.popup([("Open", "open", lambda: self.open_app(path)),
                    *([("Open again", "add", lambda: self.launch(path))] if again else []), *self._close_items(path, name),
                    ("Edit name and icon", "edit", lambda: self.edit_app(path, gid)), None,
                    ("Remove", "delete", lambda: self.remove_app(path, gid))])

    def _close_items(self, path: str, name: str) -> list:
        """Close for an app with windows; Quit when it only runs next to the clock."""
        if not running.is_running(path):
            return []
        count = len(app_windows.windows(path))
        if count:
            return [(f"Close {count} windows" if count > 1 else "Close", "close",
                     lambda: self._end_app(app_windows.close, path, name))]
        return [("Quit", "power", lambda: self._end_app(app_windows.quit_app, path, name))] if app_windows.can_quit(path) else []

    def _end_app(self, how, path: str, name: str) -> None:
        if not how(path):
            from tkinter import messagebox
            messagebox.showinfo(f"Could not close {name}",
                                f"{name} runs as administrator, so only you can close it.", parent=self.root)

    # ── System tray ────────────────────────────────────────

    def _tray_loop(self) -> None:
        from desktop_widgets.ui import tray
        menu = pystray.Menu(
            pystray.MenuItem("Show",     self._tray_show, default=True),
            pystray.MenuItem("Search",   lambda: self.root.after(0, self.toggle_launcher)),
            pystray.MenuItem("Add widget", lambda: self.root.after(0, self.show_add_picker)),
            pystray.MenuItem("Settings", lambda: self.root.after(0, self.open_settings)),
            pystray.MenuItem("Quit",     self._tray_quit))
        for _ in range(240):                    # right after sign-in the taskbar comes up later
            if ctypes.windll.user32.FindWindowW("Shell_TrayWnd", None):
                break
            time.sleep(0.25)
        self.tray = tray.TrayIcon("DW", Image.open(tray.icon_path()), "DesktopWidget", menu)
        self.tray.run()

    def _tray_show(self, *_) -> None:
        self.root.after(0, lambda: [w.win.deiconify() for w in self.all_widgets()])

    def _tray_quit(self, *_) -> None:
        if self.tray: self.tray.stop()
        self.root.after(0, self._quit)

    def _quit(self) -> None:
        try: self.hotkey.stop()
        except Exception: pass
        if self.tray:
            try: self.tray.stop()
            except Exception: pass
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()
