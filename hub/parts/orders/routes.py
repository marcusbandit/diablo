"""The routes of standing orders (docs/api.md): his apps list, add and change them here, and Diablo's own tools ask for a card.
An order that may send something out or start work is made, changed or let run again only from a device that counts as his."""

import asyncio
from typing import Annotated, Literal, Optional

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

from ... import deliver, devices, questions
from ...web import require_token
from ..reminders import schedules
from . import authority, cards, hookroutes, orders
from .words import CARD

router = hookroutes.router
Number = Annotated[int, Field(ge=1, le=2 ** 63 - 1)]


class GrantIn(BaseModel):
    do: str = ""
    to: str = ""
    given: Optional[dict[str, str | float]] = None


class OrderIn(BaseModel):
    title: Optional[str] = None
    text: Optional[str] = None
    kind: Optional[str] = None
    filters: Optional[dict[str, str]] = None
    only_if: Optional[str] = None
    look: Optional[dict] = None
    may: Optional[list[GrantIn]] = None
    cap: Optional[int] = None
    model: Optional[str] = None
    effort: Optional[str] = None
    lands: Optional[str] = None
    notify: Optional[bool] = None


class ProposeIn(OrderIn):
    id: Optional[int] = None
    origin: str = ""
    persona: str = ""


async def told(call, *args, **kwargs):
    try:
        return await asyncio.to_thread(call, *args, **kwargs)
    except schedules.Problem as problem:
        raise HTTPException(status_code=problem.status, detail=problem.detail)


def his(caller, *lists):
    """Only a device that counts as his may let something out. The hub's token, which his brain can reach, may not, nor a device
    he has not approved."""
    if not devices.his(caller) and any(authority.outward(each if isinstance(each, dict) else each.model_dump() for each in may) for may in lists):
        raise HTTPException(status_code=403, detail=CARD["device"])


@router.get("/v1/orders")
async def list_orders():
    return await told(orders.listing)


@router.post("/v1/orders")
async def add_order(body: OrderIn, caller: dict = Depends(require_token)):
    his(caller, body.may or [])
    return {"order": await told(orders.create, **body.model_dump())}


@router.post("/v1/orders/propose")
async def propose_order(body: ProposeIn, caller: dict = Depends(require_token)):
    """order_add and order_change from Diablo's tools."""
    if not caller.get("master"):
        raise HTTPException(status_code=403, detail="only the hub token may ask")
    asked = await told(cards.propose, body.model_dump(include=set(OrderIn.model_fields)), body.id, body.origin[:160], body.persona)
    await deliver.card_out(asked, body.origin)
    return {"question": questions.public(asked)}


@router.get("/v1/orders/{number}/runs")
async def order_runs(number: Number, before: Optional[float] = None, limit: int = 50):
    return {"runs": await told(schedules.history, -number, before, limit)}


@router.patch("/v1/orders/{number}")
async def change_order(number: Number, body: OrderIn, caller: dict = Depends(require_token)):
    his(caller, (await told(orders.the, number))["may"], body.may or [])
    return {"order": await told(orders.edit, number, **body.model_dump())}


@router.delete("/v1/orders/{number}")
async def delete_order(number: Number):
    return {"order": await told(orders.act, number, "delete")}


@router.post("/v1/orders/{number}/{verb}")
async def act_on_order(number: Number, verb: Literal["pause", "resume", "try"], caller: dict = Depends(require_token)):
    if verb == "pause":
        return {"order": await told(orders.act, number, verb)}
    his(caller, (await told(orders.the, number))["may"])
    if verb == "resume":
        return {"order": await told(orders.act, number, verb)}
    try:
        return {"order": orders.try_it(number)}
    except schedules.Problem as problem:
        raise HTTPException(status_code=problem.status, detail=problem.detail)
