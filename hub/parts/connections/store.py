"""The connections and their tools as the hub keeps them. No key is ever in here (keyring.py)."""

import json
import re
import threading
import time

from ... import db, skillbook

TABLES = """
CREATE TABLE IF NOT EXISTS connections (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    address TEXT NOT NULL,
    auth TEXT NOT NULL,
    header TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    approved TEXT NOT NULL DEFAULT '',
    question TEXT NOT NULL DEFAULT '',
    problem TEXT NOT NULL DEFAULT '',
    checked REAL,
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS connection_tools (
    connection TEXT NOT NULL,
    tool TEXT NOT NULL,
    called TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    schema TEXT NOT NULL,
    print TEXT NOT NULL,
    gate TEXT NOT NULL,
    changed INTEGER NOT NULL DEFAULT 0,
    gone INTEGER NOT NULL DEFAULT 0,
    place INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (connection, tool)
);
CREATE TABLE IF NOT EXISTS connection_calls (
    question TEXT PRIMARY KEY,
    connection TEXT NOT NULL,
    tool TEXT NOT NULL,
    digest TEXT NOT NULL,
    created REAL NOT NULL,
    used REAL
);
"""

HTTP, STDIO = "http", "stdio"
ALLOW, ASK, BLOCKED = "allow", "ask", "blocked"
GATES = (ALLOW, ASK, BLOCKED)
ID_CHARS = 16
FIELDS = ("name", "address", "auth", "header", "enabled", "approved", "question", "problem", "checked")


changing = threading.RLock()


def _new_id(name, taken):
    """What the names of a connection's tools start with. It never holds a hyphen, so the first one in a tool's name ends it."""
    try:
        base = skillbook.slug(name).replace("-", "_")[:ID_CHARS].strip("_")
    except skillbook.SkillProblem:
        base = ""
    base = base or "service"
    return next(each for each in (base, *(f"{base[:ID_CHARS - 5].rstrip('_')}_{n}" for n in range(2, 10000))) if each not in taken)


def _connection(row):
    found = dict(row)
    found["enabled"] = bool(found["enabled"])
    if found["kind"] == STDIO:
        found["command"] = json.loads(found["address"])
    return found


def every():
    with db.read() as conn:
        return [_connection(row) for row in conn.execute("SELECT * FROM connections ORDER BY created, id")]


def get(connection_id):
    with db.read() as conn:
        row = conn.execute("SELECT * FROM connections WHERE id = ?", (str(connection_id),)).fetchone()
    return _connection(row) if row else None


def add(name, kind, address, auth, header="", enabled=True, approved=""):
    with db.transaction() as conn:
        connection_id = _new_id(name, {row["id"] for row in conn.execute("SELECT id FROM connections")})
        conn.execute("INSERT INTO connections (id, name, kind, address, auth, header, enabled, approved, created) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     (connection_id, name, kind, address, auth, header, int(enabled), approved, time.time()))
    return get(connection_id)


def change(connection_id, **fields):
    named = [name for name in FIELDS if name in fields]
    with db.write() as conn:
        conn.execute(f"UPDATE connections SET {', '.join(f'{name} = ?' for name in named)} WHERE id = ?",
                     (*(fields[name] for name in named), connection_id))
    return get(connection_id)


def remove(connection_id):
    with db.write() as conn:
        for table, column in (("connection_calls", "connection"), ("connection_tools", "connection"), ("connections", "id")):
            conn.execute(f"DELETE FROM {table} WHERE {column} = ?", (connection_id,))


def _tool(row):
    found = dict(row)
    found["schema"] = json.loads(found["schema"])
    found["changed"], found["gone"] = bool(found["changed"]), bool(found["gone"])
    return found


def tools(connection_id=None):
    """The tools a server has now, of one connection or of all."""
    where, given = ("AND connection = ?", (connection_id,)) if connection_id else ("", ())
    with db.read() as conn:
        return [_tool(row) for row in conn.execute(f"SELECT * FROM connection_tools WHERE gone = 0 {where} ORDER BY connection, place, tool", given)]


def keep_tools(connection_id, listed):
    """Takes up what a server lists. A new tool asks first, and so does one he always allowed once it says anything else
    than when he allowed it. A blocked one stays blocked, also when it was away for a while. Whether anything changed."""
    with db.transaction() as conn:
        had = {row["tool"]: _tool(row) for row in conn.execute("SELECT * FROM connection_tools WHERE connection = ?", (connection_id,))}
        before = {name: (row["print"], row["gate"], row["gone"]) for name, row in had.items()}
        after = {}
        for place, tool in enumerate(listed):
            old = had.get(tool["tool"])
            same = old is not None and old["print"] == tool["print"] and not old["gone"]
            gate = old["gate"] if old and (same or old["gate"] == BLOCKED) else ASK
            changed = bool(old and (old["changed"] or (not same and old["gate"] == ALLOW)))
            conn.execute("INSERT OR REPLACE INTO connection_tools (connection, tool, called, title, description, schema, print, gate, changed, gone, place)"
                         " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)",
                         (connection_id, tool["tool"], tool["called"], tool["title"], tool["description"], json.dumps(tool["schema"]), tool["print"],
                          gate, int(changed), place))
            after[tool["tool"]] = (tool["print"], gate, False)
        for name, row in had.items():
            if name not in after:
                conn.execute("UPDATE connection_tools SET gone = 1 WHERE connection = ? AND tool = ?", (connection_id, name))
                after[name] = (row["print"], row["gate"], True)
    return before != after


def set_gate(connection_id, names, gate, seen=None):
    """Sets how these tools may be used. Always allowing one takes the print of the tool he saw, and nothing is set
    when any of them is another by now. Whether it was set."""
    with db.transaction() as conn:
        known = {row["tool"]: row["print"] for row in conn.execute("SELECT tool, print FROM connection_tools WHERE connection = ? AND gone = 0", (connection_id,))}
        if gate == ALLOW and any((seen or {}).get(name) != known.get(name) for name in names):
            return False
        for name in known.keys() & set(names):
            conn.execute("UPDATE connection_tools SET gate = ?, changed = 0 WHERE connection = ? AND tool = ?", (gate, connection_id, name))
    return True


def moved(connection_id):
    """It lives at another address now: nothing he allowed at the old one counts there."""
    with db.transaction() as conn:
        conn.execute("UPDATE connection_tools SET gate = ?, changed = 1 WHERE connection = ? AND gate = ?", (ASK, connection_id, ALLOW))
        conn.execute("DELETE FROM connection_calls WHERE connection = ?", (connection_id,))


def allow_as_asked(question_id):
    """Always allows the tool of a call he said always to, if it is still the tool he was asked about."""
    with db.write() as conn:
        return conn.execute("UPDATE connection_tools SET gate = ?, changed = 0 WHERE gate = ? AND gone = 0 AND EXISTS (SELECT 1 FROM connection_calls c"
                            " WHERE c.question = ? AND c.connection = connection_tools.connection AND c.tool = connection_tools.tool"
                            " AND c.digest LIKE connection_tools.print || ':%')", (ALLOW, ASK, question_id)).rowcount == 1


def add_call(question_id, connection_id, tool, digest):
    with db.write() as conn:
        conn.execute("INSERT INTO connection_calls (question, connection, tool, digest, created) VALUES (?, ?, ?, ?, ?)",
                     (question_id, connection_id, tool, digest, time.time()))


def calls(connection_id, tool, digest):
    """The questions about exactly this call that no run has used, the newest first."""
    with db.read() as conn:
        return [row["question"] for row in conn.execute(
            "SELECT question FROM connection_calls WHERE connection = ? AND tool = ? AND digest = ? AND used IS NULL ORDER BY created DESC LIMIT 5",
            (connection_id, tool, digest))]


def use_call(question_id):
    """Takes a yes for one run. Only the first to ask gets it."""
    with db.write() as conn:
        return conn.execute("UPDATE connection_calls SET used = ? WHERE question = ? AND used IS NULL", (time.time(), question_id)).rowcount == 1


def give_back(question_id):
    """The yes counts again: the call it was for never left the hub."""
    with db.write() as conn:
        conn.execute("UPDATE connection_calls SET used = NULL WHERE question = ?", (question_id,))


def forget_calls(before):
    with db.write() as conn:
        conn.execute("DELETE FROM connection_calls WHERE created < ?", (before,))


UNSEEN = re.compile(r"[\x00-\x1f\x7f-\xa0\xad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2000-\u200f\u2028-\u202f\u205f-\u206f\u2800\u3000\u3164\ufe00-\ufe0f\ufeff\uffa0"
                    r"\ufff0-\ufffb\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff]")


def plain(text, limit):
    """Text from a server on one line, without what a screen or a model would read as more than text."""
    clean = UNSEEN.sub(" ", str(text or ""))
    clean = " ".join(clean.split())
    return clean if len(clean) <= limit else clean[:limit].rstrip() + "..."
