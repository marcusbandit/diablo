"""What the hub keeps of standing orders. The runs stand in the history of scheduled work (hub/parts/reminders/schedules.py)."""

import json
import time

from ... import db

TABLES = """
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    text TEXT NOT NULL,
    kind TEXT NOT NULL,
    filters TEXT NOT NULL DEFAULT '{}',
    only_if TEXT NOT NULL DEFAULT '',
    look TEXT NOT NULL DEFAULT '{}',
    may TEXT NOT NULL DEFAULT '[]',
    cap INTEGER NOT NULL,
    options TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'active',
    newest TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'app',
    created REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS order_seen (
    order_id INTEGER NOT NULL,
    event TEXT NOT NULL,
    at REAL NOT NULL,
    PRIMARY KEY (order_id, event)
);
CREATE INDEX IF NOT EXISTS order_seen_at ON order_seen (order_id, at);
CREATE TABLE IF NOT EXISTS order_made (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL,
    run TEXT NOT NULL,
    tool TEXT NOT NULL,
    ref TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL,
    about TEXT NOT NULL DEFAULT '',
    at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS order_later (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL,
    run TEXT NOT NULL,
    what TEXT NOT NULL,
    data TEXT NOT NULL,
    at REAL NOT NULL,
    state TEXT NOT NULL DEFAULT 'held',
    question TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS order_looks (
    order_id INTEGER PRIMARY KEY,
    print TEXT NOT NULL DEFAULT '',
    ready INTEGER NOT NULL DEFAULT 0,
    next REAL NOT NULL DEFAULT 0,
    at REAL NOT NULL DEFAULT 0,
    day TEXT NOT NULL DEFAULT '',
    count INTEGER NOT NULL DEFAULT 0,
    fails INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT '',
    told REAL NOT NULL DEFAULT 0,
    shape TEXT NOT NULL DEFAULT '',
    good REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS order_hooks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    mark TEXT NOT NULL UNIQUE,
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS order_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    hook INTEGER NOT NULL,
    at REAL NOT NULL,
    state TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    mark TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS order_things (
    order_id INTEGER NOT NULL,
    thing TEXT NOT NULL,
    print TEXT NOT NULL,
    at REAL NOT NULL,
    PRIMARY KEY (order_id, thing)
);
"""

ACTIVE, PAUSED = "active", "paused"
JSON_COLUMNS = {"filters": {}, "look": {}, "may": [], "options": {}, "newest": None}
CHANGES = ("title", "text", "kind", "filters", "only_if", "look", "may", "cap", "options", "status", "newest")
SIGNED = 0
KEEP_S = 90 * 86400
AWAY_S = 30 * 86400
LOOK = {"print": "", "ready": 0, "next": 0.0, "at": 0.0, "day": "", "count": 0, "fails": 0, "error": "", "told": 0.0, "shape": "", "good": 0.0}


def _order(row):
    found = dict(row)
    for name, empty in JSON_COLUMNS.items():
        found[name] = json.loads(found[name]) if found[name] else empty
    return found


def _packed(fields):
    return {name: json.dumps(value, ensure_ascii=False) if name in JSON_COLUMNS else value for name, value in fields.items()}


def every():
    with db.read() as conn:
        return [_order(row) for row in conn.execute("SELECT * FROM orders ORDER BY status, created DESC")]


def get(number):
    with db.read() as conn:
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (number,)).fetchone()
    return _order(row) if row else None


def waiting_on(kind):
    with db.read() as conn:
        return [_order(row) for row in conn.execute("SELECT * FROM orders WHERE kind = ? AND status = ? ORDER BY id", (kind, ACTIVE))]


def add(**fields):
    now = time.time()
    fields = _packed({**fields, "created": now, "updated": now})
    with db.write() as conn:
        done = conn.execute(f"INSERT INTO orders ({', '.join(fields)}) VALUES ({', '.join('?' for _ in fields)})", tuple(fields.values()))
    return get(done.lastrowid)


def change(number, **fields):
    fields = _packed({**{name: fields[name] for name in CHANGES if name in fields}, "updated": time.time()})
    with db.write() as conn:
        conn.execute(f"UPDATE orders SET {', '.join(f'{name} = ?' for name in fields)} WHERE id = ?", (*fields.values(), number))
    return get(number)


def remove(number):
    with db.write() as conn:
        conn.execute("DELETE FROM orders WHERE id = ?", (number,))
        for table in ("order_seen", "order_later", "order_looks", "order_things"):
            conn.execute(f"DELETE FROM {table} WHERE order_id = ?", (number,))


def seen(number, event):
    with db.read() as conn:
        return conn.execute("SELECT 1 FROM order_seen WHERE order_id = ? AND event = ?", (number, event)).fetchone() is not None


def seen_since(number, since):
    with db.read() as conn:
        return conn.execute("SELECT count(*) FROM order_seen WHERE order_id = ? AND at >= ?", (number, since)).fetchone()[0]


def see(number, event):
    """Remembers an event. False when it was known."""
    with db.write() as conn:
        return conn.execute("INSERT OR IGNORE INTO order_seen (order_id, event, at) VALUES (?, ?, ?)", (number, event, time.time())).rowcount == 1


def forget(number, event):
    """Takes a see() back."""
    with db.write() as conn:
        conn.execute("DELETE FROM order_seen WHERE order_id = ? AND event = ?", (number, event))


def made(order, run, tool, event, ref=""):
    """Something an order did, with what others know it by, so nothing that comes of it starts an order again."""
    claim(order, run, tool, event, ref)


def claim(order, run, tool, event, ref):
    """Writes down that a run does this, before it does. False when it stands there already, so it happens once."""
    with db.write() as conn:
        return conn.execute(
            "INSERT INTO order_made (order_id, run, tool, ref, kind, about, at) SELECT ?, ?, ?, ?, ?, ?, ?"
            " WHERE NOT EXISTS (SELECT 1 FROM order_made WHERE run = ? AND tool = ? AND ref = ?)",
            (order["id"], run, tool, str(ref or ""), event["kind"], event["about"], time.time(), run, tool, str(ref or ""))).rowcount == 1


def reclaim(run, tool, ref):
    """Moves a claim() to now, since only now it was done."""
    with db.write() as conn:
        conn.execute("UPDATE order_made SET at = ? WHERE run = ? AND tool = ? AND ref = ?", (time.time(), run, tool, ref))


TRY = "-try-"
WAITS = "EXISTS (SELECT 1 FROM order_later WHERE order_later.run = order_made.run AND what = 'whole' AND state = 'held')"


def by_hand(run):
    """Whether he tried this run by hand."""
    return TRY in run


def did(number, tool, since, but, waits=False):
    """Whether another run of an order did this since then, one he tried by hand left out. What only waits to be done counts with `waits`, however old."""
    when = f"(at >= ? OR {WAITS})" if waits else f"at >= ? AND NOT {WAITS}"
    with db.read() as conn:
        return conn.execute(f"SELECT 1 FROM order_made WHERE order_id = ? AND tool = ? AND run != ? AND run NOT LIKE '%{TRY}%' AND {when}", (number, tool, but, since)).fetchone() is not None


def claims(tools, since):
    """What orders wrote down of these since then, with the runs that did."""
    with db.read() as conn:
        return [dict(row) for row in conn.execute(f"SELECT order_id, run, tool FROM order_made WHERE tool IN ({', '.join('?' for _ in tools)}) AND ref = tool AND at >= ? ORDER BY id", (*tools, since))]


def release(run, tool, ref):
    """Takes a claim() back when nothing came of it."""
    with db.write() as conn:
        conn.execute("DELETE FROM order_made WHERE run = ? AND tool = ? AND ref = ?", (run, tool, ref))


def made_by(run):
    with db.read() as conn:
        return [row["tool"] for row in conn.execute("SELECT DISTINCT tool FROM order_made WHERE run = ?", (run,))]


def caused(refs):
    """Whether an order made one of these: a thread it started, a mail it sent."""
    refs = [ref for ref in refs if ref]
    with db.read() as conn:
        return bool(refs) and conn.execute(f"SELECT 1 FROM order_made WHERE ref IN ({', '.join('?' for _ in refs)})", refs).fetchone() is not None


def acted_on(number, kind, about, since):
    """What this order did about the same thing since then, newest first."""
    with db.read() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM order_made WHERE order_id = ? AND kind = ? AND about = ? AND at > ? ORDER BY id DESC",
                                                  (number, kind, about, since))] if about else []


def hold(number, run, what, data, at):
    with db.write() as conn:
        return conn.execute("INSERT INTO order_later (order_id, run, what, data, at) VALUES (?, ?, ?, ?, ?)",
                            (number, run, what, json.dumps(data, ensure_ascii=False), at)).lastrowid


def _later(row):
    return {**dict(row), "data": json.loads(row["data"])}


def held(where, params=()):
    with db.read() as conn:
        return [_later(row) for row in conn.execute(f"SELECT * FROM order_later WHERE {where} ORDER BY id", params)]


def move(number, before, after, **fields):
    """Moves something held on from one state to the next. False when it is there already, so it happens once."""
    fields = {"state": after, **fields}
    with db.write() as conn:
        return conn.execute(f"UPDATE order_later SET {', '.join(f'{name} = ?' for name in fields)} WHERE id = ? AND state = ?",
                            (*fields.values(), number, before)).rowcount == 1


def look_of(number):
    """How the looks of an order go (polling.py)."""
    with db.read() as conn:
        row = conn.execute("SELECT * FROM order_looks WHERE order_id = ?", (number,)).fetchone()
    return {name: row[name] for name in LOOK} if row else dict(LOOK)


def keep_look(number, **fields):
    named = [name for name in LOOK if name in fields]
    with db.write() as conn:
        conn.execute("INSERT OR IGNORE INTO order_looks (order_id) VALUES (?)", (number,))
        conn.execute(f"UPDATE order_looks SET {', '.join(f'{name} = ?' for name in named)} WHERE order_id = ?", (*(fields[name] for name in named), number))


def things(number, keys):
    """What an order knows of these: {key: {print, at}}."""
    out = {}
    with db.read() as conn:
        for start in range(0, len(keys), 500):
            part = keys[start:start + 500]
            out.update({row["thing"]: {"print": row["print"], "at": row["at"]} for row in conn.execute(
                f"SELECT thing, print, at FROM order_things WHERE order_id = ? AND thing IN ({', '.join('?' for _ in part)})", (number, *part))})
    return out


def unknow(number):
    """Forgets what an order knew, since it looks somewhere else now."""
    with db.write() as conn:
        conn.execute("DELETE FROM order_things WHERE order_id = ?", (number,))


def know(number, prints, now):
    """Writes down that these are there. One that is as it was is written again only once a day."""
    with db.write() as conn:
        conn.executemany("INSERT INTO order_things (order_id, thing, print, at) VALUES (?, ?, ?, ?) ON CONFLICT (order_id, thing) DO UPDATE"
                         " SET print = excluded.print, at = excluded.at WHERE print != excluded.print OR at < excluded.at - 86400",
                         [(number, thing, mark, now) for thing, mark in prints.items()])


def prune(now):
    """Lets go of what is old. A thing stays a little longer than AWAY_S, after which an order that saw nothing learns anew. A
    signed body stays known for good: forgotten, it would count as new when it came again."""
    with db.write() as conn:
        conn.execute("DELETE FROM order_seen WHERE at < ? AND order_id != ?", (now - KEEP_S, SIGNED))
        for table, kept in (("order_made", KEEP_S), ("order_things", AWAY_S + 2 * 86400)):
            conn.execute(f"DELETE FROM {table} WHERE at < ?", (now - kept,))
        conn.execute("DELETE FROM order_later WHERE at < ? AND state != 'held'", (now - KEEP_S,))
