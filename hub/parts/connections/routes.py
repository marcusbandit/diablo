"""The routes of his connections (docs/api.md, Connections). No answer ever holds a key."""

import html
import json
import re
import time
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, StrictBool

from ... import questions
from ...web import for_desk, require_token
from . import addresses, asking, gateway, keyring, servers, signin, store
from .gateway import Turn
from .wire import Problem
from .words import PROBLEMS, SIGN_IN

router = APIRouter()
landing = APIRouter()
landing.include_router(gateway.opened)
PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{title}</title>
<style>:root{{color-scheme:light dark}}body{{display:grid;place-content:center;min-height:90vh;margin:0;padding:24px;font:16px system-ui;text-align:center}}h1{{font-size:22px}}</style>
<h1>{title}</h1><p>{words}</p></html>"""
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


class SignIn(BaseModel):
    """`id` is the connection to sign in again for; without it a new one is made. `page` is the origin he has the app open at."""

    id: str = ""
    name: str = ""
    url: str = ""
    page: str = ""


class SignedIn(BaseModel):
    address: str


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
        "problem": PROBLEMS.get(connection["problem"], ""), "signed_out": connection["problem"] == "signed_out", "checked": connection["checked"],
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


@router.post("/v1/connections/sign-in")
def sign_in(body: SignIn, request: Request, caller: dict = Depends(require_token)):
    """Starts a sign in. Nothing is kept before it is done."""
    his(caller)
    old = found(body.id) if body.id else None
    if old and old["kind"] != store.HTTP:
        refuse("no_sign_in")
    name = named(body.name or (old["name"] if old else ""))
    address = target(body.url or (old["address"] if old else ""), [])[1]
    try:
        return signin.begin({"id": body.id, "name": name, "address": address}, body.page, request.headers.get("host", ""), servers.transport)
    except Problem as problem:
        refuse(problem.code)


def signed_in(said):
    """Ends a sign in and keeps the connection with its tools. Its name. Raises Problem."""
    draft, tokens, about = signin.finish(said, servers.transport)
    old = store.get(draft["id"]) if draft["id"] else None
    connection = {"id": draft["id"] or store.new_id(draft["name"]), "name": draft["name"], "kind": store.HTTP, "address": draft["address"],
                  "auth": signin.OAUTH, "header": ""}
    try:
        if draft["id"] and old is None:
            raise Problem("missing")
        tools = servers.look(connection, tokens)
    except Problem:
        signin.give_back(draft["address"], tokens, about, servers.transport)
        raise
    if old:
        servers.drop(old["id"])
        signin.let_go(old, servers.transport)
        store.change(old["id"], name=draft["name"], address=draft["address"], auth=signin.OAUTH, header="", enabled=1)
    else:
        store.add(**connection_fields(connection))
    keyring.put(connection["id"], draft["address"], tokens, about)
    store.keep_tools(connection["id"], tools)
    store.change(connection["id"], problem="", checked=time.time())
    servers.changed_now()
    return draft["name"]


@router.post("/v1/connections/signed-in")
def signed_in_by_hand(body: SignedIn, caller: dict = Depends(require_token)):
    """Ends a sign in with the address he ended on, when that page could not be the hub's."""
    his(caller)
    try:
        signed_in(signin.pasted(body.address))
    except Problem as problem:
        refuse(problem.code)
    return everything(caller)


@landing.get(signin.LANDING)
def signed_in_here(request: Request):
    """Where the service sends his browser after he signed in. Only a state the hub gave out a moment ago does anything."""
    try:
        title = SIGN_IN["done"].format(name=signed_in(dict(request.query_params)))
        words, status = SIGN_IN["close"], 200
    except Problem as problem:
        title, words, status = SIGN_IN["failed"], PROBLEMS[problem.code], 400
    return HTMLResponse(PAGE.format(title=html.escape(title), words=html.escape(words)), status_code=status, headers={
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})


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
        if (body.auth or connection["auth"]) == signin.OAUTH:
            refuse("sign_in")
        new["address"] = target(body.url, [])[1] if body.url is not None else connection["address"]
        new["auth"] = body.auth or connection["auth"]
        kept = keyring.get(connection_id, new["address"]) if new["auth"] == connection["auth"] else ""
        new["header"], secret = key_of(store.HTTP, new["auth"], body.header if body.header is not None else connection["header"], body.secret or kept)
        tools = look(new, secret)
        servers.drop(connection_id)
        signin.let_go(connection, servers.transport)
        if secret:
            keyring.put(connection_id, new["address"], secret)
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
    signin.let_go(connection, servers.transport)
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
