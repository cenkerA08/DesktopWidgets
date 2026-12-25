"""The Today widget, things to tick off in Notes, and the first start."""
import datetime
import gc
import os
import time
import tkinter
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("DESKTOPWIDGETS_REDUCED_MOTION", "1")
from desktop_widgets import config
from desktop_widgets import theme as th
from desktop_widgets.manager import Manager
from desktop_widgets.services import first_start, weather
from desktop_widgets.ui import welcome_screen
from desktop_widgets.ui.city_picker import CityPicker
from desktop_widgets.widgets import today_widget
from desktop_widgets.widgets.notes_widget import NotesWidget
from desktop_widgets.widgets.today_widget import TodayWidget

RAW = {"current": {"temperature_2m": 13.6, "weather_code": 3, "is_day": 1},
       "daily": {"time": ["2026-12-25", "2026-12-26", "2026-12-27"], "weather_code": [3, 61, None],
                 "temperature_2m_max": [13.7, 12.7, 10], "temperature_2m_min": [12.3, 6.3, 5]}}
PARIS = {"name": "Paris", "lat": 48.85, "lon": 2.35}


def entry(name, kind="program", **more):
    return {"name": name, "path": f"C:/{name}.lnk", "kind": kind, **more}


class WeatherTests(unittest.TestCase):
    def setUp(self):
        weather._state.update(place=None, data=None, at=0.0, next=0.0, busy=False)

    def test_asks_once_and_keeps_the_answer(self):
        with patch.object(weather, "_get", return_value=RAW) as get:
            self.assertIsNone(weather.now(PARIS))
            end = time.time() + 5
            while weather.now(PARIS) is None and time.time() < end:
                time.sleep(0.01)
            data = weather.now(PARIS)
            self.assertEqual((data["temp"], data["kind"], len(data["days"])), (13.6, "cloudy", 2))
            self.assertEqual(get.call_count, 1)
            self.assertEqual((get.call_args.kwargs["latitude"], get.call_args.kwargs["longitude"]), (48.85, 2.35))

    def test_no_connection_is_tried_again_later_and_old_weather_stays_for_a_while(self):
        with patch.object(weather, "_get", side_effect=OSError):
            weather._state.update(place=(48.85, 2.35), data={"temp": 1}, at=time.time())
            weather._fetch((48.85, 2.35))
        self.assertEqual(weather._state["data"], {"temp": 1})
        self.assertGreater(weather._state["next"], time.time() + 60)

    def test_every_code_has_a_picture(self):
        for code in range(100):
            image = today_widget.weather_icon(weather.kind(code), 28, True, code % 2 == 0)
            self.assertIsNotNone(image.getbbox())


class LayoutTests(unittest.TestCase):
    SIZES = {"today": (360, 124), "dock": (488, 74), "games": (360, 206), "steam": (360, 306), "media": (360, 258),
             "system": (360, 124), "notes": (174, 210)}

    def test_nothing_overlaps_or_leaves_the_screen(self):
        for width, height in ((1920, 1032), (1490, 790), (2194, 1190), (1920, 1152), (2580, 1032), (1396, 1000)):
            for free in (True, False):
                for leave in (None, *self.SIZES):
                    sizes = {p: s for p, s in self.SIZES.items() if p != leave}
                    spots = first_start.layout(sizes, width, height, free)
                    self.assertEqual(set(spots), set(sizes))
                    boxes = [(*spots[p], *sizes[p]) for p in sizes] + [(width - 172, height - 68, 148, 44)]
                    for i, (x, y, w, h) in enumerate(boxes):
                        self.assertTrue(x >= 0 and y >= 0 and x + w <= width and y + h <= height, (width, free, leave))
                        for ox, oy, ow, oh in boxes[i + 1:]:
                            self.assertFalse(x < ox + ow and ox < x + w and y < oy + oh and oy < y + h,
                                             (width, height, free, leave, (x, y), (ox, oy)))

    def test_the_dock_has_one_browser_and_what_people_know(self):
        entries = [entry("Microsoft Edge"), entry("Firefox", open=True), entry("Google Chrome"), entry("Node.js"),
                   entry("Spotify"), entry("Discord", open=True), entry("Steam", "launcher"), entry("Word"), entry("Doom", "game")]
        self.assertEqual([e["name"] for e in first_start.dock_apps(entries)], ["Firefox", "Discord", "Spotify", "Steam", "Word"])
        self.assertEqual(first_start.dock_apps([]), [])


class OldDesktopTests(unittest.TestCase):
    """The way back from a fresh desktop, without windows."""

    def group(self, gid, apps=1, layout="icons", x=0):
        return {"id": gid, "name": f"G{gid}", "apps": [entry(f"{gid}-{i}") for i in range(apps)], "x": x, "y": 0,
                "units": 2, "layout": layout}

    def test_everything_comes_back_and_nothing_added_since_is_lost(self):
        mgr = Manager.__new__(Manager)
        mgr.data = config._default()
        mgr.data.update(groups=[self.group(1, 3, "dock"), self.group(2, 2, x=50), self.group(3), self.group(4)], next_id=6,
                        stacks=[{"id": 5, "name": "Tabs", "groups": [3, 4], "x": 9, "y": 9, "units": 2}])
        mgr.data["notes"].update(enabled=True, text="old", x=7)
        mgr.data["arrange_undo"] = {"apps1": [0, 0]}
        for name in ("all_widgets", "close_editor", "_create_all"):
            setattr(mgr, name, Mock(return_value=[]))
        mgr._remember_desktop()
        self.assertNotIn("arrange_undo", mgr.data)
        # The fresh desktop: tabs and dock gone, one widget moved, a new dock made
        kept = mgr.data["groups"][1]
        kept.update(x=900)
        mgr.data.update(groups=[kept, self.group(6, 1, "dock")], stacks=[], next_id=7)
        mgr.data["desktop_before"]["made"] = [6]
        mgr.data["notes"].update(enabled=False, x=600)
        mgr.data["today"].update(enabled=True)
        # And then used for a while
        kept["apps"].append(entry("added"))
        mgr.data["notes"]["text"] = "new words"
        mgr.data["groups"].append(self.group(7, 2, "dock"))
        with patch.object(config, "save"):
            mgr.desktop_back()
        groups = {g["id"]: g for g in mgr.data["groups"]}
        self.assertEqual(sorted(groups), [1, 2, 3, 4, 7])
        self.assertEqual((groups[2]["x"], groups[2]["apps"][-1]["name"]), (50, "added"))
        self.assertEqual([g["id"] for g in groups.values() if g["layout"] == "dock"], [1])
        self.assertEqual(mgr.data["stacks"][0]["groups"], [3, 4])
        self.assertEqual((mgr.data["notes"]["enabled"], mgr.data["notes"]["x"], mgr.data["notes"]["text"]), (True, 7, "new words"))
        self.assertFalse(mgr.data["today"]["enabled"])
        self.assertNotIn("desktop_before", mgr.data)
        mgr._create_all.assert_called_once()

    def test_many_widgets_find_a_place_and_too_many_are_noticed(self):
        sizes = {"today": (360, 124), "media": (360, 258), "notes": (174, 210)}
        sizes.update({f"apps{i}": (174 if i % 2 else 360, 210) for i in range(6)})
        spots = first_start.layout(sizes, 1920, 1032, True, [(546, 934, 828, 74), (24, 24, 148, 44)])
        self.assertEqual(set(spots), set(sizes))
        self.assertFalse(first_start.crowded(sizes, spots))
        sizes.update({f"more{i}": (360, 400) for i in range(12)})
        self.assertTrue(first_start.crowded(sizes, first_start.layout(sizes, 1920, 1032)))

    def test_games_are_not_offered_twice(self):
        found = [entry(n, "game") for n in "abcd"]
        self.assertTrue(first_start.has_games([{"name": "Fun", "apps": found[:3]}], found))
        self.assertFalse(first_start.has_games([{"name": "Work", "apps": [entry("x")]}, {"name": "Games", "apps": []}], found))


class WindowTests(unittest.TestCase):
    def setUp(self):
        weather._state.update(place=None, data=None, at=0.0, next=0.0, busy=False)
        self.root = tkinter.Tk()
        self.root.withdraw()
        self.data = config._default()
        self.mgr = SimpleNamespace(root=self.root, data=self.data, close_editor=Mock(), furnish=Mock(), practice=None,
                                   all_rects=lambda **kw: [], _editor=None, dock=None, all_widgets=lambda: [],
                                   standing=lambda area: [], _key=Manager._key)
        self.mgr.did = lambda what: self.mgr.practice and self.mgr.practice.did(what)
        saver = patch.object(config, "save")
        saver.start()
        self.addCleanup(saver.stop)

    def tearDown(self):
        self.root.destroy()
        self.root = self.mgr = None
        gc.collect()

    def pump(self, until, seconds=8):
        end = time.time() + seconds
        while not until() and time.time() < end:
            self.root.update()
        self.assertTrue(until())

    def test_today_in_every_shape(self):
        when = datetime.datetime(2026, 12, 25, 9, 5)
        for t in th.PRESETS.values():
            for look, height in (("clock", 124), ("days", 206)):
                for forecast in (None, today_widget.SAMPLE):
                    image = today_widget.picture(look, 360, 1.5, t, when, forecast, "A city with a very long name indeed",
                                                 "Add your city", True)
                    self.assertEqual(image.size, (540, round(height * 1.5)))
        self.assertEqual((today_widget.degrees(-0.4, False), today_widget.degrees(20, True)), ("0°", "68°"))

    def test_no_city_no_request_and_a_chosen_one_is_kept(self):
        with patch.object(weather, "_get", return_value=RAW) as get, \
                patch.object(weather, "search", return_value=[dict(PARIS, area="France")]):
            widget = TodayWidget(self.mgr)
            self.assertFalse(get.called)
            widget.choose_city()
            picker = self.mgr._editor
            self.assertIsInstance(picker, CityPicker)
            picker.field.var.set("Pari")
            self.pump(lambda: picker.places)
            picker._choose(0)
            self.assertEqual(self.data["today"]["place"], PARIS)
            self.pump(lambda: weather.now(PARIS))
            widget.set_city(False)                                  # no weather after all
            self.assertIsNone(widget.city)
            widget.destroy()

    def test_ticking_things_off(self):
        self.data["notes"] = {"x": 40, "y": 40, "text": "Weekend\n☐ Bread\n☑ Garage"}
        note = NotesWidget(self.mgr)
        for _ in range(20):
            self.root.update()
        boxes = sorted(s["todo"] for s in note._spots if "todo" in s)
        self.assertEqual(boxes, [2, 3])
        next(s for s in note._spots if s.get("todo") == 2)["click"]()
        self.root.update()
        self.assertEqual(self.data["notes"]["text"], "Weekend\n☑ Bread\n☑ Garage")
        self.assertFalse(note._editing)
        note._clear_done()
        note._add_todo()
        self.assertTrue(note._editing)
        note._text_widget.insert("insert", "Train")
        note._enter(None)
        self.assertEqual(note._text_widget.get("1.0", "end-1c").rstrip("\n").split("\n")[-2:], ["☐ Train", "☐ "])
        note._edited()                                              # the empty box goes away
        self.root.update()
        self.assertTrue(self.data["notes"]["text"].endswith("☐ Train"))
        note.destroy()

    def test_who_has_widgets_can_choose_again(self):
        self.data["notes"] = {"x": 40, "y": 40, "text": "Hello\n\n☐ Bread", "units": 1}
        note = NotesWidget(self.mgr)
        self.mgr.all_widgets, self.mgr.notes_win = lambda: [note], note
        entries = [entry("Google Chrome"), entry("Doom", "game")]
        with patch.object(welcome_screen, "_look", return_value=(entries, False, True)):
            screen = welcome_screen.WelcomeScreen(self.mgr, Mock())
            self.pump(lambda: screen.ready and len(screen._cut) == 6)
            self.assertFalse(screen.fresh)
            self.assertEqual(screen._describe("notes")[1][:3], "For")
            self.assertEqual(screen._describe("today")[1][:4], "New:")
            screen._switch("notes", False)
            screen.finish(True)
            parts, *_rest, own = self.mgr.furnish.call_args.args
            self.assertNotIn("notes", parts)
            self.assertEqual(own, {"notes": note})
            self.assertIsNone(self.mgr.practice)
            self.mgr.furnish.reset_mock()
            again = welcome_screen.WelcomeScreen(self.mgr, Mock())
            again.finish(False)                                     # keep it as it is
            self.assertFalse(self.mgr.furnish.called)
        note.destroy()

    def test_the_first_start_offers_makes_and_lets_you_try(self):
        entries = [entry("Google Chrome", open=True), entry("Doom", "game", last_played=3), entry("Spotify")]
        with patch.object(welcome_screen, "_look", return_value=(entries, False, True)):
            done = Mock()
            screen = welcome_screen.WelcomeScreen(self.mgr, done)
            screen.finish(True)                                     # not ready yet: nothing happens
            self.assertFalse(screen.closed)
            self.pump(lambda: screen.ready and len(screen._cut) == 5)
        self.assertNotIn("steam", screen.on)
        screen._switch("media", False)
        screen.finish(True)
        parts, dock, games, _left = self.mgr.furnish.call_args.args
        self.assertEqual(parts, ["dock", "today", "games", "system"])
        self.assertEqual([a["name"] for a in dock + games], ["Google Chrome", "Spotify", "Doom"])
        done.assert_called_once()
        card = self.mgr.practice
        for what in ("menu", "drag", "drag", "add"):
            self.mgr.did(what)
        self.assertEqual(len(card.done), 3)
        card.close()
        self.assertIsNone(self.mgr.practice)


if __name__ == "__main__":
    unittest.main()
