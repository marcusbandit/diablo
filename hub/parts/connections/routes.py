"""The routes of his connections (docs/api.md, Connections). No answer ever holds a key."""

import json
import re
import time
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StrictBool

from ... import questions
from ...web import for_desk, require_token
from . import asking, keyring, servers, store
from .gateway import Turn
from .wire import Problem
from .words import PROBLEMS

router = APIRouter()
STATUS = {"missing": 404, "device": 403}
HEADER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,63}$")
VARIABLE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
KEPT_HEADERS = {"host", "content-length", "content-type", "accept", "connection", "transfer-encoding", "mcp-session-id", "mcp-protocol-version"}
KEPT_VARIABLES = {"PATH", "HOME", "LANG", "LD_PRELOAD", "LD_LIBRARY_PATH"}
NAME_CHARS = 40
COMMAND_CHARS = 2000
Auth = Literal["none", "bearer", "header"]


class NewIn(BaseModel):
    name: str
    url: str = ""
    command: list[str] = []
    auth: Auth = "none"
    header: str = ""
    secret: str = ""


class ProposalIn(BaseModel):
    name: str
    url: str = ""
    command: list[str] = []
    why: str = ""
    conv: str = "main"
    turn: str = ""


class ChangeIn(BaseModel):
    name: Optional[str] = None
    enabled: Optional[StrictBool] = None
    url: Optional[str] = None
    auth: Optional[Auth] = None
    header: Optional[str] = None
    secret: Optional[str] = None


class GateIn(BaseModel):
    tools: list[str]
    gate: Literal["allow", "ask", "blocked"]


def refuse(code):
    raise HTTPException(status_code=STATUS.get(code, 400), detail=PROBLEMS[code])


def his(caller):
    """Only a device he paired may let something in or loosen a gate. The hub's token, which his brain can reach, may not."""
    if caller.get("master"):
        refuse("device")


def found(connection_id):
    return store.get(connection_id) or refuse("missing")


def public(connection, tools):
    waiting = questions.get(connection["question"]) if connection["question"] else None
    state = ("waiting" if waiting and waiting["state"] == "pending" else "unanswered") if connection["question"] else (
        "off" if not connection["enabled"] else "problem" if connection["problem"] else "on" if connection["checked"] else "new")
    return {
        "id": connection["id"], "name": connection["name"], "kind": connection["kind"],
        **({"command": connection["command"]} if connection["kind"] == store.STDIO else {"url": connection["address"]}),
        "auth": connection["auth"], "header": connection["header"], "enabled": connection["enabled"], "state": state,
        "question": connection["question"] if state == "waiting" else "",
        "problem": PROBLEMS.get(connection["problem"], ""), "checked": connection["checked"],
        "has_key": bool(connection["auth"] != "none" and keyring.get(connection["id"], connection["address"])),
        "tools": [{key: tool[key] for key in ("tool", "title", "description", "gate", "changed")} for tool in tools],
    }


def everything(caller):
    tools = store.tools()
    return for_desk(caller, {"connections": [public(row, [tool for tool in tools if tool["connection"] == row["id"]]) for row in store.every()]})


def changed(caller):
    servers.changed_now()
    return everything(caller)


def named(text):
    name = store.plain(text, NAME_CHARS)
    return name if len(re.findall(r"\w", name)) >= 2 else refuse("name")


def key_of(kind, auth, header, secret):
    """(header, key) as they are kept, or a refusal."""
    if auth == "none":
        return "", ""
    header = header.strip() if auth == "header" else ""
    if auth == "header":
        shape, kept = (VARIABLE, KEPT_VARIABLES) if kind == store.STDIO else (HEADER, KEPT_HEADERS)
        if not shape.match(header) or header in kept or header.lower() in kept:
            refuse("variable" if kind == store.STDIO else "header")
    secret = secret.strip()
    if not secret:
        refuse("secret")
    if not secret.isascii() or not secret.isprintable() or len(secret) > 8000:
        refuse("secret_shape")
    return header, secret


def target(url, command):
    """(kind, address) of what is to be connected."""
    if command:
        parts = [part for part in command if isinstance(part, str)]
        if not parts[0].strip() or "\0" in "".join(parts) or len("".join(parts)) > COMMAND_CHARS or keyring.leaks(" ".join(parts)):
            refuse("command")
        return store.STDIO, json.dumps(parts)
    try:
        return store.HTTP, addresses.address(url)
    except Problem as problem:
        refuse(problem.code)


def look(connection, secret):
    """The tools of a server, looked at before anything is kept."""
    try:
        return servers.look(connection, secret)
    except Problem as problem:
        refuse("sign_in" if problem.code == "key" and connection["auth"] == "none" else problem.code)


@router.get("/v1/connections")
def listing(caller: dict = Depends(require_token)):
    return everything(caller)


@router.post("/v1/connections")
def add(body: NewIn, caller: dict = Depends(require_token)):
    """Connects a server that answers. A program waits for his yes on a card before it runs for the first time."""
    his(caller)
    name = named(body.name)
    kind, address = target(body.url, body.command)
    if kind == store.STDIO and body.auth == "bearer":
        refuse("variable")
    header, secret = key_of(kind, body.auth, body.header, body.secret)
    connection = {"id": store.new_id(name), "name": name, "kind": kind, "address": address, "auth": body.auth, "header": header}
    tools = look(connection, secret) if kind == store.HTTP else None
    store.add(**connection_fields(connection), enabled=kind == store.HTTP)
    if secret:
        keyring.put(connection["id"], address, secret)
    if tools is None:
        asking.propose(store.get(connection["id"]))
    else:
        store.keep_tools(connection["id"], tools)
        store.change(connection["id"], checked=time.time())
    return changed(caller)


def connection_fields(connection):
    return {"connection_id": connection["id"], **{key: connection[key] for key in ("name", "kind", "address", "auth", "header")}}


@router.post("/v1/connections/proposals")
def propose(body: ProposalIn, caller: dict = Depends(require_token)):
    """What his brain suggests. Nothing is contacted or run before the owner's yes."""
    name = named(body.name)
    kind, address = target(body.url, body.command)
    if any(row["address"] == address and row["kind"] == kind for row in store.every()):
        raise HTTPException(status_code=409, detail="that one is there already, connected or waiting for his yes")
    connection = store.add(store.new_id(name), name, kind, address, "none", enabled=False)
    block = asking.propose(connection, store.plain(body.why, 300), Turn(conv=body.conv, key=body.turn))
    servers.changed_now()
    return {"question": block}


@router.patch("/v1/connections/{connection_id}")
def change(connection_id: str, body: ChangeIn, caller: dict = Depends(require_token)):
    connection = found(connection_id)
    given = body.model_dump(exclude_none=True)
    if given != {"enabled": False}:
        his(caller)
    if body.enabled and connection["question"]:
        refuse("unasked")
    new = dict(connection)
    if body.name is not None:
        new["name"] = named(body.name)
    if given.keys() & {"url", "auth", "header", "secret"}:
        if connection["kind"] == store.STDIO:
            refuse("command")
        new["address"] = target(body.url, [])[1] if body.url is not None else connection["address"]
        new["auth"] = body.auth or connection["auth"]
        kept = keyring.get(connection_id, new["address"]) if new["auth"] == connection["auth"] else ""
        new["header"], secret = key_of(store.HTTP, new["auth"], body.header if body.header is not None else connection["header"], body.secret or kept)
        tools = look(new, secret)
        servers.drop(connection_id)
        if secret:
            keyring.put(connection_id, new["address"], secret)
        else:
            keyring.drop(connection_id)
        store.change(connection_id, address=new["address"], auth=new["auth"], header=new["header"], problem="", checked=time.time())
        store.keep_tools(connection_id, tools)
    store.change(connection_id, name=new["name"], enabled=int(body.enabled if body.enabled is not None else connection["enabled"]))
    if body.enabled is False:
        servers.drop(connection_id)
    return changed(caller)


@router.delete("/v1/connections/{connection_id}")
def remove(connection_id: str, caller: dict = Depends(require_token)):
    his(caller)
    connection = found(connection_id)
    servers.drop(connection_id)
    keyring.drop(connection_id)
    store.remove(connection_id)
    if connection["question"]:
        questions.cancel(question_id=connection["question"])
    return changed(caller)


@router.post("/v1/connections/{connection_id}/check")
def check(connection_id: str, caller: dict = Depends(require_token)):
    if found(connection_id)["question"]:
        refuse("unasked")
    servers.check(connection_id)
    return everything(caller)


@router.post("/v1/connections/{connection_id}/ask")
def ask_again(connection_id: str, caller: dict = Depends(require_token)):
    """Asks for his yes once more, when nobody answered the first card."""
    his(caller)
    connection = found(connection_id)
    if connection["question"] and (questions.get(connection["question"]) or {}).get("state") != "pending":
        asking.propose(connection)
    return changed(caller)


@router.put("/v1/connections/{connection_id}/tools")
def gate(connection_id: str, body: GateIn, caller: dict = Depends(require_token)):
    """Sets how these tools may be used. The hub's token may only make a tool stricter."""
    found(connection_id)
    if body.gate != store.BLOCKED:
        his(caller)
    store.set_gate(connection_id, body.tools, body.gate)
    return changed(caller)
