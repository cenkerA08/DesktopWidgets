"""
notes_widget.py — A note on the desktop. Saved while you type.

A line that starts with a box can be ticked off. The boxes are ordinary
characters in the text (☐ and ☑), so the note stays plain text.
"""
from __future__ import annotations
from typing import TYPE_CHECKING

from desktop_widgets.ui import scaled as tk
from PIL import Image, ImageDraw, ImageFilter

import desktop_widgets.theme as _th
from desktop_widgets.theme import HDR_H, PAD, on_color
from desktop_widgets.widgets.base_widget import BaseWidget
from desktop_widgets.ui.drawing import glyph, rounded_rect
import desktop_widgets.config as config

if TYPE_CHECKING:
    from desktop_widgets.manager import Manager


TODO, DONE = "☐ ", "☑ "
BOX = 13                                # the size of a drawn box


class NotesWidget(BaseWidget):
    KIND = "notes"
    TOOLS = (("checklist", "_add_todo"),)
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
        self._style_lines()
        cv.delete("note")
        self._spots = [s for s in self._spots if "todo" not in s]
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
        name = _th.ui_font(self.mgr.data)
        high = tk.Font(self.win, (name, 10)).height
        while True:
            line = txt.dlineinfo(at)                    # real pixels: x, y, width, height, baseline
            if line is None or line[1] + line[3] > (bottom - top) * k + 2:
                break
            if line[1] >= -1:
                x, y = left + line[0] / k, top + (line[1] + line[4] - ascent) / k
                words, mark = txt.get(at, f"{at} display lineend"), txt.get(f"{at} linestart", f"{at} linestart + 2c")
                if words.startswith((TODO, DONE)):
                    words = words[2:]
                    self._draw_box(x, y + high / 2, mark == DONE, int(at.split(".")[0]))
                    x += (txt.dlineinfo(at)[0] + self._indent()) / k - line[0] / k
                cv.create_text(x, y, text=words, font=(name, 10, "overstrike") if mark == DONE else (name, 10),
                               fill=t.txt2 if mark == DONE else t.txt3, anchor="nw", tags="note")
            after = txt.index(f"{at} + 1 display lines")
            if not txt.compare(after, ">", at):
                break
            at = after
        first, last = txt.yview()
        if last - first < 1:
            high = bottom - top
            cv.create_line(right - 2, top + first * high + 3, right - 2, top + last * high - 3, width=4,
                           capstyle="round", fill=t.txt2, tags="note")

    # ── Things to tick off ─────────────────────────────────

    def _indent(self) -> int:
        """How wide a box and its space are, in screen pixels."""
        from tkinter import font as tkfont
        return tkfont.Font(root=self.win, font=tk.font_at((_th.ui_font(self.mgr.data), 10), self.k)).measure(TODO)

    def _style_lines(self) -> None:
        """Lines with a box: wrapped words start below the words; done ones are struck through."""
        txt, t = self._text_widget, self._theme()
        for tag in ("box", "ticked"):
            txt.tag_remove(tag, "1.0", "end")
        text = txt.get("1.0", "end-1c")
        if "☐" not in text and "☑" not in text:
            return
        txt.tag_configure("box", lmargin2=self._indent() / self.k)
        txt.tag_configure("ticked", overstrike=True, foreground=t.txt2)
        for i, line in enumerate(text.split("\n"), 1):
            if line.startswith((TODO, DONE)):
                txt.tag_add("box", f"{i}.0", f"{i}.end")
                if line.startswith(DONE):
                    txt.tag_add("ticked", f"{i}.2", f"{i}.end")

    def _draw_box(self, x, middle, done: bool, number: int) -> None:
        cv, t, y = self.cv, self._theme(), middle - BOX / 2
        shape = rounded_rect(cv, x + 1, y, x + 1 + BOX, y + BOX, 4, fill=t.accent if done else "",
                             outline=t.accent if done else t.txt2)
        cv.addtag_withtag("note", shape)
        if done:
            glyph(cv, x + 1 + BOX / 2, middle, "check", on_color(t.accent), 9, tags="note")
        self._spots.insert(0, {"x1": x - 5, "y1": middle - 11, "x2": x + BOX + 5, "y2": middle + 11, "todo": number,
                               "click": lambda: self._tick(number)})

    def _tick(self, number: int) -> None:
        txt, at = self._text_widget, f"{number}.0"
        new = {"☐": "☑", "☑": "☐"}.get(txt.get(at))
        if new:
            typing = txt.index("insert")
            txt.replace(at, f"{at} + 1c", new)
            txt.mark_set("insert", typing)
            self._write()

    def _clicked_box(self, e):
        """In the text field, too, a click on a box ticks it."""
        txt = self._text_widget
        at = txt.index(f"@{round(e.x * self.k)},{round(e.y * self.k)}")
        line, column = at.split(".")
        if column in ("0", "1") and e.x * self.k <= self._indent() and txt.get(f"{line}.0", f"{line}.2") in (TODO, DONE):
            self._tick(int(line))
            return "break"

    def _add_todo(self) -> None:
        """A new line with a box, ready to type in."""
        txt = self._text_widget
        text = txt.get("1.0", "end-1c")
        last = text.rsplit("\n", 1)[-1]
        if last not in (TODO, DONE):
            txt.insert("end-1c", TODO if not last.strip() else "\n" + TODO)
        self._edit()
        txt.mark_set("insert", "end-1c")
        txt.see("insert")
        self._style_lines()

    def _enter(self, _e):
        """Enter after a line with a box: another one. After an empty one: no more."""
        txt = self._text_widget
        line = txt.get("insert linestart", "insert lineend")
        if not line.startswith((TODO, DONE)) or txt.compare("insert", "<", "insert linestart + 2c"):
            return None
        if line in (TODO, DONE):
            txt.delete("insert linestart", "insert lineend")
        else:
            txt.insert("insert", "\n" + TODO)
        txt.see("insert")
        self._style_lines()
        return "break"

    def _typed(self, e=None) -> None:
        """[] and - [ ] at the start of a line become a box."""
        txt = self._text_widget
        if e is not None and e.char == " ":
            start = txt.get("insert linestart", "insert")
            box = {"[] ": TODO, "[ ] ": TODO, "- [ ] ": TODO, "[x] ": DONE, "- [x] ": DONE}.get(start.lower())
            if box:
                txt.delete("insert linestart", "insert")
                txt.insert("insert", box)
        self._style_lines()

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
            if self._text_widget.get("end-1c linestart", "end-1c") == TODO:     # an empty box at the end
                self._text_widget.delete("end-1c linestart - 1c", "end-1c")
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
            txt.bind("<Return>", self._enter)
            txt.bind("<KeyRelease>", self._typed)
            txt.bind("<ButtonPress-1>", self._clicked_box)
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
        items = [("Add a checkbox", "checklist", self._add_todo)]
        if any(line.startswith(DONE) for line in self._text_widget.get("1.0", "end-1c").split("\n")):
            items.append(("Remove what is done", "check", self._clear_done))
        return items + [("Clear note", "clear", self._clear)]

    def _clear_done(self) -> None:
        txt = self._text_widget
        lines = txt.get("1.0", "end-1c").split("\n")
        for number in range(len(lines), 0, -1):
            if lines[number - 1].startswith(DONE):
                txt.delete(f"{number}.0", f"{number + 1}.0")
        self._write()

    def _clear(self) -> None:
        from desktop_widgets.utils import ask_confirm
        if ask_confirm(self.mgr.root, "Clear all note text?", theme=self._theme()):
            if self._text_widget:
                self._text_widget.delete("1.0", "end")
                self._write()
            self.mgr.data.setdefault("notes", {})["text"] = ""
            config.save(self.mgr.data)
