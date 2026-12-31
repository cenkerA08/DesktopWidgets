import gc
import io
import os
import random
import re
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image, ImageDraw

from desktop_widgets.ui import battle

os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')
os.environ.setdefault('DESKTOPWIDGETS_SCALE', '1')


class BattleTests(unittest.TestCase):
    def play(self, gifs=None, rating=None):
        """The battle without covering the screen: pretend windows."""
        root = tk.Tk(); root.withdraw()
        windows = []

        class Window:
            def __init__(self, root, x, y, w, h, **k):
                self.win = tk.Toplevel(root); self.win.withdraw()
                self.x, self.y, self.size, self.shown, self.gone = x, y, (w, h), 0, False
                windows.append(self)
            def show_bytes(self, data, w, h, opacity=255):
                assert len(data) == w * h * 4
                self.shown += 1
            def move(self, x, y):
                self.x, self.y = x, y
            def destroy(self):
                self.gone = True
                self.win.destroy()

        def end():
            root.destroy()
            gc.collect()
        self.addCleanup(end)
        patcher = patch('desktop_widgets.ui.layered.LayeredWindow', Window)
        patcher.start()
        self.addCleanup(patcher.stop)
        greeting = SimpleNamespace(left=0, top=0, w=1280, h=720, scale=0.67)
        finished = []
        fight = battle.Battle(SimpleNamespace(root=root), greeting, lambda: finished.append(True), threaded=False,
                              gifs=gifs, rating=rating)
        return fight, finished, windows

    def run_until(self, fight, check, most=200 * 30, choose=None):
        for _ in range(most):
            if check():
                return
            wait = fight._wait
            if choose and wait and wait[0] in ('choice', 'menu') and fight.picked is None:
                choose(fight, wait)
            fight._tick()
        self.fail('never happened')

    def test_the_whole_battle_ends_with_a_win(self):
        fight, finished, windows = self.play()
        seen, menus = [], []

        def choose(fight, wait):
            if wait[0] == 'menu':
                if wait[1] != battle.TOP:
                    menus.append(wait[1])
                    seen.append(fight.hp['me'])
                fight.pick(len(menus) % 4 if wait[1] == battle.MOVES else 0)
            else:
                fight.pick(2)

        self.run_until(fight, lambda: fight.done, choose=choose)
        self.assertTrue(fight.won)
        self.assertEqual(finished, [True])
        self.assertTrue(all(window.gone for window in windows))
        self.assertEqual(menus[:4], [battle.MOVES] * 4)
        self.assertEqual(menus[4], ('OIIA OIIA', '-', '-', '-'))     # only when nearly lost
        self.assertEqual(seen[-1], 1)                                  # 1 HP left
        self.assertEqual(fight.hp['him'], 0)
        played = fight.sounds.played
        for sound in ('dread', 'type', 'start', 'blip', 'select', 'hit', 'hurt', 'powerup', 'boom'):
            self.assertIn(sound, played)
        self.assertIn(('song', battle.RISER, 1.0), played)             # the song, from its build-up
        self.assertIn(('music', True), played)
        self.assertEqual(played[-2:], [('music', False), ('song', None, 1.0)])

    def test_the_last_move_waits_for_its_drop(self):
        fight, _finished, _windows = self.play()

        def choose(fight, wait):
            fight.pick(fight.cursor if wait[0] == 'menu' else 0)
        self.run_until(fight, lambda: fight.cat_at is not None, choose=choose)
        start = fight.t
        self.run_until(fight, lambda: fight.hit_at is not None)
        self.assertAlmostEqual(fight.hit_at - start, battle.DROP - battle.RISER, delta=0.1)

    def test_few_flashes(self):
        """No flashing that could harm: only the hit and the blast light it up."""
        fight, _finished, _windows = self.play()
        flashes = set()

        def choose(fight, wait):
            fight.pick(fight.cursor if wait[0] == 'menu' else 0)
        self.run_until(fight, lambda: (flashes.add(fight.flash[0]) and False) or fight.done, choose=choose)
        self.assertEqual(len(flashes - {-9.0}), 2)

    def test_moves_are_picked_with_the_keys_and_the_mouse(self):
        fight, _finished, _windows = self.play()
        self.run_until(fight, lambda: fight.menu is not None, choose=lambda f, w: f.pick(0) if w[0] == 'choice' else None)
        fight.arrow('right')
        fight.arrow('down')
        self.assertEqual(fight.cursor, 3)
        k = fight.k
        fight._point((4 + 20) * k, (4 + 116) * k, False)    # over the first move
        self.assertEqual(fight.cursor, 0)
        fight._point((4 + 100) * k, (4 + 116) * k, True)    # a click on the second
        self.assertEqual(fight.picked, 1)

    def test_each_of_his_attacks_looks_different(self):
        fight, _finished, _windows = self.play()
        looks = {}
        for _name, _hp, thing, _what in battle.ATTACKS:
            hit, long = battle.STRIKES[thing]
            pictures = []
            for when in (battle.CAST + hit * 0.6, battle.CAST + hit + 0.4):
                scene = Image.new('RGBA', (battle.W, battle.H))
                keep = fight._draw_attack(scene, ImageDraw.Draw(scene), thing, when, random.Random(1))
                self.assertTrue(keep)
                self.assertIsNotNone(scene.getbbox())           # something is drawn
                pictures.append(scene.tobytes())
            scene = Image.new('RGBA', (battle.W, battle.H))
            self.assertFalse(fight._draw_attack(scene, ImageDraw.Draw(scene), thing, battle.CAST + long + 0.01,
                                                random.Random(1)))                      # and it ends
            looks[thing] = pictures[0]
        self.assertEqual(len(set(looks.values())), len(battle.ATTACKS))

    def test_every_move_only_once(self):
        fight, _finished, _windows = self.play()
        picked = []

        def choose(fight, wait):
            if wait[0] == 'menu' and wait[1] == battle.MOVES:
                fight.pick(0)                       # the first one, again and again: only once
                if fight.picked is None:
                    self.assertEqual(fight.cursor, min(n for n in range(len(wait[1])) if wait[1][n] not in fight.used))
                    fight.arrow('left'); fight.arrow('up')
                    self.assertNotIn(wait[1][fight.cursor], fight.used)      # the arrow keeps off used ones
                    fight.pick(fight.cursor)
                picked.append(wait[1][fight.picked])
            else:
                fight.pick(0)
        self.run_until(fight, lambda: fight.cat_at is not None, choose=choose)
        self.assertEqual(len(set(picked[:battle.TURNS])), battle.TURNS)          # four different ones
        self.assertLessEqual(set(picked), set(battle.MOVES))

    def test_the_arrows_go_round_the_four_moves(self):
        fight, _finished, _windows = self.play()
        self.run_until(fight, lambda: fight.menu == battle.MOVES,
                       choose=lambda f, w: f.pick(0) if w[0] == 'choice' or w[1] == battle.TOP else None)
        for way, cursor in (('down', 2), ('right', 3), ('up', 1), ('left', 0)):
            fight.arrow(way)
            self.assertEqual(fight.cursor, cursor)
        k = fight.k
        fight._point((4 + 100) * k, (4 + 134) * k, True)    # a click on the last one
        self.assertEqual(fight.menu[fight.picked], 'HAYMAKER')

    def test_first_what_will_you_do_and_you_cant_run(self):
        fight, _finished, _windows = self.play()
        tries = ['RUN', 'RUN', 'RUN', 'WIDGETS', 'BAG', 'BAG', 'BAG', 'BAG', 'FIGHT']
        bag = ['COFFEE', 'MORE RAM', 'BACK', 'USB STICK']
        said = []

        def choose(fight, wait):
            if wait[0] == 'choice':
                fight.pick(0)
            elif wait[1] == battle.TOP:
                fight.pick(battle.TOP.index(tries.pop(0)))
            elif wait[1] == battle.BAG:
                fight.pick(battle.BAG.index(bag.pop(0)))

        def moved():
            if fight.lines and (not said or said[-1] != fight.lines):
                said.append(fight.lines)
            return fight.menu == battle.MOVES
        self.run_until(fight, moved, choose=choose)
        text = ' '.join(' '.join(lines) for lines in said)
        self.assertFalse(tries)
        self.assertEqual(fight.runs, 3)
        self.assertIn("YOU CAN'T RUN", text)                            # he hacked it
        self.assertIn('NO RUNNING FROM HACKERMAN', text)
        self.assertIn('TOO SCARED', text)
        self.assertIn('MORE RAM', text)
        self.assertEqual(fight.turn, 0)                                 # none of it cost a turn
        self.assertEqual(fight.hp['me'], 100)
        self.assertEqual(fight.used, {'COFFEE', 'MORE RAM', 'USB STICK'})
        self.assertIn('slurp', fight.sounds.played)
        self.assertLessEqual(set(n for n in fight.sounds.played if isinstance(n, str)), set(battle._Player.VOICES))
        self.assertNotIn('VPN', battle.MOVES)
        self.assertNotIn('ANTIVIRUS', battle.MOVES)

    def test_your_pc_shows_each_photo_once(self):
        fight, _finished, _windows = self.play()
        felt, scenes = [], []

        def choose(fight, wait):
            fight.pick(fight.cursor if wait[0] == 'menu' else 0)

        def over():
            felt.append(fight.mood_now(fight.t))
            scenes.append(fight.scene)
            return fight.done
        self.run_until(fight, over, choose=choose)
        order = [m for i, m in enumerate(felt) if i == 0 or felt[i - 1] != m]
        photos = [m for m in order if m in battle.MOODS]
        self.assertEqual(set(photos), set(battle.MOODS))               # every photo, at some point...
        for photo in battle.MOODS:                                     # ...once (the smile for the win too)
            self.assertEqual(photos.count(photo), 2 if photo == 'happy' else 1, photo)
        self.assertEqual(photos, ['ready', 'happy', 'confused', 'scared', 'stressed', 'sad', 'crying',
                                  'locked_in', 'happy'])
        self.assertIn('fine', order)                                   # its own face between them
        self.assertIn('worried', order)
        steps = [sc for i, sc in enumerate(scenes) if i == 0 or scenes[i - 1] != sc]
        self.assertEqual(steps[-2:], ['results', 'off'])               # a proper end: the results, then off

    def test_text_goes_on_with_a_press(self):
        fight, _finished, _windows = self.play()
        self.run_until(fight, lambda: fight._wait and fight._wait[0] == 'line',
                       choose=lambda f, w: f.pick(f.cursor if w[0] == 'menu' else 0))
        first = fight.lines
        fight.press()                                       # all of it at once
        fight._tick()
        self.assertEqual(fight._typed, fight._letters())
        fight.press()                                       # and on
        fight._tick()
        self.assertNotEqual(fight.lines, first)

    def test_escape_ends_it_at_once(self):
        fight, finished, windows = self.play()
        for _ in range(60):
            fight._tick()
        self.assertTrue(any(window.win.bind('<Escape>') for window in windows))
        fight.close()
        fight.close()
        self.assertTrue(fight.done)
        self.assertEqual(finished, [True])
        self.assertTrue(all(window.gone for window in windows))

    def test_nobody_there_it_ends(self):
        fight, finished, _windows = self.play()
        self.run_until(fight, lambda: fight.done, most=round((battle.IDLE + 30) * 30))
        self.assertFalse(fight.won)
        self.assertEqual(finished, [True])

    def test_after_feedback_he_is_cross_about_the_score(self):
        for rating in (1, 5):
            fight, finished, _windows = self.play(rating=rating)
            said = []
            self.run_until(fight, lambda: fight.scene is not None,
                           choose=lambda f, w: f.pick(1))
            said = fight._said
            self.assertIn(battle.SCORES[rating][0], said)
            self.assertIn(battle.SCORES[rating][1], said)
            self.assertNotIn('NOBODY SAYS NO TO HACKERMAN.', said)
            fight.close()

    def test_long_lines_go_in_pages_that_fit(self):
        pages = battle._pages("HACKERMAN: GIVE UP! YOUR WIDGETS ARE MINE! AND YOUR DESKTOP TOO, AND THE REST.")
        self.assertGreater(len(pages), 1)
        for page in pages:
            self.assertLessEqual(len(page), 2)
            self.assertTrue(all(len(line) <= 34 for line in page))

    def test_every_line_can_be_drawn(self):
        import inspect
        said = [text for _, text in battle.HITS.values()] + list(battle.TAUNTS.values()) + list(battle.MOVES)
        said += [what for *_, what in battle.ATTACKS] + [line for pair in battle.SCORES.values() for line in pair] + [kind for pair in battle.KINDS.values() for kind in pair]
        said += re.findall(r'\("line", f?"([^"]*)"\)', inspect.getsource(battle.Battle))
        said += list(battle.TOP) + list(battle.BAG) + list(battle.WIDGETS_SAY) + [line for lines in battle.RUNS for line in lines]
        said += [line for _, lines in battle.ITEMS.values() for line in lines] + ['WHAT WILL', 'YOUR PC', 'DO?', 'ACCESS DENIED']
        self.assertGreater(len(said), 30)
        for text in said:
            self.assertTrue(set(text.replace('{move}', '').replace('{name}', '').replace('{item}', '')) <= set(battle.GLYPHS) | {' '}, text)


def _gif(dark_then_light=False, frames=40, size=(120, 120)) -> bytes:
    """A made-up GIF: grey frames; with dark_then_light, dark ones and then light ones."""
    pictures = []
    for i in range(frames):
        shade = (30 if i < frames * 0.7 else 230) if dark_then_light else 90 + i
        pictures.append(Image.new('RGB', size, (shade, shade, shade)))
    out = io.BytesIO()
    pictures[0].save(out, 'GIF', save_all=True, append_images=pictures[1:], duration=100, loop=0)
    return out.getvalue()


def _clips():
    gifs = battle._Gifs(fetch=False)
    gifs.clips = {'kung_fu': battle._clip(_gif(frames=60), 'kung_fu'),
                  'spin': battle._clip(_gif(True), 'spin'),
                  'boom': battle._clip(_gif(True, 10, (200, 200)), 'boom'),
                  'chair': battle._clip(_gif(frames=40), 'chair'),
                  'dog': battle._clip(_gif(frames=40), 'dog'),
                  'yamcha': battle._clip(_gif(frames=30, size=(220, 165)), 'yamcha')}
    return gifs


class GifTests(unittest.TestCase):
    """With the GIFs from Tenor (made up here: the tests never go online)."""
    play, run_until = BattleTests.play, BattleTests.run_until

    def test_clips_are_ready_to_draw(self):
        gifs = _clips()
        kung_fu, spin, boom = (gifs.get(name) for name in ('kung_fu', 'spin', 'boom'))
        self.assertEqual(kung_fu.frames[0].size, (96, 96))
        self.assertAlmostEqual(kung_fu.long, 3.6, delta=0.15)          # only its punching
        self.assertAlmostEqual(spin.burst, 2.8, delta=0.01)            # where it goes light
        self.assertTrue(spin.big)
        self.assertEqual(boom.frames[0].size, (battle.W, 112))
        self.assertIs(spin.at(99), spin.frames[-1])
        with self.assertRaises(ValueError):
            battle._clip(_gif(frames=10), 'spin')                      # no explosion in it
        with self.assertRaises(Exception):
            battle._clip(b'not a gif', 'boom')

    def test_the_battle_plays_them(self):
        fight, finished, _windows = self.play(_clips())
        used = []

        def choose(fight, wait):
            if wait[0] == 'menu':
                want = [n for n, move in enumerate(wait[1]) if move in battle.CLIP_MOVES and move not in fight.used]
                fight.pick(want[0] if want else fight.cursor)
            else:
                fight.pick(0)

        def over():
            used.extend(item[0] for item in fight.fx if item[0] in battle.CLIP_MOVES and item[2] is not None)
            return fight.done
        self.run_until(fight, over, choose=choose)
        self.assertTrue(fight.won)
        self.assertEqual(finished, [True])
        self.assertIsNotNone(fight.spin)
        self.assertIsNotNone(fight.boom_clip)
        self.assertIsNotNone(fight.ko)                                  # and how he ends up, from Tenor too
        self.assertEqual(fight.ko.frames[0].size, battle.KO_SIZE)       # only in his round hole
        self.assertEqual(fight.ko.frames[0].getpixel((0, 0))[3], 0)
        self.assertGreater(fight.sounds.played.count('hit'), 25)        # all the punches, and the rest
        self.assertEqual(set(used), set(battle.CLIP_MOVES))             # all three GIF moves, as GIFs

    def test_they_are_fetched_and_without_them_it_draws_its_own(self):
        data = {url: _gif(name != 'kung_fu', 60) for name, url in battle.GIFS.items()}

        class Answer(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        def online(request, timeout):
            return Answer(data[request.full_url])

        with patch('threading.Thread', lambda target, **k: SimpleNamespace(start=target)):
            with patch('urllib.request.urlopen', online):
                gifs = battle._Gifs()
            with patch('urllib.request.urlopen', side_effect=OSError('offline')):
                offline = battle._Gifs()
        self.assertEqual(set(gifs.clips), set(battle.GIFS))
        self.assertEqual(offline.clips, {})
        fight, _finished, _windows = self.play(offline)
        self.run_until(fight, lambda: fight.done, choose=lambda f, w: f.pick(f.cursor if w[0] == 'menu' else 0))
        self.assertTrue(fight.won)
        self.assertIsNone(fight.spin)
        self.assertIsNone(fight.ko)                                     # our own crater instead
        self.assertEqual(fight.crater.size, (battle.W, battle.H))
        self.assertIsNotNone(fight.crater.getbbox())


if __name__ == '__main__':
    unittest.main()
