"""Once, after the update that brought mascottes: would you like one?"""
import tkinter as tk

from desktop_widgets import config
from desktop_widgets.theme import CHROMA, TYPE
from desktop_widgets.services.screens import area_for
from desktop_widgets.ui import motion
from desktop_widgets.ui.components import paint_shell, RoundedButton
from desktop_widgets.ui.drawing import rounded_rect
from desktop_widgets.ui.mascots import MASCOTS, paint_mascot


def should_offer(data) -> bool:
    return not data.get("mascot") and not data.get("mascot_offered")


def maybe_offer_mascot(mgr) -> bool:
    """Show the offer if this user has no mascotte and was never asked."""
    if not should_offer(mgr.data):
        return False
    mgr.data["mascot_offered"] = True
    config.save(mgr.data)
    MascotOffer(mgr)
    return True


class MascotOffer:
    CARD_W, CARD_H = 112, 104

    def __init__(self, mgr):
        self.mgr = mgr
        self.choice = "ghost"
        t = self.t = config.get_theme(mgr.data)
        left, top, right, bottom = area_for(mgr.root, mgr.root.winfo_pointerx(), mgr.root.winfo_pointery())
        width, height = min(560, right - left - 48), min(470, bottom - top - 48)
        self.bg = tk.Toplevel(mgr.root)
        self.bg.overrideredirect(True)
        self.bg.configure(bg="#000000")
        self.bg.attributes("-alpha", 0.5)
        self.bg.geometry(f"{right - left}x{bottom - top}+{left}+{top}")
        self.win = tk.Toplevel(mgr.root)
        self.win.overrideredirect(True)
        self.win.configure(bg=CHROMA)
        self.win.attributes("-transparentcolor", CHROMA)
        self.win.geometry(f"{width}x{height}+{left + (right - left - width) // 2}+{top + (bottom - top - height) // 2}")
        self.win.bind("<Escape>", lambda e: self.close())
        shell = tk.Canvas(self.win, bg=CHROMA, highlightthickness=0)
        shell.pack(fill="both", expand=True)
        paint_shell(shell, width, height, t, "Meet the mascottes", self.close, "Something fun to try")

        body = tk.Frame(self.win, bg=t.bg)
        body.place(x=28, y=96, width=width - 56, height=height - 170)
        tk.Label(body, text="Pick a little friend for your media player. It dances when music "
                            "plays, hides when it is quiet and peeks over now and then.",
                 bg=t.bg, fg=t.txt2, font=TYPE["body"], wraplength=width - 60, justify="left"
                 ).pack(anchor="w", pady=(0, 12))
        grid = tk.Frame(body, bg=t.bg)
        grid.pack(anchor="w")
        self.cards = {}
        for i, (key, label) in enumerate(k for k in MASCOTS if k[0]):
            cv = tk.Canvas(grid, width=self.CARD_W, height=self.CARD_H, bg=t.bg,
                           highlightthickness=0, cursor="hand2")
            cv.grid(row=i // 4, column=i % 4, padx=(0, 8), pady=(0, 8))
            cv.bind("<ButtonRelease-1>", lambda e, k=key: self.pick(k))
            cv.bind("<Double-Button-1>", lambda e, k=key: (self.pick(k), self.accept()))
            self.cards[key] = (cv, label)
        self._paint_cards()

        footer = tk.Frame(self.win, bg=t.bg)
        footer.place(x=28, y=height - 64, width=width - 56, height=44)
        tk.Label(footer, text="Change it any time in Settings > Appearance.", bg=t.bg, fg=t.txt3,
                 font=TYPE["caption"]).pack(side="left")
        RoundedButton(footer, "Add mascotte", self.accept, t, accent=True).pack(side="right")
        RoundedButton(footer, "No thanks", self.close, t).pack(side="right", padx=(0, 8))
        self.win.lift(self.bg)
        self.win.grab_set()
        self.win.focus_set()

    def _paint_cards(self):
        t = self.t
        for key, (cv, label) in self.cards.items():
            cv.delete("all")
            chosen = key == self.choice
            rounded_rect(cv, 0, 0, self.CARD_W, 80, 8, fill=t.btn,
                         outline=t.accent if chosen else t.border, width=2 if chosen else 1)
            paint_mascot(cv, self.CARD_W // 2, 41, key, 70)
            cv.create_text(2, 93, text=label, anchor="w", fill=t.txt if chosen else t.txt3,
                           font=TYPE["caption"])

    def pick(self, key):
        self.choice = key
        self._paint_cards()

    def accept(self):
        self.mgr.data["mascot"] = self.choice
        config.save(self.mgr.data)
        self.close()

    def close(self):
        try:
            self.win.grab_release()
        except tk.TclError:
            pass
        motion.vanish(self.win)
        motion.vanish(self.bg)
