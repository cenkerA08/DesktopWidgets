import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
import build
import os
os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')   # layout tests: no animations
os.environ.setdefault('DESKTOPWIDGETS_SCALE', '1')            # sizes in the tests are for 1080p


class ReleaseDraftTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.notes = self.root/'notes'
        self.notes.mkdir()
        self.draft = self.notes/'next.md'
        self.patcher = patch.multiple(build, NOTES_DIR=self.notes, DRAFT_NOTES=self.draft,
                                      BUILD_DIR=self.root/'build', VERSION='1.0.46')
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.temp.cleanup()

    def test_prepare_labels_next_version_and_preserves_edits(self):
        build.prepare_release()
        self.assertEqual(build.read_release_draft()[0], '1.0.47')
        self.draft.write_text('# DesktopWidget 1.0.47\n\nMy release notes.\n')
        build.prepare_release()
        self.assertEqual(build.read_release_draft()[1], 'My release notes.')

    def test_wrong_version_stops_before_build_or_version_change(self):
        self.draft.write_text('# DesktopWidget 2.0.0\n\nA major update.\n')
        with patch.object(build, 'build') as compile_app, patch.object(build, 'write_version') as write:
            with self.assertRaisesRegex(ValueError, 'Notes target 2.0.0'):
                build.release()
            compile_app.assert_not_called()
            write.assert_not_called()

    def test_ship_commits_tags_and_pushes(self):
        self.draft.write_text('# DesktopWidget 1.0.47\n\n- Fireworks\n')
        calls = []
        def git(*args):
            calls.append(args)
            return ''                      # clean tree, tag not on GitHub yet
        with patch.object(build, '_git', side_effect=git), \
             patch.object(build, 'write_version') as write, patch.object(build, 'build') as compile_app:
            build.ship()
        write.assert_called_once_with('1.0.47')
        compile_app.assert_not_called()    # GitHub Actions builds, not this PC
        self.assertTrue((self.notes / '1.0.47.md').exists())
        self.assertIn(('tag', '-a', 'v1.0.47', '-m', 'DesktopWidget 1.0.47'), calls)
        self.assertEqual(calls[-1], ('push', 'origin', 'v1.0.47'))

    def test_ship_refuses_uncommitted_changes(self):
        self.draft.write_text('# DesktopWidget 1.0.47\n\n- Fireworks\n')
        status = ' M desktop_widgets/manager.py\n?? release_notes/next.md'
        with patch.object(build, '_git', side_effect=lambda *a: status if a[0] == 'status' else ''), \
             patch.object(build, 'write_version') as write:
            with self.assertRaisesRegex(RuntimeError, 'manager.py'):
                build.ship()
        write.assert_not_called()

    def test_ci_release_refuses_mismatched_tag(self):
        with patch.dict('os.environ', {'GITHUB_REF_NAME': 'v9.9.9'}), \
             patch.object(build, 'build') as compile_app:
            with self.assertRaisesRegex(ValueError, 'does not match'):
                build.ci_release()
        compile_app.assert_not_called()

    def test_bundled_notes_match_draft_body(self):
        self.draft.write_text('# DesktopWidget 1.0.47\n\n## Fixed\n- Multiple monitors\n')
        with patch.object(build.subprocess, 'run', side_effect=OSError):
            output = build.write_release_notes('1.0.47')
        data = json.loads(output.read_text())
        self.assertEqual((data['version'], data['body']), ('1.0.47', '## Fixed\n- Multiple monitors'))
        self.assertIn('history', data)          # earlier versions' notes travel along

    def test_placeholder_cannot_be_released(self):
        build.prepare_release()
        with self.assertRaisesRegex(ValueError, 'placeholder'):
            build.release()

    def test_release_is_published_only_after_asset_uploads(self):
        self.draft.write_text('# DesktopWidget 1.0.47\n\nMy notes.\n')
        with patch.object(build.subprocess, 'run', side_effect=OSError):
            build.write_release_notes('1.0.47')
        archive = self.root/'DesktopWidget_v1.0.47.zip'
        archive.write_bytes(b'zip')
        (self.root/'DesktopWidget.sha256').write_text('digest')
        api = Mock()
        created = Mock(status_code=201)
        created.json.return_value = {'upload_url': 'https://example.test/assets{?name}',
                                     'url': 'https://example.test/release', 'assets': []}
        uploaded = Mock(status_code=201)
        api.post.side_effect = [created, uploaded, uploaded]
        with patch.dict('sys.modules', {'requests': api}), patch.dict('os.environ', {'GITHUB_TOKEN': 'test'}):
            build.github_release('1.0.47', archive)
        self.assertTrue(api.post.call_args_list[0].kwargs['json']['draft'])
        self.assertEqual(api.post.call_args_list[0].kwargs['json']['body'], 'My notes.')
        self.assertEqual(api.patch.call_args.kwargs['json'], {'draft': False, 'body': 'My notes.'})

    def test_failed_upload_never_publishes(self):
        self.draft.write_text('# DesktopWidget 1.0.47\n\nMy notes.\n')
        with patch.object(build.subprocess, 'run', side_effect=OSError):
            build.write_release_notes('1.0.47')
        archive = self.root/'release.zip'
        archive.write_bytes(b'zip')
        api = Mock()
        created = Mock(status_code=201)
        created.json.return_value = {'upload_url': 'https://example.test/assets{?name}',
                                     'url': 'https://example.test/release', 'assets': []}
        api.post.side_effect = [created, Mock(status_code=500)]
        with patch.dict('sys.modules', {'requests': api}), patch.dict('os.environ', {'GITHUB_TOKEN': 'test'}):
            with self.assertRaisesRegex(RuntimeError, 'remains a draft'):
                build.github_release('1.0.47', archive)
        api.patch.assert_not_called()
