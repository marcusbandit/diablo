"""His practice of a language as stored: the words, cards and tries, what he said, the sessions and the lines written for them."""

import json
import re

from ... import db

TABLES = """
CREATE TABLE IF NOT EXISTS japanese_words (
    lang TEXT NOT NULL DEFAULT 'ja',
    word TEXT NOT NULL,
    reading TEXT NOT NULL DEFAULT '',
    meaning TEXT NOT NULL DEFAULT '',
    box INTEGER NOT NULL DEFAULT 0,
    due REAL NOT NULL,
    right_count INTEGER NOT NULL DEFAULT 0,
    wrong_count INTEGER NOT NULL DEFAULT 0,
    last_right REAL,
    last_wrong REAL,
    added REAL NOT NULL,
    PRIMARY KEY (lang, word)
);
CREATE INDEX IF NOT EXISTS japanese_words_due ON japanese_words (due);
CREATE TABLE IF NOT EXISTS japanese_tries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    word TEXT NOT NULL,
    at REAL NOT NULL,
    right INTEGER NOT NULL,
    how TEXT NOT NULL DEFAULT '',
    lang TEXT NOT NULL DEFAULT 'ja'
);
CREATE INDEX IF NOT EXISTS japanese_tries_word ON japanese_tries (word, at);
CREATE TABLE IF NOT EXISTS japanese_grammar (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    point TEXT NOT NULL,
    at REAL NOT NULL,
    how TEXT NOT NULL,
    lang TEXT NOT NULL DEFAULT 'ja'
);
CREATE TABLE IF NOT EXISTS japanese_said (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    word TEXT NOT NULL,
    line TEXT NOT NULL,
    reading TEXT NOT NULL DEFAULT '',
    at REAL NOT NULL,
    session INTEGER,
    right INTEGER NOT NULL,
    problem TEXT NOT NULL DEFAULT '',
    mora INTEGER,
    sure REAL,
    again INTEGER,
    detail TEXT NOT NULL DEFAULT '{}',
    lang TEXT NOT NULL DEFAULT 'ja'
);
CREATE INDEX IF NOT EXISTS japanese_said_word ON japanese_said (word, at);
CREATE TABLE IF NOT EXISTS japanese_cards (
    lang TEXT NOT NULL DEFAULT 'ja',
    word TEXT NOT NULL,
    how TEXT NOT NULL,
    box INTEGER NOT NULL DEFAULT 0,
    due REAL NOT NULL,
    right_count INTEGER NOT NULL DEFAULT 0,
    wrong_count INTEGER NOT NULL DEFAULT 0,
    last_right REAL,
    last_wrong REAL,
    PRIMARY KEY (lang, word, how)
);
CREATE TABLE IF NOT EXISTS japanese_void (
    try INTEGER PRIMARY KEY,
    at REAL NOT NULL,
    why TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS coach_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started REAL NOT NULL,
    ended REAL,
    persona TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS coach_lines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session INTEGER NOT NULL,
    ts REAL NOT NULL,
    role TEXT NOT NULL,
    text TEXT NOT NULL,
    meta TEXT NOT NULL DEFAULT '{}',
    client_id TEXT
);
CREATE INDEX IF NOT EXISTS coach_lines_session ON coach_lines (session, id);
CREATE INDEX IF NOT EXISTS coach_lines_client ON coach_lines (client_id);
CREATE TABLE IF NOT EXISTS coach_bank (
    line TEXT PRIMARY KEY,
    item TEXT NOT NULL,
    added REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS coach_aids (
    word TEXT PRIMARY KEY,
    aid TEXT NOT NULL,
    added REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS coach_examples (
    lang TEXT NOT NULL DEFAULT 'ja',
    word TEXT NOT NULL,
    sentence TEXT NOT NULL,
    reading TEXT NOT NULL,
    meaning TEXT NOT NULL,
    added REAL NOT NULL,
    PRIMARY KEY (lang, word, sentence)
);
CREATE TABLE IF NOT EXISTS practice_days (
    day TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    at REAL NOT NULL
);
"""

PRACTICE_TABLES = ("japanese_words", "japanese_tries", "japanese_cards", "japanese_grammar", "japanese_said")


def upgrade(conn):
    for table in PRACTICE_TABLES:
        db.add_columns(conn, table, {"lang": "TEXT NOT NULL DEFAULT 'ja'"})
    _keyed_by_lang(conn, "japanese_words", ("lang", "word"))
    _keyed_by_lang(conn, "japanese_cards", ("lang", "word", "how"))


def _keyed_by_lang(conn, table, key):
    """Rebuilds a practice table from an older hub, keyed by word alone, so that its key holds the language
    too (#818): the same spelling in two languages is two rows. Every row is copied over in one transaction."""
    info = list(conn.execute(f"PRAGMA table_info({table})"))
    if not info or tuple(row["name"] for row in sorted((row for row in info if row["pk"]), key=lambda row: row["pk"])) == key:
        return
    create = re.search(rf"CREATE TABLE IF NOT EXISTS {table} \(.*?\n\);", TABLES, re.S).group(0)
    columns = ", ".join(row["name"] for row in info)
    conn.commit()
    conn.execute("BEGIN")
    try:
        conn.execute(f"ALTER TABLE {table} RENAME TO {table}_before_lang")
        conn.execute(create)
        conn.execute(f"INSERT INTO {table} ({columns}) SELECT {columns} FROM {table}_before_lang")
        conn.execute(f"DROP TABLE {table}_before_lang")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def japanese_word(word, lang="ja"):
    with db.read() as conn:
        row = conn.execute("SELECT * FROM japanese_words WHERE word = ? AND lang = ?", (word, lang)).fetchone()
    return dict(row) if row else None


COUNTS = " AND id NOT IN (SELECT try FROM japanese_void)"
WORD_COLUMNS = ("word", "reading", "meaning", "box", "due", "right_count", "wrong_count", "last_right", "last_wrong", "added")
CARD_COLUMNS = ("word", "how", "box", "due", "right_count", "wrong_count", "last_right", "last_wrong")


def japanese_cards(lang="ja"):
    """Every card of a language, each with its word's reading, meaning and when it was first met."""
    with db.read() as conn:
        rows = conn.execute(
            "SELECT c.*, w.reading, w.meaning, w.added FROM japanese_cards c JOIN japanese_words w ON w.word = c.word AND w.lang = c.lang"
            " WHERE c.lang = ? ORDER BY c.box, c.due", (lang,),
        ).fetchall()
    return [dict(row) for row in rows]


def japanese_card(word, how, lang="ja"):
    with db.read() as conn:
        row = conn.execute("SELECT * FROM japanese_cards WHERE word = ? AND how = ? AND lang = ?", (word, how, lang)).fetchone()
    return dict(row) if row else None


def japanese_words(lang="ja"):
    with db.read() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM japanese_words WHERE lang = ? ORDER BY added, word", (lang,))]


def japanese_mark(lang="ja"):
    """What changes when a word of a language or a written practice line comes in, and at nothing else."""
    with db.read() as conn:
        return (db.path(), lang, tuple(conn.execute("SELECT COUNT(*), MAX(added) FROM japanese_words WHERE lang = ?", (lang,)).fetchone()),
                tuple(conn.execute("SELECT COUNT(*), MAX(added) FROM coach_bank").fetchone()))


def japanese_history(lang="ja"):
    """{words, tries, cards}: everything that counts about his words in a language, oldest first. The tries of a voided
    question stay in the table and are not among them."""
    with db.read() as conn:
        return {name: [dict(row) for row in conn.execute(f"SELECT * FROM japanese_{name} WHERE lang = ?{where} ORDER BY {order}", (lang,))]
                for name, where, order in (("words", "", "added, word"), ("tries", COUNTS, "at, id"), ("cards", "", "word, how"))}


def japanese_voided(tries, why, words, cards, gone, now, lang="ja"):
    """Marks tries as void and writes the words and cards as they stand without them, all of it or none. gone are the words
    that were never asked now. No try is deleted."""
    with db.write() as conn:
        conn.executemany("INSERT OR IGNORE INTO japanese_void (try, at, why) VALUES (?, ?, ?)", [(one, now, why) for one in tries])
        for word in [*gone, *(row["word"] for row in words)]:
            conn.execute("DELETE FROM japanese_cards WHERE word = ? AND lang = ?", (word, lang))
        conn.executemany("DELETE FROM japanese_words WHERE word = ? AND lang = ?", [(word, lang) for word in gone])
        conn.executemany("UPDATE japanese_words SET right_count = ?, wrong_count = ?, last_right = ?, last_wrong = ? WHERE word = ? AND lang = ?",
                          [(row["right_count"], row["wrong_count"], row["last_right"], row["last_wrong"], row["word"], lang) for row in words])
        conn.executemany(f"INSERT INTO japanese_cards ({', '.join(CARD_COLUMNS)}, lang) VALUES ({', '.join('?' for _ in CARD_COLUMNS)}, ?)",
                          [(*(card[column] for column in CARD_COLUMNS), lang) for card in cards])


def japanese_settle(words, cards, moved, key, value, lang="ja"):
    """Writes the words and cards of a language as given, moves the tries of the spellings in moved to the
    spelling they went to, and sets the setting key, all of it or none. Other languages are left alone."""
    with db.write() as conn:
        conn.execute("DELETE FROM japanese_words WHERE lang = ?", (lang,))
        conn.executemany(f"INSERT INTO japanese_words ({', '.join(WORD_COLUMNS)}, lang) VALUES ({', '.join('?' for _ in WORD_COLUMNS)}, ?)",
                          [(*(word[column] for column in WORD_COLUMNS), lang) for word in words])
        conn.execute("DELETE FROM japanese_cards WHERE lang = ?", (lang,))
        conn.executemany(f"INSERT INTO japanese_cards ({', '.join(CARD_COLUMNS)}, lang) VALUES ({', '.join('?' for _ in CARD_COLUMNS)}, ?)",
                          [(*(card[column] for column in CARD_COLUMNS), lang) for card in cards])
        conn.executemany("UPDATE japanese_tries SET word = ? WHERE word = ? AND lang = ?",
                          [(kept, word, lang) for word, kept in moved.items()])
        conn.execute("INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))


def japanese_try(word, reading, meaning, right, how, side, box, due, now, lang="ja"):
    """Records one try at a word, adding the word and its card the first time, and sets when the card
    is due again. side is the card it goes to."""
    column = "right" if right else "wrong"
    with db.write() as conn:
        conn.execute(
            "INSERT INTO japanese_words (word, reading, meaning, box, due, added, lang) VALUES (?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(lang, word) DO UPDATE SET"
            " reading = CASE WHEN excluded.reading != '' THEN excluded.reading ELSE reading END,"
            " meaning = CASE WHEN excluded.meaning != '' THEN excluded.meaning ELSE meaning END",
            (word, reading, meaning, box, due, now, lang),
        )
        conn.execute(
            f"UPDATE japanese_words SET {column}_count = {column}_count + 1, last_{column} = ? WHERE word = ? AND lang = ?",
            (now, word, lang),
        )
        conn.execute(
            f"INSERT INTO japanese_cards (word, how, box, due, {column}_count, last_{column}, lang) VALUES (?, ?, ?, ?, 1, ?, ?)"
            f" ON CONFLICT(lang, word, how) DO UPDATE SET box = excluded.box, due = excluded.due,"
            f" {column}_count = {column}_count + 1, last_{column} = excluded.last_{column}",
            (word, side, box, due, now, lang),
        )
        tried = conn.execute("INSERT INTO japanese_tries (word, at, right, how, lang) VALUES (?, ?, ?, ?, ?)",
                             (word, now, 1 if right else 0, how, lang)).lastrowid
        row = conn.execute(
            "SELECT c.*, w.reading, w.meaning, w.added FROM japanese_cards c JOIN japanese_words w ON w.word = c.word AND w.lang = c.lang"
            " WHERE c.word = ? AND c.how = ? AND c.lang = ?", (word, side, lang)).fetchone()
    return dict(row, tried=tried)


def japanese_recent(limit, lang="ja"):
    with db.read() as conn:
        rows = conn.execute(f"SELECT * FROM japanese_tries WHERE lang = ?{COUNTS} ORDER BY id DESC LIMIT ?", (lang, limit)).fetchall()
    return [dict(row) for row in rows]


def coach_session():
    """The practice session still open, newest first, or None."""
    with db.read() as conn:
        row = conn.execute("SELECT * FROM coach_sessions WHERE ended IS NULL ORDER BY id DESC LIMIT 1").fetchone()
    return dict(row, state=json.loads(row["state"])) if row else None


def coach_open(persona, state, now):
    with db.write() as conn:
        conn.execute("UPDATE coach_sessions SET ended = ? WHERE ended IS NULL", (now,))
        cur = conn.execute("INSERT INTO coach_sessions (started, persona, state) VALUES (?, ?, ?)",
                            (now, persona, json.dumps(state, ensure_ascii=False)))
        return cur.lastrowid


def japanese_grammar(lang="ja"):
    """Every time a small word of a language was explained to him or shown by him, oldest first: {point, at, how}."""
    with db.read() as conn:
        return [dict(row) for row in conn.execute("SELECT point, at, how FROM japanese_grammar WHERE lang = ? ORDER BY at, id", (lang,))]


def japanese_grammar_add(point, how, now, lang="ja"):
    with db.write() as conn:
        conn.execute("INSERT INTO japanese_grammar (point, at, how, lang) VALUES (?, ?, ?, ?)", (point, now, how, lang))


def japanese_said_add(row, lang="ja"):
    """Keeps how he said a word once (hub/parts/accent/accent.py): no recording, only what was measured. Returns its id."""
    keys = ("word", "line", "reading", "at", "session", "right", "problem", "mora", "sure", "again")
    with db.write() as conn:
        cur = conn.execute(f"INSERT INTO japanese_said ({', '.join(keys)}, detail, lang) VALUES ({', '.join('?' * (len(keys) + 2))})",
                            (*(row.get(key) for key in keys), json.dumps(row.get("detail") or {}, ensure_ascii=False), lang))
        return cur.lastrowid


def japanese_said(word=None, detail=False, limit=2000, lang="ja"):
    """How he said his words in a language, oldest first, the drawing of each with detail."""
    columns = "*" if detail else "id, word, line, reading, at, session, right, problem, mora, sure, again"
    where, values = ("WHERE lang = ? AND word = ?", (lang, word)) if word else ("WHERE lang = ?", (lang,))
    with db.read() as conn:
        rows = conn.execute(f"SELECT {columns} FROM japanese_said {where} ORDER BY id DESC LIMIT ?", (*values, limit)).fetchall()
    return [dict(row, **({"detail": json.loads(row["detail"])} if detail else {})) for row in reversed(rows)]


def coach_save(session_id, persona, state, ended=None):
    with db.write() as conn:
        conn.execute("UPDATE coach_sessions SET persona = ?, state = ?, ended = ? WHERE id = ?",
                      (persona, json.dumps(state, ensure_ascii=False), ended, session_id))


def coach_sessions(limit):
    with db.read() as conn:
        rows = conn.execute("SELECT * FROM coach_sessions ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(row, state=json.loads(row["state"])) for row in rows]


def coach_add_line(session_id, role, text, meta, now, client_id=None):
    with db.write() as conn:
        cur = conn.execute("INSERT INTO coach_lines (session, ts, role, text, meta, client_id) VALUES (?, ?, ?, ?, ?, ?)",
                            (session_id, now, role, text, json.dumps(meta or {}, ensure_ascii=False), client_id))
        return cur.lastrowid


def coach_lines(session_id, limit=200):
    with db.read() as conn:
        rows = conn.execute("SELECT * FROM (SELECT * FROM coach_lines WHERE session = ? ORDER BY id DESC LIMIT ?)"
                             " ORDER BY id", (session_id, limit)).fetchall()
    return [dict(row, meta=json.loads(row["meta"])) for row in rows]


def coach_answered(client_id):
    """What practice answered to the line with this client id, or None."""
    with db.read() as conn:
        row = conn.execute("SELECT meta FROM coach_lines WHERE client_id = ? AND role = 'assistant' ORDER BY id DESC LIMIT 1",
                            (client_id,)).fetchone()
    return json.loads(row["meta"]).get("result") if row else None


def coach_last_line():
    with db.read() as conn:
        return conn.execute("SELECT MAX(ts) FROM coach_lines WHERE role = 'user'").fetchone()[0]


def coach_bank():
    """The practice lines Opus wrote, oldest first."""
    with db.read() as conn:
        return [json.loads(row["item"]) for row in conn.execute("SELECT item FROM coach_bank ORDER BY added, line")]


def coach_bank_add(items, now):
    with db.write() as conn:
        conn.executemany("INSERT OR IGNORE INTO coach_bank (line, item, added) VALUES (?, ?, ?)",
                          [(item["line"], json.dumps(item, ensure_ascii=False), now) for item in items])


def coach_aids():
    """The example sentences and memory aids Opus wrote, {word: aid}."""
    with db.read() as conn:
        return {row["word"]: json.loads(row["aid"]) for row in conn.execute("SELECT word, aid FROM coach_aids")}


def coach_aids_add(aids, now):
    with db.write() as conn:
        conn.executemany("INSERT OR IGNORE INTO coach_aids (word, aid, added) VALUES (?, ?, ?)",
                          [(word, json.dumps(aid, ensure_ascii=False), now) for word, aid in aids.items()])


def coach_examples(lang="ja"):
    """The example sentences that were written for his other words and passed their check, {word: [{sentence, reading, meaning}]}."""
    out = {}
    with db.read() as conn:
        for row in conn.execute("SELECT word, sentence, reading, meaning FROM coach_examples WHERE lang = ? ORDER BY added, rowid", (lang,)):
            out.setdefault(row["word"], []).append({key: row[key] for key in ("sentence", "reading", "meaning")})
    return out


def coach_examples_add(rows, now, lang="ja"):
    with db.write() as conn:
        conn.executemany("INSERT OR IGNORE INTO coach_examples (lang, word, sentence, reading, meaning, added) VALUES (?, ?, ?, ?, ?, ?)",
                          [(lang, row["word"], row["sentence"], row["reading"], row["meaning"], now) for row in rows])


def practice_day(day):
    """{day, source, at} of a day he practised, or None."""
    with db.read() as conn:
        row = conn.execute("SELECT * FROM practice_days WHERE day = ?", (day,)).fetchone()
    return dict(row) if row else None


def practice_day_add(day, source, now):
    """Ticks a day, once. True when it was still open."""
    with db.write() as conn:
        return conn.execute("INSERT OR IGNORE INTO practice_days (day, source, at) VALUES (?, ?, ?)", (day, source, now)).rowcount > 0


def practice_days(limit):
    """The last days he practised, oldest first."""
    with db.read() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM (SELECT * FROM practice_days ORDER BY day DESC LIMIT ?) ORDER BY day", (limit,))]


def coach_ended_since(since, until):
    """The sessions that ended in a stretch of time, oldest first, as coach_sessions() gives them."""
    with db.read() as conn:
        rows = conn.execute("SELECT * FROM coach_sessions WHERE ended >= ? AND ended <= ? ORDER BY ended", (since, until)).fetchall()
    return [dict(row, state=json.loads(row["state"])) for row in rows]
