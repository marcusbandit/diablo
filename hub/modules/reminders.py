"""Reminders: the remind CLI from reminders/ in this repo, which keeps them on disk and sends them from its own unit."""

import json
import os
import subprocess

REMIND = os.environ.get("DIABLO_REMIND_BIN", os.path.expanduser("~/.local/bin/remind"))
from .. import owner
from .common import ActFailed, Cache, unavailable

ID = "reminders"
TITLE = "Reminders"
NAMES = ("add_reminder", "list_reminders", "update_reminder", "cancel_reminder")
WRITES = ("add_reminder", "update_reminder", "cancel_reminder")
_cache = Cache(10, keep_none=True)
CACHES = (_cache,)
HELD = "When you are home"

TOOLS = owner.fill_all([
    {
        "name": "add_reminder",
        "description": (
            "Set a reminder for {owner}. It is stored on disk and survives restarts. At the due time you say it aloud at "
            "his desk when he is there, it shows as a card on his desktop and in the app, and his phone pings. One "
            "missed while the Pi was down arrives late. Use this for every remind me order, never a session cron job, "
            "which dies with the hub. Weekly repeats on the weekday of due. Confirm the time the tool returns."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "what to remind him of, written as you want him to read it. Name an event's clock time"},
                "due": {
                    "type": "string",
                    "description": "when, as his local time in ISO 8601 like 2026-11-08T13:00 (an offset is honoured if given), or relative like +20m or +2h",
                },
                "recurrence": {"type": "string", "enum": ["none", "daily", "weekly", "weekdays"], "description": "defaults to none"},
                "task": {
                    "type": "boolean",
                    "description": (
                        "true when {owner} wants you to DO something at that time rather than be reminded: the text is "
                        "then your own instruction, run as a turn of yours at the due time, and {owner} gets one line "
                        "with the result. Write it so you can act on it cold, with every name, address and detail."
                    ),
                },
                "home_only": {
                    "type": "boolean",
                    "description": (
                        "true when he says it is only for home: held in silence while his phone is out, sent once "
                        "he is home that day, dropped at 21:00. Not for a task."
                    ),
                },
            },
            "required": ["text", "due"],
        },
    },
    {
        "name": "list_reminders",
        "description": (
            "The reminders that are set, with their ids and next times. include_past also shows fired and "
            "cancelled ones with how and where their last delivery reached him and what he answered. When you tell "
            "him when one comes next, say tonight, tomorrow, on Thursday or next Monday, a short date only past a "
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
            "it come only when he is home, false makes it come wherever he is. Its text, time and repeats stay."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "integer"}, "home_only": {"type": "boolean"}},
            "required": ["id", "home_only"],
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
        return ["add", "--repeat", repeat, *task, *at_home, "--source", "diablo", "--",
                str(arguments.get("due") or ""), str(arguments.get("text") or "")]
    if name == "list_reminders":
        return ["list", "--all"] if arguments.get("include_past") else ["list"]
    if name == "cancel_reminder":
        return ["cancel", _id(arguments)]
    if name == "update_reminder":
        if not isinstance(arguments.get("home_only"), bool):
            raise ValueError("home_only must be true or false")
        return ["home", _id(arguments), "on" if arguments["home_only"] else "off"]
    raise LookupError(name)


def _id(arguments):
    raw = str(arguments.get("id") or "").strip().lstrip("#")
    if not raw.isdigit():
        raise ValueError(f"the reminder id must be a number from list_reminders, not {arguments.get('id')!r}")
    return raw


def run(argv):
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
        return {"ok": False, "error": f"remind failed: {(done.stderr or done.stdout).strip()[:300]}"}


def call(name, arguments):
    if name == "add_reminder" and (arguments or {}).get("task") and \
            os.environ.get("DIABLO_CONVERSATION", "").startswith("mail-task-"):
        return f"not set: a turn started by a mail cannot schedule tasks of its own; ask {owner.called()}"
    try:
        argv = _argv(name, arguments or {})
    except ValueError as error:
        return f"not set: {error}"
    reply = run(argv)
    if name in WRITES:
        _cache.clear()
        from .. import upcoming

        upcoming.forget()
    if not reply.get("ok"):
        return f"not set: {reply.get('error')}"
    message = reply.get("message") or "done"
    if name in ("add_reminder", "update_reminder") and (arguments or {}).get("home_only"):
        from .. import athome

        if athome.home() is None:
            message += f"\nBut the hub does not know where home is, so it will mostly stay silent: {athome.KEY} is not set in its local.env."
    if name == "list_reminders" and (arguments or {}).get("include_past"):
        from .. import duereminders

        message = duereminders.annotate(message)
    return message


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
    if row.get("home_only") and not row.get("next"):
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
