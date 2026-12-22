"""Which messages can hold a word, from every run of three letters in them, so a search need not read them all (#916).

The index lives in memory, in the hub's own process: run() fills it after the start, a little at a time. It
only narrows. The caller checks every message it names against the stored text, and also looks at the
messages stored since the last look and at those rewritten since, which message_versions tells. So the
answers are the same with it and without it. near() is None until it has read everything once, and whenever
it cannot help.
"""

import asyncio
import json
import logging
import sqlite3
import threading

logger = logging.getLogger(__name__)

STEP = 200
PAUSE_S = 0.05
REST_S = 60
MOST = 500
GRAMS = 64

_lock = threading.Lock()
_index = None
_upto = 0
_version = 0
_whole = False
_round = 0


def forget():
    """Starts over, for another database or another file under the same name."""
    global _index, _upto, _version, _whole, _round
    with _lock:
        if _index is not None:
            _index.close()
        _index, _upto, _version, _whole = None, 0, 0, False
        _round += 1


def near(words):
    """(ids, upto, version) for casefolded words: a JSON list of the messages up to id `upto` that may hold them
    all, as they stood at that row of message_versions. None when a scan does as well."""
    # The first runs of a very long word narrow it enough, and the text is checked for the whole word anyway.
    grams = sorted({word[at:at + 3] for word in words for at in range(min(len(word) - 2, GRAMS))})[:GRAMS]
    if not grams or any("\0" in gram for gram in grams):
        return None
    asked = " AND ".join('"' + gram.replace('"', '""') + '"' for gram in grams)
    with _lock:
        if not _whole:
            return None
        ids = [row[0] for row in _index.execute("SELECT rowid FROM grams WHERE grams MATCH ? LIMIT ?", (asked, MOST + 1))]
        return None if len(ids) > MOST else (json.dumps(ids), _upto, _version)


def step(reading):
    """Reads the next messages into the index, the ones rewritten since the last look first. False when it is
    up to date."""
    global _index, _upto, _version, _whole
    with _lock:
        turn, upto, version = _round, _upto, _version
    with reading() as conn:
        conn.execute("BEGIN")
        try:
            newest = conn.execute("SELECT COALESCE(MAX(version_id), 0) FROM message_versions").fetchone()[0]
            again = conn.execute("SELECT id, text FROM messages WHERE id <= ? AND id IN"
                                 " (SELECT id FROM message_versions WHERE version_id > ?)", (upto, version)).fetchall()
            more = conn.execute("SELECT id, text FROM messages WHERE id > ? ORDER BY id LIMIT ?", (upto, STEP)).fetchall()
        finally:
            conn.rollback()
    with _lock:
        if turn != _round:
            return True
        if _index is None:
            _index = _made()
        _index.executemany("DELETE FROM grams WHERE rowid = ?", [(row[0],) for row in again])
        _index.executemany("INSERT INTO grams (rowid, body) VALUES (?, ?)",
                           [(row[0], (row[1] or "").casefold()) for row in [*again, *more]])
        _index.commit()
        _version = newest
        if more:
            _upto = more[-1][0]
        _whole = _whole or len(more) < STEP
    return len(more) == STEP


def _made():
    index = sqlite3.connect(":memory:", check_same_thread=False)
    index.execute("CREATE VIRTUAL TABLE grams USING fts5(body, tokenize = 'trigram case_sensitive 1', content = '',"
                  " contentless_delete = 1, detail = none)")
    return index


async def run(reading):
    """Fills the index after a start and keeps it up to date. A SQLite without it leaves every search to a scan."""
    while True:
        try:
            more = await asyncio.to_thread(step, reading)
        except sqlite3.Error:
            logger.exception("searches read every message: the index of their letters failed")
            forget()
            return
        await asyncio.sleep(PAUSE_S if more else REST_S)
