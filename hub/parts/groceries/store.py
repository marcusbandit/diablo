"""The shopping list as stored."""

import time

from ... import db

TABLES = """
CREATE TABLE IF NOT EXISTS groceries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT,
    key TEXT,
    state TEXT,
    added REAL,
    bought REAL,
    ended REAL,
    source TEXT
);
CREATE INDEX IF NOT EXISTS groceries_state ON groceries (state, key);
"""

GROCERY_FIELDS = ("state", "bought", "ended", "name")


def add_grocery(name, key, source, now=None):
    """Puts one item on the list in a single step, so two adds at once never list it twice."""
    with db.write() as conn:
        row = conn.execute(
            "SELECT id, name, state FROM groceries WHERE key = ? AND state IN ('need', 'got') ORDER BY id DESC LIMIT 1",
            (key,),
        ).fetchone()
        if row is not None and row["state"] == "need":
            return "already", row["name"]
        if row is not None:
            conn.execute("UPDATE groceries SET state = 'need', bought = NULL WHERE id = ?", (row["id"],))
            return "reopened", row["name"]
        conn.execute(
            "INSERT INTO groceries (name, key, state, added, source) VALUES (?, ?, 'need', ?, ?)",
            (name, key, time.time() if now is None else now, source),
        )
        return "added", name


def groceries(states=None, since=None):
    sql = "SELECT id, name, key, state, added, bought, ended, source FROM groceries"
    where, args = [], []
    if states:
        where.append("state IN (%s)" % ",".join("?" * len(states)))
        args.extend(states)
    if since is not None:
        where.append("COALESCE(bought, added) >= ?")
        args.append(since)
    if where:
        sql += " WHERE " + " AND ".join(where)
    with db.read() as conn:
        rows = conn.execute(sql + " ORDER BY id ASC", args).fetchall()
    return [dict(row) for row in rows]


def grocery(item_id):
    with db.read() as conn:
        row = conn.execute(
            "SELECT id, name, key, state, added, bought, ended, source FROM groceries WHERE id = ?", (item_id,),
        ).fetchone()
    return dict(row) if row else None


def set_grocery(item_id, **fields):
    names = [name for name in fields if name in GROCERY_FIELDS]
    if not names:
        return
    with db.write() as conn:
        conn.execute(
            "UPDATE groceries SET %s WHERE id = ?" % ", ".join(f"{name} = ?" for name in names),
            [fields[name] for name in names] + [item_id],
        )
