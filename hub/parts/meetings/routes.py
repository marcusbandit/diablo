"""The routes of the Meetings page (docs/api.md, Meetings). The key of the seat is in no answer, and neither is the link of a meeting, since it lets anybody in."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StrictBool

from ... import devices, settings
from ...web import for_desk, require_token
from ..browser import link as browser
from ..browser.link import Problem
from ..dialogue import holding
from . import asking, seats, setup, sitting, store
from .words import SERVICES, said

router = APIRouter()


class ChangeIn(BaseModel):
    on: Optional[StrictBool] = None
    most_hours: Optional[float] = Field(None, ge=0.5, le=sitting.HOURS_MOST)


def himself(caller):
    if not devices.his(caller):
        raise HTTPException(status_code=403, detail=said("device"))


def row(each):
    return {**{key: each[key] for key in ("id", "state", "title", "at", "dialogue", "artifact", "people", "problem", "result", "joined", "ended")}, "service": SERVICES[each["service"]]}


def everything(caller):
    step, problem, box = setup.state()
    return for_desk(caller, {
        "on": settings.is_on(settings.get("meetings.use")), "ready": seats.ready(), "set_up": bool(seats.key()), "browser": browser.paired(), "box": box or "This computer",
        "step": step, "steps": list(setup.STEPS), "problem": said(problem, box) if problem else "", "name": asking.shown(), "most_hours": sitting.most_hours(),
        "lacks": [{"id": each, "label": label} for each, label in holding.lacks()],
        "coming": [row(each) for each in store.in_state(store.COMING, store.JOINING, store.THERE)], "recent": [row(each) for each in store.recent()],
    })


@router.get("/v1/meetings")
def meetings(caller: dict = Depends(require_token)):
    return everything(caller)


@router.put("/v1/meetings")
def change(body: ChangeIn, caller: dict = Depends(require_token)):
    """Turns meetings on or off and sets the longest. Anybody who may call the hub may turn them off; the rest is his."""
    if body.model_dump(exclude_none=True) != {"on": False}:
        himself(caller)
    if body.on is not None:
        settings.set_setting("meetings.use", "on" if body.on else "off")
        if not body.on:
            sitting.turned_off()
    if body.most_hours is not None:
        settings.set_setting("meetings.most_hours", f"{body.most_hours:g}")
    sitting.changed()
    return everything(caller)


@router.post("/v1/meetings/setup")
def set_up(caller: dict = Depends(require_token)):
    """Starts setting the seat up beside his browser. How far it is comes with GET /v1/meetings."""
    himself(caller)
    if not browser.paired():
        raise HTTPException(status_code=409, detail="Set the browser up first.")
    try:
        setup.begin()
    except Problem as problem:
        raise HTTPException(status_code=409, detail=said(problem.code, seats.box())) from None
    return everything(caller)


@router.post("/v1/meetings/leave")
async def leave(caller: dict = Depends(require_token)):
    """Leaves the meeting that goes on, or stops waiting to be let in. Anybody who may call the hub may, since it only stops something."""
    if not await sitting.stop():
        raise HTTPException(status_code=409, detail="No meeting is going on.")
    return {"ok": True}


@router.delete("/v1/meetings/coming/{meeting}")
def call_off(meeting: str, caller: dict = Depends(require_token)):
    if not sitting.call_off(meeting):
        raise HTTPException(status_code=404, detail="That meeting is not coming any more.")
    return everything(caller)
