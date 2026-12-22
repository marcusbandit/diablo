"""The training log by day, and which exercise his words mean, for the apps."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ... import modules
from . import plainwords

router = APIRouter()


@router.get("/v1/workout/days")
def workout_days(since: str, until: str):
    """The training log by day, with every exercise's sets, for the app's charts."""
    try:
        return modules.workout.days(since, until)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


class ResolveIn(BaseModel):
    kind: str = "exercise"
    text: str


@router.post("/v1/resolve")
async def resolve_words(body: ResolveIn):
    try:
        return await plainwords.resolve(body.kind.strip(), body.text)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
