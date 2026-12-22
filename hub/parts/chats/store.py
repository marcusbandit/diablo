"""Whose chat it is in each app. Only that account is ever answered there."""

import time

from ... import db

TABLES = """
CREATE TABLE IF NOT EXISTS chat_owners (
    app TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    chat TEXT NOT NULL DEFAULT '',
    since REAL NOT NULL
);
"""


def owner(app):
    """{"owner", "name", "chat", "since"} of the account that is his in this app, or None."""
    with db.read() as conn:
        row = conn.execute("SELECT owner, name, chat, since FROM chat_owners WHERE app = ?", (app,)).fetchone()
    return dict(row) if row else None


def bind(app, owner_id, name="", chat=""):
    with db.write() as conn:
        conn.execute("INSERT OR REPLACE INTO chat_owners (app, owner, name, chat, since) VALUES (?, ?, ?, ?, ?)",
                     (app, str(owner_id), str(name or "")[:80], str(chat or ""), time.time()))


def wrote_in(app, chat):
    """Keeps which chat is his own with the bot, for what the hub sends by itself."""
    with db.write() as conn:
        conn.execute("UPDATE chat_owners SET chat = ? WHERE app = ? AND chat != ?", (str(chat), app, str(chat)))


def forget(app):
    with db.write() as conn:
        conn.execute("DELETE FROM chat_owners WHERE app = ?", (app,))
