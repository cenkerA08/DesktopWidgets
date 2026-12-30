"""Your widgets are never lost: no saving scraps of a config, a backup a day,
and the backup when data.json can't be read."""
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from desktop_widgets import config


class ConfigSafetyTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.file = os.path.join(self.dir.name, 'data.json')
        patcher = patch.object(config, 'DATA_FILE', self.file)
        patcher.start()
        self.addCleanup(patcher.stop)

    def mine(self):
        data = config._default()
        data['groups'] = [{'id': 1, 'name': 'Games', 'apps': [{'name': 'a', 'path': 'C:/a.exe'}]}]
        return data

    def stored(self):
        with open(self.file, encoding='utf-8') as f:
            return json.load(f)

    def test_a_scrap_of_a_config_is_never_saved(self):
        config.save(self.mine())
        config.save({'telemetry': {'feedback_last_asked': '2026-12-30'}})      # what wiped the widgets
        self.assertEqual(self.stored()['groups'][0]['name'], 'Games')

    def test_a_backup_a_day_that_a_bad_save_cannot_touch(self):
        config.save(self.mine())                    # no backup yet: there was nothing before
        empty = config._default()
        with patch('time.strftime', return_value='2026-12-30'):
            config.save(empty)                      # the first save of the day backs up what was there
            config.save(empty)
        backup = os.path.join(self.dir.name, 'backups', 'data-2026-12-30.json')
        with open(backup, encoding='utf-8') as f:
            self.assertEqual(json.load(f)['groups'][0]['name'], 'Games')

    def test_only_the_last_days_are_kept(self):
        config.save(self.mine())
        for day in range(1, 12):
            with patch('time.strftime', return_value=f'2026-12-{day:02d}'):
                config.save(self.mine())
        days = sorted(os.listdir(os.path.join(self.dir.name, 'backups')))
        self.assertEqual(len(days), config.BACKUPS_KEPT)
        self.assertEqual(days[-1], 'data-2026-12-11.json')

    def test_when_data_cannot_be_read_the_backup_is_used(self):
        config.save(self.mine())
        with patch('time.strftime', return_value='2026-12-29'):
            config.save(self.mine())
        for broken in ('{"telemetry": {}}', 'not json at all'):
            with open(self.file, 'w', encoding='utf-8') as f:
                f.write(broken)
            loaded = config.load()
            self.assertEqual(loaded['groups'][0]['name'], 'Games')
        self.assertTrue(any(name.startswith('data.json.unreadable-') for name in os.listdir(self.dir.name)))

    def test_with_no_backup_it_starts_empty(self):
        with open(self.file, 'w', encoding='utf-8') as f:
            f.write('{"telemetry": {}}')
        self.assertEqual(config.load()['groups'], [])

    def test_a_good_file_loads_as_ever(self):
        config.save(self.mine())
        self.assertEqual(config.load()['groups'][0]['name'], 'Games')


if __name__ == '__main__':
    unittest.main()
