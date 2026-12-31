"""Language practice, for the ears and the practice page."""

import asyncio
import logging
import time
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from ... import furigana, parts, stt
from . import aloud, cards, coach, daily, green, practice, practice_settings, wordtap
from . import confirmwords

router = APIRouter()
logger = logging.getLogger("diablo.hub.practice")


class PracticeIn(BaseModel):
    text: str = ""
    persona: Optional[str] = None
    item: str = ""
    spoke: bool = False
    heard: list[str] = []
    source: str = "app"
    client_id: Optional[str] = None
    spoken: Optional[dict] = None


@router.get("/v1/coach")
def coach_view():
    """The Japanese practice session: the open question without its answer, and what was said in it."""
    return practice.view()


@router.get("/v1/coach/words")
def coach_words():
    """His Japanese words by colour (hub/parts/practice/green.py), and on how many separate days a green one was right."""
    return {"words": coach.colour_list(), "green_days": green.days_needed(), "said": parts.ask("words said") or {}}


@router.get("/v1/coach/days")
def coach_days(days: int = 30):
    """The days he practised, oldest first, each with what ticked it (hub/parts/practice/daily.py)."""
    return {"days": daily.log(min(max(days, 1), 400)), "today": daily.done() or ""}


@router.get("/v1/coach/examples")
def coach_examples(word: str):
    """The checked example sentences of a word, for its card."""
    return cards.of(word)


@router.get("/v1/coach/say")
def coach_say(text: str, slow: bool = False):
    """A practice word or one of its example sentences as a wav, or slower."""
    try:
        sound = aloud.wav(text, slow)
    except Exception:
        logger.exception("practice could not say a line")
        raise HTTPException(status_code=502, detail="the voice failed") from None
    if sound is None:
        raise HTTPException(status_code=404, detail="practice has no such line")
    return Response(content=sound, media_type="audio/wav", headers={"Cache-Control": "private, max-age=86400"})


class PracticeWordIn(BaseModel):
    word: str = ""
    reading: str = ""
    meaning: str = ""


@router.post("/v1/coach/words/add")
def coach_word_add(body: PracticeWordIn):
    """Puts a word he met in the chat into practice as a new word."""
    try:
        colour = coach.add_word(body.word, body.reading, body.meaning)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    return {"ok": True, "colour": colour}


class PracticeVoidIn(BaseModel):
    word: str = ""
    tries: list[int] = []


@router.post("/v1/coach/void")
def coach_void(body: PracticeVoidIn):
    """Takes back the answers to a question that made no sense, so they count for nothing: the tries named, else the last miss."""
    done = coach.void(body.tries, body.word)
    if not done:
        raise HTTPException(status_code=404, detail="no such answer")
    return {"ok": True, "words": done}


class PracticeSettingsIn(BaseModel):
    language: Optional[str] = None
    level: Optional[int] = None
    length: Optional[int] = None
    kinds: Optional[list[str]] = None
    coach: Optional[bool] = None
    mix: Optional[bool] = None


@router.get("/v1/coach/settings")
def coach_settings():
    """The practice settings with what each may be (hub/parts/practice/practice_settings.py)."""
    return practice_settings.read()


@router.put("/v1/coach/settings")
def coach_settings_put(body: PracticeSettingsIn):
    """Changes any of the practice settings, and answers them all. Turning the coach on starts a session, off ends it."""
    try:
        changes = practice_settings.check(body.model_dump(exclude_none=True))
    except ValueError as error:
        raise HTTPException(status_code=400, detail=f"not a valid {error}") from None
    if practice_settings.write(changes):
        practice.start() if coach.coaching() else practice.stop(say=False)
    return practice_settings.read()


@router.post("/v1/coach/start")
async def coach_start(body: PracticeIn):
    found = await asyncio.to_thread(practice.start, body.persona)
    practice.ready()
    stt.warm()
    return practice.reply_of(found)


@router.post("/v1/coach/stop")
async def coach_stop():
    found = await asyncio.to_thread(practice.stop)
    return practice.reply_of(found) if found else {"reply": "", "coach": None}


@router.post("/v1/coach/answer")
async def coach_answer(body: PracticeIn):
    """An answer given on the practice page. other is true when the line is not practice, so the page
    sends it to the chat instead."""
    if not body.text.strip():
        raise HTTPException(status_code=400, detail="empty text")
    begun = time.monotonic()
    said = confirmwords.strip(body.text.strip()) if body.spoken else body.text.strip()
    found = await practice.take(said, body.source, body.client_id, item_id=body.item, heard=body.heard)
    if found:
        practice.timed(body.spoken, begun, found)
    practice.ready()
    return practice.reply_of(found) if found else {"reply": "", "coach": None, "other": True}


@router.post("/v1/coach/peek")
async def coach_peek(body: PracticeIn):
    """What the ears have heard so far of an answer that needs the model, so it can start on it."""
    return {"started": bool(body.text.strip()) and practice.peek(body.item, body.text.strip(), heard=body.heard)}


@router.get("/v1/coach/ahead")
async def coach_ahead(item: str):
    """What follows a plain right answer to this question, once the tutor has written it: the ears make its audio
    while he thinks. Empty when the question is no longer open."""
    return {"ahead": await practice.ahead(item)}


@router.post("/v1/coach/silence")
async def coach_silence(body: PracticeIn):
    """The ears heard nothing in the question's window, or with spoke, talk but no words in it."""
    found = await asyncio.to_thread(practice.silence, body.item, spoke=body.spoke)
    return practice.reply_of(found) if found else {"reply": "", "coach": None}


class JapaneseTextsIn(BaseModel):
    texts: list[str] = []


@router.post("/v1/japanese/words")
def japanese_word_cuts(body: JapaneseTextsIn):
    """Each text cut into the words he can tap, with their places in UTF-16 code units."""
    if len(body.texts) > furigana.MAX_TEXTS:
        raise HTTPException(status_code=400, detail=f"at most {furigana.MAX_TEXTS} texts")
    if not furigana.available():
        return {"ok": False, "words": [[] for _ in body.texts]}
    return {"ok": True, "words": [wordtap.words(text) for text in body.texts]}


class JapaneseWordIn(BaseModel):
    surface: str = ""
    reading: str = ""
    lemma: str = ""


@router.post("/v1/japanese/word")
def japanese_word_card(body: JapaneseWordIn):
    """The card of the word he tapped: its meaning when one is known and its pitch accent."""
    found = wordtap.card(body.surface, body.reading, body.lemma)
    return dict(found, **cards.beside(found))
