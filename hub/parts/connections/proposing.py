"""connection_propose: he suggests a service, and the owner decides on a card."""

import os

import httpx

from ... import devices, doors, owner
from ...config import get_config

TOOLS = owner.fill_all([
    {
        "name": "connection_propose",
        "description": "Suggest connecting a service you need and do not have, as an MCP server. {owner} gets a card with the address or the "
                       "program and decides; nothing is contacted before that. Give url for a server on the web, or command for a program that "
                       "would run on the hub's own machine. Only suggest a server you know is real and made by the service itself or well known, "
                       "and only when the task needs it. Never put a key in here: when it needs one, he types it himself under Connections.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "what the service is called"},
                "url": {"type": "string", "description": "the address of its MCP server, https"},
                "command": {"type": "array", "items": {"type": "string"}, "description": "the program and its arguments, for a server that runs here"},
                "why": {"type": "string", "description": "what he gets from it, in one sentence to him"},
            },
            "required": ["name", "why"],
        },
    },
])


def propose(arguments, ctx):
    if doors.room(ctx.conv):
        return f"Not suggested: {doors.ELSEWHERE}."
    body = {key: arguments[key] for key in ("name", "url", "command", "why") if arguments.get(key)}
    turn = {"conv": ctx.conv, "turn": (os.environ.get("DIABLO_TURN") or "") if ctx.brain == "session" else str(ctx.turn or "")}
    try:
        reply = httpx.post(f"{devices.public_url()}/v1/connections/proposals", json={**body, **turn}, timeout=15,
                           headers={"X-Diablo-Token": str(get_config().get("hub_token") or "")})
        said = reply.json()
    except (httpx.HTTPError, ValueError):
        return "The hub did not take it. Nothing was suggested."
    if reply.status_code != 200:
        return f"Not suggested: {said.get('detail') if isinstance(said, dict) else reply.status_code}"
    return ("He gets a card with it under your reply. End your turn with one short line on what it is for. After his yes its tools are there from "
            "your next turn on, and each asks him first.")
