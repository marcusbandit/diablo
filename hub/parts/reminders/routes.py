"""What is due, for the apps, and the routes for scheduled work (schedules.py, docs/api.md): POST /v1/scheduled, where
the reminder service hands over what came due, and /v1/schedules, where his apps list, add and change it."""

import asyncio
import time
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import reminders
from . import cards, schedules
from ... import deliver as delivery, devices, questions
from ...web import require_token

router = APIRouter()

Number = Annotated[int, Field(ge=1, le=2 ** 63 - 1)]


class ScheduledIn(BaseModel):
    text: str
    client_id: str
    schedule: Optional[dict] = None


class OptionsIn(BaseModel):
    name: Optional[str] = None
    model: Optional[str] = None
    effort: Optional[str] = None
    lands: Optional[str] = None
    notify: Optional[bool] = None


class NewIn(OptionsIn):
    kind: Literal["message", "task"]
    text: str
    due: str = ""
    repeat: str = "none"


class ChangeIn(OptionsIn):
    text: Optional[str] = None
    due: Optional[str] = None
    repeat: Optional[str] = None


class ProposeIn(ChangeIn):
    id: Optional[int] = None
    kind: Optional[str] = None
    origin: str = ""
    persona: str = ""


async def _told(call, *args, **kwargs):
    try:
        return await asyncio.to_thread(call, *args, **kwargs)
    except schedules.Problem as problem:
        raise HTTPException(status_code=problem.status, detail=problem.detail)


@router.get("/v1/reminders")
def list_reminders():
    rows = reminders.upcoming()
    if rows is None:
        raise HTTPException(status_code=503, detail="the reminder service did not answer")
    keep = ("id", "text", "kind", "repeats", "next_local", "next_due_utc")
    return {"reminders": [{k: row.get(k) for k in keep} for row in rows], "now": time.time()}


@router.post("/v1/scheduled")
async def scheduled(body: ScheduledIn):
    text = body.text.strip()
    if not text or not body.client_id.strip():
        raise HTTPException(status_code=400, detail="text and client_id are needed")
    return {"ok": True, "queued": schedules.arrive(text, body.client_id, body.schedule)}


@router.get("/v1/schedules")
async def list_schedules():
    return await _told(schedules.listing)


def his(caller: dict = Depends(require_token)):
    """What a schedule says is an order of his (hub/outside.py), so only a device of his writes one without a card."""
    if not devices.his(caller):
        raise HTTPException(status_code=403, detail="only a device he approved changes a schedule")


@router.post("/v1/schedules", dependencies=[Depends(his)])
async def add_schedule(body: NewIn):
    return {"schedule": await _told(schedules.create, **body.model_dump())}


@router.get("/v1/schedules/when")
async def next_times(due: str = "", repeat: str = "none", count: int = 3, id: Optional[Number] = None):
    return await _told(schedules.coming, due, repeat, max(1, min(count, 10)), id)


@router.post("/v1/schedules/propose")
async def propose_schedule(body: ProposeIn, caller: dict = Depends(require_token)):
    """schedule_work and change_schedule from the MCP server."""
    if not caller.get("master"):
        raise HTTPException(status_code=403, detail="only the hub token may ask")
    done = await _told(cards.propose, body.model_dump(include=set(cards.FIELDS) | {"kind"}), body.id,
                       body.origin[:160], body.persona)
    if "question" in done:
        if delivery.from_telegram(body.origin):
            await delivery.card_to_telegram(done["question"])
        return {"question": questions.public(done["question"]), "said": cards.told(done["question"])}
    return done


@router.get("/v1/schedules/runs")
async def list_runs(schedule: Optional[Number] = None, before: Optional[float] = None, limit: int = 50):
    return {"runs": await _told(schedules.history, schedule, before, limit)}


@router.get("/v1/schedules/runs/{client_id}")
async def read_run(client_id: str):
    return {"run": await _told(schedules.one_run, client_id)}


@router.patch("/v1/schedules/{number}", dependencies=[Depends(his)])
async def change_schedule(number: Number, body: ChangeIn):
    return {"schedule": await _told(schedules.edit, number, **body.model_dump())}


@router.delete("/v1/schedules/{number}")
async def delete_schedule(number: Number):
    return {"schedule": await _told(schedules.act, number, "delete")}


@router.post("/v1/schedules/{number}/{verb}")
async def act_on_schedule(number: Number, verb: Literal["pause", "resume", "run"]):
    return {"schedule": await _told(schedules.act, number, verb)}
