"""What was said in the group room. It is a book of its own: nothing of it stands in the one main conversation."""

import json
import time

from ... import db, questions

HIM = "him"
SHOWN = 200
TABLES = """
CREATE TABLE IF NOT EXISTS group_lines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at REAL NOT NULL,
    who TEXT NOT NULL,
    name TEXT NOT NULL,
    text TEXT NOT NULL,
    objects TEXT NOT NULL DEFAULT '[]',
    problem TEXT NOT NULL DEFAULT '',
    client TEXT NOT NULL DEFAULT ''
);
"""


def add(who, name, text, objects=(), problem="", client=""):
    with db.write() as conn:
        row = conn.execute("INSERT INTO group_lines (at, who, name, text, objects, problem, client) VALUES (?, ?, ?, ?, ?, ?, ?)",
                           (time.time(), who, name, text, json.dumps(list(objects or ())), problem, client))
        return row.lastrowid


def sent(client):
    """Whether a line of his is here already: an app sends one again when it did not hear that it arrived."""
    with db.read() as conn:
        return bool(client) and conn.execute("SELECT 1 FROM group_lines WHERE client = ? AND who = ?", (client, HIM)).fetchone() is not None


def last(most=SHOWN, before=None):
    """The newest lines, oldest first."""
    with db.read() as conn:
        rows = conn.execute("SELECT id, at, who, name, text, objects, problem FROM group_lines WHERE id < ? ORDER BY id DESC LIMIT ?",
                            (before or 1 << 62, most)).fetchall()
    return [dict(row, objects=[now(each) for each in json.loads(row["objects"])]) for row in reversed(rows)]


def cards():
    """The questions that stand under a line here, each with when that line came."""
    with db.read() as conn:
        rows = conn.execute("SELECT at, objects FROM group_lines ORDER BY id DESC LIMIT ?", (SHOWN,)).fetchall()
    return {block.get("question_id") or block.get("id"): row["at"] for row in rows for block in json.loads(row["objects"])
            if isinstance(block, dict) and block.get("kind") == "question"}


def now(block):
    """A block as it stands now: the card of a question changes when he answers it anywhere."""
    if isinstance(block, dict) and block.get("kind") == "question":
        question = questions.get(block.get("question_id") or block.get("id"))
        return questions.public(question) if question else block
    return block


def clear():
    with db.write() as conn:
        conn.execute("DELETE FROM group_lines")
