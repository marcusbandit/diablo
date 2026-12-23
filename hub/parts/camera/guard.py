"""Diablo's tool for the room guard, which runs on the camera's box (guard/service.py, docs/room-guard.md)."""

from urllib.parse import urlparse

import httpx

from ... import localenv, owner
from ...config import get_config
from . import camera

PORT = 8770
TIMEOUT = 5.0


def base():
    """DIABLO_GUARD_URL, else the guard's port on the camera's box."""
    url = localenv.get("DIABLO_GUARD_URL")
    if not url:
        box = urlparse(camera.base())
        url = f"{box.scheme}://{box.hostname}:{PORT}" if box.hostname else ""
    return url.rstrip("/")


def said(status):
    """The guard's status in one line."""
    if not status.get("on"):
        return "the room guard is off"
    armed = "armed" if status.get("armed") else "not armed"
    line = f"the room guard is on and {armed}: {status.get('why') or 'no reason given'}"
    if status.get("sees"):
        return line
    return f"{line}. " + ("The room is too dark for it to see" if status.get("dark") else "It cannot see the room now")


def room_guard(action="status"):
    action = str(action or "status").strip().lower()
    if action not in ("on", "off", "status"):
        return "action must be on, off or status"
    if not base():
        return "no camera address is set"
    try:
        with httpx.Client(timeout=TIMEOUT) as client:
            if action == "status":
                response = client.get(f"{base()}/status")
            else:
                response = client.post(f"{base()}/power", json={"on": action == "on"},
                                       headers={"X-Diablo-Token": str(get_config().get("hub_token") or "")})
            response.raise_for_status()
            out = response.json()
    except (httpx.HTTPError, ValueError) as error:
        return f"the room guard did not answer ({type(error).__name__})"
    if not isinstance(out, dict) or not isinstance(out.get("on"), bool):
        return "the room guard gave no status"
    if action != "status" and out["on"] != (action == "on"):
        return f"the room guard did not turn {action}"
    return said(out)


TOOLS = owner.fill_all([
    {
        "name": "room_guard",
        "description": "The guard on the camera in {owner}'s room: while he is out, somebody in the room locks the desktop's screen and pings his phone. on, off (stays off until on) or status. Turn it off only when he asks.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["on", "off", "status"]},
            },
            "required": ["action"],
        },
    },
])


def tool(arguments):
    return room_guard(arguments.get("action", "status"))
