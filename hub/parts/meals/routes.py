"""The meal log and the creatine, for the apps."""

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ... import modules, parts
from ...events import publish

router = APIRouter()


class MealIn(BaseModel):
    text: str = ""
    minutes_ago: Optional[int] = None
    source: Optional[str] = None
    client_id: Optional[str] = None
    # Foods he confirmed in the app, each {name, grams, base}; base is the item it was corrected from.
    items: Optional[list[dict]] = None
    what: Optional[str] = None
    # The stored photo's id from POST /v1/files, when the foods came from a photo.
    photo: Optional[str] = None


class MealPhotoIn(BaseModel):
    file: str


@router.get("/v1/meals")
def meals_state():
    return dict(modules.meals.card_state(), asked_at=None, ate_at=None, ask_from=None) | (parts.ask("meal asks") or {})


@router.get("/v1/meals/days")
def meals_days(since: str, until: str, detail: str | None = None, average: str | None = None):
    """The meal log by day, with calories, nutrients, what he burned and how it stands against his targets."""
    try:
        return modules.meals.days(since, until, detail, average)
    except modules.meals.MealError as error:
        raise HTTPException(status_code=400, detail=str(error))


@router.get("/v1/meals/goal")
def meals_goal(key: str, since: str, until: str):
    """One daily target, why it is what it is, and the foods that gave the most of it."""
    try:
        return modules.meals.goal_detail(key, since, until)
    except modules.meals.MealError as error:
        raise HTTPException(status_code=400, detail=str(error))


@router.get("/v1/creatine")
def creatine_state(days: int = 30):
    """The answers to Diablo's daily creatine question over the last days, oldest first."""
    return {"answers": parts.ask("creatine answers", min(max(days, 1), 400)) or []}


@router.post("/v1/meals")
def meals_log(body: MealIn):
    source = (body.source or "desktop")[:20]
    try:
        if body.items:
            meal = modules.meals.log_items(body.items, source=source, ago_min=body.minutes_ago,
                                           client_id=body.client_id, what=body.what, photo=body.photo)
        else:
            meal = modules.meals.log(body.text, source=source, ago_min=body.minutes_ago, client_id=body.client_id)
    except modules.meals.MealError as error:
        raise HTTPException(status_code=400, detail=str(error))
    publish({"kind": "panel", "modules": [modules.meals.ID, "today"]})
    state = modules.meals.card_state()
    return {"meal": meal, "today_kcal": state["today_kcal"], "today": state["today"], "now": state["now"]}


@router.post("/v1/meals/photo")
def meals_photo(body: MealPhotoIn):
    """What is on a stored food photo, as a draft he corrects and confirms; nothing is logged here."""
    try:
        return {"draft": modules.meals.recognise(body.file)}
    except modules.meals.MealError as error:
        raise HTTPException(status_code=422, detail=str(error))
