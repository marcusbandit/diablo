"""The routes of the Skills page (hub/skillbook.py, docs/api.md)."""

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, StrictBool

from ... import devices, skillbook
from ...events import publish
from ...web import for_desk, require_token, small_json
from . import packs
from .words import REFUSED

router = APIRouter()
transport = None
STATUS = {"missing": 404, "taken": 409, "changed": 409, "shipped": 409, "device": 403, "late": 409}


class SkillIn(BaseModel):
    description: str
    steps: str


class NewSkillIn(SkillIn):
    name: str


class EditIn(SkillIn):
    stamp: str


class SwitchIn(BaseModel):
    on: StrictBool


class InstallIn(BaseModel):
    id: str
    names: list[str]


def tried(work, *args, **kwargs):
    try:
        return work(*args, **kwargs)
    except skillbook.SkillProblem as problem:
        raise HTTPException(status_code=STATUS.get(problem.code, 400), detail=REFUSED.get(problem.code) or str(problem))


def refuse(code):
    raise HTTPException(status_code=STATUS.get(code, 400), detail=REFUSED[code])


def hidden(caller, row):
    """Whether the name itself holds something private. Such a skill is not shown to a desk on stream at all."""
    words = skillbook.title(row["name"])
    return for_desk(caller, words) != words or for_desk(caller, row["name"]) != row["name"]


def everything(caller):
    found = {"skills": skillbook.listing(off=True), "forgotten": skillbook.forgotten()}
    return for_desk(caller, {kind: [row for row in rows if not hidden(caller, row)] for kind, rows in found.items()})


def changed(caller):
    publish({"kind": "skills"})
    return everything(caller)


def found(name):
    """(the listed row, the text) of one skill."""
    row = next((row for row in skillbook.listing(off=True) if row["name"] == name), None)
    try:
        return row, (skillbook.place(name) / "SKILL.md").read_text() if row else ""
    except OSError:
        return None, ""


@router.get("/v1/skills")
def listing(caller: dict = Depends(require_token)):
    return everything(caller)


@router.get("/v1/skills/{name}")
def one(name: str, caller: dict = Depends(require_token)):
    """A skill in full. A desk that is on stream gets it scrubbed and with no stamp, so what it shows is never saved."""
    row, text = found(name)
    if row is None or hidden(caller, row):
        refuse("missing")
    description, steps = skillbook.halves(text)
    whole = {**row, "description": description, "steps": steps, "files": skillbook.pack_of(skillbook.place(name)).get("files") or []}
    shown = for_desk(caller, whole)
    return {**shown, "stamp": skillbook.stamp(text) if shown is whole else ""}


@router.post("/v1/skills")
def write(body: NewSkillIn, caller: dict = Depends(require_token)):
    tried(skillbook.save, body.name, body.description, body.steps, was="")
    return changed(caller)


@router.put("/v1/skills/{name}")
def edit(name: str, body: EditIn, caller: dict = Depends(require_token)):
    if found(name)[0] is None:
        refuse("missing")
    tried(skillbook.save, name, body.description, body.steps, was=body.stamp or "scrubbed")
    return changed(caller)


@router.patch("/v1/skills/{name}")
def switch(name: str, body: SwitchIn, caller: dict = Depends(require_token)):
    tried(skillbook.switch, name, body.on)
    return changed(caller)


@router.delete("/v1/skills/{name}")
def forget(name: str, caller: dict = Depends(require_token)):
    tried(skillbook.forget, name)
    return changed(caller)


def his(caller):
    """Only a device that counts as his may let a stranger's skill in. The hub's token, which his brain can reach, may not, nor a device he
    has not approved."""
    if not devices.his(caller):
        refuse("device")


def looked(body):
    """The look at a link, or at the files he picked."""
    picked = body.get("files") if isinstance(body, dict) else None
    if isinstance(picked, list) and picked and all(isinstance(each, dict) and isinstance(each.get("path"), str) and isinstance(each.get("data"), str | None) for each in picked):
        return packs.look("", *packs.from_upload(picked))
    if isinstance(body, dict) and isinstance(body.get("link"), str) and 0 < len(body["link"]) <= 2000:
        return packs.look(*packs.from_link(body["link"], transport))
    refuse("no_skill")


@router.post("/v1/skills/look")
async def look(request: Request, caller: dict = Depends(require_token)):
    """Takes skills in from a link or a folder and shows what they are. Nothing is kept. A desk on stream that would see other
    words than the skill has gets no id, so he installs nothing he was not shown."""
    his(caller)
    body = await small_json(request, packs.UPLOAD_BYTES, "a skill")
    found = await run_in_threadpool(tried, looked, body)
    for skill in found["skills"]:
        skill["problem"] = REFUSED.get(skill["problem"], skill["problem"])
    shown = for_desk(caller, found)
    return shown if shown == found else {**shown, "id": ""}


@router.post("/v1/skills/install")
def install(body: InstallIn, caller: dict = Depends(require_token)):
    """His yes to skills of a look, kept just as it showed them."""
    his(caller)
    tried(packs.install, body.id, body.names)
    return changed(caller)


@router.post("/v1/skills/{name}/restore")
def bring_back(name: str, caller: dict = Depends(require_token)):
    tried(skillbook.bring_back, name)
    return changed(caller)
