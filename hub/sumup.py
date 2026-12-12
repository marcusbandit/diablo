"""A short spoken sum-up of a reply too long to read aloud.

The written reply is never cut. When it runs past what the ears will say in one go, they send it
here and Haiku writes what Diablo says instead: a varied line that the answer ran long, the gist in
a few plain sentences, and a closing question offering to read the whole thing or open the chat.
When some of the reply was already said aloud while it streamed, the sum-up covers only the rest.
Nothing is stored here. docs/api.md, POST /v1/voice/sum-up; docs/ears.md.
"""

import asyncio
import logging
import re
import time

from . import owner, personas, threads

logger = logging.getLogger("diablo.hub.sumup")

SUM_S = 20
MAX_CHARS = 12000
SAID_CHARS = 3000

RULES = (
    f"{owner.cap()} asked something out loud and the written answer came out too long to read aloud. "
    "You get that answer, and sometimes the part already said aloud. Write what is said to him instead, "
    "as one short spoken passage in three parts. First, one short opening line saying the answer turned out "
    "longer than expected; vary the wording every time, such as that it ran long, dragged on, got long-winded "
    "or became quite the essay, and never reuse one phrase as a habit. Then sum it up in at most three short "
    "spoken sentences: the conclusion or the thing he needs first, then only what matters most, and drop the "
    "rest. When part of it was already said aloud, sum up only what came after, and do not repeat what was "
    "said. Keep a number, name or open question only when it changes what he does next, never add facts, "
    "and never say something worked when the answer does not say so. Last, ask him whether to read out the "
    "whole thing or open the chat, in your own words, as one short question that ends with a question mark. "
    "Plain spoken sentences only, no lists, no markdown, no quotes, no dashes, no links or code. "
    "Answer in the language the answer is written in. Reply with the words to speak and nothing else."
)

VOICES = {
    personas.DIABLO: (
        "You are Diablo, a refined, courteous demon butler with a faint smugness. "
        f"You may address him as {owner.title()}, once at most. "
    ),
    personas.MILIM: (
        "You are Milim, his cheerful, quick and warm second assistant. "
        + owner.fill("{Title} and my lord are the butler's words, never yours. ")
    ),
}

_quick = {}


def quick(persona):
    persona = personas.valid(persona) or personas.DIABLO
    if persona not in _quick:
        _quick[persona] = threads.Quick(VOICES[persona] + RULES)
    return _quick[persona]


def prompt(text, said=""):
    parts = [f"The written answer:\n{threads.clip(text, MAX_CHARS)}"]
    if str(said or "").strip():
        parts.append(f"Already said aloud:\n{threads.clip(said, SAID_CHARS)}")
    return "\n\n".join(parts)


def tidy(text):
    text = re.sub(r"[*_#>`|]+", "", str(text or ""))
    text = text.replace(chr(8212), ", ").replace(chr(8211), ", ")
    return " ".join(text.split()).strip().strip('"').strip()


async def sum_up(text, said="", persona=""):
    """{"say", "via", "ms"}; say is empty when it failed, and the ears then cut the reply themselves."""
    started = time.monotonic()
    if not str(text or "").strip():
        return {"say": "", "via": "", "ms": 0}
    try:
        found = await asyncio.wait_for(quick(persona).ask(prompt(text, said)), SUM_S)
    except Exception as error:
        logger.warning("summing up a %d character reply failed: %s", len(str(text)), error)
        found = ""
    say = tidy(found)
    ms = round((time.monotonic() - started) * 1000)
    logger.info("summed up a %d character reply in %d ms", len(str(text)), ms)
    return {"say": say, "via": "haiku" if say else "", "ms": ms}
