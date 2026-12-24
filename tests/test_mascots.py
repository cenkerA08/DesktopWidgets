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

    def test_body_stays_behind_the_widget_edge(self):
        for key, _label in mascots.MASCOTS:
            if key:
                body, hands = mascots.mascot_parts(key)
                self.assertIsNone(body.crop((0, mascots.EDGE + 1, mascots.W, mascots.H)).getchannel('A').getbbox(), key)
                self.assertIsNotNone(hands.getchannel('A').getbbox())

    def test_dance_is_smooth_and_idle_is_calm(self):
        poses = [mascots.pose(i / 30, 1.0) for i in range(90)]
        steps = [abs(a[0] - b[0]) for a, b in zip(poses, poses[1:])]
        self.assertLess(max(steps), 1.0)                    # < 1 degree per frame, no jerks
        self.assertLessEqual(max(abs(a) for a, _ in poses), 4.0)
        idle = [mascots.pose(i / 30, 0.0) for i in range(90)]
        self.assertTrue(all(a == 0 and abs(dy) <= 1.0 for a, dy in idle))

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
                             (400 + 4, 300 - mascots.EDGE + mascots.OVERLAP - mascots.TOP))   # top left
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
