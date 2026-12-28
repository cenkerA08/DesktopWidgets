"""When a new version is told about, and the card and Settings row that do it."""
import gc
import os
import time
import tkinter as tk
import unittest
from concurrent.futures import Future
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')   # layout tests: no animations
os.environ.setdefault('DESKTOPWIDGETS_SCALE', '1')            # sizes in the tests are for 1080p

from PIL import Image

from desktop_widgets import config
from desktop_widgets.services import updater
from desktop_widgets.services.updates import LATER, Updates
from desktop_widgets.ui.settings_screen import SettingsScreen
from desktop_widgets.ui.update_card import H, W, summary

RELEASE = {'tag_name': 'v99.0.0', 'body': '## New\n- Close apps from the dock\n- Another\n- A third', 'assets': [
    {'name': 'DesktopWidget_v99.0.0.zip', 'browser_download_url': 'https://example.test/update.zip'},
    {'name': 'DesktopWidget.sha256', 'browser_download_url': 'https://example.test/checksum'}]}


class FindTests(unittest.TestCase):
    def test_only_a_newer_complete_release_counts(self):
        for release, found in ((RELEASE, True), (dict(RELEASE, tag_name='v0.0.1'), False),
                               (dict(RELEASE, assets=RELEASE['assets'][:1]), False),    # no checksum
                               (dict(RELEASE, assets=[]), False)):                      # still uploading
            with patch.object(updater, '_fetch_latest', return_value=release), \
                 patch.object(updater, '_download') as download, patch.object(updater, 'log'):
                self.assertEqual(updater.find_update(), release if found else None)
                download.assert_not_called()

    def test_the_card_tells_the_first_change(self):
        self.assertEqual(summary(RELEASE['body']), 'Close apps from the dock  ·\u00a02\u00a0more')
        self.assertEqual(summary(''), 'Improvements and fixes')
        self.assertLess(len(summary('- ' + 'word ' * 60 + '\n- b')), 90)


class CardTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.bar = SimpleNamespace(rect=lambda: (1756, 972, 140, 44), corner='bottom_right', mark_update=Mock(),
                                   image=Image.new('RGBA', (140, 44)))
        self.mgr = SimpleNamespace(root=self.root, data=config._default(), tray_bar=self.bar, popup=Mock(),
                                   all_widgets=lambda: [], show_add_picker=Mock(), open_arranger=Mock(),
                                   settings_screen=None)
        self.up = self.mgr.updates = Updates(self.mgr)
        self.found = RELEASE
        self.patches = [patch('desktop_widgets.config.save'), patch.object(updater, 'can_update', return_value=True),
                        patch.object(updater, 'find_update', side_effect=lambda: self.answer()),
                        patch.object(updater, 'log'),
                        patch('desktop_widgets.ui.celebration._fullscreen_app_in_front', side_effect=lambda: self.game)]
        self.game = False
        for p in self.patches:
            p.start()

    def tearDown(self):
        for job in self.root.tk.call('after', 'info'):
            self.root.tk.call('after', 'cancel', job)
        self.root.destroy()
        self.root = self.mgr = self.up = self.bar = None
        gc.collect()   # free Tk on the main thread
        for p in self.patches:
            p.stop()

    def answer(self):
        if isinstance(self.found, Exception):
            raise self.found
        return self.found

    def start(self):
        """A new start of the app, with the choices made before."""
        self.up = self.mgr.updates = Updates(self.mgr)
        self.up.start()
        self.wait(lambda: self.up.state not in ('', 'looking'))
        return self.up.card

    def test_later_keeps_quiet_for_three_days(self):
        self.assertIsNotNone(self.start())
        self.up.card.later()
        self.assertIsNone(self.up.card)
        self.assertIsNone(self.start())
        self.assertEqual(self.up.state, 'ready')                # but Settings still has it
        self.mgr.data['updates']['later'] -= LATER
        self.assertIsNotNone(self.start())

    def test_dont_show_again_and_back_on(self):
        card = self.start()
        card.never()
        self.assertIn('Settings', card.cv.itemcget('detail', 'text'))
        card.close()
        self.assertIsNone(self.start())
        self.up.set_tell(True)
        self.assertIsNotNone(self.start())

    def test_quiet_when_there_is_nothing_or_no_internet(self):
        for self.found, state in ((None, 'current'), (OSError('no internet'), 'offline')):
            self.assertIsNone(self.start())
            self.assertEqual(self.up.state, state)

    def test_never_in_front_of_a_game_and_not_right_after_an_update(self):
        self.game = True
        self.assertIsNone(self.start())
        self.game = False
        self.up._offer()
        self.assertIsNotNone(self.up.card)
        with patch.object(updater, 'just_updated', return_value=True):
            again = Updates(self.mgr)
            again.start()
        self.assertEqual(again.state, '')

    def test_the_card_stands_in_the_corner_of_the_buttons(self):
        right, bottom = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        for corner in ('top_left', 'top_right', 'bottom_left', 'bottom_right'):
            x = 24 if corner.endswith('left') else right - 164
            y = 60 if corner.startswith('top') else bottom - 160
            self.bar.corner, self.bar.rect = corner, lambda: (x, y, 140, 44)
            self.up.release, self.up.state = RELEASE, 'ready'
            self.up.show_card()
            self.root.update_idletasks()
            win = self.up.card.win
            left, top = win.winfo_x(), win.winfo_y()
            self.assertEqual(left if corner.endswith('left') else left + W, x if corner.endswith('left') else x + 140)
            self.assertEqual(top if corner.startswith('top') else top + H, y if corner.startswith('top') else y + 44)
            self.up.card.close()

    def install(self, future):
        with patch('desktop_widgets.services.updates.ThreadPoolExecutor') as pool:
            pool.return_value.submit.return_value = future
            self.up.install()
            self.up.install()                                   # a second click does nothing
            pool.return_value.submit.assert_called_once()
            return pool.return_value.submit.call_args.kwargs['progress']

    def wait(self, until):
        end = time.time() + 10
        while not until() and time.time() < end:
            self.root.update()

    def test_the_download_shows_in_the_card_and_then_restarts(self):
        card, future, restart = self.start(), Future(), Mock()
        self.install(future)('Downloading update', 0.5)
        self.wait(lambda: self.up.part)
        self.assertIn('50%', card.cv.itemcget('step', 'text'))
        restart.assert_not_called()
        future.set_result(restart)
        self.wait(lambda: restart.called)
        restart.assert_called_once()

    def test_a_failed_update_can_be_tried_again(self):
        card, future = self.start(), Future()
        future.set_result(False)
        self.install(future)
        self.wait(lambda: self.up.state == 'failed')
        self.assertEqual(self.up.state, 'failed')
        self.assertIn('didn’t work', card.cv.itemcget('title', 'text'))
        self.install(Future())
        self.assertEqual(self.up.state, 'installing')

    def test_settings_updates_without_the_card(self):
        self.up.set_tell(False)
        self.start()
        with patch.object(SettingsScreen, '_task_exists', staticmethod(lambda: True)):
            screen = SettingsScreen(self.mgr)
        self.assertEqual(screen._updates_text(), 'Version 99.0.0 is ready')
        future = Future()
        with patch('desktop_widgets.services.updates.ThreadPoolExecutor') as pool:
            pool.return_value.submit.return_value = future
            screen._leave(self.up.install)
        self.assertTrue(screen.closed)
        self.assertIsNotNone(self.up.card)                      # so it is never a surprise when it restarts

    def test_settings_looks_by_itself_and_says_what_it_found(self):
        self.found = None
        with patch.object(SettingsScreen, '_task_exists', staticmethod(lambda: True)):
            screen = SettingsScreen(self.mgr)
        self.assertIn('Looking', screen._updates_text())
        self.wait(lambda: self.up.state != 'looking')
        self.assertEqual((screen._updates_text(), screen._updates_shown), ('You have the newest version', 'current'))
        screen.close()


if __name__ == '__main__':
    unittest.main()
