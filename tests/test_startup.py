"""A quick start at sign-in: normal speed, no delay, old tasks replaced."""
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from desktop_widgets import utils
from desktop_widgets.services import startup


class StartupTests(unittest.TestCase):
    def test_a_window_that_closes_while_looking_for_taskbars_is_skipped(self):
        import win32gui
        from desktop_widgets.services import screens
        with patch.object(win32gui, "GetWindowRect", side_effect=win32gui.error(1400, "GetWindowRect", "gone")), \
                patch.object(win32gui, "FindWindowEx", side_effect=[1, 0]):
            self.assertEqual(screens._taskbar_bounds(), [])

    def test_a_slowed_down_process_goes_back_to_normal(self):
        code = ("from desktop_widgets.services import startup as s; import ctypes;"
                "k = ctypes.WinDLL('kernel32'); p = ctypes.c_void_p(-1); io = ctypes.c_ulong();"
                "ctypes.WinDLL('ntdll').NtSetInformationProcess(p, 33, ctypes.byref(ctypes.c_ulong(1)), 4);"
                "print(s.run_at_full_speed(), k.GetPriorityClass(p), s.run_at_full_speed());"
                "ctypes.WinDLL('ntdll').NtQueryInformationProcess(p, 33, ctypes.byref(io), 4, None); print(io.value)")
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                             cwd=Path(__file__).resolve().parents[1],
                             creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        self.assertEqual(out.stdout.split(), ["True", "32", "False", "2"], out.stderr)

    def test_new_tasks_start_at_once_and_only_our_old_ones_are_replaced(self):
        written = []

        def run(command, **_kw):
            written.append(Path(command[command.index("/XML") + 1]).read_text(encoding="utf-16"))
            return subprocess.CompletedProcess(command, 0)
        with patch.object(utils.subprocess, "run", run):
            self.assertTrue(utils.create_task(r"C:\Apps\DesktopWidget.exe"))
        new = written[0]
        self.assertNotIn("Delay", new)
        self.assertIn(r"C:\Apps\DesktopWidget.exe", new)
        old = new.replace("<Priority>5</Priority>", "<Priority>7</Priority>")
        self.assertNotEqual(old, new)
        self.assertFalse(startup.needs_renewal(new, r"c:\apps\desktopwidget.exe"))
        self.assertTrue(startup.needs_renewal(old, r"c:\apps\desktopwidget.exe"))
        self.assertFalse(startup.needs_renewal(old, r"C:\Elsewhere\DesktopWidget.exe"))


if __name__ == "__main__":
    unittest.main()
