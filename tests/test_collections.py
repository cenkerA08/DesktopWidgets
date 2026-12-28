"""Collections: groups of games as piles that open in place."""
import gc
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from desktop_widgets import config
import desktop_widgets.manager as manager_mod
from desktop_widgets.ui import motion, piles
from desktop_widgets.widgets import piles_widget
from desktop_widgets.widgets.piles_widget import PilesWidget
from desktop_widgets.widgets.stack_widget import StackWidget
os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')   # layout tests: no animations
os.environ.setdefault('DESKTOPWIDGETS_SCALE', '1')            # sizes in the tests are for 1080p


def _game(i):
    return {"path": rf"C:\none\{i}.url", "name": f"Game {i}", "launch": f"steam://rungameid/{i}"}


def _data():
    d = config._default()
    d["groups"] = [{"id": 1, "name": "Racing", "apps": [_game(i) for i in range(1, 4)]},
                   {"id": 2, "name": "Shooters", "apps": [_game(i) for i in range(10, 25)]},
                   {"id": 3, "name": "Empty", "apps": []},
                   {"id": 4, "name": "Tools", "apps": [{"path": r"C:\none\a.exe", "name": "A"}],
                    "x": 900, "y": 60, "units": 2, "layout": "icons"}]
    d["stacks"] = [{"id": 9, "name": "Games", "look": "piles", "groups": [1, 2, 3], "active": 0, "units": 2, "x": 60, "y": 60}]
    d["next_id"] = 10
    return d


class LayoutTests(unittest.TestCase):
    def test_every_group_has_a_pile_and_the_last_row_is_filled(self):
        for units in (2, 3, 4):
            for count in range(1, 13):
                rows = piles.layout(count, units)
                self.assertEqual(sum(rows), count)
                self.assertLessEqual(max(rows), units)
                w, h = 186 * units, piles.height(count, units)
                groups = [{"name": "A", "apps": []}] * count
                scene = piles.Scene(groups, [[]] * count, None, config.get_theme(config._default()), w, h, 1, units)
                self.assertEqual(len(scene.boxes), count)
                for x, y, bw, bh in scene.boxes:
                    self.assertGreaterEqual(min(x, y), piles.PAD - 0.01)
                    self.assertLessEqual(x + bw, w - piles.PAD + 0.01)
                    self.assertLessEqual(y + bh, h - piles.PAD + 0.01)
                self.assertGreaterEqual(scene.hero[3], 100)         # room for the large picture

    def test_the_game_played_last_comes_first_and_the_rest_keep_their_order(self):
        apps = [_game(i) for i in range(5)]
        self.assertEqual(piles.order(apps, lambda a: {"last_played": 7 if a is apps[3] else 0}), [3, 0, 1, 2, 4])

    def test_only_steam_games_have_a_steam_number(self):
        self.assertEqual(piles.appid(_game(730)), "730")
        self.assertEqual(piles.appid({"path": r"C:\a.exe"}), "")
        self.assertEqual(piles.appid({"path": "x.url", "launch": "com.epicgames.launcher://apps/x"}), "")


class CollectionsTests(unittest.TestCase):
    def setUp(self):
        self.patches = [patch.object(config, "save"), patch.object(config, "load", return_value=_data()),
                        patch.object(manager_mod, "TRAY_OK", False), patch.object(manager_mod, "launch_app"),
                        patch.dict(piles_widget._steam, {"stamp": None, "games": {"12": {"last_played": 50, "minutes": 90}}}),
                        patch.object(piles_widget, "_look_at_steam", return_value=False),
                        patch.object(piles.steam, "art", return_value={}),
                        patch("desktop_widgets.services.apps.repair_missing_shortcuts", return_value=False)]
        started = [p.start() for p in self.patches]
        self.launch = started[3]
        self.mgr = manager_mod.Manager()
        self.widget = self.mgr.stack_wins[9]

    def tearDown(self):
        self.mgr.root.destroy()
        self.mgr = self.widget = None
        gc.collect()   # free Tk on the main thread
        for p in self.patches:
            p.stop()

    def spot(self, key):
        return next(s for s in self.widget._spots if s.get("key") == key)

    def click(self, key):
        s, e = self.spot(key), SimpleNamespace(x_root=0, y_root=0)
        e.x, e.y = (s["x1"] + s["x2"]) / 2, (s["y1"] + s["y2"]) / 2
        self.widget._on_press(e)
        self.widget._on_release(e)

    def test_opens_in_place_and_closes_again(self):
        w, size = self.widget, self.widget.rect()
        self.assertIsInstance(w, PilesWidget)
        self.click(("pile", 1))
        self.assertTrue(w.opened)
        self.assertEqual((w.group["name"], w._p.value, w.rect()), ("Shooters", 1.0, size))
        self.assertEqual(w._scene.orders[1][0], 2)              # Game 12, which Steam says was played last
        self.click("back")
        self.assertEqual((w.opened, w._p.value), (False, 0.0))

    def test_a_double_click_on_a_pile_does_not_start_a_game(self):
        self.click(("pile", 1))
        self.click(("app", 2))
        self.launch.assert_not_called()
        self.widget._since -= 1
        self.click(("app", 2))
        self.click(("app", 2))                                  # the second click of a double-click
        self.launch.assert_called_once_with(r"C:\none\12.url")
        self.assertIsNotNone(self.widget._close_job)            # and it closes in a moment

    def test_the_wheel_reaches_every_game(self):
        w = self.widget
        w.open(1)
        seen = set()
        for _ in range(12):
            seen |= {s["idx"] for s in w._spots if "idx" in s}
            w._wheel(SimpleNamespace(delta=-120, x=0, y=0, state=0))
        self.assertEqual(seen, set(range(15)))
        self.assertEqual(w._shift.target, w._furthest())
        last = max(s["x2"] for s in w._spots if s.get("key", ("",))[0] == "app" and s["y1"] > w._scene.hero[1] + 1)
        self.assertLessEqual(last, w.W)

    def test_apps_dropped_on_a_pile_go_there(self):
        w = self.widget
        x, y, bw, bh = w._scene.boxes[2]
        at = w._win_x() + round((x + bw / 2) * w.k), w._win_y() + round((y + bh / 2) * w.k)
        target = self.mgr.find_group_widget_at(*at)
        self.assertIs(target, w)
        self.mgr.move_app_to_group(self.mgr.group(4)["apps"][0], 4, target)
        self.assertEqual([a["name"] for a in self.mgr.group(3)["apps"]], ["A"])
        self.assertEqual(self.mgr.group(4)["apps"], [])

    def test_changes_to_tabs_and_back_with_the_same_groups(self):
        tabs = self.mgr.set_look(self.widget, "tabs")
        self.assertIs(type(tabs), StackWidget)
        self.assertEqual(self.mgr.data["stacks"][0]["groups"], [1, 2, 3])
        self.assertIsInstance(self.mgr.set_look(tabs, "piles"), PilesWidget)
        self.assertEqual(len(self.mgr.data["stacks"]), 1)

    def test_tabs_from_before_stay_tabs(self):
        d = _data()
        del d["stacks"][0]["look"]
        self.assertNotIn("look", config._migrate(d)["stacks"][0])
        self.assertIs(type(self.mgr._create_stack(d["stacks"][0])), StackWidget)

    def test_every_moment_can_be_drawn_also_without_covers(self):
        w = self.widget
        for which in range(3):
            for p in (0, 0.01, 0.3, 0.6, 0.99, 1):
                out = w._scene.draw(Image.new("RGBA", (w.W, w.H), "#203040"), p, which, 30, lambda key: 0.5, 1)
                self.assertEqual(out.size, (w.W, w.H))

    def test_piles_that_stay_still_look_as_if_drawn_again(self):
        w, still = self.widget, {}
        glass = Image.new("RGBA", (w.W, w.H), "#203040")
        for lit in ({}, {0: 1.0}, {0: 0.4, 1: 0.9}, {}):
            hover = lambda key: lit.get(key[1], 0.0)
            self.assertEqual(w._scene.draw(glass.copy(), hover=hover, still=still).tobytes(),
                             w._scene.draw(glass.copy(), hover=hover).tobytes())

    def test_animations_end(self):
        w = self.widget
        with patch.dict(os.environ, {"DESKTOPWIDGETS_REDUCED_MOTION": "0"}):
            before = motion._running
            w.open(1)
            for _ in range(400):
                if w._frame_job is None:
                    break
                w.win.after_cancel(w._frame_job)
                w._frame_last -= 0.02
                w._frame()
            self.assertEqual((w._p.value, w._frame_job, motion._running), (1.0, None, before))


if __name__ == "__main__":
    unittest.main()
