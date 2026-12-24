import gc
import tkinter as tk
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

from desktop_widgets.ui import celebration
import os
os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')   # layout tests: no animations


class NewYearTests(unittest.TestCase):
    def test_window_is_new_years_eve_evening_to_first_week(self):
        due = celebration.new_year_due
        self.assertEqual(due(datetime(2026, 12, 31, 18, 0)), 2027)
        self.assertEqual(due(datetime(2027, 1, 1, 0, 5)), 2027)
        self.assertEqual(due(datetime(2027, 1, 7, 23, 0)), 2027)
        self.assertIsNone(due(datetime(2026, 12, 31, 17, 59)))
        self.assertIsNone(due(datetime(2027, 1, 8, 9, 0)))
        self.assertIsNone(due(datetime(2026, 7, 1)))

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
        try:
            show = celebration.Fireworks(SimpleNamespace(root=root, data={}), 2027)
            for _ in range(80):                 # ~1.3 s of frames: rockets launch and burst
                show._tick()
            self.assertTrue(show.sparks or show.rockets)
            show.close()
            for _ in range(15):
                root.update(); root.after(20)
            self.assertFalse(show.win.winfo_exists())
        finally:
            root.destroy()
            gc.collect()   # free Tk on the main thread


if __name__ == '__main__':
    unittest.main()
