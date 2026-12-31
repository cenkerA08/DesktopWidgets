import gc
import os
import time
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from desktop_widgets import config
from desktop_widgets.services.mixer import AppVolume
from desktop_widgets.ui import notch as N

AREA = (0, 0, 1920, 1040)


class NotchTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.pointer = (5, 900)
        self.mgr = SimpleNamespace(root=self.root, data=config._default(), updates=None,
                                   show_add_picker=Mock(), open_settings=Mock())
        self.patches = [patch.object(N.LayeredWindow, 'show'),
                        patch.object(N, 'area_for', return_value=AREA),
                        patch.object(N, 'widget_scale', return_value=1.0),
                        patch('desktop_widgets.ui.celebration._fullscreen_app_in_front', return_value=False),
                        patch.object(self.root, 'winfo_pointerxy', side_effect=lambda: self.pointer),
                        patch.object(N, '_button_down', return_value=False),
                        patch.dict(os.environ, {'DESKTOPWIDGETS_REDUCED_MOTION': '1'})]
        for p in self.patches:
            p.start()
        self.notch = N.Notch(self.mgr, start=False)
        self.notch.mixer = SimpleNamespace(apps=[AppVolume(1, 'Spotify', r'C:\x\Spotify.exe', 0.8, False)],
                                           reading=False, awake=Mock(), wanted={}, mute={})

    def tearDown(self):
        self.notch.destroy()
        for p in reversed(self.patches):
            p.stop()
        self.root.destroy()
        self.root = self.mgr = self.notch = None
        gc.collect()

    def look(self, after=0.0):
        self.notch._look(time.perf_counter() + after)

    def test_a_small_pill_in_the_middle_of_the_top(self):
        x, y, w, h = self.notch.rect()
        self.assertEqual((x + w // 2, y, w, h), (960, 0, *N.PILL))
        self.assertEqual(self.notch.image.size, N.PILL)

    def test_it_opens_on_the_mouse_and_closes_when_it_goes(self):
        self.pointer = (960, 10)
        self.look()
        self.notch._came -= N.OPEN_AFTER
        self.look()
        self.assertTrue(self.notch._open())
        self.assertEqual((self.notch.w.target, self.notch.h.target), (N.OPEN_W, N.TAB_H + 136))
        self.notch._click('add')
        self.mgr.show_add_picker.assert_called_once()
        self.look()
        self.assertIsNone(self.notch._came)              # stays shut until the mouse has gone and come back
        self.pointer = (960, 900)
        self.look()
        self.pointer = (960, 10)
        self.look()
        self.notch._came -= N.OPEN_AFTER
        self.look()
        self.notch._click('settings')
        self.mgr.open_settings.assert_called_once()
        self.pointer = (960, 900)
        self.look()
        self.look(N.CLOSE_AFTER + 0.01)
        self.assertFalse(self.notch._open())
        self.assertEqual((self.notch.w.target, self.notch.h.target), N.PILL)

    def test_the_timer(self):
        self.notch.tab = 'Timer'
        self.notch._came = time.perf_counter() - 1
        self.notch._click(('minutes', 15))
        self.assertEqual(self.notch.timer['length'], 15 * 60)
        self.notch._click('timer_go')
        self.assertIsNotNone(self.notch.timer['ends'])
        self.notch._picture()
        self.notch._click('timer_go')                    # pause
        self.assertIsNone(self.notch.timer['ends'])
        self.assertLessEqual(self.notch.timer['left'], 15 * 60)
        self.notch._click('timer_go')
        self.notch.timer['ends'] = time.time() - 1       # it ran out
        with patch('winsound.MessageBeep'):
            self.look()
        self.assertEqual(self.notch.saying[0], 'timer')
        self.assertIsNone(self.notch.timer['ends'])
        self.notch._picture()

    def test_typing_a_task(self):
        self.notch.tab = 'Todo'
        self.notch._came = time.perf_counter() - 1
        with patch.object(N.config, 'save') as save:
            self.notch._click('todo_add')
            for ch in 'gym':
                self.notch._key(SimpleNamespace(keysym=ch, char=ch))
            self.notch._key(SimpleNamespace(keysym='BackSpace', char=''))
            self.notch._key(SimpleNamespace(keysym='m', char='m'))
            self.notch._picture()
            self.notch._key(SimpleNamespace(keysym='Return', char='\r'))
            self.assertEqual(self.mgr.data['notch']['todos'], [{'text': 'gym', 'done': False}])
            self.notch._click(('todo', 0))
            self.assertTrue(self.mgr.data['notch']['todos'][0]['done'])
            self.notch._picture()
            self.notch._click('todo_clear')
            self.assertEqual(self.mgr.data['notch']['todos'], [])
        self.assertTrue(save.called)

    def test_files_dropped_on_the_shelf(self):
        here = os.path.abspath(__file__)
        with patch.object(N.config, 'save'):
            self.notch._dropped([here])
            self.assertEqual(self.notch.tab, 'Shelf')
            self.assertEqual(self.mgr.data['notch']['shelf'], [here])
            self.notch._picture()
            with patch.object(N.os, 'startfile', create=True) as start:
                self.notch._click(('file', here))
            start.assert_called_once_with(here)
            self.notch._click(('file_del', here))
        self.assertEqual(self.mgr.data['notch']['shelf'], [])

    def test_every_tab_draws(self):
        self.notch._came = time.perf_counter() - 1
        for tab in N.TABS:
            self.notch.tab = tab
            self.notch._redo()
            self.notch._picture()
            self.assertEqual(self.notch._size()[1], self.notch._tab_h())
            self.assertLessEqual(self.notch._tab_h(), N.ROOM[1])

    def test_dragging_a_volume(self):
        self.notch.tab = 'Mixer'
        self.notch._came = time.perf_counter() - 1
        self.notch._redo()
        self.notch._picture()
        key, (x0, y0, x1, y1) = next((k, b) for k, b in self.notch._boxes if isinstance(k, tuple) and k[0] == 'slider')
        left = (N.ROOM[0] - self.notch.w.target) / 2
        self.notch._press(left + key[2], (y0 + y1) / 2)
        self.assertEqual(self.notch.mixer.wanted, {'spotify.exe': 0.0})
        self.notch._dragging(left + key[2] + key[3] / 2)
        self.assertAlmostEqual(self.notch.mixer.wanted['spotify.exe'], 0.5)
        self.notch._release(left + key[2] + key[3] / 2, (y0 + y1) / 2)
        self.assertIsNone(self.notch.drag)

    def test_update_dot(self):
        self.mgr.updates = SimpleNamespace(state='ready', card=None)
        self.notch.mark_update()
        self.assertTrue(self.notch._dot)


class ConfigTests(unittest.TestCase):
    def test_the_corner_is_forgotten(self):
        data = config._default()
        data.update(tray_corner='top_left', corner_found=True)
        del data['notch']
        data = config._migrate(data) or data
        self.assertNotIn('tray_corner', data)
        self.assertNotIn('corner_found', data)
        self.assertEqual(data['notch'], {'todos': [], 'shelf': []})
        old = config._default()
        old['notch'] = {'message_text': False}
        old = config._migrate(old) or old
        self.assertEqual(old['notch'], {'todos': [], 'shelf': []})      # messages are gone from the notch


if __name__ == '__main__':
    unittest.main()


class DotClockTests(unittest.TestCase):
    def test_digits_fit_and_light_the_right_dots(self):
        from desktop_widgets.widgets import today_widget as td
        dots, pitch = td.dot_digits('11:11', 200)
        self.assertLessEqual(25 * pitch, 200)
        self.assertEqual(sum(on for *_rest, on in dots), 4 * 10 + 2)
