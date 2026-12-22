"""What the watch and the phone report, as stored."""

import json
import time

from ... import db

TABLES = """
CREATE TABLE IF NOT EXISTS activity (
    day TEXT PRIMARY KEY,
    report TEXT NOT NULL,
    received REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS health_records (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    start REAL NOT NULL,
    "end" REAL NOT NULL,
    off INTEGER,
    origin TEXT,
    data TEXT NOT NULL DEFAULT '{}',
    received REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS health_records_kind ON health_records (kind, start);
"""


def put_activity(day, report, received=None, keep_days=60):
    received = time.time() if received is None else received
    with db.write() as conn:
        conn.execute(
            "INSERT INTO activity (day, report, received) VALUES (?, ?, ?) "
            "ON CONFLICT(day) DO UPDATE SET report = excluded.report, received = excluded.received",
            (day, json.dumps(report), received),
        )
        conn.execute("DELETE FROM activity WHERE received < ?", (received - keep_days * 86400,))


def activity(day=None):
    sql = "SELECT day, report, received FROM activity"
    args = ()
    if day is not None:
        sql += " WHERE day = ?"
        args = (day,)
    sql += " ORDER BY day DESC, received DESC LIMIT 1"
    with db.read() as conn:
        row = conn.execute(sql, args).fetchone()
    if row is None:
        return None
    try:
        report = json.loads(row[1])
    except ValueError:
        report = {}
    return {"day": row[0], "report": report if isinstance(report, dict) else {}, "received": row[2]}


HEALTH_COLUMNS = 'id, kind, start, "end", off, origin, data, received'


def _health(row):
    record = dict(row)
    try:
        data = json.loads(record["data"]) if record["data"] else {}
    except ValueError:
        data = {}
    record["data"] = data if isinstance(data, dict) else {}
    return record


TOTALS_KEPT = 1000
TOTALS_REACH_S = 2 * 86400
_totals = {}
_totals_seen = None


def _fresh_totals(conn):
    """Drops every kept sum once another process has written to the database, the hub's tools run in their own,
    or once another database was opened."""
    global _totals_seen
    seen = conn, conn.execute("PRAGMA data_version").fetchone()[0]
    if seen != _totals_seen:
        _totals.clear()
        _totals_seen = seen


def forget():
    """Drops every kept sum: a mirror got rows from the main hub past the functions here."""
    _totals.clear()


def _forget_totals(kind, start, end):
    """Drops the kept sums a record of this kind from start to end counts in."""
    for key in [k for k in _totals if k[0] == kind and k[2] < end and k[3] > start]:
        del _totals[key]


def put_health_records(records, deleted=(), received=None, keep_days=400):
    """Upserts records by id and deletes ids across every kind; prunes what ended over keep_days ago."""
    received = time.time() if received is None else received
    removed = 0
    cutoff = received - keep_days * 86400
    with db.write() as conn:
        for record_id in (*deleted, *(r["id"] for r in records)):
            old = conn.execute('SELECT kind, start, "end" FROM health_records WHERE id = ?', (record_id,)).fetchone()
            if old:
                _forget_totals(*old)
        for r in records:
            _forget_totals(r["kind"], r["start"], r["end"])
        for key in [k for k in _totals if k[2] < cutoff + TOTALS_REACH_S]:
            del _totals[key]
        for record_id in deleted:
            removed += conn.execute("DELETE FROM health_records WHERE id = ?", (record_id,)).rowcount
        for r in records:
            conn.execute(
                'INSERT INTO health_records (id, kind, start, "end", off, origin, data, received) VALUES (?, ?, ?, ?, ?, ?, ?, ?) '
                'ON CONFLICT(id) DO UPDATE SET kind = excluded.kind, start = excluded.start, "end" = excluded."end", '
                "off = excluded.off, origin = excluded.origin, data = excluded.data, received = excluded.received",
                (r["id"], r["kind"], r["start"], r["end"], r.get("off"), r.get("origin"), json.dumps(r.get("data") or {}), received),
            )
        conn.execute('DELETE FROM health_records WHERE "end" < ?', (cutoff,))
    return len(records), removed


def health_records(kinds=None, since=None, until=None, limit=None):
    """Records that overlap since..until, newest start first."""
    sql = f"SELECT {HEALTH_COLUMNS} FROM health_records"
    where, args = [], []
    if kinds:
        kinds = list(kinds)
        where.append(f"kind IN ({', '.join('?' * len(kinds))})")
        args.extend(kinds)
    if since is not None:
        where.append('"end" >= ?')
        args.append(since)
    if until is not None:
        where.append("start <= ?")
        args.append(until)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY start DESC, id"
    if limit is not None:
        sql += " LIMIT ?"
        args.append(int(limit))
    with db.read() as conn:
        rows = conn.execute(sql, args).fetchall()
    return [_health(row) for row in rows]


def health_totals(kind, field, since, until):
    """Per app, what its records of one kind add up to between since and until: {origin, total, seconds, until},
    where seconds is how much of that time they cover. A record that crosses an edge counts for the part
    inside, and where one app's records overlap the total is scaled down to the time they cover once.
    Records longer than two days are left out. A finished stretch is kept in memory until a record in it changes."""
    key = (kind, field, since, until)
    with db.write() as conn:
        _fresh_totals(conn)
        if key in _totals:
            return [dict(row) for row in _totals[key]]
        rows = conn.execute(
            "WITH part AS (SELECT COALESCE(origin, '') AS origin, MAX(start, :since) AS a, MIN(\"end\", :until) AS b, "
            "json_extract(data, :field) AS value, \"end\" - start AS length FROM health_records WHERE kind = :kind AND start < :until AND start >= :since - 172800 "
            """AND "end" > :since AND "end" > start AND json_type(data, :field) IN ('integer', 'real')), """
            "reach AS (SELECT *, COALESCE(MAX(b) OVER (PARTITION BY origin ORDER BY a, b "
            "ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), a) AS so_far FROM part) "
            "SELECT origin, SUM(MAX(0, b - MAX(a, so_far))) AS seconds, MAX(b) AS until, "
            "SUM(value * (b - a) / length) * SUM(MAX(0, b - MAX(a, so_far))) / SUM(b - a) AS total FROM reach GROUP BY origin",
            {"kind": kind, "field": f"$.{field}", "since": since, "until": until},
        ).fetchall()
        if until < time.time() - 60:
            if len(_totals) >= TOTALS_KEPT:
                _totals.clear()
            _totals[key] = [dict(row) for row in rows]
    return [dict(row) for row in rows]


def health_kinds():
    """Per kind with data: how many records, the newest end, and when the phone last sent one."""
    with db.read() as conn:
        rows = conn.execute(
            'SELECT kind, COUNT(*) AS count, MAX("end") AS newest, MAX(received) AS received '
            "FROM health_records GROUP BY kind"
        ).fetchall()
    return {row["kind"]: {"count": row["count"], "newest": row["newest"], "received": row["received"]} for row in rows}
