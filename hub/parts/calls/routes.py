"""The routes of the Calls page (docs/api.md, Calls). The password goes in and never out."""

import asyncio
import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StrictBool

from ... import devices, settings
from ...web import for_desk, require_token
from ..connections import keyring
from ..dialogue import holding
from . import calling, numbers, providers, store

router = APIRouter()
WRONG = {
    "password": "The login or the password is wrong.", "away": "The phone company cannot be reached.", "money": "There is no money on the account.",
    "refused": "The phone company turned the login away.", "failed": "The phone company did not answer properly.",
}


class AbroadIn(BaseModel):
    number: str
    price: float = Field(gt=0, le=20)


class ChangeIn(BaseModel):
    on: Optional[StrictBool] = None
    month_cap: Optional[float] = Field(None, ge=0, le=providers.CAP_MOST)
    most_minutes: Optional[int] = Field(None, ge=1, le=providers.MINUTES_MOST)
    abroad: Optional[list[AbroadIn]] = Field(None, max_length=50)


class AccountIn(BaseModel):
    provider: str
    user: str = Field(min_length=1, max_length=120)
    password: str = Field("", max_length=200)
    caller: str = Field("", max_length=30)
    host: str = Field("", max_length=200)
    price: Optional[float] = Field(None, gt=0, le=20)


def himself(caller):
    if not devices.his(caller):
        raise HTTPException(status_code=403, detail="Do this on a paired device.")


def row(call):
    asked = call["asked"]
    return {**{key: call[key] for key in ("id", "state", "number", "who", "dialogue", "expected", "cost", "problem", "result", "created", "answered", "ended")}, "why": asked["why"]}


def everything(caller):
    provider = providers.chosen()
    return for_desk(caller, {
        "on": settings.is_on(settings.get("calls.use")), "ready": calling.ready(), "account": providers.keyed(),
        "provider": provider.id if provider else "", "user": settings.get("calls.user"), "caller": settings.get("calls.caller"), "host": settings.get("calls.host"), "price": providers.number_of("calls.price", 0.0, 20) or None,
        "providers": [{"id": each.id, "name": each.name, "own": not each.host, "locked": each.srtp, "month": each.month, "minute": each.minute, "page": each.page} for each in providers.PROVIDERS],
        "checked": providers.CHECKED, "speech_minute": providers.SPEECH_MINUTE,
        "month_cap": providers.cap(), "most_minutes": providers.most_minutes(), "spent": round(store.spent(), 2),
        "abroad": [{"number": number, "price": price} for number, price in providers.abroad().items()],
        "lacks": [{"id": each, "label": label} for each, label in holding.lacks()], "recent": [row(each) for each in store.recent()],
    })


@router.get("/v1/calls")
def calls(caller: dict = Depends(require_token)):
    return everything(caller)


@router.put("/v1/calls")
def change(body: ChangeIn, caller: dict = Depends(require_token)):
    """Turns calls on or off and sets the limits. Anybody who may call the hub may turn them off; the rest is his."""
    if body.model_dump(exclude_none=True) != {"on": False}:
        himself(caller)
    if body.on and not providers.keyed():
        raise HTTPException(status_code=409, detail="Sign in to a phone account first.")
    try:
        listed = None if body.abroad is None else [{"number": foreign(each.number), "price": each.price} for each in body.abroad]
    except numbers.Refused as refused:
        raise HTTPException(status_code=400, detail=str(refused)) from None
    wanted = {"calls.use": None if body.on is None else "on" if body.on else "off", "calls.month_cap": body.month_cap, "calls.most_minutes": body.most_minutes,
              "calls.abroad": None if listed is None else json.dumps(listed)}
    for key, value in wanted.items():
        if value is not None:
            settings.set_setting(key, value if isinstance(value, str) else f"{value:g}")
    if body.on is False:
        calling.turned_off()
    calling.changed()
    return everything(caller)


def foreign(text):
    full = numbers.plain(text)
    if not numbers.FULL.fullmatch(full) or full.startswith(numbers.HOME):
        raise numbers.Refused("Write a whole number abroad, beginning with + and the country.")
    return full


def free():
    """The account stays while a call goes on over it, or nobody could hang that one up."""
    if calling.on_the_line():
        raise HTTPException(status_code=409, detail="A call is going on." if store.open_ones() else "The last call may still be on the line. Try again in an hour.")


def keep_account(where, password, wanted):
    free()
    keyring.put(providers.KEY, where, password)
    for key, value in wanted.items():
        settings.set_setting(key, value)


@router.put("/v1/calls/account")
async def account(body: AccountIn, caller: dict = Depends(require_token)):
    """Signs in to the phone account to see that it works, which costs nothing, and keeps it only then."""
    himself(caller)
    provider = providers.BY_ID.get(body.provider)
    if provider is None:
        raise HTTPException(status_code=400, detail="There is no such phone company.")
    where = provider.host or body.host.strip()
    if not where or not provider.host and body.price is None:
        raise HTTPException(status_code=400, detail="Write the server and what a minute costs.")
    password = body.password or keyring.get(providers.KEY, where)
    if not password:
        raise HTTPException(status_code=400, detail="Write the password.")
    phone = calling.phone()
    try:
        shown = numbers.plain(body.caller) if body.caller.strip() else ""
        shown = shown if not shown or shown.startswith("+") else numbers.HOME + shown
        found = phone.Account(where, body.user.strip(), password, shown or body.user.strip(), port=provider.port, transport=provider.transport, srtp=provider.srtp)
        await phone.check(found)
    except phone.Problem as problem:
        raise HTTPException(status_code=400, detail=WRONG.get(problem.code, WRONG["failed"])) from None
    except numbers.Refused:
        raise HTTPException(status_code=400, detail="The number they see is no phone number.") from None
    except ValueError:
        raise HTTPException(status_code=400, detail="The server or the login is not written right.") from None
    await asyncio.to_thread(keep_account, where, password, {
        "calls.provider": provider.id, "calls.host": "" if provider.host else where, "calls.user": body.user.strip(), "calls.caller": shown,
        "calls.price": "" if body.price is None else f"{body.price:g}"})
    calling.changed()
    return await asyncio.to_thread(everything, caller)


@router.delete("/v1/calls/account")
def sign_out(caller: dict = Depends(require_token)):
    himself(caller)
    free()
    keyring.drop(providers.KEY)
    for key in ("calls.provider", "calls.host", "calls.user", "calls.caller", "calls.price"):
        settings.set_setting(key, "")
    settings.set_setting("calls.use", "off")
    calling.changed()
    return everything(caller)


@router.post("/v1/calls/hang-up")
async def hang_up(caller: dict = Depends(require_token)):
    """Ends the call that goes on, or the one being dialled. Anybody who may call the hub may, since it only stops something."""
    if not await calling.stop():
        raise HTTPException(status_code=409, detail="No call is going on.")
    return {"ok": True}
