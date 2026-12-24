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
        super().__init__(mgr)
        blk = self._home_block()
        self.place(blk.get("x", 620), blk.get("y", 60))

    def _home_block(self):
        return self.mgr.data.setdefault("notes", {})

    @property
    def _natural_h(self) -> int:
        return max(120, min(800, int(self._home_block().get("h", _th.UNIT))))

    def _set_height(self, height: int) -> None:
        # In steps that line up with a neighbour of one column.
        step = (_th.UNIT + _th.MARGIN) // 2
        self._home_block()["h"] = max(120, min(800, round((height + _th.MARGIN) / step) * step - _th.MARGIN))

    def _text_box(self):
        return PAD, HDR_H, self.W - PAD, self.H - PAD

    def _tone(self, image, t):
        """A text field can't be see-through: calm the glass behind it to one
        colour, fading out around it, so the field itself is invisible."""
        x1, y1, x2, y2 = (tk.px(v * self.k) for v in self._text_box())
        area = image.crop((x1, y1, x2, y2)).resize((1, 1), Image.Resampling.BOX)
        self._paper = "#%02x%02x%02x" % area.getpixel((0, 0))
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
                padx=2, pady=0,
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
            self.mgr.data.setdefault("notes", {})["text"] = ""
            config.save(self.mgr.data)
