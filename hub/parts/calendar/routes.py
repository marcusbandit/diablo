"""The routes of his calendars (docs/calendar.md). No answer ever holds a password, a secret address or a token."""

import datetime as dt
import threading
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, StrictBool

from ... import components, duty, owner, upcoming
from ...web import for_desk, require_token
from ..connections import signin
from ..connections.routes import his, landed
from ..connections.wire import Problem
from . import accounts, doing, signing, store
from .words import PROBLEMS

router = APIRouter()
landing = APIRouter()
STATUS = {"missing": 404, "standby": 409, "feed": 409}


class NewIn(BaseModel):
    kind: Literal["ics", "caldav"]
    address: str
    name: str = ""
    user: str = ""
    password: str = ""


class SignIn(BaseModel):
    """`id` is the account to sign in to again. `page` is the origin he has the app open at."""

    kind: Literal["google", "outlook"]
    id: str = ""
    client: str = ""
    secret: str = ""
    page: str = ""


class SignedIn(BaseModel):
    address: str


Text = Annotated[str, Field(max_length=4000)]
Short = Annotated[str, Field(max_length=300)]


class Wish(BaseModel):
    event: Short = ""
    which: Literal["this", "all"] = "this"
    title: Optional[Short] = None
    day: Short = ""
    time: Short = ""
    end: Short = ""
    minutes: Annotated[int, Field(ge=0, le=20160)] = 0
    last_day: Short = ""
    all_day: bool = False
    place: Optional[Short] = None
    note: Optional[Text] = None
    people: Annotated[list[Short], Field(max_length=50)] = []
    calendar: Short = ""
    repeats: Short = ""
    until: Short = ""
    answer: Short = ""


class WishIn(BaseModel):
    do: Literal["make", "move", "cancel", "answer"]
    wish: Wish
    persona: Short = ""
    sure: bool = True
    room: bool = False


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


@router.get("/v1/calendars/agenda")
def coming(days: int = Query(7, ge=1, le=62), caller: dict = Depends(require_token)):
    """What is planned from today on, his calendars and what the hub keeps itself in one."""
    today = dt.datetime.now(owner.zone()).date()
    shown = ("kind", "title", "day", "until", "at", "end", "source", "color", "note", "unconfirmed")
    return for_desk(caller, {"today": today.isoformat(), "entries": [{name: entry.get(name) or "" for name in shown} | {"unconfirmed": bool(entry.get("unconfirmed"))}
                                                                    for entry in upcoming.dated(today, today + dt.timedelta(days=days - 1))]})


@router.post("/v1/calendars")
def add(body: NewIn, caller: dict = Depends(require_token)):
    may(caller)
    try:
        accounts.add(body.kind, body.address, name=body.name, user=body.user, password=body.password)
    except Problem as problem:
        refuse(problem.code)
    on_now()
    return everything(caller)


@router.get("/v1/calendars/doors")
def doors(request: Request, page: str = "", caller: dict = Depends(require_token)):
    """What he needs to make an app at Google or Microsoft."""
    return signing.doors(page, request.headers.get("host", ""))


@router.post("/v1/calendars/sign-in")
def sign_in(body: SignIn, request: Request, caller: dict = Depends(require_token)):
    """Starts a sign in. Nothing is kept before it is done."""
    may(caller)
    if body.id and (store.account(body.id) or {}).get("kind") != body.kind:
        refuse("missing")
    try:
        return signing.begin(body.kind, body.page, request.headers.get("host", ""), body.client, body.secret, body.id)
    except Problem as problem:
        refuse(problem.code)


def signed_in(said):
    if duty.is_standby():
        raise Problem("standby")
    name = accounts.signed_in(said)
    on_now()
    return name


@router.post("/v1/calendars/signed-in")
def signed_in_by_hand(body: SignedIn, caller: dict = Depends(require_token)):
    """Ends a sign in with the address he ended on, when that page could not be the hub's."""
    may(caller)
    try:
        signed_in(signin.pasted(body.address, signing.LANDING))
    except Problem as problem:
        refuse(problem.code)
    return everything(caller)


@landing.get(signing.LANDING)
def signed_in_here(request: Request):
    """Where Google or Microsoft sends his browser. Only a state the hub gave out a moment ago does anything."""
    return landed(request, signed_in, PROBLEMS)


@router.post("/v1/calendars/wishes")
def wish(body: WishIn, _: dict = Depends(require_token)):
    """What Diablo is to do in his calendars. Done at once, or put on a card when others hear of it."""
    try:
        done = doing.wanted({"do": body.do, **body.wish.model_dump(exclude_none=True)}, persona=body.persona or None, sure=body.sure, room=body.room)
    except doing.Cannot as reason:
        raise HTTPException(status_code=400, detail=str(reason))
    return {"said": done["said"]} if "said" in done else {"question": done["question"]["id"]}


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
