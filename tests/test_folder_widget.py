import os
import tempfile
import time
import unittest

os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')
os.environ.setdefault('DESKTOPWIDGETS_SCALE', '1')            # sizes in the tests are for 1080p
from desktop_widgets.widgets.docs_widget import scan_folder


class FolderScanTests(unittest.TestCase):
    def test_lists_visible_items_newest_first_or_by_name(self):
        with tempfile.TemporaryDirectory() as folder:
            for i, name in enumerate(('b old.txt', 'a new.pdf', 'desktop.ini', '~$lock.docx', '.hidden')):
                path = os.path.join(folder, name)
                open(path, 'w').close()
                os.utime(path, (time.time() - 100 + i * 10,) * 2)
            os.utime(os.path.join(folder, 'a new.pdf'), (time.time(),) * 2)
            os.mkdir(os.path.join(folder, 'Zeta folder'))
            os.utime(os.path.join(folder, 'Zeta folder'), (time.time() - 500,) * 2)
            newest = scan_folder(folder)
            self.assertEqual([i['name'] for i in newest], ['a new', 'b old', 'Zeta folder'])
            by_name = scan_folder(folder, 'name')
            self.assertEqual([i['name'] for i in by_name], ['Zeta folder', 'a new', 'b old'])
            self.assertTrue(by_name[0]['is_dir'])

    def test_missing_folder_is_reported(self):
        self.assertIsNone(scan_folder(os.path.join(tempfile.gettempdir(), 'no-such-folder-dw')))


if __name__ == '__main__':
    unittest.main()
