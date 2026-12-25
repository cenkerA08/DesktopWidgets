"""The dot under open apps, and a dock that stays put while the taskbar is busy."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from desktop_widgets.services import running, screens

STORE_APP = r"shell:AppsFolder\5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"


def process(exe, status="running", pid=1):
    return SimpleNamespace(info={"exe": exe}, pid=pid, status=lambda: status)


class RunningTests(unittest.TestCase):
    def found(self, *processes, store=""):
        with patch("psutil.process_iter", return_value=processes), \
                patch.object(running, "_store_id", return_value=store.lower()):
            return running._snapshot()

    def test_an_app_that_updated_itself_is_still_recognised(self):
        for pinned, runs in (
                (r"C:\L\Discord\app-1.0.9232\Discord.exe", r"C:\L\Discord\app-1.0.9275\Discord.exe"),
                (r"C:\L\GitHubDesktop\GitHubDesktop.exe", r"C:\L\GitHubDesktop\app-3.5.8\GitHubDesktop.exe"),
                (r"C:\L\CapCut\Apps\CapCut.exe", r"C:\L\CapCut\Apps\8.3.0.3497\CapCut.exe"),
                (r"C:\R\version-2c6fd5e09aaf4cfa\RobloxPlayerBeta.exe", r"C:\R\version-4ea8e85481e34f46\RobloxPlayerBeta.exe")):
            self.assertIn(running._target(pinned), self.found(process(runs)), pinned)

    def test_starters_count_when_the_app_they_start_is_open(self):
        for pinned, runs in ((r"C:\EA\EALauncher.exe", r"C:\EA\EADesktop.exe"),
                             (r"C:\B\Battle.net Launcher.exe", r"C:\B\Battle.net.exe"),
                             (r"C:\V\RobloxStudioInstaller.exe", r"C:\V\version-f5b76192db064e09\RobloxStudioBeta.exe")):
            self.assertIn(running._target(pinned), self.found(process(runs)), pinned)

    def test_other_programs_are_not_mixed_up(self):
        self.assertNotIn(running._target(r"C:\A\Tool.exe"), self.found(process(r"C:\B\Tool.exe")))
        self.assertNotIn(running._target(r"C:\Office16\WINWORD.EXE"), self.found(process(r"C:\Office16\EXCEL.EXE")))

    def test_store_apps_get_a_dot_unless_windows_suspended_them(self):
        exe = r"C:\Program Files\WindowsApps\WhatsApp_1_x64\WhatsApp.Root.exe"
        self.assertIn(running._target(STORE_APP), self.found(process(exe), store=STORE_APP))
        self.assertNotIn(running._target(STORE_APP), self.found(process(exe, "stopped"), store=STORE_APP))


class TaskbarTests(unittest.TestCase):
    MONITOR = (0, 0, 2560, 1440)

    def setUp(self):
        for name in ("_cached", "_expires"):
            p = patch.object(screens, name, getattr(screens, name)); p.start(); self.addCleanup(p.stop)
        for name in ("_taskbars", "_scales"):
            p = patch.dict(getattr(screens, name), clear=True); p.start(); self.addCleanup(p.stop)

    def area(self, taskbars, now):
        info = {"Monitor": self.MONITOR, "Work": self.MONITOR}
        with patch.object(screens, "_taskbar_bounds", return_value=taskbars), \
                patch.object(screens.time, "monotonic", return_value=now), \
                patch("win32api.EnumDisplayMonitors", return_value=[(1, None, None)]), \
                patch("win32api.GetMonitorInfo", return_value=info), patch.object(screens, "_dpi", return_value=96):
            screens._expires = 0
            return screens.work_areas(None)[0]

    def test_a_hidden_taskbar_that_is_missing_for_a_moment_keeps_its_place(self):
        there = [(self.MONITOR, 3, 48)]
        self.assertEqual(self.area(there, 1000), (0, 0, 2560, 1392))
        self.assertEqual(self.area([], 1010), (0, 0, 2560, 1392))
        self.assertEqual(self.area([], 1050), self.MONITOR)             # really gone
        self.assertEqual(self.area(there, 1060), (0, 0, 2560, 1392))

    def test_a_taskbar_moved_to_another_side_counts_at_once(self):
        self.area([(self.MONITOR, 3, 48)], 1000)
        self.assertEqual(self.area([(self.MONITOR, 1, 48)], 1001), (0, 48, 2560, 1440))


if __name__ == "__main__":
    unittest.main()
