"""What was said with others, line by line, and how it ended. The sound is never kept. The words go after KEEP_DAYS, or at once when the other one wants
none; what came of it stays."""

import asyncio
import json
import logging
import secrets
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

from ... import db, settings

log = logging.getLogger("diablo.dialogue")
PEN = ThreadPoolExecutor(1, "dialogue")

TABLES = """
CREATE TABLE IF NOT EXISTS dialogues (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    about TEXT NOT NULL,
    language TEXT NOT NULL,
    state TEXT NOT NULL,
    created REAL NOT NULL,
    began REAL,
    ended REAL,
    why TEXT NOT NULL DEFAULT '',
    result TEXT NOT NULL DEFAULT '',
    kept INTEGER NOT NULL DEFAULT 1,
    late TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS dialogues_created ON dialogues (created);
CREATE TABLE IF NOT EXISTS dialogue_lines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dialogue TEXT NOT NULL,
    at REAL NOT NULL,
    who TEXT NOT NULL,
    name TEXT NOT NULL,
    text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS dialogue_lines_of ON dialogue_lines (dialogue, id);
"""
OPEN, OVER = "open", "over"
TRIES = (1, 5, 15)
THEY, HE, OWNER, NOTE = "they", "he", "owner", "note"
BESIDE = "-unkept"
_file = threading.Lock()
_unkept = {}
"""The ones whose words are to go and may still stand in a database that was busy, by that database: nobody reads them any more. They stand in a small file
beside it too, since a hub that starts again has to know them."""
FIELDS = "id, kind, title, about, language, state, created, began, ended, why, result, kept"


async def written(work, *details, **fields):
    """Does one thing with the database on the one thread that writes for talks, in its turn, since a write can wait for another one and the sound must not."""
    return await asyncio.get_running_loop().run_in_executor(PEN, partial(work, *details, **fields))


async def patient(work):
    """Awaits what work() gives, and tries again after a while when it goes wrong, as with a database that is busy."""
    for pause in (*TRIES, None):
        try:
            return await work()
        except Exception as error:
            if pause is None:
                raise
            log.warning("once more in %s s: %s", pause, type(error).__name__)
        await asyncio.sleep(pause)


async def surely(work, *details, **fields):
    """Writes something down that has to be, and is patient with a busy database."""
    return await patient(lambda: written(work, *details, **fields))


def later(work, *details, **fields):
    """The same, for what nobody waits for."""
    PEN.submit(work, *details, **fields).add_done_callback(failed)


def failed(done):
    if done.exception() is not None:
        log.error("something about a talk could not be written down", exc_info=done.exception())


def begin(kind, title, about, language, now=None):
    found = secrets.token_hex(8)
    with db.write() as conn:
        conn.execute("INSERT INTO dialogues (id, kind, title, about, language, state, created) VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (found, kind, title, about, language, OPEN, time.time() if now is None else now))
    return found


def note(dialogue, **fields):
    with db.write() as conn:
        conn.execute(f"UPDATE dialogues SET {', '.join(f'{name} = ?' for name in fields)} WHERE id = ?", (*fields.values(), dialogue))


def add(dialogue, who, text, name="", at=None):
    """Keeps one line, and gives it as it goes to his screens."""
    line = {"at": time.time() if at is None else at, "who": who, "name": name, "text": text}
    with db.write() as conn:
        line["id"] = conn.execute("INSERT INTO dialogue_lines (dialogue, at, who, name, text) VALUES (?, ?, ?, ?, ?)",
                                  (dialogue, line["at"], who, name, text)).lastrowid
    return line


def hide(dialogue):
    """From now on nobody reads the words of this one, whatever the database still holds."""
    if dialogue not in unkept():
        unkept().add(dialogue)
        keep_unkept()


def unkept():
    where = db.path()
    if where not in _unkept:
        try:
            _unkept[where] = set(Path(f"{where}{BESIDE}").read_text().split())
        except OSError:
            _unkept[where] = set()
    return _unkept[where]


def keep_unkept():
    file = Path(f"{db.path()}{BESIDE}")
    try:
        with _file:
            if unkept():
                half = file.with_name(f"{file.name}.new")
                half.write_text("\n".join(list(unkept())))
                half.replace(file)
            else:
                file.unlink(missing_ok=True)
    except OSError:
        log.exception("which words are to go could not be written down")


def lines(dialogue, after=0):
    if dialogue in unkept():
        return []
    with db.read() as conn:
        return [dict(row) for row in conn.execute("SELECT id, at, who, name, text FROM dialogue_lines WHERE dialogue = ? AND id > ? ORDER BY id", (dialogue, after))]


def forget(dialogue):
    """Takes the words of one away for good. What came of it stays."""
    hide(dialogue)
    with db.write() as conn:
        conn.execute("DELETE FROM dialogue_lines WHERE dialogue = ?", (dialogue,))
        conn.execute("UPDATE dialogues SET kept = 0 WHERE id = ?", (dialogue,))
    unkept().discard(dialogue)
    keep_unkept()


def get(dialogue):
    with db.read() as conn:
        row = conn.execute(f"SELECT {FIELDS} FROM dialogues WHERE id = ?", (dialogue,)).fetchone()
    return shaped(row) if row else None


def shaped(row):
    return {**dict(row), "kept": bool(row["kept"]) and row["id"] not in unkept()}


def listed(kind="", limit=30):
    with db.read() as conn:
        return [shaped(row) for row in conn.execute(f"SELECT {FIELDS} FROM dialogues WHERE ? IN ('', kind) ORDER BY created DESC LIMIT ?", (kind, limit))]


def late(dialogue, waits):
    """How long the other one waited for each of his answers, in milliseconds."""
    note(dialogue, late=json.dumps(waits))


def left_open():
    """The ones a restart cut off."""
    with db.read() as conn:
        return [shaped(row) for row in conn.execute(f"SELECT {FIELDS} FROM dialogues WHERE state = ?", (OPEN,))]


def keep_days():
    try:
        return max(float(settings.get("dialogue.keep_days")), 1)
    except (TypeError, ValueError):
        return 90


def tidy(now=None):
    """Takes the words away that are older than he wants them kept, and those that should be gone already. One that cannot go now goes the next time."""
    for each in list(unkept()):
        gone(each)
    before = (time.time() if now is None else now) - keep_days() * 86400
    with db.read() as conn:
        old = [row["id"] for row in conn.execute("SELECT id FROM dialogues WHERE kept = 1 AND state = ? AND created < ?", (OVER, before))]
    return sum(gone(each) for each in old)


def gone(dialogue):
    try:
        forget(dialogue)
        return True
    except sqlite3.Error:
        log.warning("the words of a talk could not be taken away yet")
        return False
