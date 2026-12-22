"""What the phone sends of his health, and the meals that go back to it."""

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request

from ... import modules, parts
from ...web import PHONE_REPORT_BYTES, require_token, small_json

router = APIRouter()


def _mealsync():
    found = parts.other("meals", "mealsync")
    if found is None:
        raise HTTPException(status_code=404, detail="this hub keeps no meals")
    return found


@router.get("/v1/activity")
def activity_state():
    report = modules.health.current()
    kcal, count = modules.health.eaten(report)
    return {"report": modules.health.latest(), "eaten_kcal": kcal, "meals": count}


@router.post("/v1/activity")
async def activity_report(request: Request, caller: dict = Depends(require_token)):
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(status_code=400, detail="the report must be JSON")
    device = (caller.get("device") or {}).get("name")
    try:
        report = modules.health.record(body, device=device)
    except modules.health.ReportError as error:
        raise HTTPException(status_code=400, detail=str(error))
    kcal, count = modules.health.eaten(report)
    return {"ok": True, "day": report["day"], "eaten_kcal": kcal, "meals": count}


@router.post("/v1/health/records")
async def health_records(request: Request):
    body = await small_json(request, modules.healthdata.MAX_BYTES, "the body")
    try:
        result = await asyncio.to_thread(modules.healthdata.ingest, body)
    except modules.healthdata.RecordsError as error:
        raise HTTPException(status_code=400, detail=str(error))
    return result


@router.get("/v1/health/meals")
def health_meals_state():
    """How the meal log and Health Connect stand: written, waiting, read in and maybe logged twice."""
    return _mealsync().status()


@router.post("/v1/health/meals")
async def health_meals(request: Request):
    """The phone asks what changed in the meal log since its last write to Health Connect."""
    body = await small_json(request, PHONE_REPORT_BYTES, "the body")
    mealsync = _mealsync()
    try:
        return await asyncio.to_thread(mealsync.changes, body)
    except mealsync.SyncError as error:
        raise HTTPException(status_code=400, detail=str(error))
