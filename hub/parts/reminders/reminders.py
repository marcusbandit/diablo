"""Reminders: the remind CLI from reminders/ in this repo, which keeps them on disk and sends them from its own unit."""

import json
import logging
import os
import subprocess

REMIND = os.environ.get("DIABLO_REMIND_BIN", os.path.expanduser("~/.local/bin/remind"))
from ... import owner, session
from . import ledger
from ...modules.common import ActFailed, Cache, unavailable

logger = logging.getLogger(__name__)

ID = "reminders"
TITLE = "Reminders"
NAMES = ("add_reminder", "list_reminders", "update_reminder", "cancel_reminder")
_cache = Cache(10, keep_none=True)
CACHES = (_cache,)
HELD = "When you are home"
FAILED = "remind failed"
LATE = {"type": "integer", "description": "minutes past due it still counts, only when he says so"}
SWITCHES = {"home_only": "--home", "awake": "--awake", "done": "--done"}

TOOLS = owner.fill_all([
    {
        "name": "add_reminder",
        "description": (
            "Set a reminder for {owner}. It is said at his desk, shown and pinged to his phone. It waits while he "
            "sleeps, moves by itself when his day slips and goes unsaid once he did it. For every remind me order, never a cron job. When he only says he will do something soon himself, set nothing: "
            "the hub asks him once. Weekly repeats on the weekday of due. Confirm the time the tool returns."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "what he hears: one short natural sentence, no greeting. Name an event's clock time"},
                "why": {"type": "string", "description": "his goal, what its time hangs on, if the minute matters. Never ask him"},
                "due": {
                    "type": "string",
                    "description": "when, his local time as 2026-11-08T13:00 (an offset is honoured), or relative like +20m or +2h",
                },
                "recurrence": {"type": "string", "enum": ["none", "daily", "weekly", "weekdays"], "description": "default none"},
                "task": {
                    "type": "boolean",
                    "description": (
                        "true when {owner} wants you to DO something then rather than be reminded: the text is your own "
                        "instruction, run as a turn of yours at that time, and he gets one line with the result. "
                        "Write it so you can act on it cold, with every name and detail."
                    ),
                },
                "home_only": {
                    "type": "boolean",
                    "description": (
                        "true when he says only at home. Every reminder already waits until he is where he can do it. "
                        "Not for a task."
                    ),
                },
                "awake": {"type": "boolean", "description": "false when it may wake him"},
            },
            "required": ["text", "due"],
        },
    },
    {
        "name": "list_reminders",
        "description": (
            "The reminders set, with ids and next times. include_past adds fired and "
            "cancelled ones, how the last delivery reached him and what he answered. A moved one says why. Of when "
            "one comes next, say tonight, tomorrow, on Thursday or next Monday, a short date only past a "
            "week, and no clock time for a repeating one unless he asks."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"include_past": {"type": "boolean"}},
        },
    },
    {
        "name": "update_reminder",
        "description": (
            "Change a reminder that is set, by its id from list_reminders, without cancelling it: home_only true makes "
            "it come only when he is home, false makes it come wherever he is. awake false lets it wake him. did true when he "
            "has done it already: the one still to come today is left out, a single one is over. why says anew what it is for. Its text, time and repeats stay."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "integer"}, "home_only": {"type": "boolean"}, "awake": {"type": "boolean"},
                           "late_minutes": LATE, "did": {"type": "boolean"}, "why": {"type": "string"}},
            "required": ["id"],
        },
    },
    {
        "name": "cancel_reminder",
        "description": "Cancel a reminder by its id from list_reminders. A repeating one stops for good.",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "integer"}},
            "required": ["id"],
        },
    },
])


def _argv(name, arguments):
    if name == "add_reminder":
        repeat = str(arguments.get("recurrence") or "none")
        task = ["--task"] if arguments.get("task") else []
        at_home = ["--home-only"] if arguments.get("home_only") else []
        return ["add", "--repeat", repeat, *task, *at_home, *_limits(arguments, ("awake", "done")), *([] if task else _why(arguments)), "--source", "diablo", "--",
                str(arguments.get("due") or ""), str(arguments.get("text") or "")]
    if name == "list_reminders":
        return ["list", "--all"] if arguments.get("include_past") else ["list"]
    if name == "cancel_reminder":
        return ["cancel", _id(arguments)]
    if name == "update_reminder":
        if arguments.get("did") is True:
            return ["did", _id(arguments)]
        if arguments.get("why"):
            return ["why", _id(arguments), f"--goal={arguments['why']}"]
        changes = _limits(arguments, tuple(SWITCHES))
        if not changes:
            raise ValueError("say what changes: home_only, awake, late_minutes, did or why")
        return ["home", _id(arguments), changes[1]] if changes[0] == "--home" and len(changes) == 2 else ["only", _id(arguments), *changes]
    raise LookupError(name)


def _why(arguments):
    """What a new reminder is for, as the remind CLI takes it. purpose is a whole one the hub made itself."""
    if arguments.get("purpose"):
        return [f"--purpose={json.dumps(arguments['purpose'])}"]
    return [f"--why={arguments['why']}"] if arguments.get("why") else []


def _limits(arguments, names):
    """The conditions a call sets, as the remind CLI takes them. Raises ValueError."""
    out = []
    for name in names:
        value = arguments.get(name)
        if value is None:
            continue
        if not isinstance(value, bool):
            raise ValueError(f"{name} must be true or false")
        out += [SWITCHES[name], "on" if value else "off"]
    late = arguments.get("late_minutes")
    if late is not None:
        if late != "never" and (isinstance(late, bool) or not str(late).isdigit() or not int(late)):
            raise ValueError("late_minutes must be a number of minutes")
        out += ["--late", str(late)]
    return out


def _id(arguments):
    raw = str(arguments.get("id") or "").strip().lstrip("#")
    if not raw.isdigit():
        raise ValueError(f"the reminder id must be a number from list_reminders, not {arguments.get('id')!r}")
    return raw


def run(argv):
    """What the remind CLI answers. One from before reminders had a purpose sets them without it."""
    reply = _run(argv)
    plain = [each for each in argv if not each.startswith(("--why=", "--purpose="))]
    old = argv[0] == "add" and len(plain) < len(argv) and str(reply.get("error") or "").startswith(FAILED)
    return _run(plain) if old else reply


def _run(argv):
    try:
        done = subprocess.run([REMIND, "--json", *argv], capture_output=True, text=True, timeout=30)
    except FileNotFoundError:
        return {"ok": False, "error": f"the reminder service is not installed here ({REMIND} is missing)"}
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "the reminder store did not answer in time"}
    except ValueError:
        return {"ok": False, "error": "it holds a character that is no text"}
    try:
        return json.loads(done.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"ok": False, "error": f"{FAILED}: {(done.stderr or done.stdout).strip()[:300]}"}


def call(name, arguments):
    if name == "add_reminder" and (arguments or {}).get("task") and \
            session.told("DIABLO_CONVERSATION").startswith("mail-task-"):
        return f"not set: a turn started by a mail cannot schedule tasks of its own; ask {owner.called()}"
    if name == "update_reminder" and (arguments or {}).get("why") and set(arguments) - {"id", "why"}:
        said = call(name, {"id": arguments.get("id"), "why": arguments["why"]})
        return said if said.startswith("not set") else call(name, {key: value for key, value in arguments.items() if key != "why"})
    try:
        argv = _argv(name, arguments or {})
    except ValueError as error:
        return f"not set: {error}"
    reply = run(argv)
    if name != "list_reminders":
        changed()
    if not reply.get("ok"):
        return f"not set: {reply.get('error')}"
    message = reply.get("message") or "done"
    if name in ("add_reminder", "update_reminder") and (arguments or {}).get("home_only"):
        from ... import athome

        if not athome.configured():
            message += f"\nBut the hub does not know where home is, so it will mostly stay silent: {athome.KEY} is not set in its local.env."
    if name == "list_reminders" and (arguments or {}).get("include_past"):
        message = ledger.annotate(message)
    return message


def by_id():
    """Every reminder of the store by its id, those that are over included. {} when it cannot be read."""
    try:
        reply = run(["list", "--all"])
    except Exception:
        logger.exception("could not read the reminders")
        return {}
    rows = reply.get("result") or [] if reply.get("ok") else []
    return {row.get("id"): row for row in rows if isinstance(row, dict)}


def changed():
    """The store was written to: what was read of it before is old."""
    from ... import upcoming as ahead

    _cache.clear()
    ahead.forget()


def upcoming():
    return _cache.get(_upcoming)


def _upcoming():
    reply = run(["list"])
    if not reply.get("ok"):
        return None
    return [row for row in reply.get("result") or [] if isinstance(row, dict)]


def panel(section):
    rows = upcoming()
    if rows is None:
        return [unavailable("The reminder service did not answer, so I cannot list or cancel reminders.",
                            title="Reminders", source="the reminder service")]
    items = [{
        "title": row.get("text") or "", "detail": _detail(row),
        "trailing": "" if row.get("repeats") == "once" else row.get("repeats", ""),
        **({"actions": [{"label": "Cancel", "danger": True,
                         "act": {"module": ID, "action": "cancel", "args": {"id": row["id"]}}}]} if row.get("id") is not None else {}),
    } for row in rows[:8]]
    blocks = [{"kind": "list", "title": "Reminders", "icon": "alarm", "items": items,
               "empty": "Nothing is set.", "hint": "Ask me to remind you of something."}]
    blocks.append({"kind": "actions", "items": [{"label": "Remind me", "icon": "alarm", "say": "Remind me ", "send": False}]})
    return blocks


def act(action, args):
    if action == "cancel":
        said = call("cancel_reminder", {"id": args.get("id")})
        if said.startswith("not set"):
            raise ActFailed(said)
        return said
    raise ValueError(f"reminders has no action {action}")


def _when(row):
    """(day in plain words, clock time or ""), from the words the remind CLI gives each row. A repeating reminder
    has no clock time here. ("", "") for one past its time, and from an installed CLI that has no such words yet."""
    words = str(row.get("next_words") or "")
    clock = str(row.get("next") or "")[-5:] if row.get("repeats") == "once" else ""
    return (words[:1].upper() + words[1:], clock) if words else ("", "")


def _detail(row):
    at_home = row.get("home_only") or (row.get("purpose") or {}).get("place") in ("home", "desk")
    if at_home and not row.get("next") and (row.get("last_delivery") or {}).get("status") in ("pending", "sending"):
        return HELD
    day, clock = _when(row)
    return f"{day} at {clock}" if day and clock else day or row.get("next") or ""


def summary():
    rows = upcoming()
    if not rows:
        return None
    day, clock = _when(rows[0])
    if day and clock:
        return {"label": day, "value": clock, "icon": "alarm"}
    return {"label": "Next reminder", "value": _detail(rows[0]), "icon": "alarm"}
