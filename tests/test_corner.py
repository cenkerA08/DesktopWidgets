"""The buttons in the corner: gone until the mouse is there, and search in one line."""
import gc
import tkinter
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from desktop_widgets import config
from desktop_widgets.ui import finder, motion, tray_bar
from desktop_widgets.ui.tray_bar import TrayBar

AREA = (0, 0, 1920, 1032)
CORNER = 1915, 1027


class CornerTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(gc.collect)                             # runs last: the patches know the window too
        self.root = tkinter.Tk()
        self.root.withdraw()
        self.widgets = []
        apps = [{"name": name, "path": rf"C:\none\{name}.exe"} for name in
                ("Steam", "Stardew Valley", "Stellaris", "Studio", "Store", "Stickies", "Paint")]
        self.mgr = SimpleNamespace(root=self.root, data={**config._default(), "groups": [
                                       {"id": 1, "name": "Apps", "apps": apps}]},
                                   all_widgets=lambda: self.widgets, show_add_picker=Mock(), open_settings=Mock(),
                                   open_app=Mock(), open_arranger=Mock(), practice=None)
        for patcher in (patch.object(motion, "enabled", return_value=False), patch.object(config, "save"),
                        patch.object(tray_bar, "area_for", return_value=AREA),
                        patch.object(tray_bar, "widget_scale", return_value=1.0),
                        patch.object(TrayBar, "_on_desktop", side_effect=lambda x, y: self.free),
                        patch.object(tray_bar._user, "GetAsyncKeyState", return_value=0),
                        patch.dict(finder._installed, {"apps": [], "loaded": 9e12})):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.free, self.now = True, 100.0

    def tearDown(self):
        for job in self.root.tk.call("after", "info"):
            self.root.tk.call("after", "cancel", job)
        self.root.destroy()
        self.root = self.mgr = self.widgets = None
        gc.collect()   # free Tk on the main thread

    def bar(self):
        bar = TrayBar(self.mgr)
        for job in (bar._watch_job, bar._hello_job):
            if job is not None:
                bar.win.after_cancel(job)
        return bar

    def look(self, bar, x, y, later=0.0):
        self.now += later
        bar._look(x, y, self.now)
        return bar._shown.target == 1

    def widget(self, *rect):
        return SimpleNamespace(rect=lambda: rect, _mode=None, win=self.root)

    def seen(self, bar):
        return bar._picture().getchannel("A").getbbox()

    def test_nothing_is_there_until_the_mouse_is(self):
        bar = self.bar()
        self.assertIsNone(self.seen(bar))
        self.assertFalse(self.look(bar, 900, 500))
        self.free = False                                       # another app is over the corner
        self.assertFalse(self.look(bar, *CORNER))
        self.free = True
        self.assertTrue(self.look(bar, *CORNER))
        self.assertEqual(self.seen(bar), (314, 0, 360, 154))
        self.assertEqual(bar.image.size, bar.rect()[2:])
        self.assertTrue(self.mgr.data["corner_found"])
        self.assertTrue(self.look(bar, 1880, 870))              # at the upper button
        self.assertTrue(self.look(bar, 900, 500))               # just out of it
        self.assertFalse(self.look(bar, 900, 500, 1))
        self.assertIsNone(self.seen(bar))

    def test_a_widget_in_the_corner_is_not_in_the_way(self):
        self.widgets = [self.widget(1548, 700, 360, 320)]
        bar = self.bar()
        with patch.object(bar, "_come_over") as over:
            self.assertFalse(self.look(bar, 1840, 990, 1))      # using the widget
            self.assertFalse(self.look(bar, *CORNER, 1))        # it has to rest there
            self.assertTrue(self.look(bar, *CORNER, 1))
        over.assert_called_once_with(self.widgets)
        self.widgets[0]._mode = "move"
        self.assertFalse(self.look(bar, *CORNER))

    def test_every_corner(self):
        for corner, spot in (("bottom_right", (1896, 1008)), ("top_left", (24, 24)), ("bottom_left", (24, 1008)),
                             ("top_right", (1896, 24))):
            self.mgr.data["tray_corner"] = corner
            bar = self.bar()
            x, y, w, h = bar.rect()
            self.assertEqual((x if corner.endswith("left") else x + w, y if corner.startswith("top") else y + h), spot)
            self.assertTrue(self.look(bar, 5 if corner.endswith("left") else 1915, 5 if corner.startswith("top") else 1027))
            left, _top, right, _bottom = self.seen(bar)
            self.assertEqual((left + bar._full[0], right - left), (x, w))           # drawn where it says
            cx, cy = bar._middles()["settings"]
            self.assertLess(max(abs(bar._full[0] + cx - spot[0]), abs(bar._full[1] + cy - spot[1])), 24)
            bar.search()
            left, top, right, bottom = self.seen(bar)
            self.assertEqual((left, right), (0, 360))
            bar.end_search()

    def test_the_buttons(self):
        bar = self.bar()
        self.assertIsNone(bar._key_at(337, 131))                # nothing to click while it is gone
        for key, y, action in (("add", 77, self.mgr.show_add_picker), ("settings", 131, self.mgr.open_settings)):
            self.look(bar, 900, 500, 1)
            self.assertTrue(self.look(bar, *CORNER))
            self.assertEqual(bar._key_at(337, y), key)
            bar._hold(key)
            bar._let_go("search")                               # letting go elsewhere is no click
            action.assert_not_called()
            bar._hold(key)
            bar._let_go(key)
            action.assert_called_once()
            self.assertFalse(self.look(bar, *CORNER, 1))        # not back while the mouse stays
        self.assertEqual(bar._middles()["search"], (337, 23))

    def test_search_in_one_line(self):
        bar = self.bar()
        self.look(bar, *CORNER)
        bar._click("search")
        find = bar.finder
        find.query.set("st")
        self.assertEqual(len(find.results), bar.FOUND)
        self.assertEqual(bar._key_at(bar._found_at(4, 5), 131), 4)
        self.assertIsNone(bar._key_at(60, 131))
        find.move(-1)
        self.assertEqual(find.selected, 4)
        find.query.set("a very long name that does not fit in the line")
        self.assertEqual((find.results, self.seen(bar)[0]), ([], 0))
        find.open()                                             # nothing to open
        self.assertIs(bar.finder, find)
        find.query.set("paint")
        bar._hold(0)
        bar._let_go(0)
        self.mgr.open_app.assert_called_once_with(r"C:\none\Paint.exe")
        self.assertIsNone(bar.finder)
        self.assertIsNone(self.seen(bar))
        self.assertFalse(self.look(bar, *CORNER, 1))
        self.look(bar, 900, 500, 1)
        self.assertTrue(self.look(bar, *CORNER, 1))             # and the buttons again
        self.assertEqual(self.seen(bar), (314, 0, 360, 154))

    def test_shows_itself_until_it_is_found(self):
        bar = self.bar()
        bar._say_hello()
        self.assertTrue(self.look(bar, 900, 500))
        self.assertFalse(self.mgr.data["corner_found"])
        bar._bye()
        self.assertFalse(self.look(bar, 900, 500, 1))
        self.mgr.practice = object()                            # "Press + for more" of the first start
        self.assertTrue(self.look(bar, 900, 500, 9))
        self.mgr.data["corner_found"] = True
        with patch.object(TrayBar, "_say_hello") as hello:
            self.assertIsNone(TrayBar(self.mgr)._hello_job)
        hello.assert_not_called()

    def test_moves_without_a_jump_and_stops(self):
        bar = self.bar()
        with patch.object(motion, "enabled", return_value=True), patch.object(bar.win, "after", return_value="job"):
            before = motion._running
            for start, spring in ((lambda: bar._show(True), bar._shown), (bar.search, bar._line),
                                  (bar.end_search, bar._shown)):
                seen = [spring.value]
                start()
                for _ in range(400):
                    seen.append(spring.value)
                    if bar._job is None:
                        break
                    bar._time = tray_bar.time.perf_counter() - 0.008
                    bar._frame()
                self.assertIsNone(bar._job)
                self.assertEqual(motion._running, before)
                self.assertLess(max(abs(b - a) for a, b in zip(seen, seen[1:])), 0.13)
        self.assertIsNone(self.seen(bar))


if __name__ == "__main__":
    unittest.main()
