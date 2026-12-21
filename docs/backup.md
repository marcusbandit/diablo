# Keeping the history

Everything said with Diablo or Milim stays in the main hub's diablo.db for good, and a copy leaves
the box every night. Issue #864.

## What is kept

| Table | Holds | Written by |
|---|---|---|
| messages | every line he said and every reply, both personas, every client and section | the hub |
| messages_gone | a row taken out of messages, whole, with `gone_at`: a retried line, a turn that failed, a standby's unanswered copy | a trigger, before the delete |
| message_versions | the text a row had before an update changed it | a trigger, before the update |
| talks | every exchange between Diablo and Milim, in full | hub/talk.py |
| steps | every tool call (its input) and tool result (its text) of the brain's claude sessions | hub/transcripts.py |

The last four refuse `DELETE`. Each has an FTS5 table beside it (`messages_fts`, `gone_fts`,
`talks_fts`, `steps_fts`), filled by triggers, with æ, ø and å folded to ae, oe and aa before the
unicode61 tokenizer drops case and accents. A database from before this code is indexed the first
time the hub opens it.

`thread_history` searches all of it (hub/threads.py `history`): every word of the query as a prefix,
all of them first, any of them when nothing holds them all, best first.

## Session transcripts

Claude Code deletes a transcript older than `cleanupPeriodDays`, 30 days by default, whenever any
claude process starts on the box. The hub sets it to 36500 in every session it starts and in the
box's own `~/.claude/settings.json`, and hard-links every transcript of the brain's home into
`~/diablo-hub/archive/transcripts/`, so a cleanup that runs anyway removes only its own name. Every
ten minutes hub/transcripts.py reads what each transcript gained into the steps table.

## The nightly copy

Every night after `backup.hour` (4) the main hub takes a `VACUUM INTO` copy of diablo.db, checks it
(`PRAGMA integrity_check`, row counts), gzips it and copies it to each target as
`diablo-YYYYMMDD-HHMMSS.db.gz`, under a `.part` name until it is whole. The copy is spooled beside
diablo.db, not in `/tmp`. Once it has landed, the transcript archive follows with `rsync`, without
`--delete`, and the old copies and any cut `.part` file go. A target keeps every copy of the last
`backup.keep_days` (30) days and the first copy of each month for good.

Targets come from `DIABLO_BACKUP_TO` in local.env (`host:folder`, split by spaces; `off` for none).
Without it the standby hub's box gets `diablo-backups/hub`. A target that cannot be reached is tried
every 15 minutes until it has the day's copy. The self-test reports a target whose newest copy is
older than two days, or whose transcript copy and pruning have failed for two days. `backup.enabled` off stops it.

On the main hub:

    ~/diablo-hub/venv/bin/python -m hub.backup          # a copy now, to every target
    ~/diablo-hub/venv/bin/python -m hub.backup status   # the state, also in ~/.local/state/diablo/backup.json

## Restoring

1. Stop the hub: `sudo systemctl stop diablo-hub` (the standby keeps the phone going).
2. On the hub's box, keep what is there: `mv ~/diablo-hub/diablo.db ~/diablo-hub/diablo.db.broken`
   and the same for its `-wal` and `-shm` files.
3. Fetch and unpack the newest copy:
   `scp <backup box>:diablo-backups/hub/diablo-YYYYMMDD-HHMMSS.db.gz /tmp/ && gunzip -c /tmp/diablo-*.db.gz > ~/diablo-hub/diablo.db`
4. Check it: `python3 -c "import sqlite3; print(sqlite3.connect('$HOME/diablo-hub/diablo.db').execute('PRAGMA integrity_check').fetchone())"` prints `('ok',)`.
5. Start the hub. Lines said since the copy are on the standby if it served them; otherwise they are
   in the `.broken` file, which `sqlite3 .recover` can often still read.

The transcripts come back with `rsync -a <backup box>:diablo-backups/hub/transcripts/ ~/diablo-hub/archive/transcripts/`.
