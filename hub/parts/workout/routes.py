"""The training log by day, for the apps."""

from fastapi import APIRouter, HTTPException

from ... import modules

router = APIRouter()


@router.get("/v1/workout/days")
def workout_days(since: str, until: str):
    """The training log by day, with every exercise's sets, for the app's charts."""
    try:
        return modules.workout.days(since, until)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
