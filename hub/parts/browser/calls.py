"""How a tool reaches the hub: one of a session runs beside it and asks it to do the work, one of the hub's own brain is in it."""

import os

import httpx

from ... import devices
from ...config import get_config
from ..connections.gateway import Turn


def through_hub(path, body, ctx, wait):
    """A tool of a session runs beside the hub, so it asks the hub to do it."""
    turn = {"conv": ctx.conv, "guard": ctx.guard or "main", "turn": os.environ.get("DIABLO_TURN") or "", "persona": ctx.persona or ""}
    try:
        reply = httpx.post(f"{devices.public_url()}{path}", json={**body, **turn}, timeout=wait, headers={"X-Diablo-Token": str(get_config().get("hub_token") or "")})
        said_back = reply.json()
    except (httpx.HTTPError, ValueError):
        return "The hub did not answer, so what came of it is not known. Read the page before you go on."
    return said_back["text"] if reply.status_code == 200 and isinstance(said_back, dict) else "The hub did not take it. Nothing was done."


def turn_of(ctx):
    return Turn(conv=ctx.conv, guard=ctx.guard or "main", key=str(ctx.turn or ""), persona=ctx.persona or "")
