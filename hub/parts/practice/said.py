"""What practice answers at once (hub/hisline.py), and what it adds to a reply of the main brain."""

import asyncio
import logging
import time

from ... import answers, duty, personas, sections, stt
from . import coach, practice

logger = logging.getLogger(__name__)


async def practised(line):
    """His line as part of Japanese practice (hub/parts/practice/practice.py): the first question when he asks for
    practice, or what practice makes of his answer. None when the line is for the main brain."""
    body, text = line.body, line.text
    if not line.plain and not (body.practice and line.fresh):
        return None
    if duty.is_standby():
        return practice.reply_of(practice.gone()) if body.practice and answers.guesswork(text) else None
    if not body.practice and (line.asked is not None or not line.aloud):
        return None
    client_id = None if body.client_id is None else str(body.client_id)
    earlier = await asyncio.to_thread(practice.answered, client_id)
    if earlier:
        return None if earlier.get("passed") else practice.reply_of(earlier)
    persona = body.persona or (line.asked.persona if line.asked is not None else None)
    found, begun = None, time.monotonic()
    if await asyncio.to_thread(practice.waits, bool(body.practice), "voice" if line.aloud else line.source):
        # A phone sends whoever answered last with every line; only the ears send it for a name he called.
        named = bool(body.persona) and not body.practice and line.source != "phone"
        found = await practice.take(text, line.source, client_id, named=named, item_id=body.practice, heard=body.heard or ())
    if found is None and line.aloud and practice.starts(text):
        found = await asyncio.to_thread(practice.start, persona or personas.named(text))
        if line.source == "phone":
            stt.warm()
    elif found is not None:
        practice.timed(body.spoken, begun, found)
    if found is None:
        await asyncio.to_thread(practice.aside)
        return None
    practice.ready()
    return practice.reply_of(found)


def kept(out):
    """Whether his line went into the practice that is still open."""
    return out.get("backend") == practice.KIND and out.get("verdict") != "ended"


def setting(key):
    if key == "japanese.coach":
        practice.start() if coach.coaching() else practice.stop(say=False)


async def follow(out, source, section, aloud):
    """The reply of a spoken turn the main brain took while practice is on, with the practice question to
    go on with: in coach for the ears, at the end of the reply for a phone. A reply that asks him something
    itself comes first: the ears keep the question (later), a phone gets it with the next reply."""
    if "answered_by" in out or duty.is_standby() or out.get("backend") == practice.KIND or section["id"] != sections.MAIN_ID or not aloud:
        return out
    try:
        later = str(out.get("reply") or "").rstrip().endswith("?")
        busy = out.get("interview") or out.get("say") or later and source == "phone"
        found = None if busy and coach.coaching() else await asyncio.to_thread(practice.follow, out.get("persona"), later=later)
    except Exception:
        logger.exception("practice could not go on")
        return out
    if found is None:
        return out
    practice.ready()
    out = dict(out, coach=found["coach"], say_parts=found["say"], later=later)
    if source == "phone":
        out["reply"] = f"{out['reply']} {found['reply']}".strip()
    return out


def awaits(line):
    """Whether practice is on, a question of it waits for him, or the line asks for it."""
    return coach.coaching() or practice.waits(bool(line.body.practice), "voice" if line.aloud else line.source) or practice.starts(line.text)
