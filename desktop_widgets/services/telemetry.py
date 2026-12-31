"""Anonymous usage pings and occasional feedback prompts.

What leaves the machine:
  /ping      install_id (random UUID), app version, Windows version, widget
             counts (no names) and how the New Year show went (seen, watched
             to the end, the answer to the feedback question, the battle) —
             at startup and every 10 minutes while running
  /feedback  install_id, app version, rating 1–5, optional text — only when sent
  /message   install_id, app version, Windows version, kind and text — feedback
             written in Settings, only when sent

The server derives the country from the connection (Cloudflare does this) and
never stores the IP address. data["telemetry"]["enabled"] = False turns pings off.
"""
from __future__ import annotations
import json, os, platform, threading, urllib.error, urllib.request, uuid
from datetime import date, datetime

# Set this to your deployed Worker URL (see backend/README.md); empty disables
# all network calls. DESKTOPWIDGETS_TELEMETRY_URL overrides it for testing.
TELEMETRY_URL = "https://desktopwidgets-api.cenker-dw.workers.dev"

# When to ask for feedback: only after real use, then rarely.
FIRST_ASK_AFTER_DAYS = 14
FIRST_ASK_AFTER_UPDATES = 3
ASK_AGAIN_AFTER_DAYS = 90


def _url() -> str:
    return os.environ.get("DESKTOPWIDGETS_TELEMETRY_URL", TELEMETRY_URL).rstrip("/")


def state(data: dict) -> dict:
    """The persisted telemetry block, created on first use."""
    block = data.setdefault("telemetry", {})
    block.setdefault("enabled", True)
    block.setdefault("install_id", str(uuid.uuid4()))
    block.setdefault("first_run", date.today().isoformat())
    block.setdefault("updates_seen", 0)
    block.setdefault("last_version", "")
    block.setdefault("last_ping", "")
    block.setdefault("feedback_last_asked", "")
    block.setdefault("feedback_never", False)
    return block


def record_version(data: dict, version: str) -> bool:
    """Count updates; returns True when this launch is the first on a new version."""
    block = state(data)
    previous = block["last_version"]
    block["last_version"] = version
    if previous and previous != version:
        block["updates_seen"] += 1
        return True
    return False


def should_ask_feedback(data: dict, today: date | None = None) -> bool:
    block = state(data)
    if block["feedback_never"] or not _url():
        return False
    today = today or date.today()
    first_run = _parse(block["first_run"]) or today
    if (today - first_run).days < FIRST_ASK_AFTER_DAYS:
        return False
    if block["updates_seen"] < FIRST_ASK_AFTER_UPDATES:
        return False
    last = _parse(block["feedback_last_asked"])
    return last is None or (today - last).days >= ASK_AGAIN_AFTER_DAYS


def mark_asked(data: dict, never: bool = False) -> None:
    block = state(data)
    block["feedback_last_asked"] = date.today().isoformat()
    if never:
        block["feedback_never"] = True


HEARTBEAT_MINUTES = 10      # "online now" on the dashboard = seen in the last 15 minutes


SHOW_EVENTS = {"show": ("whole", "stopped"), "thanks": ("yes", "no", "esc"),
               "battle": ("won", "left")}


def note_show(data, year, **events) -> None:
    """How the New Year show went, for the dashboard: only for a real one (the
    year it was due and marked seen), never a preview. Goes with the next ping."""
    if not isinstance(data, dict) or not year or (data.get("celebrations") or {}).get("new_year") != year:
        return
    shown = state(data).setdefault("events", {})
    if shown.get("new_year") != year:
        shown.clear()
    shown["new_year"] = year
    for key, value in events.items():
        if key == "rating" and isinstance(value, int) and 1 <= value <= 5:
            shown[key] = value
        elif value in SHOW_EVENTS.get(key, ()):
            shown[key] = value


def widget_summary(data: dict) -> dict:
    """Which widgets someone uses, as counts and yes/no only.

    Never includes names: folder titles, file names and notes are text people
    typed themselves, so they stay on their PC."""
    groups = data.get("groups", [])
    return {
        "folders": len(groups),
        "apps": sum(len(g.get("apps", [])) for g in groups),
        "stacks": len(data.get("stacks") or []),
        "file_widgets": len(data.get("docs_widgets") or []),
        "notes": bool(data.get("notes", {}).get("enabled")),
        "stats": bool(data.get("statsplus", {}).get("enabled")),
        "media": bool(data.get("media", {}).get("enabled")),
        "steam": any(data.get(key, {}).get("enabled") for key in ("steam", "steam_awards", "steam_time")),
        "today": bool(data.get("today", {}).get("enabled")),
        "theme": {"light": "Light", "dark": "Dark", "clear": "Clear"}.get(data.get("mode"), "Match Windows"),
    }


def ping(data: dict, version: str) -> None:
    """Anonymous heartbeat in the background: at startup and every few minutes
    while the app runs. Silently does nothing offline or when switched off."""
    block = state(data)
    today = date.today().isoformat()
    if not block["enabled"] or not _url():
        return
    payload = {"install_id": block["install_id"], "version": version,
               "os": f"Windows {platform.release()}", "widgets": widget_summary(data),
               "events": dict(block.get("events") or {})}

    def run():
        status, answer = _exchange("/ping", payload)
        if 200 <= status < 300:
            block["last_ping"] = today
            replay = server_replay(answer)
            if replay is not None:          # the show again for everyone: see celebration.take_replay
                block["replay"] = replay
    threading.Thread(target=run, daemon=True, name="telemetry-ping").start()


def send_feedback(data: dict, version: str, rating: int, text: str, on_done=None) -> None:
    """Feedback is sent even with pings off: the user chose to submit it."""
    payload = {"install_id": state(data)["install_id"], "version": version,
               "rating": max(1, min(5, int(rating))), "text": text.strip()[:2000]}

    def run():
        ok = _post("/feedback", payload)
        if on_done:
            on_done(ok)
    threading.Thread(target=run, daemon=True, name="telemetry-feedback").start()


def send_message(data: dict, version: str, kind: str, text: str) -> str:
    """Feedback from Settings: "sent", "limit" (enough for today), "offline" or
    "failed". Waits for the answer, so not for the main thread."""
    status = _send("/message", {"install_id": state(data)["install_id"], "version": version,
                                "os": f"Windows {platform.release()}", "kind": kind, "text": text.strip()[:4000]})
    return "sent" if 200 <= status < 300 else {0: "offline", 429: "limit"}.get(status, "failed")


def _post(path: str, payload: dict) -> bool:
    return 200 <= _send(path, payload) < 300


def _send(path: str, payload: dict) -> int:
    """The HTTP status of the answer; 0 without one."""
    return _exchange(path, payload)[0]


def _exchange(path: str, payload: dict) -> tuple:
    """(the HTTP status, the answer's JSON or None); (0, None) without an answer."""
    url = _url()
    if not url:
        return 0, None
    try:
        # Not the requests library: that takes 12 MB of memory for this one message.
        request = urllib.request.Request(url + path, json.dumps(payload).encode(), method="POST",
                                         headers={"User-Agent": "DesktopWidgets", "Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=6) as response:
            body = response.read(4096)
            try:
                answer = json.loads(body) if body else None
            except (ValueError, TypeError):         # no JSON: an older server
                answer = None
            return response.status, answer
    except urllib.error.HTTPError as err:
        return err.code, None
    except Exception:
        return 0, None


def server_replay(answer) -> int | None:
    """How many times the server has asked everyone to see the New Year show
    again: a whole number from the ping's answer, or None."""
    value = answer.get("replay") if isinstance(answer, dict) else None
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 1_000_000:
        return value
    return None


def _parse(value: str) -> date | None:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None
