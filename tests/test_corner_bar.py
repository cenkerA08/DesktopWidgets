"""The corner bar: a line that opens near the mouse, and the whole bar for who is new."""
import gc
import tkinter
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from desktop_widgets import config
from desktop_widgets.ui import motion, tray_bar
from desktop_widgets.ui.tray_bar import TrayBar


class CornerBarTests(unittest.TestCase):
    def setUp(self):
        self.root = tkinter.Tk()
        self.root.withdraw()
        self.mgr = SimpleNamespace(root=self.root, data={**config._default(), "bar_used": 3}, practice=None,
                                   settings_screen=None, toggle_launcher=Mock(), show_add_picker=Mock(),
                                   open_settings=Mock())
        for patcher in (patch.object(motion, "enabled", return_value=False), patch.object(config, "save")):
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

    def look(self, bar, near, times=1):
        with patch.object(bar, "_near", return_value=near):
            for _ in range(times):
                bar._watch()
                bar.win.after_cancel(bar._watch_job)

    def test_opens_near_the_mouse_and_closes_after_a_moment(self):
        bar = self.bar()
        self.assertEqual((bar.open, bar._tall.value), (False, 0.0))
        self.look(bar, True)                        # only passing by
        self.look(bar, False)
        self.look(bar, True)
        self.assertFalse(bar.open)
        self.look(bar, True)
        self.assertEqual((bar.open, bar._tall.value), (True, 1.0))
        self.look(bar, False, tray_bar.CLOSE_AFTER - 1)
        self.assertTrue(bar.open)
        self.look(bar, False)
        self.assertEqual((bar.open, bar._tall.value), (False, 0.0))

    def test_line_sits_in_its_corner_and_keeps_the_place_of_the_bar(self):
        bar = self.bar()
        line = bar.rect()
        for corner, spot in (("bottom_right", (104, 39)), ("top_left", (0, 0)), ("bottom_left", (0, 39)),
                             ("top_right", (104, 0))):
            bar.corner = corner
            self.assertEqual(bar._shape(), (*spot, 36, 5))
        bar.turn(True)
        self.assertEqual(bar._shape(), (0, 0, 140, 44))
        self.assertEqual(bar.rect(), line)

    def test_new_people_see_the_bar_until_they_used_it(self):
        self.mgr.data["bar_used"] = 0
        bar = self.bar()
        self.assertTrue(bar.open)
        self.look(bar, False, 10)
        self.assertTrue(bar.open)
        for _ in range(3):
            bar._hold("add")
            bar._let_go("add")
        self.assertEqual(self.mgr.show_add_picker.call_count, 3)
        self.look(bar, False, tray_bar.CLOSE_AFTER)
        self.assertFalse(bar.open)

    def test_turns_halfway_without_a_jump(self):
        bar = self.bar()
        with patch.object(motion, "enabled", return_value=True), patch.object(bar.win, "after", return_value="job"):
            def frames(n):
                seen = []
                for _ in range(n):
                    bar._time = tray_bar.time.perf_counter() - 0.008
                    bar._frame()
                    seen.append((bar._wide.value, bar._tall.value))
                    if bar._job is None:
                        break
                return seen
            before = motion._running
            bar.turn(True)
            up = frames(12)
            self.assertTrue(all(wide > tall for wide, tall in up))          # the line stretches first
            bar.turn(False)
            down = frames(300)
            self.assertIsNone(bar._job)                                     # it stops by itself
            self.assertEqual(motion._running, before)
            steps = [abs(b[i] - a[i]) for a, b in zip(up[-1:] + down, down) for i in (0, 1)]
            self.assertLess(max(steps), 0.13)
            self.assertEqual(down[-1], (0.0, 0.0))

    def test_letting_go_elsewhere_is_no_click(self):
        self.mgr.data["bar_used"] = 0
        bar = self.bar()
        bar._hold("add")
        bar._let_go("settings")
        self.mgr.open_settings.assert_not_called()
        self.mgr.show_add_picker.assert_not_called()

    def test_a_click_on_the_line_does_nothing_yet(self):
        self.bar()._click("settings")
        self.mgr.open_settings.assert_not_called()

    def test_stays_open_for_settings_and_practice(self):
        bar = self.bar()
        self.mgr.settings_screen = SimpleNamespace(closed=False)
        self.look(bar, False)
        self.assertTrue(bar.open)
        self.mgr.settings_screen.closed = True
        self.look(bar, False, tray_bar.CLOSE_AFTER)
        self.assertFalse(bar.open)
        self.mgr.practice = object()
        self.look(bar, False)
        self.assertTrue(bar.open)

    def test_a_window_over_the_corner_keeps_it_closed(self):
        bar = self.bar()
        x, y, w, h = bar.rect()
        user = Mock()
        user.GetAncestor.side_effect = lambda handle, _what: handle
        user.WindowFromPoint.return_value = -1
        for name, near in (("Progman", True), ("WorkerW", True), ("Chrome_WidgetWin_1", False)):
            user.GetClassNameW.side_effect = lambda _h, buffer, _n, name=name: setattr(buffer, "value", name)
            with patch.object(tray_bar, "_user", user), \
                 patch.object(bar.win, "winfo_pointerxy", return_value=(x + w // 2, y + h // 2)):
                self.assertEqual(bar._near(), near, name)
            with patch.object(tray_bar, "_user", user), \
                 patch.object(bar.win, "winfo_pointerxy", return_value=(x - 200, y)):
                self.assertFalse(bar._near())


class UpdateTests(unittest.TestCase):
    def test_who_has_widgets_knows_the_bar(self):
        old = {**config._default(), "design_revision": 8}
        old.pop("bar_used")
        self.assertEqual(config._migrate({**old})["bar_used"], 0)
        group = {"id": 1, "name": "Apps", "apps": []}
        self.assertEqual(config._migrate({**old, "groups": [group]})["bar_used"], 3)
        self.assertEqual(config._migrate({**old, "notes": {"enabled": True}})["bar_used"], 3)


if __name__ == "__main__":
    unittest.main()
