"""Widgets keep their saved layout when Windows reports the wrong screen at sign-in."""
import gc
import unittest
from unittest.mock import patch

from desktop_widgets import config
import desktop_widgets.manager as manager_mod
import os
os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')   # layout tests: no animations
os.environ.setdefault('DESKTOPWIDGETS_SCALE', '1')            # sizes in the tests are for 1080p

SMALL = ((0, 0, 1024, 728),)                         # display not ready yet
REAL = ((0, 0, 2560, 1392), (2560, 0, 4480, 1040))   # both monitors up


def _data():
    d = config._default()
    d["groups"] = [
        {"id": 1, "name": "Programs", "apps": [{"path": r"C:\Windows\notepad.exe", "name": "A"}],
         "x": 1800, "y": 900, "cols": 4, "collapsed": False, "theme_override": None},
        {"id": 2, "name": "Games", "apps": [], "x": 3000, "y": 200, "cols": 4,
         "collapsed": False, "theme_override": None},
    ]
    d["notes"].update(enabled=True, x=2200, y=300, w=300, h=400)
    return d


class BootLayoutTests(unittest.TestCase):
    def setUp(self):
        self.areas = SMALL
        self.saved = _data()
        self.patches = [
            patch.object(config, "save"),
            patch.object(config, "load", return_value=self.saved),
            patch.object(manager_mod, "TRAY_OK", False),
            patch("desktop_widgets.services.apps.repair_missing_shortcuts", return_value=False),
            patch("desktop_widgets.services.screens.work_areas", side_effect=lambda root: self.areas),
            patch.object(manager_mod, "work_areas", side_effect=lambda root: self.areas),
        ]
        for p in self.patches:
            p.start()
        self.mgr = manager_mod.Manager()

    def tearDown(self):
        self.mgr.root.destroy()
        self.mgr = None
        gc.collect()   # free Tk on the main thread
        for p in self.patches:
            p.stop()

    def test_widgets_return_home_when_real_screens_appear(self):
        programs = self.mgr.wins[1]
        self.assertLess(programs._win_x(), 1024)           # squeezed onto the small screen
        self.areas = REAL
        self.mgr._check_screens()
        self.assertEqual((programs._win_x(), programs._win_y()), (1800, 900))
        self.assertEqual((self.mgr.wins[2]._win_x(), self.mgr.wins[2]._win_y()), (3000, 200))
        notes = self.mgr.notes_win
        self.assertEqual((notes._win_x(), notes._win_y(), notes.H), (2200, 300, 400))

    def test_tidying_after_an_update_waits_for_the_real_screens(self):
        self.saved["tidy_once"] = True
        self.mgr._tidy_after_update()                        # their screens are not there yet
        self.assertEqual(self.saved["groups"][1]["x"], 3000)
        self.assertTrue(self.saved["tidy_once"])
        self.areas = REAL
        self.mgr._check_screens()
        self.assertNotIn("tidy_once", self.saved)
        self.assertGreater(self.saved["groups"][1]["x"], 2560)          # still on the second screen

    def test_saved_layout_is_not_overwritten_while_screen_is_wrong(self):
        self.mgr._screen_areas = REAL                        # pretend the screen just shrank
        self.mgr._check_screens()
        self.assertEqual((self.saved["groups"][0]["x"], self.saved["groups"][0]["y"]), (1800, 900))
        self.assertEqual((self.saved["notes"]["x"], self.saved["notes"]["h"]), (2200, 400))


if __name__ == "__main__":
    unittest.main()
