"""The brain's claude session transcripts, kept for good and read into the history (#864).

Every claude session the hub runs writes a transcript under ~/.claude/projects/<its home>/, with each
tool call and what came back. Claude Code deletes transcripts older than cleanupPeriodDays (30 by
default) whenever any claude process starts on the box, which is how every tool result from before
mid-November went. Three things stop that:

    the setting     every session the hub starts carries cleanupPeriodDays KEEP_DAYS (hub/footprint.py),
                    and guard() writes the same into the box's own ~/.claude/settings.json, which the
                    other claude processes on the box read.
    the archive     each transcript is hard-linked into ~/diablo-hub/archive/transcripts, outside
                    ~/.claude, so a cleanup that runs anyway unlinks only its own name. A box where a
                    link cannot be made gets a copy. hub/backup.py takes the archive off the box.
    the index       ingest() reads what each transcript gained since the last read and keeps every
                    tool call and result in the steps table (hub/history.py), where thread_history
                    finds them. A file is read from where the last read stopped, whole lines only.
                    read_again() goes once over what was read before #973.

run() does both every INTERVAL_S on the main hub; a standby only mirrors.
"""

import asyncio
import json
import logging
import os
import re
import shutil
import sqlite3
import time
from datetime import datetime
from pathlib import Path

from . import db, duty, history, personas, skillbook

logger = logging.getLogger(__name__)

KEEP_DAYS = 36500
INTERVAL_S = 600
FIRST_DELAY_S = 60
PAUSE_S = 0.02
CHUNK = 8 << 20
CUT_AT = ("\u2028", "\u2029", "\x85")
AGAIN_KEY = "transcripts.again"
AGAIN_DONE = "done"
AGAIN_FILES = 5
ARCHIVE = Path(__file__).resolve().parent.parent / "archive" / "transcripts"
PERSONA_MARKS = {
    personas.DIABLO: f"{personas.name(personas.MILIM)} keeps a history of her own",
    personas.MILIM: f"{personas.name(personas.DIABLO)} keeps a history of his own",
}


def claude_dir():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def project_name(path):
    """The folder name Claude Code gives a working directory: every character but a letter or digit
    becomes a dash."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def folder():
    return claude_dir() / "projects" / project_name(skillbook.home())


def guard(settings_path=None):
    """Makes sure claude on this box never deletes a transcript for age: cleanupPeriodDays of at least
    KEEP_DAYS in its own settings.json, every other key left as it was. True when it wrote."""
    path = Path(settings_path) if settings_path else claude_dir() / "settings.json"
    # A settings.json kept elsewhere and linked in (dotfiles) is written where it lives, and stays a link.
    path = path.resolve() if path.is_symlink() else path
    try:
        current = json.loads(path.read_text()) if path.exists() else {}
    except (OSError, ValueError):
        logger.warning("transcripts: %s is not readable json, left alone", path)
        return False
    if not isinstance(current, dict):
        return False
    try:
        if float(current.get("cleanupPeriodDays") or 0) >= KEEP_DAYS:
            return False
    except (TypeError, ValueError):
        pass
    current["cleanupPeriodDays"] = KEEP_DAYS
    path.parent.mkdir(parents=True, exist_ok=True)
    spare = path.with_name(path.name + ".diablo-tmp")
    spare.write_text(json.dumps(current, indent=2) + "\n")
    if path.exists():
        shutil.copymode(path, spare)
    os.replace(spare, path)
    logger.info("transcripts: claude on this box keeps its sessions for good (cleanupPeriodDays %d)", KEEP_DAYS)
    return True


def archive(source, root=None, archive_root=None):
    """Keeps one transcript in the archive: a hard link, so it lives on when claude unlinks its own
    name, or a copy where a link cannot be made. Returns the archived path."""
    root = Path(root) if root else folder()
    target = Path(archive_root or ARCHIVE) / root.name / Path(source).relative_to(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        try:
            if os.path.samefile(source, target):
                return target
        except OSError:
            pass
        if target.stat().st_size >= Path(source).stat().st_size:
            return target
        target.unlink()
    try:
        os.link(source, target)
    except OSError:
        shutil.copy2(source, target)
    return target


def _ts(record):
    try:
        return datetime.fromisoformat(str(record.get("timestamp")).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def _result_text(content):
    if isinstance(content, str):
        return content
    parts = []
    for block in content if isinstance(content, list) else []:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(str(block.get("text") or ""))
    return "\n".join(parts)


def _persona_of(record):
    content = (record.get("message") or {}).get("content")
    texts = [content] if isinstance(content, str) else [
        str(b.get("text") or "") for b in content or [] if isinstance(b, dict) and b.get("type") == "text"]
    for text in texts:
        for persona, mark in PERSONA_MARKS.items():
            if mark in text:
                return persona
    return None


def steps_of(lines, session, persona=None, names=None):
    """(steps, persona) from transcript lines: every tool call with its input and every tool result with
    its text. names maps call ids to tool names across reads."""
    names = {} if names is None else names
    found = []
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not isinstance(record, dict):
            continue
        if persona is None and record.get("type") == "user":
            persona = _persona_of(record)
        content = (record.get("message") or {}).get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use" and block.get("id"):
                names[block["id"]] = block.get("name") or ""
                found.append({"call": block["id"], "kind": "call", "tool": block.get("name") or "", "ts": _ts(record),
                              "session": session, "text": json.dumps(block.get("input"), ensure_ascii=False)})
            elif block.get("type") == "tool_result" and block.get("tool_use_id"):
                call = block["tool_use_id"]
                tool = names.get(call) or history.tool_of(call) or ""
                found.append({"call": call, "kind": "result", "tool": tool, "ts": _ts(record), "session": session,
                              "text": _result_text(block.get("content"))})
    for step in found:
        step["persona"] = persona
    return found, persona


def _pieces(path, done, chunk=CHUNK):
    """(whole lines, where they end) of a transcript from done on, a chunk at a time, so a large file never sits in memory
    at once."""
    size = path.stat().st_size
    if size < done:
        done = 0
    with open(path, "rb") as handle:
        handle.seek(done)
        while done < size:
            piece = handle.read(min(chunk, size - done))
            # One line longer than a chunk is read on until it ends.
            while b"\n" not in piece and done + len(piece) < size:
                piece += handle.read(min(chunk, size - done - len(piece)))
            end = piece.rfind(b"\n")
            if end < 0:
                break
            done += end + 1
            handle.seek(done)
            yield piece[:end + 1].decode("utf-8", errors="replace").split("\n"), done


def read_file(path, root, chunk=CHUNK):
    """Reads what one transcript gained since the last read into the history. The steps it added."""
    path = Path(path)
    key = str(path.relative_to(root.parent))
    done, persona = history.transcript_read(key)
    added = 0
    for lines, done in _pieces(path, done, chunk):
        found, persona = steps_of(lines, path.stem, persona)
        added += history.add_steps(found, key, done, persona)
    return added


def read_again(archive_root=None, files=AGAIN_FILES):
    """Until #973 a line was also cut at the marks in CUT_AT, so a step with one in it was lost and the read went on past
    it. This looks at those lines once more, a few archived transcripts a pass, and keeps where it got to in AGAIN_KEY. A
    step already stored is not stored twice, and a result kept without its tool gets it from the call. The steps it added."""
    reached = db.get_setting(AGAIN_KEY) or ""
    if reached == AGAIN_DONE:
        return 0
    root = Path(archive_root or ARCHIVE)
    left = [key for key in sorted(str(path.relative_to(root)) for path in root.rglob("*.jsonl")) if key > reached]
    added = 0
    for key in left[:files]:
        path, names = root / key, {}
        done, persona = history.transcript_read(key)
        try:
            for lines, _ in _pieces(path, 0):
                found, persona = steps_of([line for line in lines if any(mark in line for mark in CUT_AT)], path.stem, persona, names)
                added += history.add_steps(found, key, done, persona)
            history.name_results(names)
        except sqlite3.OperationalError:
            raise
        except Exception as error:
            logger.warning("transcripts: could not read %s again: %s", path, error)
        db.set_setting(AGAIN_KEY, key)
        time.sleep(PAUSE_S)
    if len(left) <= files:
        db.set_setting(AGAIN_KEY, AGAIN_DONE)
    return added


def ingest(root=None, archive_root=None):
    """Archives and reads every transcript of the brain's home. Returns (files read, steps added)."""
    root = Path(root) if root else folder()
    if not root.is_dir():
        return 0, 0
    files = added = 0
    for path in sorted(path for path in root.rglob("*.jsonl") if path.is_file() and not path.is_symlink()):
        try:
            archive(path, root, archive_root)
            got = read_file(path, root)
        except OSError as error:
            logger.warning("transcripts: could not keep %s: %s", path, error)
            continue
        except sqlite3.OperationalError:
            raise
        except Exception:
            logger.exception("transcripts: could not read %s", path)
            continue
        files += 1
        added += got
        time.sleep(PAUSE_S)
    return files, added


async def run():
    if duty.is_standby():
        return
    await asyncio.sleep(FIRST_DELAY_S)
    while True:
        started = time.time()
        try:
            await asyncio.to_thread(guard)
            files, added = await asyncio.to_thread(ingest)
            added += await asyncio.to_thread(read_again)
            if added:
                logger.info("transcripts: %d new tool steps from %d files in %.1f s", added, files, time.time() - started)
        except Exception:
            logger.exception("transcripts: keeping the session transcripts failed")
        await asyncio.sleep(INTERVAL_S)
