"""Where a message Diablo sends on his own lands: the app first, a chat app only when it answers a line he wrote there.

Every proactive message (a T3 event, a scheduled task's result, a reminder, mail, the notify tool) goes
through deliver(). It is stored in the main conversation as an assistant message with meta pushed and
kind, so the phone and web apps show it and the db listener publishes the message event the phone's
listener turns into a notification. hub/gatekeeper.py says first whether it goes out now, waits until he is up or goes
unsaid. A part that copies messages
out (the "copy out" hook, hub/chatapps.py) says itself which ones it takes.

Buttons that used to be a Telegram keyboard are question objects here (choice()): the app draws them as
a question card, and an answer runs the question's action (answer_action()) instead of a brain turn.
"""

import asyncio
import html
import logging
import re

from . import cues, db, doors, events, gatekeeper, parts, questions, sections, standing, tasks

logger = logging.getLogger(__name__)

SOURCE = "hub"
ACTION_TTL_S = 7 * 24 * 3600
# What carries out an answer of a kind the core itself asks, put here by the module that asks it.
own_actions = {}
SPAN_RE = re.compile(r"<a\s+href=\"([^\"]*)\"\s*>(.*?)</a>|</?b>", re.IGNORECASE | re.DOTALL)
TAG_RE = re.compile(r"<[^>]+>")
MARKDOWN_RE = re.compile(r"([\\`*\[\]<>])")


def _words(text, markdown):
    """Text between the spans: anything that came from a mail stays words, never Markdown."""
    text = html.unescape(TAG_RE.sub("", text))
    return MARKDOWN_RE.sub(r"\\\1", text) if markdown else text


def plain(text, markdown=True):
    """Telegram HTML as the Markdown the apps draw, or as bare text. Only the <b> and <a href> spans the
    hub wrote become Markdown; every other character is escaped, so a sender name or summary that reads
    like a Markdown link stays text."""
    text = str(text or "")
    out, at = [], 0
    for found in SPAN_RE.finditer(text):
        out.append(_words(text[at:found.start()], markdown))
        if found.group(1) is not None:
            label = _words(found.group(2), markdown)
            url = html.unescape(found.group(1))
            for raw, safe in (("(", "%28"), (")", "%29"), (" ", "%20"), ("<", "%3C"), (">", "%3E")):
                url = url.replace(raw, safe)
            out.append(f"[{label}]({url})" if markdown else label)
        elif markdown:
            out.append("**")
        at = found.end()
    out.append(_words(text[at:], markdown))
    return "".join(out).strip()


def store(text, kind, objects=None, client_id=None, source=SOURCE, meta=None):
    """The app copy: an assistant message in the main conversation. Its id. meta may set pushed false
    for a message that answers a stored line, like a scheduled task's result, so the two stay a pair.
    A client_id already stored is not stored again."""
    if client_id:
        _, earlier = db.by_client_id(client_id, sections.MAIN_ID)
        if earlier is not None:
            return earlier["id"]
    stored = {"pushed": True, **(meta or {}), "section": sections.MAIN_ID, "kind": kind}
    if objects:
        stored["objects"] = objects
    if client_id:
        stored["client_id"] = str(client_id)
    return db.add_message(source, "assistant", text, stored)


async def event(text, watched):
    """A turn the hub started itself, of the kind `watched` names: delivered to the app, with any question it asked hung
    under the stored message, so every app draws its card. A web chat's event also stays in that chat."""
    conv = doors.lasting(watched.get("conv"))
    kind = watched.get("kind") or "report"
    asked = [block for q in reversed(questions.unlinked(conv)) for block in questions.blocks_of(q)]
    text = questions.put(text, asked)
    if conv.startswith("web-"):
        chat_id = conv[4:]
        db.add_message("api", "assistant", text, {"chat": chat_id, "t3_event": watched["thread_id"],
                                                  **({"objects": asked} if asked else {})})
        events.publish({"kind": "message", "chat": chat_id, "role": "assistant"})
        await deliver(text, kind)
        return
    await deliver(text, kind, objects=asked or None)


async def deliver(text, kind="report", objects=None, origin="", client_id=None, buttons=None, markup="plain",
                  source=SOURCE, meta=None, telegram_text=None, urgent=False, gather=False):
    """Put text in front of the owner. Returns {"id", "telegram", "repeat"}, or None for nothing to say, and with
    "app" the name of another chat app that got it too. "bundled" says it is kept until he is up (hub/gatekeeper.py).

    urgent goes out whatever he does. gather keeps it for the next gatekeeper.flush(), which the caller asks for.

    markup "html" is Telegram's HTML, shown in the app as Markdown. buttons are Telegram keyboard rows of
    (label, callback data), sent only when Telegram gets the message; the app gets the same choice as a
    question block in objects. A client_id already delivered is not delivered again."""
    shown = plain(text) if markup == "html" else (text if isinstance(text, cues.Line) else str(text or "")).strip()
    if not shown:
        return None
    if client_id:
        _, earlier = db.by_client_id(client_id, sections.MAIN_ID)
        if earlier is not None:
            return {"id": earlier["id"], "telegram": False, "repeat": True}
    message = {"text": shown, "kind": kind, "objects": objects, "origin": origin, "client_id": client_id, "buttons": buttons,
               "markup": markup, "source": source, "meta": meta, "telegram_text": telegram_text or text}
    ruling = await asyncio.to_thread(gatekeeper.rule, shown, kind, urgent=urgent, client_id=client_id,
                                     answer=bool(origin) or (meta or {}).get("pushed") is False,
                                     asks=any(block.get("kind") == "question" for block in objects or []))
    if gather and ruling.way == gatekeeper.PING:
        ruling = gatekeeper.Ruling(gatekeeper.BUNDLE, "it goes out with the others")
    gatekeeper.log(ruling.way, kind, shown, ruling.why)
    if ruling.way == gatekeeper.DROP:
        return {"id": ruling.earlier, "telegram": False, "repeat": True}
    if ruling.way == gatekeeper.BUNDLE:
        await asyncio.to_thread(gatekeeper.hold, {key: value for key, value in message.items() if value})
        return {"id": None, "telegram": False, "repeat": False, "bundled": True}
    return await send_out(**message)


async def send_out(text, kind="report", objects=None, origin="", client_id=None, buttons=None, markup="plain", source=SOURCE,
                   meta=None, telegram_text=None):
    """Stores a message the gatekeeper let through and copies it out."""
    message_id = store(text, kind, objects, client_id, source, meta)
    gatekeeper.note_told(kind, text, message=message_id)
    went = []
    for copy in parts.hooks("copy out"):
        try:
            went.append(await copy(telegram_text or text, markup, buttons, objects, origin))
        except Exception:
            logger.exception("the copy of a %s message failed", kind)
    name = next((each for each in went if isinstance(each, str) and each), "")
    return {"id": message_id, "telegram": any(each and not isinstance(each, str) for each in went), "repeat": False, **({"app": name} if name else {})}


gatekeeper.out = lambda **message: send_out(**message)


async def card_out(question, origin):
    """The card of a question that was asked for in a chat app, sent there."""
    for send in parts.hooks("card out"):
        await send(question, origin)


def choice(conv, header, question, labels, action, approval=None, paired=False):
    """A question block whose answer runs action instead of a brain turn. Its own conv, so it never
    replaces a question Diablo asked, and he cannot answer it from a typed reply. approval is the
    approval block's raw form (questions.clean_approval), any standing kind allowed: the hub's own
    approvals name the mail kinds. paired as in questions.ask."""
    arguments = {"header": header, "question": question, "options": [{"label": label} for label in labels],
                 "allow_text": False}
    if approval:
        arguments["approval"] = approval
    asked = questions.ask(conv, arguments, ttl_s=ACTION_TTL_S, action=action, kinds=standing.KINDS, paired=paired)
    return questions.public(asked)


def open_for(question):
    """Raises questions.Problem with the reason when the part that carries out this card is off, before the answer counts:
    the card stays for when the part is on again."""
    from . import components

    kind = (question.get("action") or {}).get("kind")
    takers = [part.id for part in parts.PARTS if f"action {kind}" in part.hooks]
    if takers and not any(map(parts.running, takers)):
        raise questions.Problem(409, components.off_reason(takers[0]))


async def run_action(question):
    """Hand an answered action question to what it was for: the part that answers "action <kind>". The line to show
    the owner, or (line, question block) when the answer asks a further question, like the next page of a new
    thread's projects."""
    kind = (question.get("action") or {}).get("kind")
    if kind == "pair_ask":
        from . import pairask

        try:
            return await asyncio.to_thread(pairask.decide, question["action"].get("ask"), questions.decision(question))
        except LookupError as error:
            raise questions.Refused(str(error)) from None
    for act in (*own_actions.get(kind, ()), *parts.hooks(f"action {kind}")):
        return await asyncio.to_thread(act, question)
    raise questions.Refused("That did nothing.")


def answered_before(question, client_id):
    """The stored outcome of an earlier tap with this client_id on this question, else None."""
    if client_id is None:
        return None
    earlier, reply = db.by_client_id(client_id, sections.MAIN_ID)
    if reply is None or (reply["meta"] or {}).get("answers") != question["id"]:
        return None
    return {"reply": reply["text"], "id": reply["id"], "section": sections.MAIN_ID,
            "user_id": earlier["id"] if earlier else None, "objects": (reply["meta"] or {}).get("objects") or [],
            "answered": question["id"]}


def quiet_tap(question, choices, text="", always=False):
    quiet = questions.quiet_options(question)
    return bool(choices) and not always and not str(text or "").strip() and all(c in quiet for c in choices)


def quieted(question):
    return {"reply": "", "id": 0, "section": sections.MAIN_ID, "user_id": 0, "objects": [],
            "answered": question["id"], "quiet": True}


async def act_quietly(question, choices, source="fleet", client_id=None):
    if question.get("state") == "answered" and client_id is not None and question.get("tap") == str(client_id):
        return quieted(question)
    open_for(question)
    answered = questions.choose(question, choices, "", source)
    try:
        if answered.get("action"):
            await run_action(answered)
        else:
            await asyncio.to_thread(_clear_card, answered)
    except questions.Refused as refused:
        questions.reopen(answered)
        raise questions.Problem(409, str(refused)) from None
    except Exception:
        questions.reopen(answered)
        raise
    if client_id is not None:
        questions.note(answered["id"], tap=str(client_id))
    return quieted(answered)


def _clear_card(question):
    tasks.let_go(question["about"]["task"])


async def answer_action(question, choices, text="", source="fleet", client_id=None, always=False, origin=None):
    """A tap on an action question: record it, hand it on, keep both lines in the main conversation.
    A retried tap (the same client_id) gets the stored reply. Raises questions.Problem when the answer
    cannot count. An action that refuses leaves the card answered with its reason; only a failure before
    anything was written puts the question back. always is the approval's Always: the yes, and a standing
    rule kept by questions.choose."""
    stored = answered_before(question, client_id)
    if stored is not None:
        return stored
    open_for(question)
    answered = questions.choose(question, choices, text, source, always=always)
    kind = (answered.get("action") or {}).get("kind") or "action"
    base = {"section": sections.MAIN_ID, "answers": answered["id"]}
    if client_id is not None:
        base["client_id"] = client_id
    asked = dict(base, objects=questions.answer_meta(answered)["objects"])
    user_id = db.add_message(source, "user", questions.shown_text(answered), dict(asked, origin=origin) if origin else asked)
    objects = []
    try:
        said = await run_action(answered)
    except questions.Refused as refused:
        said = str(refused)
    except Exception:
        questions.reopen(answered)
        db.delete_message(user_id)
        raise
    if isinstance(said, tuple):
        said, block = said
        objects = [block] if block else []
    reply_id = db.add_message(source, "assistant", said, dict(base, kind=kind, **({"objects": objects} if objects else {})))
    return {"reply": said, "id": reply_id, "section": sections.MAIN_ID, "user_id": user_id, "objects": objects,
            "answered": answered["id"]}
