"""Small real-Tk checks for rounded cards and focus navigation on Windows."""
import gc
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import patch, Mock

from desktop_widgets import config
from desktop_widgets.widgets.group_widget import GroupWidget
from desktop_widgets.ui.add_widget_screen import AddWidgetScreen
from desktop_widgets.ui.components import RoundedButton, NavItem
from desktop_widgets.ui.settings_screen import SettingsScreen
from desktop_widgets.ui.drawing import rounded_image
import os
os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')   # layout tests: no animations


class WidgetUiTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.data = config._default()
        self.mgr = SimpleNamespace(root=self.root, data=self.data, wins={}, focus=None,
                                   all_rects=lambda **kw: [], after_resize=Mock(), make_room=Mock(),
                                   stack_wins={}, docs_wins={})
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

    def test_settings_navigation_has_uniform_dimensions(self):
        screen = SettingsScreen(self.mgr)
        self.root.update_idletasks()
        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)
        nav, labels = [], []
        for widget in descendants(screen.win):
            if isinstance(widget, NavItem):
                labels += [widget.itemcget(i, 'text') for i in widget.find_all()
                           if widget.type(i) == 'text' and widget.itemcget(i, 'text').isalpha()]
                nav.append((int(widget.cget('width')), int(widget.cget('height'))))
        self.assertEqual(labels, ['Look', 'Desktop', 'System'])
        self.assertEqual(len(set(nav)), 1)
        screen.close()

    def tearDown(self):
        self.root.destroy()
        self.root = self.mgr = None
        gc.collect()   # free Tk on the main thread
        self.saver.stop()

    def test_rounded_widget_and_negative_geometry(self):
        widget = GroupWidget(self.mgr, self.data['groups'][0])
        widget.win.geometry('300x200+-500+-200')
        self.root.update_idletasks()
        self.assertEqual((widget._win_x(), widget._win_y()), (-500, -200))
        widget.redraw()
        self.assertTrue(widget.cv.find_all())

