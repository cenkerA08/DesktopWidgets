import os
import unittest

os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')
from desktop_widgets import config
from desktop_widgets.ui.shadow import shadow_image, PAD


class SoftSolidTests(unittest.TestCase):
    def test_old_default_corners_become_round_but_choices_stay(self):
        for before, after in ((8, 14), (4, 4), (0, 0), (14, 14)):
            data = config._default()
            data.update(design_revision=2, corner_radius=before)
            self.assertEqual(config._migrate(data)['corner_radius'], after)

    def test_shadow_frames_the_widget_and_is_soft(self):
        image = shadow_image(300, 200, 14)
        self.assertEqual(image.size, (300 + 2 * PAD, 200 + 2 * PAD))
        alpha = image.getchannel('A')
        self.assertEqual(alpha.getpixel((0, 0)), 0)                      # fades out completely
        middle = alpha.getpixel((image.width // 2, image.height // 2))
        edge = alpha.getpixel((image.width // 2, image.height - 3))
        self.assertGreater(middle, edge)                                 # soft, not a hard box


if __name__ == '__main__':
    unittest.main()
