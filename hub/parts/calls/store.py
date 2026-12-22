"""The calls: what he said yes to, how far one got and what it cost. The row is written, with its highest price set aside, before anybody is
dialled, so a restart in the middle loses neither the call nor the money, and the monthly limit holds.

`run` is the run of the hub that took the yes, since a clock can be wrong after a restart. `kept` is what ends the call from outside, and empty once the phone
company said that it is over: until then the call counts at its highest price, whatever its row says. `told` is when he heard how it went."""

import json
import secrets
import time

from ... import db

TABLES = """
CREATE TABLE IF NOT EXISTS phone_calls (
    id TEXT PRIMARY KEY,
    state TEXT NOT NULL,
    number TEXT NOT NULL,
    who TEXT NOT NULL,
    asked TEXT NOT NULL,
    dialogue TEXT NOT NULL DEFAULT '',
    expected REAL NOT NULL,
    price TEXT NOT NULL,
    cost REAL,
    run TEXT NOT NULL,
    kept TEXT NOT NULL DEFAULT '',
    problem TEXT NOT NULL DEFAULT '',
    result TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL,
    answered REAL,
    ended REAL,
    told REAL
);
CREATE INDEX IF NOT EXISTS phone_calls_created ON phone_calls (created);
CREATE INDEX IF NOT EXISTS phone_calls_state ON phone_calls (state);
"""
WAITING, CALLING, TALKING, DONE, FAILED = "waiting", "calling", "talking", "done", "failed"
OPEN = (WAITING, CALLING, TALKING)
RUN = secrets.token_hex(8)


class OverCap(Exception):
    def __init__(self, spent):
        super().__init__("over the cap")
        self.spent = spent


class Busy(Exception):
    pass


def month_start(now):
    day = time.localtime(now)
    return time.mktime((day.tm_year, day.tm_mon, 1, 0, 0, 0, 0, 0, -1))


def _spent(conn, now):
    return float(conn.execute("SELECT coalesce(sum(CASE WHEN kept != '' THEN expected ELSE coalesce(cost, expected) END), 0) FROM phone_calls WHERE created >= ?", (month_start(now),)).fetchone()[0])


def spent(now=None):
    """Euros used this month. A call that nobody knows the end of counts at its highest price."""
    with db.read() as conn:
        return _spent(conn, time.time() if now is None else now)


def begin(number, who, asked, expected, price, cap, now=None):
    """Sets the money aside for one call, at the price it has now. Raises Busy while another is open, and OverCap when the month has no room."""
    now, call = time.time() if now is None else now, secrets.token_hex(8)
    with db.transaction() as conn:
        if conn.execute("SELECT 1 FROM phone_calls WHERE state IN (?, ?, ?)", OPEN).fetchone():
            raise Busy()
        used = _spent(conn, now)
        if used + expected > cap + 1e-9:
            raise OverCap(used)
        conn.execute("INSERT INTO phone_calls (id, state, number, who, asked, expected, price, run, created) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (call, WAITING, number, who, json.dumps(asked, ensure_ascii=False), expected, json.dumps(price), RUN, now))
    return call


def note(call, **fields):
    with db.write() as conn:
        conn.execute(f"UPDATE phone_calls SET {', '.join(f'{name} = ?' for name in fields)} WHERE id = ?", (*fields.values(), call))


def take(call, state):
    """Takes a call that waits, for one who then has it alone. False when another was first."""
    with db.write() as conn:
        return conn.execute("UPDATE phone_calls SET state = ? WHERE id = ? AND state = ?", (state, call, WAITING)).rowcount == 1


def shaped(row):
    return {**dict(row), "asked": json.loads(row["asked"]), "price": json.loads(row["price"])}


def get(call):
    with db.read() as conn:
        row = conn.execute("SELECT * FROM phone_calls WHERE id = ?", (call,)).fetchone()
    return shaped(row) if row else None


def open_ones():
    with db.read() as conn:
        return [shaped(row) for row in conn.execute("SELECT * FROM phone_calls WHERE state IN (?, ?, ?) ORDER BY created", OPEN)]


def hanging(since):
    """The ones begun after `since` that the phone company never said were over."""
    with db.read() as conn:
        return [shaped(row) for row in conn.execute("SELECT * FROM phone_calls WHERE kept != '' AND created > ? ORDER BY created", (since,))]


def untold(since):
    """The ones that ended after `since`, and nobody has told him yet what came of them."""
    with db.read() as conn:
        return [shaped(row) for row in conn.execute("SELECT * FROM phone_calls WHERE state IN (?, ?) AND told IS NULL AND ended > ? ORDER BY ended", (DONE, FAILED, since))]


def recent(limit=20):
    with db.read() as conn:
        return [shaped(row) for row in conn.execute("SELECT * FROM phone_calls ORDER BY created DESC LIMIT ?", (limit,))]
