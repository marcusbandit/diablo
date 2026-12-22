"""How he says a word: his recordings from the ears, and the sounds to compare them with."""

from typing import Optional
from urllib.parse import unquote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from . import accent

router = APIRouter()


@router.get("/v1/coach/said")
def coach_said(word: str):
    """How he has said a word over time (hub/parts/accent/accent.py), with the drawing of each."""
    return accent.history(word)


@router.post("/v1/coach/voice")
async def coach_voice(request: Request):
    """The ears' recording of a line he just said in practice, its words percent-encoded in X-Text: a wav, looked at in the
    background and never written down. The answer does not wait for it."""
    try:
        declared = int(request.headers.get("content-length") or 0)
    except ValueError:
        declared = 0
    if not 0 < declared <= accent.MOST_BYTES:
        raise HTTPException(status_code=413 if declared else 411, detail="no recording, or one that is too long")
    data = await request.body()
    if data[:4] != b"RIFF":
        raise HTTPException(status_code=400, detail="not a wav")
    accent.clip(unquote(request.headers.get("x-text") or ""), data)
    return {"ok": True}


def _wav_or_404(sound, what):
    if sound is None:
        raise HTTPException(status_code=404, detail=what)
    return Response(content=sound, media_type="audio/wav", headers={"Cache-Control": "no-store"})


@router.get("/v1/coach/model/{key}")
def coach_model(key: str, mora: Optional[int] = None):
    """The line of a tone said right, a wav, or with mora only that mora of it."""
    if mora is not None:
        return _wav_or_404(accent.model_mora(key, mora), "no such recording, or its morae are not known")
    return _wav_or_404(accent.sound(key), "no such recording")


@router.get("/v1/coach/take/{key}")
def coach_take(key: str, mora: Optional[int] = None):
    """His own try at the line of a tone, a wav kept in memory only until the session ends, or with mora only that mora of it."""
    if mora is not None:
        return _wav_or_404(accent.take_mora(key, mora), "no such take, or its morae are not known")
    return _wav_or_404(accent.take(key), "no such take")
