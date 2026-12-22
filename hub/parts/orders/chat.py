"""The brain's tools for standing orders. They go through the hub over HTTP, since the MCP server is a process of its own."""

import json

from ... import doors, happened, owner
from ..reminders.scheduling import _ask, _origin
from . import authority
from .words import TOLD

SHOWN = ("id", "title", "when", "only_if", "text", "may_words", "cap", "status", "today", "newest")
RUN_SHOWN = ("title", "because", "state", "error", "due", "reply")
GIVEN = ("title", "text", "kind", "filters", "only_if", "look", "may", "cap", "lands", "notify")


def TOOLS():
    known = "; ".join(f"{each.kind} ({', '.join(field.name for field in each.fields) or 'no filters'})" for each in happened.triggers())
    may = (f"What {{owner}}'s sentence lets it do without asking, nothing more: {', '.join(authority.ACTS)}, send_mail with to as one address or "
           "\"sender\", start_work with to as the project or left out for the one it is about, call_make with given holding all call_make takes and reason, the words of his sentence for what the call is for, which why is too when both are in one language, "
           "meeting_join with given holding all meeting_join takes but at. For these two his sentence itself has to name the person or the meeting, and each time is exactly the same. All else it does is asked first. Reading and telling him need nothing.")
    fields = {
        "text": {"type": "string", "description": "what to do each time, in {owner}'s own words with every name and detail"},
        "kind": {"type": "string", "description": f"what it starts on, with its filters: {known}"},
        "filters": {"type": "object", "additionalProperties": {"type": "string"}, "description": "narrow it by name: words, an address or domain for who it is from; commas mean any of them"},
        "only_if": {"type": "string", "description": "a condition no filter can say, such as: it is about a parcel. It costs a model call each time, so filters first"},
        "look": {"type": "object", "description": ("only for connection.poll: {tool: the name of a connection tool he always allows that lists things, arguments, every: minutes from 5, "
                                                    "key: the field that tells one thing from another, when it is not id or url, changed: true to start on a changed one too}")},
        "may": {"type": "array", "items": {"type": "object", "properties": {"do": {"type": "string"}, "to": {"type": "string"}, "given": {"type": "object"}}, "required": ["do"]}, "description": may},
        "cap": {"type": "integer", "description": "most runs a day, 10 by default"},
        "title": {"type": "string", "description": "two or three words"},
        "lands": {"type": "string", "enum": ["room", "history"], "description": "history keeps the line out of the chat"},
        "notify": {"type": "boolean", "description": "true rings his phone after a run"},
    }
    return owner.fill_all([
        {"name": "order_add",
         "description": ("Set up a standing order: work you do by yourself each time something happens, for a line such as \"when a parcel mail comes in, "
                         "put it on my list\". He gets a card and nothing stands until he says yes. Work at a time goes to schedule_work."),
         "inputSchema": {"type": "object", "properties": fields, "required": ["text", "kind"]}},
        {"name": "order_change",
         "description": ("{owner}'s standing orders: list them, runs of one or of all, pause, resume, delete, try (runs it now on the newest thing it fits), or "
                         "edit with only what changes, which goes to him as a card."),
         "inputSchema": {"type": "object", "required": ["action"], "properties": {
             "action": {"type": "string", "enum": ["list", "runs", "pause", "resume", "delete", "try", "edit"]}, "id": {"type": "integer"},
             **{name: {key: value for key, value in spec.items() if key != "description"} for name, spec in fields.items()}}}},
    ])


def line(row, shown):
    return json.dumps({name: row[name] for name in shown if row.get(name) not in (None, "", False, [])}, ensure_ascii=False)


def tool(name, arguments, ctx):
    return call(name, arguments or {}, ctx.conv, _origin(), ctx.persona or "")


def call(name, arguments, conv, origin="", persona="", request=None):
    if str(conv).startswith(("mail-task-", "order-")):
        return TOLD["not_here"]
    action = "add" if name == "order_add" else arguments.get("action")
    try:
        number = int(str(arguments.get("id") or "0").lstrip("#"))
    except ValueError:
        return "not done: id must be a number from the list"
    if action == "list":
        data, why = _ask("GET", "/v1/orders", request=request)
        return why or "\n".join(line(row, SHOWN) for row in data["orders"]) or "there are no standing orders"
    if action == "runs":
        return runs(number, request)
    if action in ("add", "edit", "try") and doors.room(conv):
        return f"not done: {doors.ELSEWHERE}."
    if action in ("add", "edit"):
        if action == "edit" and not number:
            return "not done: name the id"
        given = {key: arguments[key] for key in GIVEN if arguments.get(key) is not None}
        data, why = _ask("POST", "/v1/orders/propose", {**given, "origin": origin, "persona": persona, **({"id": number} if action == "edit" else {})}, request)
        return f"not done: {why}" if why else TOLD["card_up"].format(id=data["question"]["id"])
    if action not in ("pause", "resume", "delete", "try") or not number:
        return "not done: name an action and the id"
    data, why = _ask("DELETE", f"/v1/orders/{number}", request=request) if action == "delete" else _ask("POST", f"/v1/orders/{number}/{action}", request=request)
    return f"not done: {why}" if why else TOLD["trying"] if action == "try" else f"done. {line(data['order'], SHOWN)}"


def runs(number, request):
    data, why = _ask("GET", "/v1/orders", request=request)
    if why:
        return why
    found = []
    for row in data["orders"]:
        if number in (0, row["id"]):
            got, why = _ask("GET", f"/v1/orders/{row['id']}/runs?limit=10", request=request)
            found += [] if why else got["runs"]
    return "\n".join(line(run, RUN_SHOWN) for run in sorted(found, key=lambda run: run["due"], reverse=True)[:20]) or "none has run yet"
