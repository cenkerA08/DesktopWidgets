"""
notes_widget.py — A note on the desktop. Saved while you type.
"""
from __future__ import annotations
from typing import TYPE_CHECKING

from desktop_widgets.ui import scaled as tk
from PIL import Image, ImageDraw, ImageFilter

import desktop_widgets.theme as _th
from desktop_widgets.theme import HDR_H, PAD, on_color
from desktop_widgets.widgets.base_widget import BaseWidget
import desktop_widgets.config as config

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager


class NotesWidget(BaseWidget):
    KIND = "notes"
    MIN_UNITS, MAX_UNITS = 1, 4
    DEFAULT_UNITS = 1
    RESIZE_H = True

    def __init__(self, mgr: "Manager") -> None:
        self._text_widget: tk.Text | None = None
        self._scrollbar = None
        self._paper = None              # the glass behind the text, as one calm colour
        self._editing = False
        self._write_job = None
        super().__init__(mgr)
        blk = self._home_block()
        self.place(blk.get("x", 620), blk.get("y", 60))
        self.cv.bind("<MouseWheel>", self._wheel)

    def _home_block(self):
        return self.mgr.data.setdefault("notes", {})

    @property
    def _natural_h(self) -> int:
        return max(120, min(800, int(self._home_block().get("h") or self.height_for(2))))

    def _set_height(self, height: int) -> None:
        rows = round((height - self.height_for(0)) / self.cell_h())
        self._home_block()["h"] = self.height_for(max(1, min(8, rows)))

    @classmethod
    def height_for(cls, rows: int) -> int:
        """As high as an Icons widget with this many rows, so they line up."""
        return HDR_H + 4 + rows * cls.cell_h() + PAD - 4

    def _text_box(self):
        return PAD, HDR_H, self.W - PAD, self.H - PAD

    def _tone(self, image, t):
        """A text field can't be see-through: while there is one, calm the glass
        behind it to one colour, fading out around it, so it is invisible."""
        x1, y1, x2, y2 = (tk.px(v * self.k) for v in self._text_box())
        area = image.crop((x1, y1, x2, y2)).resize((1, 1), Image.Resampling.BOX)
        self._paper = "#%02x%02x%02x" % area.getpixel((0, 0))
        if not self._editing:
            return image
        k = 4
        mask = Image.new("L", (max(1, image.width // k), max(1, image.height // k)))
        ImageDraw.Draw(mask).rectangle((x1 / k - 3, y1 / k - 3, x2 / k + 2, y2 / k + 2), fill=255)
        mask = mask.filter(ImageFilter.GaussianBlur(1.6 * self.k)).resize(image.size, Image.Resampling.BILINEAR)
        mask.paste(255, (x1, y1, x2, y2))
        image.paste(area.getpixel((0, 0)), (0, 0), mask)
        return image

    def _paint_glass(self) -> None:
        super()._paint_glass()
        for field in (self._text_widget, self._scrollbar):
            if field is not None:
                field.configure(bg=self._paper)

    def _draw(self) -> None:
        self.paint_title("Notes")
        self._ensure_text_widget(self._theme())
        x1, y1, x2, y2 = self._text_box()
        self._spots.append({"x1": x1, "y1": y1, "x2": x2, "y2": y2, "text": True, "click": self._edit})
        self._write()
        self._write_soon()

    # ── The note itself: on the glass, or in a text field while you type ──

    def _write_soon(self, _e=None) -> None:
        if self._write_job is None:
            self._write_job = self.win.after_idle(self._write)

    def _write(self) -> None:
        """Draw the lines right where the text field (behind the glass) has them."""
        self._write_job = None
        cv, txt, k, t = self.cv, self._text_widget, self.k, self._theme()
        if txt is None:
            return
        cv.delete("note")
        if self._editing:
            return
        left, top, right, bottom = self._text_box()
        font = tk.font_at((_th.ui_font(self.mgr.data), 10), k)
        if not txt.get("1.0", "end-1c").strip():
            cv.create_text(left + 2, top + 3, text="Write something…", font=(_th.FONT, 10), fill=t.txt2, anchor="nw",
                           tags="note")
            return
        from tkinter import font as tkfont
        ascent, at = tkfont.Font(root=self.win, font=font).metrics("ascent"), txt.index("@0,0")
        while True:
            line = txt.dlineinfo(at)                    # real pixels: x, y, width, height, baseline
            if line is None or line[1] + line[3] > (bottom - top) * k + 2:
                break
            if line[1] >= -1:
                cv.create_text(left + line[0] / k, top + (line[1] + line[4] - ascent) / k,
                               text=txt.get(at, f"{at} display lineend"), font=(_th.ui_font(self.mgr.data), 10),
                               fill=t.txt3, anchor="nw", tags="note")
            after = txt.index(f"{at} + 1 display lines")
            if not txt.compare(after, ">", at):
                break
            at = after
        first, last = txt.yview()
        if last - first < 1:
            high = bottom - top
            cv.create_line(right - 2, top + first * high + 3, right - 2, top + last * high - 3, width=4,
                           capstyle="round", fill=t.txt2, tags="note")

    def _edit(self) -> None:
        """A click on the note: type right there."""
        if self._editing:
            return
        self._editing, txt, k = True, self._text_widget, self.k
        self.cv.delete("note")
        self._paint_glass()
        left, top, _r, _b = self._text_box()
        for field in (txt, self._scrollbar):
            self.win.tk.call("raise", field)
        txt.focus_force()
        txt.mark_set("insert", f"@{round((self._px - left) * k)},{round((self._py - top) * k)}")

    def _edited(self, _e=None) -> None:
        if self._editing and self._text_widget is not None:
            self._editing = False
            self._text_widget.tag_remove("sel", "1.0", "end")
            self._hide_field()
            self._paint_glass()
            self._write()

    def _hide_field(self) -> None:
        """Behind the glass, where it still lays out the lines."""
        for field in (self._text_widget, self._scrollbar):
            self.win.tk.call("lower", field, self.cv)       # canvas.lower() is about its drawings

    def _wheel(self, e) -> None:
        if self._text_widget is not None and not self._mode:
            self._text_widget.yview_scroll(int(-e.delta / 120), "units")
            self._write()

    def _on_cursor(self, e) -> None:
        super()._on_cursor(e)
        if not self._mode and not self._edge(e.x, e.y) and (self._hit(e.x, e.y) or {}).get("text"):
            self.cv.config(cursor="xterm")

    def _ensure_text_widget(self, t) -> None:
        SB_W = 4
        tx, ty, x2, y2 = self._text_box()
        tw, th = x2 - tx - SB_W - 4, y2 - ty
        SB_X = x2 - SB_W

        if self._text_widget is None:
            blk = self.mgr.data.get("notes", {})
            from desktop_widgets.theme import ui_font as _uf; ui_font = _uf(self.mgr.data)

            txt = tk.Text(
                self.win,
                font=(ui_font, 10),
                bg=self._paper, fg=t.txt3,
                insertbackground=t.txt,
                selectbackground=t.accent, selectforeground=on_color(t.accent),
                relief="flat", bd=0, spacing1=3, spacing3=3,
                wrap="word", undo=True,
                highlightthickness=0,
                padx=2, pady=0, takefocus=False,
            )

            # Canvas scrollbar — fully themed, no system widget
            sb_cv = tk.Canvas(self.win, width=SB_W, bg=self._paper,
                              highlightthickness=0)
            sb_cv.place(x=SB_X, y=ty,
                        width=SB_W, height=th)

            def _update_sb(*_):
                try:
                    top, bot = txt.yview()
                except Exception:
                    return
                sb_cv.delete("thumb")
                if bot - top >= 1.0:
                    return
                h = sb_cv.winfo_height()
                if h <= 1: return
                sb_cv.create_line(
                    SB_W // 2, int(top * h) + 3, SB_W // 2, int(bot * h) - 3,
                    width=SB_W, capstyle="round",
                    fill=self._theme().txt2, tags="thumb")

            txt.configure(yscrollcommand=lambda *a: (_update_sb(),))
            txt.bind("<MouseWheel>",
                     lambda e: (txt.yview_scroll(int(-1*(e.delta/120)), "units"),
                                _update_sb()))

            # Scrollbar drag
            self._sb_drag_y = None
            def _sb_press(e): self._sb_drag_y = e.y
            def _sb_drag(e):
                if self._sb_drag_y is None: return
                h = sb_cv.winfo_height()
                if h <= 1: return
                dy = (e.y - self._sb_drag_y) / h
                self._sb_drag_y = e.y
                txt.yview_moveto(txt.yview()[0] + dy)
                _update_sb()
            def _sb_release(e): self._sb_drag_y = None
            sb_cv.bind("<ButtonPress-1>",   _sb_press)
            sb_cv.bind("<B1-Motion>",       _sb_drag)
            sb_cv.bind("<ButtonRelease-1>", _sb_release)

            txt.place(x=tx, y=ty, width=tw, height=th)

            saved = blk.get("text", "")
            if saved:
                txt.insert("1.0", saved)
            txt.bind("<<Modified>>", self._on_text_change)
            # Refresh scrollbar after content loads
            txt.after(50, _update_sb)

            self._text_widget  = txt
            self._scrollbar    = sb_cv
            self._update_sb_fn = _update_sb
            self._hide_field()
            txt.bind("<FocusOut>", self._edited)
            txt.bind("<Escape>", lambda e: self.cv.focus_set())
            txt.bind("<Configure>", self._write_soon)

        else:
            # Reposition on resize
            self._text_widget.place(x=tx, y=ty, width=tw, height=th)
            if self._scrollbar:
                self._scrollbar.place(x=SB_X, y=ty, width=SB_W, height=th)
                self._scrollbar.configure(bg=self._paper)
            # Restyle text
            from desktop_widgets.theme import ui_font as _uf; ui_font = _uf(self.mgr.data)
            self._text_widget.configure(
                bg=self._paper, fg=t.txt3, selectforeground=on_color(t.accent),
                insertbackground=t.txt,
                selectbackground=t.accent,
                font=(ui_font, 10),
            )
            if hasattr(self, "_update_sb_fn"):
                self._update_sb_fn()

    def _remove_text_widget(self) -> None:
        for w in (self._text_widget, self._scrollbar):
            if w:
                try: w.destroy()
                except Exception: pass
        self._text_widget = None
        self._scrollbar   = None

    def _on_text_change(self, e=None) -> None:
        if not self._text_widget or not self._text_widget.edit_modified():
            return
        content = self._text_widget.get("1.0", "end-1c")
        self.mgr.data.setdefault("notes", {})["text"] = content
        config.save(self.mgr.data)
        self._text_widget.edit_modified(False)

    def destroy(self) -> None:
        self._remove_text_widget()
        super().destroy()

    def menu_items(self) -> list:
        return [("Clear note", "clear", self._clear)]

    def _clear(self) -> None:
        from desktop_widgets.utils import ask_confirm
        if ask_confirm(self.mgr.root, "Clear all note text?", theme=self._theme()):
            if self._text_widget:
                self._text_widget.delete("1.0", "end")
                self._write()
            self.mgr.data.setdefault("notes", {})["text"] = ""
            config.save(self.mgr.data)
