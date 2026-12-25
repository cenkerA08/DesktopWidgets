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

    def test_a_preview_does_not_count_as_seen(self):
        mgr = SimpleNamespace(data={'celebrations': {'new_year': 2027}}, root=None)
        with patch.object(celebration, 'Fireworks') as show, patch('desktop_widgets.config.save'):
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
        return celebration.Fireworks(SimpleNamespace(root=root, data={}), 2027, threaded=False), windows

    def test_fireworks_animate_and_close(self):
        fireworks, windows = self.play()
        for _ in range(45):
            fireworks._tick()
        self.assertTrue(fireworks.show.sparks or fireworks.show.rockets)
        size, opacity, amount = windows[0].shown[-1]
        self.assertEqual((size, opacity), ((1280, 720), 255))       # full screen, no backdrop window
        self.assertEqual(amount, 1280 * 720 * 4)                    # premultiplied BGRA, ready for Windows
        self.assertEqual(len(windows), 5)                           # the sky, the year in three layers, the greeting
        fireworks.close()
        for _ in range(15):
            fireworks._tick()
        self.assertFalse(fireworks.win.winfo_exists())
        self.assertIn('thank you for using DesktopWidgets', celebration.MESSAGE)

    def test_letters_come_and_go(self):
        fireworks, windows = self.play()
        show = fireworks.show
        for at, year, words in ((1.0, 0, 0), (celebration.FORMED + 1, 1, 1), (celebration.FALLS + 0.6, 0, 0)):
            show.time = at
            self.assertEqual(show.shown()[::2], (year, words), at)
        show.time = celebration.END
        self.assertTrue(show.finished)
        fireworks._destroy()

    def test_without_animations_only_the_letters(self):
        fireworks, windows = self.play(animate=False)
        for _ in range(30):
            fireworks._tick()
        self.assertEqual(windows[0].shown, [])
        self.assertEqual(windows[-1].shown[-1][1], 255)
        fireworks._destroy()

    def test_every_year_and_screen_fits(self):
        for w, h, year in ((1280, 680, 2027), (3840, 2080, 2031), (1080, 1880, 2100), (3440, 1400, 2111)):
            show = celebration._Show(w, h, max(0.6, min(2.2, h / 1080, w / 1300)), True, year)
            writing = show.writing
            for image, (x, y) in ((writing.layers[0], writing.at), (writing.words, writing.words_at)):
                self.assertTrue(-60 <= x and x + image.width <= w + 60 and y >= -60 and y + image.height <= h, (w, h))
            self.assertEqual(len(writing.starts), 4)
            for step in range(1, 12):
                show.advance(step * 0.2)
            self.assertIsNotNone(show.trails.getbbox())
            self.assertEqual(len(show.frame()), w * h * 4)
            show.release()

    def test_colour_instead_of_light_on_a_white_wallpaper(self):
        def cover(light):
            show = celebration._Show(1280, 680, 0.7, True, 2027, light)
            show.advance(1.6)
            blue, _green, red, cover = show.picture().split()
            show.release()
            return red.getextrema()[1], cover.getextrema()[1]
        self.assertEqual(cover(True)[1], 255)               # hides the white behind it
        self.assertLess(cover(False)[1], 170)               # shines on what is behind it


if __name__ == '__main__':
    unittest.main()
