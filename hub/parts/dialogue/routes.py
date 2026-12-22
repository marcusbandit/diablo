"""What was said with others, and a talk that goes on right now (docs/api.md, Talking to others)."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ... import devices
from ...web import for_desk, require_token
from . import store, talk

router = APIRouter()
SAY_CHARS = 400


class SayIn(BaseModel):
    text: str = Field(min_length=1, max_length=SAY_CHARS)
    client_id: str = Field(default="", max_length=80)


def shown(found):
    going = talk.live.get(found["id"])
    return {**found, "live": going is not None, "now": going.now if going else {}, "lines": store.lines(found["id"])}


def found_or_404(dialogue):
    found = store.get(dialogue)
    if not found:
        raise HTTPException(status_code=404, detail="There is no such talk.")
    return found


def live_or_409(dialogue):
    going = talk.live.get(found_or_404(dialogue)["id"])
    if going is None:
        raise HTTPException(status_code=409, detail="It is over.")
    return going


def himself(caller):
    if not devices.his(caller):
        raise HTTPException(status_code=403, detail="Do this on a paired device.")


@router.get("/v1/dialogues")
def dialogues(kind: str = "", limit: int = 30, caller: dict = Depends(require_token)):
    return for_desk(caller, {"dialogues": [{**each, "live": each["id"] in talk.live} for each in store.listed(kind, max(1, min(limit, 100)))]})


@router.get("/v1/dialogues/live")
def live(caller: dict = Depends(require_token)):
    found = [shown(each) for each in map(store.get, list(talk.live)) if each]
    return for_desk(caller, {"dialogues": found})


@router.get("/v1/dialogues/{dialogue}")
def one(dialogue: str, caller: dict = Depends(require_token)):
    return for_desk(caller, shown(found_or_404(dialogue)))


@router.post("/v1/dialogues/{dialogue}/say")
async def say(dialogue: str, body: SayIn, caller: dict = Depends(require_token)):
    """Has Diablo say this to the other one, word for word, once for each client id. It goes out in his name, so only he may."""
    himself(caller)
    live_or_409(dialogue).give(" ".join(body.text.split()), body.client_id)
    return {"ok": True}


@router.post("/v1/dialogues/{dialogue}/hang-up")
async def hang_up(dialogue: str, caller: dict = Depends(require_token)):
    """Ends it at once. Anybody who may call the hub may, since it only stops something."""
    await live_or_409(dialogue).stop()
    return {"ok": True}


@router.delete("/v1/dialogues/{dialogue}/words")
def forget(dialogue: str, caller: dict = Depends(require_token)):
    himself(caller)
    if found_or_404(dialogue)["id"] in talk.live:
        raise HTTPException(status_code=409, detail="It is still going on.")
    store.forget(dialogue)
    return {"ok": True}
