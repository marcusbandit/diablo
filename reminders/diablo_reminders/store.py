"""The durable store: one sqlite file in WAL mode, safe across crashes.

Two tables. reminders holds what Marcus asked for and when it is next due.
deliveries holds one row per occurrence that came due, and is the record that
makes firing exactly once: an occurrence is claimed by inserting its delivery
row and moving the reminder on to its next occurrence in the same transaction.
UNIQUE(reminder_id, due_at) stops any occurrence from being claimed twice, even
by two schedulers at once.

A reminder's status: active, paused (nothing comes due until it is resumed), done, cancelled, broken.
kind says what comes due: remind (said to Marcus), task (Diablo does it) or message (his own words, sent to
Diablo at that time). options is a small JSON object the hub reads and this store only carries. conditions is what
has to hold before a reminder may go out (conditions.py); a row from before there were any gets its own at the start.
did_at is when he last said that he did it, so the hub closes what is open of it. purpose is why it exists (purpose.py), and plan
where the time to come was moved to, for that time only: the series goes on from the slot it had. A delivery keeps the plan it came by.

Delivery states: pending (waiting for its first or next attempt), sending (an
attempt is in flight), sent, failed (gave up), cancelled (the reminder was
cancelled before the message went out), dropped (its moment had passed, or only for when he is home, and
he was not home in time, or a later run took its place). One that is held until he is home stays pending.
"""

import json
import logging
import os
import sqlite3
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from . import conditions as rules
from . import moments, purpose as purposes, schedule

log = logging.getLogger("diablo.reminders")

DEFAULT_PATH = Path.home() / ".local/state/diablo/reminders.db"
KINDS = ("remind", "task", "message")
TASK_AT_HOME = "only when he is home is for reminders, not for tasks"
NO_CONDITIONS = "a task runs on time, conditions are for reminders"
OPTIONS_MOST = 4000
REPLACED = "a later run took its place"
MOVED = "it was given another time"
PAUSED = "it was paused"
DONE = "he had done it already"
NO_PURPOSE = "a task says itself what it is for"
WHY_MOST = 300
HIDDEN = "promise"
HELD, ELSEWHERE = 1, 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    anchor_local TEXT NOT NULL,
    tz TEXT NOT NULL,
    recurrence TEXT NOT NULL,
    next_local TEXT,
    next_due REAL,
    status TEXT NOT NULL,
    source TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS reminders_due ON reminders(status, next_due);
CREATE TABLE IF NOT EXISTS deliveries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reminder_id INTEGER NOT NULL REFERENCES reminders(id),
    due_local TEXT NOT NULL,
    due_at REAL NOT NULL,
    missed INTEGER NOT NULL DEFAULT 0,
    claimed_at REAL NOT NULL,
    status TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at REAL NOT NULL,
    last_error TEXT,
    sent_at REAL,
    late INTEGER,
    message TEXT,
    telegram_message_id INTEGER,
    UNIQUE(reminder_id, due_at)
);
CREATE INDEX IF NOT EXISTS deliveries_ready ON deliveries(status, next_attempt_at);
"""

ADDED = (
    ("reminders", "kind", "TEXT NOT NULL DEFAULT 'remind'"),
    ("reminders", "home_only", "INTEGER NOT NULL DEFAULT 0"),
    ("reminders", "options", "TEXT NOT NULL DEFAULT '{}'"),
    ("reminders", "conditions", "TEXT NOT NULL DEFAULT ''"),
    ("reminders", "did_at", "REAL"),
    ("reminders", "purpose", "TEXT NOT NULL DEFAULT ''"),
    ("reminders", "plan", "TEXT NOT NULL DEFAULT ''"),
    ("deliveries", "plan", "TEXT NOT NULL DEFAULT ''"),
    ("deliveries", "held", "INTEGER NOT NULL DEFAULT 0"),
    ("deliveries", "manual", "INTEGER NOT NULL DEFAULT 0"),
    ("deliveries", "stale", "INTEGER NOT NULL DEFAULT 0"),
)


def default_path():
    return Path(os.environ.get("REMIND_DB") or DEFAULT_PATH)


def run_id(row):
    """The id of one occurrence at the hub, the same on every try: the hub runs or stores each id once."""
    asked = "-now" if row["manual"] else ""
    return f"task-{row['reminder_id']}-{int(row['due_at'])}-{int(row['claimed_at'])}{asked}"


def clean_options(options):
    """The options as they are stored. Raises ValueError."""
    if options in (None, ""):
        return "{}"
    if isinstance(options, str):
        try:
            options = json.loads(options)
        except ValueError:
            raise ValueError("the options are no JSON") from None
    if not isinstance(options, dict):
        raise ValueError("the options must be a JSON object")
    text = json.dumps(options, ensure_ascii=False, sort_keys=True)
    if len(text) > OPTIONS_MOST:
        raise ValueError("the options are too long")
    return text


class Store:
    def __init__(self, path=None):
        self.path = Path(path or default_path())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=FULL")
        self.conn.execute("PRAGMA busy_timeout=30000")
        self.conn.executescript(SCHEMA)
        for table, name, kind in ADDED:
            if name in {row["name"] for row in self.conn.execute(f"PRAGMA table_info({table})")}:
                continue
            try:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
            except sqlite3.OperationalError as error:
                if "duplicate column" not in str(error):
                    raise
        self._give_conditions()

    def _give_conditions(self):
        """Every reminder stored before there were conditions gets the ones it would get today."""
        if self.conn.execute("SELECT 1 FROM reminders WHERE conditions = '' LIMIT 1").fetchone() is None:
            return
        with self.transaction() as conn:
            for row in conn.execute("SELECT id, text, kind, home_only FROM reminders WHERE conditions = ''").fetchall():
                conn.execute("UPDATE reminders SET conditions = ? WHERE id = ?",
                             (rules.dump(rules.defaults(row["text"], row["kind"], row["home_only"])), row["id"]))

    def close(self):
        self.conn.close()

    @contextmanager
    def transaction(self):
        """BEGIN IMMEDIATE takes the write lock up front, so a read then write is atomic."""
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield self.conn
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        self.conn.execute("COMMIT")

    # Reminders

    def add(self, text, wall, recurrence="none", source=None, now=None, kind="remind", home_only=False,
            options=None, conditions=None, purpose=None):
        text = str(text or "").strip()
        if not text:
            raise ValueError("a reminder needs some text")
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {', '.join(KINDS)}")
        if home_only and kind != "remind":
            raise ValueError(TASK_AT_HOME)
        if conditions and kind != "remind":
            raise ValueError(NO_CONDITIONS)
        if purpose and kind != "remind":
            raise ValueError(NO_PURPOSE)
        purpose = purposes.dump(purposes.clean(purpose)) if purpose else ""
        options = clean_options(options)
        held_to = rules.changed(rules.defaults(text, kind, home_only), conditions or {})
        home_only = bool(held_to.get("home"))
        recurrence = schedule.normalize_recurrence(recurrence)
        now = now or datetime.now(timezone.utc)
        anchor, following = self._times(wall, recurrence, now)
        stamp = now.timestamp()
        with self.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO reminders (text, anchor_local, tz, recurrence, next_local, next_due, status, source, created_at, updated_at, kind, home_only, options, conditions, purpose)"
                " VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?, ?)",
                (text, schedule.format_wall(anchor), schedule.TZ_NAME, recurrence, *self._columns(following),
                 source, stamp, stamp, kind, int(bool(home_only)), options, rules.dump(held_to), purpose),
            )
        return self.get(cur.lastrowid)

    @classmethod
    def coming(cls, wall, recurrence, now, count):
        """The next times of a schedule that is not stored, at most count of them. Raises ValueError as add() would."""
        recurrence = schedule.normalize_recurrence(recurrence)
        anchor, following = cls._times(wall, recurrence, now)
        found = []
        while following is not None and len(found) < count:
            found.append(following)
            following = schedule.next_after(anchor, recurrence, schedule.to_utc(following))
        return recurrence, anchor, found

    @staticmethod
    def _times(wall, recurrence, now):
        """(the anchor, the first time from now on or None) for a first time he gave."""
        wall = schedule.first_occurrence(wall, recurrence)
        if recurrence == "manual":
            return wall, None
        if recurrence.startswith("cron ") or schedule.to_utc(wall) <= now:
            if recurrence == "none":
                raise ValueError(f"{schedule.describe(wall, with_year=True)} has already passed")
            wall = schedule.next_after(wall, recurrence, now)
            if wall is None:
                raise ValueError("that never comes round")
        return wall, wall

    @staticmethod
    def _columns(wall):
        """next_local and next_due for the next time, both empty for none."""
        return (None, None) if wall is None else (schedule.format_wall(wall), schedule.epoch(wall))

    def get(self, reminder_id):
        row = self.conn.execute("SELECT * FROM reminders WHERE id = ?", (int(reminder_id),)).fetchone()
        return dict(row) if row else None

    def list(self, include_past=False, paused=False):
        """The reminders in the order they come. The question a promise of his left is only among the past ones: it is
        the hub's to ask, not a reminder he set."""
        if include_past:
            rows = self.conn.execute("SELECT * FROM reminders ORDER BY COALESCE(next_due, updated_at), id")
        elif paused:
            rows = self.conn.execute(
                "SELECT * FROM reminders WHERE status IN ('active', 'paused', 'broken') ORDER BY next_due IS NULL, next_due, id")
        else:
            rows = self.conn.execute(
                "SELECT * FROM reminders WHERE status = 'active' OR (status = 'done' AND EXISTS"
                " (SELECT 1 FROM deliveries d WHERE d.reminder_id = reminders.id AND d.status IN ('pending', 'sending')"
                " AND (d.held OR reminders.home_only)))"
                " ORDER BY next_due IS NULL, next_due, id")
        return [dict(row) for row in rows if include_past or row["source"] != HIDDEN]

    def set_home_only(self, reminder_id, home_only, now=None):
        """Turns only when he is home on or off. Returns the row or None."""
        row = self.get(reminder_id)
        if home_only and row is not None and row["kind"] != "remind":
            raise ValueError(TASK_AT_HOME)
        return self.set_conditions(reminder_id, {"home": home_only}, now)

    def set_conditions(self, reminder_id, changes, now=None):
        """Sets some conditions of an active reminder anew, also for an occurrence of it that is still held. Its text,
        its times and its repeats stay as they are. Returns the row or None."""
        stamp = (now or datetime.now(timezone.utc)).timestamp()
        with self.transaction() as conn:
            row = conn.execute("SELECT * FROM reminders WHERE id = ?", (int(reminder_id),)).fetchone()
            if row is None:
                return None
            if row["status"] not in ("active", "paused") and not self.waits(row["id"]):
                raise ValueError(f"reminder #{row['id']} is already {row['status']}")
            if row["kind"] != "remind":
                if any(changes.values()):
                    raise ValueError(NO_CONDITIONS)
                return dict(row)
            held_to = rules.changed(rules.read(dict(row)), changes)
            conn.execute("UPDATE reminders SET conditions = ?, home_only = ?, updated_at = ? WHERE id = ?",
                         (rules.dump(held_to), int(held_to["home"]), stamp, row["id"]))
            conn.execute("UPDATE deliveries SET next_attempt_at = ? WHERE reminder_id = ? AND status = 'pending'", (stamp, row["id"]))
        return self.get(reminder_id)

    def set_purpose(self, reminder_id, found, now=None):
        """Keeps why a reminder exists. Its text and its times stay as they are. Raises ValueError."""
        found = purposes.clean(found)
        with self.transaction() as conn:
            row = self._changeable(conn, reminder_id, "active", "paused", "done")
            if row["kind"] != "remind":
                raise ValueError(NO_PURPOSE)
            conn.execute("UPDATE reminders SET purpose = ?, updated_at = ? WHERE id = ?",
                         (purposes.dump(found), (now or datetime.now(timezone.utc)).timestamp(), row["id"]))
        return self.get(reminder_id)

    def move(self, reminder_id, at, why, slot=None, now=None):
        """Has one occurrence come at another moment, that one only. slot is the epoch it had of its own, left out for the one
        that comes next, and given for one that came due already and goes back. A series goes on from the slot, and never
        gets one moved up to or past the time after it. Raises ValueError and changes nothing when it does not fit."""
        now = now or datetime.now(timezone.utc)
        wall = schedule.to_wall(datetime.fromtimestamp(int(at) // 60 * 60, timezone.utc))
        at = schedule.epoch(wall)
        with self.transaction() as conn:
            row = self._in_his_zone(conn, self._changeable(conn, reminder_id, "active", "done"), now)
            if row["kind"] != "remind":
                raise ValueError("only a reminder can be moved for one time; edit a task instead")
            before = purposes.plan(dict(row))
            own = float(before.get("slot") or row["next_due"] or 0)
            slot = own if slot is None else float(slot)
            if not slot:
                raise ValueError(f"#{row['id']} has no time to come")
            if slot != own and not self._came(conn, row, slot):
                raise ValueError("that time of it is over: he did it, or it was given another one")
            if at <= now.timestamp():
                raise ValueError("that time has passed")
            following = schedule.next_after(schedule.parse_wall(row["anchor_local"]), row["recurrence"], datetime.fromtimestamp(slot, timezone.utc))
            if following is not None and at >= schedule.epoch(following):
                raise ValueError("it comes again before that")
            if conn.execute("SELECT 1 FROM deliveries WHERE reminder_id = ? AND due_at = ?", (row["id"], at)).fetchone():
                raise ValueError("it came at that time already")
            moves = int(before.get("moves") or 0) + 1 if before.get("slot") == slot else self._moves(conn, row["id"], slot) + 1
            plan = {"slot": slot, "at": at, "why": " ".join(str(why or "").split())[:WHY_MOST], "moves": moves}
            conn.execute("UPDATE reminders SET status = 'active', next_local = ?, next_due = ?, plan = ?, updated_at = ? WHERE id = ?",
                         (schedule.format_wall(wall), at, purposes.dump(plan), now.timestamp(), row["id"]))
        return self.get(reminder_id)

    @staticmethod
    def _came(conn, row, slot):
        """Whether the occurrence of that slot has come due and may still go back: he has not done it since, and a single one
        was not given a new time."""
        if row["recurrence"] == "none" and row["next_due"] is not None:
            return False
        claimed = [found["claimed_at"] for found in conn.execute("SELECT * FROM deliveries WHERE reminder_id = ? ORDER BY id DESC LIMIT 20", (row["id"],))
                   if float(purposes.plan(dict(found)).get("slot") or found["due_at"]) == slot]
        return bool(claimed) and float(row["did_at"] or 0) <= claimed[0]

    @staticmethod
    def _moves(conn, reminder_id, slot):
        """How often an occurrence that came due already was moved before."""
        found = [purposes.plan(dict(row)) for row in conn.execute(
            "SELECT plan FROM deliveries WHERE reminder_id = ? ORDER BY id DESC LIMIT 20", (reminder_id,))]
        return max([int(plan.get("moves") or 0) for plan in found if plan.get("slot") == slot], default=0)

    def did(self, reminder_id, now=None):
        """He has done what it asks. What came due and never went out goes, a single one is done with it, and of a
        series the time still to come today is left out. Returns (the row, whether anything was left out)."""
        now = now or datetime.now(timezone.utc)
        stamp = now.timestamp()
        with self.transaction() as conn:
            row = self._in_his_zone(conn, self._changeable(conn, reminder_id, "active", "paused", "done"), now)
            if row["kind"] != "remind":
                raise ValueError("only a reminder can be done; cancel a task instead")
            conn.execute("UPDATE reminders SET did_at = ? WHERE id = ?", (stamp, row["id"]))
            gone = conn.execute("UPDATE deliveries SET status = 'dropped', last_error = ? WHERE reminder_id = ?"
                                " AND status IN ('pending', 'sending')", (DONE, row["id"])).rowcount
            if row["recurrence"] == "none" and row["status"] != "done":
                conn.execute("UPDATE reminders SET status = 'done', next_local = NULL, next_due = NULL, updated_at = ? WHERE id = ?",
                             (stamp, row["id"]))
                gone += 1
            elif row["next_due"] is not None and not gone and not moments.day_over(stamp - moments.PAST_S, row["next_due"], schedule.TZ):
                following = schedule.next_after(schedule.parse_wall(row["anchor_local"]), row["recurrence"],
                                                datetime.fromtimestamp(self._passed_by(row, row["next_due"]), timezone.utc))
                conn.execute("UPDATE reminders SET next_local = ?, next_due = ?, plan = '', updated_at = ? WHERE id = ?",
                             (*self._columns(following), stamp, row["id"]))
                gone += 1
        return self.get(reminder_id), bool(gone)

    @staticmethod
    def _passed_by(row, at):
        """The epoch a series goes on from: at, or the slot of the occurrence at hand when that is later."""
        return max(at, float(purposes.plan(dict(row)).get("slot") or 0))

    def waits(self, reminder_id):
        """Whether an occurrence of it has come due and is still on its way."""
        return self.conn.execute("SELECT 1 FROM deliveries WHERE reminder_id = ? AND status IN ('pending', 'sending')",
                                 (int(reminder_id),)).fetchone() is not None

    def cancel(self, reminder_id, now=None):
        """Cancel a reminder and any of its deliveries not yet sent. Returns the row or None."""
        stamp = (now or datetime.now(timezone.utc)).timestamp()
        with self.transaction() as conn:
            row = conn.execute("SELECT * FROM reminders WHERE id = ?", (int(reminder_id),)).fetchone()
            if row is None:
                return None
            if row["status"] in ("active", "paused", "broken") or (row["status"] == "done" and self.waits(row["id"])):
                conn.execute(
                    "UPDATE reminders SET status = 'cancelled', next_local = NULL, next_due = NULL, plan = '', updated_at = ? WHERE id = ?",
                    (stamp, row["id"]),
                )
            conn.execute(
                "UPDATE deliveries SET status = 'cancelled' WHERE reminder_id = ? AND status IN ('pending', 'sending')",
                (row["id"],),
            )
        return self.get(reminder_id)

    def _changeable(self, conn, reminder_id, *states):
        """The row while its status is one of states, for a change inside a transaction. Raises ValueError."""
        row = conn.execute("SELECT * FROM reminders WHERE id = ?", (int(reminder_id),)).fetchone()
        if row is None:
            raise ValueError(f"there is no reminder #{reminder_id}")
        if row["status"] not in states:
            raise ValueError(f"#{row['id']} is already {row['status']}")
        return row

    def pause(self, reminder_id, now=None):
        """Nothing comes due until it is resumed, and what came due but never went out is let go."""
        stamp = (now or datetime.now(timezone.utc)).timestamp()
        with self.transaction() as conn:
            row = self._changeable(conn, reminder_id, "active", "paused")
            conn.execute("UPDATE reminders SET status = 'paused', next_local = NULL, next_due = NULL, plan = '', updated_at = ? WHERE id = ?",
                         (stamp, row["id"]))
            conn.execute("UPDATE deliveries SET status = 'dropped', last_error = ? WHERE reminder_id = ? AND status IN ('pending', 'sending')",
                         (PAUSED, row["id"]))
        return self.get(reminder_id)

    def resume(self, reminder_id, now=None):
        """On again from now: the times that passed while it was paused stay passed."""
        now = now or datetime.now(timezone.utc)
        with self.transaction() as conn:
            row = self._in_his_zone(conn, self._changeable(conn, reminder_id, "active", "paused"), now)
            if row["status"] == "paused":
                following = schedule.next_after(schedule.parse_wall(row["anchor_local"]), row["recurrence"], now)
                if following is None and row["recurrence"] != "manual":
                    raise ValueError("its time passed while it was paused; give it a new one")
                conn.execute("UPDATE reminders SET status = 'active', next_local = ?, next_due = ?, updated_at = ? WHERE id = ?",
                             (*self._columns(following), now.timestamp(), row["id"]))
        return self.get(reminder_id)

    def run_now(self, reminder_id, now=None):
        """One more occurrence, due now, delivered like any other. The series keeps its own next time; a single
        one is done with it. It is due between two whole seconds, so it never takes the place of an occurrence of
        the series that comes due in the same second."""
        now = now or datetime.now(timezone.utc)
        stamp = now.timestamp()
        due_at = stamp if stamp % 1 else stamp + 0.001
        with self.transaction() as conn:
            row = self._changeable(conn, reminder_id, "active", "paused")
            if self.waits(row["id"]):
                raise ValueError(f"#{row['id']} is already on its way")
            done = conn.execute(
                "INSERT OR IGNORE INTO deliveries (reminder_id, due_local, due_at, claimed_at, status, next_attempt_at, manual)"
                " VALUES (?, ?, ?, ?, 'pending', ?, 1)",
                (row["id"], schedule.format_wall(schedule.to_wall(now)), due_at, stamp, stamp)).rowcount
            if not done:
                raise ValueError(f"#{row['id']} is already on its way")
            if row["recurrence"] == "none":
                conn.execute("UPDATE reminders SET status = 'done', next_local = NULL, next_due = NULL, updated_at = ? WHERE id = ?",
                             (stamp, row["id"]))
        return self.get(reminder_id)

    def edit(self, reminder_id, text=None, due=None, recurrence=None, options=None, now=None):
        """Changes what is given and leaves the rest. A single one that is done can be given a new time, and is
        then on again; the old time goes, also while it is still on its way. Of a series, an occurrence whose time
        has come is claimed first, so a new time never skips it. Raises ValueError and changes nothing when any of
        it does not fit."""
        now = now or datetime.now(timezone.utc)
        if due is not None or recurrence is not None:
            before = self.get(reminder_id)
            if before is not None and before["recurrence"] != "none":
                self._claim_one(before["id"], now)
        with self.transaction() as conn:
            row = self._in_his_zone(conn, self._changeable(conn, reminder_id, "active", "paused", "done"), now)
            fields = {"updated_at": now.timestamp()}
            if text is not None:
                fields["text"] = str(text).strip()
                if not fields["text"]:
                    raise ValueError("a reminder needs some text")
                if fields["text"] != row["text"]:
                    fields["purpose"] = ""
                fields["conditions"] = rules.dump(rules.reworded(rules.read(dict(row)), row["text"], fields["text"]))
            if options is not None:
                fields["options"] = clean_options(options)
            repeats = row["recurrence"] if recurrence is None else schedule.normalize_recurrence(recurrence)
            if row["status"] == "done" and due is None and (recurrence is not None or not self.waits(row["id"])):
                raise ValueError(f"#{row['id']} is already done; give it a new time")
            if due is not None or repeats != row["recurrence"]:
                anchor, following = self._times(self.moved(row, due, repeats, now), repeats, now)
                fields.update(anchor_local=schedule.format_wall(anchor), recurrence=repeats, tz=schedule.TZ_NAME, plan="")
                goal = purposes.read(dict(row)).get("why")
                fields.setdefault("purpose", purposes.dump(purposes.clean({"why": goal})) if goal else "")
                if row["status"] == "done":
                    fields["status"] = "active"
                if row["recurrence"] == "none":
                    conn.execute("UPDATE deliveries SET status = 'dropped', last_error = ? WHERE reminder_id = ?"
                                 " AND status IN ('pending', 'sending')", (MOVED, row["id"]))
                if row["status"] != "paused":
                    fields["next_local"], fields["next_due"] = self._columns(following)
            conn.execute(f"UPDATE reminders SET {', '.join(f'{name} = ?' for name in fields)} WHERE id = ?",
                         (*fields.values(), row["id"]))
        return self.get(reminder_id)

    @staticmethod
    def moved(row, due, repeats, now):
        """The first time a stored one gets with another time, another cadence or both. due None keeps its time."""
        anchor = schedule.parse_wall(row["anchor_local"])
        if due is not None:
            return schedule.moved(anchor, due, repeats, now)
        if repeats == "none" and row["recurrence"] != "none":
            wall = schedule.next_after(anchor, row["recurrence"], now)
            if wall is None:
                raise ValueError("a single one needs a time")
            return wall
        return anchor

    def rezone(self, now=None):
        """Rows written in another zone than the owner's keep the moment they come next, told in his zone from
        then on. Returns how many changed."""
        now = now or datetime.now(timezone.utc)
        changed = 0
        with self.transaction() as conn:
            for row in conn.execute("SELECT * FROM reminders WHERE tz != ? AND status IN ('active', 'paused')",
                                    (schedule.TZ_NAME,)).fetchall():
                changed += self._in_his_zone(conn, row, now)["tz"] != row["tz"]
        return changed

    @staticmethod
    def _in_his_zone(conn, row, now):
        """The row with its wall times in the zone this process reads them in, for use inside a transaction. The
        CLI and the loop can disagree on the zone from the day it is changed until the loop is started again."""
        if row["tz"] == schedule.TZ_NAME:
            return row
        zone = schedule.zone(row["tz"])
        if zone is None:
            log.error("reminder %s is in the unknown zone %s; left as it is", row["id"], row["tz"])
            return row
        following = schedule.to_wall(datetime.fromtimestamp(row["next_due"], timezone.utc)) if row["next_due"] else None
        slot = purposes.plan(dict(row)).get("slot")
        own = schedule.to_wall(datetime.fromtimestamp(slot, timezone.utc)) if slot else following
        anchor = own or schedule.to_wall(schedule.parse_wall(row["anchor_local"]).replace(tzinfo=zone))
        conn.execute("UPDATE reminders SET anchor_local = ?, next_local = ?, tz = ?, updated_at = ? WHERE id = ?",
                     (schedule.format_wall(anchor), schedule.format_wall(following) if following else None, schedule.TZ_NAME,
                      now.timestamp(), row["id"]))
        return conn.execute("SELECT * FROM reminders WHERE id = ?", (row["id"],)).fetchone()

    def version(self):
        """Changes when another process has written to the file."""
        return self.conn.execute("PRAGMA data_version").fetchone()[0]

    def runs(self, since, limit=500):
        """What came due since then, newest first, each with what it was."""
        rows = self.conn.execute(
            "SELECT d.*, r.text, r.kind, r.recurrence, r.options FROM deliveries d JOIN reminders r ON r.id = d.reminder_id"
            " WHERE d.claimed_at >= ? AND d.status != 'cancelled' AND COALESCE(r.source, '') != ?"
            " ORDER BY d.claimed_at DESC, d.id DESC LIMIT ?", (since, HIDDEN, int(limit)))
        return [dict(row) for row in rows]

    def last_delivery(self, reminder_id):
        row = self.conn.execute(
            "SELECT * FROM deliveries WHERE reminder_id = ? ORDER BY due_at DESC LIMIT 1", (int(reminder_id),)
        ).fetchone()
        return dict(row) if row else None

    # Scheduler side

    def claim_due(self, now):
        """Claim every occurrence that has come due and move each reminder on.

        A reminder whose time passed several times while nothing was running
        (a recurring one while the Pi was down) is claimed once, for its most
        recent missed occurrence, with the earlier ones counted in missed.
        Returns the new delivery ids.
        """
        stamp = now.timestamp()
        claimed = []
        ids = [row[0] for row in self.conn.execute(
            "SELECT id FROM reminders WHERE status = 'active' AND next_due <= ? ORDER BY next_due, id", (stamp,)
        )]
        for reminder_id in ids:
            try:
                claimed += self._claim_one(reminder_id, now)
            except Exception as error:
                # One broken row must not hold up every other reminder.
                log.exception("reminder %s could not be claimed; marking it broken", reminder_id)
                with self.transaction() as conn:
                    conn.execute(
                        "UPDATE reminders SET status = 'broken', next_due = NULL, updated_at = ? WHERE id = ?",
                        (stamp, reminder_id),
                    )
                    conn.execute(
                        "INSERT OR IGNORE INTO deliveries (reminder_id, due_local, due_at, claimed_at, status, next_attempt_at, last_error)"
                        " VALUES (?, '', ?, ?, 'failed', ?, ?)",
                        (reminder_id, stamp, stamp, stamp, f"claim failed: {error}"[:500]),
                    )
        return claimed

    def _claim_one(self, reminder_id, now):
        stamp = now.timestamp()
        claimed = []
        with self.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM reminders WHERE id = ? AND status = 'active' AND next_due <= ?", (reminder_id, stamp)
            ).fetchone()
            if row is not None:
                row = self._in_his_zone(conn, row, now)
                anchor = schedule.parse_wall(row["anchor_local"])
                due = schedule.parse_wall(row["next_local"])
                due_instant = datetime.fromtimestamp(row["next_due"], timezone.utc)
                missed, latest = schedule.occurrences_between(anchor, row["recurrence"], due_instant, now)
                if missed:
                    due = latest
                    due_instant = schedule.to_utc(latest)
                if row["kind"] != "remind":
                    missed += self._replace_waiting(conn, row["id"])
                else:
                    self._replace_waiting(conn, row["id"], held=1)
                cur = conn.execute(
                    "INSERT OR IGNORE INTO deliveries (reminder_id, due_local, due_at, missed, claimed_at, status, next_attempt_at, plan)"
                    " VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)",
                    (row["id"], schedule.format_wall(due), due_instant.timestamp(), missed, stamp, stamp, "" if missed else row["plan"]),
                )
                if cur.rowcount:
                    claimed.append(cur.lastrowid)
                following = schedule.next_after(anchor, row["recurrence"], datetime.fromtimestamp(self._passed_by(row, stamp), timezone.utc))
                if following is None:
                    conn.execute(
                        "UPDATE reminders SET status = 'done', next_local = NULL, next_due = NULL, plan = '', updated_at = ? WHERE id = ?",
                        (stamp, row["id"]),
                    )
                else:
                    conn.execute(
                        "UPDATE reminders SET next_local = ?, next_due = ?, plan = '', updated_at = ? WHERE id = ?",
                        (schedule.format_wall(following), schedule.epoch(following), stamp, row["id"]),
                    )
        return claimed

    @staticmethod
    def _replace_waiting(conn, reminder_id, held=0):
        """The hub was away for a while: only the latest run of a series is made, never one for each time that
        passed. Lets the earlier ones that never went out go, and returns how many times that was. held: only those the hub
        held, such as a reminder that waited until he was home and now comes round again."""
        waiting = conn.execute("SELECT id, missed FROM deliveries WHERE reminder_id = ? AND status = 'pending' AND held >= ?",
                               (reminder_id, held)).fetchall()
        conn.executemany("UPDATE deliveries SET status = 'dropped', last_error = ? WHERE id = ?", [(REPLACED, row["id"]) for row in waiting])
        return sum(1 + int(row["missed"]) for row in waiting)

    def recover(self):
        """After a crash, an attempt left in sending has an unknown outcome. Retry it.

        Returns how many were reset. See the README for why this errs towards a
        repeat over a silent loss.
        """
        with self.transaction() as conn:
            cur = conn.execute("UPDATE deliveries SET status = 'pending' WHERE status = 'sending'")
        return cur.rowcount

    _DELIVERY = ("SELECT d.*, r.text, r.recurrence, r.anchor_local, r.next_local, r.status AS reminder_status, r.kind, r.source,"
                 " r.home_only, r.options, r.conditions, r.purpose FROM deliveries d JOIN reminders r ON r.id = d.reminder_id WHERE d.status = 'pending'")

    def ready(self, now):
        rows = self.conn.execute(f"{self._DELIVERY} AND d.next_attempt_at <= ? ORDER BY d.due_at, d.id", (now.timestamp(),))
        return [dict(row) for row in rows]

    def pending(self, delivery_id):
        """One delivery as it is this moment, or None when it no longer waits."""
        row = self.conn.execute(f"{self._DELIVERY} AND d.id = ?", (delivery_id,)).fetchone()
        return dict(row) if row else None

    def begin_attempt(self, delivery_id, now):
        """Mark one attempt as in flight. False if the delivery is no longer pending."""
        with self.transaction() as conn:
            cur = conn.execute(
                "UPDATE deliveries SET status = 'sending', attempts = attempts + 1 WHERE id = ? AND status = 'pending'",
                (delivery_id,),
            )
        return cur.rowcount == 1

    def mark_sent(self, delivery_id, now, message, late, message_id=None, stale=False):
        """stale: what went out is only the word that it did not run."""
        with self.transaction() as conn:
            conn.execute(
                "UPDATE deliveries SET status = 'sent', sent_at = ?, message = ?, late = ?, telegram_message_id = ?, last_error = NULL, stale = ?"
                " WHERE id = ?",
                (now.timestamp(), message, int(bool(late)), message_id, int(bool(stale)), delivery_id),
            )

    def mark_retry(self, delivery_id, error, next_attempt_at):
        with self.transaction() as conn:
            conn.execute(
                "UPDATE deliveries SET status = 'pending', last_error = ?, next_attempt_at = ? WHERE id = ? AND status = 'sending'",
                (str(error)[:500], next_attempt_at, delivery_id),
            )

    def mark_held(self, delivery_id, why, next_attempt_at, now, thinking=False, elsewhere=False):
        """He is not known to be home. Tried again later, or at once when it may come wherever he is by now. thinking: the
        hub is still judging it, which has nothing to do with where he is. elsewhere: the hub said that he cannot do it where he is."""
        with self.transaction() as conn:
            conn.execute(
                "UPDATE deliveries SET status = 'pending', held = MAX(held, ?), last_error = ?, next_attempt_at = CASE WHEN"
                " (? OR (SELECT home_only FROM reminders WHERE id = reminder_id)) THEN ? ELSE ? END WHERE id = ? AND status = 'sending'",
                (ELSEWHERE if elsewhere else HELD, str(why)[:500], int(thinking), next_attempt_at, now.timestamp(), delivery_id),
            )

    def mark_dropped(self, delivery_id, why=None):
        """A condition did not hold in time. Nothing was said, and nothing will be."""
        with self.transaction() as conn:
            conn.execute("UPDATE deliveries SET status = 'dropped', last_error = COALESCE(?, last_error) WHERE id = ? AND status IN ('pending', 'sending')",
                         (why, delivery_id))

    def mark_failed(self, delivery_id, error):
        with self.transaction() as conn:
            conn.execute(
                "UPDATE deliveries SET status = 'failed', last_error = ? WHERE id = ? AND status = 'sending'",
                (str(error)[:500], delivery_id),
            )

    def next_wakeup(self):
        """Earliest epoch at which something needs doing, or None."""
        row = self.conn.execute(
            "SELECT MIN(t) FROM ("
            " SELECT MIN(next_due) AS t FROM reminders WHERE status = 'active'"
            " UNION ALL SELECT MIN(next_attempt_at) FROM deliveries WHERE status = 'pending')"
        ).fetchone()
        return row[0]

    def deliveries(self, reminder_id=None):
        if reminder_id is None:
            rows = self.conn.execute("SELECT * FROM deliveries ORDER BY id")
        else:
            rows = self.conn.execute("SELECT * FROM deliveries WHERE reminder_id = ? ORDER BY id", (int(reminder_id),))
        return [dict(row) for row in rows]


def now_utc():
    return datetime.fromtimestamp(time.time(), timezone.utc)
