import gc
import tempfile
from pathlib import Path
import math
import tkinter as tk
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from desktop_widgets.ui import celebration
import os
os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')   # layout tests: no animations
os.environ.setdefault('DESKTOPWIDGETS_SCALE', '1')            # sizes in the tests are for 1080p


class NewYearTests(unittest.TestCase):
    def setUp(self):
        celebration._showing_since = None           # no show left on from another test

    def test_due_from_new_years_eve_6pm_through_january(self):
        due = celebration.new_year_due
        self.assertEqual(due(datetime(2026, 12, 31, 18, 0)), 2027)
        self.assertEqual(due(datetime(2027, 1, 1, 0, 5)), 2027)
        self.assertEqual(due(datetime(2027, 1, 31, 23, 0)), 2027)     # any first launch in January
        self.assertIsNone(due(datetime(2026, 12, 31, 17, 59)))
        self.assertIsNone(due(datetime(2027, 2, 1, 9, 0)))
        self.assertIsNone(due(datetime(2026, 7, 1)))

    def test_watch_shows_it_once_while_running_but_not_over_a_game(self):
        mgr = SimpleNamespace(data={}, root=SimpleNamespace(after=lambda ms, fn: None))
        with patch.object(celebration, 'Greeting') as show, patch('desktop_widgets.config.save'),              patch.object(celebration, 'new_year_due', return_value=2027):
            with patch.object(celebration, '_fullscreen_app_in_front', return_value=True):
                celebration.watch(mgr)
            self.assertEqual(show.call_count, 0)                       # a game is in front: wait
            with patch.object(celebration, '_fullscreen_app_in_front', return_value=False):
                celebration.watch(mgr)
                celebration.watch(mgr)
            self.assertEqual(show.call_count, 1)                       # once, not every minute

    def test_the_reset_switch_shows_it_again(self):
        mgr = SimpleNamespace(data={}, root=SimpleNamespace(after=lambda ms, fn: None))
        with patch.object(celebration, 'Greeting') as show, patch('desktop_widgets.config.save'), \
             patch.object(celebration, 'new_year_due', return_value=2027), \
             patch.object(celebration, '_fullscreen_app_in_front', return_value=False):
            celebration.watch(mgr)
            self.assertEqual(show.call_count, 1)
            celebration._showing_since = None                          # that one is over
            celebration.watch(mgr)
            self.assertEqual(show.call_count, 1)                       # seen: not again...
            mgr.data['telemetry'] = {'replay': 1}                      # ...till the server says so
            celebration.watch(mgr)
            self.assertEqual(show.call_count, 2)
            self.assertEqual(mgr.data['celebrations'], {'new_year': 2027, 'replay': 1})
            celebration._showing_since = None
            celebration.watch(mgr)
            self.assertEqual(show.call_count, 2)                       # once for each reset

    def test_no_reset_in_the_middle_of_a_show(self):
        mgr = SimpleNamespace(data={}, root=SimpleNamespace(after=lambda ms, fn: None))
        with patch.object(celebration, 'Greeting') as show, patch('desktop_widgets.config.save'), \
             patch.object(celebration, 'new_year_due', return_value=2027), \
             patch.object(celebration, '_fullscreen_app_in_front', return_value=False):
            celebration.watch(mgr)                                     # on now...
            mgr.data['telemetry'] = {'replay': 1}                      # ...when the reset comes
            celebration.watch(mgr)
            self.assertEqual(show.call_count, 1)                       # not a second one over it
            self.assertFalse(celebration.take_replay(mgr.data))
            celebration._showing_since -= celebration.SHOW_LONGEST + 1          # long over, never told
            self.assertTrue(celebration.take_replay(mgr.data))

    def test_seen_after_a_reset_is_not_reset_again(self):
        mgr = SimpleNamespace(data={'telemetry': {'replay': 2}}, root=None)
        with patch.object(celebration, 'Greeting'), patch('desktop_widgets.config.save'):
            self.assertTrue(celebration.maybe_celebrate(mgr, datetime(2027, 1, 1)))
        celebration._showing_since = None
        self.assertEqual(mgr.data['celebrations']['replay'], 2)
        self.assertFalse(celebration.take_replay(mgr.data))

    def test_ending_the_show_says_so(self):
        mgr = SimpleNamespace(data={}, root=None)
        with patch.object(celebration, 'start') as start, patch('desktop_widgets.config.save'):
            celebration.maybe_celebrate(mgr, datetime(2027, 1, 1))
            self.assertTrue(celebration.showing())
            start.call_args.kwargs['on_done']()
        self.assertFalse(celebration.showing())

    def test_shown_once_per_year(self):
        mgr = SimpleNamespace(data={}, root=None)
        with patch.object(celebration, 'Greeting') as show, patch('desktop_widgets.config.save'):
            self.assertTrue(celebration.maybe_celebrate(mgr, datetime(2027, 1, 1)))
            self.assertFalse(celebration.maybe_celebrate(mgr, datetime(2027, 1, 2)))
            self.assertFalse(celebration.maybe_celebrate(mgr, datetime(2027, 3, 1)))
            self.assertTrue(celebration.maybe_celebrate(mgr, datetime(2027, 12, 31, 20)))
        self.assertEqual(show.call_count, 2)
        self.assertEqual(mgr.data['celebrations']['new_year'], 2028)

    def test_a_preview_does_not_count_as_seen(self):
        mgr = SimpleNamespace(data={'celebrations': {'new_year': 2027}}, root=None)
        with patch.object(celebration, 'Greeting') as show, patch('desktop_widgets.config.save'):
            self.assertTrue(celebration.maybe_celebrate(mgr, datetime(2026, 12, 26), force=True))
            self.assertFalse(celebration.maybe_celebrate(mgr, datetime(2026, 12, 31, 12)))
            self.assertTrue(celebration.maybe_celebrate(mgr, datetime(2026, 12, 31, 18)))
            self.assertFalse(celebration.maybe_celebrate(mgr, datetime(2026, 12, 31, 19)))
        self.assertEqual(show.call_count, 2)

    def play(self, animate=True):
        """The whole greeting without covering the screen: what was shown on each window."""
        root = tk.Tk(); root.withdraw()
        windows = []

        class Window:
            def __init__(self, root, x, y, w, h, **k):
                self.win = tk.Toplevel(root); self.win.withdraw()
                self.x, self.y = x, y
                self.click_through = k.get('click_through', False)
                self.size, self.shown = (w, h), []
                windows.append(self)
            def show_bytes(self, data, w, h, opacity=255):
                self.shown.append(((w, h), opacity, len(data)))
            def destroy(self):
                self.win.destroy()
        def end():
            root.destroy()
            gc.collect()   # free Tk on the main thread
        self.addCleanup(end)
        for patcher in (patch('desktop_widgets.ui.layered.LayeredWindow', Window),
                        patch('desktop_widgets.services.screens.area_for', return_value=(0, 0, 1280, 720)),
                        patch('desktop_widgets.ui.motion.enabled', return_value=animate)):
            patcher.start()
            self.addCleanup(patcher.stop)
        return celebration.Greeting(SimpleNamespace(root=root, data={}), 2027, threaded=False), windows

    def test_cats_bounce_under_the_fireworks_and_it_closes(self):
        greeting, windows = self.play()
        for _ in range(180):
            greeting._tick()
        show = greeting.show
        self.assertEqual(len(windows), 1 + show.count + 4)          # the sky, cats, the year in three layers, words
        cats = windows[1:1 + show.count]
        self.assertTrue(all(cat.shown[-1][1] == 255 or cat.shown[-1][0] == (1, 1) for cat in cats))
        self.assertGreater(sum(cat.shown[-1][1] for cat in cats), 255 * 5)
        self.assertEqual(windows[0].shown[-1], ((1280, 720), 255, 1280 * 720 * 4))  # full screen, no backdrop
        self.assertTrue(show.sky.sparks or show.sky.rockets)
        for window in windows:                                      # a click does nothing
            window.win.event_generate('<Button-1>')
        self.assertIsNone(show.closed_at)
        self.assertEqual([w.click_through for w in windows].count(False), 1)    # only the greeting, for Esc
        greeting.close()
        for _ in range(15):
            greeting._tick()
        self.assertFalse(greeting.win.winfo_exists())
        self.assertIn('thank you for using DesktopWidgets', celebration.MESSAGE)

    def test_it_ends_by_itself_with_nothing_left(self):
        from desktop_widgets.ui import motion
        before = motion._running
        greeting, windows = self.play()
        for _ in range(round(celebration.END * 30) - 6):
            greeting._tick()
        self.assertEqual({window.shown[-1][1] for window in windows[1:]}, {0})      # all gone before the end
        for _ in range(10):
            greeting._tick()
        self.assertFalse(greeting.win.winfo_exists())
        self.assertEqual(motion._running, before)

    def test_it_tells_whether_it_ran_to_its_end(self):
        for close in (False, True):
            greeting, _windows = self.play()
            ended = []
            greeting.on_end = ended.append
            for step in range(round(celebration.END * 30) + 20):
                if close and step == 60:
                    greeting.close()
                if greeting.gone:
                    break
                greeting._tick()
            self.assertEqual(ended, [not close])

    def test_without_animations_no_cats_run_around(self):
        greeting, windows = self.play(animate=False)
        for _ in range(30):
            greeting._tick()
        self.assertEqual(len(windows), 5)
        self.assertEqual(windows[-1].shown[-1][1], 255)                             # the greeting
        greeting._destroy()

    def test_every_year_and_screen_fits(self):
        for w, h, year in ((1280, 680, 2027), (3840, 2080, 2031), (1080, 1880, 2100), (3440, 1400, 2111)):
            show = celebration._Show(w, h, max(0.6, min(2.2, h / 1080, w / 1300)), True, year)
            writing = show.writing
            for image, (x, y) in ((writing.layers[0], writing.at), (writing.words, writing.words_at)):
                self.assertTrue(-60 <= x and x + image.width <= w + 60 and y >= -60 and y + image.height <= h, (w, h))
            self.assertEqual(len(writing.starts), 4)
            for step in range(1, 12):
                show.sky.advance(step * 0.2)
            self.assertIsNotNone(show.sky.trails.getbbox())
            self.assertEqual(len(show.sky.frame()), w * h * 4)
            show.sky.release()
            for i in range(show.count):
                before = None
                for step in range(round(celebration.END * 60)):
                    show.time = step / 60
                    _picture, _hue, x, y = show.cat(i)
                    self.assertTrue(0 <= x <= w - show.size and y >= 0)             # never over the edge
                    if before is not None and max(before, y) < h:
                        self.assertLess(abs(y - before), h * 0.06)                  # no jumps
                    before = y
                self.assertGreaterEqual(y, h)                                       # gone in the end

    def test_cats_land_on_the_beat_in_every_colour(self):
        show = celebration._Show(1280, 680, 0.7, True, 2027)
        for i in (0, show.count - 1):               # one from the start, one that comes on the drop
            for at, long, _high in show.jumps[i][:-1]:
                show.time = at + long
                self.assertAlmostEqual(show.cat(i)[3], 680 - show.size, delta=1)
                beats = show.time / celebration.BEAT * 4
                self.assertAlmostEqual(beats, round(beats), delta=1e-6)        # on the beat
        self.assertTrue(any(at + long == celebration.DROP for at, long, _high in show.jumps[0]))
        self.assertGreater(len({show.cat(i)[1] for i in range(show.count)}), show.count // 2)
        data = show.picture(0, 0)                   # red: premultiplied, blue first
        self.assertEqual(len(data), math.prod(show.pictures[0][1].size) * 4)
        self.assertGreater(sum(data[2::4]), sum(data[0::4]) * 1.3)
        self.assertTrue(all(max(data[i:i + 3]) <= data[i + 3] + 1 for i in range(0, len(data), 4)))
        show.sky.release()

    def test_it_goes_wild_on_the_drop(self):
        show = celebration._Show(1280, 680, 0.7, True, 2027)
        sky, drop = show.sky, celebration.DROP
        bursts = [launch + flight for launch, *_rest, flight in sky.plan]
        self.assertGreaterEqual(sum(abs(at - drop) < 1e-6 for at in bursts), 15)        # all at once, all over
        on_beats = [at for at in bursts if drop < at < celebration.FALLS - 2.4]
        self.assertGreater(len(on_beats), 50)
        halves = [(at - drop) / celebration.BEAT * 2 for at in on_beats]
        self.assertTrue(all(abs(v - round(v)) < 1e-6 for v in halves))                 # on the beat
        def light(t):
            sky.time = t
            image = sky.lights((160, 85))
            return sum(image.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))) / 765
        self.assertLess(light((celebration.HUSH + celebration.RISE) / 2), light(celebration.HUSH - 0.5) / 2)    # quiet
        self.assertGreater(light(drop + 0.05), light(celebration.RISE + 0.3) * 2)
        late = [i for i in range(show.count) if show.jumps[i][0][0] >= drop]
        self.assertTrue(late)                                   # more cats on the drop
        show.time = drop - 0.1
        self.assertGreaterEqual(show.cat(late[0])[3], 680)      # not there before it
        rumble = max(map(abs, show.shake()))
        show.time = drop + 0.02
        self.assertGreater(max(map(abs, show.shake())), 3 * rumble + 10)       # the drop hits hard
        self.assertTrue(28 <= celebration.END <= 35)
        sky.release()

    def test_flashes_stay_far_below_what_is_dangerous(self):
        """Less than three a second, whatever the beat is set to."""
        sky = celebration._Show(1280, 680, 0.7, True, 2027).sky
        light = []
        for step in range(round(celebration.END * 30)):
            sky.time = step / 30
            image = sky.lights((160, 85))
            light.append(sum(image.resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))) / 765 if image else 0)
        self.assertEqual((light[0], light[-1]), (0, 0))
        starts = [i for i in range(1, len(light)) if light[i] - light[i - 1] > 0.1]
        self.assertGreater(len(starts), 10)
        self.assertGreater(min(b - a for a, b in zip(starts, starts[1:]) if b - a > 1), 30 / 3)
        sky.release()

    def test_a_song_of_your_own_is_played_and_a_broken_one_does_no_harm(self):
        said = []
        class Winmm:
            def mciSendStringW(self, words, answer, _size, _window):
                said.append(words)
                answer.value = "180000"
                return 0
        with tempfile.TemporaryDirectory() as folder, patch.object(celebration.config, 'DATA_DIR', folder), \
                patch.object(celebration, '_asset', lambda name: Path(folder) / 'app' / name):
            self.assertIsNone(celebration._Song.find())             # nothing there: a silent show
            os.mkdir(os.path.join(folder, 'app'))
            bundled = os.path.join(folder, 'app', 'song.mp3')
            with open(bundled, 'wb') as file:
                file.write(b'x')
            with patch('ctypes.WinDLL', return_value=Winmm()):
                celebration._Song.find().stop()
            self.assertIn(bundled, said[0])                         # the song that comes with the app
            said.clear()
            path = os.path.join(folder, 'new year song.mp3')
            with open(path, 'wb') as file:
                file.write(b'x')
            with patch('ctypes.WinDLL', return_value=Winmm()):
                celebration._Song.find().stop()
            self.assertIn(path, said[0])
            self.assertEqual(said[-2:], ['play newyear from 21285', 'close newyear'])
            with patch.object(Winmm, 'mciSendStringW', return_value=277), patch('ctypes.WinDLL', return_value=Winmm()):
                self.assertIsNone(celebration._Song.find())

    def test_the_song_has_one_bitrate_so_windows_starts_it_at_the_right_spot(self):
        data = celebration._asset('song.mp3').read_bytes()
        pos = 10 + ((data[6] & 127) << 21 | (data[7] & 127) << 14 | (data[8] & 127) << 7 | data[9] & 127) \
            if data[:3] == b'ID3' else 0
        rates = set()
        for _ in range(500):
            while data[pos] != 0xFF or data[pos + 1] & 0xE0 != 0xE0:
                pos += 1
            rate = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)[data[pos + 2] >> 4]
            rates.add(rate)
            pos += 144000 * rate // 44100 + (data[pos + 2] >> 1 & 1)
        self.assertEqual(len(rates), 1, rates)

    def test_colour_instead_of_light_on_a_white_wallpaper(self):
        def cover(light):
            sky = celebration._Show(1280, 680, 0.7, True, 2027, light).sky
            sky.advance(1.6)
            cover = sky.picture().split()[3]
            sky.release()
            return cover.getextrema()[1]
        self.assertEqual(cover(True), 255)                  # hides the white behind it
        self.assertLess(cover(False), 170)                  # shines on what is behind it


if __name__ == '__main__':
    unittest.main()
