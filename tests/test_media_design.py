import gc
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image
from desktop_widgets import config
from desktop_widgets.theme import for_mode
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

    def test_controls_and_seek_work_in_both_types_and_reset_when_empty(self):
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
                for look, geo in (('compact', COMPACT), ('player', PLAYER)):
                    mgr.data['media']['layout'] = look
                    widget._refresh_size(); widget.redraw()
                    self.assertEqual(widget.H, geo.height)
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