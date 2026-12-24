import gc
import os
import tkinter as tk
import unittest

from desktop_widgets.theme import PRESETS, LEGACY_PRESETS, Theme
from desktop_widgets.ui import mascots
os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')   # layout tests: no animations


class CharacterThemeTests(unittest.TestCase):
    def test_every_character_theme_has_a_drawable_mascot(self):
        characters = {name: t.mascot for name, t in PRESETS.items() if t.mascot}
        self.assertEqual(characters, {'Spooky': 'ghost', 'Cyberpunk': 'robot',
                                      'Winter': 'snowman', 'Space': 'rocket'})
        for mascot in characters.values():
            image = mascots.mascot_image(mascot, 40)
            self.assertEqual(image.size, (40, 40))
            self.assertGreater(image.getchannel('A').getbbox()[2], 20)   # actually drawn

    def test_saved_themes_keep_their_mascot_and_old_cyberpunk_is_real_again(self):
        restored = Theme.from_dict(PRESETS['Spooky'].to_dict())
        self.assertEqual(restored.mascot, 'ghost')
        self.assertNotIn('Cyberpunk', LEGACY_PRESETS)
        self.assertEqual(Theme().mascot, '')                            # normal themes: none

    def test_mascot_is_placed_on_a_canvas(self):
        root = tk.Tk(); root.withdraw()
        try:
            cv = tk.Canvas(root)
            item = mascots.paint_mascot(cv, 20, 20, 'ghost', 22)
            self.assertEqual(cv.type(item), 'image')
            self.assertIsNone(mascots.paint_mascot(cv, 0, 0, 'unknown', 22))
        finally:
            root.destroy()
            gc.collect()   # free Tk on the main thread


if __name__ == '__main__':
    unittest.main()
