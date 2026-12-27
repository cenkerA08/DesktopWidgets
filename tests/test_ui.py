"""Small real-Tk checks for rounded cards and focus navigation on Windows."""
import gc
import time
import tkinter as tk
import unittest

from PIL import Image
from types import SimpleNamespace
from unittest.mock import patch, Mock

from desktop_widgets import config, utils
from desktop_widgets.widgets.group_widget import GroupWidget
from desktop_widgets.ui.add_widget_screen import AddWidgetScreen
from desktop_widgets.ui.components import RoundedButton
from desktop_widgets.ui.settings_screen import SettingsScreen, widget_name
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
                                   apply_theme=Mock(), show_add_picker=Mock(), open_arranger=Mock(), updates=Mock(state='source', version=''))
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
        left, top, right, bottom = screen.screen
        def spot(x, y):                                             # at a part of the screen
            return SimpleNamespace(x=screen.px + screen.pw * x, y=screen.py + screen.ph * y)
        def click(at, to=None):
            screen._press(at)
            screen._over(to or at)
            screen._release(to or at)
        bar = (right - 200, bottom - 80, 140, 44)
        self.mgr.tray_bar = Mock(rect=lambda: bar, rect_in=lambda corner: bar, image=Image.new('RGBA', (140, 44)))
        click(spot(.02, .02))
        self.assertEqual(self.data['tray_corner'], 'top_left')
        click(spot(.5, .02))
        self.assertEqual(self.data['tray_corner'], 'top_left')      # the middle is not a corner
        group = {'id': 1, 'name': 'Programs', 'apps': [], 'x': left + 24, 'y': bottom - 400, 'units': 2, 'layout': 'icons'}
        widget = GroupWidget(self.mgr, group)
        self.mgr.all_widgets = lambda: [widget]
        x, y, w, h = widget.rect()
        on_it = spot((x + w / 2 - left) / (right - left), (y + h / 2 - top) / (bottom - top))
        on_bar = spot((bar[0] + 70 - left) / (right - left), (bar[1] + 22 - top) / (bottom - top))
        click(on_bar, on_it)                                        # dragging the bar over a widget
        self.assertEqual(self.data['tray_corner'], 'bottom_left')
        self.assertFalse(screen.closed)
        click(on_bar)                                               # a click on the bar where it is
        self.assertEqual(widget_name(widget), 'Programs')
        screen._set_mode('light')
        self.assertEqual((self.data['mode'], screen.t.bg), ('light', config.get_theme(self.data).bg))
        self.mgr.edit_widget = Mock()
        click(on_it)
        self.mgr.edit_widget.assert_called_once_with(widget, front=True)
        self.assertTrue(screen.closed)

    def tearDown(self):
        self.root.destroy()
        self.root = self.mgr = None
        gc.collect()   # free Tk on the main thread
        self.saver.stop()

    def test_a_widget_comes_forward_and_goes_back(self):
        import ctypes
        user = ctypes.WinDLL('user32')
        for call in (user.GetAncestor, user.GetWindow):
            call.restype, call.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_uint]
        ours, other = tk.Toplevel(self.root), tk.Toplevel(self.root)
        self.root.update()
        def in_front():
            window, sought = user.GetAncestor(ours.winfo_id(), 2), user.GetAncestor(other.winfo_id(), 2)
            while window and window != sought:
                window = user.GetWindow(window, 2)              # the next one below
            return bool(window)
        for _ in range(2):
            utils.push_desktop(ours.winfo_id())
            self.assertFalse(in_front())
            utils.bring_forward(ours.winfo_id())
            self.assertTrue(in_front())

    def test_rounded_widget_and_negative_geometry(self):
        self.data['groups'].append({'id': 1, 'name': 'Programs', 'apps': [], 'x': 60, 'y': 60, 'units': 2, 'layout': 'icons'})
        widget = GroupWidget(self.mgr, self.data['groups'][0])
        widget.win.geometry('300x200+-500+-200')
        self.root.update_idletasks()
        self.assertEqual((widget._win_x(), widget._win_y()), (-500, -200))
        widget.redraw()
        self.assertTrue(widget.cv.find_all())

