"""The routes of the artifacts (hub/artifacts.py, docs/api.md). The app reads and changes them here, and the
brain's tools come in through /v1/artifacts/tool, because they run in a process of their own and the apps
should hear of a change at once."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StrictBool

from . import artifacts, streamer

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


def scrubbed(for_desk, caller, found):
    """An artifact as this reader may see it. Scrubbing passes over a very long text and takes minutes on a very
    long line, such as a picture written into a page, so a streamed desk gets the content scrubbed in small pieces of
    whole lines and never sees a line longer than one."""
    probe = []
    if for_desk(caller, probe) is probe:
        return found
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


def router(require_token, for_desk):
    """The routes, behind the hub's own token check. for_desk scrubs what a streamed desk would show."""
    routes = APIRouter(prefix="/v1/artifacts")

    @routes.get("")
    def listing(q: str = "", deleted: bool = False, caller: dict = Depends(require_token)):
        return for_desk(caller, {"artifacts": artifacts.listing(q[:200], deleted)})

    @routes.post("/tool")
    def tool(body: ToolIn, _: dict = Depends(require_token)):
        if body.name not in artifacts.TOOL_NAMES:
            raise HTTPException(status_code=404, detail="no such tool")
        return {"text": artifacts.call(body.name, body.arguments, body.conv, body.turn, body.persona)}

    @routes.post("/take")
    def take(body: TakeIn, _: dict = Depends(require_token)):
        """From a standby that is handing over (hub/standby.py)."""
        numbers = _tried(artifacts.take, body.artifact)
        artifacts.announce(artifacts.get(body.artifact["id"]))
        return {"id": body.artifact["id"], "versions": numbers}

    @routes.get("/{artifact_id}")
    def one(artifact_id: str, version: Optional[int] = None, caller: dict = Depends(require_token)):
        return scrubbed(for_desk, caller, _tried(artifacts.get, artifact_id, version))

    @routes.patch("/{artifact_id}")
    def change(artifact_id: str, body: ChangeIn, caller: dict = Depends(require_token)):
        found = _tried(artifacts.change, artifact_id, body.title, body.pinned, body.deleted)
        artifacts.announce(found)
        return for_desk(caller, artifacts.public(found))

    @routes.post("/{artifact_id}/restore")
    def restore(artifact_id: str, body: RestoreIn, caller: dict = Depends(require_token)):
        found = _tried(artifacts.restore, artifact_id, body.version, body.base_version, by="owner")
        artifacts.announce(found)
        return for_desk(caller, artifacts.public(found))

    return routes
