"""The meal log and the creatine, for the apps."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ... import parts, passon
from . import meals
from ...events import publish
from ...web import require_token

router = APIRouter()


class MealIn(BaseModel):
    text: str = ""
    minutes_ago: Optional[int] = None
    source: Optional[str] = None
    client_id: Optional[str] = None
    # Foods he confirmed in the app, each {name, grams, base}; base is the item it was corrected from.
    items: Optional[list[dict]] = None
    what: Optional[str] = None
    # The stored photo's id from POST /v1/files, when the foods came from a photo. Kept for older apps.
    photo: Optional[str] = None
    # Every stored photo of the meal, in order.
    photos: Optional[list[str]] = None
    # The client sends words that are no food to the chat itself, as "chat" in the answer has them.
    chats: bool = False


class MealPhotoIn(BaseModel):
    # One stored photo, as older apps send it.
    file: Optional[str] = None
    # Several stored photos of one meal.
    files: Optional[list[str]] = None
    note: Optional[str] = None


@router.get("/v1/meals")
def meals_state():
    return dict(meals.card_state(), asked_at=None, ate_at=None, ask_from=None) | (parts.ask("meal asks") or {})


@router.get("/v1/meals/days")
def meals_days(since: str, until: str, detail: str | None = None, average: str | None = None):
    """The meal log by day, with calories, nutrients, what he burned and how it stands against his targets."""
    try:
        return meals.days(since, until, detail, average)
    except meals.MealError as error:
        raise HTTPException(status_code=400, detail=str(error))


@router.get("/v1/meals/goal")
def meals_goal(key: str, since: str, until: str):
    """One daily target, why it is what it is, and the foods that gave the most of it."""
    try:
        return meals.goal_detail(key, since, until)
    except meals.MealError as error:
        raise HTTPException(status_code=400, detail=str(error))


@router.get("/v1/creatine")
def creatine_state(days: int = 30):
    """The answers to Diablo's daily creatine question over the last days, oldest first."""
    return {"answers": parts.ask("creatine answers", min(max(days, 1), 400)) or []}


@router.post("/v1/meals")
def meals_log(body: MealIn, caller: dict = Depends(require_token)):
    source = (body.source or "desktop")[:20]
    try:
        if body.items:
            meal = meals.log_items(body.items, source=source, ago_min=body.minutes_ago,
                                           client_id=body.client_id, what=body.what, photo=body.photo, photos=body.photos)
        else:
            meal = meals.log(body.text, source=source, ago_min=body.minutes_ago, client_id=body.client_id)
    except meals.NotFood as words:
        state = meals.card_state()
        return {"meal": None, "chat": passon.take(meals.for_chat(words, source, body.client_id, body.chats), caller),
                "today_kcal": state["today_kcal"], "today": state["today"], "now": state["now"]}
    except meals.MealError as error:
        raise HTTPException(status_code=400, detail=str(error))
    publish({"kind": "panel", "modules": [meals.ID, "today"]})
    state = meals.card_state()
    return {"meal": meal, "today_kcal": state["today_kcal"], "today": state["today"], "now": state["now"]}


@router.post("/v1/meals/photo")
def meals_photo(body: MealPhotoIn):
    """What is on the stored photos of one meal, as a draft he corrects and confirms; nothing is logged here."""
    try:
        return {"draft": meals.recognise(body.files if body.files else body.file, note=body.note)}
    except meals.PhotosOff as error:
        raise HTTPException(status_code=403, detail=str(error))
    except meals.TooMany as error:
        raise HTTPException(status_code=413, detail=str(error))
    except meals.MealError as error:
        raise HTTPException(status_code=422, detail=str(error))
