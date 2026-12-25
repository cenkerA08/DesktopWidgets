"""The app's icon: every size Windows asks for, and the sharp one in the tray."""
import unittest
from unittest.mock import patch

import win32gui
from PIL import Image

from desktop_widgets.ui import tray


class IconTests(unittest.TestCase):
    def test_every_size_is_drawn_and_not_scaled(self):
        with Image.open(tray.icon_path()) as icon:
            sizes = {w for w, _h in icon.info["sizes"]}
        self.assertLessEqual({16, 20, 24, 28, 32, 40, 48, 64, 256}, sizes)

    def test_the_tray_gets_the_size_the_taskbar_shows(self):
        for size in (16, 20, 24, 32):
            with patch.object(tray, "icon_size", return_value=size):
                icon = tray.TrayIcon("test", Image.open(tray.icon_path()))
                icon._assert_icon_handle()
            _is_icon, _x, _y, mask, color = win32gui.GetIconInfo(icon._icon_handle)
            self.assertEqual(win32gui.GetObject(color).bmWidth, size)
            for bitmap in (mask, color):
                win32gui.DeleteObject(bitmap)
            icon._release_icon()
            icon._unregister_class(icon._atom)      # or the next one may find its name taken
        self.assertGreaterEqual(tray.icon_size(), 16)


if __name__ == "__main__":
    unittest.main()
