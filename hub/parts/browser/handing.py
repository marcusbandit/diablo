"""Handing the page to the owner: browser_hand_over, the card for it, and the way from his screen to the browser.

What he sees and types passes through here on its way and is not kept or logged. Only a device he paired gets it: the
hub's own token, which his brain can reach, would let it see him type a password.
"""

import contextlib

import httpx

from ... import owner, questions
from ..connections import keyring
from ..connections.store import plain
from . import link, store
from .calls import through_hub, turn_of
from .link import Problem
from .words import CARD

WHYS = ("login", "captcha", "other")
DONE, NOT_NOW = 0, 1

TOOLS = owner.fill_all([
    {
        "name": "browser_hand_over",
        "description": (
            "Hands the page that is open in your browser to {owner}, who sees it live on his phone or in the web app and taps and types there "
            "himself. For a site that wants him signed in (login), one that wants a person (captcha: never try to get past it yourself), or "
            "something only he can do there (other, with what). He gets a card. End your turn; after Done call browser_read and go on. "
            "The site keeps him signed in for the next time."
        ),
        "inputSchema": {"type": "object", "properties": {
            "why": {"type": "string", "enum": list(WHYS)},
            "what": {"type": "string", "description": "what he should do there, in a few words, for other"}}, "required": ["why"]},
    },
])


def card(why, site, what=""):
    site = plain(site, 100)
    words = {"login": CARD["login"], "captcha": CARD["captcha"]}.get(why) or CARD["other"]
    return {"header": site[:questions.HEADER_CHARS], "question": words.format(site=site, what=plain(what, 160).rstrip(".")),
            "options": [{"label": CARD["done"]}, {"label": CARD["not_now"]}], "allow_text": True}


def hand_over(why, what, turn):
    """Asks him to take the page over. What the brain hears."""
    why = why if why in WHYS else "other"
    if why == "other" and not what.strip():
        return "Not handed over: say in what what he should do there."
    try:
        held = link.ask("/hold", {"who": turn.conv})
    except Problem as problem:
        return f"Not handed over. {problem}"
    asked = questions.ask(turn.conv, card(why, held["site"], what), turn=turn.key or None, origin=turn.origin, persona=turn.persona, paired=True, page="browser")
    store.hand(asked["id"], turn.conv, held["site"], why)
    return (f"{questions.tool_text(asked)} The card has a button that opens the page for him. After Done call browser_read and carry on where you were. "
            "When he does not want to, say what is left undone.")


def waits():
    """The page he was asked to take over, the newest one that still waits, or None."""
    for hand in store.hands():
        question = questions.get(hand["question"]) or {}
        if question.get("state") == "pending" and not questions.is_stale(question):
            return {"conv": hand["conv"], "question": hand["question"], "site": hand["site"], "why": hand["why"], "words": question["question"]}
    return None


def states(conv):
    """How the cards stand that handed him the page of this conversation and are not dealt with yet: "left" for one he said not now to."""
    found = [questions.get(hand["question"]) or {} for hand in store.hands(conv)]
    return {"left" if (each.get("answer") or {}).get("choices") == [NOT_NOW] else each.get("state") or "gone" for each in found}


def back(conv):
    """He answered the card without giving the page back, so it is Diablo's again. Only his answer does that: a card that ran out or
    made room for another question says nothing about whether he is still typing there."""
    for hand in store.hands(conv):
        state = (questions.get(hand["question"]) or {}).get("state")
        if state == "answered":
            with contextlib.suppress(Problem):
                link.ask("/done", {"who": conv})
        if state not in ("pending", "superseded"):
            store.handed(hand["question"])


def live(path, conv, body=None):
    return link.ask(path, {**(body or {}), "who": conv}, wait=40)


async def frames(conv, hold, transport=None):
    """The live pictures of a page. Raises Problem before the first."""
    where = link.address()
    key = keyring.get(link.KEYS, where) if where else ""
    if not key:
        raise Problem("off")
    client = httpx.AsyncClient(timeout=httpx.Timeout(20, connect=link.CONNECT_S), transport=transport, trust_env=False)
    try:
        answer = await client.send(client.build_request("POST", f"{where}/frames", headers={link.HEADER: key}, json={"who": conv, "hold": hold}), stream=True)
    except httpx.HTTPError:
        await client.aclose()
        raise Problem("box_away") from None
    if answer.status_code != 200:
        found = await answer.aread()
        await client.aclose()
        raise Problem(next((code for code in ("not_his", "nothing_open") if code.encode() in found), "stopped"))

    async def pictures():
        try:
            async for each in answer.aiter_raw():
                yield each
        except httpx.HTTPError:
            return
        finally:
            await answer.aclose()
            await client.aclose()

    return pictures()


def hand_over_page(arguments, ctx):
    why, what = str(arguments.get("why") or ""), str(arguments.get("what") or "")
    if ctx.brain == "session":
        return through_hub("/v1/browser/hand-over", {"why": why, "what": what}, ctx, 60)
    return hand_over(why, what, turn_of(ctx))


