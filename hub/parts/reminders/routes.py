"""What is due, for the apps."""

import time

from fastapi import APIRouter, HTTPException

from ... import modules

router = APIRouter()


@router.get("/v1/reminders")
def list_reminders():
    rows = modules.reminders.upcoming()
    if rows is None:
        raise HTTPException(status_code=503, detail="the reminder service did not answer")
    keep = ("id", "text", "kind", "repeats", "next_local", "next_due_utc")
    return {"reminders": [{k: row.get(k) for k in keep} for row in rows], "now": time.time()}
