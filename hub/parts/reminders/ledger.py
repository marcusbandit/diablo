"""What became of every reminder that came due: one entry per client id, kept on disk (hub/parts/reminders/duereminders.py
writes it), and an entry in words for the list he asks for."""

import datetime as dt
import json
import logging
import os
import re
import threading
from pathlib import Path

from ... import owner

logger = logging.getLogger(__name__)

STATE = Path(os.environ.get("DIABLO_DUE_REMINDERS_STATE") or Path.home() / ".local" / "state" / "diablo" / "due-reminders.json")
ZONE = owner.zone()
PASSED = "passed"
CLIENT_RE = re.compile(r"^remind-task-(\d+)-(\d+)-(\d+)(?:-now)?$")
KEEP_S = 14 * 24 * 3600
KEEP_MOST = 300

_lock = threading.RLock()


def parse_client(client_id):
    """(reminder id, due epoch) from the reminder service's client id, or None for anything else."""
    found = CLIENT_RE.match(str(client_id or ""))
    if not found:
        return None
    return int(found.group(1)), int(found.group(2))


def load(path=None):
    try:
        found = json.loads(Path(path or STATE).read_text())
    except (OSError, ValueError):
        return {"entries": {}}
    if not isinstance(found, dict) or not isinstance(found.get("entries"), dict):
        return {"entries": {}}
    return found


def save(state, path=None):
    path = Path(path or STATE)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state))
        tmp.replace(path)
    except OSError:
        logger.exception("could not keep the due reminders")


def update(change, path=None):
    with _lock:
        state = load(path)
        out = change(state)
        save(state, path)
        return out


def prune(state, now):
    entries = state["entries"]
    keep = sorted(entries.items(), key=lambda kv: float(kv[1].get("at") or 0))
    keep = [(k, v) for k, v in keep if now - float(v.get("at") or 0) <= KEEP_S or v.get("state") == "waiting"]
    state["entries"] = dict(keep[-KEEP_MOST:])


def entry(client_id, path=None):
    return load(path)["entries"].get(str(client_id))


def local_time(at):
    return dt.datetime.fromtimestamp(float(at), ZONE).strftime("%H:%M")


def outcome(found):
    """One entry in words for list_reminders: what was said, shown, pushed and answered."""
    parts = []
    if found.get("spoken_at"):
        parts.append(f"spoken at the desk {local_time(found['spoken_at'])}")
    elif found.get("state") == "waiting":
        parts.append("waiting to be said" + (f": {found['why']}" if found.get("why") else ""))
    else:
        parts.append("not spoken" + (f": {found['why']}" if found.get("why") else ""))
    if found.get("shown_at"):
        parts.append(f"shown on the desktop {local_time(found['shown_at'])}")
    pushed = found.get("pushed") or {}
    if pushed:
        words = {"shown": "pushed to the phone", "queued": "phone out of reach, still pinging it", "failed": "phone ping failed",
                 "sending": "phone ping sending", "unsure": "phone ping cut off by a restart"}
        parts.append(words.get(pushed.get("state"), "phone ping " + str(pushed.get("state")))
                     + (f" ({pushed['detail']})" if pushed.get("detail") and pushed.get("state") != "shown" else ""))
    else:
        parts.append("not pushed to the phone")
    if found.get("answer"):
        answered = found["answer"]
        if answered == "snoozed":
            answered = f"snoozed {found.get('snoozed_min')} min" + (f" to #{found['snoozed_to']}" if found.get("snoozed_to") else "")
        elif answered == "up":
            answered = "cleared, he was already up"
        elif found.get("because"):
            answered = found["because"] if answered == "moved" else f"dropped, {found['because']}"
        elif answered == PASSED:
            follow = found.get("follow") or {}
            answered = "closed, its moment had passed" + (f", asked after it {local_time(follow['asked_at'])}" if follow.get("asked_at") else "")
        parts.append(answered)
    return ", ".join(parts)


def outcomes(path=None):
    """The newest entry's outcome per reminder id."""
    out = {}
    for found in sorted(load(path)["entries"].values(), key=lambda f: float(f.get("at") or 0)):
        if found.get("reminder") is not None:
            out[int(found["reminder"])] = outcome(found)
    return out


def annotate(message, path=None):
    """The remind CLI's list with each reminder's last outcome added after its status."""
    found = outcomes(path)
    if not found:
        return message
    lines = []
    for line in str(message or "").splitlines():
        head = re.match(r"^#(\d+) ", line)
        if head and int(head.group(1)) in found and ": " in line:
            status, text = line.split(": ", 1)
            line = f"{status} ({found[int(head.group(1))]}): {text}"
        lines.append(line)
    return "\n".join(lines)
