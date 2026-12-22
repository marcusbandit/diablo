"""The routes of the turns running now (hub/liveturns.py) and of the lines that wait for one (hub/lineup.py), docs/api.md."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from . import lineup, liveturns


class LineIn(BaseModel):
    """A typed line, with the fields of POST /v1/chat that fit one."""
    text: str = ""
    client_id: str
    section: str = "diablo"
    source: str = "web"
    attachments: Optional[list[str]] = None
    edits: Optional[int] = None
    reply_to: Optional[int] = None
    persona: Optional[str] = None
    agent: Optional[str] = None
    where: Optional[list[str]] = None
    host: str = ""
    client: str = ""
    # Before every other line, and what runs now is stopped.
    now: bool = False


class LineChange(BaseModel):
    text: Optional[str] = None
    attachments: Optional[list[str]] = None
    # True while he changes it, so it does not start under his hands.
    held: Optional[bool] = None
    # The client id of the line it goes before, null for the last place. Left out, it stays where it is.
    before: Optional[str] = None
    # The change is his last: the line goes next, and what runs now is stopped.
    now: bool = False


def router(require_token, for_desk):
    """The routes, behind the hub's own token check. for_desk scrubs what a streamed desk would show."""
    routes = APIRouter(prefix="/v1")

    def tried(work, *args, **kwargs):
        try:
            return work(*args, **kwargs)
        except lineup.Problem as problem:
            raise HTTPException(status_code=problem.status, detail=problem.detail)

    @routes.get("/turns")
    async def turns(caller: dict = Depends(require_token)):
        return for_desk(caller, liveturns.snapshot())

    @routes.get("/queue")
    async def queue(section: str = "", caller: dict = Depends(require_token)):
        # A standby holds a copy of lines that only the main hub runs.
        return for_desk(caller, {"lines": [] if lineup.elsewhere() else lineup.listing(section or None)})

    @routes.post("/queue")
    async def send(body: LineIn, caller: dict = Depends(require_token)):
        line = tried(lineup.add, body.model_dump(exclude={"now"}, exclude_none=True), caller)
        if body.now and line is not None and line["state"] in lineup.OPEN:
            line = await sent_now(line["client_id"])
        return for_desk(caller, {"line": line})

    async def sent_now(client_id):
        try:
            return await lineup.send_now(client_id)
        except lineup.Problem as problem:
            raise HTTPException(status_code=problem.status, detail=problem.detail)

    @routes.put("/queue/{client_id}")
    async def change(client_id: str, body: LineChange, caller: dict = Depends(require_token)):
        place = {"before": body.before} if "before" in body.model_fields_set else {}
        line = tried(lineup.change, client_id, body.text, None if body.now else body.held, body.attachments, caller=caller, **place)
        return for_desk(caller, {"line": await sent_now(client_id) if body.now else line})

    @routes.delete("/queue/{client_id}")
    async def take_back(client_id: str, _: dict = Depends(require_token)):
        tried(lineup.remove, client_id)
        return {"ok": True}

    @routes.post("/queue/{client_id}/now")
    async def now(client_id: str, caller: dict = Depends(require_token)):
        return for_desk(caller, {"line": await sent_now(client_id)})

    @routes.post("/queue/{client_id}/join")
    async def join(client_id: str, caller: dict = Depends(require_token)):
        return for_desk(caller, {"line": tried(lineup.join, client_id)})

    return routes
