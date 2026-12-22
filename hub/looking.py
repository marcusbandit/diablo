"""hub_look: his brain reads the hub's database, now that its shell cannot open it (hub/sandbox.py).

One SELECT at a time, on a connection that can only read. SQLite itself is asked about every table a statement touches, so
the tables that hold what opens the hub answer nothing, and a setting that is a key says only that it is set.
"""

import json
import re
import secrets
import sqlite3
import time

from . import db, mailcode, settings

CLOSED = {"devices", "pair_codes"}
CHARS, CELL, ROWS, SECONDS = 20000, 2000, 200, 5
ALLOWED = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}
HIS_OWN = {"settings", "usage"}
CODES_S = 24 * 3600
BANNED = {"load_extension", "readfile", "writefile", "edit", "fts3_tokenizer"}
SHOWN = "SELECT key, CASE WHEN kept(key) AND value NOT IN ('', '\"\"', 'null') THEN '(set, kept back)' ELSE value END AS value FROM main.settings"

TOOLS = [{
    "name": "hub_look",
    "description": (
        "Reads the hub's own database with one SQL SELECT: messages, steps, usage, meals, settings and the rest. Your shell cannot "
        "open the database, the config or the keys of the hub, so look here when you want to know what you did or how something is "
        "set. SELECT name, sql FROM sqlite_master lists the tables. It never writes; keys show only that they are set."
    ),
    "inputSchema": {"type": "object", "properties": {"sql": {"type": "string", "description": "one SELECT, or a WITH that ends in one"}}, "required": ["sql"]},
}]


def judge(inner):
    """Says of everything a statement touches whether it may. inner is the view that alone reads the settings, under a name
    made for this one look, so no statement can pass as it."""
    def allowed(action, first, second, base, within):
        if action in ALLOWED:
            return sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_FUNCTION and str(second).lower() in BANNED else sqlite3.SQLITE_OK
        table = str(first).lower()
        if action != sqlite3.SQLITE_READ or table in CLOSED or (base != "temp" and table == "settings" and within != inner):
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK
    return allowed


def brings(arguments):
    """The records hold what pages and mails said, so a look at them marks the turn, unless it is only at what the hub counts and
    is set to."""
    with db.read() as conn:
        tables = {row[0].lower() for row in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'view')")}
    return "an earlier chat" if tables & set(re.findall(r"\w+", str(arguments.get("sql") or "").lower())) - HIS_OWN else ""


def told_codes():
    """The login codes the hub told him today, which are no word of any turn (hub/mailcode.py)."""
    with db.read() as conn:
        rows = conn.execute("SELECT meta FROM messages WHERE ts > ? AND meta LIKE '%\"code\"%'", (time.time() - CODES_S,)).fetchall()
    found = []
    for row in rows:
        try:
            found += json.loads(row["meta"]).get("objects") or []
        except (ValueError, AttributeError):
            continue
    return {"objects": found}


def look(sql):
    conn = sqlite3.connect(f"file:{db.path()}?mode=ro", uri=True, timeout=2)
    try:
        conn.create_function("kept", 1, lambda key: int(settings.secret(key)))
        inner = f"shown_{secrets.token_hex(8)}"
        conn.execute(f"CREATE TEMP VIEW {inner} AS {SHOWN}")
        conn.execute(f"CREATE TEMP VIEW settings AS SELECT key, value FROM {inner}")
        conn.set_authorizer(judge(inner))
        until = time.monotonic() + SECONDS
        conn.set_progress_handler(lambda: int(time.monotonic() > until), 10000)
        found = conn.execute(sql)
        names = [column[0] for column in found.description or ()]
        rows = found.fetchmany(ROWS + 1)
    finally:
        conn.close()
    codes = told_codes()
    lines, size = [json.dumps(names, ensure_ascii=False)], 0
    for at, row in enumerate(rows[:ROWS]):
        line = json.dumps([f"({len(cell)} bytes)" if isinstance(cell, bytes) else cell[:CELL] if isinstance(cell, str) else cell for cell in row], ensure_ascii=False)
        line = mailcode.hidden({"text": line, "meta": codes})
        size += len(line)
        if size > CHARS:
            return "\n".join([*lines, f"({at} rows shown, the rest is too long: ask for less)"])
        lines.append(line)
    return "\n".join([*lines, f"(only the first {ROWS} rows)" if len(rows) > ROWS else f"({len(rows)} rows)"])


def tool(name, arguments):
    sql = str(arguments.get("sql") or "").strip()
    if not sql:
        return "not read: give one SELECT in sql"
    try:
        return look(sql)
    except sqlite3.Error as error:
        said = str(error)
        return f"not read: {'it took too long, ask for less' if said == 'interrupted' else 'that is kept back, or it is no SELECT' if 'prohibited' in said or 'not authorized' in said else said}"
