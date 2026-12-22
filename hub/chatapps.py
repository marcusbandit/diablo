"""The chat apps he can talk to Diablo in, beside his own app: what every one of them does alike.

A chat app is a part (hub/parts/telegram). It brings a Chat, which says how a thing is shown there, and hands what he
writes to one of these:

    answer()  a line, with its pictures
    voice()   a voice note, answered as one
    tap()     a button under a question

They all talk in the main conversation, so a line in one app goes on with what was said at the desk, and his own app shows
it with where it came from. Whose line it is has been settled before any of them is called.
"""

import asyncio
import contextlib
import logging
from dataclasses import dataclass

from . import agent, answering, brains, cues, db, deliver, devices, doors, events, files, money, origin, outside, parts, personas, questions, sections, streamer, stt, tts

logger = logging.getLogger(__name__)

STEPS_KEPT = 20
WORDS = {
    "failed": "Something went wrong, sir",
    "unshown": "What I wanted to show you did not go through here, sir. It is in the Diablo app.",
    "unheard": "I cannot hear voice notes here, sir. Write it out, if you would.",
    "closed": "That question is closed.",
    "elsewhere": "Answer this one in the app that asked it.",
    "taken": "Got it.",
}
VOICE_BRIEF = (
    "He sent a voice note and your reply is spoken back as one. Keep it short: "
    "one or two sentences, only what is relevant, no lists, no markdown, no links."
)


@dataclass(frozen=True)
class Field:
    """Something he types while an app is set up. `key` names it, `starts` says how a right one begins, and `choices` holds a
    (value, words) for each when he picks one instead."""

    key: str
    label: str = ""
    starts: str = ""
    choices: tuple = ()


@dataclass(frozen=True)
class Step:
    """One thing he does to set an app up: what to press, in the words of the other side, a page to open, a text to copy and
    what he types in here."""

    do: tuple
    link: str = ""
    copy: str = ""
    fields: tuple = ()


@dataclass(frozen=True, kw_only=True)
class App:
    """A chat app as the page of them shows it (hub/parts/chats). A part gives its own from the "chat app" hook.

    can      what he can do there, a few words each
    costs    what it costs him, and what could go wrong
    steps    how it is set up, or a function that gives them
    check    async (values): tries what he typed so far, before the last step. The steps as they are now, or None when they stay.
             Raises Refused
    connect  async (values): tries what he typed and keeps it. Raises Refused with why it cannot be used
    leave    async (): forgets all of it. This and connect give what he still has to do in the app himself, or nothing
    state    (): how it stands, as State
    chat     (): his own chat there, for what the hub sends by itself, or None while there is none
    mode     (): what the part's own setting delivery.<app> says
    scan     what he does with the QR code the state holds, for an app he links with his phone
    pairs    (): whether a pairing code says which account is his, which it does where nothing else is given
    owned    whether whose chat it is was settled some other way than with a pairing code: a function that says so"""

    id: str
    name: str
    can: tuple = ()
    costs: tuple = ()
    steps: object = ()
    check: object = None
    connect: object = None
    leave: object = None
    state: object = None
    chat: object = None
    mode: object = None
    scan: tuple = ()
    pairs: object = None
    owned: object = None


@dataclass(frozen=True)
class State:
    """`is_` is off, starting, on or problem. `problem` is why, in words for him, `name` what the bot is called there and
    `link` where he can write to it. `scan` is the QR code he scans now: a picture as a data: address, or the text of one."""

    is_: str = "off"
    problem: str = ""
    name: str = ""
    link: str = ""
    scan: str = ""


class Refused(Exception):
    """What he typed cannot be used, with the words he is shown."""


@dataclass(frozen=True)
class Said:
    """What the app knows of a message of his: its id, the one it replies to, that one's text, and whether he passed on what
    somebody else wrote."""

    id: object = None
    replies_to: object = None
    replied: str = ""
    forwarded: bool = False


class Chat:
    """One chat in one app, and how things are shown there. `app` is its id: the source of what is said in it and the key
    of its card on a question. `name` is what the app is called."""

    app = ""
    name = ""
    shared = False
    """Whether other people read this chat too. Nothing of a question goes there, and no private detail."""
    brief = ""
    """What the brain is told of how a reply looks there, with each line of his."""
    reply = None
    """The id of the reply it is given to say, for a link to the whole of it."""

    def alone(self):
        """The chat only he reads: this one, or for a shared one his own with the bot, or None."""
        return self

    async def say(self, text):
        """The reply, in as many messages as it takes. False when it is known not to have gone out."""
        raise NotImplementedError

    async def extras(self, objects, spoken=False):
        """What a reply shows beside its words: the command he is asked about, pictures. spoken says it was a voice note."""

    async def ask(self, question):
        """The card of a pending question. What is truthy once it is there."""
        raise NotImplementedError

    def older(self, one, other):
        """Whether the first of two message ids is from before the second."""
        return one < other

    async def redraw(self, question):
        """The card of a question where it stands now."""

    async def speak(self, audio):
        """A voice note."""
        raise NotImplementedError

    async def recording(self):
        """Shows that a voice note is on its way."""

    def progress(self):
        """What shows that he is at work: an object with start(), step(label) and finish()."""
        return Quiet()


class Quiet:
    def start(self):
        pass

    async def step(self, label):
        pass

    async def finish(self):
        pass


def passed_on(said, meta=None):
    """(what a message with somebody else's words is stored with, how its turn is asked). One he forwarded is nobody's order and
    nobody's answer. A file that is no picture comes with an order of his, and what it says is not his."""
    if said.forwarded:
        return {"forwarded": True}, {"order": "", "untrusted": outside.FORWARDED}
    sent = any(file.get("media_type") not in files.IMAGE_TYPES for file in (meta or {}).get("attachments") or [])
    return {}, {"untrusted": outside.FILE} if sent else {}


def came_from(chat, voice=False, images=0):
    return origin.chat_app(chat.app, chat.name, voice=voice, images=images, shared=chat.shared)


def wanted(app, mode, came=""):
    """Whether a message of the hub's goes to this app too: one for a turn he wrote there, or every one of them when the
    part's own setting delivery.<app>, its mode, is "all"."""
    return str(mode or "").strip().lower() == "all" or doors.chat_app(came) == app


@contextlib.contextmanager
def answering_there():
    """While an answer of his from a chat app is recorded: it settles nothing that spends money."""
    mark = questions.in_chat_app.set(True)
    try:
        yield
    finally:
        questions.in_chat_app.reset(mark)


def app_link(path=""):
    """Where his own app is, for what does not fit in a chat or may not be answered there. It opens on his own network."""
    return f"{devices.https_url() or devices.public_url()}/app/{path}"


async def show(chat, question):
    """A pending question in this chat: its card, or for one that spends money where he can answer it."""
    if question is None or question.get("state") != "pending":
        return None
    if not money.spends(question):
        return await chat.ask(question)
    sent = await chat.say(f"{question['question']}\n{questions.WORDS['money']}\n{app_link('#/approvals')}")
    if sent is False:
        return None
    return questions.note(question["id"], **{chat.app: {"told": True}})


def replied_question(chat, said):
    """The pending question a reply answers in his own words, when he replied to its card."""
    if said.replies_to is None:
        return None
    for question in questions.pending(brains.MAIN):
        ref = question.get(chat.app) or {}
        if ref.get("message") == said.replies_to and question.get("allow_text"):
            return question
    return None


async def answer_card(chat, question, choice):
    """His yes or no to a card the hub acts on itself (the "own card" hook). The line to show him."""
    with answering_there():
        return (await deliver.answer_action(question, [choice], source=chat.app))["reply"]


async def card_said(chat, said, text):
    """Whether this message was a short yes or no to such a card, and is answered. A reply to a message from before the card never is."""
    card, choice = await asyncio.to_thread(answering.card_said, text)
    sent = ((card or {}).get(chat.app) or {}).get("message")
    if card is None or said.replies_to is not None and (sent is None or chat.older(said.replies_to, sent)):
        return False
    try:
        told = await answer_card(chat, card, choice)
    except questions.Problem as problem:
        told = problem.detail
    await chat.say(told)
    return True


async def take_answer(chat, said, text):
    """(the question this message answers, already recorded, or None; the note for the brain when a
    question is open and this message leaves it open). A message that does not answer leaves the
    question and its cards as they are (hub/answering.py)."""
    found = replied_question(chat, said)
    if found is not None:
        try:
            with answering_there():
                if questions.says_always(found, text):
                    return questions.choose(found, [], source=chat.app, always=True), None
                return questions.choose(found, [], text, chat.app), None
        except questions.Problem:
            return None, None
    found, verdict = await answering.match(brains.MAIN, text, about=said.replied)
    if found is None:
        return None, None
    if verdict.answers:
        with answering_there():
            answered = await asyncio.to_thread(answering.record, found, verdict, text, chat.app)
        if answered is not None:
            return answered, None
    return None, answering.money_note(found) or answering.still_open_note(found, verdict)


def kept(turn, persona):
    """What the reply is stored with: the steps too, as the chat path keeps them, so the proactive gate sees what the turn did."""
    steps = list(getattr(turn, "steps", None) or [])[:STEPS_KEPT]
    return {"backend": turn.backend, "did": turn.did, "persona": persona, "section": sections.MAIN_ID,
            **({"steps": [{"step": step, "tool": events.plain_step(step)} for step in steps]} if steps else {}),
            **({"threads": turn.threads} if turn.threads else {}),
            **({"objects": turn.objects} if turn.objects else {})}


def asked_in(turn):
    """The questions a turn asked, as they stand."""
    asked = [questions.get(o["id"]) for o in turn.objects or [] if isinstance(o, dict) and o.get("kind") == "question"]
    return [question for question in asked if question]


async def ask_brain(came, text, persona, said_id, answered, left_open, first=(), notes=(), **more):
    """The turn for his line, with the question it answers put back when nothing came of it. first are notes that go before
    where the line came from, notes those after it."""
    line = questions.answer_line(answered) if answered is not None else text
    hint = {"thread_hint": answered["threads"]} if answered is not None and answered.get("threads") else {}
    notes = [*first, origin.reply_line(came)] + ([left_open] if left_open else []) + questions.run_note(answered) + list(notes)
    try:
        turn = await brains.ask(brains.MAIN, line, notes=notes, persona=persona, message_id=said_id, **more, **hint)
    except BaseException:
        if answered is not None:
            questions.reopen(answered)
        raise
    if answered is not None and turn.error and not turn.text.strip():
        questions.reopen(answered)
    return turn


async def answer(chat, said, text, images=None, meta=None, answered=None, left_open=None, notes=()):
    """Answers a line of his there. answered is the question it answers when that is known, left_open the note on one it leaves open."""
    theirs, more = passed_on(said, meta)
    if answered is None and left_open is None and not images and not chat.shared and not said.forwarded:
        if await card_said(chat, said, text):
            return None
        answered, left_open = await take_answer(chat, said, text)
    if answered is not None:
        meta = dict(meta or {}, **questions.answer_meta(answered))
    persona = personas.spoke(questions.answer_persona(answered, text))
    came = came_from(chat, voice=bool((meta or {}).get("voice")), images=len(images or []))
    said_id = db.add_message(chat.app, "user", text, dict(meta or {}, persona=persona, origin=came, section=sections.MAIN_ID, **theirs))
    notes = [*notes, *([chat.brief] if chat.brief else [])]
    progress = chat.progress()
    progress.start()
    try:
        turn = await ask_brain(came, text, persona, said_id, answered, left_open, notes=notes,
                               origin=doors.chat_origin(chat.app, shared=chat.shared), images=images, on_step=progress.step, **more)
    finally:
        await progress.finish()
    if turn.error == "stopped":
        return turn
    reply = turn.text.strip()
    if not reply:
        reply = agent.FALLBACK if not turn.error else WORDS["failed"] if chat.shared else f"That failed, sir: {turn.error[:600]}"
    if turn.note and not chat.shared:
        reply += f"\n\n({turn.note})"
    chat.reply = db.add_message(chat.app, "assistant", reply, kept(turn, persona))
    if chat.shared:
        reply = await asyncio.to_thread(streamer.scrub, reply)
    await chat.say(reply)
    alone = chat.alone()
    if alone is not None:
        try:
            await alone.extras(turn.objects)
        except Exception:
            logger.exception("could not show what came with a reply in %s", chat.app)
            await alone.say(WORDS["unshown"])
        for question in asked_in(turn):
            await show(alone, question)
    return turn


async def voice(chat, said, read, name="voice.ogg"):
    """Answers a voice note of his with one, or in text where nothing here speaks. read() fetches it."""
    if not stt.available():
        await chat.say(WORDS["unheard"])
        return
    data = await read()
    try:
        text, language = await asyncio.to_thread(stt.transcribe, data, name)
    except Exception:
        logger.exception("transcription failed")
        text = ""
    if not text:
        await chat.say(WORDS["unheard"])
        return
    answered = left_open = None
    if not said.forwarded:
        if await card_said(chat, said, text):
            return
        answered, left_open = await take_answer(chat, said, text)
    theirs, more = passed_on(said)
    heard = {"voice": True, "language": language}
    if not tts.available():
        await answer(chat, said, text, meta=heard, answered=answered, left_open=left_open or "")
        return
    persona = personas.spoke(questions.answer_persona(answered, text))
    came = came_from(chat, voice=True)
    said_id = db.add_message(chat.app, "user", text, {**heard, "persona": persona, "origin": came, "section": sections.MAIN_ID,
                                                      **questions.answer_meta(answered), **theirs})
    await chat.recording()
    turn = await ask_brain(came, text, persona, said_id, answered, left_open, first=[VOICE_BRIEF],
                           origin=doors.chat_origin(chat.app, voice=True), **more)
    reply = turn.text.strip() or agent.FALLBACK
    meta, asked = kept(turn, persona), asked_in(turn)
    try:
        sent = []
        audio = await asyncio.to_thread(tts.speak, cues.join([reply] + [questions.spoken_text(q) for q in asked]), True,
                                        language, "voice note", persona, sent)
        chat.reply = db.add_message(chat.app, "assistant", reply, dict(meta, voice_reply=True))
        db.add_voiced(chat.reply, [dict(row, where=chat.app) for row in sent])
        await chat.speak(audio)
    except Exception:
        logger.exception("tts failed, falling back to text")
        chat.reply = chat.reply or db.add_message(chat.app, "assistant", reply, meta)
        await chat.say(reply)
    await chat.extras(turn.objects, spoken=True)
    for question in asked:
        await show(chat, question)


def parse_tap(data):
    """(question id, option index, "done" or "always") from a question button's data, q:<id>:<pick>, else None."""
    pieces = str(data or "").split(":")
    if len(pieces) != 3 or pieces[0] != "q" or not pieces[1]:
        return None
    if pieces[2] in ("done", "always"):
        return pieces[1], pieces[2]
    if pieces[2].isdigit():
        return pieces[1], int(pieces[2])
    return None


async def tap(chat, said, data, toast):
    """A tap on a button under a question. toast(text) answers the tap itself, where the app shows that; "" only ends it."""
    found = parse_tap(data)
    question = questions.get(found[0]) if found else None
    if question is None or question["state"] != "pending":
        await toast(WORDS["closed"] if question else "")
        if question is not None:
            await chat.redraw(question)
        return
    pick = found[1]
    if isinstance(pick, int) and (parts.ask("own card", question) or question.get("paired") and question.get("action")):
        try:
            told = await answer_card(chat, question, pick)
        except questions.Problem as problem:
            await toast(problem.detail)
            return
        await toast(WORDS["taken"])
        await chat.say(told)
        return
    if question["conv"] != brains.MAIN:
        await toast(WORDS["elsewhere"])
        return
    if question.get("multi") and pick not in ("done", "always"):
        picked = list(question.get("picked") or [])
        picked.remove(pick) if pick in picked else picked.append(pick)
        question = questions.note(question["id"], picked=picked)
        await toast("")
        await chat.redraw(question)
        return
    always = pick == "always"
    choices = [] if always else list(question.get("picked") or []) if pick == "done" else [pick]
    try:
        with answering_there():
            answered = questions.choose(question, choices, source=chat.app, always=always)
    except questions.Problem as problem:
        await toast(problem.detail)
        return
    await toast(WORDS["taken"])
    await chat.redraw(answered)
    try:
        await answer(chat, said, questions.shown_text(answered), answered=answered)
    except Exception:
        logger.exception("question answer turn failed")
        await chat.say(WORDS["failed"])


def command_texts(objects):
    """The whole of each command he is asked about."""
    return [block["code"] for block in objects or [] if questions.asks(block) and block.get("kind") == "code"]


def pictures(objects):
    """(the stored file, its caption) for each picture and video a tool showed in the turn."""
    for block in objects or []:
        if isinstance(block, dict) and block.get("shown") and (block.get("kind") == "image" or block.get("type") == "video"):
            record = files.get(block.get("file"))
            if record is not None:
                yield record, str(block.get("caption") or block.get("title") or "")[:200]


async def send_unsent(chat, conv=None):
    """Sends the questions a turn from somewhere else asked, like a T3 event, when that turn's message came here too."""
    if (conv or brains.MAIN) != brains.MAIN:
        return 0
    sent = 0
    for question in reversed(questions.unsent(brains.MAIN, chat.app)):
        if await show(chat, question):
            sent += 1
    return sent


def soon(loop, coro):
    """Runs a coroutine on the bot's loop from whatever thread this is."""
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None
    if running is loop:
        loop.create_task(coro)
    else:
        asyncio.run_coroutine_threadsafe(coro, loop)
