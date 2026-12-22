"""What a run of a standing order can do: one MCP server in the hub, with a key of its own for every run. The run has no other
tool. What his sentence covers is done, once. What it does not is held as a card, and the hub does exactly that when he says
yes; the run hears no more of it."""

import asyncio
import json
import logging
import secrets
from dataclasses import dataclass, field

from fastapi import APIRouter, HTTPException, Request, Response

from ... import brains, components, devices, owner, questions
from . import authority, cards, doing, quiet, store, taking
from .words import TOLD

logger = logging.getLogger(__name__)

SERVER = "diablo"
PATH = "/v1/orders/mcp"
PROTOCOL = "2025-06-18"
HELD_MOST = 3
CALLS_MOST = 60
RESULT_CHARS = 20000
BODY_BYTES = 256 * 1024

opened = APIRouter()
runs = {}


@dataclass
class Run:
    """A run that goes now."""

    id: str
    order: dict
    event: dict
    manual: bool = False
    steps: list = field(default_factory=list)
    acted: bool = False
    calls: int = 0
    lines: dict = field(default_factory=dict)
    one: asyncio.Lock = field(default_factory=asyncio.Lock)


def begin(run):
    """The key of a run, as the server its session starts with."""
    key = secrets.token_urlsafe(32)
    runs[key] = run
    return key, {SERVER: {"type": "http", "url": f"{devices.public_url()}{PATH}", "headers": {"X-Order-Run": key}}}


def end(key):
    runs.pop(key, None)


def going(run_id):
    return any(run.id == run_id for run in runs.values())


def outward_specs():
    found = []
    if components.tool_on("mail_send"):
        found.append({"name": authority.SEND, "description": owner.fill(TOLD["send_mail"]), "inputSchema": {
            "type": "object", "required": ["text"], "properties": {
                "to": {"type": "string", "description": "one address; left out, whoever the mail in reply_to is from"},
                "subject": {"type": "string"}, "text": {"type": "string", "description": "the whole mail"},
                "reply_to": {"type": "string", "description": "the id of the mail it answers"}}}})
    if components.on("t3"):
        found.append({"name": authority.START, "description": owner.fill(TOLD["start_work"]), "inputSchema": {
            "type": "object", "required": ["project"], "properties": {
                "project": {"type": "string", "description": "the project or repository"}, "title": {"type": "string", "description": "a few words"}}}})
    return found


def whole_specs(order):
    """What his yes fixed down to the last word. There is nothing to fill in."""
    return [{"name": each["do"], "description": TOLD[each["do"]].format(to=each["to"]), "inputSchema": {"type": "object", "properties": {}}}
            for each in order["may"] if each["do"] in authority.WHOLE and authority.whole(each["do"])]


def listed(run):
    return [doing.spec(name) for name in [*authority.reads(run.order), *authority.there(authority.ACTS)]] + outward_specs() + whole_specs(run.order)


def use(run, name, arguments):
    """The answer of one call, as the run reads it."""
    now = store.get(run.order["id"])
    if now is None or now["status"] != store.ACTIVE and not run.manual or not components.on("orders"):
        return TOLD["stopped"]
    if any(now[part] != run.order[part] for part in ("text", "may", "kind", "filters", "only_if", "look")):
        return TOLD["stopped"]
    run.calls += 1
    if run.calls > CALLS_MOST:
        return TOLD["enough"]
    try:
        if name in authority.reads(run.order):
            said = doing.hub_tool(name, arguments, run.order)
        elif name in authority.there(authority.ACTS):
            said = acted(run, name, doing.trimmed(name, arguments))
        elif name == authority.SEND:
            said = mailed(run, arguments)
        elif name == authority.START and components.on("t3"):
            said = started(run, arguments)
        elif authority.given(run.order, name):
            said = wholly(run, name)
        else:
            return TOLD["no_tool"]
    except doing.Undone as error:
        said = TOLD["undone"].format(why=error)
    run.steps.append(brains.step_label(name, arguments))
    return f"{TOLD['data']}\n{doing.fenced(clipped(said), secrets.token_hex(8))}" if name in authority.READS else clipped(said)


def clipped(text):
    return text if len(text) <= RESULT_CHARS else f"{text[:RESULT_CHARS]}\n[{len(text) - RESULT_CHARS} more characters left out]"


def acted(run, name, arguments):
    if not authority.named(run.order, name):
        return held(run, name, arguments)
    run.acted = True
    said = doing.act(name, arguments, run.order, run.event, run.id)
    return TOLD["unseen"] if authority.outward(run.order["may"]) else said


def mailed(run, arguments):
    draft = doing.mail(arguments)
    answers = bool(draft["answers"]) and draft["answers"] == run.event["key"]
    if not authority.may_send(run.order, run.event, draft["address"], answers) or cards.holds(draft):
        return held(run, authority.SEND, draft)
    if authority.SEND in store.made_by(run.id):
        return TOLD["one"]
    if spent(run, authority.SEND):
        return TOLD["today"]
    run.acted = True
    return doing.send(draft, run.order, run.event, run.id, f"{run.id}-mail")


def started(run, arguments):
    project, title = (" ".join(str(arguments.get(name) or "").split())[:doing.TITLE_CHARS] for name in ("project", "title"))
    if not project:
        raise doing.Undone(TOLD["no_project"])
    if not authority.may_start(run.order, run.event, project):
        return held(run, authority.START, {"project": project, "title": title or run.order["title"]})
    if authority.START in store.made_by(run.id):
        return TOLD["one"]
    if spent(run, authority.START):
        return TOLD["today"]
    run.acted = True
    return doing.start(project, title, run.order, run.event, run.id, f"{run.id}-work")


def spent(run, do):
    """Whether an order that may call did this today. Its card says once a day, and that holds for all that others see, while its runs are only ended by a call."""
    return not run.manual and authority.given(run.order, authority.CALL) is not None and store.did(run.order["id"], do, taking.midnight(), run.id)


def wholly(run, do):
    """One of authority.WHOLE. What did not come of it he hears from the hub itself, whatever the run makes of it."""
    before, run.acted = run.acted, True
    try:
        if not authority.may_whole(run.order, run.event, do):
            raise doing.Missed(do, run.order, TOLD["stranger"])
        said, run.lines[do] = doing.whole(do, run.order, run.event, run.id)
        return said
    except doing.Missed as missed:
        run.acted, run.lines[do] = before, missed.line
        return TOLD["missed"].format(why=missed)


def held(run, do, arguments):
    """Puts it by for him to decide. The card goes up once the run is over, outside his quiet hours."""
    data = {"do": do, "arguments": arguments, "event": run.event}
    before = store.held("run = ? AND what = 'step'", (run.id,))
    if any(each["data"]["do"] == do and each["data"]["arguments"] == arguments for each in before):
        return TOLD["asked"]
    if len(before) >= HELD_MOST:
        return TOLD["enough_asked"]
    try:
        questions.clean(cards.step(run.order, data), exact=True)
    except ValueError as error:
        return TOLD["unfit"].format(why=error)
    store.hold(run.order["id"], run.id, "step", data, quiet.after())
    run.acted = True
    return TOLD["asked"]


async def answered(message, run):
    """The reply to one message of the run's MCP client, or None for a notice."""
    method, params = message.get("method"), message.get("params") if isinstance(message.get("params"), dict) else {}
    if "id" not in message:
        return None
    if method == "initialize":
        found = {"protocolVersion": params.get("protocolVersion") or PROTOCOL, "capabilities": {"tools": {}},
                 "serverInfo": {"name": "diablo-orders", "version": "1"}}
    elif method == "tools/list":
        found = {"tools": await asyncio.to_thread(listed, run)}
    elif method == "tools/call":
        arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        try:
            async with run.one:
                text, failed = await asyncio.to_thread(use, run, str(params.get("name") or ""), arguments), False
        except Exception as error:
            logger.exception("standing order run %s: %s failed", run.id, params.get("name"))
            text, failed = TOLD["undone"].format(why=type(error).__name__), True
        found = {"content": [{"type": "text", "text": text or "(nothing)"}], "isError": failed}
    elif method == "ping":
        found = {}
    else:
        return {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32601, "message": "no such method"}}
    return {"jsonrpc": "2.0", "id": message["id"], "result": found}


@opened.post(PATH)
async def mcp(request: Request):
    """For the runs of this hub alone, each with its own key. Anyone else hears that there is nothing here."""
    run = runs.get(request.headers.get("x-order-run") or "")
    if run is None:
        raise HTTPException(status_code=404, detail="Not Found")
    raw = await request.body()
    if len(raw) > BODY_BYTES:
        raise HTTPException(status_code=413, detail="too large")
    try:
        message = json.loads(raw)
    except ValueError:
        message = None
    if not isinstance(message, dict):
        raise HTTPException(status_code=400, detail="one JSON message at a time")
    reply = await answered(message, run)
    return Response(status_code=202) if reply is None else reply
