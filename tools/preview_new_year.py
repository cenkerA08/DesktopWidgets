"""Plays the New Year greeting right now, with your own song if there is one.
Changes nothing: the app still shows it at its own time. A click on it or Esc closes it.

    python tools/preview_new_year.py
"""
import sys
import tkinter as tk
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from desktop_widgets.services.dpi import enable_dpi_awareness   # noqa: E402
from desktop_widgets.ui.celebration import Greeting                 # noqa: E402


def main():
    enable_dpi_awareness()
    root = tk.Tk()
    root.withdraw()
    greeting = Greeting(SimpleNamespace(root=root, data={}), 2027)
    greeting.win.bind("<Destroy>", lambda e: root.after(50, root.destroy), add="+")
    root.mainloop()


if __name__ == "__main__":
    main()
