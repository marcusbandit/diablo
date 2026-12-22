"""The routes for what answers him: GET and PUT /v1/brain, and the interfaces, models, parts and fallbacks under it
(hub/brainlist.py, docs/api.md)."""

from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, StrictBool

from . import brainlist, devices


def require_token(x_diablo_token: Optional[str] = Header(default=None)) -> dict:
    caller = devices.authorized(x_diablo_token)
    if caller is None:
        raise HTTPException(status_code=403, detail="forbidden")
    return caller


router = APIRouter(dependencies=[Depends(require_token)])


class BrainIn(BaseModel):
    interface: Optional[str] = None
    backend: Optional[str] = None
    model: Optional[str] = None
    effort: Optional[str] = None
    auto: Optional[StrictBool] = None


class PartIn(BaseModel):
    model: Optional[str] = None
    effort: Optional[str] = None


class FallbackIn(BaseModel):
    interface: Optional[str] = None
    model: Optional[str] = None


def _told(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except brainlist.Problem as problem:
        raise HTTPException(status_code=problem.status, detail=problem.detail)


@router.get("/v1/brain")
def read_brain():
    return brainlist.read()


@router.put("/v1/brain")
def write_brain(body: BrainIn):
    return _told(brainlist.pick, **body.model_dump())


@router.get("/v1/brain/choices")
def brain_choices():
    return brainlist.choices()


@router.get("/v1/brain/models/{interface}")
def brain_models(interface: str, refresh: bool = False):
    return {"interface": interface, "models": _told(brainlist.listing, interface, refresh)}


@router.put("/v1/brain/parts/{part}")
def write_part(part: str, body: PartIn):
    return _told(brainlist.set_part, part, body.model, body.effort)


@router.put("/v1/brain/fallbacks/{case}")
def write_fallback(case: str, body: FallbackIn):
    return {"fallbacks": _told(brainlist.set_fallback, case, body.interface, body.model)}
