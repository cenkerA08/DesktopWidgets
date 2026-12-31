"""Plays the New Year greeting right now: first the hacker joke, with a few
pretend widgets for him to steal, then the show with its song (or your own),
and then the cat that asks for feedback (say no for the battle).
Changes nothing: the app still shows it at its own time. Esc closes it.

    python tools/preview_new_year.py             the joke, then the show
    python tools/preview_new_year.py --show      only the show
    python tools/preview_new_year.py --battle    only the battle after "no thanks"
    python tools/preview_new_year.py --battle 2  only the battle, after feedback that gave 2 (1-5)
"""
import sys
import tkinter as tk
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from desktop_widgets.services.dpi import enable_dpi_awareness   # noqa: E402
from desktop_widgets.ui import celebration                         # noqa: E402


def _pretend_widgets(root) -> list:
    """Coloured cards where widgets would be."""
    w, h = root.winfo_screenwidth(), root.winfo_screenheight()
    out = []
    for x, y, cw, ch, colour, name in ((0.62, 0.08, 0.16, 0.22, "#3d6fd8", "Notes"),
                                       (0.81, 0.08, 0.15, 0.3, "#d8463d", "Media"),
                                       (0.62, 0.34, 0.16, 0.18, "#2f9e62", "Today"),
                                       (0.4, 0.1, 0.18, 0.14, "#8a4fd8", "Apps"),
                                       (0.81, 0.42, 0.15, 0.2, "#d8973d", "Stats")):
        win = tk.Toplevel(root)
        win.overrideredirect(True)
        win.geometry(f"{round(cw * w)}x{round(ch * h)}+{round(x * w)}+{round(y * h)}")
        tk.Label(win, text=name, bg=colour, fg="white", font=("Segoe UI Semibold", 20)).pack(fill="both", expand=True)
        out.append(SimpleNamespace(win=win))
    root.update()
    return out


def _keep_away_from_your_data() -> None:
    """The preview has a pretend config. Answering the cat saves it, and
    feedback is sent: both go to a throwaway file here instead, so your own
    widgets (data.json) are never touched and no feedback goes out."""
    import tempfile
    from desktop_widgets import config
    from desktop_widgets.services import telemetry
    config.DATA_FILE = str(Path(tempfile.mkdtemp(prefix="dw-preview-")) / "data.json")
    telemetry.send_feedback = lambda *a, **k: print("[preview] feedback not sent:", a[2:])
    telemetry.ping = lambda *a, **k: None


def main():
    enable_dpi_awareness()
    _keep_away_from_your_data()
    root = tk.Tk()
    root.withdraw()
    joke = "--show" not in sys.argv
    widgets = _pretend_widgets(root) if joke else []
    mgr = SimpleNamespace(root=root, data={}, all_widgets=lambda: widgets)
    pretend = {widget.win for widget in widgets}

    def done():                                 # the feedback screen may still be open
        if any(isinstance(w, tk.Toplevel) and w not in pretend and w.winfo_viewable() for w in root.winfo_children()):
            root.after(500, done)
        else:
            root.destroy()
    if "--battle" in sys.argv:
        from desktop_widgets.services import screens
        from desktop_widgets.ui.battle import Battle
        left, top, right, bottom = screens.area_for(root, root.winfo_pointerx(), root.winfo_pointery())
        w, h = right - left, bottom - top
        area = SimpleNamespace(left=left, top=top, w=w, h=h, scale=max(0.6, min(2.2, min(h / 1080, w / 1300))))
        after = sys.argv[sys.argv.index("--battle") + 1:]
        rating = int(after[0]) if after and after[0].isdigit() else None
        Battle(mgr, area, on_done=lambda: root.after(50, done), rating=rating)
    else:
        celebration.start(mgr, 2027, on_done=lambda: root.after(50, done), joke=joke)
    root.mainloop()


if __name__ == "__main__":
    main()
