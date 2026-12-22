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
"""
KEPT = 200


def opened(conv, address, title, now=None):
    with db.write() as conn:
        conn.execute("INSERT INTO browser_pages (at, conv, site, title) VALUES (?, ?, ?, ?)",
                     (time.time() if now is None else now, conv, urlsplit(address).hostname or "", str(title or "")[:200]))
        conn.execute("DELETE FROM browser_pages WHERE id <= (SELECT MAX(id) FROM browser_pages) - ?", (KEPT,))


def pages(limit=20):
    with db.read() as conn:
        return [dict(row) for row in conn.execute("SELECT id, at, site, title FROM browser_pages ORDER BY id DESC LIMIT ?", (limit,))]
