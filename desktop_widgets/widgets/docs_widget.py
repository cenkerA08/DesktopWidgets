"""
docs_widget.py — The Files widget.

Folder: shows what is inside a folder such as Downloads and keeps itself up to
date; pictures show a thumbnail. Shortcuts: files you picked yourself.
Double-click opens.
"""
from __future__ import annotations
import os
import subprocess
from typing import TYPE_CHECKING

from desktop_widgets.ui import scaled as tk
from tkinter import filedialog
from desktop_widgets.theme import HDR_H, PAD
import desktop_widgets.theme as _th
from desktop_widgets.widgets.base_widget import BaseWidget
from desktop_widgets.ui.tiles import tile_photo, fit_label, TileMotion
import desktop_widgets.config as config

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

try:
    from tkinterdnd2 import DND_FILES
    DND_OK = True
except ImportError:
    DND_OK = False

MAX_ITEMS = 400                 # a huge folder still opens quickly
WATCH_MS = 2000                 # how often the folder is checked for changes
_SKIP = {"desktop.ini", "thumbs.db", ".ds_store"}


def scan_folder(folder: str, sort: str = "newest") -> list[dict] | None:
    """Visible items of a folder as tiles: [{name, path, is_dir, mtime}].
    None when the folder can't be read (moved, deleted, no access)."""
    items = []
    try:
        with os.scandir(folder) as found:
            for entry in found:
                name = entry.name
                if name.lower() in _SKIP or name.startswith((".", "~$")):
                    continue
                try:
                    info = entry.stat()
                    if getattr(info, "st_file_attributes", 0) & 0x6:     # hidden / system
                        continue
                    is_dir = entry.is_dir()
                except OSError:
                    continue
                label = name if is_dir else (os.path.splitext(name)[0] or name)
                items.append({"name": label, "path": entry.path, "is_dir": is_dir,
                              "mtime": info.st_mtime})
    except OSError:
        return None
    if sort == "name":
        items.sort(key=lambda i: (not i["is_dir"], i["name"].casefold()))
    else:
        items.sort(key=lambda i: i["mtime"], reverse=True)
    return items[:MAX_ITEMS]


def _folder_stamp(folder: str):
    try:
        return os.stat(folder).st_mtime_ns
    except OSError:
        return None


class DocsWidget(BaseWidget):
    KIND = "files"
    MAX_UNITS = _th.MAX_UNITS
    MIN_UNITS = 1

    def __init__(self, mgr: "Manager", blk: dict) -> None:
        self._blk = blk          # one of data["docs_widgets"]
        self._refs: list = []
        self._hov: int | None = None
        self._motion = None
        self._entries: list[dict] | None = []
        self._stamp = None
        if self.is_folder:
            self._entries = scan_folder(blk["folder"], blk.get("sort", "newest"))
            self._stamp = _folder_stamp(blk["folder"])
        super().__init__(mgr)
        if DND_OK and not self.is_folder:
            try:
                self.win.drop_target_register(DND_FILES)
                self.win.dnd_bind("<<Drop>>", self._on_drop)
            except Exception:
                pass
        self.place(blk.get("x", 60), blk.get("y", 400))
        self.cv.bind("<Double-Button-1>", self._dbl)
        if self.is_folder:
            self.win.after(WATCH_MS, self._watch)

    # ── Folder or picked files ─────────────────────────────

    @property
    def is_folder(self) -> bool:
        return bool(self._blk.get("folder"))

    @property
    def TOOLS(self):
        return (("open", "_open_folder") if self.is_folder else ("add", "_add_file"), ("more", "_more"))

    @property
    def RESIZE_H(self):
        return self.is_folder

    def _items(self) -> list[dict]:
        if self.is_folder:
            return self._entries or []
        return self._blk.get("files", [])

    def _home_block(self):
        return self._blk

    def _open_folder(self) -> None:
        if os.path.isdir(self._blk["folder"]):
            os.startfile(self._blk["folder"])

    def menu_items(self) -> list:
        if self.is_folder:
            return [("Open folder", "open", self._open_folder)]
        return [("Add files", "add", self._add_file)]

    # ── Sizing ─────────────────────────────────────────────

    @property
    def _natural_h(self) -> int:
        count = len(self._items())
        if not count:
            return 150
        # A folder can hold hundreds: show a few rows and scroll for more.
        return self.grid_h(count, HDR_H + 4, self._blk.get("rows", 2) if self.is_folder else 99)

    def _set_height(self, height: int) -> None:
        self._blk["rows"] = max(1, min(8, round((height - HDR_H - PAD) / self.cell_h())))

    # ── Folder watching ────────────────────────────────────

    def _watch(self) -> None:
        """Pick up new, renamed and deleted files (the folder's own timestamp
        changes whenever its contents do, so this is one cheap stat call)."""
        try:
            if not self.win.winfo_exists():
                return
        except tk.TclError:
            return
        if self.is_folder:
            stamp = _folder_stamp(self._blk["folder"])
            if stamp != self._stamp and not self._mode:
                self._stamp = stamp
                self.reload()
            self.win.after(WATCH_MS, self._watch)

    def reload(self) -> None:
        self._entries = scan_folder(self._blk["folder"], self._blk.get("sort", "newest"))
        if self._motion is not None:
            self._motion.springs.clear()
        self._refresh_size()
        self.redraw()

    # ── Draw ───────────────────────────────────────────────

    def _draw(self) -> None:
        self._refs.clear()
        t, items = self._theme(), self._items()
        self.paint_title(self._blk.get("name", "Files"))
        if self.is_folder and self._entries is None:
            self.paint_empty("folder", "Folder not found", "Click to pick another one", top=20,
                             command=self._change_folder)
            return
        if not items:
            if self.is_folder:
                self.paint_empty("folder", "This folder is empty", "New files show up here", top=20)
            else:
                self.paint_empty("add", "Add files", "or drop them here" if DND_OK else "", top=20,
                                 command=self._add_file)
            return
        if self._motion is None:
            self._motion = TileMotion(self, t.txt, t.txt3)
        self._motion.colors = (t.txt3, t.txt)
        self._motion.clear()
        size, font = _th.ICON_SZ, _th.TYPE["tiny"]
        for i, x, y, w, h in self.grid_cells(len(items), HDR_H + 4):
            f, lift = items[i], self._motion.lift(i)

            def render(value, f=f, w=w, h=h):
                return tile_photo(self.cv, f, t, w - 2, h, size, 4 + size // 2, "idle", 10,
                                  transparent=True, lift=value)
            photo = render(lift)
            self._refs.append(photo)
            item = self.cv.create_image(x + 1, y, image=photo, anchor="nw")
            label = self.cv.create_text(x + w // 2, y + size + 17, font=font,
                                        text=fit_label(self.cv, f["name"], font, w - 6),
                                        fill=t.txt if lift > 0.5 else t.txt3)
            self._motion.bind(i, item, label, render)
            self._spots.append({
                "x1": x, "y1": y, "x2": x + w - 1, "y2": y + h - 1, "idx": i,
                "dbl":   lambda p=f["path"], ix=i: self._open(p, ix),
                "right": lambda p=f["path"], n=f["name"]: self._file_ctx(p, n),
            })

    # ── Pointer ────────────────────────────────────────────

    def _set_hover(self, idx) -> None:
        if self._motion is not None and self._motion.items:
            self._motion.hover(idx)

    def _on_cursor(self, e) -> None:
        if self._mode:
            return
        super()._on_cursor(e)
        idx = (self._hit(e.x, e.y) or {}).get("idx")
        if idx != self._hov:
            self._hov = idx
            self._set_hover(idx)

    def _on_leave(self, _e=None) -> None:
        if self._hov is not None:
            self._hov = None
            self._set_hover(None)

    def _dbl(self, e) -> None:
        spot = self._hit(e.x, e.y)
        if spot and "dbl" in spot:
            spot["dbl"]()

    # ── File actions ───────────────────────────────────────

    def _open(self, path: str, idx: int | None = None) -> None:
        if not os.path.exists(path):
            tk.messagebox.showerror("Not found", f"File not found:\n{path}")
            return
        if idx is not None and self._motion is not None:
            self._motion.bounce(idx)
        try:
            os.startfile(path)
            if not self.is_folder:
                from desktop_widgets.services.search import record_launch
                record_launch(self.mgr.data, path)
                config.save(self.mgr.data)
        except Exception as ex:
            tk.messagebox.showerror("Error", str(ex))

    @staticmethod
    def _reveal(path: str) -> None:
        """Open Explorer with the item selected."""
        try:
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        except OSError:
            pass

    def _add_file(self) -> None:
        FILETYPES = [
            ("All supported", "*.pdf *.docx *.doc *.xlsx *.xls *.csv *.pptx *.ppt "
                              "*.txt *.md *.png *.jpg *.jpeg *.mp4 *.mp3 *.zip *.rar *.7z *.*"),
            ("PDF",           "*.pdf"),
            ("Word",          "*.docx *.doc"),
            ("Excel / CSV",   "*.xlsx *.xls *.csv"),
            ("PowerPoint",    "*.pptx *.ppt"),
            ("Text / Markdown","*.txt *.md"),
            ("Images",        "*.png *.jpg *.jpeg *.gif *.bmp *.webp"),
            ("Video",         "*.mp4 *.mkv *.avi *.mov"),
            ("Audio",         "*.mp3 *.wav *.flac *.ogg"),
            ("Archives",      "*.zip *.rar *.7z *.tar *.gz"),
            ("All files",     "*.*"),
        ]
        self._add_paths(filedialog.askopenfilenames(title="Add files", parent=self.mgr.root, filetypes=FILETYPES))

    def _add_paths(self, paths) -> None:
        from desktop_widgets.services.apps import normalize_path
        files = self._blk.setdefault("files", [])
        known = {f["path"] for f in files}
        for path in map(normalize_path, paths or ()):
            if path and os.path.isfile(path) and path not in known:
                known.add(path)
                files.append({"name": os.path.splitext(os.path.basename(path))[0], "path": path})
        self._refresh_size()
        config.save(self.mgr.data)
        self.redraw()

    def _file_ctx(self, path: str, name: str) -> None:
        def copy():
            self.mgr.root.clipboard_clear()
            self.mgr.root.clipboard_append(path)
        items = [("Open", "open", lambda: self._open(path)), ("Show in Explorer", "folder", lambda: self._reveal(path)),
                 ("Copy path", "copy", copy)]
        if not self.is_folder:
            items += [None, ("Remove", "delete", lambda: self._remove_file(path))]
        self.mgr.popup(items)

    def _remove_file(self, path: str) -> None:
        self._blk["files"] = [f for f in self._blk.get("files", [])
                               if f["path"] != path]
        self._refresh_size()
        config.save(self.mgr.data)
        self.redraw()

    def _set_sort(self, sort: str) -> None:
        self._blk["sort"] = sort
        config.save(self.mgr.data)
        self.reload()

    def _change_folder(self) -> None:
        folder = filedialog.askdirectory(title="Pick a folder to show", parent=self.mgr.root,
                                         initialdir=self._blk.get("folder") or os.path.expanduser("~"))
        if not folder:
            return
        folder = os.path.normpath(folder)
        old_name = os.path.basename(os.path.normpath(self._blk.get("folder", ""))) or ""
        if not self._blk.get("name") or self._blk.get("name") == old_name:
            self._blk["name"] = os.path.basename(folder) or folder
        self._blk["folder"] = folder
        self._stamp = _folder_stamp(folder)
        config.save(self.mgr.data)
        self.reload()

    # ── Drop (Shortcuts) ───────────────────────────────────

    def _on_drop(self, event) -> None:
        try:
            paths = self.win.tk.splitlist(event.data)
        except tk.TclError:
            paths = [event.data]
        self._add_paths(paths)
