"""The pages he opened, for the Browser page. What stood on them is not kept."""

import time
from urllib.parse import urlsplit

from ... import db

TABLES = """
CREATE TABLE IF NOT EXISTS browser_pages (
    id INTEGER PRIMARY KEY,
    at REAL NOT NULL,
    conv TEXT NOT NULL,
    site TEXT NOT NULL,
    title TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS browser_pages_at ON browser_pages (at);
CREATE TABLE IF NOT EXISTS browser_yes (
    question TEXT PRIMARY KEY,
    conv TEXT NOT NULL,
    digest TEXT NOT NULL,
    site TEXT NOT NULL,
    what TEXT NOT NULL,
    created REAL NOT NULL,
    used REAL
);
CREATE TABLE IF NOT EXISTS browser_hands (
    question TEXT PRIMARY KEY,
    conv TEXT NOT NULL,
    site TEXT NOT NULL,
    why TEXT NOT NULL,
    at REAL NOT NULL
);
"""
KEPT = 200
GOOD_S = 3600


def opened(conv, address, title, now=None):
    with db.write() as conn:
        conn.execute("INSERT INTO browser_pages (at, conv, site, title) VALUES (?, ?, ?, ?)",
                     (time.time() if now is None else now, conv, urlsplit(address).hostname or "", str(title or "")[:200]))
        conn.execute("DELETE FROM browser_pages WHERE id <= (SELECT MAX(id) FROM browser_pages) - ?", (KEPT,))


def pages(limit=20):
    with db.read() as conn:
        return [dict(row) for row in conn.execute("SELECT id, at, site, title FROM browser_pages ORDER BY id DESC LIMIT ?", (limit,))]


def add_yes(question_id, conv, digest, site, what):
    """Keeps what a card stands for: one step on one page, by its sum."""
    now = time.time()
    with db.write() as conn:
        conn.execute("INSERT INTO browser_yes (question, conv, digest, site, what, created) VALUES (?, ?, ?, ?, ?, ?)", (question_id, conv, digest, site, what[:200], now))
        conn.execute("DELETE FROM browser_yes WHERE created < ?", (now - 90 * 86400,))


def asked(conv, digest):
    """The cards about exactly this step in this conversation that no run has used, the newest first."""
    with db.read() as conn:
        return [row["question"] for row in conn.execute(
            "SELECT question FROM browser_yes WHERE conv = ? AND digest = ? AND used IS NULL ORDER BY created DESC LIMIT 5", (conv, digest))]


def use(question_id):
    """Takes a yes for one step. Only the first to ask gets it."""
    with db.write() as conn:
        return conn.execute("UPDATE browser_yes SET used = ? WHERE question = ? AND used IS NULL", (time.time(), question_id)).rowcount == 1


def give_back(question_id):
    """The yes counts again: the step never reached the page."""
    with db.write() as conn:
        conn.execute("UPDATE browser_yes SET used = NULL WHERE question = ?", (question_id,))


def done(limit=20):
    """The steps he said yes to that were taken."""
    with db.read() as conn:
        return [dict(row) for row in conn.execute("SELECT question AS id, used AS at, site, what FROM browser_yes WHERE used IS NOT NULL ORDER BY used DESC LIMIT ?", (limit,))]


def hand(question_id, conv, site, why):
    """He was asked to take a page over."""
    with db.write() as conn:
        conn.execute("DELETE FROM browser_hands WHERE conv = ?", (conv,))
        conn.execute("INSERT INTO browser_hands (question, conv, site, why, at) VALUES (?, ?, ?, ?, ?)", (question_id, conv, site, why, time.time()))


def hands(conv=None):
    with db.read() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM browser_hands WHERE ? IS NULL OR conv = ? ORDER BY at DESC", (conv, conv))]


def handed(question_id):
    with db.write() as conn:
        conn.execute("DELETE FROM browser_hands WHERE question = ?", (question_id,))
