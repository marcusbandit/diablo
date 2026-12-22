"""The pictures in chat, for the people index on the photo box."""

from fastapi import APIRouter, Depends, HTTPException

from ... import db, files
from ...web import require_token

router = APIRouter()


@router.get("/v1/people/chat-images")
def people_chat_images(since: float = 0.0, caller: dict = Depends(require_token)):
    """The pictures he sent in chat since a time, for the people index on the photo box (docs/people.md).
    Machines only: a paired phone or browser never lists the store."""
    if not (caller or {}).get("master"):
        raise HTTPException(status_code=403, detail="machines only")
    return {"images": files.sent_images(db.attached_since(since))}
