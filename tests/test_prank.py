import gc
import os
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from desktop_widgets.ui import prank

os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')
os.environ.setdefault('DESKTOPWIDGETS_SCALE', '1')


class HackerJokeTests(unittest.TestCase):
    def play(self, widgets=2):
        """The joke without covering the screen: pretend windows, pretend widgets."""
        root = tk.Tk(); root.withdraw()
        windows = []

        class Window:
            def __init__(self, root, x, y, w, h, **k):
                self.win = tk.Toplevel(root); self.win.withdraw()
                self.x, self.y, self.size, self.shown, self.gone = x, y, (w, h), [], False
                self.through = k.get('click_through', False)
                windows.append(self)
            def show_bytes(self, data, w, h, opacity=255):
                assert len(data) == w * h * 4
                self.shown.append(((w, h), opacity))
            def move(self, x, y):
                self.x, self.y = x, y
            def destroy(self):
                self.gone = True
                self.win.destroy()

        cards = []
        for i in range(widgets):
            win = tk.Toplevel(root)
            win.overrideredirect(True)
            win.geometry(f"200x140+{700 + i * 230}+{100 + i * 160}")
            cards.append(SimpleNamespace(win=win))
        root.update()

        def end():
            root.destroy()
            gc.collect()
        self.addCleanup(end)
        patcher = patch('desktop_widgets.ui.layered.LayeredWindow', Window)
        patcher.start()
        self.addCleanup(patcher.stop)
        grab = patch('PIL.ImageGrab.grab', side_effect=lambda bbox, **k: Image.new('RGB', (bbox[2] - bbox[0], bbox[3] - bbox[1]), 'red'))
        grab.start()
        self.addCleanup(grab.stop)

        greeting = SimpleNamespace(left=0, top=0, w=1280, h=720, scale=0.67, gone=False, started=False, closed=False)
        greeting.go = lambda: setattr(greeting, 'started', True)
        greeting.close = lambda: setattr(greeting, 'closed', True)
        mgr = SimpleNamespace(root=root, all_widgets=lambda: cards)
        joke = prank.Prank(mgr, greeting, threaded=False)
        return joke, greeting, cards, windows

    def alpha(self, card):
        return float(card.win.attributes('-alpha'))

    def test_he_steals_the_widgets_fills_the_screen_and_gives_everything_back(self):
        joke, greeting, cards, windows = self.play()
        self.assertEqual(len(joke.targets), 2)
        stolen = covered = False
        for _ in range(60 * 30):
            if joke.done:
                break
            joke._tick()
            stolen = stolen or all(self.alpha(card) == 0 for card in cards)
            if joke._popups:
                covered = len(joke._popups)
        self.assertTrue(joke.done)
        self.assertTrue(stolen)                                     # gone for a while...
        self.assertEqual([self.alpha(card) for card in cards], [1.0, 1.0])      # ...and back
        self.assertGreater(covered, 20)                             # pop-ups until the screen was full
        self.assertTrue(greeting.started)
        self.assertFalse(greeting.closed)
        self.assertTrue(all(window.gone for window in windows))
        played = set(joke.sounds.played)
        self.assertLessEqual({'dread', 'type', 'slurp', 'thud', 'pop', 'off', 'tada'}, played)
        self.assertLess(joke.t, 45)

    def test_escape_ends_it_at_once_and_the_widgets_come_back(self):
        joke, greeting, cards, windows = self.play()
        while not joke._hidden:
            joke._tick()
        self.assertEqual(self.alpha(cards[0]), 0)
        self.assertTrue(all(window.win.bind('<Escape>') for window in windows if not window.gone))
        joke.close()                                                # what Esc does
        self.assertTrue(joke.done)
        self.assertTrue(greeting.closed)
        self.assertFalse(greeting.started)
        self.assertEqual([self.alpha(card) for card in cards], [1.0, 1.0])
        self.assertTrue(all(window.gone for window in windows))

    def test_without_widgets_he_only_leaves_the_virus(self):
        joke, greeting, _cards, _windows = self.play(widgets=0)
        said = []
        while not joke.done:
            joke._tick()
            if joke._talk and joke._talk[0].text not in said:
                said.append(joke._talk[0].text)
        self.assertIn("NO WIDGETS ON YOUR DESKTOP? HOW SAD.", said)
        self.assertEqual(said[-2:], ["JUST KIDDING!", "YOUR WIDGETS ARE SAFE. HAPPY NEW YEAR!"])
        self.assertTrue(greeting.started)

    def test_a_slow_pc_still_sees_the_cat_say_it_was_a_joke(self):
        joke, greeting, _cards, _windows = self.play()
        said, late = [], False
        while not joke.done:
            if joke._popups and not late:
                joke.t += 30                                        # a long hiccup in the pop-ups
                late = True
            joke._tick()
            if joke._talk and joke._talk[0].text not in said:
                said.append(joke._talk[0].text)
        self.assertTrue(late)
        self.assertEqual(said[-2:], ["JUST KIDDING!", "YOUR WIDGETS ARE SAFE. HAPPY NEW YEAR!"])
        self.assertTrue(greeting.started)

    def test_he_bobs_in_steps_while_he_talks(self):
        joke, _greeting, _cards, windows = self.play()
        hacker = windows[1]                                         # after the dark
        tops = []
        while joke.t < 3.0:
            joke._tick()
            if joke._talk and joke.t > 1.5:
                tops.append(hacker.y)
        self.assertEqual(len(set(tops)), 2)                        # only two places: up and down
        self.assertEqual(max(tops) - min(tops), round(7 * joke.s))
        joke.close()

    def test_the_numbers_go_up_and_up(self):
        joke, *_ = self.play(widgets=0)
        flood = joke._flood()
        for _ in range(12):
            next(flood)
        numbers = [int(''.join(c for c in str(p) if c.isdigit()) or 0) for p in prank.COUNTS]
        self.assertEqual(numbers, sorted(numbers))
        self.assertEqual(len(joke._popups), 12)
        joke.close()

    def test_all_sorts_of_pop_ups_after_the_first_viruses(self):
        joke, *_ = self.play(widgets=0)
        kinds = joke._kinds()
        self.assertEqual(kinds[:3], ['virus'] * 3)
        self.assertEqual(set(kinds), set(prank.POPUPS))
        for kind, spec in prank.POPUPS.items():             # every one can be drawn, also with a huge number
            for line in spec['lines']:
                for number in (1, 10 ** 15):
                    picture, bar = prank._popup(1.0, number, line, kind)
                    self.assertLess(bar[0], bar[2])
        joke.close()


class ThanksTests(unittest.TestCase):
    def play(self, data=None):
        root = tk.Tk(); root.withdraw()
        windows = []

        class Window:
            def __init__(self, root, x, y, w, h, **k):
                self.win = tk.Toplevel(root); self.win.withdraw()
                self.x, self.y, self.gone = x, y, False
                windows.append(self)
            def show_bytes(self, data, w, h, opacity=255):
                assert len(data) == w * h * 4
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
        mgr = SimpleNamespace(root=root, data={} if data is None else data)
        thanks = prank.Thanks(mgr, greeting, on_done=lambda: finished.append(True), threaded=False)
        return thanks, finished, windows

    def until(self, thanks, check, most=40 * 30):
        for _ in range(most):
            if check():
                return
            thanks._tick()
        self.fail('never happened')

    def test_it_thanks_you_and_no_lets_the_cat_go(self):
        with patch('desktop_widgets.config.save') as save:
            thanks, finished, windows = self.play()
            self.assertIn('THANKS FOR USING DESKTOPWIDGETS', thanks.bubble.text)
            self.assertIn('FEEDBACK', thanks.bubble.text)
            self.until(thanks, lambda: thanks.buttons)
            self.assertEqual(thanks._typed, len(thanks.bubble.text))      # all typed first
            self.assertEqual([item[2] for item in thanks.buttons], ['yes', 'no'])
            thanks.choose('no')
            self.until(thanks, lambda: thanks.done)
        self.assertTrue(thanks.mgr.data['telemetry']['feedback_last_asked'])
        save.assert_called()
        self.assertEqual(finished, [True])
        self.assertTrue(all(window.gone for window in windows))
        self.assertIn('type', thanks.sounds.played)

    def test_yes_opens_the_feedback_screen(self):
        with patch('desktop_widgets.ui.feedback_screen.FeedbackScreen') as screen:
            thanks, finished, _windows = self.play()
            self.until(thanks, lambda: thanks.buttons)
            thanks.buttons[0][0].win.event_generate('<Button-1>')
            thanks.choose('yes')                    # what the click does
            self.until(thanks, lambda: thanks.done)
        screen.assert_called_once()
        self.assertEqual(finished, [])              # not while the feedback screen is open
        screen.call_args.kwargs['on_close'](None)   # closed without sending
        self.assertEqual(finished, [True])

    def test_feedback_sent_brings_the_hacker_back_about_the_score(self):
        with patch('desktop_widgets.ui.feedback_screen.FeedbackScreen') as screen, \
                patch('desktop_widgets.ui.motion.enabled', return_value=True), \
                patch('desktop_widgets.ui.battle.Battle') as battle:
            thanks, finished, _windows = self.play()
            self.until(thanks, lambda: thanks.buttons)
            thanks.choose('yes')
            self.until(thanks, lambda: thanks.done)
            battle.assert_not_called()
            screen.call_args.kwargs['on_close'](2)
        battle.assert_called_once()
        self.assertEqual(battle.call_args.kwargs['rating'], 2)
        self.assertIs(battle.call_args.args[2], thanks.on_done)
        self.assertEqual(finished, [])

    def test_without_an_answer_the_cat_goes_by_itself(self):
        thanks, finished, _windows = self.play()
        self.until(thanks, lambda: thanks.done, most=round((thanks.WAIT + 8) * 30))
        self.assertEqual(thanks.answer, 'none')
        self.assertNotIn('telemetry', thanks.mgr.data)          # not asked, so ask again another time
        self.assertEqual(finished, [True])

    def test_no_brings_the_hacker_back_for_a_battle(self):
        with patch('desktop_widgets.config.save'), patch('desktop_widgets.ui.motion.enabled', return_value=True), \
                patch('desktop_widgets.ui.battle.Battle') as battle:
            thanks, finished, _windows = self.play()
            self.until(thanks, lambda: thanks.buttons)
            thanks.choose('no')
            self.until(thanks, lambda: thanks.done)
        battle.assert_called_once()
        self.assertEqual(finished, [])              # the battle says when it is all over
        self.assertIs(battle.call_args.args[2], thanks.on_done)

    def test_escape_only_closes_it(self):
        with patch('desktop_widgets.config.save'), patch('desktop_widgets.ui.motion.enabled', return_value=True), \
                patch('desktop_widgets.ui.battle.Battle') as battle:
            thanks, finished, _windows = self.play()
            self.until(thanks, lambda: thanks.buttons)
            thanks.choose('esc')
            self.until(thanks, lambda: thanks.done)
        battle.assert_not_called()
        self.assertEqual(finished, [True])
        self.assertTrue(thanks.mgr.data['telemetry']['feedback_last_asked'])

    def test_the_answer_goes_to_the_dashboard_after_a_real_show(self):
        with patch('desktop_widgets.config.save'), patch('desktop_widgets.ui.motion.enabled', return_value=True), \
                patch('desktop_widgets.ui.battle.Battle'):
            thanks, _finished, _windows = self.play()
            thanks.mgr.data['celebrations'] = {'new_year': 2027}
            thanks.greeting.year = 2027
            self.until(thanks, lambda: thanks.buttons)
            thanks.choose('no')
        self.assertEqual(thanks.mgr.data['telemetry']['events'], {'new_year': 2027, 'thanks': 'no'})


if __name__ == '__main__':
    unittest.main()
