"""updates.py — When to look for a new version, when to tell about it, and
installing it. The card in the corner (ui/update_card.py) and the Updates row in
Settings show what this knows; the download itself is in updater.py.
"""
from __future__ import annotations
import queue
import time
from concurrent.futures import ThreadPoolExecutor

import desktop_widgets.config as config
from desktop_widgets.services import updater

LATER = 3 * 24 * 3600           # "Later": seconds until the card may come back
AGAIN = 3600                    # Settings looks again when the last answer is older than this


class Updates:
    """state: "" (not looked yet), "looking", "current", "ready", "offline",
    "source" (not the installed app), "installing" or "failed"."""

    def __init__(self, mgr) -> None:
        self.mgr, self.state, self.release, self.card = mgr, "", None, None
        self.step, self.part = "", None         # while installing: what it does, and how far (0 to 1)
        self.problem = ""
        self._looked = 0.0
        self._watchers: list = []

    # ── What people chose ──────────────────────────────────

    @property
    def _choice(self) -> dict:
        return self.mgr.data.setdefault("updates", {})

    @property
    def tell(self) -> bool:
        """Show the card at startup, or only the row in Settings."""
        return self._choice.get("tell", True)

    def set_tell(self, on: bool) -> None:
        self.mgr.data["updates"] = {"tell": bool(on)}       # forgets an earlier "Later" too
        config.save(self.mgr.data)

    def later(self) -> None:
        self._choice["later"] = int(time.time())
        config.save(self.mgr.data)

    def may_tell(self) -> bool:
        since = time.time() - self._choice.get("later", 0)
        return self.tell and not 0 <= since < LATER

    @property
    def version(self) -> str:
        return str((self.release or {}).get("tag_name", "")).lstrip("vV")

    # ── Telling who shows it ───────────────────────────────

    def watch(self, changed) -> None:
        self._watchers.append(changed)

    def unwatch(self, changed) -> None:
        if changed in self._watchers:
            self._watchers.remove(changed)

    def _set(self, state: str) -> None:
        self.state = state
        for changed in list(self._watchers):
            changed()

    # ── Looking ────────────────────────────────────────────

    def start(self) -> None:
        """At startup: look, and show the card when there is something to tell."""
        if not updater.just_updated():
            self.look(then=self._offer)

    def look_if_old(self) -> None:
        if self.state in ("", "offline") or (self.state == "current" and time.time() - self._looked > AGAIN):
            self.look()

    def look(self, then=None) -> None:
        if self.state in ("looking", "installing"):
            return
        if not updater.can_update():
            self._set("source")
            return
        self._set("looking")
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="update-check")
        future = pool.submit(updater.find_update)
        pool.shutdown(wait=False)

        def poll():
            if not future.done():
                self.mgr.root.after(150, poll)
                return
            try:
                found = future.result()
            except Exception as exc:
                updater.log(f"Could not look for updates: {exc}")
                self._set("offline")
                return
            self._looked = time.time()
            self.release = found
            self._set("ready" if found else "current")
            if found and then:
                then()
        self.mgr.root.after(150, poll)

    def _offer(self) -> None:
        if self.state != "ready" or not self.may_tell() or self.card is not None:
            return
        from desktop_widgets.ui.celebration import _fullscreen_app_in_front
        if self.mgr.root.grab_current() or _fullscreen_app_in_front():     # the welcome, or a game or video
            self.mgr.root.after(5000, self._offer)
            return
        self.show_card()

    def show_card(self) -> None:
        if self.card is None:
            from desktop_widgets.ui.update_card import UpdateCard
            self.card = UpdateCard(self.mgr, self)
            if self.mgr.notch:
                self.mgr.notch.mark_update()

    # ── Installing ─────────────────────────────────────────

    def install(self) -> None:
        """Download, install and restart; the card shows how far it is."""
        if self.release is None or self.state in ("installing", "looking"):
            return
        config.save(self.mgr.data)
        self.step, self.part, self.problem = "Preparing", None, ""
        events = queue.SimpleQueue()            # the download thread never touches a window
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="update-install")
        future = pool.submit(updater.apply_update, self.release,
                             progress=lambda step, part: events.put((step, part)), restart=False)
        pool.shutdown(wait=False)
        self._set("installing")
        self.show_card()

        def poll():
            latest = None
            while not events.empty():
                latest = events.get()
            if latest:
                self.step, self.part = latest
                self._set("installing")
            if not future.done():
                self.mgr.root.after(100, poll)
                return
            try:
                restart = future.result()
                if not callable(restart):
                    raise RuntimeError("Check your connection and free disk space, then try again")
                config.save(self.mgr.data)      # what changed during the download
                restart()                       # and exit, on the main thread
            except Exception as exc:
                self.problem = str(exc)
                self._set("failed")
        self.mgr.root.after(100, poll)
