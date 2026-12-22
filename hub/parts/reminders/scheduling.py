"""The brain's tools for scheduled work (schedules.py). They go through the hub over HTTP, since the MCP server is a
process of its own and the hub holds the history, the card and the event that redraws his apps."""

import json
import os

import httpx

from ... import devices, doors, lockguard, owner
from ...config import get_config

_OPTIONS = {
    "name": {"type": "string", "description": "a name of two or three words"},
    "model": {"type": "string", "description": "a Claude Code model, only when he names one; empty follows the hub again"},
    "effort": {"type": "string", "enum": ["medium", "high", "xhigh"], "description": "only when he asks for it"},
    "lands": {"type": "string", "enum": ["room", "history"], "description": "history keeps the answer out of the chat; room by default"},
    "notify": {"type": "boolean", "description": "true rings his phone when a run ends"},
}
_WHEN = {
    "due": {"type": "string", "description": "the first time, his local time: 2026-11-08T13:00, 08:00 or +2h. None for a cron or manual one"},
    "repeat": {"type": "string", "description": "none, hourly, daily, weekdays, weekly, manual, every 3h, every 2d, or cron 0 9 * * 1-5"},
}
TOOLS = owner.fill_all([
    {
        "name": "schedule_work",
        "description": (
            "Schedule a task you will do yourself, once or on a cadence, or a message {owner} wants sent to you later. He gets a "
            "card and nothing is set until he confirms it. A reminder for himself goes to add_reminder."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["task", "message"]},
                "text": {"type": "string", "description": "a task: your own instruction, clear enough to act on cold, with every name and detail. A message: his words as he gave them"},
                **_WHEN, **_OPTIONS,
            },
            "required": ["kind", "text"],
        },
    },
    {
        "name": "list_schedules",
        "description": (
            "What is scheduled, reminders too: ids, cadence, next time, whether it is paused, and how the last run went. history "
            "lists the latest runs instead, id only those of one schedule."
        ),
        "inputSchema": {"type": "object", "properties": {"history": {"type": "boolean"}, "id": {"type": "integer"}}},
    },
    {
        "name": "change_schedule",
        "description": (
            "Pause, resume, run now, delete or edit a schedule by its id from list_schedules. An edit takes only what changes; due "
            "08:00 moves a repeating one to that time. New text or a new cadence goes to him as a card first."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "integer"},
                "action": {"type": "string", "enum": ["pause", "resume", "run", "delete", "edit"]},
                "text": {"type": "string"}, **_WHEN, **_OPTIONS,
            },
            "required": ["id", "action"],
        },
    },
])
SHOWN = ("id", "kind", "title", "status", "repeats", "next", "lands", "model", "effort", "notify")
RUN_SHOWN = ("schedule", "title", "state", "error", "due", "reply")


def _ask(method, path, body=None, request=None):
    """(the hub's answer, "") or (None, why not)."""
    request = request or httpx.request
    try:
        response = request(method, f"{devices.public_url()}{path}", json=body, timeout=40,
                           headers={"X-Diablo-Token": str(get_config().get("hub_token") or "")})
    except httpx.HTTPError as error:
        return None, f"the hub did not confirm it ({type(error).__name__}); look at list_schedules before trying again"
    try:
        data = response.json()
    except ValueError:
        data = {}
    if response.status_code != 200:
        return None, str(data.get("detail") or f"the hub answered {response.status_code}")
    return data, ""


def _line(row, shown):
    return json.dumps({name: row[name] for name in shown if row.get(name) not in (None, "", False)}, ensure_ascii=False)


def _listed(arguments, request):
    if arguments.get("history"):
        number = arguments.get("id")
        data, why = _ask("GET", "/v1/schedules/runs?limit=20" + (f"&schedule={int(number)}" if number else ""), request=request)
        return why or "\n".join(_line(run, RUN_SHOWN) for run in data["runs"]) or "nothing has run yet"
    data, why = _ask("GET", "/v1/schedules", request=request)
    if why:
        return why
    lines = []
    for row in data["schedules"]:
        last = row.get("last") or {}
        lines.append(_line({**row, "last": last.get("state")}, SHOWN + ("last",)))
    if data["error"]:
        lines.append(f"the reminder service could not be read just now: {data['error']}")
    return "\n".join(lines) or "nothing is scheduled"


def _origin():
    """Where the turn came from, off the turn file of its session (hub/brains.py)."""
    path = os.environ.get("DIABLO_TURN_FILE")
    return lockguard.turn_origin(path) if path else str(lockguard.armed(os.environ.get("DIABLO_CONVERSATION") or "main").get("origin") or "")


def tool(name, arguments, ctx):
    return call(name, arguments, ctx.conv, _origin(), ctx.persona or "")


def call(name, arguments, conv, origin="", persona="", request=None):
    arguments = arguments or {}
    if name == "list_schedules":
        return _listed(arguments, request)
    if str(conv).startswith("mail-task-"):
        return f"not done: a turn started by a mail cannot change what is scheduled; ask {owner.called()}"
    asked = {key: arguments[key] for key in ("kind", "text", "due", "repeat", *_OPTIONS) if arguments.get(key) is not None}
    who = {"origin": origin, "persona": persona}
    if doors.room(conv) and (name == "schedule_work" or arguments.get("action") == "edit" and any(each in asked for each in ("text", "due", "repeat"))):
        return f"not done: {doors.ELSEWHERE}."
    if name == "schedule_work":
        data, why = _ask("POST", "/v1/schedules/propose", {**asked, **who}, request)
    else:
        try:
            number = int(str(arguments.get("id") or "").lstrip("#"))
        except ValueError:
            return "not done: id must be a number from list_schedules"
        action = arguments.get("action")
        if action == "edit":
            asked.pop("kind", None)
            data, why = _ask("POST", "/v1/schedules/propose", {**asked, **who, "id": number}, request)
        elif action == "delete":
            data, why = _ask("DELETE", f"/v1/schedules/{number}", request=request)
        elif action in ("pause", "resume", "run"):
            data, why = _ask("POST", f"/v1/schedules/{number}/{action}", request=request)
        else:
            return "not done: action must be pause, resume, run, delete or edit"
    if why:
        return f"not done: {why}"
    if data.get("said"):
        return data["said"]
    return f"done. {_line(data['schedule'], SHOWN)}"
