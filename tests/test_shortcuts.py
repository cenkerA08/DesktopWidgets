"""Apps from the desktop keep working after their shortcut is thrown away, and
get a real shortcut when they go back there."""
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from desktop_widgets import config, utils
from desktop_widgets.services import catalog, shortcuts

NOTEPAD = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "System32", "notepad.exe")


class ShortcutTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.desktop, self.menu = os.path.join(folder.name, "Desktop"), os.path.join(folder.name, "menu")
        os.makedirs(self.desktop)
        os.makedirs(os.path.join(self.menu, r"Microsoft\Windows\Start Menu\Programs"))
        for p in (patch.object(config, "DATA_DIR", os.path.join(folder.name, "data")),
                  patch.object(shortcuts, "desktop_folder", return_value=self.desktop),
                  patch.dict(config.URL_APPS, {}, clear=True),
                  patch.dict(os.environ, {"APPDATA": self.menu, "PROGRAMDATA": self.menu})):
            p.start()
            self.addCleanup(p.stop)

    def at(self, name):
        return os.path.join(self.desktop, name)

    def link(self, path, target=NOTEPAD, arguments=""):
        shortcuts._write_link(path, target, arguments)
        return {"name": os.path.splitext(os.path.basename(path))[0], "path": path}

    def look_after(self, paths):
        thread = threading.Thread(target=shortcuts._look_after, args=(paths,))      # as in the app: it has its own COM
        thread.start()
        thread.join()

    def test_an_app_can_go_into_a_widget_and_back(self):
        app = self.link(self.at("Editor.lnk"), arguments="/A")
        shortcuts.keep(app["path"])
        os.remove(app["path"])                                  # tidied away
        with patch.object(utils.os, "startfile") as start:
            utils.launch_app(app["path"])                       # still opens from the widget
        self.assertEqual(shortcuts._link(start.call_args.args[0]), (NOTEPAD, "/A"))
        self.assertTrue(shortcuts.put_on_desktop(app))
        self.assertEqual(shortcuts._link(app["path"]), (NOTEPAD, "/A"))

    def test_a_shortcut_that_never_left_is_not_touched(self):
        app = self.link(self.at("Editor.lnk"))
        before = Path(app["path"]).read_bytes()
        self.assertTrue(shortcuts.put_on_desktop(app))
        self.assertEqual(Path(app["path"]).read_bytes(), before)
        self.assertEqual(os.listdir(self.desktop), ["Editor.lnk"])

    def test_a_game_goes_back_as_its_launchers_link(self):
        app = {"name": "Portal: 2", "path": self.at("Portal 2.url"), "launch": "steam://rungameid/620"}
        for _ in range(2):
            self.assertTrue(shortcuts.put_on_desktop(app))
        self.assertEqual(os.listdir(self.desktop), ["Portal 2.url"])
        self.assertEqual(shortcuts._url(self.at("Portal 2.url")), "steam://rungameid/620")

    def test_nothing_else_with_that_name_is_overwritten(self):
        self.link(self.at("Editor.lnk"), os.path.join(os.path.dirname(NOTEPAD), "cmd.exe"))
        self.assertTrue(shortcuts.put_on_desktop({"name": "Editor", "path": NOTEPAD}))
        self.assertEqual(shortcuts._link(self.at("Editor (2).lnk"))[0], NOTEPAD)

    def test_store_apps_and_names_in_any_language(self):
        self.assertTrue(shortcuts.put_on_desktop({"name": "日本 ✓", "path": NOTEPAD}))
        self.assertTrue(shortcuts.put_on_desktop({"name": "Settings", "path": "shell:AppsFolder\\windows.immersivecontrolpanel_"
                                                  "cw5n1h2txyewy!microsoft.windows.immersivecontrolpanel"}))
        self.assertEqual(sorted(os.listdir(self.desktop)), ["Settings.lnk", "日本 ✓.lnk"])

    def test_discord_is_started_by_its_updater(self):
        home = os.path.join(self.desktop, "..", "Discord")
        os.makedirs(os.path.join(home, "app-1.0.2"))
        for file in ("Update.exe", r"app-1.0.2\Discord.exe"):
            open(os.path.join(home, file), "w").close()
        self.assertTrue(shortcuts.put_on_desktop({"name": "Discord", "path": os.path.join(home, "app-1.0.1", "Discord.exe")}))
        target, arguments = shortcuts._link(self.at("Discord.lnk"))
        self.assertEqual((os.path.basename(target), arguments), ("Update.exe", "--processStart Discord.exe"))

    def test_an_app_that_is_gone_is_not_put_back(self):
        for path in (self.at("Gone.lnk"), r"C:\none\gone.exe"):
            self.assertFalse(shortcuts.put_on_desktop({"name": "Gone", "path": path}))
        self.assertEqual(os.listdir(self.desktop), [])

    def test_a_lost_shortcut_is_found_in_the_start_menu(self):
        self.link(os.path.join(self.menu, r"Microsoft\Windows\Start Menu\Programs", "Launcher.lnk"))
        path = self.at("Launcher.lnk")
        self.look_after([path])
        self.assertEqual(shortcuts.working(path), shortcuts._copy_of(path))

    def test_broken_ones_on_the_desktop_are_mended(self):
        self.link(self.at("Portal 2.lnk"), self.at("Portal 2.url"))         # as older versions made them
        self.link(self.at("Editor.lnk"), self.at("Editor.url"))
        self.link(self.at("Unknown.lnk"), self.at("Unknown.url"))
        self.link(self.at("Fine.lnk"))
        found = [{"name": "Portal 2", "path": "steam://rungameid/620", "launch": "steam://rungameid/620"},
                 {"name": "Editor", "path": NOTEPAD}]
        with patch.object(catalog, "find_all", return_value=found):
            self.look_after([])
        self.assertEqual(sorted(os.listdir(self.desktop)), ["Editor.lnk", "Fine.lnk", "Portal 2.url", "Unknown.lnk"])
        self.assertEqual(shortcuts._link(self.at("Editor.lnk"))[0], NOTEPAD)


if __name__ == "__main__":
    unittest.main()
