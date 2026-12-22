"""The tables, triggers and search index that keep everything ever said (hub/history.py), made in every database
as it is opened (hub/db.py)."""

import json

FOLDS = (("æ", "ae"), ("ø", "oe"), ("å", "aa"), ("Æ", "AE"), ("Ø", "OE"), ("Å", "AA"))
TOKENIZE = "unicode61 remove_diacritics 2"
NOW = "((julianday('now') - 2440587.5) * 86400.0)"


def fold(text):
    """The search spelling of a text: Danish letters as two, lower case."""
    text = str(text or "")
    for letter, pair in FOLDS:
        text = text.replace(letter, pair)
    return text.lower()


def fold_sql(expr):
    for letter, pair in FOLDS:
        expr = f"replace({expr}, '{letter}', '{pair}')"
    return expr


def _did(row):
    return f"(CASE WHEN json_valid({row}.meta) THEN json_extract({row}.meta, '$.did') END)"


def _message_body(row):
    return fold_sql(f"coalesce({row}.text, '') || ' ' || coalesce({_did(row)}, '')")


def _talk_body(row):
    return fold_sql(f"coalesce({row}.said, '') || ' ' || coalesce({row}.reply, '') || ' ' || coalesce({row}.error, '')")


def _step_body(row):
    return fold_sql(f"coalesce({row}.tool, '') || ' ' || coalesce({row}.text, '')")


KEPT_TABLES = ("messages_gone", "message_versions", "talks", "steps")
SEARCHED = {
    # FTS table: (source table, its key, body of a row named r)
    "messages_fts": ("messages", "id", _message_body),
    "gone_fts": ("messages_gone", "gone_id", _message_body),
    "talks_fts": ("talks", "id", _talk_body),
    "steps_fts": ("steps", "id", _step_body),
}

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS messages_gone (
    gone_id INTEGER PRIMARY KEY AUTOINCREMENT,
    id INTEGER,
    ts REAL,
    source TEXT,
    role TEXT,
    text TEXT,
    meta TEXT,
    expressive TEXT,
    voiced TEXT,
    gone_at REAL
);
CREATE INDEX IF NOT EXISTS messages_gone_id ON messages_gone (id);
CREATE TABLE IF NOT EXISTS message_versions (
    version_id INTEGER PRIMARY KEY AUTOINCREMENT,
    id INTEGER,
    text TEXT,
    expressive TEXT,
    replaced_at REAL
);
CREATE INDEX IF NOT EXISTS message_versions_id ON message_versions (id);
CREATE TABLE IF NOT EXISTS talks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at REAL NOT NULL,
    caller TEXT NOT NULL,
    callee TEXT NOT NULL,
    said TEXT,
    reply TEXT,
    error TEXT,
    UNIQUE (at, caller)
);
CREATE TABLE IF NOT EXISTS steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL,
    session TEXT,
    persona TEXT,
    call TEXT NOT NULL,
    kind TEXT NOT NULL,
    tool TEXT,
    text TEXT,
    UNIQUE (call, kind)
);
CREATE INDEX IF NOT EXISTS steps_ts ON steps (ts);
CREATE TABLE IF NOT EXISTS transcript_reads (
    path TEXT PRIMARY KEY,
    read INTEGER NOT NULL DEFAULT 0,
    persona TEXT
);
""" + "".join(
    f"CREATE VIRTUAL TABLE IF NOT EXISTS {name} USING fts5(body, tokenize = '{TOKENIZE}');\n" for name in SEARCHED
) + "".join(
    f"CREATE TRIGGER IF NOT EXISTS {table}_kept BEFORE DELETE ON {table}"
    f" BEGIN SELECT RAISE(ABORT, 'the conversation history is append-only'); END;\n" for table in KEPT_TABLES
) + f"""
CREATE TRIGGER IF NOT EXISTS messages_indexed AFTER INSERT ON messages BEGIN
    INSERT INTO messages_fts (rowid, body) VALUES (new.id, {_message_body('new')});
END;
CREATE TRIGGER IF NOT EXISTS messages_reindexed AFTER UPDATE OF text, meta ON messages
WHEN old.text IS NOT new.text OR {_did('old')} IS NOT {_did('new')} BEGIN
    DELETE FROM messages_fts WHERE rowid = old.id;
    INSERT INTO messages_fts (rowid, body) VALUES (new.id, {_message_body('new')});
END;
CREATE TRIGGER IF NOT EXISTS messages_text_kept BEFORE UPDATE OF text ON messages
WHEN old.text IS NOT new.text BEGIN
    INSERT INTO message_versions (id, text, expressive, replaced_at) VALUES (old.id, old.text, old.expressive, {NOW});
END;
CREATE TRIGGER IF NOT EXISTS messages_kept BEFORE DELETE ON messages BEGIN
    INSERT INTO messages_gone (id, ts, source, role, text, meta, expressive, voiced, gone_at)
    VALUES (old.id, old.ts, old.source, old.role, old.text, old.meta, old.expressive, old.voiced, {NOW});
    DELETE FROM messages_fts WHERE rowid = old.id;
END;
CREATE TRIGGER IF NOT EXISTS gone_indexed AFTER INSERT ON messages_gone BEGIN
    INSERT INTO gone_fts (rowid, body) VALUES (new.gone_id, {_message_body('new')});
END;
CREATE TRIGGER IF NOT EXISTS talks_indexed AFTER INSERT ON talks BEGIN
    INSERT INTO talks_fts (rowid, body) VALUES (new.id, {_talk_body('new')});
END;
CREATE TRIGGER IF NOT EXISTS steps_indexed AFTER INSERT ON steps BEGIN
    INSERT INTO steps_fts (rowid, body) VALUES (new.id, {_step_body('new')});
END;
"""


BATCH = 5000


def install(conn):
    """Creates the kept tables, the search index and the triggers, and indexes every row the index
    does not hold yet: the backfill on a database from before #864. Every process that opens the
    database runs it. It writes only when something is missing, and then in short batches, each
    its own transaction, so another process waiting on the database waits for one batch at most."""
    conn.executescript(SCHEMA)
    for name, (table, key, body) in SEARCHED.items():
        while True:
            done = _write(conn, f"INSERT INTO {name} (rowid, body) SELECT r.{key}, {body('r')} FROM {table} r"
                                f" WHERE r.{key} > coalesce((SELECT max(rowid) FROM {name}), 0) ORDER BY r.{key} LIMIT {BATCH}",
                          f"SELECT coalesce(max({key}), 0) > coalesce((SELECT max(rowid) FROM {name}), 0) FROM {table}")
            if done < BATCH:
                break
    entries = _talks_from_setting(conn)
    if entries and conn.execute("SELECT NOT EXISTS (SELECT 1 FROM talks)").fetchone()[0]:
        conn.execute("BEGIN IMMEDIATE")
        try:
            for entry in entries:
                insert_talk(conn, entry)
            conn.commit()
        except BaseException:
            conn.rollback()
            raise


def _write(conn, statement, needed):
    """Runs one backfill batch when the check says rows are missing; the number of rows it wrote."""
    if not conn.execute(needed).fetchone()[0]:
        return 0
    conn.execute("BEGIN IMMEDIATE")
    try:
        done = conn.execute(statement).rowcount
        conn.commit()
        return max(0, done)
    except BaseException:
        conn.rollback()
        raise


def _talks_from_setting(conn):
    """The talks the personas.talks setting held before the talks table existed, to copy in once."""
    row = conn.execute("SELECT value FROM settings WHERE key = 'personas.talks'").fetchone()
    try:
        entries = json.loads(row[0]) if row and row[0] else []
    except ValueError:
        return []
    return [entry for entry in (entries if isinstance(entries, list) else [])
            if isinstance(entry, dict) and entry.get("from") and entry.get("at") is not None]


def insert_talk(conn, entry):
    conn.execute("INSERT OR IGNORE INTO talks (at, caller, callee, said, reply, error) VALUES (?, ?, ?, ?, ?, ?)",
                 (float(entry["at"]), str(entry["from"]), str(entry.get("to") or ""), str(entry.get("said") or ""),
                  str(entry.get("reply") or ""), str(entry.get("error") or "")))
