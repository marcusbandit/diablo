"""The routes of the Browser page (docs/api.md, Browser). The key of the browser is in no answer."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StrictBool

from ... import devices, settings
from ...web import for_desk, require_token
from ..connections.gateway import Turn
from . import acting, link, opening, setup, store
from .link import Problem
from .words import PROBLEMS, said

router = APIRouter()
STATUS = {"device": 403, "busy": 409}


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
        "pages": store.pages() if paired else [], "done": store.done() if paired else [],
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
