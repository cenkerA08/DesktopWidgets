import gc
import os
import time
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from desktop_widgets.ui import motion


class MotionTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        # These tests are about the animations themselves, so switch them on.
        self.env = patch.dict(os.environ, {}, clear=False)
        self.env.start()
        os.environ.pop('DESKTOPWIDGETS_REDUCED_MOTION', None)
        motion._enabled = True

    def tearDown(self):
        self.env.stop()
        motion._enabled = None
        self.root.destroy()
        self.root = None
        gc.collect()   # free Tk on the main thread

    def pump(self, ms):
        end = time.time() + ms / 1000
        while time.time() < end:
            self.root.update()
            time.sleep(0.005)

    def test_appear_fades_in_and_lands_in_place(self):
        win = tk.Toplevel(self.root)
        win.geometry('200x100+300+200')
        self.root.update()
        motion.appear(win, rise=10, ms=120)
        self.assertLess(float(win.attributes('-alpha')), 1.0)
        self.pump(250)
        self.assertEqual(float(win.attributes('-alpha')), 1.0)
        self.assertEqual(motion._position(win), (300, 200))
        motion.appear(win)                       # only once per window
        self.assertEqual(float(win.attributes('-alpha')), 1.0)

    def test_vanish_fades_out_then_destroys_and_calls_back(self):
        win = tk.Toplevel(self.root)
        done = []
        motion.vanish(win, then=lambda: done.append(True), ms=90)
        self.assertTrue(win.winfo_exists())
        self.pump(250)
        self.assertFalse(win.winfo_exists())
        self.assertEqual(done, [True])

    def test_animation_follows_the_clock_not_the_frame_count(self):
        seen, done = [], []
        motion.animate(self.root, 100, lambda t, e: seen.append(t), lambda: done.append(True))
        time.sleep(0.12)                         # one very slow frame...
        self.pump(60)
        self.assertEqual(done, [True])           # ...and it still ends on time
        self.assertEqual(seen[-1], 1.0)
        self.assertEqual(motion._running, 0)     # 1 ms timer released again

    def test_glide_lands_and_calls_back(self):
        win = tk.Toplevel(self.root)
        win.geometry('100x80+200+200')
        self.root.update()
        done = []
        motion.glide(win, 260, 230, ms=80, done=lambda: done.append(motion._position(win)))
        self.pump(200)
        self.assertEqual(done, [(260, 230)])

    def test_growing_moves_the_touching_chain_only(self):
        from desktop_widgets.manager import Manager
        def box(key, y, h):
            return {'key': key, 'x': 100, 'y': y, 'w': 200, 'h': h}
        grown = SimpleNamespace(rect=lambda: (100, 100, 200, 340), win=SimpleNamespace())
        moved = {}
        mgr = SimpleNamespace(root=self.root, data={}, dock=None, _rest=Manager._rest, _move=moved.update, make_room=None,
                              _boxes=lambda area, w: [box('touching', 412, 100), box('far', 800, 100)])
        with patch('desktop_widgets.manager.area_for', return_value=(0, 0, 1920, 1080)):
            Manager.after_resize(mgr, grown, (100, 100, 200, 300))
        self.assertEqual(moved, {'touching': (100, 452)})

    def test_spring_settles_on_its_target(self):
        spring = motion.Spring(0.0, stiffness=300, damping=0.6)
        spring.target = 1.0
        peak = 0.0
        for _ in range(200):
            moving = spring.step(1 / 60)
            peak = max(peak, spring.value)
        self.assertFalse(moving)
        self.assertEqual(spring.value, 1.0)
        self.assertGreater(peak, 1.0)           # a little bounce on the way

    def test_a_slow_frame_leaves_time_for_clicks(self):
        waits = []
        widget = SimpleNamespace(after=lambda ms, call: waits.append(ms), update_idletasks=lambda: None)
        with patch.object(motion, 'FRAME_MS', 7), patch.object(motion.time, 'perf_counter', return_value=1.0):
            motion.next_frame(widget, None)             # the first one: at once
            motion.next_frame(widget, None, 0.998)      # 2 ms of drawing is part of the frame
            motion.next_frame(widget, None, 0.970)      # 30 ms: some rest after it
        self.assertEqual(waits, [1, 5, 10])

    def test_reduced_motion_closes_instantly(self):
        os.environ['DESKTOPWIDGETS_REDUCED_MOTION'] = '1'
        win = tk.Toplevel(self.root)
        motion.vanish(win)
        self.assertFalse(win.winfo_exists())


if __name__ == '__main__':
    unittest.main()
