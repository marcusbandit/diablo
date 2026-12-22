"""The T3 links and threads, for the apps."""

import asyncio
import time

from fastapi import APIRouter

from ... import brains, duty, watchlist
from . import t3link, t3threads

router = APIRouter()


@router.get("/v1/t3")
def t3_status():
    return {"status": t3link.status(), "watches": watchlist.running()}


@router.get("/v1/t3/threads")
async def t3_threads():
    rows = [] if duty.is_standby() else await t3threads.current()
    return {"threads": rows, "now": time.time()}


@router.get("/v1/voice/threads")
async def voice_threads():
    """The unsettled T3 threads the ears may open by voice, for their own warm copy."""
    return {"threads": await asyncio.to_thread(t3threads.voice_threads, True)}


@router.post("/v1/t3/refresh")
async def t3_refresh():
    report = await asyncio.to_thread(t3link.refresh, True)
    await brains.restart_all()
    return {"report": report}
