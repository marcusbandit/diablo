"""The mail part's own settings, and its database, mail.db: the mails it sorted, the approvals and what it sent."""

import os
import sqlite3
import threading
from pathlib import Path

from ... import localenv, owner, settings

STATE = Path.home() / ".local" / "state" / "diablo"
ACCOUNT_NAMES = localenv.mail_accounts()

DEFAULTS = {
    "mail.enabled": "1",
    # The addresses are this box's, from ~/.config/diablo/local.env, never written here.
    "mail.accounts": localenv.get("DIABLO_MAIL_ACCOUNTS"),
    "mail.reply_from": next(iter(ACCOUNT_NAMES), ""),
    "mail.priority": localenv.get("DIABLO_MAIL_AGENT"),
    "mail.autoreply": localenv.get("DIABLO_MAIL_AGENT"),
    "mail.names": f"{localenv.get('DIABLO_MAIL_AGENT')}={owner.peer()}" if localenv.get("DIABLO_MAIL_AGENT") else "",
    "mail.model.default": "opus",
    "mail.effort.default": "medium",
    "mail.model.priority": "opus",
    "mail.effort.priority": "medium",
    "mail.model.reply": "opus",
    "mail.effort.reply": "medium",
    "mail.spam": "1",
    "mail.nudge_hours": "3",
    "mail.quiet_hours": "23-8",
    "mail.poll_seconds": "60",
    "mail.always_after": "3",
    "mail.check_seconds": "120",
    "mail.max_replies": "3",
    "mail.limit_warn": "0.9",
    "mail.hints": localenv.get("DIABLO_MAIL_HINTS"),
}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS mails (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account TEXT NOT NULL,
    uid TEXT NOT NULL,
    message_id TEXT NOT NULL DEFAULT '',
    sender TEXT NOT NULL DEFAULT '',
    sender_name TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    received REAL NOT NULL,
    category TEXT NOT NULL DEFAULT 'other',
    important INTEGER NOT NULL DEFAULT 0,
    summary TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'other',
    trust TEXT NOT NULL DEFAULT 'plain',
    model TEXT NOT NULL DEFAULT '',
    pinged INTEGER NOT NULL DEFAULT 0,
    replied TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    attempts INTEGER NOT NULL DEFAULT 0,
    told INTEGER NOT NULL DEFAULT 1,
    UNIQUE(account, uid)
);
CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mail_id INTEGER,
    sender TEXT NOT NULL,
    what TEXT NOT NULL,
    task TEXT NOT NULL,
    task_kind TEXT NOT NULL,
    payload TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending',
    decided_by TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL,
    decided REAL
);
CREATE TABLE IF NOT EXISTS rules (
    sender TEXT NOT NULL,
    task_kind TEXT NOT NULL,
    approved INTEGER NOT NULL DEFAULT 0,
    always INTEGER NOT NULL DEFAULT 0,
    offered INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (sender, task_kind)
);
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    approval_id INTEGER NOT NULL,
    decision TEXT NOT NULL,
    by TEXT NOT NULL,
    created REAL NOT NULL,
    done REAL
);
CREATE TABLE IF NOT EXISTS sent (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mail_id INTEGER,
    sender TEXT NOT NULL,
    at REAL NOT NULL,
    automatic INTEGER NOT NULL,
    text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outbox (
    question TEXT PRIMARY KEY,
    account TEXT NOT NULL,
    target TEXT NOT NULL,
    subject TEXT NOT NULL,
    at REAL NOT NULL,
    state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS seen (
    account TEXT PRIMARY KEY,
    last_uid INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS nudges (
    mail_id INTEGER PRIMARY KEY,
    account TEXT NOT NULL,
    folder TEXT NOT NULL DEFAULT '',
    uid TEXT NOT NULL,
    due REAL,
    nudge_at REAL NOT NULL,
    nudged REAL,
    told REAL,
    done REAL
);
"""

_lock = threading.Lock()
_conn = None


def setting(key):
    value = settings.get(key)
    if value is None or value == "":
        value = DEFAULTS.get(key, "")
    if key == "mail.reply_from" and not value:
        value = next(iter(accounts()), "")
    return str(value)


def number(key, fallback):
    try:
        return int(float(setting(key)))
    except ValueError:
        return fallback


def addresses(key):
    return {part.strip().lower() for part in setting(key).split(",") if part.strip()}


def pairs(key):
    out = {}
    for part in setting(key).split(","):
        name, _, value = part.partition("=")
        if name.strip() and value.strip():
            out[name.strip()] = value.strip()
    return out


def accounts():
    return pairs("mail.accounts")


def agent_name(sender):
    return {k.lower(): v for k, v in pairs("mail.names").items()}.get(sender.lower(), sender)


def db_path():
    chosen = os.environ.get("DIABLO_MAIL_DB")
    return Path(chosen) if chosen else STATE / "mail.db"


def conn():
    global _conn
    if _conn is None:
        path = db_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        _conn = sqlite3.connect(str(path), check_same_thread=False, timeout=30)
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.executescript(SCHEMA_SQL)
        if "told" not in {row["name"] for row in _conn.execute("PRAGMA table_info(mails)")}:
            with _conn:
                _conn.execute("ALTER TABLE mails ADD COLUMN told INTEGER NOT NULL DEFAULT 1")
    return _conn


def close():
    global _conn
    if _conn is not None:
        _conn.close()
    _conn = None


def query(sql, args=()):
    with _lock:
        return [dict(row) for row in conn().execute(sql, args).fetchall()]


def write(sql, args=()):
    with _lock, conn():
        return conn().execute(sql, args).lastrowid


def mail_row(mail_id):
    rows = query("SELECT * FROM mails WHERE id = ?", (mail_id,))
    return rows[0] if rows else None
