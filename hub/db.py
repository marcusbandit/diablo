import contextlib
import json
import os
import shutil
import re
import sqlite3
import threading
import time

from . import changes, cues, grams, historytables, parts, personas, usagedays

_conn = None
MESSAGE = "id, ts, source, role, text, meta, expressive, voiced"
VOICED_KEPT = 120

_SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL,
    source TEXT,
    role TEXT,
    text TEXT,
    meta TEXT
);
CREATE TABLE IF NOT EXISTS facts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL,
    text TEXT,
    tags TEXT
);
CREATE TABLE IF NOT EXISTS fact_marks (
    fact_id INTEGER PRIMARY KEY,
    heard INTEGER,
    stated INTEGER,
    sources TEXT,
    let_go REAL,
    reason TEXT,
    replaced_by INTEGER,
    edited REAL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    name TEXT,
    embedding TEXT,
    threshold REAL
);
CREATE TABLE IF NOT EXISTS workspaces (
    id TEXT PRIMARY KEY,
    name TEXT,
    created REAL
);
CREATE TABLE IF NOT EXISTS ws_chats (
    chat_id TEXT PRIMARY KEY,
    workspace_id TEXT,
    title TEXT,
    state TEXT,
    last_touched REAL,
    created REAL
);
CREATE TABLE IF NOT EXISTS ws_todos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workspace_id TEXT,
    text TEXT,
    state TEXT,
    created REAL
);
CREATE TABLE IF NOT EXISTS devices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT,
    token_hash TEXT UNIQUE,
    created REAL,
    last_seen REAL,
    revoked REAL,
    parent INTEGER,
    waits REAL
);
CREATE TABLE IF NOT EXISTS usage_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL,
    service TEXT,
    model TEXT,
    unit TEXT,
    units REAL,
    tokens_in INTEGER,
    tokens_out INTEGER,
    cost REAL,
    origin TEXT,
    ok INTEGER
);
CREATE INDEX IF NOT EXISTS usage_calls_ts ON usage_calls (ts);
CREATE INDEX IF NOT EXISTS messages_ts ON messages (ts);
CREATE TABLE IF NOT EXISTS threads (
    id TEXT PRIMARY KEY,
    title TEXT,
    descriptor TEXT,
    created REAL,
    last_active REAL,
    state TEXT DEFAULT 'open',
    merged_into TEXT,
    named INTEGER DEFAULT 0,
    described_upto INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    title TEXT,
    kind TEXT,
    kind_source TEXT,
    machine TEXT,
    state TEXT,
    step TEXT,
    started_at REAL,
    finished_at REAL,
    seen_at REAL,
    updated_at REAL,
    links TEXT,
    result TEXT,
    source TEXT
);
CREATE INDEX IF NOT EXISTS tasks_updated ON tasks (updated_at);
CREATE TABLE IF NOT EXISTS questions (
    id TEXT PRIMARY KEY,
    conv TEXT,
    state TEXT,
    created REAL,
    updated REAL,
    data TEXT
);
CREATE INDEX IF NOT EXISTS questions_conv ON questions (conv, state);
CREATE TABLE IF NOT EXISTS pair_codes (
    code_hash TEXT PRIMARY KEY,
    created REAL,
    expires REAL,
    used REAL,
    device_id INTEGER,
    minted_by INTEGER,
    his INTEGER
);
CREATE TABLE IF NOT EXISTS approval_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    target TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    uses INTEGER NOT NULL DEFAULT 0,
    last_used REAL,
    revoked REAL
);
CREATE INDEX IF NOT EXISTS approval_rules_scope ON approval_rules (kind, target, detail);
CREATE TABLE IF NOT EXISTS gate_calls (
    question TEXT PRIMARY KEY,
    digest TEXT NOT NULL,
    created REAL NOT NULL,
    used REAL
);
CREATE INDEX IF NOT EXISTS gate_calls_digest ON gate_calls (digest);
CREATE TABLE IF NOT EXISTS gate_words (
    digest TEXT PRIMARY KEY,
    question TEXT NOT NULL,
    yes TEXT NOT NULL,
    no TEXT NOT NULL,
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS plan_words (
    id INTEGER PRIMARY KEY,
    start TEXT NOT NULL,
    uid TEXT NOT NULL,
    name TEXT NOT NULL,
    title TEXT NOT NULL,
    state TEXT NOT NULL,
    said TEXT NOT NULL,
    moved REAL,
    until REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS plan_told (
    night TEXT PRIMARY KEY,
    plan TEXT NOT NULL,
    teller TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS queued_lines (
    client_id TEXT PRIMARY KEY,
    section TEXT NOT NULL,
    created REAL NOT NULL,
    position REAL NOT NULL,
    state TEXT NOT NULL,
    error TEXT NOT NULL DEFAULT '',
    device TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL
);
"""


def _threads(row):
    """The thread ids of a message row in SQL, none when its meta is no JSON."""
    return f"json_each(CASE WHEN json_valid({row}.meta) THEN {row}.meta ELSE '{{}}' END, '$.threads')"


_LINKS = f"""
CREATE TABLE IF NOT EXISTS message_threads (
    thread NOT NULL,
    message INTEGER NOT NULL,
    PRIMARY KEY (thread, message)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS message_threads_from (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    message INTEGER NOT NULL
);
CREATE TRIGGER IF NOT EXISTS messages_linked AFTER INSERT ON messages BEGIN
    INSERT OR IGNORE INTO message_threads (thread, message)
        SELECT value, new.id FROM {_threads('new')} WHERE value IS NOT NULL;
END;
CREATE TRIGGER IF NOT EXISTS messages_relinked AFTER UPDATE OF meta ON messages
WHEN (CASE WHEN json_valid(old.meta) THEN json_extract(old.meta, '$.threads', '$.threads') END)
    IS NOT (CASE WHEN json_valid(new.meta) THEN json_extract(new.meta, '$.threads', '$.threads') END) BEGIN
    DELETE FROM message_threads WHERE message = old.id AND thread IN (SELECT value FROM {_threads('old')});
    INSERT OR IGNORE INTO message_threads (thread, message)
        SELECT value, new.id FROM {_threads('new')} WHERE value IS NOT NULL;
END;
CREATE TRIGGER IF NOT EXISTS messages_unlinked AFTER DELETE ON messages BEGIN
    DELETE FROM message_threads WHERE message = old.id AND thread IN (SELECT value FROM {_threads('old')});
END;
"""
NOT_LINKED = "INSERT OR REPLACE INTO message_threads_from (id, message) SELECT 1, COALESCE(MAX(id), 0) + 1 FROM messages"

_path = None
MAIN_SOURCES = ("telegram", "fleet", "phone")


def _meta(key):
    """One key of a message's meta in SQL, NULL when the meta is no JSON, so an index over it can always be
    built. SQLite uses such an index only for a query that spells the expression the same way."""
    return f"(CASE WHEN json_valid(meta) THEN json_extract(meta, '$.{key}') END)"


CLIENT_ID = _meta("client_id")
CHAT = _meta("chat")
NOT_WITHDRAWN = "(meta IS NULL OR NOT json_valid(meta) OR json_extract(meta, '$.superseded_by') IS NULL)"
SECTION_OF = f"COALESCE({_meta('section')}, '')"
PERSONA_OF = ("(CASE WHEN meta IS NOT NULL AND json_valid(meta)"
              " AND lower(trim(COALESCE(json_extract(meta, '$.persona'), ''))) = 'milim' THEN 'milim' ELSE 'diablo' END)")

_MESSAGE_INDEXES = f"""
CREATE INDEX IF NOT EXISTS messages_client ON messages ({CLIENT_ID}) WHERE {CLIENT_ID} IS NOT NULL;
CREATE INDEX IF NOT EXISTS messages_chat ON messages ({CHAT}) WHERE {CHAT} IS NOT NULL;
CREATE INDEX IF NOT EXISTS messages_counted ON messages (source, {PERSONA_OF}, {SECTION_OF}) WHERE {NOT_WITHDRAWN};
"""


def _install_links(conn):
    """Makes the links when any part of them is missing, and then has them all filled again: link_messages()."""
    names = re.findall(r"CREATE (?:TABLE|TRIGGER) IF NOT EXISTS (\w+)", _LINKS)
    held = conn.execute(f"SELECT COUNT(*) FROM sqlite_master WHERE name IN ({','.join('?' * len(names))})", names).fetchone()[0]
    if held == len(names) and conn.execute("SELECT 1 FROM message_threads_from").fetchone():
        return
    conn.executescript(f"BEGIN IMMEDIATE; {_LINKS} DELETE FROM message_threads; {NOT_LINKED}; COMMIT;")


def _open(db_path):
    conn = sqlite3.connect(db_path, check_same_thread=False, timeout=15)
    try:
        return _prepare(conn)
    except BaseException:
        conn.close()
        raise


def _prepare(conn):
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA journal_size_limit=67108864")
    parts.upgrade(conn)
    conn.executescript(_SCHEMA + parts.tables())
    add_columns(conn, "messages", {"expressive": "TEXT", "voiced": "TEXT"})
    add_columns(conn, "devices", {"waits": "REAL"})
    add_columns(conn, "pair_codes", {"his": "INTEGER"})
    conn.commit()
    conn.executescript(_MESSAGE_INDEXES)
    _install_links(conn)
    historytables.install(conn)
    changes.trim(conn)
    return conn


def add_columns(conn, table, columns):
    """Columns a database from an older hub lacks, added empty: no row is rewritten. A table that is not there yet is left to its SQL."""
    have = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
    if not have:
        return
    for name, kind in columns.items():
        if name not in have:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")


class _Writing:
    """The lock around _conn. A call that fails inside it takes back what it wrote and has not committed, so
    the next one never commits half of it or waits on a transaction nobody ends."""

    def __init__(self):
        self._held = threading.Lock()
        self.acquire, self.release = self._held.acquire, self._held.release

    def __enter__(self):
        self.acquire()

    def __exit__(self, kind, *_):
        try:
            if kind is not None and _conn is not None:
                with contextlib.suppress(sqlite3.Error):
                    _conn.rollback()
        finally:
            self.release()


_lock = _Writing()


class _Readers:
    """Read connections beside _conn, so a long read never holds _lock and no write waits for it. WAL shows
    each of them every commit made before its read began. Never read inside another read, and never read what
    the same call then writes back: closed() waits until every connection is back, and a write in progress is
    not waited for."""

    IDLE = 4

    def __init__(self):
        self._turn = threading.Condition()
        self._idle = []
        self._out = 0
        self._closing = False

    @contextlib.contextmanager
    def __call__(self):
        with self._turn:
            self._turn.wait_for(lambda: not self._closing)
            path = _path
            conn = None
            while self._idle and conn is None:
                opened, conn = self._idle.pop()
                if opened != path:
                    conn.close()
                    conn = None
            self._out += 1
        good = False
        try:
            if conn is None:
                conn = sqlite3.connect(path, check_same_thread=False, timeout=15)
                conn.row_factory = sqlite3.Row
                conn.create_function("hub_fold", 1, _fold, deterministic=True)
                conn.execute("PRAGMA query_only = 1")
            yield conn
            good = True
        finally:
            with self._turn:
                self._out -= 1
                if good and len(self._idle) < self.IDLE:
                    self._idle.append((path, conn))
                elif conn is not None:
                    conn.close()
                self._turn.notify_all()

    @contextlib.contextmanager
    def closed(self):
        """No read connection is open inside, for swapping the file under them. New reads wait their turn."""
        with self._turn:
            self._turn.wait_for(lambda: not self._closing)
            self._closing = True
            try:
                self._turn.wait_for(lambda: self._out == 0)
                while self._idle:
                    self._idle.pop()[1].close()
                yield
            finally:
                self._closing = False
                self._turn.notify_all()


_reading = _Readers()


def init(db_path):
    global _conn, _path
    with _lock, _reading.closed():
        os.makedirs(os.path.dirname(db_path) or ".", exist_ok=True)
        _conn = _open(db_path)
        _path = db_path
        grams.forget()
        usagedays.forget()


def path():
    return _path


@contextlib.contextmanager
def read():
    """A connection for one read, which waits for nobody and nobody waits for (see _Readers)."""
    with _reading() as conn:
        yield conn


@contextlib.contextmanager
def write():
    """The open database for one write: stored when the block ends, and not at all when it raises."""
    with _lock:
        try:
            yield _conn
        except BaseException:
            _conn.rollback()
            raise
        _conn.commit()


@contextlib.contextmanager
def transaction():
    """A write that owns the database from its first read on, so another process cannot change a row in between."""
    with write() as conn:
        if conn.in_transaction:
            conn.rollback()
        conn.execute("BEGIN IMMEDIATE")
        yield conn


# SQLite steps between looks at stop() during a snapshot: a fraction of a second on the Pi.
SNAPSHOT_CHECK_OPS = 100_000


def snapshot_to(target, stop=None):
    """A consistent copy of the whole database at target, which must not exist.

    When stop() turns true the copy is abandoned with sqlite3.OperationalError."""
    reader = sqlite3.connect(_path, timeout=15)
    try:
        if stop is not None:
            reader.set_progress_handler(lambda: 1 if stop() else 0, SNAPSHOT_CHECK_OPS)
        reader.execute("VACUUM INTO ?", (target,))
    finally:
        reader.close()


BEFORE = ".before"
BESIDE = ("-wal", "-shm")


def _remove(path, suffixes=(*BESIDE, "")):
    for suffix in suffixes:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(path + suffix)


def _keep(path, kept):
    """A second name for a closed database and what is beside it, or a copy on a disk that has no links."""
    for suffix in (*BESIDE, ""):
        if os.path.exists(path + suffix):
            try:
                os.link(path + suffix, kept + suffix)
            except OSError:
                shutil.copy2(path + suffix, kept + suffix)


def _put_back(kept, path):
    """Renaming one name of a file to another name of it leaves both, so the second one goes at the end."""
    _remove(path, BESIDE)
    for suffix in ("", *BESIDE):
        if os.path.exists(kept + suffix):
            os.replace(kept + suffix, path + suffix)
    _remove(kept)


def swap_in(snapshot):
    """Replaces the live database with the file at snapshot and reopens it. When that fails, the one before is put back:
    it keeps a second name until the new one is open, so its own name is never without a database."""
    global _conn
    kept = _path + BEFORE
    with _lock, _reading.closed():
        _remove(kept)
        _conn.close()
        try:
            _keep(_path, kept)
            try:
                _remove(_path, BESIDE)
                os.replace(snapshot, _path)
                _conn = _open(_path)
            except BaseException:
                _put_back(kept, _path)
                raise
        except BaseException:
            _conn = _open(_path)
            raise
        finally:
            grams.forget()
            usagedays.forget()
        _remove(kept)


def max_ids():
    with _lock:
        message = _conn.execute("SELECT COALESCE(MAX(id), 0) FROM messages").fetchone()[0]
        seq = _conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'messages'").fetchone()
        fact = _conn.execute("SELECT COALESCE(MAX(id), 0) FROM facts").fetchone()[0]
    return max(message, seq[0] if seq else 0), fact


def log_changes():
    """Makes sure every change is logged for a standby (hub/changes.py). False when that cannot be."""
    with _lock:
        return changes.ensure(_conn)


def last_change():
    """(seq, mark) of the last logged change, None when this database has no log."""
    with _lock:
        return changes.last(_conn)


def changes_since(after, mark):
    """Every row changed after that line of the log, or None when only a whole copy will do."""
    return changes.delta(_path, after, mark) if log_changes() else None


def _drop_links(conn, found):
    """A main hub from before the thread links sends none, and no trigger makes them on a mirror: link_messages()
    fills them if this one is ever the main hub."""
    if "message_threads" not in found["counts"]:
        conn.execute("DELETE FROM message_threads")
        conn.execute(NOT_LINKED)


def take_changes(found):
    """Writes what changes_since() gave on the main hub into this mirror, or raises changes.Apart."""
    with _lock:
        changes.apply(_conn, found, historytables.SEARCHED, _drop_links)
        usagedays.forget()
        for hook in parts.hooks("rows replaced"):
            hook()


def start_messages_at(first_id):
    """The next message gets first_id, as long as no stored message is higher."""
    with _lock:
        _conn.execute("DELETE FROM sqlite_sequence WHERE name = 'messages'")
        _conn.execute("INSERT INTO sqlite_sequence (name, seq) VALUES ('messages', ?)", (first_id - 1,))
        _conn.commit()


def count_since(first_message, first_fact):
    with _reading() as conn:
        messages = conn.execute("SELECT COUNT(*) FROM messages WHERE id >= ?", (first_message,)).fetchone()[0]
        facts = conn.execute("SELECT COUNT(*) FROM facts WHERE id >= ?", (first_fact,)).fetchone()[0]
    return messages, facts


def written_since(first_message, first_fact):
    with _reading() as conn:
        messages = conn.execute(
            f"SELECT {MESSAGE} FROM messages WHERE id >= ? ORDER BY id",
            (first_message,),
        ).fetchall()
        facts = conn.execute(
            "SELECT id, ts, text, tags FROM facts WHERE id >= ? ORDER BY id", (first_fact,)
        ).fetchall()
    messages = _message_rows(messages)
    facts = [dict(row) for row in facts]
    for fact in facts:
        fact["tags"] = json.loads(fact["tags"]) if fact["tags"] else []
    return messages, facts


def _drop_unanswered(client_id, section, before):
    rows = _conn.execute(
        f"SELECT id, role FROM messages WHERE id < ? AND {CLIENT_ID} = ?"
        " AND json_extract(meta, '$.section') IS ?",
        (before, client_id, section),
    ).fetchall()
    if any(row["role"] == "assistant" for row in rows):
        return
    for row in rows:
        _conn.execute("DELETE FROM messages WHERE id = ?", (row["id"],))


def replay(messages, facts):
    """Stores rows another host wrote, keeping their ids and times. Rows already here are
    skipped, so a replay can be repeated. Returns the stored messages."""
    stored = []
    with _lock:
        for m in messages:
            meta = _stored_meta(m.get("meta"))
            row = _conn.execute("SELECT role, text FROM messages WHERE id = ?", (m["id"],)).fetchone()
            if row is not None and (row["role"], row["text"]) == (m["role"], m["text"]):
                continue
            if row is not None and _conn.execute(
                "SELECT 1 FROM messages WHERE ts = ? AND role = ? AND text = ?", (m["ts"], m["role"], m["text"])
            ).fetchone():
                continue
            client_id = (m.get("meta") or {}).get("client_id")
            if m["role"] == "user" and client_id is not None:
                _drop_unanswered(str(client_id), (m.get("meta") or {}).get("section"), m["id"])
            cur = _conn.execute(
                "INSERT INTO messages (id, ts, source, role, text, meta, expressive, voiced) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (None if row is not None else m["id"], m["ts"], m["source"], m["role"], m["text"], meta,
                 m.get("expressive"), json.dumps(m["voiced"]) if m.get("voiced") else None),
            )
            stored.append({**m, "id": cur.lastrowid})
        for f in facts:
            tags = json.dumps(f.get("tags") or [])
            if _conn.execute("SELECT 1 FROM facts WHERE ts = ? AND text = ?", (f["ts"], f["text"])).fetchone():
                continue
            _conn.execute("INSERT INTO facts (ts, text, tags) VALUES (?, ?, ?)", (f["ts"], f["text"], tags))
        _conn.commit()
        if stored:
            grams.forget()
    for m in stored:
        for listener in list(listeners):
            try:
                listener(m["id"], m["source"], m.get("meta"))
            except Exception:
                pass
    return stored


listeners = []


def _stored_meta(meta):
    """A message's meta as the JSON it is kept as. NaN and Infinity are no JSON, so they become null:
    json_valid refuses the whole meta otherwise, and the line is not found by its client id."""
    if meta is None:
        return None
    try:
        return json.dumps(meta, allow_nan=False)
    except ValueError:
        return json.dumps(json.loads(json.dumps(meta), parse_constant=lambda _: None))


def add_message(source, role, text, meta):
    """A reply the model wrote is a cues.Line and is stored twice: text without its expression cues, and
    expressive exactly as written. Any other text has no expressive version."""
    expressive = text.expressive if isinstance(text, cues.Line) else None
    with _lock:
        cur = _conn.execute(
            "INSERT INTO messages (ts, source, role, text, meta, expressive) VALUES (?, ?, ?, ?, ?, ?)",
            (time.time(), source, role, str(text) if text is not None else None,
             _stored_meta(meta), expressive),
        )
        _conn.commit()
        message_id = cur.lastrowid
    for listener in list(listeners):
        try:
            listener(message_id, source, meta)
        except Exception:
            pass
    return message_id


def delete_message(message_id):
    """Takes a line out of the history, as for a retried or failed turn. A trigger keeps the whole row
    in messages_gone first, where thread_history still finds it (hub/history.py)."""
    with _lock:
        _conn.execute("DELETE FROM messages WHERE id = ?", (message_id,))
        _conn.commit()


def supersede(message_ids, by):
    """Marks messages as replaced by message `by`: an edit withdrew them, or an answer again replaced a reply."""
    if not message_ids:
        return
    with _lock:
        _conn.executemany(
            "UPDATE messages SET meta = json_set(COALESCE(meta, '{}'), '$.superseded_by', ?) WHERE id = ?",
            [(by, message_id) for message_id in message_ids],
        )
        _conn.commit()


def set_answered_by(message_ids, reply_id):
    """Writes meta.answered_by on lines of his that the reply to an earlier line answers too (hub/followup.py)."""
    with _lock:
        _conn.executemany(
            "UPDATE messages SET meta = json_set(COALESCE(meta, '{}'), '$.answered_by', ?) WHERE id = ?",
            [(reply_id, message_id) for message_id in message_ids if message_id is not None],
        )
        _conn.commit()


def set_message_origin(message_id, origin):
    """Writes meta.origin on one message: where the line came from (hub/origin.py)."""
    with _lock:
        _conn.execute(
            "UPDATE messages SET meta = json_set(COALESCE(meta, '{}'), '$.origin', json(?)) WHERE id = ?",
            (json.dumps(origin), message_id),
        )
        _conn.commit()


def add_voiced(message_id, rows):
    """Adds what a voice was sent for a reply (hub/voiced.py), in the order it was said. A line the same
    voice already said, such as a message heard twice, is kept once."""
    with _lock:
        row = _conn.execute("SELECT voiced FROM messages WHERE id = ? AND role = 'assistant'", (message_id,)).fetchone()
        if row is None:
            return False
        kept = json.loads(row["voiced"]) if row["voiced"] else []
        seen = {(r["text"], r["engine"], r["model"]) for r in kept}
        for new in rows:
            key = (new["text"], new["engine"], new["model"])
            if key not in seen:
                seen.add(key)
                kept.append(new)
        kept = sorted(kept, key=lambda r: r["at"])[:VOICED_KEPT]
        _conn.execute("UPDATE messages SET voiced = ? WHERE id = ?", (json.dumps(kept), message_id))
        _conn.commit()
    return True


def set_message_cut(message_id, cut):
    """Writes meta.cut_off on one reply: the owner stopped it while it was spoken (hub/cutoffs.py)."""
    with _lock:
        _conn.execute(
            "UPDATE messages SET meta = json_set(COALESCE(meta, '{}'), '$.cut_off', json(?)) WHERE id = ?",
            (json.dumps(cut), message_id),
        )
        _conn.commit()


def clear_message_cut(message_id):
    """Takes meta.cut_off away: he heard the rest of the reply later."""
    with _lock:
        _conn.execute("UPDATE messages SET meta = json_remove(meta, '$.cut_off') WHERE id = ? AND meta IS NOT NULL", (message_id,))
        _conn.commit()


def set_voice_place(message_id, place):
    """Writes meta.voice_place on one reply, how far the voice got (hub/heard.py), or takes it away with None."""
    with _lock:
        if place is None:
            _conn.execute("UPDATE messages SET meta = json_remove(meta, '$.voice_place') WHERE id = ? AND meta IS NOT NULL", (message_id,))
        else:
            _conn.execute("UPDATE messages SET meta = json_set(COALESCE(meta, '{}'), '$.voice_place', json(?)) WHERE id = ?",
                          (json.dumps(place), message_id))
        _conn.commit()


def set_aloud(message_id, aloud):
    """Writes meta.aloud on one reply, how much of it was played: {"state", "at"} (hub/heard.py)."""
    with _lock:
        _conn.execute("UPDATE messages SET meta = json_set(COALESCE(meta, '{}'), '$.aloud', json(?)) WHERE id = ?",
                      (json.dumps(aloud), message_id))
        _conn.commit()


def reply_by_client_id(client_id):
    """The newest stored reply to the line a client sent with this id, or None."""
    with _reading() as conn:
        row = conn.execute(
            f"SELECT id, meta FROM messages WHERE role = 'assistant' AND {CLIENT_ID} = ?"
            " ORDER BY id DESC LIMIT 1",
            (str(client_id),),
        ).fetchone()
    if row is None:
        return None
    return {"id": row["id"], "meta": json.loads(row["meta"]) if row["meta"] else {}}


def answers_to(question_id):
    """The stored messages whose meta says they answer this question."""
    with _reading() as conn:
        rows = conn.execute(
            "SELECT id, meta FROM messages WHERE json_extract(meta, '$.answers') = ?", (str(question_id),)
        ).fetchall()
    return [{"id": row["id"], "meta": json.loads(row["meta"]) if row["meta"] else {}} for row in rows]


def change_message_meta(message_id, change):
    """Gives a stored message the meta that change(meta) returns, None for no change. Nothing else writes the
    message between the read and the write, in this process or another."""
    with _lock:
        _conn.execute("BEGIN IMMEDIATE")
        try:
            row = _conn.execute("SELECT meta FROM messages WHERE id = ?", (message_id,)).fetchone()
            meta = None if row is None else change(json.loads(row["meta"]) if row["meta"] else {})
            if meta is not None:
                _conn.execute("UPDATE messages SET meta = ? WHERE id = ?", (_stored_meta(meta), message_id))
            _conn.commit()
        except BaseException:
            _conn.rollback()
            raise


def by_client_id(client_id, section):
    """The stored user message and reply for a phone message id, or None for each."""
    with _reading() as conn:
        rows = conn.execute(
            f"SELECT {MESSAGE} FROM messages"
            f" WHERE {CLIENT_ID} = ? AND json_extract(meta, '$.section') = ?"
            " ORDER BY id ASC",
            (str(client_id), section),
        ).fetchall()
    found = {"user": None, "assistant": None}
    for row in rows:
        message = _message_rows([row])[0]
        if found.get(message["role"], 1) is None:
            found[message["role"]] = message
    return found["user"], found["assistant"]


def get_messages(limit, source=None):
    with _reading() as conn:
        rows = conn.execute(
            f"SELECT {MESSAGE} FROM messages"
            " WHERE (? IS NULL OR source = ?) ORDER BY id DESC LIMIT ?",
            (source, source, limit),
        ).fetchall()
    return _message_rows(reversed(rows))


def messages_since(since, limit=500):
    """Every stored message from since on, oldest first, across every source and conversation."""
    with _reading() as conn:
        rows = conn.execute(
            f"SELECT {MESSAGE} FROM messages WHERE id IN"
            " (SELECT id FROM messages WHERE ts >= ? ORDER BY +id DESC LIMIT ?) ORDER BY id DESC",
            (since, limit),
        ).fetchall()
    return _message_rows(reversed(rows))


def messages_around(at, seconds, limit=40):
    """The stored messages from around a moment, oldest first, the newest of them when there are more."""
    with _reading() as conn:
        rows = conn.execute(f"SELECT {MESSAGE} FROM messages WHERE ts BETWEEN ? AND ? ORDER BY id DESC LIMIT ?",
                            (at - seconds, at + seconds, limit)).fetchall()
    return _message_rows(reversed(rows))


STAGES = ("mentioned", "learned", "confirmed", "let_go")
REASONS = ("replaced", "stale", "contradicted")
SOURCES_KEPT = 8
_FACTS = ("SELECT f.id, f.ts, f.text, f.tags, m.heard, m.stated, m.sources, m.let_go, m.reason, m.replaced_by, m.edited"
          " FROM facts f LEFT JOIN fact_marks m ON m.fact_id = f.id")
_SCOPES = {"kept": "m.let_go IS NULL", "let_go": "m.let_go IS NOT NULL", "all": "1"}


def _fact(row):
    """A fact with how sure he is of it. A fact from before the marks were kept counts as told
    outright unless the memory pass tagged it learned, and as heard once."""
    fact = dict(row)
    fact["tags"] = json.loads(fact["tags"]) if fact["tags"] else []
    fact["heard"] = int(fact["heard"] or 1)
    stated = fact["stated"]
    fact["stated"] = bool(stated) if stated is not None else "learned" not in fact["tags"]
    try:
        sources = json.loads(fact["sources"] or "[]")
    except ValueError:
        sources = []
    fact["sources"] = [int(x) for x in sources if isinstance(x, int)]
    fact["stage"] = stage(fact)
    return fact


def stage(fact):
    if fact.get("let_go"):
        return "let_go"
    if fact.get("stated"):
        return "confirmed"
    return "learned" if int(fact.get("heard") or 1) >= 2 else "mentioned"


def _like(q):
    escaped = str(q).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _mark(fact_id, **fields):
    _conn.execute("INSERT OR IGNORE INTO fact_marks (fact_id) VALUES (?)", (fact_id,))
    if fields:
        sets = ", ".join(f"{key} = ?" for key in fields)
        _conn.execute(f"UPDATE fact_marks SET {sets} WHERE fact_id = ?", (*fields.values(), fact_id))


def _one(fact_id):
    row = _conn.execute(_FACTS + " WHERE f.id = ?", (fact_id,)).fetchone()
    return _fact(row) if row else None


def _with_source(sources, source):
    if source is None:
        return sources
    try:
        source = int(source)
    except (TypeError, ValueError):
        return sources
    return [x for x in sources if x != source][-(SOURCES_KEPT - 1):] + [source]


def add_fact(text, tags, stated=False, source=None, heard=1):
    with _lock:
        fact_id = _insert_fact(text, tags, stated=stated, source=source, heard=heard)
        _conn.commit()
        return fact_id


def update_fact(fact_id, text, tags):
    with _lock:
        _conn.execute(
            "UPDATE facts SET ts = ?, text = ?, tags = ? WHERE id = ?",
            (time.time(), text, json.dumps(tags), fact_id),
        )
        _conn.commit()


def get_fact(fact_id):
    with _lock:
        return _one(fact_id)


def _like_text(text):
    row = _conn.execute(
        _FACTS + " WHERE lower(trim(f.text)) = lower(trim(?)) ORDER BY m.let_go IS NOT NULL, f.id DESC LIMIT 1",
        (str(text or ""),),
    ).fetchone()
    return _fact(row) if row else None


def fact_like(text):
    """The stored fact with this text, ignoring case and spaces at the ends: a kept one before one let go."""
    with _lock:
        return _like_text(text)


def same_fact(text):
    found = fact_like(text)
    return found["id"] if found and found["stage"] != "let_go" else None


def hear_fact(fact_id, source=None):
    """He heard a fact again: once is a guess, twice is learned."""
    with _lock:
        fact = _one(fact_id)
        if fact is None:
            return None
        _mark(fact_id, heard=fact["heard"] + 1, sources=json.dumps(_with_source(fact["sources"], source)))
        _conn.commit()
        return _one(fact_id)


def _insert_fact(text, tags, stated=False, source=None, heard=1):
    cur = _conn.execute("INSERT INTO facts (ts, text, tags) VALUES (?, ?, ?)", (time.time(), text, json.dumps(tags)))
    _mark(cur.lastrowid, heard=heard, stated=int(bool(stated)), sources=json.dumps(_with_source([], source)))
    return cur.lastrowid


def state_fact(text, tags, source=None):
    """A fact he was told outright: the same text kept or let go becomes confirmed, otherwise a new one.
    The lookup and the write hold the lock together, so two saves of one sentence store it once."""
    text = " ".join(str(text or "").split())
    tags = list(tags or [])
    with _lock:
        found = _like_text(text)
        if found is None:
            fact_id = _insert_fact(text, tags, stated=True, source=source)
        else:
            fact_id = found["id"]
            merged = personas.merged_tags(found["tags"], tags)
            if merged != found["tags"]:
                _conn.execute("UPDATE facts SET tags = ? WHERE id = ?", (json.dumps(merged), fact_id))
            _mark(fact_id, stated=1, heard=found["heard"] + 1, let_go=None, reason=None, replaced_by=None,
                  sources=json.dumps(_with_source(found["sources"], source)))
        _conn.commit()
    return fact_id


def heard_fact(text, tags, source=None):
    """A fact a machine picked out of a conversation: heard again when it is kept, left alone when it
    was let go, otherwise a new guess."""
    text = " ".join(str(text or "").split())
    with _lock:
        found = _like_text(text)
        if found is None:
            fact_id = _insert_fact(text, list(tags or []), source=source)
        else:
            fact_id = found["id"]
            if found["stage"] != "let_go":
                _mark(fact_id, heard=found["heard"] + 1, sources=json.dumps(_with_source(found["sources"], source)))
        _conn.commit()
    return fact_id


def edit_fact(fact_id, text, tags=None):
    """The owner wrote it himself, so it counts as told outright."""
    with _lock:
        fact = _one(fact_id)
        if fact is None:
            return None
        now = time.time()
        _conn.execute("UPDATE facts SET ts = ?, text = ?, tags = ? WHERE id = ?",
                      (now, text, json.dumps(fact["tags"] if tags is None else tags), fact_id))
        _mark(fact_id, stated=1, edited=now)
        _conn.commit()
        return _one(fact_id)


def confirm_fact(fact_id):
    """He was told it is right: told outright, and back from let go if it was there."""
    with _lock:
        if _one(fact_id) is None:
            return None
        _mark(fact_id, stated=1, let_go=None, reason=None, replaced_by=None)
        _conn.commit()
        return _one(fact_id)


def let_go(fact_id, reason, replaced_by=None):
    """Archives a fact with why: replaced, stale (no longer true) or contradicted (never true)."""
    if reason not in REASONS:
        raise ValueError(f"reason must be one of {', '.join(REASONS)}")
    with _lock:
        if _one(fact_id) is None:
            return None
        _mark(fact_id, let_go=time.time(), reason=reason, replaced_by=replaced_by)
        _conn.commit()
        return _one(fact_id)


def restore_fact(fact_id):
    with _lock:
        if _one(fact_id) is None:
            return None
        _mark(fact_id, let_go=None, reason=None, replaced_by=None)
        _conn.commit()
        return _one(fact_id)


def facts_let_go(ids):
    ids = [int(x) for x in ids]
    if not ids:
        return []
    marks = ",".join("?" for _ in ids)
    with _lock:
        rows = _conn.execute(_FACTS + f" WHERE m.let_go IS NOT NULL AND f.id IN ({marks})", ids).fetchall()
    return [_fact(row) for row in rows]


def facts_replaced_by(fact_id):
    with _lock:
        rows = _conn.execute(_FACTS + " WHERE m.replaced_by = ? ORDER BY m.let_go DESC", (fact_id,)).fetchall()
    return [_fact(row) for row in rows]


_SEES = ("NOT EXISTS (SELECT 1 FROM json_each(CASE WHEN json_valid(f.tags) THEN f.tags ELSE '[]' END)"
         " WHERE lower(json_each.value) LIKE 'persona/%' AND lower(json_each.value) IN ('persona/diablo', 'persona/milim')"
         " AND lower(json_each.value) != ?)")


def get_facts(q=None, limit=20, scope="kept", persona=None):
    """Newest first. A limit of None reads every match. With a persona, only the facts she reads:
    the shared layer and her own (hub/personas.py)."""
    where = [_SCOPES.get(scope, _SCOPES["kept"])]
    args = []
    if persona:
        where.append(_SEES)
        args.append(personas.own_tag(persona))
    if q:
        where.append("(f.text LIKE ? ESCAPE '\\' OR f.tags LIKE ? ESCAPE '\\')")
        args += [_like(q), _like(q)]
    with _lock:
        rows = _conn.execute(
            _FACTS + " WHERE " + " AND ".join(where) + " ORDER BY f.id DESC LIMIT ?", (*args, -1 if limit is None else limit)
        ).fetchall()
    return [_fact(row) for row in rows]


def fact_counts():
    with _lock:
        rows = _conn.execute(_FACTS).fetchall()
    counts = dict.fromkeys(STAGES, 0)
    for row in rows:
        counts[_fact(row)["stage"]] += 1
    return counts


def get_facts_tagged(tag, limit=8):
    with _lock:
        rows = _conn.execute(
            _FACTS + " WHERE m.let_go IS NULL AND EXISTS"
            " (SELECT 1 FROM json_each(f.tags) WHERE json_each.value = ?)"
            " ORDER BY f.id DESC LIMIT ?",
            (tag, limit),
        ).fetchall()
    return [_fact(row) for row in rows]


def messages_by_id(ids):
    ids = [int(x) for x in ids]
    if not ids:
        return []
    marks = ",".join("?" for _ in ids)
    with _reading() as conn:
        rows = conn.execute(
            f"SELECT {MESSAGE} FROM messages WHERE id IN ({marks}) ORDER BY id", ids
        ).fetchall()
    return _message_rows(rows)


def section_messages(section, after=0, limit=100, main_sources=(), before=0):
    marks = ",".join("?" for _ in main_sources)
    main = (
        f" OR (json_extract(meta, '$.section') IS NULL AND source IN ({marks}))"
        if section == "diablo" and main_sources else ""
    )
    with _reading() as conn:
        rows = conn.execute(
            f"SELECT {MESSAGE} FROM messages"
            f" WHERE id > ? AND (? <= 0 OR id < ?) AND (json_extract(meta, '$.section') = ?{main})"
            f" ORDER BY id {'DESC' if after <= 0 else 'ASC'} LIMIT ?",
            (after, before, before, section, *(main_sources if main else ()), limit),
        ).fetchall()
    messages = _message_rows(rows)
    if after <= 0:
        messages.reverse()
    return messages


def get_setting(key):
    with _reading() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def get_all_settings():
    with _reading() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    return [dict(row) for row in rows]


def set_setting(key, value):
    with _lock:
        _conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        _conn.commit()


def set_profile(name, embedding_json, threshold):
    with _lock:
        _conn.execute(
            "INSERT INTO profile (id, name, embedding, threshold) VALUES (1, ?, ?, ?)"
            " ON CONFLICT(id) DO UPDATE SET name = excluded.name,"
            " embedding = excluded.embedding, threshold = excluded.threshold",
            (name, embedding_json, threshold),
        )
        _conn.commit()


def get_profile():
    with _lock:
        row = _conn.execute(
            "SELECT name, embedding, threshold FROM profile WHERE id = 1"
        ).fetchone()
    if row is None:
        return None
    return {
        "name": row["name"],
        "embedding": json.loads(row["embedding"]) if row["embedding"] else [],
        "threshold": row["threshold"],
    }


def create_workspace(ws_id, name):
    with _lock:
        _conn.execute(
            "INSERT INTO workspaces (id, name, created) VALUES (?, ?, ?)"
            " ON CONFLICT(id) DO NOTHING",
            (ws_id, name, time.time()),
        )
        _conn.commit()


def upsert_chat(chat_id, workspace_id, title, state="idle"):
    now = time.time()
    with _lock:
        _conn.execute(
            "INSERT INTO ws_chats (chat_id, workspace_id, title, state, last_touched, created)"
            " VALUES (?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(chat_id) DO UPDATE SET"
            " workspace_id = excluded.workspace_id,"
            " state = excluded.state, last_touched = excluded.last_touched",
            (chat_id, workspace_id, title, state, now, now),
        )
        _conn.commit()


def set_chat_state(chat_id, state):
    with _lock:
        _conn.execute(
            "UPDATE ws_chats SET state = ?, last_touched = ? WHERE chat_id = ?",
            (state, time.time(), chat_id),
        )
        _conn.commit()


def list_workspaces(include_settled=True):
    with _lock:
        ws_rows = _conn.execute(
            "SELECT id, name, created FROM workspaces ORDER BY created"
        ).fetchall()
        chat_rows = _conn.execute(
            "SELECT chat_id, workspace_id, title, state, last_touched FROM ws_chats"
            " ORDER BY last_touched"
        ).fetchall()
    chats_by_ws = {}
    for row in chat_rows:
        chats_by_ws.setdefault(row["workspace_id"], []).append(
            {
                "chat_id": row["chat_id"],
                "title": row["title"],
                "state": row["state"],
                "last_touched": row["last_touched"],
            }
        )
    return [
        {"id": w["id"], "name": w["name"], "created": w["created"], "chats": chats_by_ws.get(w["id"], [])}
        for w in ws_rows
    ]


def set_chat_settled(chat_id, settled):
    with _lock:
        row = _conn.execute("SELECT state FROM ws_chats WHERE chat_id = ?", (chat_id,)).fetchone()
        if row is None:
            return False
        new_state = "settled" if settled else "idle"
        _conn.execute(
            "UPDATE ws_chats SET state = ? WHERE chat_id = ?",
            (new_state, chat_id),
        )
        _conn.commit()
        return True


def chat_messages(chat_id, limit=100):
    with _reading() as conn:
        rows = conn.execute(
            f"SELECT {MESSAGE} FROM messages"
            f" WHERE {CHAT} = ? ORDER BY id ASC LIMIT ?",
            (chat_id, limit),
        ).fetchall()
    return _message_rows(rows)


def add_todo(ws_id, text):
    with _lock:
        cur = _conn.execute(
            "INSERT INTO ws_todos (workspace_id, text, state, created) VALUES (?, ?, 'open', ?)",
            (ws_id, text, time.time()),
        )
        _conn.commit()
        return cur.lastrowid


def get_todos(ws_id):
    with _lock:
        rows = _conn.execute(
            "SELECT id, text, state, created FROM ws_todos"
            " WHERE workspace_id = ? ORDER BY state DESC, id ASC",
            (ws_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def set_todo(todo_id, state):
    with _lock:
        _conn.execute("UPDATE ws_todos SET state = ? WHERE id = ?", (state, todo_id))
        _conn.commit()


def remove_todo(todo_id):
    with _lock:
        _conn.execute("DELETE FROM ws_todos WHERE id = ?", (todo_id,))
        _conn.commit()


def has_rows(table):
    with _lock:
        return _conn.execute(f"SELECT EXISTS (SELECT 1 FROM {table})").fetchone()[0] == 1


TASK_COLS = ("id", "title", "kind", "kind_source", "machine", "state", "step", "started_at", "finished_at",
             "seen_at", "updated_at", "links", "result", "source")


def _task_row(row):
    """The question a waiting card carries rides in the links json as "ask", so it needs no column."""
    task = dict(row)
    try:
        task["links"] = json.loads(task["links"]) if task["links"] else {}
    except ValueError:
        task["links"] = {}
    if not isinstance(task["links"], dict):
        task["links"] = {}
    ask = task["links"].pop("ask", None)
    task["ask"] = ask if isinstance(ask, dict) else None
    return task


def get_task(task_id):
    with _lock:
        row = _conn.execute(f"SELECT {', '.join(TASK_COLS)} FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return _task_row(row) if row else None


def put_task(task):
    row = dict(task)
    links = {k: v for k, v in (row.get("links") or {}).items() if k != "ask"}
    if row.get("ask"):
        links["ask"] = row["ask"]
    row["links"] = json.dumps(links, sort_keys=True)
    values = [row.get(col) for col in TASK_COLS]
    with _lock:
        _conn.execute(
            f"INSERT INTO tasks ({', '.join(TASK_COLS)}) VALUES ({', '.join('?' for _ in TASK_COLS)})"
            f" ON CONFLICT(id) DO UPDATE SET {', '.join(f'{c} = excluded.{c}' for c in TASK_COLS[1:])}",
            values,
        )
        _conn.commit()


def list_tasks(states=None, limit=200):
    query = f"SELECT {', '.join(TASK_COLS)} FROM tasks"
    args = []
    if states:
        query += f" WHERE state IN ({','.join('?' for _ in states)})"
        args.extend(states)
    query += " ORDER BY updated_at DESC LIMIT ?"
    args.append(limit)
    with _lock:
        rows = _conn.execute(query, args).fetchall()
    return [_task_row(row) for row in rows]


def prune_tasks(before):
    with _lock:
        _conn.execute("DELETE FROM tasks WHERE state IN ('done', 'failed') AND COALESCE(finished_at, updated_at) < ?", (before,))
        _conn.commit()


def add_pair_code(code_hash, expires, minted_by=None, his=False):
    with _lock:
        _conn.execute("DELETE FROM pair_codes WHERE expires < ?", (time.time() - 86400,))
        _conn.execute(
            "INSERT INTO pair_codes (code_hash, created, expires, minted_by, his) VALUES (?, ?, ?, ?, ?)",
            (code_hash, time.time(), expires, minted_by, int(his)),
        )
        _conn.commit()


def pair_code(code_hash):
    with _lock:
        row = _conn.execute(
            "SELECT p.code_hash, p.expires, p.used, p.device_id, d.name AS device_name, d.waits FROM pair_codes p"
            " LEFT JOIN devices d ON d.id = p.device_id WHERE p.code_hash = ?",
            (code_hash,),
        ).fetchone()
    return dict(row) if row else None


def redeem_pair_code(code_hash, name, token_hash, his=False, first=True):
    """Marks a live code used and creates its device in one step; None when the code is not live. The device waits for
    his approval unless he made the code, it is his by itself (his), or no device was ever his and first lets that count."""
    now = time.time()
    with _lock:
        cur = _conn.execute(
            "UPDATE pair_codes SET used = ? WHERE code_hash = ? AND used IS NULL AND expires > ?",
            (now, code_hash, now),
        )
        if cur.rowcount != 1:
            _conn.rollback()
            return None
        minted_by, made = _conn.execute("SELECT minted_by, his FROM pair_codes WHERE code_hash = ?", (code_hash,)).fetchone()
        device = _add_device(name, token_hash, now, his or made, first, minted_by)
        _conn.execute("UPDATE pair_codes SET device_id = ? WHERE code_hash = ?", (device, code_hash))
        _conn.commit()
    return device


def _add_device(name, token_hash, now, his, first, parent=None):
    first = first and _conn.execute("SELECT 1 FROM devices WHERE waits IS NULL LIMIT 1").fetchone() is None
    return _conn.execute(
        "INSERT INTO devices (name, token_hash, created, last_seen, parent, waits) VALUES (?, ?, ?, ?, ?, ?)",
        (name, token_hash, now, now, parent, None if his or first else now),
    ).lastrowid


def ever_his():
    """Whether a device was ever his, one locked out since included."""
    with _lock:
        return _conn.execute("SELECT 1 FROM devices WHERE waits IS NULL LIMIT 1").fetchone() is not None


def create_device(name, token_hash, first=True):
    """Creates a device with no code, for a browser the tailnet door let in. It waits for his approval like one paired
    with the hub's own token."""
    with _lock:
        device = _add_device(name, token_hash, time.time(), False, first)
        _conn.commit()
    return device


def any_device_his():
    """Whether a device counts as his now."""
    with _lock:
        return _conn.execute("SELECT 1 FROM devices WHERE waits IS NULL AND revoked IS NULL LIMIT 1").fetchone() is not None


def approve_device(device_id):
    """The device counts as his from now on. False when there is no such device waiting."""
    with _lock:
        done = _conn.execute("UPDATE devices SET waits = NULL WHERE id = ? AND revoked IS NULL AND waits IS NOT NULL", (device_id,)).rowcount
        _conn.commit()
    return done > 0


def burn_pair_codes():
    with _lock:
        _conn.execute("UPDATE pair_codes SET expires = ? WHERE used IS NULL AND expires > ?", (time.time(), time.time()))
        _conn.commit()


def end_pair_code(code_hash):
    """Ends one code that was not used."""
    with _lock:
        _conn.execute("UPDATE pair_codes SET expires = ? WHERE code_hash = ? AND used IS NULL", (time.time(), code_hash))
        _conn.commit()


def device_by_token(token_hash):
    with _lock:
        row = _conn.execute(
            "SELECT id, name, created, last_seen, waits FROM devices WHERE token_hash = ? AND revoked IS NULL",
            (token_hash,),
        ).fetchone()
    return dict(row) if row else None


def proof_keys():
    """The hashes of every token there ever was, one that was revoked too: his hub has to tell that app so."""
    with _lock:
        rows = _conn.execute("SELECT token_hash FROM devices ORDER BY revoked IS NOT NULL, last_seen DESC").fetchall()
    return [row[0] for row in rows if row[0]]


def touch_device(device_id):
    with _lock:
        _conn.execute("UPDATE devices SET last_seen = ? WHERE id = ?", (time.time(), device_id))
        _conn.commit()


def list_devices():
    with _lock:
        rows = _conn.execute(
            "SELECT id, name, created, last_seen, waits FROM devices WHERE revoked IS NULL ORDER BY id"
        ).fetchall()
    return [dict(row) for row in rows]


def revoke_device(device_id):
    """Revokes a device and every device paired with a code it made; returns the revoked ids."""
    with _lock:
        rows = _conn.execute(
            "WITH RECURSIVE tree(id) AS (SELECT id FROM devices WHERE id = ? AND revoked IS NULL"
            " UNION SELECT d.id FROM devices d JOIN tree t ON d.parent = t.id WHERE d.revoked IS NULL)"
            " SELECT id FROM tree",
            (device_id,),
        ).fetchall()
        ids = [row[0] for row in rows]
        _conn.executemany("UPDATE devices SET revoked = ? WHERE id = ?", [(time.time(), i) for i in ids])
        _conn.commit()
    return ids


def add_usage(ts, service, model, unit, units, tokens_in, tokens_out, cost, origin, ok):
    with _lock:
        _conn.execute(
            "INSERT INTO usage_calls (ts, service, model, unit, units, tokens_in, tokens_out, cost, origin, ok)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (ts, service, model, unit, units, tokens_in, tokens_out, cost, origin, 1 if ok else 0),
        )
        _conn.commit()


def usage_totals(since, until=None):
    with _reading() as conn:
        found = usagedays.rows(conn, since, until)
    return {service: {"service": service, **row} for (service,), row in usagedays.merged(found, lambda row: row[1:2]).items()}


def usage_days(since):
    with _reading() as conn:
        found = usagedays.rows(conn, since)
    return [{"service": service, "day": day, **_usage_row(row)}
            for (day, service), row in usagedays.merged(found, lambda row: row[:2]).items()]


def _usage_row(row):
    return {"calls": row["calls"], "units": row["units"], "tokens": (row["tokens_in"] or 0) + (row["tokens_out"] or 0),
            "cost": row["cost"], "unpriced": row["unpriced"]}


def usage_hours(start):
    """Each service's calls from a moment on, in whole hours counted from it: hour 0 is the first."""
    with _reading() as conn:
        rows = conn.execute(
            "SELECT service, CAST((ts - ?) / 3600 AS INTEGER) AS hour, COUNT(*) AS calls,"
            " SUM(tokens_in) + SUM(tokens_out) AS tokens, SUM(cost) AS cost, SUM(ok = 1 AND cost IS NULL) AS unpriced"
            " FROM usage_calls WHERE ts >= ? GROUP BY service, hour ORDER BY hour",
            (start, start),
        ).fetchall()
    return [dict(row) for row in rows]


def usage_models(since):
    with _reading() as conn:
        found = usagedays.rows(conn, since)
    rows = [{"service": service, "model": model, **_usage_row(row)}
            for (service, model), row in usagedays.merged(found, lambda row: row[1:3]).items()]
    return sorted(rows, key=lambda row: -row["calls"])


def prune_usage(before, carry=None):
    """Drops the calls before a moment. carry maps a service to the setting its dropped cost is added to,
    in the same transaction, so a sum over all time never counts a call twice or loses one."""
    with _lock:
        try:
            for service, key in (carry or {}).items():
                gone = _conn.execute("SELECT SUM(cost) FROM usage_calls WHERE service = ? AND ts < ?",
                                     (service, before)).fetchone()[0]
                if not gone:
                    continue
                kept = _conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
                _conn.execute(
                    "INSERT INTO settings (key, value) VALUES (?, ?)"
                    " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, str(round(float((kept and kept[0]) or 0) + float(gone), 6))),
                )
            _conn.execute("DELETE FROM usage_calls WHERE ts < ?", (before,))
            _conn.commit()
            usagedays.forget()
        except Exception:
            _conn.rollback()
            raise


THREAD_COLS = "id, title, descriptor, created, last_active, state, merged_into, named, described_upto"
MAIN_MESSAGES = f"({_meta('section')} = 'diablo' OR ({_meta('section')} IS NULL AND source IN ({{marks}})))"
IN_THREAD = "(json_valid(meta) AND EXISTS (SELECT 1 FROM json_each(messages.meta, '$.threads') WHERE json_each.value = ?))"


def _message_rows(rows):
    messages = [dict(row) for row in rows]
    for message in messages:
        for field in ("meta", "voiced"):
            message[field] = json.loads(message[field]) if message[field] else None
    return messages


def create_thread(thread_id, title, descriptor="", now=None, named=False):
    now = time.time() if now is None else now
    with _lock:
        _conn.execute(
            "INSERT INTO threads (id, title, descriptor, created, last_active, state, named)"
            " VALUES (?, ?, ?, ?, ?, 'open', ?) ON CONFLICT(id) DO NOTHING",
            (thread_id, title, descriptor, now, now, 1 if named else 0),
        )
        _conn.commit()


def get_thread(thread_id):
    with _reading() as conn:
        row = conn.execute(f"SELECT {THREAD_COLS} FROM threads WHERE id = ?", (thread_id,)).fetchone()
    return dict(row) if row else None


def update_thread(thread_id, **fields):
    allowed = {"title", "descriptor", "last_active", "state", "merged_into", "named", "described_upto"}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if not fields:
        return False
    with _lock:
        cur = _conn.execute(
            f"UPDATE threads SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
            (*fields.values(), thread_id),
        )
        _conn.commit()
    return cur.rowcount == 1


def list_threads(states=("open",), limit=200):
    marks = ",".join("?" for _ in states)
    with _reading() as conn:
        rows = conn.execute(
            f"SELECT {THREAD_COLS} FROM threads WHERE state IN ({marks}) ORDER BY last_active DESC LIMIT ?",
            (*states, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def _linked(conn):
    """Whether message_threads holds every message, or link_messages() still has older ones to go."""
    row = conn.execute("SELECT message FROM message_threads_from WHERE id = 1").fetchone()
    return row is not None and row[0] <= 1


def link_messages(limit=500):
    """Fills message_threads for the newest `limit` messages it does not hold yet: on a database from before
    the table, the hub runs it in small steps after its start. False once every message is in."""
    with _lock:
        first = _conn.execute("SELECT message FROM message_threads_from WHERE id = 1").fetchone()[0]
        if first <= 1:
            return False
        ids = [row[0] for row in _conn.execute("SELECT id FROM messages WHERE id < ? ORDER BY id DESC LIMIT ?", (first, limit))]
        low = ids[-1] if len(ids) == limit else 0
        _conn.execute(
            "INSERT OR IGNORE INTO message_threads (thread, message)"
            f" SELECT each.value, m.id FROM messages m, {_threads('m')} each WHERE m.id >= ? AND m.id < ? AND each.value IS NOT NULL",
            (low, first),
        )
        _conn.execute("UPDATE message_threads_from SET message = ? WHERE id = 1", (low,))
        _conn.commit()
    return low > 1


def thread_counts():
    with _reading() as conn:
        rows = conn.execute(
            "SELECT thread, COUNT(*) AS n, MAX(message) AS last FROM message_threads GROUP BY thread" if _linked(conn) else
            f"SELECT each.value AS thread, COUNT(*) AS n, MAX(messages.id) AS last FROM messages, {_threads('messages')} each"
            " GROUP BY each.value"
        ).fetchall()
    return {row["thread"]: {"count": row["n"], "last": row["last"]} for row in rows}


def attached_since(since, limit=500):
    """His own lines that carry attachments, kept after a time, oldest first, as [(ts, attachments)]."""
    with _reading() as conn:
        rows = conn.execute(
            "SELECT ts, meta FROM messages WHERE role = 'user' AND ts > ? AND meta LIKE '%\"attachments\"%' ORDER BY ts LIMIT ?",
            (float(since), int(limit)),
        ).fetchall()
    out = []
    for ts, meta in rows:
        try:
            attached = (json.loads(meta) or {}).get("attachments") or []
        except (TypeError, ValueError):
            continue
        out.append((ts, [a for a in attached if isinstance(a, dict)]))
    return out


def get_message(message_id):
    with _reading() as conn:
        row = conn.execute(f"SELECT {MESSAGE} FROM messages WHERE id = ?", (message_id,)).fetchone()
    return _message_rows([row])[0] if row else None


def set_message_threads(changes):
    """changes: {message_id: [thread ids]}. Writes meta.threads; an empty list removes the key."""
    with _lock:
        for message_id, ids in changes.items():
            if ids:
                _conn.execute(
                    "UPDATE messages SET meta = json_set(COALESCE(meta, '{}'), '$.threads', json(?)) WHERE id = ?",
                    (json.dumps(list(ids)), message_id),
                )
            else:
                _conn.execute(
                    "UPDATE messages SET meta = json_remove(meta, '$.threads') WHERE id = ? AND meta IS NOT NULL",
                    (message_id,),
                )
        _conn.commit()


def thread_messages(thread_id, before=0, limit=40):
    """One page of a thread, oldest first: the newest `limit` messages below `before` (0 means the newest)."""
    with _reading() as conn:
        rows = conn.execute(
            f"SELECT {MESSAGE} FROM messages WHERE id IN (SELECT message FROM message_threads"
            " WHERE thread = ? AND (? <= 0 OR message < ?) ORDER BY message DESC LIMIT ?) ORDER BY id DESC" if _linked(conn) else
            f"SELECT {MESSAGE} FROM messages WHERE {IN_THREAD} AND (? <= 0 OR id < ?) ORDER BY id DESC LIMIT ?",
            (thread_id, before, before, limit),
        ).fetchall()
    return list(reversed(_message_rows(rows)))


def _fold(text):
    return (text or "").casefold()


def _holding(words):
    """The part of a WHERE for the messages holding all of these casefolded words, and its arguments."""
    near = grams.near(words) if words else None
    where = "" if near is None else (
        " AND id IN (SELECT value FROM json_each(?) UNION SELECT id FROM messages WHERE id > ?"
        " UNION SELECT id FROM message_versions WHERE version_id > ?)")
    return where + " AND instr(hub_fold(text), ?) > 0" * len(words), [*(near or ()), *words]


def find_messages(words, limit=200, main_sources=(), thread=None):
    """Main conversation messages holding every word, any case, newest first."""
    words = [w.casefold() for w in words if w.strip()]
    if not words:
        return []
    marks = ",".join("?" for _ in main_sources) or "''"
    holding, held = _holding(words)
    where = MAIN_MESSAGES.format(marks=marks) + holding
    args = [*main_sources, *held]
    if thread:
        args.append(thread)
    with _reading() as conn:
        if thread:
            where += " AND id IN (SELECT message FROM message_threads WHERE thread = ?)" if _linked(conn) else f" AND {IN_THREAD}"
        rows = conn.execute(
            f"SELECT {MESSAGE} FROM messages WHERE {where} ORDER BY id DESC LIMIT ?",
            (*args, limit),
        ).fetchall()
    return _message_rows(rows)


def _shown(hidden_sections):
    """Lines an edit withdrew and lines of deleted sections stay out of the history."""
    where, args = NOT_WITHDRAWN, []
    if hidden_sections:
        marks = ",".join("?" for _ in hidden_sections)
        where += f" AND (meta IS NULL OR NOT json_valid(meta) OR COALESCE(json_extract(meta, '$.section'), '') NOT IN ({marks}))"
        args.extend(hidden_sections)
    return where, args


def flight_replies(since, hidden_sections=(), limit=200):
    """His replies since `since` that carry a flight object, newest first, as (id, ts, meta)."""
    where, args = _shown(hidden_sections)
    with _reading() as conn:
        rows = conn.execute(
            f"SELECT id, ts, meta FROM messages WHERE role = 'assistant' AND ts >= ? AND meta LIKE '%\"flight\"%' AND {where}"
            " ORDER BY +id DESC LIMIT ?",
            (since, *args, limit),
        ).fetchall()
    out = []
    for row in rows:
        try:
            meta = json.loads(row["meta"]) if row["meta"] else None
        except ValueError:
            continue
        if isinstance(meta, dict):
            out.append((row["id"], row["ts"], meta))
    return out


def history(before=0, limit=60, words=(), sources=(), after=0, hidden_sections=(), persona=None, section=None):
    """Every message on every channel, newest first, below id `before` (0 means the newest); with
    `after`, only the ones above it, oldest first. `words` must all appear, any case; `sources`
    keeps those channels; `persona` keeps one persona's turns (hub/personas.py); `section` keeps
    the lines that section shows, as section_messages has them."""
    words = [w.casefold() for w in words if w.strip()]
    where, args = _shown(hidden_sections)
    holding, held = _holding(words)
    where += " AND (? <= 0 OR id < ?) AND id > ?" + holding
    args += [before, before, max(0, after), *held]
    if sources:
        where += f" AND +source IN ({','.join('?' for _ in sources)})"
        args.extend(sources)
    if persona:
        where += f" AND {PERSONA_OF} = ?"
        args.append(personas.of(persona))
    if section:
        main = f" OR ({SECTION_OF} = '' AND +source IN ({','.join('?' for _ in MAIN_SOURCES)}))" if section == "diablo" else ""
        where += f" AND ({SECTION_OF} = ?{main})"
        args.extend((section, *(MAIN_SOURCES if main else ())))
    order = "ASC" if after > 0 else "DESC"
    with _reading() as conn:
        rows = conn.execute(
            f"SELECT {MESSAGE} FROM messages WHERE {where} ORDER BY id {order} LIMIT ?",
            (*args, limit),
        ).fetchall()
    messages = _message_rows(rows)
    if order == "ASC":
        messages.reverse()
    return messages


def history_counts(hidden_sections=()):
    """How many messages each channel and each persona's history holds, counted the way history() shows
    them: (channels, personas), read from the index messages_counted alone."""
    hidden = {str(section) for section in hidden_sections}
    with _reading() as conn:
        rows = conn.execute(
            f"SELECT source, {PERSONA_OF}, {SECTION_OF}, COUNT(*) FROM messages WHERE {NOT_WITHDRAWN}"
            f" GROUP BY source, {PERSONA_OF}, {SECTION_OF}"
        ).fetchall()
    channels, by_persona = {}, dict.fromkeys(personas.PERSONAS, 0)
    for source, persona, section, count in rows:
        if section not in hidden:
            channels[source or ""] = channels.get(source or "", 0) + count
            by_persona[personas.of(persona)] += count
    return channels, by_persona


def stamp_personas(pairs):
    """Writes persona into the meta of the given messages, {id: persona}, leaving every other key and
    any persona already there as they are. Answers how many it stamped."""
    done = 0
    with _lock:
        for message_id, persona in pairs.items():
            row = _conn.execute("SELECT meta FROM messages WHERE id = ?", (message_id,)).fetchone()
            if row is None:
                continue
            try:
                meta = json.loads(row[0]) if row[0] else {}
            except ValueError:
                continue
            if not isinstance(meta, dict) or meta.get("persona"):
                continue
            meta["persona"] = personas.of(persona)
            _conn.execute("UPDATE messages SET meta = ? WHERE id = ?", (json.dumps(meta), message_id))
            done += 1
        _conn.commit()
    return done


def main_messages(after=0, limit=40, main_sources=(), untagged=False, before=0):
    marks = ",".join("?" for _ in main_sources) or "''"
    where = MAIN_MESSAGES.format(marks=marks)
    if untagged:
        where += " AND (meta IS NULL OR json_extract(meta, '$.threads') IS NULL)"
    order = "ASC" if after > 0 or untagged else "DESC"
    with _reading() as conn:
        rows = conn.execute(
            f"SELECT {MESSAGE} FROM messages"
            f" WHERE {where} AND id > ? AND (? <= 0 OR id < ?) ORDER BY id {order} LIMIT ?",
            (*main_sources, after, before, before, limit),
        ).fetchall()
    messages = _message_rows(rows)
    if order == "DESC":
        messages.reverse()
    return messages


def messages_between(low, high):
    with _reading() as conn:
        rows = conn.execute(
            f"SELECT {MESSAGE} FROM messages WHERE id >= ? AND id <= ? ORDER BY id", (low, high)
        ).fetchall()
    return _message_rows(rows)


def untagged_count(after, main_sources=()):
    marks = ",".join("?" for _ in main_sources) or "''"
    with _reading() as conn:
        return conn.execute(
            f"SELECT COUNT(*) FROM messages WHERE {MAIN_MESSAGES.format(marks=marks)} AND id > ?"
            " AND (meta IS NULL OR json_extract(meta, '$.threads') IS NULL)",
            (*main_sources, after),
        ).fetchone()[0]


