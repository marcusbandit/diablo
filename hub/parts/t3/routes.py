"""The T3 links and threads, for the apps."""

import asyncio
import time

from fastapi import APIRouter

from ... import brains, duty, t3link, t3threads, watchlist

router = APIRouter()


@router.get("/v1/t3")
def t3_status():
    return {"status": t3link.status(), "watches": watchlist.running()}


@router.get("/v1/t3/threads")
async def t3_threads():
    rows = [] if duty.is_standby() else await t3threads.current()
    return {"threads": rows, "now": time.time()}


@router.post("/v1/t3/refresh")
async def t3_refresh():
    report = await asyncio.to_thread(t3link.refresh, True)
    await brains.restart_all()
    return {"report": report}
