"""What changed in the database since a moment, so the standby pulls rows and not the whole file (#916).

The first time a standby asks, every ordinary table gets three triggers that write one line to the
table `changes` for each row added, changed or taken out: a number that only goes up, the table, the
row's primary key as JSON, and a random mark. The values stay where they are; a hub without a
standby never gets any of it.

    primary     delta(after, mark)  the rows behind every line after `after`, as they are now, with
                                    how many rows each table holds, all read in one transaction
    standby     apply(delta)        writes them in one transaction and counts its own tables after it

A copy of the database carries the log with it, so the last line a standby holds says how far it is.
When the primary does not hold that line with that mark, the two went apart: a write on the standby,
a primary restored from a backup or cut off by a power loss, a trimmed log. Then, and when the
counts do not agree, there is no delta and the standby takes a whole copy.

devices.last_seen is not logged: it changes every minute for each device that polls. The search
tables are not logged either, the standby fills its own from the rows it gets.
"""

import json
import sqlite3

from . import db, history

PREFIX = "changed_"
QUIET = {"devices": ("last_seen",)}
MAX_LINES = 5_000
MAX_CHARS = 16_000_000
KEEP = 20_000
TRIM_AT = 30_000

SCHEMA = """CREATE TABLE IF NOT EXISTS changes (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    tbl TEXT NOT NULL,
    key TEXT NOT NULL,
    mark INTEGER NOT NULL
)"""

_checked = None


class Apart(Exception):
    """This delta does not fit this database: only a whole copy will do."""


def _name(word):
    return '"' + word.replace('"', '""') + '"'


def _tables(conn):
    """{table: (its columns, its primary key)} for every ordinary table but the log itself."""
    found = {}
    for row in conn.execute("PRAGMA table_list").fetchall():
        table = row["name"]
        if row["schema"] != "main" or row["type"] != "table" or table.startswith("sqlite_") or table == "changes":
            continue
        info = conn.execute(f"PRAGMA table_info({_name(table)})").fetchall()
        key = [c["name"] for c in sorted((c for c in info if c["pk"]), key=lambda c: c["pk"])]
        found[table] = ([c["name"] for c in info], key)
    return found


def _triggers(table, columns, key):
    """{trigger name: its SQL}, spelled the way SQLite keeps it, so a changed table shows as a difference."""
    def line(row):
        return f"json_array({', '.join(f'{row}.{_name(c)}' for c in key)})"

    quiet = QUIET.get(table, ())
    told = f" OF {', '.join(_name(c) for c in columns if c not in quiet)}" if quiet else ""
    add = "INSERT INTO changes (tbl, key, mark)"
    return {
        f"{PREFIX}{table}_{event}": f'CREATE TRIGGER {_name(f"{PREFIX}{table}_{event}")} AFTER {when} ON {_name(table)} BEGIN {body} END'
        for event, when, body in (
            ("in", "INSERT", f"{add} VALUES ('{table}', {line('new')}, random());"),
            ("up", f"UPDATE{told}", f"{add} VALUES ('{table}', {line('new')}, random());"
                                    f" {add} SELECT '{table}', {line('old')}, random() WHERE {line('old')} IS NOT {line('new')};"),
            ("out", "DELETE", f"{add} VALUES ('{table}', {line('old')}, random());"),
        )
    }


def _held(conn):
    return {row["name"]: row["sql"] for row in
            conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger' AND substr(name, 1, ?) = ?", (len(PREFIX), PREFIX))}


def _logged(conn):
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'changes'").fetchone())


def ensure():
    """Makes sure every table is logged. False when one has no primary key to log. A table that was not
    logged until now may have changed unseen, so the log starts over and every standby takes a copy."""
    global _checked
    with db._lock:
        conn = db._conn
        if _checked and _checked[0] is conn and _checked[1] == conn.execute("PRAGMA schema_version").fetchone()[0]:
            trim(conn)
            return True
        conn.execute("BEGIN IMMEDIATE")
        try:
            tables = _tables(conn)
            if not all(key for _, key in tables.values()):
                conn.rollback()
                return False
            _install(conn, tables)
            version = conn.execute("PRAGMA schema_version").fetchone()[0]
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        _checked = (conn, version)
    return True


def _install(conn, tables):
    """Writes the triggers that are missing or out of date, inside the caller's transaction."""
    wanted, held = {}, _held(conn)
    for table, (columns, key) in tables.items():
        wanted.update(_triggers(table, columns, key))
    if held == wanted and _logged(conn):
        return
    conn.execute(SCHEMA)
    for name in held:
        if held[name] != wanted.get(name):
            conn.execute(f"DROP TRIGGER {_name(name)}")
    for name, sql in wanted.items():
        if held.get(name) != sql:
            conn.execute(sql)
    conn.execute("DELETE FROM changes")
    conn.execute("INSERT INTO changes (tbl, key, mark) VALUES ('', '[]', random())")


def trim(conn):
    """Lets the oldest log lines go once there are TRIM_AT; a standby further behind takes a copy."""
    if not _logged(conn):
        return
    low, high = conn.execute("SELECT (SELECT MIN(seq) FROM changes), (SELECT MAX(seq) FROM changes)").fetchone()
    if low is not None and high - low >= TRIM_AT:
        conn.execute("DELETE FROM changes WHERE seq <= ?", (high - KEEP,))
        conn.commit()


def _last(conn):
    row = conn.execute("SELECT seq, mark FROM changes ORDER BY seq DESC LIMIT 1").fetchone() if _logged(conn) else None
    return (row["seq"], row["mark"]) if row else None


def cursor():
    """(seq, mark) of the last logged line, None when this database has no log."""
    with db._lock:
        return _last(db._conn)


def delta(after, mark):
    """Every row changed after that line, or None when only a whole copy will do."""
    if not ensure():
        return None
    conn = sqlite3.connect(db.path(), timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("BEGIN")
        if not conn.execute("SELECT 1 FROM changes WHERE seq = ? AND mark = ?", (after, mark)).fetchone():
            return None
        lines = [tuple(row) for row in conn.execute(
            "SELECT seq, tbl, key, mark FROM changes WHERE seq > ? ORDER BY seq LIMIT ?", (after, MAX_LINES + 1))]
        if len(lines) > MAX_LINES:
            return None
        if not lines:
            return {"after": after, "mark": mark, "lines": []}
        tables = _tables(conn)
        keys = {}
        for _, table, key, _ in lines:
            keys.setdefault(table, {})[key] = True
        changed, size = {}, 0
        for table, wanted in keys.items():
            if table not in tables:
                return None
            columns, key = tables[table]
            select = f"SELECT {', '.join(map(_name, columns))} FROM {_name(table)} WHERE {_where(key)}"
            rows = []
            for each in wanted:
                for row in conn.execute(select, json.loads(each)):
                    size += sum(len(value) for value in row if isinstance(value, str))
                    if size > MAX_CHARS or any(isinstance(value, bytes) for value in row):
                        return None
                    rows.append(tuple(row))
            changed[table] = {"columns": columns, "key": key, "keys": list(wanted), "rows": rows}
        return {
            "after": after, "mark": mark, "lines": lines, "tables": changed,
            "counts": {table: conn.execute(f"SELECT COUNT(*) FROM {_name(table)}").fetchone()[0] for table in tables},
            "sequence": {row["name"]: row["seq"] for row in conn.execute("SELECT name, seq FROM sqlite_sequence")},
        }
    finally:
        conn.close()


def _where(key):
    return " AND ".join(f"{_name(column)} IS ?" for column in key)


def apply(found):
    """Writes a delta into this mirror, all of it or nothing. Raises Apart when it does not fit."""
    with db._lock:
        conn = db._conn
        conn.commit()
        conn.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_TRIGGER, False)
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                _write(conn, found)
                conn.commit()
            except sqlite3.Error as error:
                conn.rollback()
                raise Apart(str(error)) from error
            except BaseException:
                conn.rollback()
                raise
        finally:
            conn.setconfig(sqlite3.SQLITE_DBCONFIG_ENABLE_TRIGGER, True)
        db._totals.clear()


def _write(conn, found):
    if _last(conn) != (found["after"], found["mark"]):
        raise Apart("this database was written to since the last pull")
    here = _tables(conn)
    for table, part in found["tables"].items():
        if table not in here or not set(part["columns"]) <= set(here[table][0]):
            raise Apart(f"{table} has columns this hub does not know")
    searched = {source: (name, key, body) for name, (source, key, body) in history.SEARCHED.items()}
    for table, part in found["tables"].items():
        keys = [json.loads(each) for each in part["keys"]]
        if table in searched:
            conn.executemany(f"DELETE FROM {searched[table][0]} WHERE rowid = ?", keys)
        conn.executemany(f"DELETE FROM {_name(table)} WHERE {_where(part['key'])}", keys)
    for table, part in found["tables"].items():
        conn.executemany(
            f"INSERT INTO {_name(table)} ({', '.join(map(_name, part['columns']))}) VALUES ({', '.join('?' * len(part['columns']))})",
            part["rows"])
        if table in searched:
            name, key, body = searched[table]
            at = part["columns"].index(key)
            conn.executemany(f"INSERT INTO {name} (rowid, body) SELECT r.{key}, {body('r')} FROM {table} r WHERE r.{key} = ?",
                             [(row[at],) for row in part["rows"]])
    if "message_threads" not in found["counts"]:
        # A main hub from before the links sends none, and no trigger makes them here.
        conn.execute("DELETE FROM message_threads")
        conn.execute(db.NOT_LINKED)
    conn.executemany("INSERT INTO changes (seq, tbl, key, mark) VALUES (?, ?, ?, ?)", found["lines"])
    for name, seq in found["sequence"].items():
        if conn.execute("UPDATE sqlite_sequence SET seq = ? WHERE name = ?", (seq, name)).rowcount == 0:
            conn.execute("INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?)", (name, seq))
    for table, count in found["counts"].items():
        if table not in here or conn.execute(f"SELECT COUNT(*) FROM {_name(table)}").fetchone()[0] != count:
            raise Apart(f"{table} does not hold as many rows as on the main hub")
