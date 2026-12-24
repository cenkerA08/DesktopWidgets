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

    def test_hides_when_quiet_and_comes_up_for_music(self):
        from desktop_widgets.ui.motion import Spring
        companion = mascots.Companion.__new__(mascots.Companion)
        now = 100.0
        companion._t0 = companion._clock = now
        companion.sink = Spring(mascots.HIDE)
        companion._quiet_since = now - mascots.QUIET_S
        companion._peek_at, companion._peek_until = now + 60, 0.0
        companion._wave_t0 = companion._slip_t0 = companion._boo_t0 = companion._trick = None
        companion._hop_t0 = None
        companion._next_slip = now + 60
        host = SimpleNamespace(_track=SimpleNamespace(title='x', playing=False))
        companion._antics(host, now, False, True)
        self.assertEqual(companion.sink.target, mascots.HIDE)        # quiet: stays tucked away
        companion._antics(host, now + 0.1, True, True)
        self.assertEqual(companion.sink.target, 0.0)                 # music: up it comes...
        self.assertIsNotNone(companion._wave_t0)                     # ...and says hi
        companion._antics(host, now + 0.2, True, False)
        self.assertEqual(companion.sink.value, 0.0)                  # reduced motion: no tweening

    def test_wave_and_slip_return_to_rest(self):
        self.assertEqual(mascots.wave(0.0)[0], 0.0)
        self.assertLess(mascots.wave(0.5)[0], -20)
        self.assertEqual(mascots.wave(1.0), (0.0, 0.0))
        swing, hand_alpha, mark = mascots.slip(0.4)
        self.assertGreater(swing, 20)                                # hangs from the other hand
        self.assertEqual(hand_alpha, 0.0)                            # the hand slipped off
        self.assertGreater(mark, 0.9)                                # "!"
        swing, hand_alpha, mark = mascots.slip(1.0)
        self.assertAlmostEqual(swing, 0.0, places=6)
        self.assertEqual((hand_alpha, mark), (1.0, 0.0))
        for trick in (mascots.boing, mascots.shimmy):
            self.assertAlmostEqual(trick(1.0)[-1], 0.0, places=6)    # lands where it started
        self.assertEqual(mascots.boo(1.0), (mascots.HIDE, 0.0))      # boo ends tucked away

    def test_offer_is_shown_once_and_never_over_a_choice(self):
        from desktop_widgets.ui import mascot_offer
        self.assertTrue(mascot_offer.should_offer({}))
        self.assertFalse(mascot_offer.should_offer({'mascot': 'cat'}))
        self.assertFalse(mascot_offer.should_offer({'mascot_offered': True}))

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
