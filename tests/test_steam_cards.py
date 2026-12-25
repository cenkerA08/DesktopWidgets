"""Steam's Achievements and Playtime, and Games taking the place of three types."""
import datetime
import gc
import json
import os
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')   # layout tests: no animations
os.environ.setdefault('DESKTOPWIDGETS_SCALE', '1')            # sizes in the tests are for 1080p
import desktop_widgets.manager as manager_mod
from desktop_widgets import config
from desktop_widgets.services import steam_awards, steam_time
from desktop_widgets.ui import motion, steam_cards as cards
from desktop_widgets.widgets import steam_card_widgets as sc, steam_widget


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


def _at(*parts):
    return datetime.datetime(*parts).timestamp()


class PlaytimeTests(unittest.TestCase):
    LOG = ('[2026-12-20 22:00:00] AppID 10 adding PID 1 as a tracked process "a.exe"\n'
           '[2026-12-20 22:00:01] AppID 10 adding PID 2 as a tracked process "b.exe"\n'
           '[2026-12-20 23:30:00] AppID 10 no longer tracking PID 1, exit code 0\n'
           '[2026-12-21 01:00:00] Remove 10 from running list\n'
           '[2026-12-21 10:00:00] AppID 431960 adding PID 3 as a tracked process "wallpaper.exe"\n'
           '[2026-12-21 20:00:00] Remove 431960 from running list\n'
           '[2026-12-22 10:00:00] AppID 20 adding PID 4 as a tracked process "c.exe"\n'
           '[2026-12-22 10:30:00] AppID 20 adding PID 5 as a tracked process\n'
           '[2026-12-23 09:00:00] Client version: 1\n'
           '[2026-12-26 12:00:00] AppID 30 adding PID 6 as a tracked process "d.exe"\n')

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        _write(os.path.join(self.root, 'logs', 'gameprocess_log.txt'), self.LOG)

    def test_sessions(self):
        now = _at(2026, 12, 26, 13)
        self.assertEqual(steam_time.sessions(self.root, running='30', now=now), [
            ('10', _at(2026, 12, 20, 22), _at(2026, 12, 21, 1)),
            ('20', _at(2026, 12, 22, 10), _at(2026, 12, 22, 10, 30)),       # Steam stopped: up to the last sign of life
            ('30', _at(2026, 12, 26, 12), now)])
        closed = steam_time.sessions(self.root, running='', now=now)[-1]    # not open any more, though the log says so
        self.assertEqual(closed[1], closed[2])

    def test_a_night_counts_for_both_days(self):
        played = steam_time.sessions(self.root, running='')
        days = steam_time.week(played, today=datetime.date(2026, 12, 26))
        self.assertEqual([round(d['seconds'] / 3600, 2) for d in days], [2, 1, .5, 0, 0, 0, 0])
        self.assertEqual(steam_time.weeks_back(played, datetime.date(2026, 12, 26)), 0)
        self.assertEqual(steam_time.weeks_back(played, datetime.date(2026, 12, 27)), 1)
        self.assertEqual(sum(d['seconds'] for d in steam_time.week(played, 1, datetime.date(2026, 12, 27))), 2 * 3600)

    def test_no_steam_or_log(self):
        self.assertEqual(steam_time.sessions(os.path.join(self.root, 'none'), running=''), [])
        self.assertEqual(steam_time.weeks_back([]), 0)


def _raw(name, rate, **more):
    return {'strName': name, 'strDescription': 'Do it', 'strImage': 'https://shared.steamstatic.com/a.jpg',
            'flAchieved': rate, **more}


class AwardsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        self.config = os.path.join(self.root, 'userdata', '7', 'config')
        _write(os.path.join(self.config, 'localconfig.vdf'), '')

    def game(self, appid, done, total, todo=(), got=()):
        _write(os.path.join(self.config, 'librarycache', f'{appid}.json'), json.dumps(
            [['friends', {}], ['achievements', {'data': {'nAchieved': done, 'nTotal': total,
                                                         'vecUnachieved': list(todo), 'vecHighlight': list(got)}}]]))

    def test_the_easiest_comes_first(self):
        self.game('1', 1, 5, [_raw('Hard', 1), _raw('Easy', 60)], [_raw('Common', 90), _raw('Rare', 2)])
        found = steam_awards.of('1', os.path.join(self.config, 'librarycache'))
        self.assertEqual([a['name'] for a in found['todo']], ['Easy', 'Hard'])
        self.assertEqual([a['name'] for a in found['got']], ['Rare', 'Common'])

    def test_only_played_games_that_have_them(self):
        for i, total in enumerate((20, 1, 0, 20, 20, 20, 20)):
            self.game(str(i), 1, total)
        _write(os.path.join(self.config, 'librarycache', '8.json'), 'broken')
        games = [{'appid': str(i), 'name': 'x', 'last_played': 0 if i == 3 else 9} for i in (8, 9, 0, 1, 2, 3, 4, 5, 6)]
        self.assertEqual([g['appid'] for g in steam_awards.recent(games, root=self.root)], ['0', '4', '5', '6'])

    def test_pictures_only_come_from_steam(self):
        for url in ('', 'http://shared.steamstatic.com/a.jpg', 'https://example.com/a.jpg',
                    'https://steamstatic.com.example.com/a.jpg', 'file:///C:/a.jpg'):
            with patch.object(steam_awards.threading, 'Thread') as thread:
                self.assertIsNone(steam_awards.picture(url))
                thread.assert_not_called()
        self.assertTrue(steam_awards._ours('https://shared.steamstatic.com/a.jpg'))


class DrawingTests(unittest.TestCase):
    def test_every_state_draws(self):
        for mode in ('dark', 'light'):
            t = config.get_theme(dict(config._default(), mode=mode))
            for k in (1, 7 / 6, 1.5):
                size = round(360 * k), round(cards.H * k)
                for games in (cards.sample_games(), cards.sample_games()[:1], cards.sample_games()[1:2]):
                    scene = cards.Awards(games, 2, t, 360, k)
                    for p in (0, .2, .5, 1):
                        self.assertEqual(scene.draw(Image.new('RGBA', size), p, 0, .5).size, size)
                days, names = cards.sample_week()
                for names in (names, {}):
                    scene = cards.Week(days, names, 0, True, t, 360, k)
                    for day in (None, 0, 1):
                        self.assertEqual(scene.draw(Image.new('RGBA', size), day, before=[0] * 7, p=.5).size, size)

    def test_time_in_words(self):
        self.assertEqual([cards.span(s) for s in (0, 2700, 3600, 3599, 11520)],
                         ['0 min', '45 min', '1 h', '1 h', '3 h 12 min'])
        self.assertEqual([cards.span(s, True) for s in (600, 5760, 7200, 43200)], ['10 min', '1.6 h', '2 h', '12 h'])

    def test_unknown_games_are_counted_together(self):
        day = {'date': datetime.date.today(), 'seconds': 100, 'apps': {'1': 40, '2': 30, '3': 20, '4': 7, '99': 3}}
        scene = cards.Week([day] * 7, {str(i): f'G{i}' for i in range(1, 5)}, 0, False, config.get_theme(config._default()), 360, 1)
        self.assertEqual(scene.shown(0), [('1', 'G1', 40), ('2', 'G2', 30), ('', 'Other games', 30)])


class MigrationTests(unittest.TestCase):
    def test_games_looks_like_the_type_it_was(self):
        for old, rows, now in (('banner', 1, 0), ('recent', 4, 1), ('library', 3, 4), (None, 1, 1)):
            d = config._default()
            for key in ('steam_awards', 'steam_time'):
                del d[key]
            d['design_revision'] = 9
            d['steam'] = {'enabled': True, 'x': 5, 'y': 6, 'rows': rows, **({'layout': old} if old else {})}
            d['desktop_before'] = {'singles': {'steam': {'enabled': True, 'layout': 'banner'}}}
            d = config._migrate(d)
            self.assertEqual((d['steam']['layout'], d['steam']['rows'], d['steam']['x']), ('games', now, 5))
            self.assertEqual(d['desktop_before']['singles']['steam']['rows'], 0)
            self.assertFalse(d['steam_awards']['enabled'] or d['steam_time']['enabled'])


class WidgetTests(unittest.TestCase):
    GAMES = [{'appid': str(i), 'name': f'Game {i}', 'last_played': 100 - i, 'minutes': 90, 'update': i == 1} for i in range(1, 9)]

    def setUp(self):
        now = time.time()
        awards = [dict(g, appid=x['appid'], name=x['name']) for g, x in zip(cards.sample_games(), self.GAMES)]
        patches = [patch.object(manager_mod.config, 'load', lambda: dict(config._default(), mode='dark')),
                   patch.object(config, 'save'), patch('desktop_widgets.services.hotkey.Hotkey.set'),
                   patch.object(steam_widget.steam, 'games', lambda *a: list(self.GAMES)),
                   patch.object(steam_widget.steam, 'steam_path', lambda: 'C:/none'),
                   patch.object(steam_awards, 'recent', lambda games, **k: awards),
                   patch.object(steam_time, 'running_app', lambda: ''),
                   patch.object(steam_time, 'sessions', lambda **k: [('1', now - 20 * 86400, now - 20 * 86400 + 3600), ('1', now - 60, now)]),
                   patch.object(sc, '_open')]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.mgr = manager_mod.Manager()

    def tearDown(self):
        self.mgr.root.destroy()
        self.mgr = None
        gc.collect()

    def test_one_of_each_next_to_each_other(self):
        made = [self.mgr.add_widget('steam', look) for look in ('games', 'achievements', 'playtime')]
        self.assertEqual([w.LOOK for w in made], ['games', 'achievements', 'playtime'])
        self.assertEqual(len({self.mgr._key(w) for w in made}), 3)
        rects = [w.rect() for w in made]
        for i, (x, y, w, h) in enumerate(rects):
            for ox, oy, ow, oh in rects[i + 1:]:
                self.assertFalse(x < ox + ow and ox < x + w and y < oy + oh and oy < y + h)
        self.assertIs(self.mgr.set_look(made[0], 'playtime'), made[0])          # it is there already
        self.mgr.remove_widget(made[2], ask=False)
        new = self.mgr.set_look(made[0], 'playtime')
        self.assertEqual((new.LOOK, new.rect()[:2]), ('playtime', rects[0][:2]))
        self.assertFalse(self.mgr.data['steam']['enabled'])

    def test_rows_of_games(self):
        widget = self.mgr.add_widget('steam', 'games')
        for rows in range(0, 8):
            widget._home_block()['rows'] = rows
            self.assertEqual(widget._natural_h, steam_widget.height_for(rows))
            widget._set_height(widget._natural_h)
            self.assertEqual(widget.rows, rows)
            self.mgr._reshape(widget)

    def test_a_ring_opens_and_closes(self):
        widget = self.mgr.add_widget('steam', 'achievements')
        size = widget.rect()
        next(s for s in widget._spots if s['key'] == ('game', 1))['click']()
        self.assertEqual((widget.opened, widget._which, widget._p.value), (True, 1, 1.0))
        self.assertEqual(widget.rect(), size)
        widget._spots[0]['click']()
        self.assertFalse(widget.opened)
        next(s for s in widget._spots if s['key'] == 'foot')['click']()
        sc._open.assert_called_with('steam://open/downloads')

    def test_earlier_weeks(self):
        widget = self.mgr.add_widget('steam', 'playtime')
        wheel = SimpleNamespace(delta=-120)
        for back in (1, 2, 2):
            widget._wheel(wheel)
            self.assertEqual(widget._back, back)
        self.assertEqual(round(sum(d['seconds'] for d in widget._scene.days)), 3600)
        widget.turn(-1)
        widget._light(('day', 3))
        self.assertEqual(widget._pointed(), 3)
        self.assertEqual(motion._running, 0)


if __name__ == '__main__':
    unittest.main()
