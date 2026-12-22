"""His calendars as the hub keeps them: the accounts, the calendars in each, and a copy of what is in those.

The copy answers every question, so nothing waits for the network. Each look at a calendar replaces the whole window of it
in one step, so a copy never holds half a calendar and never drifts. No key or password is in here (hub/parts/connections/keyring.py)."""

import json
import re
import secrets
import time

from ... import db

TABLES = """
CREATE TABLE IF NOT EXISTS calendar_accounts (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    address TEXT NOT NULL,
    user TEXT NOT NULL DEFAULT '',
    mine TEXT NOT NULL DEFAULT '[]',
    problem TEXT NOT NULL DEFAULT '',
    checked REAL,
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS calendar_calendars (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account TEXT NOT NULL,
    remote TEXT NOT NULL,
    name TEXT NOT NULL,
    color TEXT NOT NULL,
    painted INTEGER NOT NULL DEFAULT 0,
    shown INTEGER NOT NULL DEFAULT 1,
    writes INTEGER NOT NULL DEFAULT 0,
    main INTEGER NOT NULL DEFAULT 0,
    whole INTEGER NOT NULL DEFAULT 1,
    synced REAL,
    UNIQUE (account, remote)
);
CREATE TABLE IF NOT EXISTS calendar_events (
    calendar INTEGER NOT NULL,
    key TEXT NOT NULL,
    day TEXT NOT NULL,
    last TEXT NOT NULL,
    start REAL,
    data TEXT NOT NULL,
    PRIMARY KEY (calendar, key)
);
CREATE INDEX IF NOT EXISTS calendar_events_day ON calendar_events (day, last);
"""
COLORS = ("#7fb3d4", "#6fc49a", "#e0915a", "#a98fe0", "#d8c48c", "#f29ba8", "#6fc4c4", "#c48cc4")
COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
ACCOUNT = ("name", "user", "mine", "problem", "checked")
CALENDAR = ("color", "painted", "shown")


def _calendar(row):
    return {**dict(row), **{name: bool(row[name]) for name in ("painted", "shown", "writes", "main", "whole")}}


def accounts():
    with db.read() as conn:
        return [dict(row, mine=json.loads(row["mine"])) for row in conn.execute("SELECT * FROM calendar_accounts ORDER BY created, id")]


def account(account_id):
    return next((row for row in accounts() if row["id"] == account_id), None)


def add_account(kind, name, address, user="", mine=(), account_id=""):
    account_id = account_id or f"{kind}-{secrets.token_hex(4)}"
    with db.write() as conn:
        conn.execute("INSERT INTO calendar_accounts (id, kind, name, address, user, mine, created) VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (account_id, kind, name, address, user, json.dumps(list(mine)), time.time()))
    return account(account_id)


def change_account(account_id, **fields):
    named = [name for name in ACCOUNT if name in fields]
    fields = {name: json.dumps(list(value)) if name == "mine" else value for name, value in fields.items()}
    with db.write() as conn:
        conn.execute(f"UPDATE calendar_accounts SET {', '.join(f'{name} = ?' for name in named)} WHERE id = ?", (*(fields[name] for name in named), account_id))


def remove_account(account_id):
    with db.transaction() as conn:
        conn.execute("DELETE FROM calendar_events WHERE calendar IN (SELECT id FROM calendar_calendars WHERE account = ?)", (account_id,))
        conn.execute("DELETE FROM calendar_calendars WHERE account = ?", (account_id,))
        conn.execute("DELETE FROM calendar_accounts WHERE id = ?", (account_id,))


def calendars(account_id=None):
    where, given = ("WHERE account = ?", (account_id,)) if account_id else ("", ())
    with db.read() as conn:
        return [_calendar(row) for row in conn.execute(f"SELECT * FROM calendar_calendars {where} ORDER BY main DESC, id", given)]


def change_calendar(calendar_id, **fields):
    """One he switches on is read as if for the first time, so what changed while it was off is no news."""
    named = [name for name in CALENDAR if name in fields]
    with db.write() as conn:
        if "shown" in fields:
            conn.execute("UPDATE calendar_calendars SET synced = NULL WHERE id = ? AND shown != ?", (calendar_id, int(fields["shown"])))
        return conn.execute(f"UPDATE calendar_calendars SET {', '.join(f'{name} = ?' for name in named)} WHERE id = ?", (*(fields[name] for name in named), calendar_id)).rowcount == 1


def keep_calendars(account_id, listed):
    """Takes up the calendars an account has now. What he set for one stays, and one that is gone goes with its events."""
    with db.transaction() as conn:
        if not conn.execute("SELECT 1 FROM calendar_accounts WHERE id = ?", (account_id,)).fetchone():
            return
        had = {row["remote"]: _calendar(row) for row in conn.execute("SELECT * FROM calendar_calendars WHERE account = ?", (account_id,))}
        used = [row["color"] for row in conn.execute("SELECT color FROM calendar_calendars")] + [str(new.get("color") or "").lower() for new in listed]
        for new in listed:
            old = had.pop(new["remote"], None)
            color = new.get("color") if COLOR.match(str(new.get("color") or "")) else ""
            if old:
                now = (new["name"], old["color"] if old["painted"] or not color else color.lower(), bool(new["writes"]), bool(new["main"]))
                if now != (old["name"], old["color"], old["writes"], old["main"]):
                    conn.execute("UPDATE calendar_calendars SET name = ?, color = ?, writes = ?, main = ? WHERE id = ?", (*now, old["id"]))
            else:
                color = color.lower() or min(COLORS, key=used.count)
                conn.execute("INSERT INTO calendar_calendars (account, remote, name, color, shown, writes, main) VALUES (?, ?, ?, ?, ?, ?, ?)",
                             (account_id, new["remote"], new["name"], color, int(new.get("shown", True)), int(new["writes"]), int(new["main"])))
                used.append(color)
        for old in had.values():
            conn.execute("DELETE FROM calendar_events WHERE calendar = ?", (old["id"],))
            conn.execute("DELETE FROM calendar_calendars WHERE id = ?", (old["id"],))


def replace(calendar_id, found, whole=True, began=None):
    """Puts what a calendar holds now in the place of what was known of it. whole says whether all of it could be read, began
    when the read did, which is what says how far ahead it reached.
    Only what differs is written: a standby is sent every line that changes. What was read before and now, for news.py: when, whether
    it was whole both times, and the events by their keys, None when nothing differs or the calendar is gone."""
    now = {each["key"]: (each["day"], each["last"], each["start"], json.dumps(each)) for each in found}
    with db.transaction() as conn:
        before = conn.execute("SELECT synced, whole FROM calendar_calendars WHERE id = ?", (calendar_id,)).fetchone()
        if before is None:
            return None
        conn.execute("UPDATE calendar_calendars SET synced = ?, whole = ? WHERE id = ?", (began or time.time(), int(whole), calendar_id))
        had = {row["key"]: (row["day"], row["last"], row["start"], row["data"]) for row in conn.execute("SELECT key, day, last, start, data FROM calendar_events WHERE calendar = ?", (calendar_id,))}
        conn.executemany("DELETE FROM calendar_events WHERE calendar = ? AND key = ?", [(calendar_id, key) for key in had.keys() - now.keys()])
        conn.executemany("INSERT INTO calendar_events (calendar, key, day, last, start, data) VALUES (?, ?, ?, ?, ?, ?)"
                         " ON CONFLICT (calendar, key) DO UPDATE SET day = excluded.day, last = excluded.last, start = excluded.start, data = excluded.data",
                         [(calendar_id, key, *row) for key, row in now.items() if had.get(key) != row])
    if had == now:
        return None
    return {"before": before["synced"], "whole": bool(whole), "was_whole": bool(before["whole"]), "had": {key: json.loads(row[3]) for key, row in had.items()}, "now": {each["key"]: each for each in found}}


def events(first, last, shown=True):
    """What touches the days from first to last (ISO), each with its calendar, soonest first."""
    with db.read() as conn:
        rows = conn.execute("SELECT e.calendar, e.data, c.name, c.color, c.account, c.writes FROM calendar_events e JOIN calendar_calendars c ON c.id = e.calendar"
                            f" WHERE e.last >= ? AND e.day <= ? {'AND c.shown = 1' if shown else ''} ORDER BY e.day, e.start, e.key", (first, last)).fetchall()
    return [{**json.loads(row["data"]), "calendar": row["calendar"], "in": row["name"], "color": row["color"], "account": row["account"], "writes": bool(row["writes"])} for row in rows]


def keys(calendar_id):
    with db.read() as conn:
        return [row["key"] for row in conn.execute("SELECT key FROM calendar_events WHERE calendar = ?", (calendar_id,))]


def event(calendar_id, key):
    with db.read() as conn:
        row = conn.execute("SELECT data FROM calendar_events WHERE calendar = ? AND key = ?", (calendar_id, key)).fetchone()
    return json.loads(row["data"]) if row else None
