"""The routes of the Pictures page (docs/api.md, Pictures). No key is in an answer, only whether there is one."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StrictBool

from ... import brainlist, components, devices, events, settings, settingsinfo
from ...web import for_desk, require_token
from . import catalog, making, store, tool

router = APIRouter()


class ChangeIn(BaseModel):
    on: Optional[StrictBool] = None
    model: Optional[str] = None
    video_model: Optional[str] = None
    day_cap: Optional[float] = None


class MakeIn(BaseModel):
    arguments: dict = {}
    conv: str = "main"
    turn: str = ""
    persona: str = ""


def _models(kind):
    return [{"id": model.id, "name": model.name, "provider": catalog.PROVIDERS[model.provider], "price": model.price, "ready": catalog.keyed(model.provider)}
            for model in catalog.MODELS if model.kind == kind]


def everything(caller):
    picked = {kind: catalog.picked(kind) for kind in (catalog.PICTURE, catalog.VIDEO)}
    pages = {provider.id: provider.page for provider in brainlist.PROVIDERS}
    return for_desk(caller, {
        "on": settings.is_on(settings.get("pictures.use")), "ready": picked[catalog.PICTURE] is not None,
        "keys": [{"id": pid, "name": name, "set": catalog.keyed(pid), "page": pages[pid]} for pid, name in catalog.PROVIDERS.items()],
        "models": _models(catalog.PICTURE), "video_models": _models(catalog.VIDEO),
        "model": picked[catalog.PICTURE].id if picked[catalog.PICTURE] else "", "video_model": picked[catalog.VIDEO].id if picked[catalog.VIDEO] else "",
        "seconds": catalog.USUAL_SECONDS, "day_cap": making.cap(), "spent": round(store.spent(), 4), "checked": catalog.CHECKED, "recent": store.recent(),
    })


@router.get("/v1/pictures")
def pictures(caller: dict = Depends(require_token)):
    return everything(caller)


@router.put("/v1/pictures")
def change(body: ChangeIn, caller: dict = Depends(require_token)):
    """Turns it on or off and sets the models and the daily limit. Anybody who may call the hub may turn it off; the rest is
    his, on a device he approved, since it is his money."""
    if not devices.his(caller) and body.model_dump(exclude_none=True) != {"on": False}:
        raise HTTPException(status_code=403, detail="Do this on a paired device.")
    wanted = {"pictures.model": body.model, "pictures.video_model": body.video_model,
              "pictures.day_cap": None if body.day_cap is None else f"{body.day_cap:g}"}
    try:
        values = {key: settingsinfo.checked(key, value) for key, value in wanted.items() if value is not None}
    except brainlist.Problem as problem:
        raise HTTPException(status_code=problem.status, detail=problem.detail)
    for key in ("pictures.model", "pictures.video_model"):
        if key in values and not catalog.usable(values[key]):
            raise HTTPException(status_code=409, detail="That provider has no key yet.")
    if body.on and catalog.picked(catalog.PICTURE) is None:
        raise HTTPException(status_code=409, detail="Add a key first.")
    if body.on is not None:
        values["pictures.use"] = "on" if body.on else "off"
    for key, value in values.items():
        settings.set_setting(key, value)
    components.forget()
    events.publish({"kind": "sections"})
    making.changed()
    return everything(caller)


@router.post("/v1/pictures/make")
def make(body: MakeIn, caller: dict = Depends(require_token)):
    """The brain's own call, from the session beside the hub."""
    if not caller.get("master"):
        raise HTTPException(status_code=403, detail="only the hub token may run a tool")
    if not components.tool_on("picture_make"):
        return {"text": components.why_off("picture_make")}
    return {"text": tool.make(body.arguments, body.conv, body.turn, body.persona)}
