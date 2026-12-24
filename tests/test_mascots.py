import gc
import os
import tkinter as tk
import unittest
from types import SimpleNamespace

from desktop_widgets.theme import PRESETS, LEGACY_PRESETS, Theme
from desktop_widgets.ui import mascots
os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')   # layout tests: no animations


class MascotteTests(unittest.TestCase):
    def test_every_mascotte_draws_in_the_holding_pose(self):
        for key, _label in mascots.MASCOTS:
            if not key:
                continue
            for blink in (False, True):
                image = mascots.mascot_image(key, blink=blink)
                self.assertEqual(image.size, (mascots.W, mascots.H))
                # hands reach the widget edge line
                self.assertIsNotNone(image.crop((0, mascots.EDGE, mascots.W, mascots.H)).getchannel('A').getbbox())

    def test_mascotte_is_separate_from_themes(self):
        self.assertFalse(hasattr(Theme(), 'mascot'))
        for name in ('Spooky', 'Cyberpunk', 'Winter', 'Space'):
            self.assertIn(name, PRESETS)
        self.assertNotIn('Cyberpunk', LEGACY_PRESETS)

    def test_companion_follows_the_setting(self):
        root = tk.Tk(); root.withdraw()
        try:
            host = SimpleNamespace(win=tk.Toplevel(root), W=360, _collapsed=False,
                                   _win_x=lambda: 400, _win_y=lambda: 300, _track=None)
            host.win.geometry('360x300+400+300')
            root.update()
            mgr = SimpleNamespace(root=root, data={'mascot': 'ghost'}, media_win=host, wins={})
            companion = mascots.Companion(mgr)
            self.assertIsNotNone(companion.window)
            self.assertEqual((companion.window.x, companion.window.y),
                             (400 + 360 - mascots.W - 104, 300 - mascots.EDGE + 6))
            mgr.data['mascot'] = ''              # "None" in Settings
            companion._update(False)
            self.assertIsNone(companion.window)
            mgr.data['mascot'] = 'not-a-mascot'
            companion._update(False)
            self.assertIsNone(companion.window)
            companion.destroy()
        finally:
            root.destroy()
            gc.collect()   # free Tk on the main thread


if __name__ == '__main__':
    unittest.main()
