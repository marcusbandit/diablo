"""What is due, for the apps, and the routes for scheduled work (schedules.py, docs/api.md): POST /v1/scheduled, where
the reminder service hands over what came due, and /v1/schedules, where his apps list, add and change it."""

import asyncio
import time
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ...modules import reminders
from . import schedules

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


@router.post("/v1/schedules")
async def add_schedule(body: NewIn):
    return {"schedule": await _told(schedules.create, **body.model_dump())}


@router.get("/v1/schedules/runs")
async def list_runs(schedule: Optional[Number] = None, before: Optional[float] = None, limit: int = 50):
    return {"runs": await _told(schedules.history, schedule, before, limit)}


@router.get("/v1/schedules/runs/{client_id}")
async def read_run(client_id: str):
    return {"run": await _told(schedules.one_run, client_id)}


@router.patch("/v1/schedules/{number}")
async def change_schedule(number: Number, body: ChangeIn):
    return {"schedule": await _told(schedules.edit, number, **body.model_dump())}


@router.delete("/v1/schedules/{number}")
async def delete_schedule(number: Number):
    return {"schedule": await _told(schedules.act, number, "delete")}


@router.post("/v1/schedules/{number}/{verb}")
async def act_on_schedule(number: Number, verb: Literal["pause", "resume", "run"]):
    return {"schedule": await _told(schedules.act, number, verb)}
