import gc
import tkinter as tk
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

from desktop_widgets.ui import celebration
import os
os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')   # layout tests: no animations
os.environ.setdefault('DESKTOPWIDGETS_SCALE', '1')            # sizes in the tests are for 1080p


class NewYearTests(unittest.TestCase):
    def test_due_from_new_years_eve_6pm_through_january(self):
        due = celebration.new_year_due
        self.assertEqual(due(datetime(2026, 12, 31, 18, 0)), 2027)
        self.assertEqual(due(datetime(2027, 1, 1, 0, 5)), 2027)
        self.assertEqual(due(datetime(2027, 1, 31, 23, 0)), 2027)     # any first launch in January
        self.assertIsNone(due(datetime(2026, 12, 31, 17, 59)))
        self.assertIsNone(due(datetime(2027, 2, 1, 9, 0)))
        self.assertIsNone(due(datetime(2026, 7, 1)))

    def test_watch_shows_it_once_while_running_but_not_over_a_game(self):
        mgr = SimpleNamespace(data={}, root=SimpleNamespace(after=lambda ms, fn: None))
        with patch.object(celebration, 'Fireworks') as show, patch('desktop_widgets.config.save'),              patch.object(celebration, 'new_year_due', return_value=2027):
            with patch.object(celebration, '_fullscreen_app_in_front', return_value=True):
                celebration.watch(mgr)
            self.assertEqual(show.call_count, 0)                       # a game is in front: wait
            with patch.object(celebration, '_fullscreen_app_in_front', return_value=False):
                celebration.watch(mgr)
                celebration.watch(mgr)
            self.assertEqual(show.call_count, 1)                       # once, not every minute

    def test_shown_once_per_year(self):
        mgr = SimpleNamespace(data={}, root=None)
        with patch.object(celebration, 'Fireworks') as show, patch('desktop_widgets.config.save'):
            self.assertTrue(celebration.maybe_celebrate(mgr, datetime(2027, 1, 1)))
            self.assertFalse(celebration.maybe_celebrate(mgr, datetime(2027, 1, 2)))
            self.assertFalse(celebration.maybe_celebrate(mgr, datetime(2027, 3, 1)))
            self.assertTrue(celebration.maybe_celebrate(mgr, datetime(2027, 12, 31, 20)))
        self.assertEqual(show.call_count, 2)
        self.assertEqual(mgr.data['celebrations']['new_year'], 2028)

    def test_fireworks_animate_and_close(self):
        root = tk.Tk(); root.withdraw()
        shown = []

        class Window:                     # capture frames instead of covering the screen
            def __init__(self, root, *a, **k):
                self.win = tk.Toplevel(root); self.win.withdraw()
            def show_bytes(self, data, w, h, opacity=255):
                shown.append(((w, h), opacity, len(data)))
            def destroy(self):
                self.win.destroy()
        try:
            with patch('desktop_widgets.ui.layered.LayeredWindow', Window),                  patch('desktop_widgets.services.screens.area_for', return_value=(0, 0, 1280, 720)),                  patch('desktop_widgets.ui.motion.enabled', return_value=True):
                show = celebration.Fireworks(SimpleNamespace(root=root, data={}), 2027, threaded=False)
                for _ in range(60):             # ~2 s of frames: rockets launch and burst
                    show._tick()
                self.assertTrue(show.sparks or show.rockets)
                self.assertEqual(shown[-1][0], (1280, 720))     # full screen, no backdrop window
                self.assertEqual(shown[-1][2], 1280 * 720 * 4)  # premultiplied BGRA, ready for Windows
                show.close()
                for _ in range(15):
                    show._tick()
            self.assertFalse(show.win.winfo_exists())
            self.assertIn('thank you for using DesktopWidgets', celebration.MESSAGE)
        finally:
            root.destroy()
            gc.collect()   # free Tk on the main thread


if __name__ == '__main__':
    unittest.main()
