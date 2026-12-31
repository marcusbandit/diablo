"""What the desktop answers at once (hub/hisline.py): an interview, something put off, and an offer of his own."""

import asyncio

from ... import answering, approval, db, parts, personas, questions, settings
from . import deskcards, interview, ownwords, proactive, showcase, waiting


async def interviewed(line):
    """His answer to a question of an interview that runs."""
    if not line.plain or not line.own or line.source not in approval.HIS:
        return None
    return await interview.turn(line.text, line.source, line.section, line.body.client_id)


async def put_off(line):
    """ "Later" or "ask me in an hour" to something the hub just asked at his desk (hub/parts/desktop/waiting.py): asked
    again when he is back after that."""
    noted = await asyncio.to_thread(waiting.put_off, line.text, to=line.to) if line.plain else None
    if noted is None:
        return None
    said, persona = noted
    return line.reply(said, waiting.BACKEND, persona)


async def offered(line):
    """A short yes or no to an offer Diablo made on his own (hub/parts/desktop/proactive.py), the way a tap on its card
    is. When the line is no answer to it, or he was asked something else since, the offer goes away. A yes
    to one of them never takes the other one's offer."""
    if not line.plain:
        return None
    out = await _offered(line)
    if out is None and not line.note and (line.to is None or questions.theirs(proactive.pending_offer(), line.to)):
        proactive.withdraw()
    return out


async def _offered(line):
    found = proactive.pending_offer()
    choice = ownwords.reply_for(found, line.text) if found is not None and questions.theirs(found, line.to) else None
    if choice is None or await asyncio.to_thread(asked_else, found, line):
        return None
    out = await line.settle(found, choice)
    if out is None:
        return None
    persona = personas.spoke(parts.ask("persona asking", found) or personas.DIABLO)
    return dict(out, backend="proactive", threads=[], persona=persona)


def asked_else(offer, line):
    """Whether the line may be for something he was asked after the offer. A short yes or no may be for whatever a reply
    asked since, unless he said it right after hearing the offer. An answer that names an option of the card is only in
    doubt when another question waits."""
    said = " ".join((db.get_message(offer.get("message") or 0) or {"text": ""})["text"].split())
    heard = line.asked is not None and " ".join(line.asked.question.split()) in said
    return answering.asked_since(offer, line.section["id"], line.to, lines=deskcards.reply_choice(line.text) is not None and not heard)


def awaits(line):
    """Whether something here waits for what he says next, or the line asks for the tour."""
    return bool(interview.waits() or waiting.open_ask() or proactive.pending_offer() or showcase.asks(line.conv, line.text))


def short_quiet():
    """The quiet in seconds that ends a short command at his desk (ears.silence_short_s)."""
    try:
        return float(settings.get("ears.silence_short_s"))
    except (TypeError, ValueError):
        return None
