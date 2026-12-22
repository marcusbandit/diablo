"""Everything ever said with Diablo or Milim, kept for good and searchable (#864).

The history is append-only. SQLite triggers in the database itself keep it that way, so no code
path, old or new, can lose a line:

    messages_gone       a row taken out of messages (a retried line, a turn that failed, a
                        standby's unanswered copy) is copied here first, whole, with when.
    message_versions    the text a row had before an update changed it.
    talks               every exchange between Diablo and Milim, in full (hub/talk.py keeps
                        only the newest few in a setting for the bracket).
    steps               every tool call and tool result of the brain's claude sessions, read
                        from their transcripts by hub/transcripts.py.

Those four refuse DELETE. Summaries are added beside the raw turns and never replace them.

Search is SQLite FTS5 over all of it: one full-text table per kind, filled by triggers on
insert and backfilled from the rows already there when a database first meets this code.
The indexed text is folded the way he spells Danish either way: æ to ae, ø to oe, å to aa, and
the tokenizer drops case and accents, so "lænestol", "Laenestol" and "lænestolen" meet.
Every word of a query matches as a prefix; all of them must match, and when none of the stored
lines holds every word, any of them do, best first.
"""

import json
import re

from . import db

FOLDS = (("æ", "ae"), ("ø", "oe"), ("å", "aa"), ("Æ", "AE"), ("Ø", "OE"), ("Å", "AA"))
TOKENIZE = "unicode61 remove_diacritics 2"
STEP_CHARS = 50_000
NOW = "((julianday('now') - 2440587.5) * 86400.0)"
STOP = frozenset((
    "a", "an", "and", "are", "about", "at", "be", "but", "by", "can", "did", "do", "does", "for", "from",
    "had", "has", "have", "he", "her", "him", "his", "how", "i", "in", "is", "it", "its", "me", "my",
    "of", "on", "or", "our", "said", "say", "she", "so", "that", "the", "them", "then", "this", "to",
    "us", "was", "we", "were", "what", "when", "where", "which", "who", "why", "with", "you", "your",
    "og", "en", "et", "er", "jeg", "du", "det", "den", "de", "at", "til", "om", "paa", "med", "for",
    "som", "har", "var", "vi", "hvad", "hvor", "hvem", "min", "mit", "mine", "din", "dit",
))


def fold(text):
    """The search spelling of a text: Danish letters as two, lower case."""
    text = str(text or "")
    for letter, pair in FOLDS:
        text = text.replace(letter, pair)
    return text.lower()


def _fold_sql(expr):
    for letter, pair in FOLDS:
        expr = f"replace({expr}, '{letter}', '{pair}')"
    return expr


def _did(row):
    return f"(CASE WHEN json_valid({row}.meta) THEN json_extract({row}.meta, '$.did') END)"


def _message_body(row):
    return _fold_sql(f"coalesce({row}.text, '') || ' ' || coalesce({_did(row)}, '')")


def _talk_body(row):
    return _fold_sql(f"coalesce({row}.said, '') || ' ' || coalesce({row}.reply, '') || ' ' || coalesce({row}.error, '')")


def _step_body(row):
    return _fold_sql(f"coalesce({row}.tool, '') || ' ' || coalesce({row}.text, '')")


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
                _insert_talk(conn, entry)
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


def _insert_talk(conn, entry):
    conn.execute("INSERT OR IGNORE INTO talks (at, caller, callee, said, reply, error) VALUES (?, ?, ?, ?, ?, ?)",
                 (float(entry["at"]), str(entry["from"]), str(entry.get("to") or ""), str(entry.get("said") or ""),
                  str(entry.get("reply") or ""), str(entry.get("error") or "")))


def add_talk(entry):
    """Keeps one exchange between the personas, in full."""
    with db._lock:
        _insert_talk(db._conn, entry)
        db._conn.commit()


def talks(persona=None):
    """Every kept talk, oldest first, the persona's only when one is given, in talk.record's shape."""
    with db._lock:
        rows = db._conn.execute(
            "SELECT at, caller, callee, said, reply, error FROM talks"
            " WHERE ? IS NULL OR caller = ? OR callee = ? ORDER BY at",
            (persona, persona, persona),
        ).fetchall()
    return [{"at": r["at"], "from": r["caller"], "to": r["callee"], "said": r["said"] or "", "reply": r["reply"] or "",
             **({"error": r["error"]} if r["error"] else {})} for r in rows]


def _whole(value):
    """The text with half a character, as a cut emoji leaves, written as a question mark: SQLite refuses it."""
    return value.encode("utf-8", "replace").decode() if isinstance(value, str) else value


def add_steps(rows, path=None, read=None, persona=None):
    """Keeps tool steps read from a transcript, each call and result once whichever session file
    carried it (a fork repeats its parent's), and how far the file was read. Returns how many were new."""
    with db._lock:
        cur = db._conn.executemany(
            "INSERT OR IGNORE INTO steps (ts, session, persona, call, kind, tool, text) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [tuple(map(_whole, (r.get("ts"), r.get("session"), r.get("persona"), r["call"], r["kind"], r.get("tool"),
                                str(r.get("text") or "")[:STEP_CHARS]))) for r in rows],
        )
        added = max(0, cur.rowcount)
        if path is not None:
            db._conn.execute(
                "INSERT INTO transcript_reads (path, read, persona) VALUES (?, ?, ?)"
                " ON CONFLICT (path) DO UPDATE SET read = excluded.read, persona = coalesce(excluded.persona, persona)",
                (str(path), int(read or 0), _whole(persona)),
            )
        db._conn.commit()
    return added


def transcript_read(path):
    """(bytes read, persona) of one transcript file, (0, None) for a new one."""
    with db._lock:
        row = db._conn.execute("SELECT read, persona FROM transcript_reads WHERE path = ?", (str(path),)).fetchone()
    return (int(row["read"]), row["persona"]) if row else (0, None)


def tool_of(call):
    """The tool name a stored call had, for a result whose call came in an earlier read."""
    with db._lock:
        row = db._conn.execute("SELECT tool FROM steps WHERE call = ? AND kind = 'call'", (_whole(str(call)),)).fetchone()
    return row["tool"] if row else None


def name_results(calls):
    """Gives the tool of these calls, {call: tool}, to a result of theirs kept without one, and to its search row."""
    with db.write() as conn:
        for call, tool in calls.items():
            row = conn.execute("SELECT id FROM steps WHERE call = ? AND kind = 'result' AND coalesce(tool, '') = ''", (_whole(str(call)),)).fetchone()
            if row is not None and tool:
                conn.execute("UPDATE steps SET tool = ? WHERE id = ?", (_whole(tool), row["id"]))
                conn.execute(f"UPDATE steps_fts SET body = (SELECT {_step_body('r')} FROM steps r WHERE r.id = ?) WHERE rowid = ?", (row["id"], row["id"]))


def words(query):
    found = re.findall(r"\w+", fold(query))
    content = [w for w in found if w not in STOP and len(w) > 1]
    return content or [w for w in found if len(w) > 1]


def match(query, every=True):
    """The FTS5 query for a line of words: each a prefix, all of them or any of them."""
    terms = [f'"{w}"*' for w in words(query)]
    return (" AND " if every else " OR ").join(terms)


def _hits(name, select, expression, limit):
    sql = (f"SELECT {select}, bm25({name}) AS score FROM {name} JOIN {SEARCHED[name][0]} r"
           f" ON r.{SEARCHED[name][1]} = {name}.rowid WHERE {name} MATCH ? ORDER BY score LIMIT ?")
    with db._reading() as conn:
        return [dict(row) for row in conn.execute(sql, (expression, limit)).fetchall()]


def search(query, limit=8, steps=5, talk_limit=4):
    """What matches a line of words, best first, in four lists:
        messages    stored lines, any persona, client or section, as db message dicts
        gone        lines taken out of the history since (a retry stored again, a failed turn)
        steps       tool calls and results: ts, persona, kind, tool, text
        talks       exchanges between the personas
    In each list all the words must match; when no row there holds all of them, any of them."""
    found = {"messages": [], "gone": [], "steps": [], "talks": []}
    if not words(query):
        return found
    lists = {
        "messages": lambda e: db._message_rows(_hits("messages_fts", f"r.{db.MESSAGE.replace(', ', ', r.')}", e, limit)),
        "gone": lambda e: db._message_rows(_hits("gone_fts", "r.gone_id, r.gone_at, " + f"r.{db.MESSAGE.replace(', ', ', r.')}",
                                                 e, max(2, limit // 2))),
        "steps": lambda e: _hits("steps_fts", "r.ts, r.persona, r.kind, r.tool, r.text", e, steps),
        "talks": lambda e: [{"at": r["at"], "from": r["caller"], "to": r["callee"], "said": r["said"] or "",
                             "reply": r["reply"] or ""}
                            for r in _hits("talks_fts", "r.at, r.caller, r.callee, r.said, r.reply", e, talk_limit)],
    }
    every, some = match(query, True), match(query, False)
    for name, hits in lists.items():
        # Each list on its own: a tool step holding every word must not hide the lines holding some.
        found[name] = hits(every) or (hits(some) if some != every else [])
    return found


def around(text, query, width=240):
    """The part of a long text around the first word of the query it holds, with ellipses."""
    text = " ".join(str(text or "").split())
    if len(text) <= width:
        return text
    folded, at = [], []
    for i, ch in enumerate(text):
        piece = fold(ch)
        folded.append(piece)
        at.extend([i] * len(piece))
    flat = "".join(folded)
    spots = [flat.find(w) for w in words(query)]
    spots = [s for s in spots if s >= 0]
    if not spots:
        return text[:width - 1].rstrip() + "…"
    centre = at[min(spots)]
    start = max(0, min(centre - width // 3, len(text) - width))
    piece = text[start:start + width].strip()
    return ("…" if start > 0 else "") + piece + ("…" if start + width < len(text) else "")
