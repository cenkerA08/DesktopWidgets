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
        with patch.object(celebration, 'Greeting') as show, patch('desktop_widgets.config.save'),              patch.object(celebration, 'new_year_due', return_value=2027):
            with patch.object(celebration, '_fullscreen_app_in_front', return_value=True):
                celebration.watch(mgr)
            self.assertEqual(show.call_count, 0)                       # a game is in front: wait
            with patch.object(celebration, '_fullscreen_app_in_front', return_value=False):
                celebration.watch(mgr)
                celebration.watch(mgr)
            self.assertEqual(show.call_count, 1)                       # once, not every minute

    def test_shown_once_per_year(self):
        mgr = SimpleNamespace(data={}, root=None)
        with patch.object(celebration, 'Greeting') as show, patch('desktop_widgets.config.save'):
            self.assertTrue(celebration.maybe_celebrate(mgr, datetime(2027, 1, 1)))
            self.assertFalse(celebration.maybe_celebrate(mgr, datetime(2027, 1, 2)))
            self.assertFalse(celebration.maybe_celebrate(mgr, datetime(2027, 3, 1)))
            self.assertTrue(celebration.maybe_celebrate(mgr, datetime(2027, 12, 31, 20)))
        self.assertEqual(show.call_count, 2)
        self.assertEqual(mgr.data['celebrations']['new_year'], 2028)

    def test_a_preview_does_not_count_as_seen(self):
        mgr = SimpleNamespace(data={'celebrations': {'new_year': 2027}}, root=None)
        with patch.object(celebration, 'Greeting') as show, patch('desktop_widgets.config.save'):
            self.assertTrue(celebration.maybe_celebrate(mgr, datetime(2026, 12, 26), force=True))
            self.assertFalse(celebration.maybe_celebrate(mgr, datetime(2026, 12, 31, 12)))
            self.assertTrue(celebration.maybe_celebrate(mgr, datetime(2026, 12, 31, 18)))
            self.assertFalse(celebration.maybe_celebrate(mgr, datetime(2026, 12, 31, 19)))
        self.assertEqual(show.call_count, 2)

    def play(self, animate=True):
        """The whole greeting without covering the screen: what was shown on each window."""
        root = tk.Tk(); root.withdraw()
        windows = []

        class Window:
            def __init__(self, root, x, y, w, h, **k):
                self.win = tk.Toplevel(root); self.win.withdraw()
                self.x, self.y = x, y
                self.size, self.shown = (w, h), []
                windows.append(self)
            def show_bytes(self, data, w, h, opacity=255):
                self.shown.append(((w, h), opacity, len(data)))
            def destroy(self):
                self.win.destroy()
        def end():
            root.destroy()
            gc.collect()   # free Tk on the main thread
        self.addCleanup(end)
        for patcher in (patch('desktop_widgets.ui.layered.LayeredWindow', Window),
                        patch('desktop_widgets.services.screens.area_for', return_value=(0, 0, 1280, 720)),
                        patch('desktop_widgets.ui.motion.enabled', return_value=animate)):
            patcher.start()
            self.addCleanup(patcher.stop)
        return celebration.Greeting(SimpleNamespace(root=root, data={}), 2027, threaded=False), windows

    def test_cats_go_around_and_it_closes(self):
        greeting, windows = self.play()
        for _ in range(180):
            greeting._tick()
        show = greeting.show
        self.assertEqual(len(windows), 1 + show.count + 5)          # the clock, cats, the year in three layers, words, thumb
        cats = windows[1:1 + show.count]
        self.assertTrue(all(cat.shown[-1][1] == 255 or cat.shown[-1][0] == (1, 1) for cat in cats))
        self.assertGreater(sum(cat.shown[-1][1] for cat in cats), 255 * 5)
        (w, h), opacity, amount = windows[-1].shown[-1]             # the thumb is up, and stops at the bottom edge
        self.assertEqual((w, opacity, amount), (show.thumb_size[0], 255, w * h * 4))
        self.assertEqual(windows[-1].y + h, 720)
        greeting.close()
        for _ in range(15):
            greeting._tick()
        self.assertFalse(greeting.win.winfo_exists())
        self.assertIn('thank you for using DesktopWidgets', celebration.MESSAGE)

    def test_it_ends_by_itself_with_nothing_left(self):
        from desktop_widgets.ui import motion
        before = motion._running
        greeting, windows = self.play()
        for _ in range(round(celebration.END * 30) - 6):
            greeting._tick()
        self.assertEqual({window.shown[-1][1] for window in windows[1:]}, {0})      # all gone before the end
        for _ in range(10):
            greeting._tick()
        self.assertFalse(greeting.win.winfo_exists())
        self.assertEqual(motion._running, before)

    def test_without_animations_no_cats_run_around(self):
        greeting, windows = self.play(animate=False)
        for _ in range(30):
            greeting._tick()
        self.assertEqual(len(windows), 6)
        self.assertEqual([w.shown[-1][1] for w in windows[-2:]], [255, 255])        # the greeting and the thumb
        greeting._destroy()

    def test_every_year_and_screen_fits(self):
        for w, h, year in ((1280, 680, 2027), (3840, 2080, 2031), (1080, 1880, 2100), (3440, 1400, 2111)):
            show = celebration._Show(w, h, max(0.6, min(2.2, h / 1080, w / 1300)), True, year)
            writing = show.writing
            for image, (x, y) in ((writing.layers[0], writing.at), (writing.words, writing.words_at)):
                self.assertTrue(-60 <= x and x + image.width <= w + 60 and y >= -60 and y + image.height <= h, (w, h))
            self.assertEqual({len(p) for p in show.pictures}, {show.size ** 2 * 4})
            self.assertLessEqual(show.thumb_size[0], w)
            steps = [show.track.spot(show.track.length * i / 400 - show.track.way_in) for i in range(900)]
            for (x, y), (x2, y2) in zip(steps, steps[1:]):          # no jumps, and never over the edge
                self.assertLess(abs(x - x2) + abs(y - y2), show.track.length / 400 * 1.5)
                self.assertTrue(show.size / 2 <= x <= w - show.size / 2 and y >= show.size / 2)


if __name__ == '__main__':
    unittest.main()
