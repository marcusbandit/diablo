"""A line of his that a part can answer at once, with no brain turn: a yes to an offer, "snooze", a new thread.

A part's `replies` name the functions that try (hub/part.py Reply). Each gets the Line and answers with the reply a client
gets, or with None when the line is not for it, and then the next one tries. hub/server.py asks them
before the brain has the turn.
"""

import asyncio
from dataclasses import dataclass

from . import answering, db, deliver, events, lockguard, parts, personas, questions
from .origin import LINE_ORIGIN, with_origin


async def may_answer(question, origin, voice="", text="", choices=None):
    """Whether an answer from this origin counts: a locked desktop or phone only answers harmless questions, and the hub's own
    token none that take a device he paired. voice, text and choices are of a line he said: a yes that costs something
    takes a voice the ears could tell (answering.unknown_voice)."""
    if questions.barred(question) or question and answering.unknown_voice(question, voice, text, choices):
        return False
    if question.get("harmless"):
        return True
    guard = await asyncio.to_thread(lockguard.for_turn, origin)
    return not guard.restricted


@dataclass(kw_only=True)
class Line:
    """body      what the client sent (hub/server.py ChatIn)
    conv       the conversation it goes to
    origin     where it came from, as the lock reads it
    host       the box he said it at
    asked      the question asked aloud it was heard after (hub/answerwindow.py), and quiet when it answers that
    aloud      said out loud, at the desk or into a phone
    picked     the persona he picked in the app or named, and to the one the line goes to, None when neither says
    window     the persona whose question it can answer
    written    when he wrote it, for one that waited in the queue (hub/lineup.py)
    fresh      a new line of his: no tap on a card, no message edited, answered again or replied to
    alone      nothing but its words: fresh, with no file, no artifact open beside it and no other line it goes with
    plain      alone, in the main conversation, said just now"""

    text: str
    source: str
    section: dict
    conv: str
    body: object
    origin: str = ""
    host: str = ""
    asked: object = None
    quiet: bool = False
    aloud: bool = False
    picked: object = None
    to: object = None
    window: object = None
    written: object = None
    fresh: bool = True
    alone: bool = True
    plain: bool = True
    # What the brain is told of this line when nothing answers it at once.
    note: str = ""

    @property
    def own(self):
        """Whether it is Diablo's: said to him, or to nobody in particular."""
        return (self.window or self.picked) in (None, personas.DIABLO)

    async def may_answer(self, question, choices=None):
        voice = getattr(self.body, "voice", None) or ""
        if self.untold(question, choices):
            self.note = answering.voice_note(question)
        return await may_answer(question, self.origin, voice, self.text, choices)

    def untold(self, question, choices=None):
        """Whether it would say yes to this in a voice the ears could not tell."""
        return answering.unknown_voice(question, getattr(self.body, "voice", None) or "", self.text, choices)

    async def settle(self, question, choice, words=""):
        """Answers a card that carries out something (hub/deliver.py) with this line, or None when it cannot."""
        if choice is None or not await self.may_answer(question, [choice]):
            return None
        try:
            return await deliver.answer_action(question, [choice], words, self.source, self.body.client_id, origin=LINE_ORIGIN.get())
        except questions.Problem:
            return None

    def _event(self, **what):
        events.publish({"kind": "turn", "section": self.section["id"], "source": self.source, **what})

    def doing(self, step, tool):
        self._event(state="doing", step=step, tool=tool)

    def store(self, persona, **meta):
        """Files the line itself, and gives back its id."""
        return db.add_message(self.source, "user", self.text, with_origin({
            "section": self.section["id"], "client_id": self.body.client_id, "persona": persona, **meta}))

    def reply(self, text, backend, persona, objects=(), said=None):
        """Files the reply and gives back what the client gets. said is the id of the line when it was filed before."""
        said = self.store(persona) if said is None else said
        objects = list(objects)
        reply_id = db.add_message(self.source, "assistant", text, {
            "section": self.section["id"], "client_id": self.body.client_id, "objects": objects, "backend": backend, "persona": persona})
        self._event(state="done", id=reply_id)
        return {"reply": text, "backend": backend, "id": reply_id, "section": self.section["id"], "user_id": said,
                "objects": objects, "threads": [], "persona": persona}


async def answer(line):
    """The reply of the first part that takes the line, or None."""
    for run in parts.replies():
        out = await run(line)
        if out is not None:
            return out
    return None
