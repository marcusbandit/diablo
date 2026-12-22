"""The tables of the artifacts. The triggers refuse to delete one or a file of one, or to change a version."""

TABLES = """
CREATE TABLE IF NOT EXISTS artifacts (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    kind TEXT NOT NULL,
    lang TEXT NOT NULL DEFAULT '',
    version INTEGER NOT NULL,
    conv TEXT NOT NULL DEFAULT '',
    persona TEXT NOT NULL DEFAULT '',
    pinned REAL,
    deleted REAL,
    created REAL NOT NULL,
    updated REAL NOT NULL,
    title_at REAL NOT NULL,
    pinned_at REAL NOT NULL,
    deleted_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS artifacts_updated ON artifacts (updated);
CREATE TABLE IF NOT EXISTS artifact_versions (
    artifact TEXT NOT NULL,
    version INTEGER NOT NULL,
    content TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    by TEXT NOT NULL DEFAULT '',
    restored INTEGER,
    created REAL NOT NULL,
    PRIMARY KEY (artifact, version)
);
CREATE TABLE IF NOT EXISTS artifact_media (
    id TEXT PRIMARY KEY,
    type TEXT NOT NULL,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    size INTEGER NOT NULL,
    data TEXT NOT NULL,
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS artifact_touched (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    artifact TEXT NOT NULL,
    conv TEXT NOT NULL,
    turn TEXT NOT NULL DEFAULT '',
    at REAL NOT NULL
);
CREATE TRIGGER IF NOT EXISTS artifacts_kept BEFORE DELETE ON artifacts
BEGIN SELECT RAISE(ABORT, 'an artifact is only ever marked deleted'); END;
CREATE TRIGGER IF NOT EXISTS artifact_versions_kept BEFORE DELETE ON artifact_versions
BEGIN SELECT RAISE(ABORT, 'every version of an artifact is kept'); END;
CREATE TRIGGER IF NOT EXISTS artifact_versions_fixed BEFORE UPDATE ON artifact_versions
BEGIN SELECT RAISE(ABORT, 'a version of an artifact never changes'); END;
CREATE TRIGGER IF NOT EXISTS artifact_media_kept BEFORE DELETE ON artifact_media
BEGIN SELECT RAISE(ABORT, 'a picture of an artifact is kept'); END;
CREATE TRIGGER IF NOT EXISTS artifact_media_fixed BEFORE UPDATE ON artifact_media
BEGIN SELECT RAISE(ABORT, 'a picture of an artifact never changes'); END;
"""
