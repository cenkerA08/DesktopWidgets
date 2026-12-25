"""Moving widgets: where they click into place, the lines, and following the mouse."""
import gc
import tkinter
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from desktop_widgets.services.snapping import lines, snap
from desktop_widgets.ui import dragging, motion
from desktop_widgets.ui.dragging import Drag

AREA = (0, 0, 1920, 1040)
BOX = (600, 300, 360, 200)


class SnapTests(unittest.TestCase):
    def test_edges_and_gaps(self):
        for at, spot in (((605, 520), (600, 512)),          # below it: same left edge, one gap apart
                         ((980, 306), (972, 300)),          # next to it, same top
                         ((230, 292), (228, 300)),          # on its other side
                         ((30, 18), (24, 24)),              # the corner of the screen
                         ((1530, 810), (1536, 816))):       # the opposite corner
            self.assertEqual(snap(*at, 360, 200, [BOX], AREA), spot, at)

    def test_nothing_close_is_left_alone(self):
        self.assertEqual(snap(300, 700, 200, 100, [BOX], AREA), (None, None))

    def test_only_neighbours_pull_to_a_gap(self):
        # 972 is one gap right of the box, but this one is far below it
        self.assertEqual(snap(976, 700, 200, 100, [BOX], AREA)[0], None)
        self.assertEqual(snap(976, 320, 200, 100, [BOX], AREA)[0], 972)

    def test_far_away_grabs_less(self):
        self.assertEqual(snap(609, 520, 200, 100, [BOX], AREA)[0], 600)
        self.assertIsNone(snap(609, 930, 200, 100, [BOX], AREA)[0])
        self.assertEqual(snap(603, 930, 200, 100, [BOX], AREA)[0], 600)

    def test_holds_until_really_pulled_away(self):
        self.assertIsNone(snap(618, 520, 200, 100, [BOX], AREA)[0])
        self.assertEqual(snap(618, 520, 200, 100, [BOX], AREA, held=(600, None))[0], 600)
        self.assertIsNone(snap(622, 520, 200, 100, [BOX], AREA, held=(600, None))[0])

    def test_grows_with_the_screen(self):
        self.assertEqual(snap(618, 1030, 720, 400, [(600, 600, 720, 400)], (0, 0, 3840, 2080), 2.0), (600, 1024))


class LineTests(unittest.TestCase):
    def test_one_line_as_long_as_the_widgets_it_joins(self):
        self.assertEqual(lines(600, 512, 360, 200, [BOX], AREA), {"v": (600, 300, 712, 0)})
        self.assertEqual(lines(972, 300, 360, 200, [BOX], AREA), {"h": (300, 600, 1332, 0)})

    def test_none_without_a_snap_or_along_the_screen_edge(self):
        self.assertEqual(lines(600, 512, 360, 200, [BOX], AREA, snapped=(False, False)), {})
        self.assertEqual(lines(1696, 512, 200, 200, [(1696, 24, 200, 200)], AREA), {"v": (1696, 24, 712, 0)})
        self.assertEqual(lines(24, 512, 200, 200, [(24, 24, 300, 200)], AREA), {})

    def test_the_middle_of_the_screen(self):
        self.assertEqual(lines(860, 700, 200, 100, [], AREA), {"v": (960, 660, 840, 100)})


class DragTests(unittest.TestCase):
    def setUp(self):
        self.root = tkinter.Tk()
        self.root.withdraw()
        win = tkinter.Toplevel(self.root)
        win.overrideredirect(True)
        win.geometry("360x200+100+700")
        self.widget = SimpleNamespace(
            win=win, k=1.0, _px=10, _py=10, size_px=(360, 200), MAGNETIC=True, mgr=SimpleNamespace(root=self.root),
            _landing=lambda x, y, _area: (x, y), _monitor_rects=lambda _area: [BOX],
            _theme=lambda: SimpleNamespace(accent="#4cc2ff"))
        for patcher in (patch.object(dragging, "area_for", return_value=AREA), patch.object(dragging, "FAST", 1e9)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        self.root.destroy()
        self.root = self.widget = None
        gc.collect()   # free Tk on the main thread

    def test_follows_the_mouse_and_clicks_into_place(self):
        drag = Drag(self.widget)
        self.assertTrue(motion.dragging)
        with patch.object(motion, "enabled", return_value=False):
            drag.pointer = 310, 710
            drag.frame()
            self.assertEqual(motion._position(self.widget.win), (300, 700))
            drag.pointer = 617, 525
            drag.frame()
            self.assertEqual(motion._position(self.widget.win), (600, 512))
            self.assertTrue(drag._marks["v"].visible)
            drag.pointer = 410, 710
            drag.frame()
            self.assertFalse(drag._marks["v"].visible)
        drag.pointer = 612, 523
        self.assertEqual(drag.end(), (600, 512))
        drag.close()                                    # a second time is fine
        self.assertFalse(motion.dragging)

    def test_many_mouse_movements_make_one_frame(self):
        drag = Drag(self.widget)
        with patch.object(drag, "frame", wraps=drag.frame) as frame:
            for x in range(300, 340):
                drag.to(x, 710)
            self.assertLess(frame.call_count, 10)
        self.assertEqual(drag.pointer, (339, 710))
        drag.close()

    def test_passing_by_quickly_grabs_nothing(self):
        drag = Drag(self.widget)
        drag.pointer = 617, 525
        drag._place(grab=False)
        self.assertEqual(drag.held, (None, None))
        drag._place()
        self.assertEqual(drag.held, (600, 512))
        drag.close()

    def test_shows_where_it_lands_when_that_is_elsewhere(self):
        self.widget._landing = lambda x, y, _area: (x, 100)
        drag = Drag(self.widget)
        drag.pointer = 310, 710
        drag.frame()
        self.assertTrue(drag._marks["spot"].visible)
        self.assertEqual((drag._marks["spot"].window.x, drag._marks["spot"].window.y), (300, 100))
        drag.close()


if __name__ == "__main__":
    unittest.main()
