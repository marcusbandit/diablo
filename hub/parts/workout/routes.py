"""The training log by day, for the apps."""

from fastapi import APIRouter, HTTPException

from ...modules import workout

router = APIRouter()


@router.get("/v1/workout/days")
def workout_days(since: str, until: str):
    """The training log by day, with every exercise's sets, for the app's charts."""
    try:
        return workout.days(since, until)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
