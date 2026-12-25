"""Small real-Tk checks for rounded cards and focus navigation on Windows."""
import gc
import time
import tkinter as tk
import unittest

from PIL import Image
from types import SimpleNamespace
from unittest.mock import patch, Mock

from desktop_widgets import config
from desktop_widgets.widgets.group_widget import GroupWidget
from desktop_widgets.ui.add_widget_screen import AddWidgetScreen
from desktop_widgets.ui.components import RoundedButton
from desktop_widgets.ui.settings_screen import SettingsScreen
from desktop_widgets.ui.drawing import rounded_image
import os
os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')   # layout tests: no animations
os.environ.setdefault('DESKTOPWIDGETS_SCALE', '1')            # sizes in the tests are for 1080p


class WidgetUiTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.data = config._default()
        self.mgr = SimpleNamespace(root=self.root, data=self.data, wins={}, focus=None,
                                   all_rects=lambda **kw: [], after_resize=Mock(), make_room=Mock(),
                                   stack_wins={}, docs_wins={}, all_widgets=lambda: [], tray_bar=None,
                                   apply_theme=Mock(), show_add_picker=Mock(), open_arranger=Mock())
        self.saver = patch('desktop_widgets.config.save')
        self.saver.start()

    def test_curves_have_antialiased_edges(self):
        alpha = rounded_image(80, 40, 12, '#ffffff').getchannel('A')
        self.assertTrue(any(0 < value < 255 for value in alpha.tobytes()))

    def test_add_widget_shows_every_type_and_adds_the_clicked_one(self):
        from desktop_widgets.ui.add_widget_screen import KINDS
        self.mgr.add_widget = Mock()
        for key in ('statsplus', 'notes', 'media', 'steam'):
            setattr(self.mgr, f'{key}_win', None)
        for kind, (*_rest, looks) in KINDS.items():
            screen = AddWidgetScreen(self.mgr, kind)
            while screen._waiting:
                self.root.update()
            self.assertGreaterEqual(len(looks), 2)
            look = looks[-1][0]
            screen.add(look)
            self.mgr.add_widget.assert_called_with(kind, look)

    def test_settings_is_one_page_with_a_live_picture(self):
        with patch.object(SettingsScreen, '_task_exists', staticmethod(lambda: True)):
            screen = SettingsScreen(self.mgr)
            self.assertEqual(screen._shot.size, (screen.pw, screen.ph))
            end = time.time() + 3
            while screen.autostart is None and time.time() < end:
                self.root.update()
        self.assertIs(screen.autostart, True)
        self.mgr.tray_bar = Mock(rect=lambda: (0, 0, 140, 44), image=Image.new('RGBA', (140, 44)))
        spot = SimpleNamespace(x=screen.px + 5, y=screen.py + 5)
        screen._pick_corner(spot)
        self.assertEqual(self.data['tray_corner'], 'top_left')
        screen._pick_corner(SimpleNamespace(x=screen.px + screen.pw // 2, y=spot.y))
        self.assertEqual(self.data['tray_corner'], 'top_left')      # the middle is not a corner
        screen._set_mode('light')
        self.assertEqual((self.data['mode'], screen.t.bg), ('light', config.get_theme(self.data).bg))
        screen.close()

    def tearDown(self):
        self.root.destroy()
        self.root = self.mgr = None
        gc.collect()   # free Tk on the main thread
        self.saver.stop()

    def test_rounded_widget_and_negative_geometry(self):
        self.data['groups'].append({'id': 1, 'name': 'Programs', 'apps': [], 'x': 60, 'y': 60, 'units': 2, 'layout': 'icons'})
        widget = GroupWidget(self.mgr, self.data['groups'][0])
        widget.win.geometry('300x200+-500+-200')
        self.root.update_idletasks()
        self.assertEqual((widget._win_x(), widget._win_y()), (-500, -200))
        widget.redraw()
        self.assertTrue(widget.cv.find_all())

