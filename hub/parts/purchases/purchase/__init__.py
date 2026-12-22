"""Buying things for the owner: one flow for every shop, each shop a provider. docs/purchases.md.

The tools are provider-agnostic and take a provider name; hub/parts/purchases/purchase/flow.py holds the
flow and its rules, hub/parts/purchases/purchase/providers/ the shops.
"""

import asyncio
import logging
import os

from .... import doors, loops, owner
from . import flow, providers
from .base import ProviderError

log = logging.getLogger(__name__)

ID = "purchase"
TITLE = "Purchases"
CACHES = ()
DEFAULT_PROVIDER = "ubereats"
QUANTITY_MAX = 5


def _names():
    return sorted(providers.all()) or [DEFAULT_PROVIDER]


def _shops():
    return "; ".join(f"{p.NAME} ({p.WHAT})" for _, p in sorted(providers.all().items())) or DEFAULT_PROVIDER


PROVIDER_ARG = {"type": "string", "enum": _names(), "description": f"the shop: {_shops()}. Default {DEFAULT_PROVIDER}"}

TOOLS = owner.fill_all([
    {
        "name": "purchase_search",
        "description": (
            "Find something {owner} could buy from a shop, as offers with short ids, cheapest first by the estimated "
            "total he would pay. The first step of buying anything: \"order me a pizza\" or \"find me a cheap poke "
            "bowl\" is purchase_search. His taste profile's food dislikes are left out by itself; avoid takes anything "
            "else he does not want this time. Offers over his per order cap are "
            "left out. Pick the one that best fits what he asked, his taste and his tight budget, then purchase_quote it. "
            "It buys nothing. With provider web there is no search: it tells how to buy from any other shop."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "provider": PROVIDER_ARG,
                "query": {"type": "string", "description": "what he wants, like \"pepperoni pizza\" or \"sushi\""},
                "max_kr": {"type": "integer", "description": "the most he wants to pay in total, in kroner"},
                "avoid": {"type": "array", "items": {"type": "string"},
                          "description": "words of things he does not want, like mushrooms or bell pepper"},
                "where": {"type": "string", "enum": ["home", "phone"], "description": "deliver home (default) or where his phone is"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "purchase_quote",
        "description": (
            "Build a real cart for one offer from purchase_search and read the shop's own total, then the hub asks "
            "{owner} with an approval card showing the shop, merchant, items and total. You never ask about a "
            "purchase yourself and never call ask_user for it. options names choices on the item, like a crust or a "
            "size; required ones he did not name get the cheapest. With provider web it takes no offer: it quotes what is in the "
            "cart on the page open in your browser, which has to be the last one before paying. End your turn after it with one short line."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "offer_id": {"type": "string", "description": "the offer id from purchase_search"},
                "provider": {"type": "string", "enum": ["web"], "description": "web, for the page open in your browser"},
                "options": {"type": "array", "items": {"type": "string"}, "description": "choices on the item, by their names"},
                "quantity": {"type": "integer", "description": f"how many, 1 to {QUANTITY_MAX}, default 1"},
            },
        },
    },
    {
        "name": "purchase_confirm",
        "description": (
            "Place the order for a quote, paid with the payment method saved on his account at that shop. Call it "
            "only after his answer to that quote's own card came back as yes. The hub checks that recorded yes, the "
            "caps, and the total at checkout itself; when the total moved it asks him again instead of buying, so say that in a line. A plain spoken yes that did not answer the card does not count: tell him to tap Yes, buy it or say it. Never retry a failed order; when it is unclear whether it went through, he checks the shop's app."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"quote_id": {"type": "string", "description": "the quote id from purchase_quote"}},
            "required": ["quote_id"],
        },
    },
    {
        "name": "purchase_status",
        "description": (
            "Where his orders are now: placed, being prepared, on the way or delivered, with what was spent today "
            "against his caps. id narrows it to one order or quote. Each placed order also has a task card."
        ),
        "inputSchema": {"type": "object", "properties": {"id": {"type": "string", "description": "an order or quote id"}}},
    },
])


def _asker(conv):
    def ask(card, ttl_s):
        from .... import questions

        return questions.ask(conv, card, ttl_s=ttl_s)
    return ask


def _look_here(question_id):
    from .... import questions

    return questions.get(question_id)


def call(name, arguments, ask=None, look=None, save_task=None, conv=None, guard=None, hand=None):
    """ask, look and save_task reach the hub's questions and task cards; conv is the turn's conversation,
    which the approval card is asked in and whose lock state counts."""
    arguments = arguments or {}
    conv = conv or os.environ.get("DIABLO_CONVERSATION") or "main"
    ask = ask or _asker(conv)
    try:
        if name == "purchase_search":
            constraints = {k: arguments.get(k) for k in ("max_kr", "avoid", "where") if arguments.get(k) not in (None, "", [])}
            return flow.search(arguments.get("provider") or DEFAULT_PROVIDER, str(arguments.get("query") or ""), constraints)
        if name == "purchase_quote" and doors.room(conv):
            return f"Not quoted: {doors.ELSEWHERE}."
        if name == "purchase_quote":
            try:
                quantity = min(max(int(arguments.get("quantity") or 1), 1), QUANTITY_MAX)
            except (TypeError, ValueError):
                quantity = 1
            options = arguments.get("options") or []
            options = [str(o) for o in (options if isinstance(options, list) else [options]) if str(o).strip()]
            return flow.quote(arguments.get("offer_id"), {"options": options, "quantity": quantity, "conv": conv}, ask=ask, provider_name=arguments.get("provider"))
        if name == "purchase_confirm":
            return flow.confirm(arguments.get("quote_id"), ask=ask, look=look or _look_here, save_task=save_task, conv=conv, guard=guard, hand=hand)
        if name == "purchase_status":
            return flow.status(arguments.get("id"), save_task=save_task)
    except ProviderError as error:
        return f"not available: {error}"
    raise LookupError(name)


def panel(section):
    return []


async def run(every=flow.TRACK_EVERY_S):
    """The hub's loop that keeps placed orders' cards true until they are delivered."""
    while True:
        try:
            if await asyncio.to_thread(flow.open_orders):
                await asyncio.to_thread(flow.track)
        except Exception:
            log.exception("purchase tracking failed")
        if not await loops.rest(every):
            return


def on_open_page(name, arguments):
    """Whether a call is about buying on the page that is open in his browser."""
    if name == "purchase_quote":
        found = providers.get(arguments.get("provider"))
    elif name == "purchase_confirm":
        found = flow.provider_for(arguments.get("quote_id"))
    else:
        return False
    return bool(found and found.OPEN_PAGE)


def buy_on_page(name, arguments, turn):
    """A purchase on the open page, in the hub itself: only there may he be asked on a card that needs a paired device."""
    from .... import questions

    def ask(card, ttl_s):
        return questions.ask(turn.conv, card, ttl_s=ttl_s, turn=turn.key or None, origin=turn.origin, persona=turn.persona, paired=True)

    return call(name, arguments, ask=ask, conv=turn.conv, guard=turn.guard, hand=lambda provider, cart, why: provider.hand_over(cart, turn, why))


def call_tool(name, arguments, ctx):
    if on_open_page(name, arguments):
        from ...browser import calls

        if ctx.brain == "session":
            return calls.through_hub("/v1/purchases/page", {"tool": name, "arguments": arguments}, ctx, 200)
        return buy_on_page(name, arguments, calls.turn_of(ctx))
    return call(name, arguments, ask=ctx.ask_card, save_task=ctx.save_task, conv=ctx.conv)
