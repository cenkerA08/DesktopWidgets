"""App tabs: several groups of apps in one widget."""
import gc
import unittest
from unittest.mock import patch

from desktop_widgets import config
import desktop_widgets.manager as manager_mod
import os
os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')   # layout tests: no animations
os.environ.setdefault('DESKTOPWIDGETS_SCALE', '1')            # sizes in the tests are for 1080p


def _data():
    d = config._default()
    d["groups"] = [
        {"id": 1, "name": "Racing", "apps": [{"path": r"C:\Windows\notepad.exe", "name": "A"}],
         "x": 60, "y": 60, "cols": 4, "collapsed": False, "theme_override": None},
        {"id": 2, "name": "Shooters", "apps": [{"path": rf"C:\x\{i}.exe", "name": str(i)} for i in range(9)],
         "x": 60, "y": 300, "cols": 4, "collapsed": False, "theme_override": None},
        {"id": 3, "name": "Tools", "apps": [], "x": 400, "y": 60, "cols": 4,
         "collapsed": False, "theme_override": None},
    ]
    d["next_id"] = 10
    return d


class StackTests(unittest.TestCase):
    def setUp(self):
        self.patches = [patch.object(config, "save"), patch.object(config, "load", return_value=_data()),
                        patch.object(manager_mod, "TRAY_OK", False),
                        patch("desktop_widgets.services.apps.repair_missing_shortcuts", return_value=False)]
        for p in self.patches:
            p.start()
        self.mgr = manager_mod.Manager()

    def tearDown(self):
        self.mgr.root.destroy()
        self.mgr = None
        gc.collect()   # free Tk on the main thread
        for p in self.patches:
            p.stop()

    def tabs(self, *gids):
        """A tabs widget holding these groups."""
        stack = self.mgr.set_look(self.mgr.wins[gids[0]], "tabs")
        for gid in gids[1:]:
            self.mgr.add_tab(stack.stack, gid)
        return stack

    def test_tabs_replace_the_loose_widgets_and_flip(self):
        stack = self.tabs(1, 2)
        self.assertEqual(set(self.mgr.wins), {3})
        self.assertEqual(self.mgr.data["stacks"][0]["groups"], [1, 2])
        stack.flip_to(0, animate=False)
        self.assertEqual(stack.group["name"], "Racing")
        height = stack.H
        stack.flip_to(1, animate=False)
        self.assertEqual(stack.group["name"], "Shooters")
        self.assertEqual(stack.H, height)        # sized for the fullest tab: no jump
        stack.flip(1)                            # wraps around
        self.assertEqual(stack.group["name"], "Racing")

    def test_added_apps_show_in_the_tab(self):
        stack = self.tabs(1, 2)
        self.assertIs(self.mgr.group_widget(2), stack)
        self.mgr.add_app_entries(1, [{"path": r"C:\Windows\regedit.exe", "name": "B"}])
        stack.flip_to(0, animate=False)
        self.assertEqual(len(stack.group["apps"]), 2)

    def test_move_take_out_and_delete_tabs(self):
        self.tabs(1, 2, 3)
        self.mgr.move_tab(3, -1)
        self.assertEqual(self.mgr.data["stacks"][0]["groups"], [1, 3, 2])
        self.mgr.take_out_tab(1)
        self.assertEqual(set(self.mgr.wins), {1})
        with patch.object(manager_mod, "ask_confirm", return_value=True):
            self.mgr.delete_tab(2)
        self.assertEqual(self.mgr.data["stacks"][0]["groups"], [3])
        self.assertEqual({g["id"] for g in self.mgr.data["groups"]}, {1, 3})

    def test_removing_the_widget_removes_its_tabs(self):
        stack = self.tabs(1, 2)
        with patch.object(manager_mod, "ask_confirm", return_value=False):
            self.mgr.remove_widget(stack)
        self.assertEqual(len(self.mgr.data["stacks"]), 1)          # asked first
        with patch.object(manager_mod, "ask_confirm", return_value=True):
            self.mgr.remove_widget(stack)
        self.assertEqual((self.mgr.data["stacks"], self.mgr.stack_wins), ([], {}))
        self.assertEqual([g["id"] for g in self.mgr.data["groups"]], [3])

    def test_edit_panel_opens_for_every_kind_of_widget(self):
        stack = self.tabs(1, 2)
        for widget in (stack, self.mgr.wins[3], self.mgr.add_widget("notes", "small"),
                       self.mgr.add_widget("system", "graphs"), self.mgr.add_widget("media", "player")):
            self.mgr.edit_widget(widget)
            self.assertTrue(self.mgr._editor.win.winfo_exists())
            self.assertGreater(len(self.mgr.widget_menu_items(widget)), 1)
        self.mgr.close_editor()

    def test_renaming_and_changing_type_in_the_edit_panel(self):
        self.mgr.edit_widget(self.mgr.wins[2])
        editor = self.mgr._editor
        editor._rename("Games")
        self.assertEqual(self.mgr.group(2)["name"], "Games")
        editor._set_look("dock")
        self.assertIs(editor.widget, self.mgr.wins[2])
        self.assertEqual(self.mgr.group(2)["layout"], "dock")
        self.mgr.close_editor()


class StackMigrationTests(unittest.TestCase):
    def test_missing_and_duplicate_folders_are_dropped(self):
        d = _data()
        d["stacks"] = [{"id": 20, "name": "A", "groups": [1, 99, 2]},
                       {"id": 21, "name": "B", "groups": [2]},
                       {"id": 22, "name": "C", "groups": [3]}]
        out = config._migrate(d)
        self.assertEqual([st["groups"] for st in out["stacks"]], [[1, 2], [3]])
        self.assertEqual(out["stacks"][0]["active"], 0)


if __name__ == "__main__":
    unittest.main()
