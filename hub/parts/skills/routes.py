"""The routes of the Skills page (hub/skillbook.py, docs/api.md)."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StrictBool

from ... import skillbook
from ...events import publish
from ...web import for_desk, require_token
from .words import REFUSED

router = APIRouter()
STATUS = {"missing": 404, "taken": 409, "changed": 409, "shipped": 409}


class SkillIn(BaseModel):
    description: str
    steps: str


class NewSkillIn(SkillIn):
    name: str


class EditIn(SkillIn):
    stamp: str


class SwitchIn(BaseModel):
    on: StrictBool


def tried(work, *args, **kwargs):
    try:
        return work(*args, **kwargs)
    except skillbook.SkillProblem as problem:
        raise HTTPException(status_code=STATUS.get(problem.code, 400), detail=REFUSED.get(problem.code) or str(problem))


def refuse(code):
    raise HTTPException(status_code=STATUS[code], detail=REFUSED[code])


def everything():
    return {"skills": skillbook.listing(off=True), "forgotten": skillbook.forgotten()}


def changed(caller):
    publish({"kind": "skills"})
    return for_desk(caller, everything())


def found(name):
    """(the listed row, the text) of one skill."""
    row = next((row for row in skillbook.listing(off=True) if row["name"] == name), None)
    try:
        return row, (skillbook.place(name) / "SKILL.md").read_text() if row else ""
    except OSError:
        return None, ""


@router.get("/v1/skills")
def listing(caller: dict = Depends(require_token)):
    return for_desk(caller, everything())


@router.get("/v1/skills/{name}")
def one(name: str, caller: dict = Depends(require_token)):
    """A skill in full. A desk that is on stream gets it scrubbed and with no stamp, so what it shows is never saved."""
    row, text = found(name)
    if row is None:
        refuse("missing")
    description, steps = skillbook.halves(text)
    whole = {**row, "description": description, "steps": steps}
    shown = for_desk(caller, whole)
    return {**shown, "stamp": skillbook.stamp(text) if shown is whole else ""}


@router.post("/v1/skills")
def write(body: NewSkillIn, caller: dict = Depends(require_token)):
    if skillbook.place(tried(skillbook.slug, body.name)).exists():
        refuse("taken")
    tried(skillbook.save, body.name, body.description, body.steps)
    return changed(caller)


@router.put("/v1/skills/{name}")
def edit(name: str, body: EditIn, caller: dict = Depends(require_token)):
    row, text = found(name)
    if row is None:
        refuse("missing")
    if skillbook.stamp(text) != body.stamp:
        refuse("changed")
    tried(skillbook.save, name, body.description, body.steps)
    return changed(caller)


@router.patch("/v1/skills/{name}")
def switch(name: str, body: SwitchIn, caller: dict = Depends(require_token)):
    tried(skillbook.switch, name, body.on)
    return changed(caller)


@router.delete("/v1/skills/{name}")
def forget(name: str, caller: dict = Depends(require_token)):
    tried(skillbook.forget, name)
    return changed(caller)


@router.post("/v1/skills/{name}/restore")
def bring_back(name: str, caller: dict = Depends(require_token)):
    tried(skillbook.bring_back, name)
    return changed(caller)
