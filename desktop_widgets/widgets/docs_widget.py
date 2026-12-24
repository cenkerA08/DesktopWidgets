"""
docs_widget.py — Folder widget (and the older pinned-files widget).

Folder mode (blk["folder"]): shows what is inside a real folder on disk, such
as Downloads, newest first, and keeps itself up to date. Pictures show a
thumbnail, everything else its Explorer icon. Double-click opens.

Pinned-files mode (blk["files"], older widgets): a hand-picked list of files.
Still supported so nobody loses what they set up.
"""
from __future__ import annotations
import os
import subprocess
from typing import TYPE_CHECKING

import tkinter as tk
from tkinter import filedialog
from desktop_widgets.theme import HDR_H
import desktop_widgets.theme as _th
from desktop_widgets.widgets.base_widget import BaseWidget
from desktop_widgets.utils import ask_string
from desktop_widgets.ui.tiles import tile_photo, fit_label, TileMotion
from desktop_widgets.theme import R_TILE
import desktop_widgets.config as config

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager

try:
    from tkinterdnd2 import DND_FILES
    DND_OK = True
except ImportError:
    DND_OK = False

# Same grid as app folders so the two widgets line up side by side.
CELL_W  = _th.CELL_W
CELL_H  = _th.CELL_H
PAD     = _th.PAD
MIN_COLS = 1
MAX_COLS = 8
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
    MIN_W = CELL_W + PAD * 2
    MIN_H = HDR_H + CELL_H + PAD
    MAX_W = CELL_W * 8 + PAD * 2
    MAX_H = 700

    def __init__(self, mgr: "Manager", blk: dict) -> None:
        self._blk    = blk       # the data block (one of data["docs_widgets"][i])
        self._spots: list[dict] = []
        self._refs:  list = []
        self._hov:   int | None = None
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

        self.place(
            x=blk.get("x", 60),
            y=blk.get("y", 400),
            collapsed=blk.get("collapsed", False),
        )
        self.cv.bind("<Double-Button-1>", self._dbl)
        self.cv.bind("<Button-3>",        self._right_click)
        self.cv.bind("<Leave>",           self._on_leave)
        self.cv.bind("<Motion>",          self._on_hover)
        if self.is_folder:
            self.win.after(WATCH_MS, self._watch)

    # ── Mode ───────────────────────────────────────────────

    @property
    def is_folder(self) -> bool:
        return bool(self._blk.get("folder"))

    def _items(self) -> list[dict]:
        if self.is_folder:
            return self._entries or []
        return self._blk.get("files", [])

    # ── Sizing ─────────────────────────────────────────────

    @property
    def cols(self) -> int:
        return self._blk.get("cols", 4 if self.is_folder else 3)

    @property
    def _natural_w(self) -> int:
        return self.cols * CELL_W + PAD * 2

    @property
    def _natural_h(self) -> int:
        n = max(len(self._items()), 1)
        rows = max(1, -(-n // self.cols))
        if self.is_folder:        # a folder can hold hundreds: show a few rows, scroll for more
            rows = min(rows, self._blk.get("rows", 3))
        return HDR_H + rows * CELL_H + PAD

    def place(self, x, y, collapsed=False, **_):
        super().place(x, y, w=self._natural_w, h=self._natural_h, collapsed=collapsed)

    def _refresh_size(self) -> None:
        old_h = self.H
        self.W = self._natural_w
        self._full_h = self._natural_h
        if not self._collapsed:
            self.H = self._full_h
        self.win.geometry(f"{self.W}x{self.H}")
        self.cv.config(width=self.W, height=self.H)
        if self.H != old_h:
            self.mgr.reflow_after_resize(self, old_h, self.H)

    def _home_block(self):
        return self._blk

    def _theme(self):
        return config.get_theme(self.mgr.data,
                                self._blk.get("theme_override"))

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
        self._spots.clear(); self._refs.clear()
        t = self._theme()
        items = self._items()
        ww = self.W
        count = len(items)
        if self.is_folder:
            noun = "item" if count == 1 else "items"
            self.paint_header(self._blk.get("name", "Folder"),
                              meta=f"{count} {noun}" if count else "")
        else:
            self.paint_header(self._blk.get("name", "Files"),
                              meta=f"{count} file{'s' if count != 1 else ''}" if count else "",
                              action=True)
            self._spots.append({
                "x1": ww - HDR_H, "y1": 0, "x2": ww, "y2": HDR_H,
                "click": self._add_file,
            })

        if self._collapsed:
            return

        if self.is_folder and self._entries is None:
            self.paint_empty("docs", "Folder not found",
                             "Right-click to pick another folder")
            return
        if not items:
            if self.is_folder:
                self.paint_empty("docs", "This folder is empty", "New files will show up here")
            else:
                self.paint_empty("docs", "No files yet",
                                 "Press + or drop files here" if DND_OK else "Press + to add files")
            return

        if self._motion is None:
            self._motion = TileMotion(self, t.txt, t.txt3)
        self._motion.colors = (t.txt3, t.txt)
        self._motion.clear()
        cols = max(1, min(self.cols, (self.W - 2*PAD) // CELL_W))
        tile_w, tile_h = CELL_W - 4, CELL_H - 4
        icon_sz = min(_th.ICON_SZ, tile_h - 32)
        label_font = _th.TYPE["caption"]
        for i in self.tile_range(len(items), cols, CELL_H, PAD):
            f = items[i]
            col = i % cols; row = i // cols - self._row_offset
            ax  = PAD + col * CELL_W; ay = HDR_H + row * CELL_H
            cx  = ax + CELL_W // 2
            lift = self._motion.lift(i)

            def render(value, f=f):
                return tile_photo(self.cv, f, t, tile_w, tile_h, icon_sz, 8 + icon_sz // 2,
                                  "idle", R_TILE, transparent=True, lift=value)
            photo = render(lift)
            self._refs.append(photo)
            item = self.cv.create_image(ax + 2, ay + 2, image=photo, anchor="nw")
            label = self.cv.create_text(cx, ay + CELL_H - 17,
                text=fit_label(self.cv, f["name"], label_font, tile_w - 12),
                font=label_font, fill=t.txt if lift > 0.5 else t.txt3, anchor="center")
            self._motion.bind(i, item, label, render)

            self._spots.append({
                "x1": ax, "y1": ay, "x2": ax+CELL_W, "y2": ay+CELL_H,
                "idx": i,
                "dbl":   lambda p=f["path"], ix=i: self._open(p, ix),
                "right": lambda p=f["path"], n=f["name"]: self._file_ctx(p, n),
            })

    # ── Hit ────────────────────────────────────────────────

    def _hit(self, x, y) -> dict | None:
        for s in self._spots:
            if s["x1"] <= x <= s["x2"] and s["y1"] <= y <= s["y2"]:
                return s
        return None

    # ── Events ─────────────────────────────────────────────

    def _set_hover(self, idx) -> None:
        if self._motion is not None and self._motion.items:
            self._motion.hover(idx)
        else:
            self.redraw()

    def _on_hover(self, e) -> None:
        if self._mode != "":
            return
        h = self._hit(e.x, e.y)
        idx = h["idx"] if h and "idx" in h else None
        edge = self._edge(e.x, e.y)
        if edge:
            self.cv.config(cursor=self._CURSORS.get(edge, "arrow"))
        elif e.y <= HDR_H:
            action = not self.is_folder and e.x >= self.W - HDR_H
            self.cv.config(cursor="hand2" if (e.x <= HDR_H or action) else "fleur")
        else:
            self.cv.config(cursor="hand2" if (h and "idx" in h) else "arrow")
        if idx != self._hov:
            self._hov = idx
            self._set_hover(idx)

    def _on_leave(self, e) -> None:
        if self._hov is not None:
            self._hov = None
            self._set_hover(None)
        self.cv.config(cursor="arrow")

    def _on_press_extra(self, e) -> None:
        if self._mode in ("drag", "collapse_click", "resize"):
            return
        s = self._hit(e.x, e.y)
        if s and "click" in s and "idx" not in s:
            s["click"](); self._mode = ""

    def _dbl(self, e) -> None:
        h = self._hit(e.x, e.y)
        if h and "dbl" in h:
            h["dbl"]()

    def _right_click(self, e) -> None:
        h = self._hit(e.x, e.y)
        if h and "right" in h:
            h["right"]()
        else:
            self._widget_ctx(e)

    def _on_resize_extra(self, nw: int, nh: int) -> None:
        cols = max(MIN_COLS, min(MAX_COLS, max(1, round((nw - PAD * 2) / CELL_W))))
        if cols != self.cols:
            self._blk["cols"] = cols
        if self.is_folder:
            self._blk["rows"] = max(1, min(8, round((nh - HDR_H - PAD) / CELL_H)))

    def _save_geometry(self) -> None:
        self._blk["x"] = self._win_x()
        self._blk["y"] = self._win_y()
        config.save(self.mgr.data)

    def _notify_collapse_change(self) -> None:
        self._blk["collapsed"] = self._collapsed
        config.save(self.mgr.data)

    def rect(self):
        return (self._win_x(), self._win_y(), self.W, self.H)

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
        paths = filedialog.askopenfilenames(
            title="Add files", parent=self.mgr.root,
            filetypes=FILETYPES)
        if not paths:
            return
        existing = {f["path"] for f in self._blk.setdefault("files", [])}
        added = 0
        for path in paths:
            if path in existing:
                continue
            default = os.path.splitext(os.path.basename(path))[0]
            name = ask_string(self.mgr.root, "Add file",
                              f"Label for '{default}':", initial=default,
                              theme=self._theme())
            if name:
                self._blk["files"].append({"name": name.strip(), "path": path})
                added += 1
        if added:
            self._refresh_size()
            config.save(self.mgr.data)
            self.redraw()

    def _file_ctx(self, path: str, name: str) -> None:
        m = self.mgr._menu()
        m.add_command(label=f"Open {name}", command=lambda: self._open(path))
        m.add_command(label="Show in Explorer", command=lambda: self._reveal(path))
        m.add_command(label="Copy path",
                      command=lambda: (self.mgr.root.clipboard_clear(),
                                       self.mgr.root.clipboard_append(path)))
        if not self.is_folder:
            m.add_separator()
            m.add_command(label="Remove",
                          command=lambda: self._remove_file(path))
        self.mgr.root.focus_force()
        m.tk_popup(self.mgr.root.winfo_pointerx(), self.mgr.root.winfo_pointery())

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

    def _widget_ctx(self, e) -> None:
        m = self.mgr._menu()
        if self.is_folder:
            folder = self._blk["folder"]
            m.add_command(label="Open folder", command=lambda: os.path.isdir(folder) and os.startfile(folder))
            m.add_command(label="Change folder…", command=self._change_folder)
            sort = self._blk.get("sort", "newest")
            m.add_command(label=("✓  " if sort == "newest" else "     ") + "Newest first",
                          command=lambda: self._set_sort("newest"))
            m.add_command(label=("✓  " if sort == "name" else "     ") + "By name",
                          command=lambda: self._set_sort("name"))
            m.add_separator()
        m.add_command(label="Rename",
                      command=lambda: self.mgr.rename_docs(self._blk))
        m.add_separator()
        m.add_command(label="Delete widget",
                      command=lambda: self.mgr.delete_docs(self._blk["id"]))
        m.add_separator()
        m.add_command(label="⚙  Settings", command=self.mgr.open_settings)
        self.mgr.root.focus_force()
        m.tk_popup(e.x_root, e.y_root)

    # ── Drop (pinned-files widgets) ────────────────────────

    def _on_drop(self, event) -> None:
        try:
            paths = self.win.tk.splitlist(event.data)
        except Exception:
            paths = [event.data]
        existing = {f["path"] for f in self._blk.setdefault("files", [])}
        added = 0
        from desktop_widgets.services.apps import normalize_path
        for path in paths:
            path = normalize_path(path)
            if not path or not os.path.isfile(path):
                continue
            if path in existing:
                continue
            default = os.path.splitext(os.path.basename(path))[0]
            name = ask_string(self.mgr.root, "Add file",
                              f"Label for '{default}':", initial=default,
                              theme=self._theme())
            if name:
                self._blk["files"].append({"name": name.strip(), "path": path})
                added += 1
        if added:
            self._refresh_size()
            config.save(self.mgr.data)
            self.redraw()
