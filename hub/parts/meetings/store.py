"""The meetings: what he said yes to, when, how far one got, and the notes that came of it. `run` is the run of the hub that sits in it, and `told` is
when he heard how it went."""

import json
import secrets
import time

from ... import db

TABLES = """
CREATE TABLE IF NOT EXISTS online_meetings (
    id TEXT PRIMARY KEY,
    state TEXT NOT NULL,
    link TEXT NOT NULL,
    service TEXT NOT NULL,
    title TEXT NOT NULL,
    asked TEXT NOT NULL,
    at REAL NOT NULL,
    dialogue TEXT NOT NULL DEFAULT '',
    artifact TEXT NOT NULL DEFAULT '',
    people TEXT NOT NULL DEFAULT '[]',
    problem TEXT NOT NULL DEFAULT '',
    result TEXT NOT NULL DEFAULT '',
    run TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL,
    joined REAL,
    ended REAL,
    told REAL
);
CREATE INDEX IF NOT EXISTS online_meetings_created ON online_meetings (created);
CREATE INDEX IF NOT EXISTS online_meetings_state ON online_meetings (state);
"""
COMING, JOINING, THERE, DONE, FAILED, CALLED_OFF = "coming", "joining", "there", "done", "failed", "called off"
OPEN = (COMING, JOINING, THERE)
COMING_MOST = 50
RUN = secrets.token_hex(8)


class Twice(Exception):
    """He already sits in that one, or will."""


class Full(Exception):
    pass


def begin(link, service, title, asked, at, now=None):
    now, meeting = time.time() if now is None else now, secrets.token_hex(8)
    with db.transaction() as conn:
        waiting = conn.execute("SELECT link, at FROM online_meetings WHERE state IN (?, ?, ?)", OPEN).fetchall()
        if any(row["link"] == link and abs(row["at"] - at) < 3600 for row in waiting):
            raise Twice()
        if len(waiting) >= COMING_MOST:
            raise Full()
        conn.execute("INSERT INTO online_meetings (id, state, link, service, title, asked, at, created) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (meeting, COMING, link, service, title, json.dumps(asked, ensure_ascii=False), at, now))
    return meeting


def note(meeting, **fields):
    with db.write() as conn:
        conn.execute(f"UPDATE online_meetings SET {', '.join(f'{name} = ?' for name in fields)} WHERE id = ?", (*fields.values(), meeting))


def move(meeting, asked, at):
    """Gives one that has not begun another time, or calls it off when he already sits in that meeting around then, or will."""
    with db.transaction() as conn:
        row = conn.execute("SELECT link FROM online_meetings WHERE id = ? AND state = ?", (meeting, COMING)).fetchone()
        others = conn.execute("SELECT at FROM online_meetings WHERE id != ? AND link = ? AND state IN (?, ?, ?)", (meeting, row["link"], *OPEN)).fetchall() if row else []
        if any(abs(other["at"] - at) < 3600 for other in others):
            return conn.execute("UPDATE online_meetings SET state = ?, ended = ? WHERE id = ?", (CALLED_OFF, time.time(), meeting)).rowcount > 0
        return conn.execute("UPDATE online_meetings SET asked = ?, at = ? WHERE id = ? AND state = ?", (json.dumps(asked, ensure_ascii=False), at, meeting, COMING)).rowcount > 0


def call_off(meeting, now=None):
    """Takes one out that has not begun. False when it has, or when there is none."""
    with db.write() as conn:
        return conn.execute("UPDATE online_meetings SET state = ?, ended = ? WHERE id = ? AND state = ?",
                            (CALLED_OFF, time.time() if now is None else now, meeting, COMING)).rowcount > 0


def take(meeting):
    """Marks one as begun. False when he called it off first."""
    with db.write() as conn:
        return conn.execute("UPDATE online_meetings SET state = ?, run = ? WHERE id = ? AND state = ?", (JOINING, RUN, meeting, COMING)).rowcount > 0


def shaped(row):
    return {**dict(row), "asked": json.loads(row["asked"]), "people": json.loads(row["people"])}


def get(meeting):
    with db.read() as conn:
        row = conn.execute("SELECT * FROM online_meetings WHERE id = ?", (meeting,)).fetchone()
    return shaped(row) if row else None


def in_state(*states):
    with db.read() as conn:
        return [shaped(row) for row in conn.execute(f"SELECT * FROM online_meetings WHERE state IN ({', '.join('?' * len(states))}) ORDER BY at", states)]


def there():
    """Whether he sits in one or is on his way in."""
    return bool(in_state(JOINING, THERE))


def begins_within(seconds):
    return any(row["at"] < time.time() + seconds for row in in_state(COMING))


def without_people():
    """Takes the names away from the ones whose words are gone. True when there were any."""
    with db.write() as conn:
        return conn.execute("UPDATE online_meetings SET people = '[]' WHERE people != '[]' AND dialogue IN (SELECT id FROM dialogues WHERE kept = 0)").rowcount > 0


def untold(since):
    """The ones that ended after `since`, and nobody has told him yet what came of them."""
    with db.read() as conn:
        return [shaped(row) for row in conn.execute("SELECT * FROM online_meetings WHERE state IN (?, ?) AND told IS NULL AND ended > ? ORDER BY ended", (DONE, FAILED, since))]


def recent(limit=20):
    with db.read() as conn:
        return [shaped(row) for row in conn.execute("SELECT * FROM online_meetings WHERE state IN (?, ?) ORDER BY at DESC LIMIT ?", (DONE, FAILED, limit))]
