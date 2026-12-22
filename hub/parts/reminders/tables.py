"""What the hub keeps of scheduled work: the reminder service's schedules as it last told them, and every run."""

TABLES = """
CREATE TABLE IF NOT EXISTS schedules (
    id INTEGER PRIMARY KEY,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS schedule_runs (
    client_id TEXT PRIMARY KEY,
    schedule INTEGER NOT NULL,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    text TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    options TEXT NOT NULL DEFAULT '{}',
    recurrence TEXT NOT NULL DEFAULT '',
    due REAL NOT NULL,
    manual INTEGER NOT NULL DEFAULT 0,
    missed INTEGER NOT NULL DEFAULT 0,
    late INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL,
    error TEXT NOT NULL DEFAULT '',
    started REAL,
    finished REAL,
    attempt INTEGER NOT NULL DEFAULT 0,
    next_try REAL,
    resumed INTEGER NOT NULL DEFAULT 0,
    hub TEXT NOT NULL DEFAULT '',
    said INTEGER,
    reply_id INTEGER,
    reply TEXT,
    steps TEXT NOT NULL DEFAULT '[]',
    asked TEXT NOT NULL DEFAULT '[]',
    model TEXT NOT NULL DEFAULT '',
    own INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS schedule_runs_due ON schedule_runs (due);
CREATE INDEX IF NOT EXISTS schedule_runs_schedule ON schedule_runs (schedule, due);
"""
