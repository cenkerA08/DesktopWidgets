import gc
import os
import time
import tkinter as tk
import unittest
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

    def test_reduced_motion_closes_instantly(self):
        os.environ['DESKTOPWIDGETS_REDUCED_MOTION'] = '1'
        win = tk.Toplevel(self.root)
        motion.vanish(win)
        self.assertFalse(win.winfo_exists())


if __name__ == '__main__':
    unittest.main()
