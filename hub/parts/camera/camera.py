"""The room camera through the hub: its state and its newest frame, under the device token.

The camera hangs on another box, where camera/server.py owns it (docs/camera.md). The apps only
ever talk to the hub, so they keep one address, one token and the standby. Asking for a frame is
what keeps the camera on; when nobody asks it goes dark by itself. Turned off (`power`, from the
apps or Diablo's room_camera tool) it stays dark until turned on again.
"""

import asyncio
from urllib.parse import urlparse

import httpx

from ... import localenv, owner

PORT = 8759
STATUS_TIMEOUT = 3.0
FRAME_TIMEOUT = 9.0
FIRST_FRAME_S = 8.0
UNREAD_S = 15.0
VISION_WAIT_MAX_S = 15.0
BOUNDARY = "diablo-frame"
MEDIA = f"multipart/x-mixed-replace; boundary={BOUNDARY}"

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


async def parts(chunks):
    """(headers, jpeg) for each part of a multipart byte stream, read by its Content-Length."""
    buf = bytearray()
    async for chunk in chunks:
        buf += chunk
        while True:
            start = buf.find(b"--")
            if start < 0:
                del buf[:-1]
                break
            end = buf.find(b"\r\n\r\n", start)
            if end < 0:
                break
            headers = {}
            for line in bytes(buf[start:end]).split(b"\r\n")[1:]:
                name, _, value = line.decode("latin-1").partition(":")
                headers[name.strip().lower()] = value.strip()
            if "content-length" not in headers:
                del buf[:end + 4]
                continue
            length = int(headers["content-length"])
            if len(buf) < end + 4 + length:
                break
            yield headers, bytes(buf[end + 4:end + 4 + length])
            del buf[:end + 4 + length]


def part(jpeg, frame="", vision=None):
    head = f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\nContent-Length: {len(jpeg)}\r\n"
    if frame:
        head += f"X-Camera-Frame: {frame}\r\n"
    if vision:
        head += f"X-Vision: {vision}\r\n"
    return head.encode() + b"\r\n" + jpeg + b"\r\n"


async def stream(fps=None):
    """(frames, None) once the camera's first frame is in, or (None, status) when none comes.

    One reader keeps only the newest frame, so a viewer on a slow link gets fewer frames, never
    older ones; what the detector saw rides on the next frame the viewer gets, so none is lost.
    """
    if not base():
        return None, away("no camera address")
    params = {"fps": f"{min(max(fps, 1.0), 60.0):g}"} if fps and fps > 0 else {}
    loop = asyncio.get_running_loop()
    state = {"jpeg": None, "frame": "", "n": 0, "vision": None, "seen": 0, "done": False, "took": loop.time() + FIRST_FRAME_S}
    changed = asyncio.Event()
    first = loop.create_future()

    async def pump():
        try:
            timeout = httpx.Timeout(FRAME_TIMEOUT, connect=STATUS_TIMEOUT)
            async with client().stream("GET", f"{base()}/stream.mjpg", params=params, timeout=timeout) as response:
                if response.status_code != 200:
                    await response.aread()
                    try:
                        out = response.json()
                    except ValueError:
                        out = None
                    if not first.done():
                        first.set_result(answer(out, response.status_code))
                    return
                async for headers, jpeg in parts(response.aiter_bytes()):
                    state["jpeg"], state["frame"] = jpeg, headers.get("x-camera-frame", "")
                    state["n"] += 1
                    if headers.get("x-vision"):
                        state["vision"] = headers["x-vision"]
                        state["seen"] += 1
                    changed.set()
                    if not first.done():
                        first.set_result(True)
                    if loop.time() - state["took"] > UNREAD_S:
                        return
        except httpx.HTTPError as error:
            if not first.done():
                first.set_result(away(type(error).__name__))
        except ValueError as error:
            if not first.done():
                first.set_result({"state": "failed", "detail": f"odd stream: {error}"[:200], "host": host()})
        finally:
            state["done"] = True
            changed.set()
            if not first.done():
                first.set_result(None)

    task = asyncio.create_task(pump())
    try:
        got = await asyncio.wait_for(asyncio.shield(first), FIRST_FRAME_S)
    except asyncio.TimeoutError:
        got = None
    if got is not True:
        task.cancel()
        return None, got if isinstance(got, dict) else await status()

    async def frames():
        sent, told = 0, 0
        try:
            while True:
                if state["n"] == sent:
                    if state["done"]:
                        return
                    changed.clear()
                    if state["n"] == sent and not state["done"]:
                        await changed.wait()
                    continue
                sent = state["n"]
                state["took"] = loop.time()
                vision = None
                if state["seen"] != told:
                    told, vision = state["seen"], state["vision"]
                yield part(state["jpeg"], state["frame"], vision)
        finally:
            task.cancel()

    return frames(), None


async def vision(after=None, wait=0.0):
    """What the detector saw last: people with keypoints and gestures, and objects (docs/camera.md)."""
    if not base():
        return away("no camera address")
    wait = min(max(wait, 0.0), VISION_WAIT_MAX_S)
    params = {"wait": f"{wait:g}"}
    if after is not None:
        params["after"] = str(after)
    try:
        response = await client().get(f"{base()}/vision", params=params, timeout=wait + STATUS_TIMEOUT)
        response.raise_for_status()
        out = response.json()
    except (httpx.HTTPError, ValueError) as error:
        return away(type(error).__name__)
    if not isinstance(out, dict) or not isinstance(out.get("state"), str):
        return answer(None, response.status_code)
    out["host"] = host()
    return out


async def power(on):
    """Turns the camera on or off on its box and answers its status, or away when the box does not answer."""
    if not base():
        return away("no camera address")
    try:
        response = await client().post(f"{base()}/power", json={"on": bool(on)}, timeout=STATUS_TIMEOUT)
        out = response.json()
    except (httpx.HTTPError, ValueError) as error:
        return away(type(error).__name__)
    return answer(out, response.status_code)


def room_camera(action="status"):
    """Diablo's tool: turns the room camera on or off, or says whether it is on, in one line."""
    action = str(action or "status").strip().lower()
    if action not in ("on", "off", "status"):
        return "action must be on, off or status"
    if not base():
        return "no camera address is set"
    try:
        with httpx.Client(timeout=STATUS_TIMEOUT) as sync:
            if action == "status":
                response = sync.get(f"{base()}/health")
            else:
                response = sync.post(f"{base()}/power", json={"on": action == "on"})
            out = response.json()
    except (httpx.HTTPError, ValueError) as error:
        return f"the camera's box {host()} did not answer ({type(error).__name__})"
    state = out.get("state") if isinstance(out, dict) else None
    if not isinstance(state, str):
        return f"the camera answered {response.status_code}"
    if state == "off":
        return "the room camera is off: no capture, no detection" if action != "on" else "the camera did not turn on"
    if action == "off":
        return "the camera did not turn off"
    said = {"live": "on and streaming", "starting": "on, starting", "idle": "on, waiting for a viewer",
            "no_camera": "on but unplugged", "failed": "on but its capture failed"}
    return f"the room camera is {said.get(state, state)}"


TOOLS = owner.fill_all([
    {
        "name": "room_camera",
        "description": "The camera in {owner}'s room. action off stops it on its box: the device is let go, no frames, no detection, and it stays off through restarts until turned on. on lets it stream again; status says whether it is on. Use it when he asks to turn the camera off or on, or whether it is on.",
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
    return room_camera(arguments.get("action", "status"))
