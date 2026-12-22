"""What is on his screen, what Diablo starts by himself, and interviews by other agents."""

import asyncio
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError

from ... import agent, db, parts, sections
from . import choices, interview, onscreen, proactive, textplace
from ...events import publish
from ...web import for_desk, require_token

router = APIRouter()

SCREEN_BLOCKS, SCREEN_CODE = 8, 8000
SCREEN_SECTIONS, SCREEN_ITEMS = 16, 160


class ScreenIn(BaseModel):
    title: str = ""
    big: str = ""
    lines: list[str] = []
    html: str = ""
    sections: list = []
    code: list = []
    color: str = ""
    size: str = "small"
    ttl: float = 0
    item: dict = {}


class ScreenOpenIn(BaseModel):
    page: str = "settings"


class MarksIn(BaseModel):
    show: str = ""
    n: int = 0
    count: int = 1
    say: str = ""
    marks: list = []
    wait: str = ""
    caption: bool = False
    lazy: bool = False
    keep: bool = False
    linger: float = 0
    clear: bool = False
    item: dict = {}


class ScreenItemIn(BaseModel):
    action: str = "show"
    seconds: float = 0
    beats: list = []
    card: dict = {}
    source: dict | list | None = None
    title: str = ""


class IndicatorIn(BaseModel):
    on: bool = False


class DockIn(BaseModel):
    mode: str | None = None
    anchor: str | None = None
    x: float | None = None
    y: float | None = None


class TextPlaceIn(BaseModel):
    mode: str | None = None
    corner: str | None = None


class InterviewSave(BaseModel):
    path: str
    heading: str = ""


class InterviewNotify(BaseModel):
    thread_id: str
    environment: str


class InterviewIn(BaseModel):
    questions: list[str]
    title: str = ""
    context: str = ""
    client_id: str = ""
    save: Optional[InterviewSave] = None
    notify: Optional[InterviewNotify] = None
    model_config = {"populate_by_name": True}
    sender: str = Field(default="", alias="from")


class InterviewAnswerIn(BaseModel):
    text: str = ""
    skip: bool = False
    source: str = "fleet"
    client_id: Optional[str] = None


@router.post("/v1/interviews")
def interview_create(body: InterviewIn):
    """Questions another agent wants the owner to answer aloud; Diablo asks them at his desk."""
    data = body.model_dump(by_alias=True, exclude_none=True)
    try:
        item = interview.create(data)
    except interview.Problem as problem:
        raise HTTPException(status_code=problem.status, detail=problem.detail)
    return interview.public(item)


@router.get("/v1/interviews")
def interview_list():
    return {"interviews": interview.listed()}


@router.get("/v1/interviews/{interview_id}")
def interview_get(interview_id: str):
    found = interview.get(interview_id)
    if found is None:
        raise HTTPException(status_code=404, detail="no such interview")
    return found


@router.post("/v1/interviews/{interview_id}/answer")
async def interview_answer(interview_id: str, body: InterviewAnswerIn):
    """An answer to the current question typed in an app instead of said aloud."""
    if not body.skip and not body.text.strip():
        raise HTTPException(status_code=400, detail="empty text")
    if body.client_id is not None:
        _, answered = db.by_client_id(body.client_id, sections.MAIN_ID)
        if answered is not None and (answered["meta"] or {}).get("interview") == interview_id:
            return {"reply": answered["text"], "backend": interview.KIND, "id": answered["id"],
                    "section": sections.MAIN_ID, "objects": [], "threads": [], "interview": interview_id}
    try:
        found = await asyncio.to_thread(interview.answer_by_id, interview_id, body.text.strip(), body.skip)
    except interview.Problem as problem:
        raise HTTPException(status_code=problem.status, detail=problem.detail)
    section = sections.live(sections.MAIN_ID)
    return await interview.turn(body.text.strip() or "skip", body.source, section, body.client_id, found)


@router.post("/v1/interviews/{interview_id}/cancel")
async def interview_cancel(interview_id: str):
    try:
        item = await asyncio.to_thread(interview.cancel, interview_id)
    except interview.Problem as problem:
        raise HTTPException(status_code=problem.status, detail=problem.detail)
    await interview.finish(item["id"])
    return interview.get(item["id"])


class ProactiveIn(BaseModel):
    enabled: Optional[bool] = None
    quiet_min: Optional[int] = None
    mail: Optional[bool] = None
    mail_spoken: Optional[bool] = None
    checkins: Optional[dict] = None
    bedtime: Optional[bool] = None
    asks: Optional[bool] = None


@router.get("/v1/proactive")
def proactive_view():
    """The proactive offers' settings and why the last look at the desk did not offer."""
    return proactive.view()


@router.post("/v1/proactive")
def proactive_change(body: ProactiveIn):
    """Turns the proactive offers on or off, sets how long the desk stays quiet before one, or turns the new
    mail announcements, all of them or only the spoken ones, on or off."""
    return proactive.change(body.enabled, body.quiet_min, body.mail, body.mail_spoken, body.checkins, body.bedtime, body.asks)


@router.post("/v1/screen")
async def screen(body: ScreenIn, caller: dict = Depends(require_token)):
    """Shows something on the owner's desktop, beside Diablo's orb: a small card, or the central
    card for size "large". It goes out as a `screen` event; presence/busy.py on the desktop
    writes it where the orb reads it. No desktop listening means nobody sees it."""
    if not caller.get("master"):
        raise HTTPException(status_code=403, detail="only the hub token may show things on screen")
    card = screen_card(body)
    if isinstance(card, str):
        raise HTTPException(status_code=400, detail=card)
    if isinstance(body.item, dict) and isinstance(body.item.get("source"), dict):
        card["item"] = {"source": body.item["source"]}
    publish({"kind": "screen", "card": card, "size": card.pop("size")})
    return {"ok": True, "id": card["id"], "item": (card.get("item") or {}).get("id")}


SCREEN_PAGES = ("settings", "voice", "history", "tasks")


@router.post("/v1/screen/open")
async def screen_open(body: ScreenOpenIn, caller: dict = Depends(require_token)):
    """Opens the central card on the owner's desktop at one of its pages: "settings", the Settings
    tab from the top, "voice", Settings at Your voice where he teaches him his voice, "history",
    everything said between them, or "tasks", every task card with the ones waiting on him first. It goes
    out as a `screen` event with `open`, which presence/busy.py writes into panel.json."""
    if not caller.get("master"):
        raise HTTPException(status_code=403, detail="only the hub token may open things on screen")
    if body.page not in SCREEN_PAGES:
        raise HTTPException(status_code=400, detail=f"page is one of {', '.join(SCREEN_PAGES)}")
    publish({"kind": "screen", "open": body.page})
    return {"ok": True, "page": body.page}


@router.post("/v1/screen/marks")
async def screen_marks(body: MarksIn, caller: dict = Depends(require_token)):
    """One beat of marks over the owner's real screen (hub/parts/desktop/pointing.py), or clear to take them all
    down. It goes out as a `screen` event with `marks`, which presence/busy.py writes into
    marks.json for the overlay."""
    if not caller.get("master"):
        raise HTTPException(status_code=403, detail="only the hub token may mark the screen")
    from . import pointing

    marks = pointing.clean_payload(body.model_dump())
    if isinstance(marks, str):
        raise HTTPException(status_code=400, detail=marks)
    meta = body.item if isinstance(body.item, dict) else {}
    if not marks.get("clear") and meta:
        marks["item"] = {key: meta[key] for key in ("kind", "title", "source") if meta.get(key) is not None}
        marks["item"]["title"] = str(marks["item"].get("title") or "")[:onscreen.TITLE_CHARS]
    choices.replaced(marks.get("show") or "")
    publish({"kind": "screen", "marks": marks})
    return {"ok": True, "marks": len(marks.get("marks") or []), "item": (marks.get("item") or {}).get("id")}


@router.get("/v1/screen/items")
def screen_items(history: bool = False, limit: int = 20, full: bool = False, caller: dict = Depends(require_token)):
    """What Diablo has up on the desktop now, newest first (hub/parts/desktop/onscreen.py); with history, the
    newest `limit` things he drew whether up or not; with full, what is up with every payload, as
    the `onscreen` event carries it. `indicator` is whether the desktop labels them."""
    if full:
        return for_desk(caller, onscreen.listing())
    return for_desk(caller, {"indicator": onscreen.indicator(), "dock": onscreen.dock(), "text": textplace.get(),
                             "items": onscreen.items(history, max(1, min(limit, 100)))})


@router.get("/v1/screen/items/{item_id}")
def screen_item(item_id: int, caller: dict = Depends(require_token)):
    """One thing he drew in full: the beats or the card that draw it again, and what it was made from."""
    item = onscreen.get(item_id)
    if item is None:
        raise HTTPException(status_code=404, detail=f"nothing numbered {item_id} has been on screen")
    return for_desk(caller, item)


@router.post("/v1/screen/items/{item_id}")
def screen_item_change(item_id: int, body: ScreenItemIn, caller: dict = Depends(require_token)):
    """show draws it again, hide takes it down and keeps it, edit swaps its drawing (beats, cleaned
    like /v1/screen/marks) or its card (cleaned like /v1/screen) and draws it again."""
    from . import pointing

    if not caller.get("master"):
        raise HTTPException(status_code=403, detail="only the hub token may change what is on screen")
    try:
        if body.action == "show":
            return onscreen.show(item_id, body.seconds)
        if body.action == "hide":
            hidden = onscreen.hide(item_id)
            open_id = parts.ask("card question", (onscreen.get(item_id) or {}).get("show"))
            return dict(hidden, open_question=open_id) if open_id else hidden
        if body.action != "edit":
            raise HTTPException(status_code=400, detail="action is show, hide or edit")
        beats, card, size = None, None, None
        if body.beats:
            beats = [pointing.clean_payload({**beat, "show": "edit"}) for beat in body.beats if isinstance(beat, dict)]
            refused = next((b for b in beats if isinstance(b, str)), None)
            if refused or not beats:
                raise HTTPException(status_code=400, detail=refused or "give the new drawing")
        elif body.card:
            try:
                given = ScreenIn(**{k: v for k, v in body.card.items() if k in ScreenIn.model_fields and k != "item"})
            except ValidationError as error:
                raise HTTPException(status_code=400, detail=f"the card is not valid: {error.errors()[0].get('msg', 'bad field')}")
            card = screen_card(given)
            if isinstance(card, str):
                raise HTTPException(status_code=400, detail=card)
            size = card.pop("size", None)
            if "size" not in body.card and not card.get("sections"):
                size = None
        return onscreen.edit(item_id, beats, card, body.source, body.title, body.seconds, size=size)
    except onscreen.Problem as problem:
        raise HTTPException(status_code=problem.status, detail=problem.detail)


@router.post("/v1/screen/clear")
def screen_clear(caller: dict = Depends(require_token)):
    """Everything he has up on the desktop comes down; it stays in the history."""
    if not caller.get("master"):
        raise HTTPException(status_code=403, detail="only the hub token may change what is on screen")
    hidden = onscreen.clear()
    open_ids = [parts.ask("card question", (onscreen.get(item_id) or {}).get("show")) for item_id in hidden]
    return {"ok": True, "hidden": hidden, "open_questions": [open_id for open_id in open_ids if open_id]}


@router.post("/v1/screen/indicator")
def screen_indicator(body: IndicatorIn):
    """Turns on or off the labels the desktop puts on everything he drew."""
    return {"indicator": onscreen.set_indicator(body.on)}


@router.post("/v1/screen/dock")
def screen_dock(body: DockIn):
    """Follows the cursor or docks the orb and its cards in one spot (mode follow or dock), at a named
    anchor or at x and y across the room the desktop has. The desktop keeps which monitor."""
    try:
        return onscreen.set_dock(body.mode, body.anchor, body.x, body.y)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


@router.post("/v1/screen/text")
def screen_text(body: TextPlaceIn):
    """Puts his status and replies beside the orb (mode beside) or in one fixed panel at the top of the
    screen (mode panel), in the corner top-left, top or top-right. A corner alone turns the panel on."""
    try:
        return onscreen.set_text(body.mode, body.corner)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))


def screen_card(body):
    """The card as the desktop gets it, or the reason it cannot be shown."""
    import uuid

    size = body.size if body.size in ("small", "large") else "small"
    lines = [str(line)[:600] for line in body.lines if str(line).strip()][:12]
    html = body.html or ""
    if html and len(html.encode("utf-8")) > agent.HTML_LIMIT:
        return f"the page is over {agent.HTML_LIMIT // 1024} KB"
    sections = screen_sections(body.sections)
    if sections and html.strip():
        return "give sections or html, not both: a list goes in sections"
    code = screen_code(body.code)
    if isinstance(code, str):
        return code
    if code and (sections or html.strip()):
        return "give code on its own, without sections or html"
    if not (body.title.strip() or body.big.strip() or lines or html.strip() or sections or code):
        return "nothing to show: give a title, a big figure, lines, code, sections or html"
    ttl = body.ttl if body.ttl > 0 else (300.0 if code else 60.0 if html or sections else max(10.0, min(60.0, 6 + sum(len(x) for x in lines) / 14)))
    card = {"id": uuid.uuid4().hex[:10], "kind": "shown", "title": body.title.strip()[:60], "big": body.big.strip()[:24],
            "lines": lines, "html": html, "ttl": min(ttl, 3600.0), "size": size}
    if screen_color(body.color):
        card["color"] = screen_color(body.color)
    if sections:
        card["sections"] = sections
        card["size"] = "large"
    if code:
        card["code"] = code
        if sum(len(block["code"]) for block in code) > 400 or sum(block["code"].count("\n") + 1 for block in code) > 10:
            card["size"] = "large"
    return card


# Letters and marks that draw nothing, beside the control, format and space characters.
BLANKS = set("\u034f\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0") | {chr(n) for n in (*range(0xFE00, 0xFE10), *range(0xE0100, 0xE01F0))}
SHELLS = ("sh", "bash", "zsh", "shell")


def screen_code(raw):
    """Code blocks as the cards draw them, [{language, code, cwd, run}], or why they cannot be shown.
    Code is never shortened or cleaned up: what he reads is what runs, so a block that
    is too long, or a command with characters he could not see, is refused."""
    import unicodedata

    if len(raw) > SCREEN_BLOCKS:
        return f"at most {SCREEN_BLOCKS} code blocks"
    blocks = []
    for given in raw:
        if not isinstance(given, dict) or not isinstance(given.get("code"), str) or not given["code"].strip():
            return "each code block is {language, code, cwd, run} with the code as text"
        code = given["code"].replace("\r\n", "\n").strip("\n")
        run = given.get("run") is True
        language = str(given.get("language") or ("bash" if run else "")).strip().lower()[:20]
        cwd = str(given.get("cwd") or "").strip() if run else ""
        if len(code) > SCREEN_CODE:
            return f"a code block is over {SCREEN_CODE} characters"
        if run and language not in SHELLS:
            return f"only shell code can run: language is one of {', '.join(SHELLS)}"
        if run and any(ch in BLANKS or (ch not in " \n\t" and unicodedata.category(ch)[0] in "CZ") for ch in code + cwd):
            return "a command to run has invisible or control characters in it; write it in plain text"
        if cwd and not cwd.startswith(("/", "~/")) and cwd != "~":
            return "cwd is an absolute folder on his desktop, or one starting with ~/"
        blocks.append({"language": language, "code": code, "cwd": cwd, "run": run})
    return blocks


def screen_color(name):
    """The accent asked for, or "" for one the desktop does not have; it then picks its own."""
    name = str(name or "").strip().lower()
    return name if name in onscreen.COLORS else ""


def screen_sections(raw):
    """A list's sections as the central card draws them, [{title, items: [{text, done}], color?}]: an
    item may come as plain text, empty ones are dropped, and the whole list stops at SCREEN_ITEMS."""
    sections, left = [], SCREEN_ITEMS
    for section in raw[:SCREEN_SECTIONS] if isinstance(raw, list) else []:
        if not isinstance(section, dict) or left <= 0:
            continue
        items, given = [], section.get("items")
        if isinstance(given, str):
            given = [given]
        for item in given if isinstance(given, list) else []:
            if isinstance(item, dict):
                text, done = item.get("text"), bool(item.get("done"))
            else:
                text, done = item, False
            text = " ".join(("" if text is None else str(text)).split())[:200]
            if text and len(items) < left:
                items.append({"text": text, "done": done})
        if items:
            sections.append({"title": " ".join(str(section.get("title") or "").split())[:60], "items": items})
            if screen_color(section.get("color")):
                sections[-1]["color"] = screen_color(section.get("color"))
            left -= len(items)
    return sections
