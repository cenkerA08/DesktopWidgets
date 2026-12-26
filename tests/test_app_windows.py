"""Showing and closing apps from their icon: real windows of a real, separate program."""
import os
import subprocess
import sys
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from desktop_widgets.manager import Manager
from desktop_widgets.services import app_windows, running

EXE = getattr(sys, "_base_executable", sys.executable)
PROGRAM = """
import sys, tkinter as tk
root = tk.Tk(); root.geometry('200x100+40+40')
if sys.argv[1] == 'two':
    tk.Toplevel(root).geometry('200x100+80+80')
if sys.argv[1] == 'small':
    root.update(); root.iconify()
if sys.argv[1] == 'hidden':
    root.withdraw()
if sys.argv[1] == 'asks':
    root.protocol('WM_DELETE_WINDOW', lambda: print('asked', flush=True))
root.update(); print('ready', flush=True)
root.after(20000, root.destroy); root.mainloop()
"""


class ClosingTests(unittest.TestCase):
    def start(self, what):
        proc = subprocess.Popen([EXE, "-c", PROGRAM, what], stdout=subprocess.PIPE, text=True)
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        self.assertEqual(proc.stdout.readline().strip(), "ready")
        # Only this process counts, whatever else runs on the same Python.
        for p in (patch.object(app_windows, "_is", side_effect=lambda pid, target: pid == proc.pid),
                  patch.object(running, "target", return_value=r"c:\some\app.exe"),
                  patch.object(running, "is_running", return_value=True)):
            p.start()
            self.addCleanup(p.stop)
        return proc

    def test_close_asks_every_window(self):
        proc = self.start("two")
        self.assertEqual(len(app_windows.windows("app")), 2)
        self.assertTrue(app_windows.close("app"))
        self.assertEqual(proc.wait(5), 0)                       # left by itself, was not ended

    def test_an_app_that_wants_to_ask_something_stays(self):
        proc = self.start("asks")
        self.assertTrue(app_windows.close("app"))
        self.assertEqual(proc.stdout.readline().strip(), "asked")
        self.assertTrue(app_windows.quit_app("app"))                # it has a window: never ended
        time.sleep(0.2)
        self.assertIsNone(proc.poll())

    def test_a_minimised_window_comes_back(self):
        self.start("small")
        hwnd, = app_windows.windows("app")
        self.assertTrue(app_windows._user.IsIconic(hwnd))
        app_windows.show("app")
        end = time.time() + 3
        while app_windows._user.IsIconic(hwnd) and time.time() < end:
            time.sleep(0.02)
        self.assertFalse(app_windows._user.IsIconic(hwnd))

    def test_the_last_used_window_comes_first_and_then_the_next(self):
        shown = []
        with patch.object(app_windows, "_user", Mock(IsIconic=Mock(return_value=0), SetForegroundWindow=shown.append,
                                                       GetForegroundWindow=lambda: shown[-1])), \
                patch.object(app_windows, "windows", return_value=[1, 2, 3]):
            for front in (False, True):
                with patch.object(app_windows, "_in_front", return_value=front):
                    app_windows.show("app")
        self.assertEqual(shown, [1, 3])

    def test_a_click_starts_what_is_not_open_or_has_its_own_orders(self):
        with patch.object(app_windows, "windows", return_value=[]):
            self.assertFalse(app_windows.show("app"))
        with patch.object(app_windows, "windows", return_value=[1]), patch.object(running, "_starts_more", {"game.lnk"}):
            self.assertFalse(app_windows.show("game.lnk"))

    def test_the_app_in_use_is_recognised(self):
        proc = self.start("two")
        hwnd = app_windows.windows("app")[0]
        mine = running._norm(app_windows._exe(proc.pid))
        with patch.object(running, "target", side_effect={"this": mine, "other": r"c:\\other.exe"}.get):
            self.assertEqual(app_windows.apps_of(hwnd, ["this", "other", "unknown"]), {"this"})
        with patch.object(app_windows, "_pid", return_value=os.getpid()):
            self.assertIsNone(app_windows.apps_of(hwnd, ["this"]))      # one of our own widgets

    def test_quit_ends_an_app_without_a_window(self):
        proc = self.start("hidden")
        self.assertEqual(app_windows.windows("app"), [])
        self.assertTrue(app_windows.quit_app("app"))
        self.assertNotEqual(proc.wait(5), 0)

    def test_parts_of_windows_are_never_ended(self):
        shell = os.path.normcase(os.path.join(os.environ["WINDIR"], "explorer.exe"))
        with patch.object(running, "target", return_value=shell), patch.object(running, "is_running", return_value=True):
            self.assertFalse(app_windows.can_quit("app"))
            for hwnd in app_windows.windows("app"):                 # folders, not the desktop or taskbar
                self.assertEqual(app_windows._class(hwnd), "CabinetWClass")

    def test_the_menu_offers_what_fits(self):
        mgr = SimpleNamespace(_end_app=Mock())
        def labels(is_open, count, may=True):
            with patch.object(running, "is_running", return_value=is_open), \
                    patch.object(app_windows, "windows", return_value=[1] * count), \
                    patch.object(app_windows, "can_quit", return_value=may):
                return [item[0] for item in Manager._close_items(mgr, "app", "App")]
        self.assertEqual(labels(False, 0), [])
        self.assertEqual(labels(True, 1), ["Close"])
        self.assertEqual(labels(True, 3), ["Close 3 windows"])
        self.assertEqual(labels(True, 0), ["Quit"])
        self.assertEqual(labels(True, 0, may=False), [])


if __name__ == "__main__":
    unittest.main()
