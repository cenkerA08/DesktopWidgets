import gc
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image
from desktop_widgets import config
from desktop_widgets.theme import PRESETS, HDR_H
from desktop_widgets.widgets.media_widget import MediaWidget, _MediaPoller, _Track, _render_media, _layout, FIXED_H, W_FIXED
import os
os.environ.setdefault('DESKTOPWIDGETS_REDUCED_MOTION', '1')   # layout tests: no animations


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
        mgr = SimpleNamespace(root=root, data=config._default(), reflow_after_collapse=lambda w: None)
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

    def test_cover_turns_in_3d(self):
        from desktop_widgets.widgets import media_widget as mw
        card = Image.new('RGBA', (100, 100), (200, 50, 50, 255))
        self.assertEqual(mw._perspective(card, 0.01, 0).getbbox(), (0, 0, 100, 100))
        narrow = mw._perspective(card, 60, 0).getbbox()
        self.assertLess(narrow[2] - narrow[0], 70)          # turned: seen narrower
        self.assertIsNone(mw._perspective(card, 90, 0).getbbox())   # edge-on

    def test_body_preserves_outer_corners_across_themes(self):
        track = _Track()
        track.title = 'A very long track title without enough room in a small card'
        track.artist = 'An artist with an unusually long name'
        track.art_img = Image.new('RGB', (400, 100), '#407080')
        for theme in (PRESETS['Dark'], PRESETS['Light']):
            image = _render_media(W_FIXED, FIXED_H-HDR_H, track, theme, 16)
            self.assertEqual(image.size, (W_FIXED, FIXED_H-HDR_H))
            self.assertEqual(image.getpixel((0, image.height-1))[:3], (1, 2, 3))   # keyed out
            self.assertEqual(image.getpixel((60, 60))[3], 255)

    def test_old_mascotte_settings_are_dropped(self):
        data = config._default()
        data.update(mascot='ghost', mascot_offered=True)
        migrated = config._migrate(data)
        self.assertNotIn('mascot', migrated)
        self.assertNotIn('mascot_offered', migrated)

    def test_song_colour_reads_well_on_every_theme(self):
        from desktop_widgets.widgets import media_widget as mw
        covers = ['#e0101c', '#ffe600', '#050a30', '#40a0a0', '#ff80c0', '#2ecc40']
        for theme in PRESETS.values():
            for colour in covers:
                art = Image.new('RGB', (40, 40), colour)
                accent = mw._hex(mw._song_accent(art, theme))
                self.assertGreater(mw._contrast(accent, mw._hex(theme.bg)), 3, (theme.bg, colour))
            for grey in ('#000000', '#808080', '#ffffff'):     # no colour to take: the theme's own
                self.assertEqual(mw._song_accent(Image.new('RGB', (40, 40), grey), theme), theme.accent)
            self.assertEqual(mw._song_accent(None, theme), theme.accent)

    def test_text_stays_readable_on_the_cover_wash(self):
        from desktop_widgets.widgets import media_widget as mw
        size = (W_FIXED, FIXED_H-HDR_H)
        for theme in PRESETS.values():
            for colour in ('#000000', '#ffffff', '#ff0000', '#00ff00', '#0000ff', '#ffff00'):
                wash = mw._wash(Image.new('RGB', (40, 40), colour), size, theme)
                behind = wash.getpixel((W_FIXED//2, size[1]-10))[:3]
                self.assertGreater(mw._contrast(mw._hex(theme.txt), behind), 4.5, (theme.bg, colour))
                # nothing at the top, so the header has no seam
                self.assertEqual(wash.getpixel((W_FIXED//2, 0))[:3], mw._hex(theme.bg))

    def test_controls_and_seek_reset_for_empty_and_collapsed_states(self):
        root = tk.Tk()
        root.withdraw()
        mgr = SimpleNamespace(root=root, data=config._default(), reflow_after_collapse=lambda w: None)
        try:
            with patch('desktop_widgets.widgets.media_widget.WINSDK_OK', True), \
                 patch.object(_MediaPoller, '_poll_loop'), patch('desktop_widgets.config.save'):
                widget = MediaWidget(mgr)
                tr = _Track()
                tr.title, tr.artist, tr.duration = 'Night Drive', 'Sample artist', 240
                widget._track = tr
                widget.redraw()
                for cmd, (cx, _) in _layout(widget.W)['controls'].items():
                    widget._mode = ''
                    widget._on_press_extra(SimpleNamespace(x=cx, y=HDR_H+_layout(widget.W)['controls_y']))
                    self.assertEqual(widget._pending_cmd, cmd)
                x1,y1,x2,y2 = widget._prog_hitbox
                widget._on_press_extra(SimpleNamespace(x=(x1+x2)/2, y=(y1+y2)/2))
                self.assertEqual(widget._pending_cmd, 'seek:0.5000')
                widget._track = _Track()
                widget.redraw()
                self.assertFalse(widget._ctrl_hitboxes)
                self.assertEqual(widget._prog_hitbox, (0,0,0,0))
                widget._track = tr
                widget.redraw()
                widget.toggle_collapse()
                self.assertFalse(widget._ctrl_hitboxes)
                self.assertEqual(widget._prog_hitbox, (0,0,0,0))
                widget.destroy()
        finally:
            root.destroy()
            gc.collect()   # free Tk on the main thread