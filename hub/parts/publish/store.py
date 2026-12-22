"""The pages that are online, and what was found in them when they were looked through."""

import json
import time

from ... import db

TABLES = """
CREATE TABLE IF NOT EXISTS publish_pages (
    artifact TEXT PRIMARY KEY,
    host TEXT NOT NULL,
    account TEXT NOT NULL,
    name TEXT NOT NULL,
    address TEXT NOT NULL,
    state TEXT NOT NULL,
    version INTEGER NOT NULL,
    first REAL NOT NULL,
    changed REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS publish_looks (
    digest TEXT PRIMARY KEY,
    found TEXT,
    at REAL NOT NULL
);
"""
# online: it is there. unsure: the host did not say how it went, so it may be there. It stays on the list until it is taken down.
ONLINE, UNSURE = "online", "unsure"
LOOKS_KEPT_S = 30 * 86400


def page(artifact):
    with db.read() as conn:
        row = conn.execute("SELECT * FROM publish_pages WHERE artifact = ?", (artifact,)).fetchone()
    return dict(row) if row else None


def pages():
    """Every page that is or may be online, the one changed last first."""
    with db.read() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM publish_pages ORDER BY changed DESC")]


def keep(row):
    with db.write() as conn:
        conn.execute("INSERT OR REPLACE INTO publish_pages (artifact, host, account, name, address, state, version, first, changed)"
                     " VALUES (:artifact, :host, :account, :name, :address, :state, :version, :first, :changed)", row)


def drop(artifact):
    with db.write() as conn:
        conn.execute("DELETE FROM publish_pages WHERE artifact = ?", (artifact,))


def looked(digest):
    """What was found under this digest as (the list or None when nobody could look, when), or None."""
    with db.read() as conn:
        row = conn.execute("SELECT found, at FROM publish_looks WHERE digest = ?", (digest,)).fetchone()
    return (json.loads(row["found"]) if row["found"] else None, row["at"]) if row else None


def note_look(digest, found, now=None):
    now = time.time() if now is None else now
    with db.write() as conn:
        conn.execute("DELETE FROM publish_looks WHERE at < ?", (now - LOOKS_KEPT_S,))
        conn.execute("INSERT OR REPLACE INTO publish_looks (digest, found, at) VALUES (?, ?, ?)", (digest, None if found is None else json.dumps(found, ensure_ascii=False), now))
