"""The routes of the web addresses (hooks.py): the one anybody with an address calls, outside /v1 and without a token of the
hub, and those the page makes and tends them with. Only a device that counts as his may make one, see it whole, or change it."""

import asyncio
import logging
from collections import Counter
from urllib.parse import unquote

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from starlette.requests import ClientDisconnect

from ... import components, devices
from ...web import require_token
from ..reminders import schedules
from . import gateway, hooks
from .words import CARD

router = APIRouter()
opened = APIRouter()
opened.include_router(gateway.opened)
READ_S = 10
ANSWERS = {hooks.UNSIGNED: (401, "the signature does not match"), hooks.BUSY: (429, "too many calls"), hooks.GONE: (404, "Not Found"),
           hooks.FAILED: (503, "try again")}
reading = Counter()


class Unsaid(logging.Filter):
    """Keeps the secret of an address out of the log of requests."""

    def filter(self, record):
        if isinstance(record.args, tuple):
            record.args = tuple(f"{hooks.PATH}..." if isinstance(each, str) and hooks.PATH in unquote(each) else each for each in record.args)
        return True


logging.getLogger("uvicorn.access").addFilter(Unsaid())


class HookIn(BaseModel):
    name: str


class KeyIn(BaseModel):
    key: str = ""


async def body_of(request):
    """The body, or None once it is over the limit."""
    found = bytearray()
    async for chunk in request.stream():
        found += chunk
        if len(found) > hooks.BODY_BYTES:
            return None
    return bytes(found)


@opened.post(hooks.PATH + "{secret}")
async def called(secret: str, request: Request):
    if not components.main_hub():
        raise HTTPException(status_code=503, detail="the main hub is away")
    who = f"from {request.client.host if request.client else ''}"
    hook = await asyncio.to_thread(hooks.of, secret) if components.on("orders") else None
    if hook is None:
        full = not hooks.room(who, hooks.STRANGERS)
        raise HTTPException(status_code=429 if full else 404, detail="too many calls" if full else "Not Found")
    busy = hooks.full(hook["id"], hooks.A_MINUTE)
    if busy or hooks.full(f"bad {who}", hooks.STRANGERS) or reading[who] >= hooks.READS_AT_ONCE:
        if busy:
            await asyncio.to_thread(hooks.note, hook, hooks.BUSY)
        raise HTTPException(status_code=429, detail="too many calls")
    reading[who] += 1
    try:
        raw = await asyncio.wait_for(body_of(request), READ_S)
    except asyncio.TimeoutError:
        raise HTTPException(status_code=408, detail="too slow") from None
    except ClientDisconnect:
        raise HTTPException(status_code=400, detail="cut off") from None
    finally:
        reading[who] -= 1
        if not reading[who]:
            del reading[who]
    if raw is None:
        hooks.room(f"bad {who}", hooks.STRANGERS)
        await asyncio.to_thread(hooks.note, hook, hooks.LARGE)
        raise HTTPException(status_code=413, detail="too large")
    state = await hooks.take(hook, raw, request.headers)
    if state == hooks.UNSIGNED:
        hooks.room(f"bad {who}", hooks.STRANGERS)
    if state in ANSWERS:
        raise HTTPException(status_code=ANSWERS[state][0], detail=ANSWERS[state][1])
    return {"ok": True}


def his(caller: dict = Depends(require_token)):
    if not devices.his(caller):
        raise HTTPException(status_code=403, detail=CARD["device"])


async def told(call, *args):
    try:
        return await asyncio.to_thread(call, *args)
    except schedules.Problem as problem:
        raise HTTPException(status_code=problem.status, detail=problem.detail)


@router.get("/v1/hooks")
async def list_hooks():
    return await told(hooks.listing)


@router.post("/v1/hooks", dependencies=[Depends(his)])
async def add_hook(body: HookIn):
    return {"hook": await told(hooks.create, body.name)}


@router.get("/v1/hooks/{number}/address", dependencies=[Depends(his)])
async def hook_address(number: int):
    return {"address": await told(hooks.address, number)}


@router.put("/v1/hooks/{number}/key", dependencies=[Depends(his)])
async def sign_hook(number: int, body: KeyIn):
    return {"hook": await told(hooks.sign, number, body.key)}


@router.post("/v1/hooks/{number}/test", dependencies=[Depends(his)])
async def test_hook(number: int):
    try:
        return {"state": await hooks.test(number)}
    except schedules.Problem as problem:
        raise HTTPException(status_code=problem.status, detail=problem.detail)


@router.delete("/v1/hooks/{number}", dependencies=[Depends(his)])
async def delete_hook(number: int):
    return {"hook": await told(hooks.delete, number)}
