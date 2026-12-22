"""What was asked for and what it cost. The row is written before the provider is called, so a restart in between loses
neither the job nor the money, and the daily cap holds for two calls at once."""

import json
import secrets
import time

from ... import db

TABLES = """
CREATE TABLE IF NOT EXISTS pictures_jobs (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    state TEXT NOT NULL,
    model TEXT NOT NULL,
    title TEXT NOT NULL,
    asked TEXT NOT NULL,
    expected REAL NOT NULL,
    cost REAL,
    remote TEXT NOT NULL DEFAULT '',
    problem TEXT NOT NULL DEFAULT '',
    artifact TEXT NOT NULL DEFAULT '',
    version INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL,
    ended REAL
);
CREATE INDEX IF NOT EXISTS pictures_jobs_created ON pictures_jobs (created);
CREATE INDEX IF NOT EXISTS pictures_jobs_state ON pictures_jobs (state);
"""
# running: under way. done: it is there. failed: nothing was made and nothing is owed. lost: nobody knows whether it was
# made, or it was made and not kept, so it counts at what it was to cost until the provider says otherwise.
RUNNING, DONE, FAILED, LOST = "running", "done", "failed", "lost"


class OverCap(Exception):
    def __init__(self, spent):
        super().__init__("over the cap")
        self.spent = spent


def midnight(now):
    day = time.localtime(now)
    return time.mktime((day.tm_year, day.tm_mon, day.tm_mday, 0, 0, 0, 0, 0, -1))


def _spent(conn, now):
    return float(conn.execute("SELECT coalesce(sum(coalesce(cost, expected)), 0) FROM pictures_jobs WHERE created >= ?", (midnight(now),)).fetchone()[0])


def spent(now=None):
    """Dollars used today, what still runs counted at its price."""
    with db.read() as conn:
        return _spent(conn, time.time() if now is None else now)


def begin(kind, model, title, asked, expected, cap, now=None):
    """Sets the money aside and returns the job's id. Raises OverCap when the day has no room for it."""
    now = time.time() if now is None else now
    job = secrets.token_hex(8)
    with db.transaction() as conn:
        used = _spent(conn, now)
        if used + expected > cap + 1e-9:
            raise OverCap(used)
        conn.execute("INSERT INTO pictures_jobs (id, kind, state, model, title, asked, expected, created) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (job, kind, RUNNING, model, title, json.dumps(asked, ensure_ascii=False), expected, now))
    return job


def note(job, **fields):
    with db.write() as conn:
        conn.execute(f"UPDATE pictures_jobs SET {', '.join(f'{name} = ?' for name in fields)} WHERE id = ?", (*fields.values(), job))


def end(job, state, cost=None, problem="", artifact="", version=0, now=None):
    note(job, state=state, cost=0.0 if state == FAILED and cost is None else cost, problem=str(problem or "")[:300], artifact=artifact, version=version,
         ended=time.time() if now is None else now)


def _row(row):
    return {**dict(row), "asked": json.loads(row["asked"])}


def running(kind):
    with db.read() as conn:
        return [_row(row) for row in conn.execute("SELECT * FROM pictures_jobs WHERE state = ? AND kind = ? ORDER BY created", (RUNNING, kind))]


def recent(limit=12):
    with db.read() as conn:
        rows = conn.execute("SELECT id, kind, state, model, title, expected, cost, problem, artifact, version, created FROM pictures_jobs"
                            " ORDER BY created DESC LIMIT ?", (limit,)).fetchall()
    return [dict(row) for row in rows]
