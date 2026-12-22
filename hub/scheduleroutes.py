"""The routes for scheduled work (hub/schedules.py, docs/api.md): POST /v1/scheduled, where the reminder service
hands over what came due, and /v1/schedules, where his apps list, add and change it."""

import asyncio
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from . import bot, devices, questions, schedulecards, schedules
from . import deliver as delivery


def require_token(x_diablo_token: Optional[str] = Header(default=None)) -> dict:
    caller = devices.authorized(x_diablo_token)
    if caller is None:
        raise HTTPException(status_code=403, detail="forbidden")
    return caller


router = APIRouter(dependencies=[Depends(require_token)])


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


@router.get("/v1/schedules/when")
async def next_times(due: str = "", repeat: str = "none", count: int = 3):
    return await _told(schedules.coming, due, repeat, max(1, min(count, 10)))


@router.post("/v1/schedules/propose")
async def propose_schedule(body: ProposeIn, caller: dict = Depends(require_token)):
    """schedule_work and change_schedule from the MCP server."""
    if not caller.get("master"):
        raise HTTPException(status_code=403, detail="only the hub token may ask")
    done = await _told(schedulecards.propose, body.model_dump(include=set(schedulecards.FIELDS) | {"kind"}), body.id,
                       body.origin[:160], body.persona)
    if "question" in done:
        if delivery.from_telegram(body.origin):
            await bot.push_card_of(done["question"])
        return {"question": questions.public(done["question"]), "said": schedulecards.told(done["question"])}
    return done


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
