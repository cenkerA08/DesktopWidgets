import gc
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image
from desktop_widgets import config
from desktop_widgets.theme import for_mode
from desktop_widgets.widgets import media_widget as mw
from desktop_widgets.widgets.media_widget import MediaWidget, _MediaPoller, _Track, PLAYER, COMPACT, W_FIXED
import os
os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')   # layout tests: no animations
os.environ.setdefault('DESKTOPWIDGETS_SCALE', '1')            # sizes in the tests are for 1080p

THEMES = (for_mode('dark'), for_mode('light'))


class MediaDesignTests(unittest.TestCase):
    def test_poller_reads_artwork(self):
        # _fetch swallows errors; a missing attribute once silently dropped all artwork.
        import asyncio, io, types
        from desktop_widgets.widgets import media_widget as mw
        art = io.BytesIO(); Image.new('RGB', (8, 8), '#336699').save(art, 'PNG')
        payload = art.getvalue()

        class Reader:
            def __init__(self, stream): pass
            async def load_async(self, n): pass
            def read_bytes(self, buf): buf[:] = payload

        async def done(value):
            return value
        info = types.SimpleNamespace(title='Song', artist='A', album_title='',
                                     thumbnail=types.SimpleNamespace(
                                         open_read_async=lambda: done(types.SimpleNamespace(size=len(payload)))))
        session = types.SimpleNamespace(
            get_playback_info=lambda: types.SimpleNamespace(playback_status=1),
            source_app_user_model_id='Spotify.exe',
            get_timeline_properties=lambda: (_ for _ in ()).throw(RuntimeError()),
            try_get_media_properties_async=lambda: done(info))
        manager = types.SimpleNamespace(get_current_session=lambda: session)
        fake_wmc = types.SimpleNamespace(
            GlobalSystemMediaTransportControlsSessionManager=types.SimpleNamespace(request_async=lambda: done(manager)),
            GlobalSystemMediaTransportControlsSessionPlaybackStatus=types.SimpleNamespace(PLAYING=1))
        with patch.object(mw, 'wmc', fake_wmc, create=True), \
             patch.object(mw, 'wss', types.SimpleNamespace(DataReader=Reader), create=True):
            track = asyncio.new_event_loop().run_until_complete(mw._MediaPoller()._fetch())
        self.assertEqual(track.title, 'Song')
        self.assertIsNotNone(track.art_img)

    def test_progress_glides_instead_of_jumping_back(self):
        import time
        root = tk.Tk(); root.withdraw()
        mgr = SimpleNamespace(root=root, data=config._default(), after_resize=lambda w, old: None, make_room=lambda w, r: None)
        try:
            with patch('desktop_widgets.widgets.media_widget.WINSDK_OK', True),                  patch.object(_MediaPoller, '_poll_loop'), patch('desktop_widgets.config.save'):
                widget = MediaWidget(mgr)
                tr = _Track()
                tr.title, tr.duration, tr.playing = 'Song', 200, True
                tr.pos_secs, tr.pos_time = 50.0, time.time() - 2.0     # reported 2 s ago
                widget._track = tr
                first = widget._smooth_position() * 200
                self.assertAlmostEqual(first, 52.0, delta=0.3)          # stamp respected
                # The next poll reports a slightly stale position: no jump back.
                tr2 = _Track()
                tr2.title, tr2.duration, tr2.playing = 'Song', 200, True
                tr2.pos_secs, tr2.pos_time = 51.0, time.time()
                widget._track = tr2
                time.sleep(0.05)
                second = widget._smooth_position() * 200
                self.assertGreaterEqual(second, first)
                # A seek far away snaps straight there.
                tr2.pos_secs, tr2.pos_time = 150.0, time.time()
                self.assertAlmostEqual(widget._smooth_position() * 200, 150.0, delta=0.3)
                widget.destroy()
        finally:
            root.destroy()
            gc.collect()

    def test_videos_are_told_apart_from_songs(self):
        from desktop_widgets.widgets.media_widget import looks_like_video as video
        wide, cover = Image.new('RGB', (150, 83)), Image.new('RGB', (150, 150))
        self.assertTrue(video('Chrome', 'Some channel', '', wide, False))           # YouTube
        self.assertTrue(video('Chrome', 'www.netflix.com', '', cover, False))       # only a logo
        self.assertTrue(video('MSEdge', 'Some channel', '', None, False))
        self.assertTrue(video('Microsoft.ZuneVideo', '', '', None, True))
        self.assertFalse(video('Chrome', 'A band', 'An album', cover, False))       # YouTube Music
        self.assertFalse(video('Chrome', 'A band', '', cover, False))               # SoundCloud
        self.assertFalse(video('Spotify.exe', 'will.i.am', '', cover, False))
        self.assertFalse(video('Spotify.exe', 'A band', '', None, False))           # cover not there yet

    def test_a_video_has_a_wide_still_picture(self):
        root = tk.Tk()
        root.withdraw()
        mgr = SimpleNamespace(root=root, data=config._default(), after_resize=lambda w, old: None, make_room=lambda w, r: None)
        try:
            with patch('desktop_widgets.widgets.media_widget.WINSDK_OK', True), \
                 patch.object(_MediaPoller, '_poll_loop'), patch('desktop_widgets.config.save'):
                widget = MediaWidget(mgr)
                for look in ('compact', 'player'):
                    mgr.data['media']['layout'] = look
                    for video in (False, True, False):
                        tr = _Track()
                        tr.title, tr.duration, tr.playing, tr.video = f'{look} {video}', 60, True, video
                        tr.art_img = Image.new('RGB', (150, 83) if video else (150, 150), '#a04030')
                        widget._track, widget._dirty = tr, True
                        root.after_cancel(widget._tick_id)
                        widget._tick()
                        _x, _y, w, h = widget.geo.art
                        self.assertEqual(w > h, video)
                        self.assertEqual(bool(widget._vinyl), look == 'player' and not video)
                widget.destroy()
        finally:
            root.destroy()
            gc.collect()

    def test_cover_turns_in_3d(self):
        from desktop_widgets.widgets import media_widget as mw
        card = Image.new('RGBA', (100, 100), (200, 50, 50, 255))
        self.assertEqual(mw._perspective(card, 0.01, 0).getbbox(), (0, 0, 100, 100))
        narrow = mw._perspective(card, 60, 0).getbbox()
        self.assertLess(narrow[2] - narrow[0], 70)          # turned: seen narrower
        self.assertIsNone(mw._perspective(card, 90, 0).getbbox())   # edge-on

    def test_song_colour_reads_well_on_every_theme(self):
        from desktop_widgets.widgets import media_widget as mw
        covers = ['#e0101c', '#ffe600', '#050a30', '#40a0a0', '#ff80c0', '#2ecc40']
        for theme in THEMES:
            for colour in covers:
                art = Image.new('RGB', (40, 40), colour)
                accent = mw._hex(mw._song_accent(art, theme))
                self.assertGreater(mw._contrast(accent, mw._hex(theme.bg)), 3, (theme.bg, colour))
            for grey in ('#000000', '#808080', '#ffffff'):     # no colour to take: the theme's own
                self.assertEqual(mw._song_accent(Image.new('RGB', (40, 40), grey), theme), theme.accent)
            self.assertEqual(mw._song_accent(None, theme), theme.accent)

    def test_text_stays_readable_on_the_cover_wash(self):
        from desktop_widgets.widgets import media_widget as mw
        size = (W_FIXED, PLAYER.height)
        for theme in THEMES:
            for colour in ('#000000', '#ffffff', '#ff0000', '#00ff00', '#0000ff', '#ffff00'):
                wash = mw._wash(Image.new('RGB', (40, 40), colour), size, theme)
                body = Image.new('RGBA', size, theme.bg)
                body.alpha_composite(wash)
                behind = body.getpixel((W_FIXED//2, size[1]-10))[:3]
                self.assertGreater(mw._contrast(mw._hex(theme.txt), behind), 4.5, (theme.bg, colour))
                self.assertEqual(wash.getpixel((W_FIXED//2, 0))[3], 0)       # starts clear at the top

    def test_every_type_shows_songs_videos_and_nothing(self):
        """Also halfway a new song, with and without a cover, and with the mouse on it."""
        root = tk.Tk()
        root.withdraw()
        mgr = SimpleNamespace(root=root, data=config._default(), after_resize=lambda w, old: None, make_room=lambda w, r: None)
        def track(title, size=None, video=False, playing=True):
            tr = _Track()
            tr.title, tr.artist, tr.duration, tr.playing, tr.video = title, 'Someone', 200, playing, video
            tr.art_img = Image.new('RGBA', size, '#a04060') if size else None
            return tr
        try:
            with patch('desktop_widgets.widgets.media_widget.WINSDK_OK', True), \
                 patch.object(_MediaPoller, '_poll_loop'), patch('desktop_widgets.config.save'), \
                 patch.object(mw.motion, 'enabled', return_value=True):
                widget = MediaWidget(mgr)
                for look in mw.TYPES:
                    mgr.data['media']['layout'] = look
                    for tr in (track('One', (90, 90)), track('Two', (60, 60)), track('Three'), track('Four', (160, 90), True),
                               track('Four', (160, 90), True, False), _Track()):
                        widget._track, widget._video = tr, tr.video
                        widget._refresh_size()
                        widget.redraw()
                        widget._pointer_inside(tr.playing)
                        for age in (0.1, 0.4, 2):               # a new song halfway, and done
                            if widget._flip:
                                widget._flip['t0'] = mw.time.perf_counter() - age
                            widget._spin += 7
                            for spring in widget._springs():
                                spring.step(0.05)
                            widget._paint_fx()
                        self.assertIsNone(widget._flip)
                        self.assertEqual(widget._spinning(), tr.playing and look != 'album' and look != 'compact'
                                         and (look == 'wave' or not tr.video))
                end = mw.time.time() + 10
                while mw.motion._running and mw.time.time() < end:
                    root.update()
                self.assertEqual(mw.motion._running, 0)         # calm again: the 1 ms timer is released
                widget.destroy()
                while root.tk.call('winfo', 'children', '.') and mw.time.time() < end:
                    root.update()                               # it fades out
        finally:
            for job in root.tk.call('after', 'info'):
                root.tk.call('after', 'cancel', job)
            root.destroy()
            gc.collect()   # free Tk on the main thread

    def test_the_turning_record_is_the_same_picture_as_the_rolling_one(self):
        from PIL import ImageChops, ImageStat
        from desktop_widgets.ui import glass, media_looks as looks
        tr = _Track()
        tr.title, tr.art_img = 'One', Image.linear_gradient('L').convert('RGBA')
        size = mw.RECORD.width, mw.RECORD.height
        body = Image.new('RGBA', size, '#303540')
        area = looks.RECORD_AREA[0], 0, *size
        t, piece = THEMES[0], looks.disc(tr, True, 1)
        edge = looks.edge_at(area, size, t, 1)
        for spin in (0, 40, 200):
            still = body.crop(area)
            looks.record_frame(still, piece, None, 1, spin, 1)
            quick = looks.Turning(body.crop(area), piece, edge, 1).frame(spin)
            middle = (30, 20, 150, 150)                         # away from the light edge
            off = ImageChops.difference(still.convert('RGB').crop(middle), quick.crop(middle))
            self.assertLess(max(ImageStat.Stat(off).mean), 2.5, spin)

    def test_the_bars_belong_to_the_song_and_rest_when_paused(self):
        from desktop_widgets.ui import media_looks as looks
        self.assertEqual(looks.wave_shape('One', 55), looks.wave_shape('One', 55))
        self.assertNotEqual(looks.wave_shape('One', 55), looks.wave_shape('Two', 55))
        def bars(live, clock):
            frame = Image.new('RGBA', (328, 28), '#000000')
            looks.wave(frame, 'One', 0.4, live, clock, '#ff0000', '#777777', 1)
            return frame.tobytes()
        self.assertEqual(bars(0, 1), bars(0, 2))
        self.assertNotEqual(bars(1, 1), bars(1, 2))

    def test_controls_and_seek_work_in_every_type_and_reset_when_empty(self):
        root = tk.Tk()
        root.withdraw()
        mgr = SimpleNamespace(root=root, data=config._default(), after_resize=lambda w, old: None, make_room=lambda w, r: None)
        try:
            with patch('desktop_widgets.widgets.media_widget.WINSDK_OK', True), \
                 patch.object(_MediaPoller, '_poll_loop'), patch('desktop_widgets.config.save'):
                widget = MediaWidget(mgr)
                tr = _Track()
                tr.title, tr.artist, tr.duration = 'Night Drive', 'Sample artist', 240
                widget._track = tr
                widget.redraw()
                for look, (geo, _video) in mw.TYPES.items():
                    mgr.data['media']['layout'] = look
                    widget._refresh_size(); widget.redraw()
                    self.assertEqual((widget.W, widget.H), (geo.width, geo.height))
                    for cmd, (cx, _) in geo.controls.items():
                        widget._mode = ''
                        widget._on_press_extra(SimpleNamespace(x=cx, y=geo.controls_y))
                        self.assertEqual(widget._pending_cmd, cmd)
                    x1, y1, x2, y2 = widget._prog_hitbox
                    widget._on_press_extra(SimpleNamespace(x=(x1+x2)/2, y=(y1+y2)/2))
                    self.assertEqual(widget._pending_cmd, 'seek:0.5000')
                widget._track = _Track()
                widget.redraw()
                self.assertFalse(widget._ctrl_hitboxes)
                self.assertEqual(widget._prog_hitbox, (0, 0, 0, 0))
                widget.destroy()
        finally:
            root.destroy()
            gc.collect()   # free Tk on the main thread