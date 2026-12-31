"""The purchase flow every shop shares: find, quote, approval, place, track.

    find      search() asks one provider and keeps its offers for an hour under short ids
    quote     quote() has the provider build a real cart and read the checkout's own total, then the
              hub itself asks the owner with an approval card (shop, merchant, items, total, quote id),
              so the brain never writes the numbers he approves
    approval  confirm() places nothing unless that exact question holds his yes: answered, by the yes
              option, not by a standing rule, after the quote was made, with the same quote id and total
              on the card. There is no Always for spending
    place     just before paying the cart is read again; a total that moved is a new quote and a new
              question, never a silent charge. Caps from local.env hold per order and per day
    track     a placed order is a task card the hub keeps up to date until it is delivered

Every step, refused or done, is one JSON line in audit.jsonl beside the state, so what was tried and
what was bought can always be read back. No card data exists here: the shop pays with what his account
holds. State lives in ~/.local/state/diablo/purchases (DIABLO_PURCHASE_STATE), shared by the hub and
each brain's MCP server through a file lock.
"""

import contextlib
import dataclasses
import datetime as dt
import fcntl
import json
import logging
import os
import secrets
import time
from pathlib import Path

from .... import localenv, lockguard, questions, session
from . import providers
from .base import FINISHED, Bought, Cart, HisTurn, Line, Offer, ProviderError

log = logging.getLogger(__name__)

OFFER_TTL_S = 3600
QUOTE_TTL_S = 600
KEEP_S = 7 * 86400
TRACK_EVERY_S = 60
TRACK_MAX_S = 4 * 3600
ORDER_CAP_KR = 300
DAY_CAP_KR = 500
SHOWN_OFFERS = 8
SAID_CHARS = 200
YES = "Yes, buy it"
NO = "No, don't buy it"
OPEN_QUOTES = ("asked",)
UNSURE_QUOTES = ("placing", "unknown")
MAYBE = "it may have gone through, so never buy it again on your own. He can see at the shop or his bank whether it did"
STEPS = {"placed": "Ordered", "preparing": "Being prepared", "on_the_way": "On the way",
         "delivered": "Delivered", "cancelled": "Cancelled", "unknown": "Ordered, no news yet"}


def state_dir():
    return Path(os.environ.get("DIABLO_PURCHASE_STATE") or Path.home() / ".local" / "state" / "diablo" / "purchases").expanduser()


@contextlib.contextmanager
def store():
    """The state, read under one file lock across every process, written back only when it changed."""
    folder = state_dir()
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(folder / "state.lock", "a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            data = json.loads((folder / "state.json").read_text())
        except (OSError, ValueError):
            data = {}
        data = data if isinstance(data, dict) else {}
        for key in ("offers", "quotes", "orders"):
            if not isinstance(data.get(key), dict):
                data[key] = {}
        before = json.dumps(data, sort_keys=True)
        yield data
        prune(data)
        if json.dumps(data, sort_keys=True) == before:
            return
        temp = folder / "state.json.tmp"
        temp.write_text(json.dumps(data, indent=1))
        os.chmod(temp, 0o600)
        os.replace(temp, folder / "state.json")


def prune(data, now=None):
    now = time.time() if now is None else now
    data["offers"] = {k: v for k, v in data["offers"].items() if now - v.get("created", 0) < OFFER_TTL_S}
    data["quotes"] = {k: v for k, v in data["quotes"].items() if now - v.get("created", 0) < KEEP_S}
    data["orders"] = {k: v for k, v in data["orders"].items() if now - v.get("placed_at", 0) < KEEP_S}


def audit(event, **fields):
    folder = state_dir()
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = folder / "audit.jsonl"
    entry = {"ts": round(time.time(), 3), "event": event, **fields}
    fresh = not path.exists()
    with open(path, "a") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    if fresh:
        os.chmod(path, 0o600)
    return entry


def audit_lines(limit=50):
    try:
        lines = (state_dir() / "audit.jsonl").read_text().splitlines()
    except OSError:
        return []
    out = []
    for line in lines[-limit:]:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def kr(minor):
    whole, part = divmod(int(minor), 100)
    return f"{whole} kr" if not part else f"{whole}.{part:02d} kr"


def money(minor, currency="DKK"):
    if currency == "DKK":
        return kr(minor)
    whole, part = divmod(int(minor), 100)
    return f"{whole}.{part:02d} {currency}"


def worth(cart):
    """What a cart, as it is or as it was kept, takes of his caps in øre."""
    held = cart if isinstance(cart, dict) else dataclasses.asdict(cart)
    return int(held.get("worth") or held.get("total") or 0)


def _cap(key, default):
    try:
        return max(0, int(float(localenv.get(key) or default) * 100))
    except (TypeError, ValueError):
        return default * 100


def caps():
    """(per order, per day) in øre, from DIABLO_PURCHASE_ORDER_CAP_KR and DIABLO_PURCHASE_DAY_CAP_KR."""
    return _cap("DIABLO_PURCHASE_ORDER_CAP_KR", ORDER_CAP_KR), _cap("DIABLO_PURCHASE_DAY_CAP_KR", DAY_CAP_KR)


def spent_today(data, now=None):
    """What his orders today cost, counting a quote that is being paid for right now."""
    now = time.time() if now is None else now
    today = dt.date.fromtimestamp(now)
    placed = sum(worth(order) for order in data["orders"].values()
                 if dt.date.fromtimestamp(order.get("placed_at") or 0) == today and order.get("state") != "cancelled")
    paying = sum(worth(held.get("cart") or {}) for held in data["quotes"].values()
                 if held.get("state") in ("placing", "his", "unknown") and dt.date.fromtimestamp(held.get("placing_at") or 0) == today)
    return placed + paying


def over_cap(data, total, now=None):
    """Why a total may not be spent now, or None."""
    order_cap, day_cap = caps()
    if total > order_cap:
        return f"{kr(total)} is over his cap of {kr(order_cap)} an order"
    spent = spent_today(data, now)
    if spent + total > day_cap:
        return f"{kr(total)} on top of {kr(spent)} today goes over his cap of {kr(day_cap)} a day"
    return None


def provider_of(name):
    found = providers.get(name)
    if found is None:
        names = ", ".join(sorted(providers.all())) or "none"
        raise ProviderError(f"no shop called {name or 'that'}; there is {names}")
    return found


def provider_for(quote_id):
    """The provider a quote is of, or None."""
    with store() as data:
        held = data["quotes"].get(str(quote_id or "").strip()) or {}
    return providers.get(held.get("provider"))


def _cart(raw):
    raw = dict(raw)
    raw["lines"] = [Line(**line) if isinstance(line, dict) else line for line in raw.get("lines") or []]
    return Cart(**raw)


def items_text(cart):
    parts = []
    for line in cart.lines:
        extra = f" ({', '.join(line.options)})" if line.options else ""
        parts.append(f"{line.quantity} x {line.title}{extra}" if line.quantity else f"{line.title}{extra}")
    return "; ".join(parts)


def total_text(cart):
    fees = cart.total - cart.subtotal
    text = f"{money(cart.total, cart.currency)} ({money(cart.subtotal, cart.currency)} items, {money(fees, cart.currency)} fees)" if fees else money(cart.total, cart.currency)
    return f"{text}, about {kr(worth(cart))}" if cart.currency != "DKK" else text


def search(provider_name, query, constraints=None, now=None):
    now = time.time() if now is None else now
    provider = provider_of(provider_name)
    constraints = dict(constraints or {})
    offers = provider.search(query, constraints)
    order_cap, _ = caps()
    affordable = [o for o in offers if o.estimate <= order_cap]
    left_out = len(offers) - len(affordable)
    listed = []
    with store() as data:
        for offer in affordable[:SHOWN_OFFERS]:
            offer_id = "o" + secrets.token_hex(3)
            data["offers"][offer_id] = {"provider": provider.NAME, "created": now, "offer": dataclasses.asdict(offer)}
            listed.append((offer_id, offer))
    lines = []
    if not listed:
        lines.append(f"Nothing on {provider.TITLE} fits{f' for {query}' if query else ''} right now.")
    else:
        lines.append(f"{provider.TITLE}, cheapest first by the estimated total he would pay. Each offer id works for "
                     f"an hour with purchase_quote:")
        for offer_id, offer in listed:
            bits = [f"about {kr(offer.estimate)} total", f"{offer.title} at {offer.merchant}", f"item {kr(offer.price)}"]
            if offer.eta:
                bits.append(offer.eta)
            line = f"{offer_id}: " + ", ".join(bits)
            lines.append(line + (f": {offer.detail}" if offer.detail else ""))
    if left_out:
        lines.append(f"Left out {left_out} that cost more than his cap of {kr(order_cap)} an order.")
    for note in constraints.get("notes") or []:
        lines.append(note)
    return "\n".join(lines)


def _short(text, limit):
    return text if len(text) <= limit else f"{text[:limit - 1].rstrip()}…"


def _ask_card(quote_id, provider, cart):
    total, items = money(cart.total, cart.currency), items_text(cart)
    shop = [{"label": "Shop", "value": cart.merchant}] if provider.OPEN_PAGE else [{"label": "Shop", "value": provider.TITLE}, {"label": "Merchant", "value": cart.merchant}]
    short = "" if cart.adds or not cart.lines else ". They do not add up to the total"
    long = provider.OPEN_PAGE and len(items) + len(short) > questions.FIELD_VALUE_CHARS
    fields = [*shop, {"label": "Items", "value": f"{len(cart.lines)}, listed below{short}" if long else f"{items}{short}" if items else "Not listed on the page"}, {"label": "Total", "value": total_text(cart)}]
    if provider.OPEN_PAGE:
        fields.append({"label": "Delivery", "value": f"{_short(cart.eta, 70) or 'No date on the page'}, to {_short(cart.to, 120) or 'an address the page does not show'}"})
    elif cart.eta:
        fields.append({"label": "Delivery", "value": cart.eta})
    if cart.note:
        fields.append({"label": "Note", "value": cart.note})
    fields.append({"label": "Quote", "value": quote_id})
    what = f"Buy {items} from {cart.merchant} for {total}?"
    return {
        "header": "Buy it?",
        "question": what if items and len(what) <= SAID_CHARS else f"Buy this from {cart.merchant} for {total}?",
        "options": [{"label": YES, "description": f"Pays {total} now" if provider.OPEN_PAGE else f"Orders it now and pays {total} with his saved {provider.TITLE} payment"},
                    {"label": NO, "description": "Nothing is ordered"}],
        "allow_text": False,
        "harmless": False,
        "money": True,
        "approval": {"approve": 1, "fields": fields, **({"body": items.replace("; ", "\n")} if long else {})},
    }


def _new_quote(provider, cart, ask, offer_id=None, replaces=None, now=None):
    """Stores a quote for cart and asks him about it. Returns (quote id, question id)."""
    now = time.time() if now is None else now
    quote_id = "pq" + secrets.token_hex(4)
    card = _ask_card(quote_id, provider, cart)
    try:
        question = ask(card, QUOTE_TTL_S)
    except ValueError as error:
        log.info("no card for quote %s: %s", quote_id, error)
        question = None
    if not question or not question.get("id"):
        provider.discard(cart)
        audit("ask_failed", quote=quote_id, provider=provider.NAME, merchant=cart.merchant, total=cart.total)
        raise ProviderError("the hub could not ask him, so nothing was quoted")
    with store() as data:
        data["quotes"][quote_id] = {
            "id": quote_id, "provider": provider.NAME, "offer": offer_id, "created": now, "expires": now + QUOTE_TTL_S,
            "state": "asked", "question": question["id"], "cart": dataclasses.asdict(cart),
            "total_text": total_text(cart), "replaces": replaces,
        }
    audit("asked", quote=quote_id, question=question["id"], provider=provider.NAME, merchant=cart.merchant,
          items=items_text(cart), total=cart.total, replaces=replaces)
    return quote_id, question["id"]


def quote(offer_id, choices=None, ask=None, now=None, provider_name=None):
    """Quotes an offer of a search, or with the name of a provider that buys on the open page, what is in the cart there."""
    now = time.time() if now is None else now
    if provider_name and provider_of(provider_name).OPEN_PAGE:
        provider, offer = provider_of(provider_name), Offer(title="", merchant="", price=0, estimate=0)
        offer_id = None
    else:
        with store() as data:
            held = data["offers"].get(str(offer_id or "").strip())
        if not held:
            return "No such offer, or it is over an hour old. Search again with purchase_search."
        provider, offer = provider_of(held["provider"]), Offer(**held["offer"])
    if provider.ready():
        return f"Not quoted: {provider.ready()}."
    try:
        cart = provider.build_cart(offer, dict(choices or {}))
    except Bought as error:
        audit("quote_failed", offer=offer_id, provider=provider.NAME, merchant=offer.merchant, reason=str(error))
        return f"Not quoted: {error}. Do not buy it again; purchase_status lists what was bought."
    except ProviderError as error:
        audit("quote_failed", offer=offer_id, provider=provider.NAME, merchant=offer.merchant, reason=str(error))
        return f"Not quoted: {error}. Nothing was ordered."
    with store() as data:
        refused = over_cap(data, worth(cart), now) if cart.currency == "DKK" or cart.worth else f"the cart is in {cart.currency}, and his caps are in DKK"
    if refused:
        provider.discard(cart)
        audit("over_cap", offer=offer_id, provider=provider.NAME, merchant=cart.merchant, total=cart.total, reason=refused)
        return f"Not quoted: {refused}. Nothing was ordered; tell him, and he can raise the cap in local.env on the hub."
    try:
        quote_id, question_id = _new_quote(provider, cart, ask, offer_id, now=now)
    except ProviderError as error:
        return f"Not quoted: {error}."
    return (f"Quote {quote_id}: {items_text(cart) or 'a cart whose items the page does not name'} from {cart.merchant}, {total_text(cart)}"
            + (f", {cart.eta}" if cart.eta else "") + f". The hub asked him as question {question_id} with the "
            "card showing exactly this. End your turn with at most one short line. Only when his answer comes back "
            f"as [answer to question {question_id}: {YES}] call purchase_confirm with quote_id {quote_id}. It "
            f"expires in {QUOTE_TTL_S // 60} minutes.")


def _shown(provider, cart):
    """What of a cart his yes is about. How soon food comes moves all the time; on the page of a shop the delivery counts too."""
    held = (cart.total, cart.currency, cart.merchant, cart.note, items_text(cart))
    return (*held, cart.eta, cart.to, cart.ref.get("digest")) if provider.OPEN_PAGE else held


def approval_problem(found, quote_id, held):
    """Why the stored question is not his yes to this exact quote, or None when it is."""
    if found is None:
        return "the approval question is gone"
    approval = found.get("approval") or {}
    fields = {f.get("label"): f.get("value") for f in approval.get("fields") or []}
    if fields.get("Quote") != quote_id or fields.get("Total") != held.get("total_text"):
        return "the approval card does not show this quote"
    if found.get("state") == "pending":
        return "he has not answered yet"
    if found.get("state") != "answered":
        return f"his approval is {found.get('state')}"
    answer = found.get("answer") or {}
    if answer.get("always") or answer.get("source") == "always":
        return "a standing approval never counts for spending"
    if answer.get("choices") != [approval.get("approve")] or answer.get("text"):
        return "he did not say yes"
    if float(answer.get("at") or 0) < held.get("created", 0):
        return "the yes is older than the quote"
    return None


def _set(quote_id, expect, **fields):
    """Moves a quote on, only from the state expected. The quote, or None when it moved meanwhile."""
    with store() as data:
        held = data["quotes"].get(quote_id)
        if held is None or held.get("state") not in expect:
            return None
        held.update(fields)
        return dict(held)


def confirm(quote_id, ask=None, look=None, save_task=None, conv=None, now=None, guard=None, hand=None):
    """Places the order for an approved quote. look(question id) reads the stored question, and hand(provider, cart, why) asks him to
    do the rest himself where a shop wants that."""
    now = time.time() if now is None else now
    quote_id = str(quote_id or "").strip()
    conv = conv or session.told("DIABLO_CONVERSATION") or "main"
    state = lockguard.armed(guard or conv)
    if state.get("restricted"):
        audit("refused", quote=quote_id, reason="locked desk")
        return lockguard.reason("purchase_confirm", state.get("screen") or "locked", state.get("host") or "", state.get("kind") or "")
    with store() as data:
        held = dict(data["quotes"].get(quote_id) or {})
        order = next((dict(o) for o in data["orders"].values() if o.get("quote") == quote_id), None)
    if not held:
        return "No such quote. Make one with purchase_quote; it asks him."
    if order:
        return f"Already ordered: {order['provider_title']} order for {money(order['total'], order.get('currency') or 'DKK')}, on its card."
    if held["state"] == "his":
        return _finish(quote_id, held, save_task, now)
    if held["state"] in UNSURE_QUOTES:
        return f"Not sure it was ordered: quote {quote_id} is {held['state']}, and {MAYBE}."
    if held["state"] not in OPEN_QUOTES:
        return f"Not ordered: quote {quote_id} is {held['state']}. Quote again if he still wants it."
    provider = provider_of(held["provider"])
    cart = _cart(held["cart"])
    if now >= held["expires"]:
        _set(quote_id, OPEN_QUOTES, state="expired")
        provider.discard(cart)
        audit("expired", quote=quote_id, provider=provider.NAME, total=cart.total)
        return "Not ordered: the quote ran out. Quote again with purchase_quote, which asks him again."
    problem = approval_problem(look(held["question"]) if look else None, quote_id, held)
    if problem:
        audit("refused", quote=quote_id, provider=provider.NAME, total=cart.total, reason=problem)
        return f"Not ordered: {problem}. Only his yes on the card for quote {quote_id} buys it."
    with store() as data:
        refused = over_cap(data, worth(cart), now)
    if refused:
        _set(quote_id, OPEN_QUOTES, state="over_cap")
        provider.discard(cart)
        audit("over_cap", quote=quote_id, provider=provider.NAME, total=cart.total, reason=refused)
        return f"Not ordered: {refused}."
    try:
        fresh = provider.refresh(cart)
    except Bought as error:
        _set(quote_id, OPEN_QUOTES, state="unknown", placing_at=now, reason=str(error))
        audit("unknown", quote=quote_id, provider=provider.NAME, total=cart.total, reason=str(error))
        return f"Not sure it was ordered: {error}, and that was not done here. Tell him in one line: {MAYBE}."
    except ProviderError as error:
        audit("refresh_failed", quote=quote_id, provider=provider.NAME, total=cart.total, reason=str(error))
        return f"Not ordered: {error}. Nothing was charged."
    if _shown(provider, fresh) != _shown(provider, cart):
        if _set(quote_id, OPEN_QUOTES, state="changed") is None:
            return f"Not ordered: quote {quote_id} changed meanwhile."
        audit("price_changed", quote=quote_id, provider=provider.NAME, approved=cart.total, now_total=fresh.total)
        with store() as data:
            refused = over_cap(data, worth(fresh), now)
        if refused:
            return f"Not ordered: the checkout now says {total_text(fresh)}, and {refused}."
        try:
            new_id, question_id = _new_quote(provider, fresh, ask, held.get("offer"), replaces=quote_id, now=now)
        except ProviderError as error:
            return f"Not ordered: the total moved from {total_text(cart)} to {total_text(fresh)}, and {error}."
        return (f"Not ordered: the checkout now says {total_text(fresh)} where he approved {total_text(cart)}, or something else on the card changed. "
                f"The hub asked him again as question {question_id} for quote {new_id}. End your turn with one short "
                "line saying the order changed.")
    with store() as data:
        current = data["quotes"].get(quote_id)
        if current is None or current.get("state") not in OPEN_QUOTES:
            return f"Not ordered: quote {quote_id} is already being placed."
        refused = over_cap(data, worth(fresh), now)
        current.update(state="over_cap" if refused else "placing", placing_at=now)
    if refused:
        provider.discard(cart)
        audit("over_cap", quote=quote_id, provider=provider.NAME, total=fresh.total, reason=refused)
        return f"Not ordered: {refused}."
    audit("placing", quote=quote_id, provider=provider.NAME, merchant=cart.merchant, total=cart.total)
    try:
        placed = provider.place_order(fresh)
    except ProviderError as error:
        _set(quote_id, ("placing",), state="failed", reason=str(error))
        audit("failed", quote=quote_id, provider=provider.NAME, total=cart.total, reason=str(error))
        return (f"Not ordered: {error}. Tell him plainly; if it is unclear whether it went through, he checks the "
                f"{provider.TITLE} app before asking again.")
    except HisTurn as turn:
        _set(quote_id, ("placing",), state="his", reason=str(turn), pressed=turn.pressed, **({"cart": dataclasses.asdict(turn.cart)} if turn.cart else {}))
        audit("his_turn", quote=quote_id, provider=provider.NAME, total=cart.total, reason=str(turn), pressed=turn.pressed)
        return (f"Not finished: the shop wants something only he can give. {hand(provider, cart, str(turn)) if hand else 'Tell him to finish it on the page.'} "
                f"After his Done call purchase_confirm with quote_id {quote_id} again, which only looks how it went and pays nothing.")
    except Exception as error:
        log.exception("placing quote %s", quote_id)
        _set(quote_id, ("placing",), state="unknown", reason=repr(error)[:200])
        audit("unknown", quote=quote_id, provider=provider.NAME, total=cart.total, reason=repr(error)[:200])
        return (f"Not sure it was ordered: {provider.TITLE} answered in a way the hub could not read. Tell him in one "
                f"line to check the {provider.TITLE} app, and do not try again on your own.")
    return _ordered(quote_id, provider, cart, placed, save_task, now)


def _finish(quote_id, held, save_task, now):
    """How the order ended that he had to finish himself."""
    provider, cart = provider_of(held["provider"]), _cart(held["cart"])
    try:
        placed = provider.finish(cart)
    except ProviderError as error:
        return f"Not known yet: {error}."
    except Exception as error:
        log.info("quote %s after he had it: %s", quote_id, error)
        _set(quote_id, ("his",), state="unknown", reason=repr(error)[:200])
        audit("unknown", quote=quote_id, provider=provider.NAME, total=cart.total, reason=repr(error)[:200])
        return "Not sure it was ordered: the page does not say so. Ask him in one line whether it went through, and do not try again on your own."
    if placed is None:
        _set(quote_id, ("his",), state="not_paid")
        audit("not_paid", quote=quote_id, provider=provider.NAME, total=cart.total)
        return "Not ordered: the button that pays is still there, so he did not pay. Quote again if he still wants it."
    return _ordered(quote_id, provider, cart, placed, save_task, now)


def _ordered(quote_id, provider, cart, placed, save_task, now):
    task_id = f"purchase-{quote_id}"
    order = {"id": placed.order_id, "quote": quote_id, "provider": provider.NAME, "provider_title": provider.TITLE,
             "merchant": cart.merchant, "items": items_text(cart) or "Unnamed items", "total": cart.total, "currency": cart.currency, "worth": worth(cart), "placed_at": now,
             "state": "placed", "known": placed.known and provider.TRACKS, "tracked": provider.TRACKS, "eta": placed.eta or cart.eta, "task": task_id, "checked": now}
    with store() as data:
        data["quotes"][quote_id].update(state="placed", order=placed.order_id)
        data["orders"][f"{provider.NAME}:{placed.order_id if provider.TRACKS and placed.order_id else quote_id}"] = order
    audit("placed", quote=quote_id, provider=provider.NAME, order=placed.order_id, merchant=cart.merchant,
          items=items_text(cart), total=cart.total, known=placed.known)
    card(order, save_task)
    when = f", {order['eta']}" if order["eta"] else ""
    if not provider.TRACKS:
        number = f", order {placed.order_id}" if placed.order_id else ", and the shop named no order number"
        return f"Ordered at {cart.merchant} for {money(cart.total, cart.currency)}{number}. Say it in one line. The shop mails him the rest, and nothing follows the delivery."
    if not placed.known:
        return (f"Ordered at {cart.merchant} for {kr(cart.total)}, but {provider.TITLE} did not name the order, so its "
                f"card cannot follow it. Tell him in one line to watch the {provider.TITLE} app.")
    return f"Ordered: {items_text(cart)} from {cart.merchant}, {kr(cart.total)}{when}. Its task card follows the delivery; say it in one line."


def card(order, save_task=None):
    if save_task is None:
        from .... import tasks
        save_task = tasks.save
    state = order.get("state") or "placed"
    task_state = "done" if state == "delivered" or not order.get("tracked", True) else "failed" if state == "cancelled" else "working"
    step = order.get("step") or STEPS.get(state, "Ordered")
    if order.get("eta") and task_state == "working":
        step = f"{step}, {order['eta']}"
    fields = {"title": f"{order['provider_title']}: {order['merchant']}", "kind": "partner", "state": task_state,
              "step": step, "source": f"purchase:{order['provider']}",
              "result": f"{order['items']}, {money(order['total'], order.get('currency') or 'DKK')}"}
    try:
        return save_task(order["task"], fields)
    except Exception:
        log.exception("could not keep the card for order %s", order.get("id"))
        return None


def track(now=None, save_task=None, force=False):
    """Reads every open order's status once it is due and keeps its card true. Returns the orders read."""
    now = time.time() if now is None else now
    with store() as data:
        due = [(key, dict(order)) for key, order in data["orders"].items()
               if order.get("state") not in FINISHED and order.get("known", True)
               and (force or now - order.get("checked", 0) >= TRACK_EVERY_S)]
    read = []
    for key, order in due:
        if now - order.get("placed_at", now) > TRACK_MAX_S:
            changes = {"state": "delivered", "step": "No update in a while, likely delivered"}
        else:
            provider = providers.get(order["provider"])
            if provider is None:
                continue
            try:
                status = provider.order_status(order["id"])
            except ProviderError as error:
                log.info("order %s status: %s", order["id"], error)
                with store() as data:
                    if key in data["orders"]:
                        data["orders"][key]["checked"] = now
                continue
            changes = {"state": status.state if status.state != "unknown" else order["state"],
                       "step": status.step or STEPS.get(status.state, ""), "eta": status.eta or order.get("eta")}
        with store() as data:
            if key not in data["orders"]:
                continue
            before = dict(data["orders"][key])
            data["orders"][key].update(changes, checked=now)
            order = dict(data["orders"][key])
        if (before.get("state"), before.get("step"), before.get("eta")) != (order["state"], order.get("step"), order.get("eta")):
            if order["state"] != before.get("state"):
                audit("status", order=order["id"], provider=order["provider"], state=order["state"])
            card(order, save_task)
        read.append(order)
    return read


def open_orders():
    with store() as data:
        return [dict(o) for o in data["orders"].values() if o.get("state") not in FINISHED and o.get("known", True)]


def status(order_id=None, save_task=None, now=None):
    now = time.time() if now is None else now
    with store() as data:
        orders = sorted(data["orders"].values(), key=lambda o: -o.get("placed_at", 0))
        quotes = sorted(data["quotes"].values(), key=lambda q: -q.get("created", 0))
        spent = spent_today(data, now)
    wanted = str(order_id or "").strip()
    if wanted:
        orders = [o for o in orders if wanted in (o.get("id"), o.get("quote"))]
        if not orders:
            held = next((q for q in quotes if q["id"] == wanted), None)
            if held:
                unsure = f" Nobody can tell whether it was ordered: {MAYBE}." if held["state"] in UNSURE_QUOTES else ""
                return f"Quote {wanted}: {held['state']}, {total_text(_cart(held['cart']))} at {_cart(held['cart']).merchant}.{unsure}"
            return f"No order or quote {wanted}."
        if orders[0].get("state") not in FINISHED and orders[0].get("known", True):
            track(now, save_task, force=True)
            with store() as data:
                orders = [o for o in data["orders"].values() if wanted in (o.get("id"), o.get("quote"))] or orders
    loose = [] if wanted else [q for q in quotes if q["state"] in (*UNSURE_QUOTES, "his")]
    if not orders and not loose:
        open_ = [q for q in quotes if q["state"] in OPEN_QUOTES and q["expires"] > now]
        if open_:
            return f"No orders yet; quote {open_[0]['id']} waits on his answer."
        return "No orders in the last week."
    lines = []
    for held in loose[:5]:
        cart = _cart(held["cart"])
        ends = "waits for him to finish it on the page" if held["state"] == "his" else f"nobody can tell whether it was ordered: {MAYBE}"
        lines.append(f"{dt.datetime.fromtimestamp(held.get('placing_at') or held['created']).strftime('%a %H:%M')}: {items_text(cart) or 'Unnamed items'} from {cart.merchant}, {total_text(cart)}: {ends}")
    for order in orders[:5]:
        when = dt.datetime.fromtimestamp(order["placed_at"]).strftime("%a %H:%M")
        step = order.get("step") or STEPS.get(order["state"], order["state"])
        eta = f", {order['eta']}" if order.get("eta") and order["state"] not in FINISHED else ""
        lines.append(f"{when}: {order['items']} from {order['merchant']} on {order['provider_title']}, "
                     f"{money(order['total'], order.get('currency') or 'DKK')}: {step}{eta}")
    order_cap, day_cap = caps()
    lines.append(f"Spent today {kr(spent)} of his {kr(day_cap)} a day; {kr(order_cap)} at most an order.")
    return "\n".join(lines)
