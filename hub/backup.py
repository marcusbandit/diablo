"""The hub's database leaves the box every night (#864), so a lost disk never loses the history.

Once a day, after backup.hour (4, local time), the main hub takes a consistent copy of diablo.db
(VACUUM INTO, the same as the standby's snapshot), checks it (integrity_check, row counts), packs it
with gzip and copies it to every target as diablo-YYYYMMDD-HHMMSS.db.gz, under a .part name first so
a cut copy never looks whole. The transcript archive (hub/transcripts.py) follows with rsync, which
only ever adds. Then each target keeps every copy from the last backup.keep_days (30) days and the
first copy of each month for good; older dailies go.

A target is `host:folder`, the folder relative to the home there. DIABLO_BACKUP_TO in local.env lists
them, split by spaces or commas, or says off; without it the standby hub's box gets
diablo-backups/hub. A target that cannot be reached is tried again every CHECK_S until it has today's
copy. The state, per target, is in ~/.local/state/diablo/backup.json; the self-test reports a target
whose newest copy is older than STALE_S (hub/parts/selftest/selftest.py).

    python -m hub.backup          a copy now, to every target
    python -m hub.backup status   the state

Restoring: docs/backup.md.
"""

import asyncio
import gzip
import json
import logging
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import db, fleet, localenv, settings, duty, transcripts

logger = logging.getLogger(__name__)

STATE = Path(os.environ.get("DIABLO_BACKUP_STATE") or Path.home() / ".local" / "state" / "diablo" / "backup.json")
DEFAULT_FOLDER = "diablo-backups/hub"
CHECK_S = 900
FIRST_DELAY_S = 300
STALE_S = 2 * 86400
SSH = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]
NAME = re.compile(r"^diablo-(\d{8})-(\d{6})\.db\.gz$")
COUNTED = ("messages", "messages_gone", "steps", "talks", "facts")


def _number(key, default):
    try:
        return float(settings.get(key) or default)
    except (TypeError, ValueError):
        return default


def enabled():
    return str(settings.get("backup.enabled") or "on").lower() not in ("off", "false", "0", "no")


def targets():
    """Where the copies go: [(host, folder)]."""
    raw = localenv.get("DIABLO_BACKUP_TO").strip()
    if raw.lower() == "off":
        return []
    if not raw:
        spare = fleet.by_role("standby")
        return [(spare, DEFAULT_FOLDER)] if spare else []
    found = []
    for entry in re.split(r"[\s,]+", raw):
        host, _, folder = entry.partition(":")
        if host:
            found.append((host, folder.strip("/") or DEFAULT_FOLDER))
    return found


def key(target):
    return f"{target[0]}:{target[1]}"


def load(path=None):
    try:
        data = json.loads(Path(path or STATE).read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save(data, path=None):
    path = Path(path or STATE)
    path.parent.mkdir(parents=True, exist_ok=True)
    spare = path.with_name(path.name + ".tmp")
    spare.write_text(json.dumps(data, indent=1))
    os.replace(spare, path)


def last_slot(now, hour):
    """The newest backup.hour that has passed."""
    local = time.localtime(now)
    slot = time.mktime((local.tm_year, local.tm_mon, local.tm_mday, int(hour), 0, 0, 0, 0, -1))
    return slot if slot <= now else slot - 86400


def due(data, now, hour):
    """The targets without a good copy since the last slot."""
    slot = last_slot(now, hour)
    return [t for t in targets() if float((data.get(key(t)) or {}).get("ok_at") or 0) < slot]


def snapshot(folder):
    """A checked, gzipped copy of the database in folder: (path, counts)."""
    raw = os.path.join(folder, "diablo.db")
    db.snapshot_to(raw)
    conn = sqlite3.connect(raw)
    try:
        check = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if check != "ok":
            raise RuntimeError(f"the copy failed its integrity check: {check[:200]}")
        have = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        counts = {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in COUNTED if t in have}
    finally:
        conn.close()
    packed = time.strftime("diablo-%Y%m%d-%H%M%S.db.gz")
    out = os.path.join(folder, packed)
    with open(raw, "rb") as source, gzip.open(out, "wb", compresslevel=6) as target:
        shutil.copyfileobj(source, target, 1 << 20)
    os.unlink(raw)
    return out, counts


def to_drop(names, now, keep_days):
    """The copies a target lets go: dailies older than keep_days, except each month's first."""
    dated = sorted((m.group(1) + m.group(2), n) for n in names if (m := NAME.match(n)))
    firsts, drop = set(), []
    for stamp, name in dated:
        month = stamp[:6]
        if month not in firsts:
            firsts.add(month)
            continue
        made = time.mktime(time.strptime(stamp, "%Y%m%d%H%M%S"))
        if now - made > keep_days * 86400:
            drop.append(name)
    return drop


def _run(argv, timeout, run=subprocess.run):
    done = run(argv, capture_output=True, text=True, timeout=timeout)
    if done.returncode != 0:
        raise RuntimeError(f"{argv[0]} exited {done.returncode}: {(done.stderr or done.stdout).strip()[-300:]}")
    return done.stdout


def push(packed, target, run=subprocess.run):
    """The database copy to one target, whole or not at all. Raises on failure."""
    host, folder = target
    name = os.path.basename(packed)
    there = shlex.quote(folder)
    _run(["ssh", *SSH, host, f"mkdir -p {there}/transcripts"], 60, run)
    _run(["scp", "-q", *SSH, packed, f"{host}:{shlex.quote(folder + '/' + name + '.part')}"], 3600, run)
    _run(["ssh", *SSH, host, f"mv {shlex.quote(folder + '/' + name + '.part')} {shlex.quote(folder + '/' + name)}"], 60, run)
    return name


def tidy(target, now, keep_days, archive=None, run=subprocess.run):
    """After a copy: the transcript archive follows, then the old dailies and any cut .part copy go."""
    host, folder = target
    archive = Path(archive or transcripts.ARCHIVE)
    if archive.is_dir():
        _run(["rsync", "-a", "--partial", "-e", "ssh " + " ".join(SSH), f"{archive}/",
              f"{host}:{shlex.quote(folder + '/transcripts/')}"], 3600, run)
    listed = _run(["ssh", *SSH, host, f"ls -1 {shlex.quote(folder)}"], 60, run).split()
    gone = to_drop(listed, now, keep_days) + [n for n in listed if n.endswith(".db.gz.part")]
    if gone:
        _run(["ssh", *SSH, host, f"cd {shlex.quote(folder)} && rm -f -- " + " ".join(shlex.quote(n) for n in gone)], 60, run)


def once(now=None, path=None, only=None, run=subprocess.run):
    """Copies the database to the targets that need it (only, or every due one). The state per target."""
    now = time.time() if now is None else now
    data = load(path)
    wanted = only if only is not None else due(data, now, _number("backup.hour", 4))
    if not wanted:
        return data
    keep_days = _number("backup.keep_days", 30)
    # Beside the database, not in /tmp, which is memory on some boxes.
    with tempfile.TemporaryDirectory(prefix="diablo-backup-", dir=os.path.dirname(db.path() or ".") or ".") as folder:
        packed, counts = snapshot(folder)
        size = os.path.getsize(packed)
        for target in wanted:
            entry = dict(data.get(key(target)) or {}, tried_at=now)
            entry.setdefault("first_at", now)
            try:
                entry.update(ok_at=now, file=push(packed, target, run=run), bytes=size, counts=counts, error="")
                logger.info("backup: %s has %s (%d bytes)", key(target), entry["file"], size)
            except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                entry["error"] = str(error)[:300]
                logger.warning("backup: %s failed: %s", key(target), error)
            else:
                try:
                    tidy(target, now, keep_days, run=run)
                    entry.update(tidy_ok_at=now, tidy_error="")
                except (OSError, RuntimeError, subprocess.SubprocessError) as error:
                    entry["tidy_error"] = str(error)[:300]
                    logger.warning("backup: %s has the copy, but the transcripts or the pruning failed: %s", key(target), error)
            data[key(target)] = entry
    save(data, path)
    return data


def stale(now=None, path=None):
    """The targets whose newest good copy, or newest transcript copy and pruning, is older than STALE_S."""
    if not enabled():
        return []
    now = time.time() if now is None else now
    data = load(path)
    out = []
    for target in targets():
        entry = data.get(key(target)) or {}
        since = float(entry.get("ok_at") or 0) or float(entry.get("first_at") or 0) or float(data.get("started_at") or now)
        tidied = float(entry.get("tidy_ok_at") or 0) or float(entry.get("first_at") or 0) or now
        if now - since > STALE_S or (entry.get("tidy_error") and now - tidied > STALE_S):
            out.append((key(target), entry))
    return out


async def run():
    if duty.is_standby():
        return
    data = load()
    data.setdefault("started_at", time.time())
    save(data)
    await asyncio.sleep(FIRST_DELAY_S)
    while True:
        try:
            if enabled():
                await asyncio.to_thread(once)
        except Exception:
            logger.exception("backup: the nightly copy failed")
        await asyncio.sleep(CHECK_S)


def main(argv):
    from .mcp_server import DB_PATH

    db.init(DB_PATH)
    if argv[:1] == ["status"]:
        print(json.dumps({"targets": [key(t) for t in targets()], **load()}, indent=1))
        return 0
    data = once(only=targets())
    print(json.dumps(data, indent=1))
    return 0 if all(not (data.get(key(t)) or {}).get("error") for t in targets()) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
