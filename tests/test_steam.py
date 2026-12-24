import os
import tempfile
import time
import unittest

os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')
from desktop_widgets.services import steam


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


class SteamLibraryTests(unittest.TestCase):
    def test_parses_keyvalues(self):
        data = steam.parse_vdf('"A" { "b" "1" "C" { "d" "two words" } } "e" "3"')
        self.assertEqual(data, {'A': {'b': '1', 'C': {'d': 'two words'}}, 'e': '3'})

    def test_games_with_play_history_newest_first_and_no_tools(self):
        with tempfile.TemporaryDirectory() as root:
            apps = os.path.join(root, 'steamapps')
            for appid, name in (('10', 'Old Game'), ('20', 'New Game'), ('30', 'Never Played'),
                                ('228980', 'Steamworks Common Redistributables')):
                write(os.path.join(apps, f'appmanifest_{appid}.acf'),
                      f'"AppState" {{ "appid" "{appid}" "name" "{name}" }}')
            write(os.path.join(apps, 'libraryfolders.vdf'), '"libraryfolders" { }')
            write(os.path.join(root, 'userdata', '1', 'config', 'localconfig.vdf'),
                  '"UserLocalConfigStore" { "Software" { "Valve" { "Steam" { "apps" {'
                  ' "10" { "LastPlayed" "1000" "Playtime" "90" }'
                  ' "20" { "LastPlayed" "2000" "Playtime" "30" } } } } } }')
            games = steam.games(root)
            self.assertEqual([g['name'] for g in games], ['New Game', 'Old Game', 'Never Played'])
            self.assertEqual(games[1]['minutes'], 90)
            self.assertEqual([g['name'] for g in steam.recently_played(games)], ['New Game', 'Old Game'])

    def test_played_label(self):
        now = time.time()
        self.assertEqual(steam.played_label({'last_played': now - 100, 'minutes': 150}, now), 'Today · 2 h')
        self.assertEqual(steam.played_label({'last_played': now - 3 * 86400, 'minutes': 40}, now),
                         '3 days ago · 40 min')

    def test_auto_arrange_includes_the_steam_widget(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from desktop_widgets.manager import Manager
        class Widget:
            def rect(self):
                return (100, 100, 380, 500)
        steam_widget = Widget()
        mgr = SimpleNamespace(wins={}, stack_wins={}, docs_wins={}, statsplus_win=None, media_win=None,
                              notes_win=None, steam_win=steam_widget, root=None,
                              data={'steam': {'enabled': True}})
        with patch('desktop_widgets.services.screens.area_for', return_value=(0, 0, 1920, 1040)):
            blocks, by_area = Manager._arrange_inputs(mgr)
        self.assertIs(blocks[steam_widget], mgr.data['steam'])
        self.assertIn(steam_widget, by_area[(0, 0, 1920, 1040)])

    def test_launch_url(self):
        self.assertEqual(steam.launch_url('440'), 'steam://rungameid/440')


if __name__ == '__main__':
    unittest.main()
