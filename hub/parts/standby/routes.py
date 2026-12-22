"""What a standby hub copies, and what it hands back when the main hub returns."""

import asyncio
import json
import logging
import os
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

from ... import closing, db, sections
from . import standby
from ...events import publish
from ...web import require_token

logger = logging.getLogger(__name__)
router = APIRouter()
opened = APIRouter()


class ReplayIn(BaseModel):
    host: str
    messages: list[dict] = []
    facts: list[dict] = []
    sections: list[dict] = []


@opened.get("/v1/standby/status")
def standby_status():
    return standby.status()


@router.get("/v1/standby/snapshot")
async def standby_snapshot(request: Request, caller: dict = Depends(require_token)):
    if not caller.get("master"):
        raise HTTPException(status_code=403, detail="only the machine token reads the snapshot")
    tag = await asyncio.to_thread(standby.etag)
    if request.headers.get("if-none-match") == tag:
        return Response(status_code=304, headers={"ETag": tag})
    restarting = JSONResponse({"detail": "restarting"}, status_code=503,
                              headers={"Retry-After": "60", standby.RESTARTING_HEADER: "1"})
    if closing.closing():
        return restarting
    try:
        target = await asyncio.to_thread(standby.snapshot, closing.closing)
    except sqlite3.OperationalError:
        if closing.closing():
            return restarting
        raise
    # Sent in chunks with its size alongside, so a restart can stop it part way and the standby
    # knows to throw the short copy away.
    return StreamingResponse(
        closing.cut(standby.snapshot_chunks(target)), media_type="application/vnd.sqlite3",
        headers={"ETag": tag, standby.SIZE_HEADER: str(os.path.getsize(target))},
        background=BackgroundTask(os.unlink, target),
    )


@router.get("/v1/standby/changes")
def standby_changes(after: int, mark: int, caller: dict = Depends(require_token)):
    """The rows changed after the standby's last one; 409 tells it to take a whole copy (hub/changes.py)."""
    if not caller.get("master"):
        raise HTTPException(status_code=403, detail="only the standby hub reads this")
    if closing.closing():
        return JSONResponse({"detail": "restarting"}, status_code=503,
                            headers={"Retry-After": "60", standby.RESTARTING_HEADER: "1"})
    found = db.changes_since(after, mark)
    if found is None:
        return JSONResponse({"detail": "take a whole copy"}, status_code=409)
    return Response(json.dumps(found), media_type="application/json")


@router.post("/v1/standby/replay")
def standby_replay(body: ReplayIn):
    try:
        messages, facts = standby.clean_replay(body.messages, body.facts)
        merged = sections.merge(body.sections) if body.sections else None
    except (ValueError, sections.SectionError) as error:
        raise HTTPException(status_code=400, detail=str(error))
    stored = db.replay(messages, facts)
    standby.leave_handover(stored, body.host.strip() or "the standby")
    if merged is not None:
        publish({"kind": "sections"})
    logger.warning("replayed %d messages and %d facts from %s", len(stored), len(facts), body.host)
    return {"messages": len(stored), "facts": len(facts)}
