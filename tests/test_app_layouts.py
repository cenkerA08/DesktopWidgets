import gc
import os
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from desktop_widgets import config
from desktop_widgets.ui.app_cards import bento
from desktop_widgets.widgets.dock_widget import DockWidget
from desktop_widgets.widgets.group_widget import GroupWidget
os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')   # layout tests: no animations
os.environ.setdefault('DESKTOPWIDGETS_SCALE', '1')            # sizes in the tests are for 1080p


class BentoPackingTests(unittest.TestCase):
    def test_every_app_gets_a_tile_and_there_are_no_holes(self):
        for cols in range(1, 13):
            for count in range(1, 60):
                for hug, fill in ((True, 0), (False, 0), (False, 5)):
                    width, rows, slots = bento(count, cols, hug, fill)
                    cells = [(s.col + a, s.row + b) for s in slots for a in range(s.w) for b in range(s.h)]
                    self.assertEqual(len(slots), count)
                    self.assertEqual(len(cells), len(set(cells)), 'tiles overlap')
                    self.assertEqual(len(cells), width * rows, (count, cols, hug, fill))
                    self.assertLessEqual(width, cols)

    def test_first_app_is_big_and_tiles_are_not_stretched(self):
        for count in range(4, 40):
            slots = bento(count, 5)[2]
            self.assertEqual(slots[0].kind, 'big')
            self.assertTrue(all(s.kind != 'big' and s.w <= 3 for s in slots[1:]))

    def test_more_apps_never_need_fewer_rows(self):      # App tabs are sized for the fullest tab
        for cols in range(1, 13):
            rows = [bento(n, cols, hug=False)[1] for n in range(1, 60)]
            self.assertEqual(rows, sorted(rows))


class AppsWidgetTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk(); self.root.withdraw()
        apps = [{'name': f'App {i}', 'path': f'C:/none/{i}.exe'} for i in range(6)]
        data = config._default()
        data['groups'] = [{'id': 1, 'name': 'Apps', 'apps': apps, 'units': 2, 'layout': 'tiles', 'x': 20, 'y': 20}]
        data['usage'] = {'C:/none/3.exe': {'count': 9, 'last': 1}}
        self.group = data['groups'][0]
        self.mgr = SimpleNamespace(root=self.root, data=data, open_app=Mock(), add_app=Mock(), app_ctx=Mock(),
                                   after_resize=Mock(), make_room=Mock(), all_rects=lambda **k: [], all_widgets=lambda: [])
        for target in ('desktop_widgets.config.save', 'desktop_widgets.services.running.watch',
                       'desktop_widgets.widgets.base_widget.push_desktop'):
            p = patch(target); p.start(); self.addCleanup(p.stop)

    def tearDown(self):
        self.root.destroy()
        gc.collect()   # free Tk on the main thread

    def test_most_used_app_is_big_until_another_is_chosen(self):
        widget = GroupWidget(self.mgr, self.group)
        self.assertEqual(widget.top_index(), 3)
        self.mgr.data['usage']['C:/none/0.exe'] = {'count': 99, 'last': 2}
        self.assertEqual(widget.top_index(), 3)               # no jumping around while in use
        widget._reorder(1, 3)                                 # dropped on the big tile
        self.assertEqual(widget.top_index(), 1)
        self.assertEqual([a['name'] for a in self.group['apps']], [f'App {i}' for i in range(6)])
        widget._reorder(5, 0)                                 # any other drop just moves it
        self.assertEqual(self.group['apps'][0]['name'], 'App 5')
        self.assertEqual(self.group['apps'][widget.top_index()]['name'], 'App 1')

    def test_every_tile_can_be_hit(self):
        widget = GroupWidget(self.mgr, self.group)
        self.assertEqual(sorted(s['idx'] for s in widget._spots if 'idx' in s), list(range(6)))

    def test_dock_opens_with_one_click_and_only_once(self):
        dock = DockWidget(self.mgr, self.group)
        x, y = dock._centres[2]
        event = SimpleNamespace(x=round(x), y=round(y - 10), x_root=0, y_root=0)
        for _ in range(2):                                    # a habitual double-click
            dock._on_press(event); dock._on_release(event)
        self.mgr.open_app.assert_called_once_with('C:/none/2.exe')
        dock.destroy()

    def test_dock_keeps_icons_inside_while_they_grow(self):
        for count in (1, 2, 3, 6):
            group = dict(self.group, apps=self.group['apps'][:count])
            dock = DockWidget(self.mgr, group)
            dock._near.snap(1.0)
            for px in range(0, dock.W, 7):
                dock._px_at.snap(px); dock._py_at.snap(dock.H - 30)
                for x, _y, size in dock._layout_now():
                    self.assertGreaterEqual(x - size / 2, 0, (count, px))
                    self.assertLessEqual(x + size / 2, dock.W, (count, px))
            dock.destroy()

    def test_a_standing_dock_opens_the_app_that_was_clicked(self):
        for edge in ('left', 'right'):
            self.mgr.open_app.reset_mock()
            dock = DockWidget(self.mgr, dict(self.group, edge=edge))
            self.assertGreater(dock.H, dock.W)
            for x1, y1, x2, y2 in dock.icon_boxes():
                self.assertTrue(0 <= x1 and x2 <= dock.W and 0 <= y1 and y2 <= dock.H)
            x1, y1, x2, y2 = dock.icon_boxes()[4]
            event = SimpleNamespace(x=round((x1 + x2) / 2), y=round((y1 + y2) / 2), x_root=0, y_root=0)
            dock._on_press(event); dock._on_release(event)
            self.mgr.open_app.assert_called_once_with('C:/none/4.exe')
            dock.destroy()

    def test_the_dot_of_the_app_in_use_becomes_a_strip(self):
        dock = DockWidget(self.mgr, self.group)
        paths = [app['path'] for app in self.group['apps']]
        with patch('desktop_widgets.services.app_windows.foreground', return_value=5), \
                patch('desktop_widgets.services.app_windows.apps_of', side_effect=[{paths[1]}, None, {paths[3]}]):
            for expected in (1, 1, 3):              # None: a click on one of our widgets changes nothing
                dock._used = 0
                dock._watch_used()
                self.assertEqual([p for p, s in dock._strips.items() if s.target], [paths[expected]])
        with patch('desktop_widgets.services.app_windows.foreground', return_value=7), \
                patch('desktop_widgets.services.app_windows.apps_of', return_value=None), \
                patch('desktop_widgets.services.app_windows.is_away', return_value=True):
            dock._watch_used()                      # it was closed, and a widget got the keyboard
        self.assertFalse(any(s.target for s in dock._strips.values()))
        dock.destroy()

    def test_empty_dock_offers_to_add_apps(self):
        empty = DockWidget(self.mgr, dict(self.group, apps=[]))
        next(s for s in empty._spots if 'click' in s)['click']()
        self.mgr.add_app.assert_called_once()
        empty.destroy()


if __name__ == '__main__':
    unittest.main()
