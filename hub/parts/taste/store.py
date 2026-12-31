"""What he and the people around him like and avoid, as stored."""

from ... import db

TABLES = """
CREATE TABLE IF NOT EXISTS tastes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person TEXT NOT NULL,
    person_key TEXT NOT NULL,
    category TEXT NOT NULL,
    item TEXT NOT NULL,
    item_key TEXT NOT NULL,
    context TEXT NOT NULL DEFAULT '',
    context_key TEXT NOT NULL DEFAULT '',
    stance TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    certainty TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    aspiration TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS tastes_key ON tastes (person_key, category, item_key, context_key);
"""

TASTE_COLUMNS = ("person", "person_key", "category", "item", "item_key", "context", "context_key", "stance", "note",
                 "certainty", "source", "aspiration", "created", "updated")


class Held(Exception):
    """An entry that stays as it is."""

    def __init__(self, row):
        super().__init__(row["item"])
        self.row = row


def key(entry):
    return tuple(entry[name] for name in ("person_key", "category", "item_key", "context_key"))


def same(entry):
    """The stored entry with the same person, category, item and context, or None."""
    with db.read() as conn:
        row = conn.execute(
            "SELECT id, %s FROM tastes WHERE person_key = ? AND category = ? AND item_key = ? AND context_key = ?" % ", ".join(TASTE_COLUMNS),
            (entry["person_key"], entry["category"], entry["item_key"], entry["context_key"]),
        ).fetchone()
    return dict(row) if row else None


def put_taste(entry, holds=lambda row: False):
    """Writes one taste entry, replacing the one with the same person, category, item and context, unless holds says
    that one stays. Returns (id, "added" or "updated")."""
    with db.write() as conn:
        row = conn.execute(
            "SELECT * FROM tastes WHERE person_key = ? AND category = ? AND item_key = ? AND context_key = ?",
            (entry["person_key"], entry["category"], entry["item_key"], entry["context_key"]),
        ).fetchone()
        if row is not None:
            if holds(dict(row)):
                raise Held(dict(row))
            names = [name for name in TASTE_COLUMNS if name != "created"]
            conn.execute(
                "UPDATE tastes SET %s WHERE id = ?" % ", ".join(f"{name} = ?" for name in names),
                [entry[name] for name in names] + [row["id"]],
            )
            return row["id"], "updated"
        cur = conn.execute(
            "INSERT INTO tastes (%s) VALUES (%s)" % (", ".join(TASTE_COLUMNS), ", ".join("?" * len(TASTE_COLUMNS))),
            [entry[name] for name in TASTE_COLUMNS],
        )
        return cur.lastrowid, "added"


def tastes(person_key=None, category=None):
    sql = "SELECT id, %s FROM tastes" % ", ".join(TASTE_COLUMNS)
    where, args = [], []
    if person_key is not None:
        where.append("person_key = ?")
        args.append(person_key)
    if category is not None:
        where.append("category = ?")
        args.append(category)
    if where:
        sql += " WHERE " + " AND ".join(where)
    with db.read() as conn:
        rows = conn.execute(sql + " ORDER BY id ASC", args).fetchall()
    return [dict(row) for row in rows]


def taste(entry_id):
    with db.read() as conn:
        row = conn.execute("SELECT id, %s FROM tastes WHERE id = ?" % ", ".join(TASTE_COLUMNS), (entry_id,)).fetchone()
    return dict(row) if row else None


def set_taste(entry_id, entry):
    """Rewrites an entry by id. Returns False when another entry already holds the same key."""
    with db.write() as conn:
        clash = conn.execute(
            "SELECT id FROM tastes WHERE person_key = ? AND category = ? AND item_key = ? AND context_key = ? AND id != ?",
            (entry["person_key"], entry["category"], entry["item_key"], entry["context_key"], entry_id),
        ).fetchone()
        if clash is not None:
            return False
        names = [name for name in TASTE_COLUMNS if name != "created"]
        conn.execute(
            "UPDATE tastes SET %s WHERE id = ?" % ", ".join(f"{name} = ?" for name in names),
            [entry[name] for name in names] + [entry_id],
        )
        return True


def remove_taste(entry_id):
    with db.write() as conn:
        cur = conn.execute("DELETE FROM tastes WHERE id = ?", (entry_id,))
        return cur.rowcount > 0
