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

A reminder he can only do at home (purpose.py, or only when he is home) goes to the
hub like any other, and the hub answers that it is held while he is out. It stays
pending and is tried again: one that repeats until its day is over or it comes
again, a single one for up to a week. Then it is dropped without a word. One about
going to bed holds for BED_S then, since he is up until he is home.

Before every try the conditions are looked at again (conditions.py): the scheduler drops what the clock says is too
late, and the hub answers that one is held, or skipped because he has done it already.

The hub also judges whether now serves what the reminder is for (purpose.py). When another moment does it moves that occurrence
there (Store.move) and answers skipped. While it is still thinking it answers held.

A reminder whose moment has passed by the time it can go out (moments.py: a
meeting that is over, a wake-up from this morning) never goes out with its own
words. It is dropped, or goes to the hub alone, which keeps the one question it
leaves ("How was the meeting with Alex?") and asks it at the desk.

A task or message that repeats is caught up on after the box or the hub was off:
one run for the latest time that passed, up to a week late (store._replace_waiting
lets the ones before it go). A single task more than two hours late is not run
blind; Marcus hears it was missed and can still run it. A single message goes out
late, since it is his own line.
"""

import fcntl
import json
import logging
import os
import signal
import threading
import time
from . import conditions, moments, purpose, schedule
from . import store as store_mod
from . import voice
from .telegram import Held, Skipped

log = logging.getLogger("diablo.reminders")

BACKOFF_START = 30
BACKOFF_MAX = 1800
GIVE_UP_AFTER = 24 * 3600
MAX_SLEEP = 15
TASK_STALE_AFTER = 2 * 3600
CATCH_UP_WITHIN = 7 * 24 * 3600
LOOK_S = 1.0
HOME_RETRY_MAX = 300
BED_S = 6 * 3600
HUB_BACK_S = 10 * 60


def backoff(attempts, retry_after=None):
    delay = min(BACKOFF_START * 2 ** max(attempts - 1, 0), BACKOFF_MAX)
    if retry_after:
        delay = max(delay, float(retry_after))
    return delay


def out_of_time(row, now):
    """(why the clock no longer lets it go out or "", the question it leaves or "") for a delivery."""
    if (row.get("kind") or "remind") != "remind":
        return "", ""
    due, text, repeats = row["due_at"], str(row["text"]), (row.get("recurrence") or "none") != "none"
    why = conditions.too_late(conditions.read(row), text, due, now.timestamp(), schedule.TZ, repeats and not row.get("manual"),
                              purpose.plan(row).get("slot"))
    if why == conditions.MOMENT_OVER and row["held"] and for_home(row) and moments.is_about(moments.SLEEP_RE, text):
        why = conditions.DAY_OVER if now.timestamp() - due >= BED_S else ""
    left = moments.follow_up(text, due, schedule.TZ) if why == conditions.MOMENT_OVER and not repeats else None
    return why, left[0] if left else ""


def too_late(row, now):
    """Whether a task or message has waited too long to still be run."""
    late, kind = now.timestamp() - row["due_at"], row.get("kind") or "remind"
    if kind == "remind":
        return False
    single_task = kind == "task" and (row.get("recurrence") or "none") == "none"
    return late > (TASK_STALE_AFTER if single_task else CATCH_UP_WITHIN)


def about(row, now):
    """What the hub is told of the schedule behind a run, beside its words."""
    try:
        options = json.loads(row.get("options") or "{}")
    except ValueError:
        options = {}
    return {"id": row["reminder_id"], "kind": row["kind"], "text": row["text"], "recurrence": row["recurrence"], "due_at": row["due_at"],
            "missed": int(row.get("missed") or 0), "manual": bool(row.get("manual")), "late": voice.is_late(row["due_at"], now),
            "source": row.get("source") or "", "options": options}


def for_home(row):
    """Whether it waits until he is home, because he said so, because he can do it nowhere else, or because the hub held it for that."""
    held_to = conditions.read(row)
    held = row["held"] == store_mod.ELSEWHERE and not held_to.get("anywhere")
    return (row.get("kind") or "remind") == "remind" and (bool(row["home_only"]) or held or purpose.at_home(purpose.read(row), held_to))


def can_wait(row, now):
    """Whether one may move, and is so fresh that a hub that is starting again may still judge it."""
    return bool(purpose.read(row).get("room_min")) and now.timestamp() - row["due_at"] < HUB_BACK_S


def deliver_ready(store, sender, now):
    """Try every delivery whose attempt is due. Returns how many were sent. The ones that wait until he is
    home go last, since the hub may wait for his phone before it answers. Each is read again just before it goes,
    so a change made while the one before it was sent still counts."""
    sent = 0
    for each in sorted(store.ready(now), key=for_home):
        row = store.pending(each["id"])
        if row is None:
            continue
        home_only = bool(row["home_only"])
        at_home = for_home(row)
        if at_home and now.timestamp() - row["claimed_at"] >= CATCH_UP_WITHIN:
            store.mark_dropped(row["id"])
            log.info("reminder %s dropped: he was not home in time", row["reminder_id"])
            continue
        gone, question = out_of_time(row, now)
        if gone and not question:
            store.mark_dropped(row["id"], gone)
            log.info("reminder %s dropped: %s", row["reminder_id"], gone)
            continue
        stale = too_late(row, now)
        if stale and row["recurrence"] != "none":
            store.mark_dropped(row["id"], "it was more than a week late")
            log.info("reminder %s dropped: more than a week late", row["reminder_id"])
            continue
        if not store.begin_attempt(row["id"], now):
            continue
        attempts = row["attempts"] + 1
        try:
            kind = row.get("kind") or "remind"
            meta = {"reminder": row["reminder_id"], "delivery": row["id"], "kind": kind,
                    "client_id": store_mod.run_id(row),
                    **({"conditions": conditions.read(row)} if kind == "remind" else {}),
                    **({"home_only": True} if home_only else {}), **({"at_home": True} if at_home else {}), **({"passed": True} if gone else {}), **({"can_wait": True} if can_wait(row, now) else {})}
            if stale:
                message = voice.stale_task(row, now)
                meta["kind"] = "remind"
            elif kind == "remind":
                message = question or voice.render(row, now)
            else:
                message = voice.task(row, now) if kind == "task" else str(row["text"])
                meta["schedule"] = about(row, now)
            late = voice.is_late(row["due_at"], now)
            message_id = sender.send(message, meta)
        except Held as held:
            store.mark_held(row["id"], held, now.timestamp() + held.retry_after, now, thinking=not home_only, elsewhere=held.elsewhere)
            if str(held) != row["last_error"]:
                log.info("reminder %s held: %s", row["reminder_id"], held)
            continue
        except Skipped as skipped:
            store.mark_dropped(row["id"], str(skipped))
            log.info("reminder %s dropped by the hub: %s", row["reminder_id"], skipped)
            continue
        except Exception as error:
            if now.timestamp() - row["claimed_at"] >= (GIVE_UP_AFTER if row["kind"] == "remind" and not at_home else CATCH_UP_WITHIN):
                store.mark_failed(row["id"], error)
                log.error("reminder %s delivery %s failed for good: %s", row["reminder_id"], row["id"], error)
            else:
                delay = backoff(attempts, getattr(error, "retry_after", None))
                if at_home:
                    delay = min(delay, HOME_RETRY_MAX)
                store.mark_retry(row["id"], error, now.timestamp() + delay)
                log.warning("reminder %s send failed (attempt %s), retry in %ss: %s", row["reminder_id"], attempts, int(delay), error)
            continue
        store.mark_sent(row["id"], now, message, late, message_id, stale=stale)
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


def sleep(store, stop, delay):
    """Waits that long, or until the store was changed by someone else: a run now starts within a second."""
    seen, until = store.version(), time.monotonic() + delay
    while not stop.is_set():
        left = until - time.monotonic()
        if left <= 0 or store.version() != seen:
            return
        stop.wait(min(LOOK_S, left))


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
        moved = store.rezone()
        if moved:
            log.info("%s reminder(s) now keep their time in %s", moved, schedule.TZ_NAME)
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
            sleep(store, stop, delay)
    finally:
        lock.release()
        store.close()
    log.info("scheduler stopped")
    return 0
