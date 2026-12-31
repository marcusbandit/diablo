"""What the hub's routes share: who may call one, and how a small body is read."""

import json
from typing import Optional

from fastapi import Depends, Header, HTTPException, Request

from . import components, devices, duty, lockguard, streamer

PHONE_REPORT_BYTES = 20 * 1024


def require_token(x_diablo_token: Optional[str] = Header(default=None)) -> dict:
    caller = devices.authorized(x_diablo_token)
    if caller is None:
        raise HTTPException(status_code=403, detail="forbidden")
    return caller


def require_steering(caller: dict = Depends(require_token)) -> dict:
    """Whoever may say what answers him (devices.steers)."""
    if not devices.steers(caller):
        raise HTTPException(status_code=403, detail="You can only do that on an approved device.")
    return caller


def require_api_token(
    x_diablo_token: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
) -> dict:
    supplied = x_diablo_token
    if not supplied and authorization:
        scheme, _, value = authorization.partition(" ")
        if scheme.lower() == "bearer" and value.strip():
            supplied = value.strip()
    caller = devices.authorized(supplied)
    if caller is None:
        raise HTTPException(status_code=403, detail="forbidden")
    return caller


def gate(part):
    """What stands before every route of a part: while the part is off each answers the same 404, which says why and names
    the part in X-Diablo-Off. The paths of its `setup` still answer until it is set up, and those of `kept` always. A standby answers from its copy of
    the main hub, whatever it has itself."""
    def refuse(request: Request):
        path = request.scope["route"].path
        if components.on(part.id) or duty.is_standby() or path in part.kept or path in part.setup and components.enabled(part):
            return
        raise HTTPException(status_code=404, detail=components.off_reason(part.id), headers={"X-Diablo-Off": part.id})

    return Depends(refuse)


async def small_json(request: Request, limit: int, what: str):
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise HTTPException(status_code=413, detail=f"{what} is over {limit} bytes")
    raw = await request.body()
    if len(raw) > limit:
        raise HTTPException(status_code=413, detail=f"{what} is over {limit} bytes")
    try:
        return json.loads(raw or b"null")
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{what} must be JSON")


async def json_body(request: Request, what: str):
    try:
        return await request.json()
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{what} must be JSON")


def for_desk(caller, value):
    """A response scrubbed of his private details while streamer mode is on and the reader sits at the desk."""
    return streamer.scrub_deep(value) if streamer.on() and desk_caller(caller) else value


def messages_for_desk(caller, messages):
    """Stored messages without the blocks a desk on stream must not show. The words are the reader's to scrub (for_desk)."""
    if not (streamer.on() and desk_caller(caller)):
        return messages
    out = []
    for message in messages:
        meta = message.get("meta")
        if isinstance(meta, dict) and isinstance(meta.get("objects"), list):
            message = {**message, "meta": {**meta, "objects": [each for each in meta["objects"] if streamer.keep_visual(each)]}}
        out.append(message)
    return out


def desk_caller(caller):
    """Whether a reader of the history sits at the desk: the machines, or a device named after the desk box."""
    if (caller or {}).get("master"):
        return True
    try:
        return bool(lockguard.kind_of(devices.origin_for(caller, "desktop")))
    except Exception:
        return True
