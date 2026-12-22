"""The study plans and the calendar as stored."""

import contextlib
import json
import time

from ... import db

TABLES = """
CREATE TABLE IF NOT EXISTS study_plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    is_real INTEGER NOT NULL DEFAULT 0,
    data TEXT NOT NULL,
    created REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS study_plans_real ON study_plans (is_real) WHERE is_real = 1;
CREATE TABLE IF NOT EXISTS calendar_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    day TEXT NOT NULL,
    until TEXT NOT NULL DEFAULT '',
    at TEXT NOT NULL DEFAULT '',
    ref TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    unconfirmed INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS calendar_entries_day ON calendar_entries (day);
"""


def _study_rows(conn):
    rows = conn.execute("SELECT * FROM study_plans ORDER BY is_real DESC, id ASC").fetchall()
    return [dict(row, data=json.loads(row["data"])) for row in rows]


def study_plans():
    """The real study plan first, then the what-ifs, oldest first."""
    with db.read() as conn:
        return _study_rows(conn)


class _StudyStore:
    def __init__(self, conn):
        self.conn = conn

    def rows(self):
        return _study_rows(self.conn)

    def put_real(self, name, data):
        now = time.time()
        done = self.conn.execute("UPDATE study_plans SET name = ?, data = ?, updated = ? WHERE is_real = 1", (name, json.dumps(data), now))
        if not done.rowcount:
            self.conn.execute("INSERT INTO study_plans (name, is_real, data, created, updated) VALUES (?, 1, ?, ?, ?)", (name, json.dumps(data), now, now))

    def add(self, name, data):
        now = time.time()
        self.conn.execute("INSERT INTO study_plans (name, is_real, data, created, updated) VALUES (?, 0, ?, ?, ?)", (name, json.dumps(data), now, now))

    def put(self, plan_id, name, data):
        self.conn.execute("UPDATE study_plans SET name = ?, data = ?, updated = ? WHERE id = ? AND is_real = 0", (name, json.dumps(data), time.time(), plan_id))

    def drop(self, plan_id):
        self.conn.execute("DELETE FROM study_plans WHERE id = ? AND is_real = 0", (plan_id,))


@contextlib.contextmanager
def study_edit():
    """Reads and writes the study plans as one step, also against the hub's other processes: it is
    stored whole when the block ends, and not at all when the block raises."""
    with db.transaction() as conn:
        yield _StudyStore(conn)


ENTRY_COLUMNS = ("kind", "title", "day", "until", "at", "ref", "note", "unconfirmed", "created", "updated")


def _entry(row):
    return dict(row, unconfirmed=bool(row["unconfirmed"])) if row else None


def put_calendar_entry(entry, entry_id=None):
    """Writes one calendar entry, over the one with entry_id when given. Returns its id."""
    values = [entry[name] for name in ENTRY_COLUMNS]
    with db.write() as conn:
        if entry_id is None:
            cur = conn.execute("INSERT INTO calendar_entries (%s) VALUES (%s)" % (", ".join(ENTRY_COLUMNS), ", ".join("?" * len(values))), values)
            entry_id = cur.lastrowid
        else:
            conn.execute("UPDATE calendar_entries SET %s WHERE id = ?" % ", ".join(f"{name} = ?" for name in ENTRY_COLUMNS), values + [entry_id])
    return entry_id


def calendar_entry(entry_id):
    with db.read() as conn:
        return _entry(conn.execute("SELECT * FROM calendar_entries WHERE id = ?", (entry_id,)).fetchone())


def calendar_entries(first=None, last=None, kind=None):
    """Calendar entries by day and time, those touching first to last (ISO dates) when given."""
    where, args = [], []
    if first:
        where.append("MAX(day, until) >= ?")
        args.append(first)
    if last:
        where.append("day <= ?")
        args.append(last)
    if kind:
        where.append("kind = ?")
        args.append(kind)
    sql = "SELECT * FROM calendar_entries" + (" WHERE " + " AND ".join(where) if where else "")
    with db.read() as conn:
        return [_entry(row) for row in conn.execute(sql + " ORDER BY day, at, id", args).fetchall()]


def remove_calendar_entry(entry_id):
    with db.write() as conn:
        cur = conn.execute("DELETE FROM calendar_entries WHERE id = ?", (entry_id,))
        return cur.rowcount > 0
