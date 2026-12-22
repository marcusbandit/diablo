"""The routes of the group room (docs/group.md). Only a device that counts as his writes in it or says who is there."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ... import devices
from ...web import for_desk, require_token
from . import lines, members, turns
from .words import PROBLEMS

router = APIRouter()
TEXT_MOST = 8000
SOURCES = ("web", "phone", "desktop")


class Said(BaseModel):
    text: str
    source: str = "web"
    client_id: str = ""


class Added(BaseModel):
    name: str
    brief: str = ""


def refuse(status, words):
    raise HTTPException(status_code=status, detail=words)


def his(caller: dict = Depends(require_token)):
    """The hub's own token may not: an assistant could write in his name with it."""
    if not devices.his(caller):
        refuse(403, PROBLEMS["device"])
    return caller


def one(member):
    return {"id": member.id, "name": member.name, "brief": member.brief, "own": member.own}


def shown(caller):
    return for_desk(caller, {"members": [one(each) for each in members.listed()], "away": [one(each) for each in members.away()], "most": members.MOST,
                             "least": members.LEAST, "lines": lines.last(), "writing": turns.writing()})


@router.get("/v1/group")
def read(caller: dict = Depends(require_token)):
    return shown(caller)


@router.post("/v1/group/lines")
async def say(body: Said, caller: dict = Depends(his)):
    text = body.text.strip()
    if not text:
        refuse(400, PROBLEMS["empty"])
    if len(text) > TEXT_MOST:
        refuse(400, PROBLEMS["long"])
    client = body.client_id.strip()[:80]
    if not lines.sent(client):
        source = body.source if body.source in SOURCES else "web"
        await turns.say(text, devices.origin_for(caller, source), source, client)
    return shown(caller)


@router.post("/v1/group/stop")
async def stop(caller: dict = Depends(his)):
    await turns.stop()
    return shown(caller)


@router.delete("/v1/group/lines")
async def clear(caller: dict = Depends(his)):
    await turns.clear()
    return shown(caller)


@router.post("/v1/group/members")
def add(body: Added, caller: dict = Depends(his)):
    return changed(caller, members.add, body.name, body.brief)


@router.delete("/v1/group/members/{member}")
def remove(member: str, caller: dict = Depends(his)):
    gone = changed(caller, members.remove, member)
    turns.withdraw(member)
    return gone


def changed(caller, change, *given):
    try:
        change(*given)
    except members.Refused as why:
        refuse(400, str(why))
    turns.tell()
    return shown(caller)
