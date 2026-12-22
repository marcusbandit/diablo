"""The routes of the artifacts (hub/parts/artifacts/artifacts.py, docs/api.md). The app reads and changes them here, and the
brain's tools come in through /v1/artifacts/tool, because they run in a process of their own and the apps
should hear of a change at once."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, StrictBool

from ... import streamer
from . import artifacts, media, page as pages
from ...web import for_desk, require_token
from . import tool as tools

router = APIRouter()
PIECE = 5000


class ToolIn(BaseModel):
    name: str
    arguments: dict = {}
    conv: str = "main"
    turn: str = ""
    persona: str = ""


class ChangeIn(BaseModel):
    title: Optional[str] = None
    pinned: Optional[StrictBool] = None
    deleted: Optional[StrictBool] = None


class RestoreIn(BaseModel):
    version: int
    base_version: Optional[int] = None


class TakeIn(BaseModel):
    artifact: dict


def streamed(caller):
    probe = []
    return for_desk(caller, probe) is not probe


def unshown(found):
    """A picture made from a photo of his, without the file that shows it."""
    return {name: value for name, value in found.items() if name not in ("file", "media_type", "poster")}


def scrubbed(caller, found):
    """An artifact as this reader may see it. Scrubbing passes over a very long text and takes minutes on a very
    long line, such as a picture written into a page, so a streamed desk gets the content scrubbed in small pieces of
    whole lines and never sees a line longer than one."""
    if not streamed(caller):
        return found
    if media.spec(found["content"]).get("photo") and found["kind"] in media.KINDS:
        return {**for_desk(caller, unshown(found)), "content": "{}"}
    pieces, size = [], PIECE
    for line in found["content"].splitlines(keepends=True):
        if len(line) > PIECE:
            line = streamer.HIDDEN + "\n"
        if size + len(line) > PIECE:
            pieces.append([])
            size = 0
        pieces[-1].append(line)
        size += len(line)
    shown = for_desk(caller, {**found, "content": ["".join(piece) for piece in pieces]})
    return {**shown, "content": "".join(shown["content"])}


def _tried(work, *args, **kwargs):
    try:
        return work(*args, **kwargs)
    except artifacts.ArtifactProblem as problem:
        raise HTTPException(status_code=problem.status, detail=str(problem))


@router.get("/v1/artifacts")
def listing(q: str = "", deleted: bool = False, kind: str = "", limit: int = Query(500, ge=1, le=5000), caller: dict = Depends(require_token)):
    found = artifacts.listing(q[:200], deleted, limit + 1, kind)
    shown = found[:limit]
    if streamed(caller):
        shown = [unshown(one) if one.get("photo") else one for one in shown]
    return for_desk(caller, {"artifacts": shown, "more": len(found) > limit})


@router.post("/v1/artifacts/tool")
def tool(body: ToolIn, _: dict = Depends(require_token)):
    if body.name not in tools.TOOL_NAMES:
        raise HTTPException(status_code=404, detail="no such tool")
    return {"text": tools.call(body.name, body.arguments, body.conv, body.turn, body.persona)}


@router.post("/v1/artifacts/take")
def take(body: TakeIn, _: dict = Depends(require_token)):
    """From a standby that is handing over (hub/parts/standby/standby.py)."""
    numbers = _tried(artifacts.take, body.artifact)
    tools.announce(artifacts.get(body.artifact["id"]))
    return {"id": body.artifact["id"], "versions": numbers}


@router.get("/v1/artifacts/{artifact_id}")
def one(artifact_id: str, version: Optional[int] = None, caller: dict = Depends(require_token)):
    return scrubbed(caller, _tried(artifacts.get, artifact_id, version))


@router.get("/v1/artifacts/{artifact_id}/page")
def page(artifact_id: str, version: Optional[int] = None, caller: dict = Depends(require_token)):
    """An artifact as a page ready to draw in the desktop's central card (page.shown). `page` is empty when there is nothing to show."""
    found = scrubbed(caller, _tried(artifacts.get, artifact_id, version))
    if found["deleted"]:
        raise HTTPException(status_code=404, detail="that artifact is deleted")
    return {**{name: found[name] for name in ("id", "title", "kind", "version", "shown")}, "page": pages.shown(found["kind"], found["title"], found["content"])}


@router.patch("/v1/artifacts/{artifact_id}")
def change(artifact_id: str, body: ChangeIn, caller: dict = Depends(require_token)):
    found = _tried(artifacts.change, artifact_id, body.title, body.pinned, body.deleted)
    tools.announce(found)
    return for_desk(caller, artifacts.public(found))


@router.post("/v1/artifacts/{artifact_id}/restore")
def restore(artifact_id: str, body: RestoreIn, caller: dict = Depends(require_token)):
    found = _tried(artifacts.restore, artifact_id, body.version, body.base_version, by="owner")
    tools.announce(found)
    return for_desk(caller, artifacts.public(found))
