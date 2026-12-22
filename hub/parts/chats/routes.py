"""The routes of the Chat apps page (docs/chats.md). No answer holds a key, and a code goes only to a device of his."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ... import chatapps, devices
from ...web import for_desk, require_token
from . import keeping, pairing, store, talk
from .words import PROBLEMS

router = APIRouter()


class SetUp(BaseModel):
    values: dict[str, str] = {}


def refuse(status, words):
    raise HTTPException(status_code=status, detail=words)


def his(caller):
    """Only a device that counts as his says whose account is his. The hub's token, which his brain can reach, may not, nor a
    device he has not approved."""
    if not devices.his(caller):
        refuse(403, PROBLEMS["device"])


def found(app_id):
    return next((app for app in talk.apps() if app.id == app_id), None) or refuse(404, PROBLEMS["missing"])


def listed(app):
    return app.steps() if callable(app.steps) else app.steps


def asked(field):
    choices = [{"value": value, "label": label} for value, label in field.choices]
    return {"key": field.key, "label": field.label, **({"choices": choices} if choices else {})}


def drawn(steps):
    return [{"do": list(step.do), "link": step.link, "copy": step.copy,
             "fields": [asked(field) for field in step.fields]} for step in steps]


def typed(app, given, whole):
    """What he typed for this app, each looked at. whole wants all of it, else only what was given."""
    values = {}
    for field in (field for step in listed(app) for field in step.fields):
        value = given.get(field.key, "").strip()
        if not value and not whole and field.key not in given:
            continue
        if not value:
            refuse(400, PROBLEMS["fields"])
        if field.choices and value not in dict(field.choices):
            refuse(400, PROBLEMS["fields"])
        if not value.isascii() or not value.isprintable() or " " in value:
            refuse(400, PROBLEMS["signs"].format(label=field.label))
        if field.starts and not value.startswith(field.starts):
            refuse(400, PROBLEMS["starts"].format(label=field.label, starts=field.starts))
        values[field.key] = value
    return values


def pairs(app):
    return app.pairs() if app.pairs else True


def public(app, caller):
    """The app as the page has it. The QR code it waits for links whoever scans it, so only a device he paired gets it."""
    state = app.state() if app.state else keeping.state(app.id)
    owner = store.owner(app.id)
    owned = app.owned() if app.owned else owner is not None
    return {"id": app.id, "name": app.name, "can": list(app.can), "costs": list(app.costs), "steps": drawn(listed(app)),
            "scan": {"do": list(app.scan), "code": state.scan if devices.his(caller) else ""} if app.scan else None,
            "state": state.is_, "problem": state.problem, "bot": state.name, "link": state.link, "owned": owned,
            "owner": (owner or {}).get("name", ""), "since": (owner or {}).get("since", 0), "code_until": pairing.until(app.id), "pairs": pairs(app),
            "delivery": app.mode(), "can_leave": app.leave is not None}


def everything(caller, left=""):
    """left is what he still has to do himself in the app after a change."""
    return for_desk(caller, {"left": left or "", "apps": [public(app, caller) for app in talk.apps() if app.connect or app.state and app.state().is_ == "on"]})


@router.get("/v1/chatapps")
def list_chats(caller: dict = Depends(require_token)):
    return everything(caller)


@router.post("/v1/chatapps/{app_id}")
async def set_up(app_id: str, body: SetUp, caller: dict = Depends(require_token)):
    his(caller)
    app = found(app_id)
    if app.connect is None:
        refuse(404, PROBLEMS["missing"])
    values = typed(app, body.values, whole=True)
    try:
        left = await app.connect(values)
    except chatapps.Refused as problem:
        refuse(400, str(problem))
    keeping.say(app.id, "starting")
    keeping.wake(app.id)
    keeping.changed()
    return everything(caller, left)


@router.post("/v1/chatapps/{app_id}/check")
async def check(app_id: str, body: SetUp, caller: dict = Depends(require_token)):
    his(caller)
    app = found(app_id)
    values = typed(app, body.values, whole=False)
    try:
        steps = await app.check(values) if app.check and values else None
    except chatapps.Refused as problem:
        refuse(400, str(problem))
    return {"steps": drawn(listed(app) if steps is None else steps)}


@router.post("/v1/chatapps/{app_id}/code")
def new_code(app_id: str, caller: dict = Depends(require_token)):
    his(caller)
    app = found(app_id)
    if app.connect is None or not pairs(app) or keeping.state(app.id).is_ != "on":
        refuse(409, PROBLEMS["off"])
    code = pairing.mint(app.id)
    keeping.changed()
    return {"code": code.code, "until": code.until}


@router.delete("/v1/chatapps/{app_id}")
async def leave(app_id: str, caller: dict = Depends(require_token)):
    his(caller)
    app = found(app_id)
    if app.leave is None:
        refuse(404, PROBLEMS["missing"])
    left = await app.leave()
    pairing.drop(app.id)
    store.forget(app.id)
    keeping.wake(app.id)
    keeping.changed()
    return everything(caller, left)
