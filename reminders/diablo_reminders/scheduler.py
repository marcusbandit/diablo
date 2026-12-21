"""The scheduler loop: claim what came due, deliver it, sleep until the next thing.

Firing an occurrence is two steps, each its own committed transaction:

1. claim: insert the delivery row and move the reminder to its next occurrence.
   From this point the occurrence can never be claimed again.
2. deliver: mark the attempt as sending, call Telegram, then mark it sent.

A failed send (network down, Telegram refusing) goes back to pending with an
exponential backoff, 30 s doubling to at most 30 min, honouring Telegram's
retry_after. After 24 h of failures the delivery is marked failed and stays
visible in `remind list --all`. A crash between the two marks leaves the
delivery in sending; recovery on the next start retries it, see the README.

A reminder that is only for when Marcus is home goes to the hub like any other,
and the hub answers that it is held while his phone says he is out. It stays
pending and is tried again until schedule.held_until, then it is dropped
without a word.

A reminder whose moment has passed by the time it can go out (moments.py: a
meeting that is over, a wake-up from this morning) never goes out with its own
words. It is dropped, or goes to the hub alone, which keeps the one question it
leaves ("How was the meeting with Alex?") and asks it at the desk.
"""

import fcntl
import logging
import os
import signal
import threading
import time
from . import moments, schedule
from . import store as store_mod
from . import voice
from .telegram import Held

log = logging.getLogger("diablo.reminders")

BACKOFF_START = 30
BACKOFF_MAX = 1800
GIVE_UP_AFTER = 24 * 3600
MAX_SLEEP = 15
TASK_STALE_AFTER = 2 * 3600
HOME_RETRY_MAX = 300
LAST_LOOK_S = 60


def backoff(attempts, retry_after=None):
    delay = min(BACKOFF_START * 2 ** max(attempts - 1, 0), BACKOFF_MAX)
    if retry_after:
        delay = max(delay, float(retry_after))
    return delay


def before_limit(delay, until, now):
    """The wait until the next try, cut short so that the last one comes just before the limit."""
    last = (until - now).total_seconds() - LAST_LOOK_S
    return min(delay, last) if last > 0 else delay


def out_of_time(row, now):
    """(whether its moment has passed, the question it leaves or "") for a delivery."""
    if (row.get("kind") or "remind") == "task":
        return False, ""
    due, text = row["due_at"], str(row["text"])
    if not moments.over(text, due, now.timestamp(), schedule.TZ):
        return False, ""
    left = moments.follow_up(text, due, schedule.TZ) if (row.get("recurrence") or "none") == "none" else None
    return True, left[0] if left else ""


def deliver_ready(store, sender, now):
    """Try every delivery whose attempt is due. Returns how many were sent. The ones that are only for when he
    is home go last, since the hub waits for his phone before it answers."""
    sent = 0
    for row in sorted(store.ready(now), key=lambda row: bool(row["home_only"])):
        home_only = bool(row["home_only"])
        until = schedule.held_until(schedule.parse_wall(row["due_local"])) if home_only else None
        if home_only and now >= until:
            store.mark_dropped(row["id"])
            log.info("reminder %s dropped: he was not home in time", row["reminder_id"])
            continue
        gone, question = out_of_time(row, now)
        if gone and not question:
            store.mark_dropped(row["id"])
            log.info("reminder %s dropped: its moment had passed", row["reminder_id"])
            continue
        if not store.begin_attempt(row["id"], now):
            continue
        attempts = row["attempts"] + 1
        try:
            kind = row.get("kind") or "remind"
            meta = {"reminder": row["reminder_id"], "delivery": row["id"], "kind": kind,
                    "client_id": f"task-{row['reminder_id']}-{int(row['due_at'])}-{int(row['claimed_at'])}",
                    **({"home_only": True} if home_only else {}), **({"passed": True} if gone else {})}
            if kind == "task" and now.timestamp() - row["due_at"] > TASK_STALE_AFTER:
                message = voice.stale_task(row, now)
                meta["kind"] = "remind"
            else:
                message = question or (voice.task(row, now) if kind == "task" else voice.render(row, now))
            late = voice.is_late(row["due_at"], now)
            message_id = sender.send(message, meta)
        except Held as held:
            store.mark_held(row["id"], held, now.timestamp() + before_limit(held.retry_after, until, now), now)
            if str(held) != row["last_error"]:
                log.info("reminder %s held: %s", row["reminder_id"], held)
            continue
        except Exception as error:
            if now.timestamp() - row["claimed_at"] >= GIVE_UP_AFTER:
                store.mark_failed(row["id"], error)
                log.error("reminder %s delivery %s failed for good: %s", row["reminder_id"], row["id"], error)
            else:
                delay = backoff(attempts, getattr(error, "retry_after", None))
                if home_only:
                    delay = before_limit(min(delay, HOME_RETRY_MAX), until, now)
                store.mark_retry(row["id"], error, now.timestamp() + delay)
                log.warning("reminder %s send failed (attempt %s), retry in %ss: %s", row["reminder_id"], attempts, int(delay), error)
            continue
        store.mark_sent(row["id"], now, message, late, message_id)
        sent += 1
        log.info("reminder %s sent%s", row["reminder_id"], " late" if late else "")
    return sent


def tick(store, sender, now=None):
    now = now or store_mod.now_utc()
    claimed = store.claim_due(now)
    if claimed:
        log.info("claimed %s due occurrence(s)", len(claimed))
    return deliver_ready(store, sender, now)


class Lock:
    """One scheduler per database. A second `remind run` exits instead of racing."""

    def __init__(self, db_path):
        self.path = f"{db_path}.lock"
        self.handle = None

    def acquire(self):
        self.handle = open(self.path, "a+")
        try:
            fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.handle.close()
            self.handle = None
            return False
        self.handle.seek(0)
        self.handle.truncate()
        self.handle.write(str(os.getpid()))
        self.handle.flush()
        return True

    def release(self):
        if self.handle:
            fcntl.flock(self.handle, fcntl.LOCK_UN)
            self.handle.close()
            self.handle = None


def run(db_path=None, sender=None):
    from .telegram import make_sender

    sender = sender or make_sender()
    store = store_mod.Store(db_path)
    lock = Lock(store.path)
    if not lock.acquire():
        log.error("another scheduler already runs on %s", store.path)
        store.close()
        return 1
    stop = threading.Event()
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: stop.set())
    try:
        reset = store.recover()
        if reset:
            log.warning("%s delivery attempt(s) were cut off by a crash; retrying them", reset)
        log.info("scheduler up on %s", store.path)
        while not stop.is_set():
            try:
                tick(store, sender)
            except Exception:
                log.exception("tick failed; trying again shortly")
            wake = store.next_wakeup()
            delay = MAX_SLEEP if wake is None else min(MAX_SLEEP, max(1.0, wake - time.time()))
            stop.wait(delay)
    finally:
        lock.release()
        store.close()
    log.info("scheduler stopped")
    return 0
