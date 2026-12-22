"""The meal log and the creatine doses as stored, and which meals went to or came from other health apps."""

import json
import time

from ... import db

TABLES = """
CREATE TABLE IF NOT EXISTS meals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    text TEXT NOT NULL,
    kcal INTEGER,
    detail TEXT,
    source TEXT,
    created REAL
);
CREATE INDEX IF NOT EXISTS meals_ts ON meals (ts);
CREATE TABLE IF NOT EXISTS creatine_doses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day TEXT NOT NULL,
    ts REAL NOT NULL,
    ml REAL NOT NULL,
    meal_id INTEGER,
    source TEXT,
    estimated INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS creatine_doses_day ON creatine_doses (day);
CREATE INDEX IF NOT EXISTS creatine_doses_meal ON creatine_doses (meal_id);
CREATE TABLE IF NOT EXISTS meal_out (
    meal_id INTEGER PRIMARY KEY,
    v INTEGER NOT NULL,
    hash TEXT NOT NULL,
    water INTEGER NOT NULL DEFAULT 0,
    gone INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS meal_out_v ON meal_out (v);
CREATE TABLE IF NOT EXISTS meal_in (
    record TEXT PRIMARY KEY,
    meal_id INTEGER,
    hash TEXT NOT NULL
);
"""

MEAL_COLUMNS = "id, ts, text, kcal, detail, source, created"


def meal_of(row):
    if row is None:
        return None
    meal = dict(row)
    try:
        meal["detail"] = json.loads(meal["detail"]) if meal["detail"] else {}
    except ValueError:
        meal["detail"] = {}
    return meal


def add_meal(ts, text, kcal, detail, source, created=None):
    with db.write() as conn:
        cur = conn.execute(
            "INSERT INTO meals (ts, text, kcal, detail, source, created) VALUES (?, ?, ?, ?, ?, ?)",
            (ts, text, kcal, json.dumps(detail or {}), source, time.time() if created is None else created),
        )
        return cur.lastrowid


def meal(meal_id):
    with db.read() as conn:
        row = conn.execute(f"SELECT {MEAL_COLUMNS} FROM meals WHERE id = ?", (meal_id,)).fetchone()
    return meal_of(row)


def meals(since=None, until=None, limit=None):
    sql = f"SELECT {MEAL_COLUMNS} FROM meals"
    where, args = [], []
    if since is not None:
        where.append("ts >= ?")
        args.append(since)
    if until is not None:
        where.append("ts <= ?")
        args.append(until)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY ts DESC, id DESC"
    if limit is not None:
        sql += " LIMIT ?"
        args.append(int(limit))
    with db.read() as conn:
        rows = conn.execute(sql, args).fetchall()
    return [meal_of(row) for row in rows]


def update_meal(meal_id, kcal, detail, text=None):
    with db.write() as conn:
        if text:
            cur = conn.execute("UPDATE meals SET kcal = ?, detail = ?, text = ? WHERE id = ?",
                                (kcal, json.dumps(detail or {}), text, meal_id))
        else:
            cur = conn.execute("UPDATE meals SET kcal = ?, detail = ? WHERE id = ?", (kcal, json.dumps(detail or {}), meal_id))
        return cur.rowcount > 0


def set_meal_kind(meal_id, kind, by, judged=None):
    """Sets what an entry is (meal, snack or drink) and who said so, in its detail. judged is the row the
    kind was judged from: when the entry changed since, nothing is written. The house tools run in a
    process of their own, so the write only lands on the detail that was read. False when nothing changed."""
    for _ in range(5):
        with db.write() as conn:
            row = conn.execute(f"SELECT {MEAL_COLUMNS} FROM meals WHERE id = ?", (meal_id,)).fetchone()
            found = meal_of(row)
            if found is None or judged is not None and found != judged:
                return False
            detail = dict(found["detail"], kind=kind, kind_by=by)
            cur = conn.execute("UPDATE meals SET detail = ? WHERE id = ? AND detail IS ?",
                                (json.dumps(detail), meal_id, row["detail"]))
            if cur.rowcount:
                return True
    return False


def meals_to_sort(limit):
    """The entries whose kind no model and no person has judged yet, newest first."""
    with db.read() as conn:
        rows = conn.execute(
            f"SELECT {MEAL_COLUMNS} FROM meals WHERE detail IS NULL OR (detail NOT LIKE '%\"kind_by\": \"model\"%' "
            "AND detail NOT LIKE '%\"kind_by\": \"him\"%' AND detail NOT LIKE '%\"kind_by\": \"health\"%') "
            "ORDER BY ts DESC LIMIT ?", (int(limit),)).fetchall()
    return [meal_of(row) for row in rows]


def remove_meal(meal_id):
    with db.write() as conn:
        cur = conn.execute("DELETE FROM meals WHERE id = ?", (meal_id,))
        if cur.rowcount:
            conn.execute("DELETE FROM creatine_doses WHERE meal_id = ?", (meal_id,))
        return cur.rowcount > 0


def set_creatine_doses(meal_id, day, ts, doses, source):
    """The creatine doses a logged meal holds, in ml each, replacing any it held before. An empty list
    leaves what is there alone."""
    if not doses:
        return
    with db.write() as conn:
        conn.execute("DELETE FROM creatine_doses WHERE meal_id = ?", (meal_id,))
        conn.executemany(
            "INSERT INTO creatine_doses (day, ts, ml, meal_id, source, estimated) VALUES (?, ?, ?, ?, ?, 0)",
            [(day, ts, ml, meal_id, source) for ml in doses])


def add_creatine_dose(day, ts, ml, source, estimated=False):
    with db.write() as conn:
        cur = conn.execute(
            "INSERT INTO creatine_doses (day, ts, ml, meal_id, source, estimated) VALUES (?, ?, ?, NULL, ?, ?)",
            (day, ts, ml, source, int(bool(estimated))))
        return cur.lastrowid


def creatine_doses_of(meal_id):
    with db.read() as conn:
        rows = conn.execute("SELECT id, day, ts, ml, meal_id, source, estimated FROM creatine_doses WHERE meal_id = ? "
                             "ORDER BY id", (meal_id,)).fetchall()
    return [dict(row, estimated=bool(row["estimated"])) for row in rows]


def creatine_doses(since_day=None, until_day=None):
    """The doses of the days from since_day to until_day (ISO dates, both included), oldest first."""
    sql, where, args = "SELECT id, day, ts, ml, meal_id, source, estimated FROM creatine_doses", [], []
    if since_day is not None:
        where.append("day >= ?")
        args.append(since_day)
    if until_day is not None:
        where.append("day <= ?")
        args.append(until_day)
    if where:
        sql += " WHERE " + " AND ".join(where)
    with db.read() as conn:
        rows = conn.execute(sql + " ORDER BY ts, id", args).fetchall()
    return [dict(row, estimated=bool(row["estimated"])) for row in rows]


def first_meal():
    """When the oldest entry on the log was eaten, or None with none."""
    with db.read() as conn:
        return conn.execute("SELECT MIN(ts) FROM meals").fetchone()[0]


def refresh_meal_out(describe, now):
    """Brings meal_out in line with the meal log: describe(meal) is (hash, holds water), or None for a meal
    that is not ours to send. A new, changed or removed meal gets the next version. Versions follow the
    clock in milliseconds and only go up, also after the database was put back from a copy."""
    with db.transaction() as conn:
        known = {row["meal_id"]: row for row in conn.execute("SELECT meal_id, v, hash, water, gone FROM meal_out")}
        top = max([int(now * 1000)] + [row["v"] for row in known.values()])
        seen = set()
        for row in conn.execute(f"SELECT {MEAL_COLUMNS} FROM meals ORDER BY ts, id").fetchall():
            said = describe(meal_of(row))
            if said is None:
                continue
            digest, water = said
            seen.add(row["id"])
            old = known.get(row["id"])
            if old is not None and old["hash"] == digest and not old["gone"]:
                continue
            top += 1
            conn.execute(
                "INSERT INTO meal_out (meal_id, v, hash, water, gone) VALUES (?, ?, ?, ?, 0) ON CONFLICT(meal_id) DO UPDATE "
                "SET v = excluded.v, hash = excluded.hash, water = MAX(water, excluded.water), gone = 0",
                (row["id"], top, digest, int(water)))
        for meal_id, old in known.items():
            if meal_id not in seen and not old["gone"]:
                top += 1
                conn.execute("UPDATE meal_out SET v = ?, gone = 1 WHERE meal_id = ?", (top, meal_id))


def meal_out(after, limit):
    """What changed past a version, oldest change first, each with the meal as it is now."""
    with db.read() as conn:
        rows = conn.execute("SELECT meal_id, v, hash, water, gone FROM meal_out WHERE v > ? ORDER BY v LIMIT ?",
                             (int(after), int(limit))).fetchall()
        return [dict(row, meal=meal_of(conn.execute(f"SELECT {MEAL_COLUMNS} FROM meals WHERE id = ?",
                                                   (row["meal_id"],)).fetchone())) for row in rows]


def meal_out_counts(cursor):
    with db.read() as conn:
        row = conn.execute(
            "SELECT COALESCE(SUM(gone = 0), 0) AS live, COALESCE(SUM(gone = 0 AND v <= ?), 0) AS written, "
            "COALESCE(SUM(v > ?), 0) AS waiting FROM meal_out", (int(cursor), int(cursor))).fetchone()
    return dict(row)


def import_meal(record, digest, build):
    """One nutrition record of another app as a meal. build(meal or None) gives the row to keep, or None to
    leave things as they are. A record whose meal he removed here stays away. True when the log changed."""
    with db.transaction() as conn:
        link = conn.execute("SELECT meal_id, hash FROM meal_in WHERE record = ?", (record,)).fetchone()
        if link is not None and link["hash"] == digest:
            return False
        meal_id = link["meal_id"] if link is not None else None
        row = None
        if meal_id is not None:
            row = meal_of(conn.execute(f"SELECT {MEAL_COLUMNS} FROM meals WHERE id = ?", (meal_id,)).fetchone())
        made = None if link is not None and row is None else build(row)
        if made is not None and row is not None:
            conn.execute("UPDATE meals SET ts = ?, text = ?, kcal = ?, detail = ? WHERE id = ?",
                          (made["ts"], made["text"], made["kcal"], json.dumps(made["detail"]), meal_id))
        elif made is not None:
            meal_id = conn.execute(
                "INSERT INTO meals (ts, text, kcal, detail, source, created) VALUES (?, ?, ?, ?, ?, ?)",
                (made["ts"], made["text"], made["kcal"], json.dumps(made["detail"]), made["source"], made["created"])).lastrowid
        conn.execute("INSERT INTO meal_in (record, meal_id, hash) VALUES (?, ?, ?) ON CONFLICT(record) DO UPDATE "
                      "SET meal_id = excluded.meal_id, hash = excluded.hash", (record, meal_id, digest))
        return made is not None


def drop_imported(record, keep):
    """A record deleted in the app it came from takes its meal along, unless keep(meal) gives the detail of
    one he changed here, which stays. True when the log changed."""
    with db.transaction() as conn:
        link = conn.execute("SELECT meal_id FROM meal_in WHERE record = ?", (record,)).fetchone()
        if link is None:
            return False
        conn.execute("DELETE FROM meal_in WHERE record = ?", (record,))
        row = meal_of(conn.execute(f"SELECT {MEAL_COLUMNS} FROM meals WHERE id = ?", (link["meal_id"],)).fetchone())
        if row is None:
            return False
        detail = keep(row)
        if detail is not None:
            conn.execute("UPDATE meals SET detail = ? WHERE id = ?", (json.dumps(detail), row["id"]))
        else:
            conn.execute("DELETE FROM meals WHERE id = ?", (row["id"],))
        return True
