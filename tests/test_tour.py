"""What's new in pictures: right pages, complete pictures, safe update picture."""
import io
import tkinter
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from desktop_widgets import config
from desktop_widgets import theme as th
from desktop_widgets.services import updater
from desktop_widgets.ui import tour
from desktop_widgets.ui.update_screen import UpdateScreen


class PagesTests(unittest.TestCase):
    def test_skipped_releases_are_included_and_small_ones_have_no_tour(self):
        page = tour.Page("Older", "", "cover")
        with patch.dict(tour.TOURS, {"1.0.9": [page]}):
            self.assertEqual({v for v, _p in tour.pages_since("1.1.6", "1.1.4")}, {"1.1.5", "1.1.6"})
            self.assertEqual(tour.pages_since("1.1.6", "1.1.4")[0][1].picture, "cover")
            self.assertEqual(tour.pages_since("1.1.5", "1.0.1")[0][0], "1.0.9")
            self.assertEqual({v for v, _p in tour.pages_since("1.1.6", "1.1.5")}, {"1.1.6"})
            self.assertEqual(tour.pages_since("1.1.4", "1.1.3"), [])

    def test_a_change_is_only_told_to_who_knew_it_before(self):
        def titles(since):
            return [p.title for _v, p in tour.pages_since("1.1.6", since)]
        self.assertEqual(titles("1.1.5"), ["All your games, found", "The dock in its place"])
        self.assertEqual(titles("1.1.1"), ["A whole new look", "The dock", "Tiles", "Music in colour", "Make it yours",
                                           "The right size", "All your games, found"])

    def test_who_skipped_many_versions_first_sees_the_big_changes(self):
        everything = tour.pages_since("1.1.14", "1.1.1")
        first, rest = tour.split(everything)
        self.assertEqual([p.title for _v, p in first], ["A whole new look", "The dock", "All your games, found", "Today",
                                                        "Collections", "Clear glass"])
        self.assertEqual(len(first) + len(rest), len(everything))
        few = tour.pages_since("1.1.14", "1.1.10")
        self.assertEqual(tour.split(few), (few, []))

    def test_every_page_is_short_and_has_its_pictures(self):
        data = config._default()
        for version, pages in tour.TOURS.items():
            if any(page.picture == "cover" for page in pages):
                self.assertTrue(tour.cover_path(version).exists())
            for page in pages:
                self.assertLess(len(page.text), 120)
                for t in th.PRESETS.values():
                    for what in [p for p, _c in page.steps] + [page.picture] * (page.picture != "cover"):
                        self.assertEqual(tour.paint(what, data, t, 100, 60).size, (200, 120), what)


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.root = tkinter.Tk()
        self.root.withdraw()

    def tearDown(self):
        self.root.destroy()

    def test_walk_through_to_the_end_and_try_it(self):
        opened = []
        mgr = SimpleNamespace(root=self.root, data=config._default(),
                              show_add_picker=lambda *a: opened.append(a))
        screen = tour.Tour(mgr, "1.1.5")
        for _ in screen.pages:
            self.assertFalse(screen.closed)
            screen.go(screen.at + 1)
        self.assertTrue(screen.closed)
        tour.Tour(mgr, "1.1.5")._open("apps/dock")
        self.assertEqual(opened, [("apps", "dock")])

    def test_the_rest_is_one_click_away(self):
        screen = tour.Tour(SimpleNamespace(root=self.root, data=config._default()), "1.1.14", "1.1.1")
        rest = list(screen.rest)
        screen.go(len(screen.pages) - 1)
        screen._see_rest()
        self.assertEqual(screen.pages[screen.at], rest[0])
        self.assertEqual((screen.rest, screen.closed), ([], False))
        screen.close()

    def test_update_window_shows_the_picture_or_else_the_notes(self):
        jpeg = io.BytesIO()
        Image.new("RGB", (320, 180), "#345").save(jpeg, "JPEG")
        for data, has in ((jpeg.getvalue(), True), (b"not a picture", False), (None, False)):
            screen = UpdateScreen(self.root, {"tag_name": "v99", "body": "- New", "picture": data})
            self.assertEqual((screen.stage is not None, bool(screen.notes.winfo_manager())), (has, not has))
            screen.close()

    def test_a_picture_that_cannot_be_fetched_never_stops_the_update(self):
        release = {"assets": [{"name": "whats-new.jpg", "browser_download_url": "https://example.invalid/x"}]}
        with patch.object(updater.urllib.request, "urlopen", side_effect=OSError):
            self.assertIsNone(updater._fetch_picture(release))
        with patch.object(updater.urllib.request, "urlopen") as opened:
            opened.return_value.__enter__.return_value.read.return_value = b"x" * (updater.PICTURE_LIMIT + 1)
            self.assertIsNone(updater._fetch_picture(release))
            self.assertIsNone(updater._fetch_picture({"assets": []}))
            self.assertEqual(opened.call_count, 1)


if __name__ == "__main__":
    unittest.main()
