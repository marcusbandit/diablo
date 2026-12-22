"""The routes of the settings page: what the settings are (hub/settingsinfo.py) and the keys (hub/keys.py)."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from . import keys, settingsinfo
from .brainroutes import _told, require_token

router = APIRouter(dependencies=[Depends(require_token)])


class ValueIn(BaseModel):
    value: str


class KeyIn(BaseModel):
    key: str = ""
    address: str = ""


@router.get("/v1/settings-info")
def read_settings(all: bool = False):
    return settingsinfo.described(everything=all)


@router.put("/v1/settings-info/{key}")
def write_setting(key: str, body: ValueIn):
    return _told(settingsinfo.save, key, body.value)


@router.get("/v1/keys")
def read_keys():
    return {"keys": keys.listing()}


@router.put("/v1/keys/{service}")
def write_key(service: str, body: KeyIn):
    return {"keys": _told(keys.save, service, body.key, body.address)}


@router.delete("/v1/keys/{service}")
def remove_key(service: str):
    return {"keys": _told(keys.remove, service)}
