"""Sending a reminder: to Marcus's app through the hub, with the hub's own Telegram bot as the fallback.

A reminder goes to the hub's POST /v1/notify (HubSender), which stores it in the app and lets the phone
ping. Only when the hub cannot be reached at all does it go straight to Telegram (TelegramSender), so a
reminder still arrives while the hub is down.

The bot token and chat id are read from the hub's database at send time, the
same settings the hub's notify tool uses (telegram_bot_token, telegram_chat_id),
so a token change in the hub reaches the scheduler without a restart. The hub's
config.toml is the fallback for the token. Environment variables override both,
which is what the tests and a dry run use.
"""

import json
import os
import sqlite3
import time
import tomllib
import urllib.error
import urllib.request
from datetime import datetime

from . import schedule

HUB_DB = os.environ.get("DIABLO_HUB_DB", os.path.expanduser("~/diablo-hub/diablo.db"))
HUB_CONFIG = os.environ.get("DIABLO_HUB_CONFIG", os.path.expanduser("~/diablo-hub/config.toml"))
PLACEHOLDERS = {"", "CHANGE_ME"}
HELD_S, HELD_MIN_S = 300, 30
NIGHT = (23, *range(0, 9))


class SendError(Exception):
    def __init__(self, message, retry_after=None):
        super().__init__(message)
        self.retry_after = retry_after


def _hub_settings(keys):
    try:
        conn = sqlite3.connect(f"file:{HUB_DB}?mode=ro", uri=True, timeout=10)
    except sqlite3.Error:
        return {}
    try:
        marks = ",".join("?" for _ in keys)
        rows = conn.execute(f"SELECT key, value FROM settings WHERE key IN ({marks})", keys).fetchall()
        return {key: value for key, value in rows if value}
    except sqlite3.Error:
        return {}
    finally:
        conn.close()


def credentials():
    found = _hub_settings(["telegram_bot_token", "telegram_chat_id", "telegram_owner"])
    token = os.environ.get("REMIND_TELEGRAM_TOKEN") or found.get("telegram_bot_token") or ""
    if token in PLACEHOLDERS:
        try:
            with open(HUB_CONFIG, "rb") as handle:
                token = str(tomllib.load(handle).get("telegram_bot_token") or "")
        except (OSError, ValueError):
            token = ""
    chat = os.environ.get("REMIND_TELEGRAM_CHAT") or found.get("telegram_chat_id") or found.get("telegram_owner") or ""
    if token in PLACEHOLDERS or not chat:
        raise SendError("telegram is not set up in the hub: no bot token or chat id")
    return token, chat


def quiet(meta, hour=None):
    """Whether a message goes out without a sound: with the hub down nothing can tell whether he sleeps, so at night only
    a wake-up rings."""
    hour = datetime.now(schedule.TZ).hour if hour is None else hour
    return bool(((meta or {}).get("conditions") or {}).get("awake")) and hour in NIGHT


class TelegramSender:
    def __init__(self, timeout=20, record=True):
        self.timeout = timeout
        self.record = record

    def send(self, text, meta=None):
        """Send text to Marcus. Returns the Telegram message id or raises SendError."""
        token, chat = credentials()
        chat_id = int(chat) if str(chat).lstrip("-").isdigit() else str(chat)
        body = json.dumps({"chat_id": chat_id, "text": text, "disable_web_page_preview": True,
                           **({"disable_notification": True} if quiet(meta) else {})}).encode()
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                reply = json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            detail = error.read()[:300].decode(errors="replace")
            retry_after = None
            try:
                retry_after = json.loads(detail).get("parameters", {}).get("retry_after")
            except ValueError:
                pass
            raise SendError(f"telegram refused with {error.code}: {detail}", retry_after) from None
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise SendError(f"telegram unreachable: {error}") from None
        if not reply.get("ok"):
            raise SendError(f"telegram said no: {str(reply)[:300]}")
        if self.record:
            record_in_hub(text, meta)
        return (reply.get("result") or {}).get("message_id")


class OutboxSender:
    """Appends each message to a file instead of Telegram. Set REMIND_OUTBOX to use it.

    For tests and for a dry run on the Pi; nothing reaches Marcus.
    """

    def __init__(self, path):
        self.path = path

    def send(self, text, meta=None):
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"text": text, **(meta or {})}, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return None



class Held(Exception):
    """Marcus cannot do it where he is, as far as the hub knows, or the hub is still judging it.
    elsewhere tells the two apart."""

    def __init__(self, why, retry_after, elsewhere=False):
        super().__init__(why)
        self.retry_after, self.elsewhere = retry_after, elsewhere


class Skipped(Exception):
    """The hub saw that a condition no longer holds: he has done it, or it came too late. Or it moved this one to a better
    moment with `remind move`. Nothing was or will be said."""


class HubDown(SendError):
    """Nothing reached the hub, or it refused the token: it cannot have the message."""


def hub_token():
    token = os.environ.get("REMIND_HUB_TOKEN") or ""
    if not token:
        try:
            with open(HUB_CONFIG, "rb") as handle:
                token = str(tomllib.load(handle).get("hub_token") or "")
        except (OSError, ValueError):
            token = ""
    if not token:
        raise HubDown(f"no hub_token in {HUB_CONFIG}")
    return token


def post_hub(path, payload, timeout):
    """POST json to the hub with its token. Returns the answer when it says ok.

    Raises HubDown when the request never reached the hub (no URL or token, refused, no route, a connect
    timeout) or the hub refused the token (401, 403): it cannot have stored anything. Anything after
    that, another refusal, a bad answer or a read that timed out, is a SendError: the hub may have it.
    """
    bind = os.environ.get("DIABLO_HUB_BIND")
    hub_url = (os.environ.get("REMIND_HUB_URL") or os.environ.get("DIABLO_HUB_URL")
               or (f"http://{bind}:8755" if bind else "")).rstrip("/")
    if not hub_url:
        raise HubDown("none of REMIND_HUB_URL, DIABLO_HUB_URL or DIABLO_HUB_BIND is set, so nothing can reach the hub")
    request = urllib.request.Request(
        f"{hub_url}{path}", data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json", "X-Diablo-Token": hub_token()},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            reply = json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        detail = error.read()[:200].decode(errors="replace")
        refused = HubDown if error.code in (401, 403) else SendError
        raise refused(f"the hub refused {path} with {error.code}: {detail}") from None
    except urllib.error.URLError as error:
        raise HubDown(f"the hub is unreachable: {error.reason}") from None
    except (OSError, ValueError) as error:
        raise SendError(f"the hub did not answer: {error}") from None
    if not reply.get("ok"):
        raise SendError(f"the hub said no: {str(reply)[:200]}")
    return reply


class TaskSender:
    """Hands a scheduled task to the hub, which runs it as a brain turn and tells Marcus the result.

    The hub answers at once and works in the background, so a long task never holds up a reminder.
    The delivery id is the client id: a retry after a lost answer never runs the task twice.
    """

    def __init__(self, timeout=30):
        self.timeout = timeout

    def token(self):
        return hub_token()

    def send(self, text, meta=None):
        meta = meta or {}
        client_id = meta.get("client_id") or f"task-{meta.get('reminder')}-{meta.get('delivery')}"
        about = {"schedule": meta["schedule"]} if meta.get("schedule") else {}
        post_hub("/v1/scheduled", {"text": text, "client_id": client_id, **about}, self.timeout)
        return None


class HubSender:
    """Hands a reminder to the hub's POST /v1/notify, which puts it in Marcus's app and lets his phone ping.

    The delivery's client id makes a repeat at the hub a no-op, so a retry after a lost answer is stored
    once. A hub that cannot have it (HubDown) hands it to Telegram at once. A hub that got it but keeps
    failing is tried `tries` times or for `window_s` seconds, whichever ends first, with the scheduler's
    own backoff (30 s, then 60 s), and then counts as down, so a reminder is never dropped. Only that
    last case can show the reminder twice, in the app and on Telegram, if the hub did store it.

    The hub may ask his phone where it is before it answers, so it gets long for that. An answer of held raises
    Held: he cannot do it where he is, and nothing was stored or said.
    """

    def __init__(self, timeout=45, tries=3, window_s=120, clock=time.monotonic):
        self.timeout = timeout
        self.tries = tries
        self.window_s = window_s
        self.clock = clock
        self.failing = {}

    def send(self, text, meta=None):
        meta = meta or {}
        client_id = f"remind-{meta.get('client_id') or meta.get('delivery')}"
        home_only = bool(meta.get("home_only"))
        payload = {"text": text, "kind": "reminder", "client_id": client_id, **({"home_only": True} if home_only else {}),
                   **({"conditions": meta["conditions"]} if meta.get("conditions") else {}),
                   **({"passed": True} if meta.get("passed") else {})}
        try:
            reply = post_hub("/v1/notify", payload, self.timeout)
        except HubDown:
            self.failing.pop(client_id, None)
            raise
        except SendError as error:
            count, first = self.failing.get(client_id, (0, self.clock()))
            count += 1
            if count >= self.tries or self.clock() - first >= self.window_s:
                self.failing.pop(client_id, None)
                raise HubDown(f"the hub failed {count} times: {error}") from None
            self.failing[client_id] = (count, first)
            raise
        self.failing.pop(client_id, None)
        if reply.get("held"):
            raise Held(str(reply.get("why") or "he is not home"), max(HELD_MIN_S, float(reply.get("retry_s") or HELD_S)), bool(reply.get("elsewhere")))
        if reply.get("skipped"):
            raise Skipped(str(reply["skipped"]))
        return reply.get("id")


class Fallback:
    """The app through the hub first; Telegram when the hub cannot have it or keeps failing. Only the hub knows
    whether he is home, so a reminder he can only do there never goes to Telegram: it waits for the hub. So does one
    whose moment has passed (passed), since only the hub knows when to ask how it went. One that may move waits a while for a
    hub that is just starting again, which can judge it."""

    def __init__(self, first, then):
        self.first, self.then = first, then

    def send(self, text, meta=None):
        try:
            return self.first.send(text, meta)
        except HubDown:
            if any((meta or {}).get(name) for name in ("home_only", "at_home", "passed", "can_wait")):
                raise
            return self.then.send(text, meta)


class Router:
    """Reminders go to the app through the hub (Telegram while it is down), tasks and messages go to the hub."""

    def __init__(self, remind, task):
        self.senders = {"remind": remind, "task": task, "message": task}

    def send(self, text, meta=None):
        return self.senders[(meta or {}).get("kind") or "remind"].send(text, meta)


def make_sender():
    outbox = os.environ.get("REMIND_OUTBOX")
    if outbox:
        return OutboxSender(outbox)
    return Router(Fallback(HubSender(), TelegramSender()), TaskSender())


def record_in_hub(text, meta=None):
    """Add the pushed message to the hub's history, as the hub's notify tool does.

    Diablo then sees what it said when Marcus answers the reminder on Telegram.
    Best effort: the message already went out, so a failure here is only logged.
    """
    try:
        conn = sqlite3.connect(f"file:{HUB_DB}?mode=rw", uri=True, timeout=10)
        try:
            conn.execute(
                "INSERT INTO messages (ts, source, role, text, meta) VALUES (?, 'telegram', 'assistant', ?, ?)",
                (time.time(), text, json.dumps({"pushed": True, **(meta or {})})),
            )
            conn.commit()
        finally:
            conn.close()
        return True
    except sqlite3.Error:
        return False
