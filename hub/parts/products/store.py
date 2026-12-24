"""The products he scanned or photographed, as stored, one row each."""

import json

from ... import db

TABLES = """
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE,
    name_key TEXT NOT NULL,
    data TEXT NOT NULL,
    source TEXT NOT NULL,
    created REAL NOT NULL,
    updated REAL NOT NULL,
    used REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS products_name ON products (name_key);
CREATE INDEX IF NOT EXISTS products_used ON products (used);
"""

COLUMNS = "id, code, name_key, data, source, created, updated, used"


def shape(row):
    if row is None:
        return None
    return {**json.loads(row["data"]), "id": row["id"], "code": row["code"], "source": row["source"], "updated": row["updated"],
            "used": row["used"]}


def _one(where, value):
    with db.read() as conn:
        return shape(conn.execute(f"SELECT {COLUMNS} FROM products WHERE {where} = ?", (value,)).fetchone())


def get(product_id):
    return _one("id", product_id)


def by_code(code):
    return _one("code", code)


def named(name_key):
    with db.read() as conn:
        rows = conn.execute(f"SELECT {COLUMNS} FROM products WHERE name_key = ? ORDER BY used DESC LIMIT 10", (name_key,)).fetchall()
    return [shape(row) for row in rows]


def recent(limit):
    with db.read() as conn:
        rows = conn.execute(f"SELECT {COLUMNS} FROM products ORDER BY used DESC, id DESC LIMIT ?", (int(limit),)).fetchall()
    return [shape(row) for row in rows]


def put(data, name_key, source, now, code=None, product_id=None):
    """Writes a product and gives its id. It lands on the row of its id, else of its code. A product keeps the code it
    has, and a code stays with the product that has it."""
    text = json.dumps(data)
    with db.transaction() as conn:
        holder = conn.execute("SELECT id FROM products WHERE code = ?", (code,)).fetchone() if code else None
        if product_id is None and holder is not None:
            product_id = holder["id"]
        row = conn.execute("SELECT id, code FROM products WHERE id = ?", (product_id,)).fetchone() if product_id else None
        if row is None:
            return conn.execute(
                "INSERT INTO products (code, name_key, data, source, created, updated, used) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (None if holder else code, name_key, text, source, now, now, now)).lastrowid
        kept = row["code"] or (code if holder is None else None)
        conn.execute("UPDATE products SET code = ?, name_key = ?, data = ?, source = ?, updated = ?, used = ? WHERE id = ?",
                     (kept, name_key, text, source, now, now, row["id"]))
        return row["id"]


def touch(product_id, now):
    with db.write() as conn:
        conn.execute("UPDATE products SET used = ? WHERE id = ?", (now, product_id))
