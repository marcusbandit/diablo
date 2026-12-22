"""The routes of his calendars (docs/calendar.md). No answer ever holds a password, a secret address or a token."""

import threading
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StrictBool

from ... import components, duty
from ...web import for_desk, require_token
from ..connections.routes import his
from ..connections.wire import Problem
from . import accounts, store
from .words import PROBLEMS

router = APIRouter()
STATUS = {"missing": 404, "standby": 409, "feed": 409}


class NewIn(BaseModel):
    kind: Literal["ics", "caldav"]
    address: str
    name: str = ""
    user: str = ""
    password: str = ""


class CalendarIn(BaseModel):
    shown: Optional[StrictBool] = None
    color: Optional[str] = None


def refuse(code):
    raise HTTPException(status_code=STATUS.get(code, 400), detail=PROBLEMS.get(code) or PROBLEMS["strange"])


def may(caller):
    """Accounts are his to change, from a device he paired, on the hub that has their keys."""
    his(caller)
    if duty.is_standby():
        refuse("standby")


def public(account):
    return {"id": account["id"], "kind": account["kind"], "name": account["name"], "user": account["user"],
            "problem": PROBLEMS.get(account["problem"], "") if account["problem"] else "", "signed_out": account["problem"] == "signed_out", "checked": account["checked"],
            "fixed": account["id"] == "feed",
            "calendars": [{name: each[name] for name in ("id", "name", "color", "shown", "writes")} for each in store.calendars(account["id"])]}


def everything(caller):
    return for_desk(caller, {"accounts": [public(account) for account in store.accounts()]})


def on_now():
    """The part comes on with its first account and goes off with its last."""
    components.forget()
    for tell in components.changed:
        tell()


@router.get("/v1/calendars")
def listing(caller: dict = Depends(require_token)):
    return everything(caller)


@router.post("/v1/calendars")
def add(body: NewIn, caller: dict = Depends(require_token)):
    may(caller)
    try:
        accounts.add(body.kind, body.address, name=body.name, user=body.user, password=body.password)
    except Problem as problem:
        refuse(problem.code)
    on_now()
    return everything(caller)


@router.delete("/v1/calendars/{account_id}")
def remove(account_id: str, caller: dict = Depends(require_token)):
    may(caller)
    try:
        accounts.remove(account_id)
    except Problem as problem:
        refuse(problem.code)
    on_now()
    return everything(caller)


@router.post("/v1/calendars/{account_id}/check")
def check(account_id: str, caller: dict = Depends(require_token)):
    if duty.is_standby():
        refuse("standby")
    if accounts.look(account_id) == "missing":
        refuse("missing")
    accounts.changed_now()
    return everything(caller)


@router.patch("/v1/calendars/{account_id}/{calendar_id}")
def change(account_id: str, calendar_id: int, body: CalendarIn, caller: dict = Depends(require_token)):
    """Shows a calendar or not, and in what colour."""
    if duty.is_standby():
        refuse("standby")
    if not any(each["id"] == calendar_id for each in store.calendars(account_id)):
        refuse("missing")
    fields = {}
    if body.shown is not None:
        fields["shown"] = int(body.shown)
    if body.color is not None:
        if not store.COLOR.match(body.color):
            refuse("color")
        fields.update(color=body.color.lower(), painted=1)
    if fields:
        store.change_calendar(calendar_id, **fields)
    if body.shown:
        threading.Thread(target=lambda: (accounts.look(account_id), accounts.changed_now()), daemon=True).start()
    accounts.changed_now()
    return everything(caller)
