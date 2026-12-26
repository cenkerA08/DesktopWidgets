import os
import unittest
from unittest.mock import patch

from PIL import Image

os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')
os.environ.setdefault('DESKTOPWIDGETS_SCALE', '1')            # sizes in the tests are for 1080p
from desktop_widgets import config, theme
from desktop_widgets.ui import glass
from desktop_widgets.ui.shadow import shadow_image, PAD


class SoftSolidTests(unittest.TestCase):
    def test_old_data_moves_to_the_simpler_design(self):
        apps = [{'name': str(i), 'path': f'C:/{i}.exe'} for i in range(14)]
        data = config._migrate({
            'design_revision': 4, 'theme_preset': 'Cyberpunk', 'theme': {'bg': '#0a0a14'}, 'corner_radius': 14,
            'layouts': [{}], 'mascot': 'ghost',
            'groups': [{'id': 1, 'name': 'A', 'apps': list(apps), 'cols': 4, 'x': 5, 'y': 6, 'collapsed': True,
                        'theme_override': 'Ocean', 'layout': 'bento'},
                       {'id': 2, 'name': 'B', 'apps': list(apps), 'cols': 4, 'x': 5, 'y': 6, 'layout': 'dock'}],
            'stacks': [{'id': 3, 'name': 'S', 'groups': [2], 'cols': 5, 'x': 1, 'y': 1}]})
        self.assertEqual(data['mode'], 'dark')
        for gone in ('theme_preset', 'theme', 'corner_radius', 'layouts', 'mascot'):
            self.assertNotIn(gone, data)
        first, second = data['groups']
        self.assertEqual((first['layout'], second['layout']), ('tiles', 'dock'))
        self.assertEqual((first['x'], first['y'], len(first['apps'])), (5, 6, 14))   # nothing gets lost
        for blk in data['groups'] + data['stacks']:
            self.assertGreaterEqual(blk['units'], 1)
            self.assertFalse({'cols', 'collapsed', 'theme_override'} & set(blk))
        self.assertTrue(data['tidy_once'])
        again = config._migrate(dict(data, mode='light'))                    # only once
        self.assertEqual(again['mode'], 'light')

    def test_light_themes_become_light(self):
        self.assertEqual(config._migrate({'theme_preset': 'Light'})['mode'], 'light')
        self.assertEqual(config._migrate({'theme_preset': 'Wallpaper', 'theme': {'bg': '#f0f0f5'}})['mode'], 'light')

    def test_glass_has_clear_corners_and_a_solid_middle(self):
        for t in (theme.for_mode('dark'), theme.for_mode('light')):
            image = glass.finish(Image.new('RGBA', (174, 174), t.bg), t)
            self.assertEqual(image.getpixel((0, 0))[:3], (1, 2, 3))          # exactly the see-through colour
            self.assertEqual(image.getpixel((87, 87))[3], 255)
            self.assertNotEqual(image.getpixel((87, 87))[:3], (1, 2, 3))

    def test_shadow_frames_the_widget_and_is_soft(self):
        image = shadow_image(300, 200, 14)
        self.assertEqual(image.size, (300 + 2 * PAD, 200 + 2 * PAD))
        alpha = image.getchannel('A')
        self.assertEqual(alpha.getpixel((0, 0)), 0)                      # fades out completely
        middle = alpha.getpixel((image.width // 2, image.height // 2))
        edge = alpha.getpixel((image.width // 2, image.height - 3))
        self.assertGreater(middle, edge)                                 # soft, not a hard box


class ClearGlassTests(unittest.TestCase):
    @staticmethod
    def contrast(one, other):
        def light(color):
            parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            r, g, b = (v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in parts)
            return 0.2126 * r + 0.7152 * g + 0.0722 * b
        a, b = sorted((light(one), light(other)), reverse=True)
        return (a + 0.05) / (b + 0.05)

    def test_text_is_readable_on_every_wallpaper(self):
        for wall in ('#ffffff', '#000000', '#ffd23f', '#22c1c3', '#808080', '#ff2020', '#1030ff', '#20ff20'):
            picture = Image.new('RGB', (40, 40), wall)
            for name in ('Clear', 'Clear light'):
                t = theme.PRESETS[name]
                behind = '#%02x%02x%02x' % glass._clear(picture, theme.is_light(t)).getpixel((20, 20))
                self.assertGreater(self.contrast(t.txt, behind), 4.0, (name, wall))
                self.assertGreater(self.contrast(t.txt2, behind), 3.0, (name, wall))

    def test_only_the_look_in_use_is_kept(self):
        rect, looks = (0, 0, 40, 40), {}
        with patch.object(glass, '_plain', [(rect, Image.new('RGB', (10, 10), '#406080'))]), \
             patch.object(glass, '_screens', [(rect, looks)]), patch.object(glass, 'active', return_value=True):
            for _ in range(2):
                self.assertEqual(glass.surface(0, 0, 20, 20, theme.PRESETS['Dark']).size, (20, 20))
        self.assertEqual(set(looks), {'dark'})

    def test_a_bright_wallpaper_gets_dark_text(self):
        for wall, name in (('#ffffff', 'Clear light'), ('#203040', 'Clear')):
            with patch.object(glass, '_plain', [((0, 0, 40, 40), Image.new('RGB', (10, 10), wall))]), \
                 patch.object(glass, '_bright', [-1, False]), patch.object(glass, 'active', return_value=True):
                self.assertIs(theme.for_mode('clear'), theme.PRESETS[name])


class OneDockTests(unittest.TestCase):
    def test_the_fullest_dock_stays_and_the_others_keep_their_apps_as_icons(self):
        app = {"name": "a", "path": "C:/a.exe"}
        data = config._migrate({"design_revision": 7, "stacks": [], "groups": [
            {"id": 1, "name": "A", "apps": [app], "layout": "dock"},
            {"id": 2, "name": "B", "apps": [app] * 3, "layout": "dock"},
            {"id": 3, "name": "C", "apps": [], "layout": "tiles"}]})
        self.assertEqual([g["layout"] for g in data["groups"]], ["icons", "dock", "tiles"])
        self.assertEqual([len(g["apps"]) for g in data["groups"]], [1, 3, 0])
        self.assertEqual(data["dock_once"], [2, 1])


if __name__ == '__main__':
    unittest.main()
