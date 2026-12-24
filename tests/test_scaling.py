"""Widgets and windows are as large on 1440p and 4K as they are on 1080p."""
import gc
import os
import tkinter as tk
import unittest
from unittest.mock import patch

os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')   # layout tests: no animations

from desktop_widgets import config
from desktop_widgets.services import arrange, screens
from desktop_widgets.ui import scaled

HD, QHD = (0, 0, 1920, 1040), (1920, 0, 4480, 1392)


class ScaleTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop('DESKTOPWIDGETS_SCALE', None)

    def test_scale_follows_the_screen(self):
        for size, dpi, expected in (((1920, 1080), 96, 1), ((2560, 1440), 96, 4 / 3), ((3840, 2160), 96, 2),
                                    ((3840, 2160), 192, 2), ((1920, 1080), 120, 1.25), ((3440, 1440), 96, 4 / 3),
                                    ((1440, 2560), 96, 4 / 3)):
            self.assertAlmostEqual(screens.scale_for(*size, dpi), expected, places=3, msg=(size, dpi))
        self.assertGreater(screens.scale_for(1366, 768, 96), 0.9)       # never tiny on small screens

    def test_an_old_arrangement_grows_with_its_widgets(self):
        area = (0, 0, 2560, 1392)
        boxes = [{'key': 'corner', 'x': 24, 'y': 24, 'w': 360, 'h': 200},
                 {'key': 'below', 'x': 24, 'y': 236, 'w': 360, 'h': 200},
                 {'key': 'dock', 'x': 862, 'y': 1295, 'w': 836, 'h': 73},
                 {'key': 'right', 'x': 2176, 'y': 24, 'w': 360, 'h': 300}]
        grown = {b['key']: b for b in arrange.grow(boxes, area, 4 / 3)}
        plan = arrange.plan_style('refit', area, list(grown.values()), 4 / 3)
        self.assertFalse(arrange.crowded(plan))
        self.assertAlmostEqual(grown['right']['x'] + 480, 2560 - 32, delta=1)
        self.assertAlmostEqual(grown['dock']['x'] + 836 * 2 / 3, 1280, delta=1)     # still in the middle


class ScaledTkTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.win = scaled.Toplevel(self.root, scale=1.5)

    def tearDown(self):
        self.root.destroy()
        self.root = self.win = None
        gc.collect()

    def test_layout_stays_in_design_units(self):
        self.win.geometry('200x100+30+40')
        cv = scaled.Canvas(self.win, width=200, height=100, highlightthickness=0)
        cv.pack()
        self.root.update()
        self.assertEqual(scaled.size_of(self.win), (300, 150))
        self.assertEqual((cv.winfo_width(), cv.winfo_height()), (200, 100))
        self.assertEqual((self.win.winfo_x(), self.win.winfo_y()), (30, 40))    # places are real pixels
        item = cv.create_rectangle(10, 20, 50, 60)
        self.assertEqual(list(cv.coords(item)), [10, 20, 50, 60])
        self.assertEqual(tk.Canvas.coords(cv, item), [15, 30, 75, 90])

    def test_clicks_arrive_in_design_units(self):
        self.win.geometry('200x100+0+0')
        cv = scaled.Canvas(self.win, width=200, height=100, highlightthickness=0)
        cv.pack()
        seen = []
        cv.bind('<Button-1>', lambda e: seen.append((e.x, e.y)))
        self.root.update()
        cv.event_generate('<Button-1>', x=150, y=75)
        self.root.update()
        self.assertEqual([tuple(round(v) for v in p) for p in seen], [(100, 50)])


class ManagerScaleTests(unittest.TestCase):
    """A 1080p and a 1440p screen next to each other."""
    def setUp(self):
        from desktop_widgets import manager as manager_mod
        data = config._default()
        data['groups'] = [{'id': 1, 'name': 'Left', 'x': 24, 'y': 24, 'units': 2, 'layout': 'icons', 'apps': []},
                          {'id': 2, 'name': 'Right', 'x': 2000, 'y': 32, 'units': 2, 'layout': 'icons', 'apps': []}]
        env = {k: v for k, v in os.environ.items() if k != 'DESKTOPWIDGETS_SCALE'}
        self.patches = [patch.dict(os.environ, env, clear=True), patch.object(config, 'load', return_value=data),
                        patch.object(config, 'save'), patch('desktop_widgets.services.hotkey.Hotkey.set'),
                        patch.object(manager_mod, 'TRAY_OK', False),
                        patch.object(screens, 'work_areas', return_value=[HD, QHD]),
                        patch.object(manager_mod, 'work_areas', return_value=[HD, QHD]),
                        patch.dict(screens._scales, {HD: 1.0, QHD: 4 / 3}, clear=True)]
        for p in self.patches:
            p.start()
        self.mgr = manager_mod.Manager()
        self.left, self.right = self.mgr.wins[1], self.mgr.wins[2]

    def tearDown(self):
        self.left = self.right = None
        self.mgr.root.destroy()
        self.mgr = None
        gc.collect()
        for p in reversed(self.patches):
            p.stop()

    def test_each_widget_takes_the_scale_of_its_screen(self):
        self.assertEqual((self.left.k, self.right.k), (1, 4 / 3))
        self.assertEqual((self.left.W, self.left.H), (self.right.W, self.right.H))
        self.assertAlmostEqual(self.right.rect()[2], self.left.rect()[2] * 4 / 3, delta=1)

    def test_widget_size_and_back_keeps_the_arrangement(self):
        before = [w.rect() for w in (self.left, self.right)]
        self.assertTrue(self.mgr.set_widget_size(1.2))
        self.assertGreater(self.left.rect()[2], before[0][2])
        self.mgr.set_widget_size(1.0)
        self.assertEqual([w.rect() for w in (self.left, self.right)], before)

    def test_moving_to_the_other_screen_changes_the_scale(self):
        blk = self.left._home_block()
        blk.update(x=2600, y=600)
        self.left.restore_home()
        self.assertEqual(self.left.k, 4 / 3)
        self.assertEqual(self.left.rect()[:2], (2600, 600))


if __name__ == '__main__':
    unittest.main()
