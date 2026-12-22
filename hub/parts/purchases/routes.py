"""Buying on the page that is open in his browser, for a session, whose tools run beside the hub (docs/purchases.md)."""

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from ...web import require_token

router = APIRouter()


class BuyIn(BaseModel):
    tool: Literal["purchase_quote", "purchase_confirm"]
    arguments: dict
    conv: str = "main"
    guard: str = "main"
    turn: str = ""
    persona: str = ""


@router.post("/v1/purchases/page")
def buy(body: BuyIn, caller: dict = Depends(require_token)):
    """Quotes or places an order there. It asks him and buys nothing without his yes, whoever calls."""
    from . import purchase

    if not purchase.on_open_page(body.tool, body.arguments):
        return {"text": "Nothing was done: that is not a purchase on the open page."}
    from ..connections.gateway import Turn

    return {"text": purchase.buy_on_page(body.tool, body.arguments, Turn(conv=body.conv, guard=body.guard, key=body.turn, persona=body.persona))}
