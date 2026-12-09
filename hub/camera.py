"""The room camera through the hub: its state and its newest frame, under the device token.

The camera hangs on another box, where camera/server.py owns it (docs/camera.md). The apps only
ever talk to the hub, so they keep one address, one token and the standby. Asking for a frame is
what keeps the camera on; when nobody asks it goes dark by itself.
"""

from urllib.parse import urlparse

import httpx

from . import localenv

PORT = 8759
STATUS_TIMEOUT = 3.0
FRAME_TIMEOUT = 9.0

_client = None


def base():
    """DIABLO_CAMERA_URL, else the camera's port on the standby hub's box, where it hangs."""
    url = localenv.get("DIABLO_CAMERA_URL")
    if not url:
        standby = urlparse(localenv.get("DIABLO_STANDBY_URL"))
        url = f"{standby.scheme}://{standby.hostname}:{PORT}" if standby.hostname else ""
    return url.rstrip("/")


def host():
    """The camera box's short name, for the apps to say which box is away."""
    name = urlparse(base()).hostname or ""
    return name if name.replace(".", "").isdigit() or ":" in name else name.split(".")[0]


def client():
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=FRAME_TIMEOUT)
    return _client


def away(detail):
    return {"state": "away", "detail": detail, "host": host()}


async def status():
    """What the camera is doing: idle, starting, live, no_camera, failed, or away when its box does not answer."""
    if not base():
        return away("no camera address")
    try:
        response = await client().get(f"{base()}/health", timeout=STATUS_TIMEOUT)
        response.raise_for_status()
        out = response.json()
    except (httpx.HTTPError, ValueError) as error:
        return away(type(error).__name__)
    return answer(out, response.status_code)


async def frame(after=None):
    """(jpeg, seq) for the next frame, or (None, status) when there is none to give."""
    if not base():
        return None, away("no camera address")
    params = {"wait": "6"}
    if after is not None:
        params["after"] = str(after)
    try:
        response = await client().get(f"{base()}/frame.jpg", params=params)
    except httpx.HTTPError as error:
        return None, away(type(error).__name__)
    if response.status_code == 200 and response.headers.get("content-type", "").startswith("image/jpeg"):
        return response.content, response.headers.get("x-camera-frame", "")
    try:
        out = response.json()
    except ValueError:
        out = None
    return None, answer(out, response.status_code)


def answer(out, code):
    """The camera's status as it said it, or failed when what it said is not a status."""
    if not isinstance(out, dict) or not isinstance(out.get("state"), str):
        out = {"state": "failed", "detail": f"the camera answered {code}"}
    out["host"] = host()
    return out
