"""Uber Eats: food delivered from restaurants, bought with his logged-in Uber Eats session.

Search is the food module's own read of what is open and delivers to him now (hub/parts/food/food.py),
so its cache, its captcha backoff and its cheapest-total ranking hold here too. A cart is a draft order
on his account with the item's choices filled in the way his past orders carry them; its subtotal, fees
and total come from the checkout itself, never from an estimate. Placing pays with the payment method
his account has selected, read at the moment of paying and never kept. His food dislikes come from
the taste profile (hub/parts/taste/taste.py), plus whatever the brain passes in avoid.
"""

import uuid
from pathlib import Path

from ..... import components, parts
from ....food import food
from ..base import Cart, Line, Offer, Placed, Provider, ProviderError, Status

CURRENCY = "DKK"
PAYLOADS = ["fareBreakdown", "total", "cartItems", "orderItems", "eta", "paymentProfiles", "subtotal"]
TRANSLATE = {
    "mushroom": ("champignon", "svamp"), "bell pepper": ("peberfrugt",), "pepper": ("peberfrugt",),
    "potato": ("kartof",), "salad": ("salat",), "onion": ("løg",), "olive": ("oliven",),
    "pineapple": ("ananas",), "fish": ("fisk",), "shrimp": ("reje",), "tuna": ("tun",), "cheese": ("ost",),
    "chicken": ("kylling",), "pork": ("svin", "flæsk"), "beef": ("okse",), "egg": ("æg",), "corn": ("majs",),
}
PHASES = (
    ("cancelled", ("CANCEL", "FAILED", "REJECT")),
    ("delivered", ("DELIVERED", "COMPLETE", "FINISHED")),
    ("on_the_way", ("ROUTE", "PICKED", "DRIVING", "ON_THE_WAY", "BEGINTRIP", "ARRIV", "DROPOFF", "COURIER")),
    ("preparing", ("PREPAR", "ACCEPT", "READY", "ASSIGN", "OFFER", "COOK", "CONFIRM")),
    ("placed", ("CREATE", "PLACE", "PENDING", "SUBMIT")),
)
PHASE_KEYS = ("orderPhase", "phase", "orderStatus", "status", "state", "orderState")


def words_of(avoid):
    out = []
    for word in avoid or []:
        word = " ".join(str(word or "").lower().split())
        if not word:
            continue
        stem = word[:-1] if word.endswith("s") and len(word) > 3 else word
        out.append(stem)
        out.extend(TRANSLATE.get(stem, ()))
    return out


def names(word, text):
    low = f" {str(text or '').lower()} "
    return any(f"{sep}{word}" in low for sep in (" ", "-", "(", ",", "/"))


def taste_rules():
    """His food dislikes from the taste profile, the same rules food_delivery_options goes by."""
    taste = parts.other("taste", "taste")
    try:
        return taste.food_rules() if taste else []
    except Exception:
        return []


def unwanted(text, words):
    return any(names(word, text) for word in words)


def eta_text(eta):
    if not eta or eta[0] is None:
        return ""
    low, high = eta
    return f"{low} min" if high in (None, low) else f"{low} to {high} min"


def walk(value):
    if isinstance(value, dict):
        yield value
        for inner in value.values():
            yield from walk(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from walk(inner)


def minor(raw):
    return int(round(float(raw) * 100))


def fare(data):
    """(subtotal, [(label, øre)], total) from a checkout presentation; raises when it names no total."""
    charges, subtotal, total = [], None, None
    seen = set()
    for node in walk(data):
        key, raw = node.get("key"), node.get("rawValue")
        if not isinstance(key, str) or not isinstance(raw, (int, float)) or key in seen:
            continue
        seen.add(key)
        if key == "eats_fare.total":
            total = minor(raw)
        elif key == "eats_fare.subtotal":
            subtotal = minor(raw)
        elif not key.endswith(".tax") and ".excl." not in key and not key.endswith(".net"):
            title = node.get("title")
            label = node.get("label") or (title.get("text") if isinstance(title, dict) else title)
            charges.append((str(label or key.rsplit(".", 1)[-1].replace("_", " ")), minor(raw)))
    if total is None:
        for node in walk(data):
            text = node.get("text") if isinstance(node.get("text"), str) else None
            if text and node.get("type") == "total":
                total = minor(food._money(text) or 0) or None
    if total is None:
        raise ProviderError("the Uber Eats checkout did not show a total, so it cannot be approved")
    return (subtotal if subtotal is not None else total), charges, total


def checkout_items(data):
    """[(title, quantity)] the checkout says the cart holds, or None when it does not say."""
    for node in walk(data):
        items = node.get("cartItems")
        if not isinstance(items, list) or not items:
            continue
        out = []
        for item in items:
            title = item.get("title") if isinstance(item, dict) else None
            title = title.get("text") if isinstance(title, dict) else title
            quantity = item.get("quantity") if isinstance(item, dict) else None
            if not isinstance(title, str) or not isinstance(quantity, int):
                return None
            out.append((" ".join(title.split()), quantity))
        return out
    return None


def first_text(data, keys):
    for node in walk(data):
        for key in keys:
            value = node.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return ""


def phase_of(text):
    upper = str(text or "").upper()
    for state, marks in PHASES:
        if any(mark in upper for mark in marks):
            return state
    return "unknown"


def timezone():
    try:
        return Path("/etc/timezone").read_text().strip() or "UTC"
    except OSError:
        return "UTC"


class UberEats(Provider):
    NAME = "ubereats"
    TITLE = "Uber Eats"
    WHAT = "food delivered from restaurants near him"

    def ready(self):
        return "" if components.on("food") else "food orders are not set up"

    def post(self, endpoint, body, lat, lon):
        try:
            return food.post(endpoint, body, lat, lon)
        except food.Blocked as error:
            raise ProviderError(str(error))
        except food.FoodError as error:
            raise ProviderError(str(error))

    def search(self, query, constraints):
        try:
            lat, lon, label = food.where(constraints.get("where"))
            found = food.gather(food._flat(query, 60), lat, lon, food.DEFAULT_STORES)
        except food.FoodError as error:
            raise ProviderError(str(error))
        disliked = []
        listed = food.dishes(found, query, food.fees(), food.uber_one(), taste_rules(), disliked)
        words = words_of(constraints.get("avoid"))
        try:
            most = int(float(constraints.get("max_kr"))) if constraints.get("max_kr") else None
        except (TypeError, ValueError):
            most = None
        offers, skipped = [], 0
        for dish in listed:
            if not dish.get("uuid"):
                continue
            if unwanted(f"{dish['title']} {dish['desc']}", words):
                skipped += 1
                continue
            if most and dish["total"] > most:
                continue
            store = dish["store"]
            offers.append(Offer(
                title=dish["title"], merchant=store["name"], price=dish["kr"] * 100, estimate=dish["total"] * 100,
                currency=CURRENCY, detail=dish["desc"], eta=eta_text(store.get("eta")),
                ref={"store": store["uuid"], "item": dish["uuid"], "section": dish.get("section_uuid"),
                     "subsection": dish.get("subsection_uuid"), "lat": lat, "lon": lon, "where": label},
            ))
        notes = constraints.setdefault("notes", [])
        if skipped or disliked:
            notes.append(f"Left out {skipped + len(disliked)} that name something he does not want.")
        notes.append(f"Delivering to {label}. Totals here are estimates; the quote reads the checkout's own.")
        return offers

    def menu_item(self, ref):
        body = {"itemRequestType": "ITEM", "storeUuid": ref["store"], "sectionUuid": ref.get("section"),
                "subsectionUuid": ref.get("subsection"), "menuItemUuid": ref["item"], "cbType": "EATER_ENDORSED",
                "contextReferences": [{"type": "GROUP_ITEMS", "payload": {"type": "groupItemsContextReferencePayload",
                                                                         "groupItemsContextReferencePayload": {}},
                                       "pageContext": "UNKNOWN"}]}
        return self.post("getMenuItemV1", body, ref["lat"], ref["lon"])

    def build_cart(self, offer, choices):
        ref = offer.ref
        item = self.menu_item(ref)
        if item.get("isSoldOut"):
            raise ProviderError(f"{offer.title} is sold out at {offer.merchant}")
        wanted = [str(w).lower().strip() for w in choices.get("options") or [] if str(w).strip()]
        picked, labels, extra = pick(item.get("customizationsList") or [], wanted)
        quantity = int(choices.get("quantity") or 1)
        price = int(item.get("price") or offer.price)
        shopping = {"uuid": item.get("uuid") or ref["item"], "shoppingCartItemUuid": str(uuid.uuid4()),
                    "storeUuid": ref["store"], "sectionUuid": item.get("sectionUuid") or ref.get("section"),
                    "subsectionUuid": item.get("subsectionUuid") or ref.get("subsection"), "price": price,
                    "title": item.get("title") or offer.title, "quantity": quantity, "customizations": picked,
                    "specialInstructions": "", "imageURL": ""}
        body = {"isMulticart": True, "shoppingCartItems": [shopping], "useCredits": True, "extraPaymentProfiles": [],
                "promotionOptions": {"autoApplyPromotionUUIDs": [], "selectedPromotionInstanceUUIDs": [],
                                     "skipApplyingPromotion": False},
                "deliveryTime": {"asap": True}, "deliveryType": "ASAP", "currencyCode": CURRENCY,
                "interactionType": "door_to_door", "checkMultipleDraftOrdersCap": True,
                "actionMeta": {"isQuickAdd": False, "numClicks": 1}, "businessDetails": {}}
        draft = self.post("createDraftOrderV2", body, ref["lat"], ref["lon"])
        draft_id = (draft.get("draftOrder") or {}).get("uuid") or first_text(draft, ("draftOrderUUID", "draftOrderUuid"))
        if not draft_id:
            raise ProviderError("Uber Eats did not make a cart")
        lines = [Line(title=shopping["title"], quantity=quantity, price=(price + extra) * quantity, options=labels)]
        base = Cart(merchant=offer.merchant, lines=lines, subtotal=0, fees=[], total=0, currency=CURRENCY,
                    eta=offer.eta, ref={"draft": draft_id, "store": ref["store"], "lat": ref["lat"], "lon": ref["lon"]})
        try:
            return self.refresh(base)
        except ProviderError:
            self.discard(base)
            raise

    def checkout(self, cart):
        ref = cart.ref
        return self.post("getCheckoutPresentationV1", {"payloadTypes": PAYLOADS, "draftOrderUUID": ref["draft"],
                                                       "isGroupOrder": False}, ref["lat"], ref["lon"])

    def refresh(self, cart):
        data = self.checkout(cart)
        subtotal, charges, total = fare(data)
        eta = first_text(data, ("etaRangeText", "etaText", "estimatedTimeText")) or cart.eta
        lines = [Line(**vars(line)) for line in cart.lines]
        seen = checkout_items(data)
        if seen is not None and sorted(seen) != sorted((line.title, line.quantity) for line in lines):
            lines = [Line(title=title, quantity=quantity, price=0) for title, quantity in seen]
        return Cart(merchant=cart.merchant, lines=lines, subtotal=subtotal,
                    fees=[list(c) for c in charges], total=total, currency=CURRENCY, eta=eta, ref=dict(cart.ref))

    def payment_profile(self, cart):
        data = self.checkout(cart)
        found = first_text(data, ("selectedPaymentProfileUUID", "paymentProfileUUID", "defaultPaymentProfileUUID"))
        if found:
            return found
        user = self.post("getUserV1", {}, cart.ref["lat"], cart.ref["lon"])
        profiles = user.get("paymentProfiles") or {}
        found = profiles.get("lastSelectedProfile") if isinstance(profiles, dict) else ""
        if not found:
            raise ProviderError("his Uber Eats account has no payment method selected; he picks one in the app first")
        return found

    def place_order(self, cart):
        profile = self.payment_profile(cart)
        body = {"draftOrderUUID": cart.ref["draft"], "paymentProfileUUID": profile, "useCredits": True,
                "storeInstructions": "", "extraPaymentData": "", "isGroupOrder": False,
                "skipOrderVerification": False, "currencyCode": CURRENCY}
        try:
            data = food.post("checkoutOrdersByDraftOrdersV1", body, cart.ref["lat"], cart.ref["lon"])
        except food.FoodError as error:
            raise ProviderError(f"Uber Eats did not take the order ({error}); it may not have gone through")
        order_id = first_text(data, ("orderUUID", "orderUuid", "workflowUUID", "workflowUuid"))
        return Placed(order_id=order_id, eta=first_text(data, ("etaRangeText", "etaText")) or cart.eta, known=bool(order_id))

    def order_status(self, order_id):
        try:
            lat, lon, _ = food.where()
        except food.FoodError as error:
            raise ProviderError(str(error))
        active = self.post("getActiveOrdersV1", {"orderUuid": order_id, "timezone": timezone(),
                                                  "showAppUpsellIllustration": True}, lat, lon)
        for order in active.get("orders") or []:
            if order_id not in str(order):
                continue
            state = phase_of(first_text(order, PHASE_KEYS))
            step = first_text(order, ("titleSummary", "subtitle", "summary")) if state == "unknown" else ""
            return Status(state=state, step=step[:120], eta=first_text(order, ("etaRangeText", "etaText")))
        past = self.post("getPastOrdersV1", {"lastWorkflowUUID": ""}, lat, lon)
        found = ((past.get("ordersMap") or {}).get(order_id) or {}).get("baseEaterOrder") or {}
        if not found:
            return Status(state="unknown")
        if found.get("isCancelled"):
            return Status(state="cancelled")
        if found.get("isCompleted"):
            return Status(state="delivered")
        last = [c.get("type") for c in found.get("deliveryStateChanges") or []]
        return Status(state=phase_of(last[-1]) if last else "preparing")

    def discard(self, cart):
        draft = (cart.ref or {}).get("draft")
        if not draft:
            return
        try:
            food.post("discardDraftOrdersV1", {"draftOrderUUIDs": [draft]}, cart.ref["lat"], cart.ref["lon"])
        except food.FoodError:
            pass


NEGATIONS = ("no ", "without ", "uden ", "ingen ", "ikke ")


def score(word, title):
    """2 when the option is named exactly, 1 when its name holds the word, 0 otherwise, and 0 for an
    option that says no to it, like No cheese."""
    title = " ".join(str(title or "").lower().split())
    if title == word:
        return 2
    if title.startswith(NEGATIONS):
        return 0
    return 1 if names(word, title) else 0


def pick(groups, wanted, prefix="", used=None):
    """The item's choices as Uber Eats carries them in a cart: {group uuid+0: [option]}, nested groups
    under "group+0,option uuid,child group+0". Each word he named picks one option, the best match among
    these groups, and is then spent; a required group is filled up with its cheapest options. Returns
    (customizations, labels, extra øre)."""
    top = used is None
    used = set() if used is None else used
    live = [[o for o in group.get("options") or [] if not o.get("isSoldOut")] for group in groups]
    best = {w: max((score(w, o.get("title")) for options in live for o in options), default=0) for w in wanted}
    out, labels, extra = {}, [], 0
    for group, options in zip(groups, live):
        most = max(int(group.get("maxPermitted") or 1), 1)
        least = int(group.get("minPermitted") or 0)
        named = []
        for word in wanted:
            if word in used or not best.get(word) or len(named) >= most:
                continue
            hit = next((o for o in options if o not in named and score(word, o.get("title")) == best[word]), None)
            if hit is not None:
                named.append(hit)
                used.add(word)
        rest = sorted((o for o in options if o not in named), key=lambda o: int(o.get("price") or 0))
        chosen = named + rest[:max(least - len(named), 0)]
        if len(chosen) < least:
            raise ProviderError(f"{group.get('title') or 'a choice'} has nothing left to pick")
        if not chosen:
            continue
        key = f"{prefix}{group['uuid']}+0"
        out[key] = [{"uuid": o["uuid"], "price": int(o.get("price") or 0), "quantity": 1, "title": o.get("title") or "",
                     "defaultQuantity": int(o.get("defaultQuantity") or 0),
                     "customizationMeta": {"title": group.get("title") or "", "isPickOne": False}} for o in chosen]
        for option in chosen:
            labels.append(str(option.get("title") or ""))
            extra += int(option.get("price") or 0)
            children = option.get("childCustomizationList") or []
            if children:
                inner, inner_labels, inner_extra = pick(children, wanted, f"{key},{option['uuid']},", used)
                out.update(inner)
                labels.extend(inner_labels)
                extra += inner_extra
    if top:
        missing = [w for w in wanted if w not in used]
        if missing:
            raise ProviderError(f"the item has no choice called {', '.join(missing)}")
    return out, labels, extra
