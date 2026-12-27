"""write_screen.py — Send feedback, from Settings: a problem, an idea or anything else.

What was typed is never lost: when sending fails it stays in the window, and
when the window is closed it is there again the next time (until the app stops).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import desktop_widgets.config as config
from desktop_widgets import theme as th
from desktop_widgets.services import telemetry
from desktop_widgets.theme import R_PANEL, TYPE, on_color
from desktop_widgets.ui import motion, scaled as tk
from desktop_widgets.ui.components import RoundedButton, close_button, open_window
from desktop_widgets.ui.drawing import rounded_rect
from desktop_widgets.ui.edit_widget import segments
from desktop_widgets.version import VERSION

W, H, SIDE = 500, 402, 24
BOX_Y, BOX_H = 116, 188
KINDS = [("problem", "Problem"), ("idea", "Idea"), ("other", "Something else")]
HINTS = {"problem": "What went wrong, and what were you doing?",
         "idea": "What would you like to see or change?",
         "other": "What would you like to say?"}
SMALL = "Sent without your name, with the app and Windows version. We can’t reply."
TROUBLE = {"offline": "That didn’t send. Check your internet and try again.",
           "limit": "That’s a lot for one day. Please send the rest tomorrow.",
           "failed": "That didn’t send. Please try again later."}


class WriteScreen:
    def __init__(self, mgr) -> None:
        self.mgr, self.closed, self.sending = mgr, False, False
        self.t = t = config.get_theme(mgr.data)
        self.kind, draft = getattr(mgr, "feedback_draft", None) or ("problem", "")
        mgr.feedback_draft = None
        self.win, self.cv = open_window(mgr, W, H, t)
        cv = self.cv
        self.win.bind("<Escape>", lambda e: self.close())
        cv.create_text(SIDE, 34, text="Send feedback", anchor="w", font=TYPE["subtitle"], fill=t.txt)
        close_button(cv, W - 44, 12, t, self.close)
        self._choices()
        rounded_rect(cv, SIDE, BOX_Y, W - SIDE, BOX_Y + BOX_H, R_PANEL, fill=t.btn, outline=t.border)
        self.text = tk.Text(cv, bg=t.btn, fg=t.txt, insertbackground=t.txt, selectbackground=t.accent,
                            selectforeground=on_color(t.accent), font=TYPE["body"], relief="flat", wrap="word",
                            highlightthickness=0, borderwidth=0, undo=True)
        cv.create_window(SIDE + 14, BOX_Y + 12, anchor="nw", window=self.text, width=W - 2 * SIDE - 28,
                         height=BOX_H - 24)
        self.hint = tk.Label(cv, bg=t.btn, fg=t.txt2, font=TYPE["body"], cursor="xterm", text=HINTS[self.kind])
        self.hint.bind("<Button-1>", lambda e: self.text.focus_set())
        self.text.insert("1.0", draft)
        self.text.bind("<<Modified>>", self._typed)
        self.text.bind("<Control-Return>", lambda e: (self.send(), "break")[1])
        self.line = cv.create_text(SIDE, BOX_Y + BOX_H + 18, anchor="w", font=TYPE["caption"], fill=t.txt2, text=SMALL)
        self.button = RoundedButton(cv, "Send", self.send, t, accent=True, width=96, height=34)
        cv.create_window(W - SIDE, H - 20, anchor="se", window=self.button)
        self._show_hint()
        self.win.focus_force()
        self.text.focus_set()

    def _choices(self) -> None:
        self.cv.delete("kinds")
        self.cv.create_window(SIDE, 64, anchor="nw", tags="kinds", window=segments(
            self.cv, self.t, KINDS, self.kind, self._choose, W - 2 * SIDE))

    def _choose(self, kind) -> None:
        self.kind = kind
        self.hint.configure(text=HINTS[kind])
        self._choices()
        self.text.focus_set()

    def words(self) -> str:
        return self.text.get("1.0", "end-1c").strip()

    def _typed(self, _event=None) -> None:
        self.text.edit_modified(False)
        self._show_hint()

    def _show_hint(self) -> None:
        self.cv.delete("hint")
        if not self.text.get("1.0", "end-1c"):
            self.cv.create_window(SIDE + 13, BOX_Y + 11, anchor="nw", window=self.hint, tags="hint")

    def _say(self, text, color=None) -> None:
        self.cv.itemconfigure(self.line, text=text, fill=color or self.t.txt2)

    # ── Sending ────────────────────────────────────────────

    def send(self) -> None:
        if self.sending or self.text is None:
            return
        words = self.words()
        if not words:
            self._say("Write something first.", self.t.warn)
            self.text.focus_set()
            return
        self.sending = True
        self._say("Sending…")
        pool = ThreadPoolExecutor(max_workers=1)
        self._answer = pool.submit(telemetry.send_message, self.mgr.data, VERSION, self.kind, words)
        pool.shutdown(wait=False)
        self._wait(words)

    def _wait(self, words) -> None:
        """Tk may only be used here, not where it is being sent."""
        if not self._answer.done():
            self.mgr.root.after(80, lambda: self._wait(words))
            return
        self.sending = False
        result = "failed" if self._answer.exception() else self._answer.result()
        if result == "sent":
            if (getattr(self.mgr, "feedback_draft", None) or ("", words))[1] == words:
                self.mgr.feedback_draft = None      # closed while it was being sent
            config.save(self.mgr.data)              # the install id may be new
            if not self.closed:
                self._thanks()
        elif not self.closed:
            self._say(TROUBLE[result], self.t.warn)

    def _thanks(self) -> None:
        cv, t = self.cv, self.t
        for child in cv.winfo_children():
            child.destroy()
        cv.delete("all")
        self.text = None
        rounded_rect(cv, 0, 0, W, H, th.R_WIN, fill=t.bg, outline=t.border, hard=True)
        close_button(cv, W - 44, 12, t, self.close)
        cv.create_text(W / 2, H / 2 - 58, text=th.ICON["check"], font=(th.ICON_FONT, -34), fill=t.accent)
        cv.create_text(W / 2, H / 2 - 8, text="Thank you", font=TYPE["subtitle"], fill=t.txt)
        cv.create_text(W / 2, H / 2 + 20, text="Your feedback was sent.", font=TYPE["body"], fill=t.txt2)
        cv.create_window(W / 2, H - 20, anchor="s", window=RoundedButton(
            cv, "Close", self.close, t, width=96, height=34))

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        if self.text is not None:
            words = self.words()
            self.mgr.feedback_draft = (self.kind, words) if words else None
        self.mgr.write_screen = None
        motion.vanish(self.win)
