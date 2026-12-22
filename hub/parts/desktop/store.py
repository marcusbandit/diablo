"""The tables of what is shown on his desk (hub/parts/desktop/onscreen.py)."""

TABLES = """
CREATE TABLE IF NOT EXISTS screen_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL,
    updated REAL NOT NULL,
    shown REAL,
    visible INTEGER NOT NULL DEFAULT 0,
    until REAL,
    show TEXT NOT NULL DEFAULT '',
    data TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS screen_items_show ON screen_items (show);
"""
