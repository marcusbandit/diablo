"""A line he typed into a field that is not the chat, such as the meal log, when it turns out to be meant for an assistant.

The part that read it raises ForChat, and the route that took it answers with "chat" (docs/api.md, "Words that go on as a
chat"). Two ways from there, and one of them always holds:

    the client sends it    it said "chats", so it can: it gets the line back and sends it like any line he types there, with
                           its own outbox, live words and reading aloud. An app does this.
    the hub sends it       the line goes into the queue (hub/lineup.py) under the client's own id, so a retry is the same
                           line, and into the main conversation, since such a client shows no talk in the room he typed it
                           in. A desktop card does this, and an app from before "chats".

The answer to a line that was typed at the desk is also said there, by the rules of every line the hub says at his desk
(hub/deskbox.py, hub/gatekeeper.py): not on a locked screen, with guests over, on a stream or in a call. When it cannot be
said, his phone gets it as a notification. It stands in the chat either way.
"""

import asyncio
import contextvars
import logging
import uuid

import anyio.from_thread
from fastapi import HTTPException

from . import db, deskbox, gatekeeper, lineup, personas, sections, sumup

logger = logging.getLogger(__name__)

KIND = "chat"
DESK = "desktop"
# A device that names no source of its own is his phone: no other client with a token of its own has such a field.
PHONE = "phone"
SAY_CHARS = 600
PING_CHARS = 400
LINES = {"down": "Nothing was logged. Send that in the chat instead.",
         "failed": "That did not get an answer. Send it again in the chat."}

_answers = set()
# Set while the turn of a line from the desk runs: the hub says its answer there, so the brain writes it for the ear.
# No client can ask for this.
at_desk = contextvars.ContextVar("passed_on_at_desk", default=False)


class ForChat(Exception):
    """His words, who they are for, and where he typed them. sends: the client sends them itself."""

    def __init__(self, text, *, persona, section, where, source="", client_id=None, sends=False):
        super().__init__("this is a line for the chat")
        self.text, self.persona, self.section, self.where = text, persona, section, where
        self.at_desk = source == DESK
        self.client_id, self.sends = client_id, sends


def take(line, caller):
    """Sends the line on, unless the client does, and gives what the client is told of it. For a route that runs in a worker thread."""
    told = {"text": line.text, "section": line.section if line.sends else sections.MAIN_ID, "agent": line.persona, "where": line.where, "sent": not line.sends}
    if line.sends:
        return told
    if lineup.elsewhere():
        raise HTTPException(status_code=503, detail=LINES["down"])
    client_id = line.client_id or f"passed-{uuid.uuid4().hex}"
    body = {"text": line.text, "client_id": client_id, "section": told["section"], "agent": line.persona, "where": line.where,
            "source": DESK if line.at_desk else PHONE, "input": "typed", **({"aloud": True, "at_desk": True} if line.at_desk else {})}
    try:
        anyio.from_thread.run_sync(lineup.add, body, caller)
    except lineup.Problem as problem:
        raise HTTPException(status_code=problem.status, detail=problem.detail)
    return {**told, "client_id": client_id}


def taken(client_id):
    """Whether the hub sent a line on under this id before: a retry after a lost answer is that line again, whatever
    the model makes of it now."""
    return bool(client_id) and (lineup.get(client_id) is not None or db.by_client_id(client_id, sections.MAIN_ID)[0] is not None)


def answer_soon(out):
    """Says the answer to a line typed at the desk, without holding up the lines that wait behind it."""
    task = asyncio.get_running_loop().create_task(answer(out))
    _answers.add(task)
    task.add_done_callback(_answers.discard)


async def answer(out):
    """Says it at his desk, else to his phone. Which of them took it: "desk", "phone" or "". One he stopped says
    nothing, and one that broke off only tells his phone."""
    out = out or {}
    if out.get("stopped"):
        return ""
    text = LINES["failed"] if out.get("failed") else sumup.tidy(out.get("reply"))
    if not text:
        return ""
    persona = personas.of(out.get("persona"))
    try:
        if out.get("failed"):
            await notify(text, persona)
            return "phone"
        why = await asyncio.to_thread(cannot_say)
        if not why:
            line = text
            if len(line) > SAY_CHARS:
                line = (await sumup.sum_up(out["reply"], persona=persona))["say"] or line[:SAY_CHARS]
            said = await asyncio.to_thread(gatekeeper.speak, line, KIND, persona=persona, anew=True)
            if said.get("ok"):
                return "desk"
            why = said.get("why")
        logger.info("the answer to a passed on line was not said at the desk: %s", why)
        await notify(text, persona)
        return "phone"
    except Exception:
        logger.exception("the answer to a passed on line reached him only in the chat")
        return ""


async def notify(text, persona):
    await gatekeeper.ping({"op": "notify", "title": personas.name(persona), "text": text[:PING_CHARS], "label": KIND}, KIND)


def cannot_say():
    """Why the answer may not be said at his desk, or ""."""
    why = deskbox.shut()
    if why:
        return why
    call = deskbox.call(["probe"]).get("call")
    return f"he is in a call ({call})" if call else ""
