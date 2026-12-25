"""Finding games and programs, searching them, and the window to add them."""
import json
import os
import tempfile
import tkinter
import unittest
from concurrent.futures import Future
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("DESKTOPWIDGETS_REDUCED_MOTION", "1")
from desktop_widgets import config
from desktop_widgets.services import catalog
from desktop_widgets.services.apps import normalize_path
from desktop_widgets.services.search import find
from desktop_widgets.ui import app_picker


def entry(name, kind="program", source="", **more):
    return {"name": name, "path": f"C:/{name}.lnk", "kind": kind, "source": source, **more}


class CatalogTests(unittest.TestCase):
    def test_epic_games_without_add_ons_and_half_downloads(self):
        base = {"DisplayName": "Rocket League®", "AppName": "Sugar", "MainGameAppName": "Sugar", "CatalogNamespace": "n",
                "CatalogItemId": "i", "AppCategories": ["games"], "InstallLocation": "C:/x", "LaunchExecutable": "a.exe"}
        with tempfile.TemporaryDirectory() as folder:
            for i, change in enumerate(({}, {"bIsIncompleteInstall": True}, {"AppName": "Skin"}, {"AppCategories": ["addons"]})):
                with open(os.path.join(folder, f"{i}.item"), "w", encoding="utf-8") as f:
                    json.dump({**base, **change}, f)
            with open(os.path.join(folder, "broken.item"), "w") as f:
                f.write("{")
            games = catalog.epic_games(folder)
        self.assertEqual([g["name"] for g in games], ["Rocket League"])
        self.assertEqual(games[0]["launch"], "com.epicgames.launcher://apps/n%3Ai%3ASugar?action=launch&silent=true")

    def test_what_a_shortcut_is(self):
        def kind(name, target="", folder="", app_id="", **more):
            return catalog.classify({"name": name, "path": f"C:/{name}.lnk", **more}, target, folder, app_id, {"studio.game"})
        for name, target in (("Uninstall Node.js", "C:/x.exe"), ("Python Manuals", "C:/x.exe"), ("Site", "https://a.b"),
                             ("Guide", "C:/a.chm"), ("Steam Support Center", "")):
            self.assertIsNone(kind(name, target), name)
        self.assertEqual(kind("Steam", "D:\\Games\\Steam\\steam.exe"), "launcher")
        self.assertEqual(kind("EA app Updater", "C:/x.exe"), "tool")
        self.assertEqual(kind("Notepad", app_id="{1AC14E77-0}\\notepad.exe"), "tool")
        self.assertEqual(kind("Services", folder="Administrative Tools"), "tool")
        self.assertEqual(kind("VALORANT", folder="Riot Games"), "game")
        self.assertEqual(kind("Call of Duty", "battlenet://game/auks"), "game")
        self.assertEqual(kind("Abyssus", app_id="Studio.Game_x!App"), "game")
        self.assertEqual(kind("Spotify", "C:/Spotify.exe"), "program")

    def test_a_shortcut_to_a_known_game_is_not_listed_twice(self):
        games = [dict(entry("FOR HONOR", "game", "Steam"), launch="steam://rungameid/1"),
                 dict(entry("Battlefield 1", "game", "EA"), folder="C:/EA Games/BF1")]
        others = [dict(entry("For Honor", "game", "Steam"), launch="steam://rungameid/1"),
                  entry("BF", target="C:/EA Games/BF1/bf1.exe"), entry("Word")]
        self.assertEqual([e["name"] for e in catalog.merge(games, others)], ["Battlefield 1", "FOR HONOR", "Word"])

    def test_game_links_survive_loading(self):
        self.assertEqual(normalize_path("steam://rungameid/730"), "steam://rungameid/730")


class SearchTests(unittest.TestCase):
    def test_how_people_type(self):
        names = [entry(n, "game", "Steam") for n in ("Counter-Strike 2", "Grand Theft Auto V", "Assassin's Creed Shadows",
                                                      "Tom Clancy's Rainbow Six Siege", "Minecraft Launcher")] + \
            [entry("Call of Duty", "game", "Battle.net"), entry("Visual Studio Code"), entry("Steam", "launcher"),
             entry("Task Manager", "tool"), entry("Taskade")]
        for query, best in (("cs2", "Counter-Strike 2"), ("gta", "Grand Theft Auto V"), ("cod", "Call of Duty"),
                            ("assassins", "Assassin's Creed Shadows"), ("r6", "Tom Clancy's Rainbow Six Siege"),
                            ("call duty", "Call of Duty"), ("minecarft", "Minecraft Launcher"), ("steam", "Steam"),
                            ("vscode", "Visual Studio Code"), ("task", "Taskade"), ("task manager", "Task Manager")):
            self.assertEqual(find(names, query)[0]["name"], best, query)
        self.assertEqual(find(names, "qqqq"), [])
        self.assertEqual(len(find(names, "steam")), 6)          # and its games
        self.assertNotIn("Task Manager", [e["name"] for e in find(names, "")])


class PickerTests(unittest.TestCase):
    def setUp(self):
        self.root = tkinter.Tk()
        self.root.withdraw()
        self.added = []
        entries = [entry("Doom", "game", "Steam", launch="steam://rungameid/1", last_played=5),
                   entry("Steam", "launcher"), entry("Spotify"), entry("Word", target="C:/office/word.exe"),
                   entry("Registry Editor", "tool")]
        done = Future()
        done.set_result(entries)
        mgr = SimpleNamespace(root=self.root, data=config._default())
        group = {"id": 1, "name": "Apps", "units": 2, "apps": [{"name": "winword", "path": "C:/office/word.exe"}]}
        with patch.object(app_picker, "ThreadPoolExecutor") as pool, patch.dict(app_picker._last, entries=None):
            pool.return_value.submit.return_value = done
            self.picker = app_picker.AppPicker(mgr, self.added.extend, group)
            self.picker.group["apps"][0]["path"] = os.path.normcase("C:/office/word.exe")
            self.picker.there = {catalog.identity(a) for a in group["apps"]}
            self.picker.poll()

    def tearDown(self):
        self.root.destroy()

    def shown(self):
        return [e["name"] for e, _x, _y in self.picker.places]

    def test_pick_with_the_keyboard_and_add_only_what_is_kept(self):
        p = self.picker
        p.query.set("doom")
        p._enter()
        self.assertEqual((p.query.get(), [e["name"] for e in p.selected.values()]), ("", ["Doom"]))
        p.toggle(self.shown().index("Spotify"))
        p._enter()
        self.assertEqual(self.added, [{"name": "Doom", "path": "C:/Doom.lnk", "launch": "steam://rungameid/1"},
                                      {"name": "Spotify", "path": "C:/Spotify.lnk"}])

    def test_what_is_there_already_cannot_be_picked_again(self):
        p = self.picker
        p.toggle(self.shown().index("Word"))
        self.assertEqual(p.selected, {})

    def test_tools_stay_away_until_asked_for(self):
        p = self.picker
        self.assertNotIn("Registry Editor", self.shown())
        p.set_tab("programs")
        self.assertNotIn("Registry Editor", self.shown())
        p._show_tools()
        self.assertIn("Registry Editor", self.shown())
        p.set_tab("games")
        self.assertEqual(self.shown(), ["Doom", "Steam"])

    def test_every_type_of_widget_has_its_picture(self):
        from desktop_widgets.ui import previews
        t = config.get_theme(config._default())
        for look in ("dock", "icons", "tiles", "tabs", "piles"):
            for count in (0, 1, 7, 60):
                apps = [{"name": f"App {i}", "path": ""} for i in range(count)]
                image = previews.widget(look, {"name": "Apps", "units": 2}, apps, ("Apps", "Other"), t, 268, 400)
                self.assertEqual(image.size, (536, 800), (look, count))


if __name__ == "__main__":
    unittest.main()
