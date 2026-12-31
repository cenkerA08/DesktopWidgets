import json
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from desktop_widgets.services import telemetry
import os
os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')   # layout tests: no animations
os.environ.setdefault('DESKTOPWIDGETS_SCALE', '1')            # sizes in the tests are for 1080p


class WidgetSummaryTests(unittest.TestCase):
    def test_counts_only_never_names(self):
        data = {'groups': [{'name': 'Work - Acme Corp', 'apps': [{'name': 'Mail', 'path': 'C:/a.exe'}] * 3},
                           {'name': 'Games', 'apps': []}],
                'docs_widgets': [{'name': 'Tax papers', 'files': []}],
                'notes': {'enabled': True, 'text': 'my private note'},
                'media': {'enabled': False}, 'statsplus': {'enabled': True},
                'stacks': [], 'mode': 'dark'}
        summary = telemetry.widget_summary(data)
        self.assertEqual(summary, {'folders': 2, 'apps': 3, 'stacks': 0, 'file_widgets': 1,
                                   'notes': True, 'stats': True, 'media': False, 'steam': False, 'today': False,
                                   'theme': 'Dark'})
        sent = repr(summary)
        for private in ('Acme', 'Games', 'Tax', 'private', 'Mail'):
            self.assertNotIn(private, sent)

    def test_colour_mode_is_one_of_three(self):
        for mode, name in (('auto', 'Match Windows'), ('light', 'Light'), ('dark', 'Dark'), ('clear', 'Clear')):
            self.assertEqual(telemetry.widget_summary({'mode': mode})['theme'], name)


class FeedbackScheduleTests(unittest.TestCase):
    def setUp(self):
        self.url = patch.object(telemetry, 'TELEMETRY_URL', 'https://example.invalid')
        self.url.start()
        self.today = date(2026, 11, 2)
        self.data = {}
        telemetry.state(self.data)['first_run'] = (self.today - timedelta(days=30)).isoformat()

    def tearDown(self):
        self.url.stop()

    def update_times(self, n):
        for i in range(n + 1):
            telemetry.record_version(self.data, f'1.0.{50 + i}')

    def test_waits_for_updates_and_days(self):
        self.update_times(2)
        self.assertFalse(telemetry.should_ask_feedback(self.data, self.today))
        self.update_times(3)
        self.assertTrue(telemetry.should_ask_feedback(self.data, self.today))
        telemetry.state(self.data)['first_run'] = self.today.isoformat()
        self.assertFalse(telemetry.should_ask_feedback(self.data, self.today))

    def test_same_version_relaunch_is_not_an_update(self):
        for _ in range(5):
            telemetry.record_version(self.data, '1.0.50')
        self.assertEqual(telemetry.state(self.data)['updates_seen'], 0)

    def test_asks_again_only_after_90_days_and_never_after_opt_out(self):
        self.update_times(3)
        telemetry.state(self.data)['feedback_last_asked'] = (self.today - timedelta(days=89)).isoformat()
        self.assertFalse(telemetry.should_ask_feedback(self.data, self.today))
        self.assertTrue(telemetry.should_ask_feedback(self.data, self.today + timedelta(days=1)))
        telemetry.mark_asked(self.data, never=True)
        self.assertFalse(telemetry.should_ask_feedback(self.data, self.today + timedelta(days=400)))

    def test_nothing_is_sent_or_asked_without_a_backend_url(self):
        self.update_times(3)
        with patch.object(telemetry, 'TELEMETRY_URL', ''), patch('urllib.request.urlopen') as post:
            self.assertFalse(telemetry.should_ask_feedback(self.data, self.today))
            telemetry.ping(self.data, '1.0.53')
        post.assert_not_called()

    def test_ping_respects_opt_out(self):
        telemetry.state(self.data)['enabled'] = False
        with patch('threading.Thread') as thread:
            telemetry.ping(self.data, '1.0.53')
        thread.assert_not_called()

    def test_ping_payload_is_anonymous(self):
        with patch('urllib.request.urlopen') as post:
            post.return_value.__enter__.return_value.status = 200
            self.assertTrue(telemetry._post('/ping', {'install_id': 'x', 'version': '1.0.53', 'os': 'Windows 11'}))
        request, = post.call_args.args
        self.assertEqual(request.full_url, 'https://example.invalid/ping')
        self.assertEqual(request.get_method(), 'POST')
        self.assertEqual(request.get_header('Content-type'), 'application/json')
        self.assertEqual(set(json.loads(request.data)), {'install_id', 'version', 'os'})


if __name__ == '__main__':
    unittest.main()


class ShowEventTests(unittest.TestCase):
    """The dashboard learns who saw the New Year show and how they answered."""

    def test_a_real_show_is_noted_with_the_answers(self):
        data = {'celebrations': {'new_year': 2027}}
        telemetry.note_show(data, 2027)
        telemetry.note_show(data, 2027, show='whole')
        telemetry.note_show(data, 2027, thanks='no')
        telemetry.note_show(data, 2027, battle='won', rating=2)
        self.assertEqual(telemetry.state(data)['events'],
                         {'new_year': 2027, 'show': 'whole', 'thanks': 'no', 'battle': 'won', 'rating': 2})

    def test_a_preview_is_not(self):
        for data, year in (({}, 2027), ({'celebrations': {'new_year': 2026}}, 2027), ({'celebrations': {}}, None)):
            telemetry.note_show(data, year, thanks='no')
            self.assertNotIn('events', data.get('telemetry', {}))

    def test_only_known_words_and_a_new_year_starts_over(self):
        data = {'celebrations': {'new_year': 2027}}
        telemetry.note_show(data, 2027, thanks='hello', show='C:/secret', rating=9, other='x')
        self.assertEqual(telemetry.state(data)['events'], {'new_year': 2027})
        telemetry.note_show(data, 2027, thanks='yes')
        data['celebrations']['new_year'] = 2028
        telemetry.note_show(data, 2028)
        self.assertEqual(telemetry.state(data)['events'], {'new_year': 2028})

    def test_the_ping_carries_them(self):
        data = {'celebrations': {'new_year': 2027}}
        telemetry.note_show(data, 2027, thanks='esc')
        sent = []
        with patch.object(telemetry, 'TELEMETRY_URL', 'https://example.invalid'), \
             patch.dict('os.environ', {'DESKTOPWIDGETS_TELEMETRY_URL': 'https://example.invalid'}), \
             patch.object(telemetry, '_exchange', side_effect=lambda path, payload: sent.append(payload) or (204, None)), \
             patch('threading.Thread', side_effect=lambda target, **k: type('T', (), {'start': staticmethod(target)})()):
            telemetry.ping(data, '1.1.24')
        self.assertEqual(sent[0]['events'], {'new_year': 2027, 'thanks': 'esc'})


class ReplayTests(unittest.TestCase):
    """The server's reset switch comes back with the ping."""

    def ping(self, data, answer, status=200):
        with patch.dict('os.environ', {'DESKTOPWIDGETS_TELEMETRY_URL': 'https://example.invalid'}), \
             patch.object(telemetry, 'TELEMETRY_URL', 'https://example.invalid'), \
             patch('urllib.request.urlopen') as post, \
             patch('threading.Thread', side_effect=lambda target, **k: type('T', (), {'start': staticmethod(target)})()):
            response = post.return_value.__enter__.return_value
            response.status = status
            response.read.return_value = answer
            telemetry.ping(data, '1.1.26')

    def test_the_number_is_kept(self):
        data = {}
        self.ping(data, b'{"replay": 3}')
        self.assertEqual(telemetry.state(data)['replay'], 3)
        self.ping(data, b'{"replay": 4}')
        self.assertEqual(telemetry.state(data)['replay'], 4)

    def test_an_old_server_or_nonsense_changes_nothing(self):
        for answer in (b'', b'not json', b'[1]', b'{"replay": "5"}', b'{"replay": -1}', b'{"replay": true}', b'{}'):
            data = {}
            self.ping(data, answer, 204 if not answer else 200)
            self.assertNotIn('replay', telemetry.state(data), answer)
        data = {}
        self.ping(data, b'{"replay": 2}', 500)
        self.assertNotIn('replay', telemetry.state(data))
