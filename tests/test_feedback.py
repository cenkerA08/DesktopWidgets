"""Feedback from Settings: what is sent, and that nothing typed gets lost."""
import gc
import json
import tkinter
import unittest
import urllib.error
from types import SimpleNamespace
from unittest.mock import patch

from desktop_widgets import config
from desktop_widgets import theme as th
from desktop_widgets.services import telemetry
from desktop_widgets.ui import motion
from desktop_widgets.ui.write_screen import SMALL, TROUBLE, WriteScreen


class SendTests(unittest.TestCase):
    def send(self, answer):
        with patch.object(telemetry, "TELEMETRY_URL", "https://example.invalid"), \
             patch.dict("os.environ", {"DESKTOPWIDGETS_TELEMETRY_URL": "https://example.invalid"}), \
             patch("urllib.request.urlopen", side_effect=answer) as post:
            if not isinstance(answer, BaseException):
                post.side_effect = None
                post.return_value.__enter__.return_value.status = answer
            data = {"notes": {"text": "secret"}}
            result = telemetry.send_message(data, "1.2.3", "idea", " A clock\nwith seconds ")
        return result, post.call_args.args[0]

    def test_only_what_the_window_says_is_sent(self):
        result, request = self.send(204)
        self.assertEqual((result, request.full_url), ("sent", "https://example.invalid/message"))
        payload = json.loads(request.data)
        self.assertEqual(set(payload), {"install_id", "version", "os", "kind", "text"})
        self.assertEqual((payload["kind"], payload["text"]), ("idea", "A clock\nwith seconds"))

    def test_why_it_did_not_send(self):
        def refused(code):
            return urllib.error.HTTPError("https://example.invalid", code, "", None, None)
        for answer, result in ((refused(429), "limit"), (refused(400), "failed"), (OSError("no internet"), "offline")):
            self.assertEqual(self.send(answer)[0], result)
            self.assertIn(result, TROUBLE)


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.root = tkinter.Tk()
        self.root.withdraw()
        th.init_fonts(self.root)
        self.mgr = SimpleNamespace(root=self.root, data=config._default(), write_screen=None, feedback_draft=None)
        self.result = "sent"
        for patcher in (patch.object(motion, "enabled", return_value=False), patch.object(config, "save"),
                        patch.object(telemetry, "send_message", side_effect=lambda *a: self.result)):
            self.sent = patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        for job in self.root.tk.call("after", "info"):
            self.root.tk.call("after", "cancel", job)
        self.root.destroy()
        self.root = self.mgr = None
        gc.collect()   # free Tk on the main thread

    def finish(self, screen):
        end = motion.time.perf_counter() + 10
        while screen.sending and motion.time.perf_counter() < end:
            self.root.update()
        self.assertFalse(screen.sending)

    def test_sends_once_and_says_thanks(self):
        screen = WriteScreen(self.mgr)
        screen.send()
        self.sent.assert_not_called()                       # nothing written yet
        screen.text.insert("1.0", "The dock is gone")
        screen._choose("idea")
        screen.send()
        screen.send()
        self.finish(screen)
        self.sent.assert_called_once()
        self.assertEqual(self.sent.call_args.args[2:], ("idea", "The dock is gone"))
        self.assertIsNone(screen.text)                      # the thank you
        screen.close()
        self.assertIsNone(self.mgr.feedback_draft)

    def test_nothing_typed_is_lost(self):
        screen = WriteScreen(self.mgr)
        self.assertEqual(screen.cv.itemcget(screen.line, "text"), SMALL)
        screen.text.insert("1.0", "It crashed")
        for self.result in ("offline", "limit", "failed"):
            screen.send()
            self.finish(screen)
            self.assertEqual(screen.words(), "It crashed")
            self.assertEqual(screen.cv.itemcget(screen.line, "text"), TROUBLE[self.result])
        screen.close()
        again = WriteScreen(self.mgr)
        self.assertEqual((again.kind, again.words()), ("problem", "It crashed"))
        self.result = "sent"
        again.send()
        again.close()                                       # closed before the answer came
        self.finish(again)
        self.assertIsNone(self.mgr.feedback_draft)


if __name__ == "__main__":
    unittest.main()
