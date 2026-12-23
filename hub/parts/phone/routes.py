"""What the phone reports, and what the hub asks of it."""

import asyncio
import json
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse

from ... import athome, clock, closing, components, settings as app_settings
from . import hooknames
from . import phone
from ...events import publish
from ...web import PHONE_REPORT_BYTES, json_body, require_token, small_json
from . import wakepack

router = APIRouter()
opened = APIRouter()


@router.post("/v1/phone/report")
async def phone_report_v1(request: Request, caller: dict = Depends(require_token)):
    body = await small_json(request, PHONE_REPORT_BYTES, "the report")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="the report must be a json object")
    if clock.epoch(body.get("ts")) is None:
        body["ts"] = time.time()
    if not body.get("location"):
        try:
            earlier = json.loads(app_settings.get("phone.report") or "{}")
        except ValueError:
            earlier = {}
        if isinstance(earlier, dict) and earlier.get("location"):
            body["location"] = earlier["location"]
    app_settings.set_setting("phone.report", json.dumps(body))
    app_settings.set_setting("phone.received", str(time.time()))
    if not components.on("phone"):
        components.forget()
    sender = ((caller or {}).get("device") or {}).get("id")
    if sender is not None:
        app_settings.set_setting("phone.report_device", str(sender))
    return {"ok": True}


@router.get("/v1/phone/home")
def phone_at_home(fresh: bool = False, _: dict = Depends(require_token)):
    """Whether his phone is at home, never where it is."""
    return athome.phone_says(fresh)


@router.get("/v1/phone/trip")
def phone_trip_state():
    trip, received = phone.stored_trip()
    return {"trip": trip, "received": received or None}


@router.post("/v1/phone/trip")
async def phone_trip_report(request: Request, caller: dict = Depends(require_token)):
    body = await json_body(request, "the trip")
    device = (caller.get("device") or {}).get("name")
    try:
        trip = phone.record_trip(body, device=device)
    except phone.TripError as error:
        raise HTTPException(status_code=400, detail=str(error))
    publish({"kind": "panel", "modules": [phone.ID]})
    return {"ok": True, "trip": trip}


@router.post("/v1/phone/commands")
async def phone_command_send(request: Request):
    body = await json_body(request, "the command")
    try:
        spec, wait = phone.parse_request(body)
    except phone.CommandError as error:
        raise HTTPException(status_code=400, detail=str(error))
    return await phone.send(spec, wait, checked=True)


@router.get("/v1/phone/commands")
def phone_command_pending():
    return {"commands": phone.queue.pending(), "now": time.time()}


@router.get("/v1/phone/commands/{command_id}")
def phone_command_state(command_id: str):
    record = phone.queue.get(command_id)
    if record is None:
        raise HTTPException(status_code=404, detail="no such command")
    return phone.queue.answer(record)


@router.post("/v1/phone/commands/{command_id}/claim")
def phone_command_claim(command_id: str, caller: dict = Depends(require_token)):
    device = (caller.get("device") or {}).get("name") or ("hub" if caller.get("master") else None)
    try:
        spec = phone.queue.claim(command_id, device)
    except LookupError:
        raise HTTPException(status_code=404, detail="no such command, or it expired")
    except PermissionError:
        raise HTTPException(status_code=409, detail="already claimed")
    return {"id": command_id, "spec": spec}


@router.post("/v1/phone/commands/{command_id}/result")
async def phone_command_result(command_id: str, request: Request):
    body = await json_body(request, "the result")
    if not isinstance(body, dict) or not isinstance(body.get("ok"), bool):
        raise HTTPException(status_code=400, detail="the result is {\"ok\": true or false, \"detail\"}")
    try:
        record = phone.queue.finish(command_id, body["ok"], str(body.get("detail") or ""))
    except LookupError:
        raise HTTPException(status_code=404, detail="no such command, or it expired")
    except PermissionError:
        raise HTTPException(status_code=409, detail="it already has a result")
    return dict(phone.queue.answer(record), ok=True)


@router.post("/v1/phone/hooks")
async def phone_hooks_upload(request: Request):
    packed = "gzip" in request.headers.get("content-encoding", "").lower() or "gzip" in request.headers.get("content-type", "").lower()
    cap = phone.HOOKS_GZIP_BYTES if packed else phone.HOOKS_JSON_BYTES
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > cap:
        raise HTTPException(status_code=413, detail=f"the audit is over {cap // (1024 * 1024)} MB")
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > cap:
            raise HTTPException(status_code=413, detail=f"the audit is over {cap // (1024 * 1024)} MB")
    try:
        count = await asyncio.to_thread(phone.store_hooks, bytes(data), packed)
    except phone.HooksError as problem:
        raise HTTPException(status_code=problem.status, detail=problem.detail)
    return {"ok": True, "apps": count}


@router.get("/v1/phone/hooks")
def phone_hooks_read(app: str = "", query: str = "", limit: int = 0, full: bool = False):
    if phone.load_hooks() is None:
        raise HTTPException(status_code=404, detail=phone.NO_HOOKS)
    return phone.hooks_view(app or None, query or None, limit or None, full)


@router.get("/v1/phone/recipes")
def phone_recipes_read(app: str = ""):
    return {"recipes": phone.hook_recipes(app or None)}


@router.post("/v1/phone/recipes")
async def phone_recipe_add(request: Request):
    body = await json_body(request, "the hook")
    try:
        recipe, replaced = phone.save_hook_recipe(body)
    except phone.CommandError as error:
        raise HTTPException(status_code=400, detail=str(error))
    publish({"kind": "panel", "modules": [phone.ID]})
    return {"ok": True, "name": recipe["name"], "replaced": replaced}


@router.delete("/v1/phone/recipes/{name}")
def phone_recipe_remove(name: str):
    if not phone.forget_recipe(name):
        raise HTTPException(status_code=404, detail="no recipe by that name")
    publish({"kind": "panel", "modules": [phone.ID]})
    return {"ok": True}


@router.get("/v1/phone/hooks/names")
async def phone_hook_names(app: str = ""):
    if app:
        return {"apps": {app: hooknames.names(app)}}
    return {"apps": hooknames.names()}


@router.post("/v1/phone/hooks/names")
async def phone_hook_names_make(request: Request):
    body = await json_body(request, "the app's hooks")
    if not isinstance(body, dict) or not isinstance(body.get("package"), str) or not isinstance(body.get("hooks"), list):
        raise HTTPException(status_code=400, detail="the body is {\"package\", \"label\", \"hooks\": [{\"id\", \"kind\", \"name\", \"lines\"}]}")
    try:
        return await hooknames.name_app(body["package"], body.get("label"), body["hooks"])
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


# The fleet phone app posts its reports here and listens on /api/events for {"cmd":"report"}.
# Open on the tailnet like the old viewer was, since the app sends no token; nothing here reads location back out.
_phone_streams = set()


@opened.post("/api/phone")
async def phone_report(request: Request):
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="body must be a json object")
    if not body.get("location"):
        try:
            earlier = json.loads(app_settings.get("phone.report") or "{}")
        except ValueError:
            earlier = {}
        if isinstance(earlier, dict) and earlier.get("location"):
            body["location"] = earlier["location"]
    app_settings.set_setting("phone.report", json.dumps(body))
    app_settings.set_setting("phone.received", str(time.time()))
    if not components.on("phone"):
        components.forget()
    return {"ok": True}


@opened.post("/api/phone/request")
async def phone_request():
    for stream in list(_phone_streams):
        try:
            stream.put_nowait({"cmd": "report", "seq": int(time.time())})
        except asyncio.QueueFull:
            pass
    publish({"kind": "phone", "cmd": "report"})
    return {"ok": True, "listening": len(_phone_streams)}


@opened.get("/api/events")
async def phone_events():
    stream = asyncio.Queue(maxsize=16)
    _phone_streams.add(stream)

    async def gen():
        try:
            while True:
                try:
                    frame = await asyncio.wait_for(stream.get(), timeout=15)
                    yield f"data: {json.dumps(frame)}\n\n"
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            _phone_streams.discard(stream)

    return StreamingResponse(closing.cut(gen()), media_type="text/event-stream")


@router.get("/v1/wake")
def wake_manifest():
    """The wake word models the desk trained, for a phone that listens for his names itself."""
    return wakepack.manifest()


@router.get("/v1/wake/{file}")
def wake_file(file: str):
    """One of those models."""
    target = wakepack.path(file)
    if target is None:
        raise HTTPException(status_code=404, detail="no such wake file")
    return FileResponse(target, media_type="application/octet-stream", filename=target.name)


@router.put("/v1/wake/{file}")
async def wake_upload(file: str, request: Request, caller: dict = Depends(require_token)):
    """A model the desk trained, stored for the phone."""
    if not caller.get("master"):
        raise HTTPException(status_code=403, detail="only the hub token may change the wake models")
    data = await request.body()
    try:
        await asyncio.to_thread(wakepack.put, file, data)
    except wakepack.Refused as error:
        raise HTTPException(status_code=400, detail=str(error))
    return {"ok": True}
