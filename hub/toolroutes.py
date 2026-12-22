"""The hub's own tools for the sessions of his brain, over HTTP: one MCP server in the hub (hub/session.py)."""

import asyncio
import contextvars
import io
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse, StreamingResponse

from . import closing, gate, mcp_server, outside, rules, sandbox, session, toolcall

logger = logging.getLogger(__name__)

PATH = "/v1/session/tools"
HOOKS = "/v1/session/hook"
BODY_BYTES = 4 * 1024 * 1024
BEAT_S = 10
AT_ONCE = 32

router = APIRouter()
_calls = ThreadPoolExecutor(AT_ONCE, "tools")
_checks = ThreadPoolExecutor(8, "checks")


def reply_to(message):
    try:
        return {"jsonrpc": "2.0", "id": message["id"], "result": mcp_server.handle(message)}
    except LookupError:
        return {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32601, "message": f"no method {message.get('method')}"}}


def checked(which, raw, who):
    """What a hook of the session hears: the exit code on the first line, and what goes to the model or to the CLI after it."""
    said, changed = io.StringIO(), io.StringIO()
    if which == "outside":
        code = outside.hook(who.guard, io.StringIO(raw), said, lambda call: gate.said_of(call["tool"], call["arguments"], caller(who), call.get("cwd") or ""))
    else:
        code = rules.hook(who.guard, io.StringIO(raw), changed, said)
        refused = sandbox.refused(command_of(raw)) if not code and sandbox.on() else None
        if refused:
            code = 2
            said.write(refused)
    return f"{code}\n{said.getvalue() if code else changed.getvalue()}"


def command_of(raw):
    event = json.loads(raw)
    return str((event.get("tool_input") or {}).get("command") or "") if event.get("tool_name") == "Bash" else ""


def caller(who):
    told = outside.turn(who.guard)
    return toolcall.Call(brain="session", conv=who.conv, guard=who.guard, persona=who.persona or told.get("persona") or None, turn=who.turn or told.get("turn") or None)


@router.post(HOOKS + "/{which}")
async def hook(which: Literal["rules", "outside"], request: Request):
    """The checks before a call that need the database, for a session whose hooks cannot open it (hub/rules.sh, hub/outside.sh)."""
    who = session.whose(request.headers.get(session.HEADER))
    if who is None:
        raise HTTPException(status_code=403, detail="forbidden")
    raw = await request.body()
    if len(raw) > BODY_BYTES:
        raise HTTPException(status_code=413, detail="too large")
    with session.of(who):
        inside = contextvars.copy_context()
    return PlainTextResponse(await asyncio.get_running_loop().run_in_executor(_checks, inside.run, checked, which, raw.decode(errors="replace"), who))


async def streamed(running):
    """The reply once it is there, with a sign of life until then, so a call that takes minutes is not given up on."""
    while True:
        done, _ = await asyncio.wait({running}, timeout=BEAT_S)
        if done:
            yield f"event: message\ndata: {json.dumps(running.result())}\n\n"
            return
        yield ": working\n\n"


@router.post(PATH)
async def tools(request: Request):
    who = session.whose(request.headers.get(session.HEADER))
    if who is None:
        raise HTTPException(status_code=403, detail="forbidden")
    raw = await request.body()
    if len(raw) > BODY_BYTES:
        raise HTTPException(status_code=413, detail="too large")
    try:
        message = json.loads(raw)
    except ValueError:
        message = None
    if not isinstance(message, dict):
        raise HTTPException(status_code=400, detail="one JSON message at a time")
    if "id" not in message:
        return Response(status_code=202)
    with session.of(who):
        inside = contextvars.copy_context()
    running = asyncio.get_running_loop().run_in_executor(_calls, inside.run, reply_to, message)
    if message.get("method") != "tools/call":
        return await running
    return StreamingResponse(closing.cut(streamed(running)), media_type="text/event-stream", headers={"Cache-Control": "no-store"})
