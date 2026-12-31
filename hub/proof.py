"""How an app knows it reached his hub before it says who it is or sends anything (docs/api.md, "The hub proves itself").

The app makes up a number and marks it with its key, the hash of its token, or of the long secret a watch pairs with. The hub
keeps those hashes and no token, so it finds whose mark it is and answers with a mark of its own. Neither mark opens anything."""

import hashlib
import hmac
import re

from fastapi import APIRouter, HTTPException, Response

from . import db, devices

PATH = "/v1/proof"
NONCE = re.compile(r"[0-9a-f]{32}")

router = APIRouter()


def mark(key, who, nonce):
    return hmac.new(key.encode(), f"{who} {nonce}".encode(), hashlib.sha256).hexdigest()


def answer(nonce, theirs):
    """The hub's mark on the number for the app whose mark came with it, or None when no key here made that."""
    theirs = str(theirs or "").encode()
    key = next((key for key in (*devices.secret_keys(), *db.proof_keys()) if hmac.compare_digest(mark(key, "app", nonce).encode(), theirs)), None)
    return mark(key, "hub", nonce) if key else None


@router.get(PATH)
def prove(response: Response, nonce: str = "", mark: str = ""):
    response.headers["Cache-Control"] = "no-store"
    if not NONCE.fullmatch(nonce):
        raise HTTPException(status_code=400, detail="nonce is 32 hex digits")
    proof = answer(nonce, mark)
    if proof is None:
        raise HTTPException(status_code=403, detail="unknown mark")
    return {"proof": proof}
