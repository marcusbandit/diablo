"""The routes of the settings page: what the settings are (hub/settingsinfo.py) and the keys (hub/keys.py)."""

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import devices, keys, parts, settingsinfo
from .brainroutes import _told
from .web import require_steering, require_token

router = APIRouter(dependencies=[Depends(require_token)])


def refused_body(_: Request, error: RequestValidationError):
    """A body the hub cannot read, answered without what was in it, since that may be a key."""
    return JSONResponse({"detail": [{key: each[key] for key in ("type", "loc", "msg") if key in each} for each in error.errors()]}, 422)


class ValueIn(BaseModel):
    value: str


class KeyIn(BaseModel):
    key: str = ""
    address: str = ""
    new: bool = False


@router.get("/v1/settings-info")
def read_settings(all: bool = False):
    return settingsinfo.described(everything=all)


@router.put("/v1/settings-info/{key}")
def write_setting(key: str, body: ValueIn, caller: dict = Depends(require_token)):
    if not devices.his(caller) and parts.his_only(key, body.value) or not devices.may_set(caller, key):
        raise HTTPException(status_code=403, detail="only a device he approved changes this setting")
    return _told(settingsinfo.save, key, body.value)


@router.get("/v1/keys")
def read_keys():
    return {"keys": keys.listing()}


@router.put("/v1/keys/{service}")
def write_key(service: str, body: KeyIn, _: dict = Depends(require_steering)):
    return {"keys": _told(keys.save, service, body.key, body.address, body.new)}


@router.delete("/v1/keys/{service}")
def remove_key(service: str, _: dict = Depends(require_steering)):
    return {"keys": _told(keys.remove, service)}
