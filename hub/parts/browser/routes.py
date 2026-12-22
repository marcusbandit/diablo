"""The routes of the Browser page (docs/api.md, Browser). The key of the browser is in no answer."""

import contextlib

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, StrictBool

from ... import closing, devices, events, settings
from ...web import for_desk, require_token
from ..connections.gateway import Turn
from . import acting, handing, link, opening, setup, store
from .link import Problem
from .words import PROBLEMS, said

router = APIRouter()
MEDIA = "multipart/x-mixed-replace; boundary=frame"
STATUS = {"device": 403, "busy": 409, "box_away": 503, "not_his": 409, "nothing_open": 409}


class SetupIn(BaseModel):
    box: str = ""


class UseIn(BaseModel):
    on: StrictBool


class FromTurn(BaseModel):
    conv: str = "main"
    guard: str = "main"
    turn: str = ""
    persona: str = ""

    def whose(self):
        return Turn(conv=self.conv, guard=self.guard, key=self.turn, persona=self.persona)


class OpenIn(FromTurn):
    address: str


class ActIn(FromTurn):
    steps: list[dict]


class HandIn(FromTurn):
    why: str = "other"
    what: str = ""


class TakeIn(BaseModel):
    conv: str = "main"
    width: int = 0
    height: int = 0
    address: str = ""


class DoneIn(BaseModel):
    conv: str = "main"
    hold: str


class TouchIn(BaseModel):
    conv: str = "main"
    hold: str
    do: str
    x: float = 0
    y: float = 0
    dx: float = 0
    dy: float = 0
    text: str = Field("", repr=False)
    yes: bool = False


class LoginIn(BaseModel):
    site: str = Field(max_length=500)
    name: str = Field("", max_length=300)
    password: str = Field(max_length=500, repr=False)
    seed: str = Field("", max_length=500, repr=False)


class CardIn(BaseModel):
    number: str = Field(max_length=40, repr=False)
    month: int
    year: int
    holder: str = Field("", max_length=100)


class KeepIn(BaseModel):
    login: LoginIn | None = None
    card: CardIn | None = None
    csv: str = Field("", max_length=1_500_000, repr=False)


def refuse(code):
    raise HTTPException(status_code=STATUS.get(code, 400), detail=said(code, link.box()))


def his(caller):
    """Only a device he paired may set it up. The hub's token, which his brain can reach, may not."""
    if not devices.his(caller):
        refuse("device")


def everything(caller):
    step, problem, box = setup.state()
    paired = link.paired()
    return for_desk(caller, {
        "state": "working" if step else "ready" if paired else "new", "step": step, "steps": list(setup.STEPS),
        "problem": said(problem, box) if problem in PROBLEMS else "", "box": box, "boxes": setup.boxes(), "on": link.ready(),
        "pages": store.pages() if paired else [], "done": store.done() if paired else [], "waits": handing.waits() if paired else None,
    })


@router.get("/v1/browser")
def browser(caller: dict = Depends(require_token)):
    return everything(caller)


@router.post("/v1/browser/setup")
def set_up(body: SetupIn, caller: dict = Depends(require_token)):
    his(caller)
    try:
        setup.begin(body.box.strip() or link.box())
    except Problem as problem:
        refuse(problem.code)
    return everything(caller)


@router.put("/v1/browser/use")
def use(body: UseIn, caller: dict = Depends(require_token)):
    """Switches it on or off. Anybody who may call the hub may switch it off, only he may switch it on."""
    if body.on:
        his(caller)
    settings.set_setting("browser.use", "on" if body.on else "off")
    setup.switched("browser.use")
    setup.changed()
    return everything(caller)


@router.post("/v1/browser/stop")
def stop(caller: dict = Depends(require_token)):
    try:
        setup.stop()
    except Problem as problem:
        refuse(problem.code)
    return everything(caller)


@router.post("/v1/browser/open")
def open_page(body: OpenIn, caller: dict = Depends(require_token)):
    """browser_open of a session, whose tools run beside the hub."""
    return {"text": opening.opened(body.address, body.whose())}


@router.post("/v1/browser/act")
def act(body: ActIn, caller: dict = Depends(require_token)):
    """browser_act of a session. A step that needs his yes gets a card, whoever calls."""
    return {"text": acting.act(body.steps, body.whose())}


@router.post("/v1/browser/hand-over")
def hand_over(body: HandIn, caller: dict = Depends(require_token)):
    """browser_hand_over of a session."""
    return {"text": handing.hand_over(body.why, body.what, body.whose())}


def live(caller, path, conv, body=None):
    """What he does on a page he took over. Never for the hub's own token: he may be typing a password."""
    his(caller)
    try:
        return handing.live(path, conv, body)
    except Problem as problem:
        refuse(problem.code)


@router.post("/v1/browser/live/take")
def take(body: TakeIn, caller: dict = Depends(require_token)):
    if body.address:
        his(caller)
        with contextlib.suppress(Problem):
            handing.live("/done", body.conv)
        live(caller, "/open", body.conv, {"address": body.address, "his": True})
    return live(caller, "/take", body.conv, {"width": body.width, "height": body.height})


@router.get("/v1/browser/live")
async def watch(hold: str, conv: str = "main", caller: dict = Depends(require_token)):
    his(caller)
    try:
        pictures = await handing.frames(conv, hold)
    except Problem as problem:
        refuse(problem.code)
    return StreamingResponse(closing.cut(pictures), media_type=MEDIA, headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.post("/v1/browser/live/touch")
async def touch(body: TouchIn, caller: dict = Depends(require_token)):
    return await run_in_threadpool(live, caller, "/touch", body.conv, body.model_dump(exclude={"conv"}))


@router.post("/v1/browser/live/done")
def done(body: DoneIn, caller: dict = Depends(require_token)):
    found = live(caller, "/done", body.conv, {"hold": body.hold})
    events.publish({"kind": "browser"})
    return found


def vault(caller, path, body=None):
    try:
        return for_desk(caller, link.ask(path, body, wait=25))
    except Problem as problem:
        refuse(problem.code)


@router.get("/v1/browser/vault")
def saved(caller: dict = Depends(require_token)):
    """The logins and cards he saved, by site and the start of the name. The values stay on the browser's box."""
    his(caller)
    return vault(caller, "/vault")


@router.post("/v1/browser/vault")
def keep(body: KeepIn, caller: dict = Depends(require_token)):
    """Hands a login, a card or a file of logins on to the browser's box."""
    his(caller)
    return vault(caller, "/vault/keep", body.model_dump(exclude_none=True))


@router.delete("/v1/browser/vault/{entry}")
def drop(entry: str, caller: dict = Depends(require_token)):
    his(caller)
    return vault(caller, "/vault/drop", {"id": entry})


@router.get("/v1/browser/logins")
def logins(caller: dict = Depends(require_token)):
    try:
        return for_desk(caller, link.ask("/logins", wait=20))
    except Problem as problem:
        refuse(problem.code)


@router.delete("/v1/browser/logins/{site}")
def forget(site: str, caller: dict = Depends(require_token)):
    """Anybody who may call the hub may sign a site out, since that only ever takes something away from Diablo."""
    try:
        return for_desk(caller, link.ask("/forget", {"site": site}, wait=60))
    except Problem as problem:
        refuse(problem.code)
