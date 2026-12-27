"""The search bar in the corner: as wide as there is room, never in a widget's way."""
import gc
import tkinter
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from desktop_widgets import config
from desktop_widgets.ui import motion, tray_bar
from desktop_widgets.ui.tray_bar import TrayBar

AREA = (0, 0, 1920, 1032)


class SearchBarTests(unittest.TestCase):
    def setUp(self):
        self.root = tkinter.Tk()
        self.root.withdraw()
        self.rects, self.widget = [], SimpleNamespace(_mode=None)
        self.mgr = SimpleNamespace(root=self.root, data=config._default(), all_rects=lambda: self.rects,
                                   all_widgets=lambda: [self.widget], toggle_launcher=Mock(),
                                   show_add_picker=Mock(), open_settings=Mock())
        for patcher in (patch.object(motion, "enabled", return_value=False),
                        patch.object(tray_bar, "area_for", return_value=AREA),
                        patch.object(tray_bar, "widget_scale", return_value=1.0)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        self.root.destroy()
        self.root = self.mgr = None
        gc.collect()   # free Tk on the main thread

    def bar(self):
        bar = TrayBar(self.mgr)
        bar.win.after_cancel(bar._watch_job)
        return bar

    def look(self, bar):
        bar._watch()
        bar.win.after_cancel(bar._watch_job)

    def test_as_wide_as_a_widget_and_small_when_one_is_in_the_way(self):
        bar = self.bar()
        self.assertEqual(bar.rect(), (1536, 964, 360, 44))
        self.rects = [(1536, 700, 360, 252)]                    # a widget right above it, with the usual gap
        self.look(bar)
        self.assertTrue(bar.wide)
        self.rects = [(1500, 800, 200, 208)]                    # over the search field
        self.widget._mode = "move"                              # still being dragged
        self.look(bar)
        self.assertTrue(bar.wide)
        self.widget._mode = None
        self.look(bar)
        self.assertEqual(bar.rect(), (1756, 964, 140, 44))      # the place it always had
        self.assertEqual(bar.image.size, (140, 44))
        self.rects = []
        self.look(bar)
        self.assertEqual(bar.rect(), (1536, 964, 360, 44))
        self.assertEqual(bar.image.size, (360, 44))

    def test_every_corner(self):
        for wide in (True, False):
            for corner, spot in (("bottom_right", (1896, 1008)), ("top_left", (24, 24)), ("bottom_left", (24, 1008)),
                                 ("top_right", (1896, 24))):
                self.mgr.data["tray_corner"] = corner
                self.rects = [] if wide else [(700 if corner.endswith("right") else 200, 0, 900, 1032)]
                bar = self.bar()
                x, y, w, h = bar.rect()
                self.assertEqual((x if corner.endswith("left") else x + w, y if corner.startswith("top") else y + h), spot)
                self.assertEqual((bar.wide, bar.rect_in(corner)), (wide, bar.rect()))
                alpha = bar._picture().getchannel("A").getbbox()
                self.assertEqual((alpha[0] + bar._full[0], alpha[2] - alpha[0]), (x, w))    # drawn where it says

    def test_all_of_it_can_be_clicked(self):
        for rects in ([], [(1500, 800, 200, 208)]):
            self.rects = rects
            bar = self.bar()
            left = bar._shape()[0]
            for x, key in ((left + 20, "search"), (left + bar.rect()[2] - 100, "search"),
                           (bar.W - 70, "add"), (bar.W - 26, "settings")):
                self.assertEqual(bar._key_at(x), key)
        for key, action in (("search", self.mgr.toggle_launcher), ("add", self.mgr.show_add_picker),
                            ("settings", self.mgr.open_settings)):
            bar._hold(key)
            bar._let_go(key)
            action.assert_called_once()
        bar._hold("add")                                        # letting go elsewhere is no click
        bar._let_go("settings")
        self.mgr.open_settings.assert_called_once()
        self.mgr.show_add_picker.assert_called_once()

    def test_grows_without_a_jump_and_stops(self):
        bar = self.bar()
        self.rects = [(1500, 800, 200, 208)]
        with patch.object(motion, "enabled", return_value=True), patch.object(bar.win, "after", return_value="job"):
            before = motion._running
            bar._watch_job = None
            bar._watch()
            seen = [1.0]
            for _ in range(300):
                bar._time = tray_bar.time.perf_counter() - 0.008
                bar._frame()
                seen.append(bar._wide.value)
                if bar._job is None:
                    break
            self.assertIsNone(bar._job)
            self.assertEqual(motion._running, before)
            self.assertEqual(seen[-1], 0.0)
            self.assertLess(max(abs(b - a) for a, b in zip(seen, seen[1:])), 0.13)

    def test_the_old_mark_is_forgotten(self):
        self.assertNotIn("bar_used", config._migrate({**config._default(), "design_revision": 8, "bar_used": 3}))


if __name__ == "__main__":
    unittest.main()
