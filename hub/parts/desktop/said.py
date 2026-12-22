"""What the desktop answers at once (hub/hisline.py): an interview, something put off, and an offer of his own."""

import asyncio

from ... import answering, approval, brains, parts, personas, questions
from . import interview, ownwords, proactive, waiting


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
    if out is None and (line.to is None or questions.theirs(proactive.pending_offer(), line.to)):
        proactive.withdraw()
    return out


async def _offered(line):
    found = proactive.pending_offer()
    if found is None or not questions.theirs(found, line.to) or \
            any(questions.stamp(q) > questions.stamp(found) for q in answering.open_in(brains.MAIN) if questions.theirs(q, line.to)) or \
            answering.newer_card(found, line.to):
        return None
    out = await line.settle(found, ownwords.reply_for(found, line.text))
    if out is None:
        return None
    persona = personas.spoke(parts.ask("persona asking", found) or personas.DIABLO)
    return dict(out, backend="proactive", threads=[], persona=persona)
