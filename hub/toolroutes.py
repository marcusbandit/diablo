"""The hub's own tools for the sessions of his brain, over HTTP: one MCP server in the hub (hub/session.py)."""

import asyncio
import contextvars
import json
import logging
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import StreamingResponse

from . import closing, mcp_server, session

logger = logging.getLogger(__name__)

PATH = "/v1/session/tools"
BODY_BYTES = 4 * 1024 * 1024
BEAT_S = 10
AT_ONCE = 32

router = APIRouter()
_calls = ThreadPoolExecutor(AT_ONCE, "tools")


def reply_to(message):
    try:
        return {"jsonrpc": "2.0", "id": message["id"], "result": mcp_server.handle(message)}
    except LookupError:
        return {"jsonrpc": "2.0", "id": message["id"], "error": {"code": -32601, "message": f"no method {message.get('method')}"}}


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
