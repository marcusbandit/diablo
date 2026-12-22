"""The T3 threads being watched, as stored."""

import time

from ... import db, doors, questions

TABLES = """
CREATE TABLE IF NOT EXISTS t3_watches (
    thread_id TEXT PRIMARY KEY,
    env TEXT,
    title TEXT,
    conv TEXT,
    state TEXT,
    created REAL,
    checked REAL
);
"""


def add_watch(thread_id, env, title, conv):
    """What comes of it is told in the conversation it was started from. One started in a room with several assistants reports in the
    main conversation, where whoever hears of it has the whole of it."""
    conv = questions.MAIN if doors.room(conv) else conv
    with db.write() as conn:
        conn.execute(
            "INSERT INTO t3_watches (thread_id, env, title, conv, state, created, checked)"
            " VALUES (?, ?, ?, ?, 'open', ?, 0)"
            " ON CONFLICT(thread_id) DO UPDATE SET env = excluded.env,"
            " title = CASE WHEN excluded.title = '' THEN t3_watches.title ELSE excluded.title END,"
            " conv = excluded.conv, state = 'open', created = excluded.created",
            (thread_id, env, title, conv, time.time()),
        )


def open_watches():
    with db.read() as conn:
        rows = conn.execute(
            "SELECT thread_id, env, title, conv, state, created, checked FROM t3_watches"
            " WHERE state IN ('open', 'asking') ORDER BY created ASC"
        ).fetchall()
    return [dict(row) for row in rows]


def recent_watches(since):
    with db.read() as conn:
        rows = conn.execute(
            "SELECT thread_id, env, title, conv, state, created, checked FROM t3_watches"
            " WHERE created >= ? OR state IN ('open', 'asking') ORDER BY created DESC",
            (since,),
        ).fetchall()
    return [dict(row) for row in rows]


def watch_is_open(thread_id):
    with db.read() as conn:
        row = conn.execute("SELECT 1 FROM t3_watches WHERE thread_id = ? AND state IN ('open', 'asking')",
                            (thread_id,)).fetchone()
    return row is not None


def get_watch(thread_id):
    with db.read() as conn:
        row = conn.execute("SELECT thread_id, env, title, conv, state, created, checked FROM t3_watches"
                            " WHERE thread_id = ?", (thread_id,)).fetchone()
    return dict(row) if row else None


def watches_in(*states):
    """Every watch in one of these states, however old, newest first."""
    with db.read() as conn:
        rows = conn.execute(
            "SELECT thread_id, env, title, conv, state, created, checked FROM t3_watches"
            f" WHERE state IN ({', '.join('?' * len(states))}) ORDER BY created DESC", states).fetchall()
    return [dict(row) for row in rows]


def set_watch(thread_id, state, created=None):
    """Whether the watch took the state. With created, only while it is still that same watch: a thread
    watched again meanwhile keeps its fresh one."""
    query, args = "UPDATE t3_watches SET state = ?, checked = ? WHERE thread_id = ?", [state, time.time(), thread_id]
    if created is not None:
        query += " AND created = ?"
        args.append(created)
    with db.write() as conn:
        done = conn.execute(query, args).rowcount
    return done > 0
