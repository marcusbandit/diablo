"""The routes of the Online page (docs/api.md, Online). The token never comes back out."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ... import devices
from ...web import for_desk, require_token
from ..artifacts.routes import scrubbed
from . import known, online, tool
from .hosts import Problem, Unsure
from .words import said

router = APIRouter()
STATUS = {"device": 403, "no_artifact": 404, "not_online": 404, "off": 409, "standby": 503, "away": 502, "refused": 502}


class ConnectIn(BaseModel):
    token: str = Field(max_length=1000)
    host: str = "cloudflare"


class LeaveIn(BaseModel):
    leave: bool = False


class PutIn(BaseModel):
    version: int = Field(ge=1)
    mark: str = Field(min_length=64, max_length=64)


class DownIn(BaseModel):
    artifact: str


def _tried(work, *args, **kwargs):
    try:
        return work(*args, **kwargs)
    except Problem as problem:
        raise HTTPException(status_code=STATUS.get(problem.code, 409), detail=tool.words_of(problem)) from None
    except Unsure:
        raise HTTPException(status_code=504, detail=said("unsure", online.host_name())) from None


def his(caller):
    """The hub's own token, which the brain can reach, never gets past this one."""
    if not devices.his(caller):
        raise HTTPException(status_code=403, detail=said("device"))


def everything(caller):
    host = next(iter(known.every().values()))
    place = online.connected()[1] if online.ready() else None
    return for_desk(caller, {"on": place is not None, "host": {"id": host.id, "name": host.name, "token_page": host.token_page},
                             "home": host.address(place, "name").removeprefix("https://name.").rstrip("/") if place else "", "pages": online.listing()})


@router.get("/v1/publish")
def publish(caller: dict = Depends(require_token)):
    return everything(caller)


@router.post("/v1/publish/connect")
def connect(body: ConnectIn, caller: dict = Depends(require_token)):
    his(caller)
    _tried(online.connect, body.host, body.token)
    return everything(caller)


@router.post("/v1/publish/disconnect")
def disconnect(body: LeaveIn, caller: dict = Depends(require_token)):
    his(caller)
    _tried(online.disconnect, body.leave)
    return everything(caller)


@router.get("/v1/publish/pages/{artifact}")
def look(artifact: str, version: int = 0, caller: dict = Depends(require_token)):
    """What would go online, word for word, with the card about it."""
    plan = _tried(online.plan, artifact, version or None)
    card = tool.card_of(plan)
    return for_desk(caller, {"artifact": plan["artifact"], "title": plan["title"], "kind": plan["kind"], "version": plan["version"], "online": plan["online"], "address": plan["address"],
                             "question": card["question"], "fields": card["fields"], "body": card["body"], "mark": plan["mark"],
                             "page": ""}) | {"page": scrubbed(caller, {"kind": "html", "content": plan["page"]})["content"]}


@router.post("/v1/publish/pages/{artifact}")
def put(artifact: str, body: PutIn, caller: dict = Depends(require_token)):
    his(caller)
    _tried(online.put, artifact, body.version, body.mark)
    return everything(caller)


@router.delete("/v1/publish/pages/{artifact}")
def remove(artifact: str, caller: dict = Depends(require_token)):
    """Taking something down hurts nobody, so whoever may call the hub may do it."""
    _tried(online.down, artifact)
    return everything(caller)


@router.post("/v1/publish/down")
def down(body: DownIn, _: dict = Depends(require_token)):
    """The brain's own call, from the session beside the hub."""
    return {"text": tool.take_down({"artifact": body.artifact})}
