"""Quick launcher search."""
import gc
import unittest
from unittest.mock import patch

from desktop_widgets import config
from desktop_widgets.services import search
import desktop_widgets.manager as manager_mod
import os
os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')   # layout tests: no animations
os.environ.setdefault('DESKTOPWIDGETS_SCALE', '1')            # sizes in the tests are for 1080p


def _data():
    d = config._default()
    d["groups"] = [
        {"id": 1, "name": "Racing", "x": 100, "y": 100, "cols": 4, "collapsed": False, "theme_override": None,
         "apps": [{"path": r"C:\g\forza.exe", "name": "Forza Horizon 5"},
                  {"path": r"C:\g\ac.exe", "name": "Assetto Corsa"}]},
        {"id": 2, "name": "Story", "x": 600, "y": 100, "cols": 4, "collapsed": False, "theme_override": None,
         "apps": [{"path": r"C:\g\rdr2.exe", "name": "Red Dead Redemption 2"},
                  {"path": r"C:\g\far.exe", "name": "Far Cry 4"}]},
    ]
    d["next_id"] = 10
    return d


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.items = search.collect(_data(), installed=[
            {"path": r"C:\Windows\notepad.exe", "name": "Notepad"},
            {"path": r"C:\g\forza.exe", "name": "Forza Horizon 5"}])     # duplicate of a folder app

    def names(self, query, usage=None):
        return [i["name"] for i in search.search(self.items, query, usage)]

    def test_prefix_word_initials_and_letters_in_order(self):
        self.assertEqual(self.names("forza")[0], "Forza Horizon 5")
        self.assertEqual(self.names("horiz")[0], "Forza Horizon 5")     # start of a later word
        self.assertEqual(self.names("rdr")[0], "Red Dead Redemption 2")  # initials
        self.assertEqual(self.names("frza")[0], "Forza Horizon 5")      # letters in order
        self.assertEqual(self.names("zzzz"), [])
        self.assertEqual(self.names("rdr"), ["Red Dead Redemption 2"])  # no loose extras

    def test_installed_duplicates_are_dropped_and_folder_shows_as_subtitle(self):
        forza = [i for i in self.items if i["name"] == "Forza Horizon 5"]
        self.assertEqual(len(forza), 1)
        self.assertEqual(forza[0]["sub"], "Racing")
        self.assertEqual(self.names("note")[0], "Notepad")

    def test_usage_ranks_higher_and_fills_recent(self):
        data = {}
        for _ in range(5):
            search.record_launch(data, r"C:\g\far.exe")
        self.assertEqual(self.names("f", data["usage"])[0], "Far Cry 4")
        self.assertEqual(self.names("", data["usage"]), ["Far Cry 4"])


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.patches = [patch.object(config, "save"), patch.object(config, "load", return_value=_data()),
                        patch.object(manager_mod, "TRAY_OK", False),
                        patch("desktop_widgets.services.apps.repair_missing_shortcuts", return_value=False),
                        # A fixed 1920x1080 desktop: the build machine's screen is only 1024x768,
                        # where widgets are (rightly) kept on screen and positions would differ.
                        patch("desktop_widgets.services.screens.work_areas",
                              return_value=((0, 0, 1920, 1040),))]
        for p in self.patches:
            p.start()
        self.mgr = manager_mod.Manager()

    def tearDown(self):
        self.mgr.root.destroy()
        self.mgr = None
        gc.collect()   # free Tk on the main thread
        for p in self.patches:
            p.stop()

    def test_launcher_opens_and_closes(self):
        self.mgr.toggle_launcher()
        self.assertIsNotNone(self.mgr.launcher)
        self.mgr.launcher.query.set("forza")
        self.assertEqual(self.mgr.launcher.results[0]["name"], "Forza Horizon 5")
        with patch.object(manager_mod, "launch_app") as launch:
            self.mgr.launcher.open()
        launch.assert_called_once_with(r"C:\g\forza.exe")
        self.assertIsNone(self.mgr.launcher)
        self.assertEqual(self.mgr.data["usage"][r"C:\g\forza.exe"]["count"], 1)


if __name__ == "__main__":
    unittest.main()
