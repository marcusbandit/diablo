"""Food delivery: what the owner can order right now on Uber Eats, read only, with his calories left.

Uber Eats' own web endpoints answer without a login: a delivery location in the uev2.loc cookie and
a browser User-Agent are enough to search the stores that deliver there, see which are open, and
read their menus with prices. Its bot defense challenges a network that asks too often, so each
question costs at most two searches and a few menu reads, menus are kept half an hour, and a challenge
stops every request for two minutes, doubling on each challenge in a row up to ten, until a question gets
through again. New cookies copied in after the challenge lift the stop at once, so a fresh login is tried right away. His logged-in session, exported from the desktop browser by
scripts/ubereats-login.sh into DIABLO_UBEREATS_COOKIES, rides along when it is there. Calories are not on the menus, so the tool lists dishes with their
descriptions and the brain estimates them, except pizzas whose size the menu states: those carry their
diameter, area and calories by area from pizza.py, which pizza_size also runs on one dish, measuring its photo
when the menu gives no size. His budget is tight, so dishes are listed cheapest first by
the total he would pay: the dish, the store's delivery fee, and Uber's service fee, which only the
checkout knows, estimated from the food.service_* settings. With Uber One (food.uber_one_until) delivery
is free from the store's minimum, food.uber_one_min_kr. The delivery location is DIABLO_DELIVERY_AT (lat,lon)
in local.env, never in the repo; without it, or when asked, the phone's last location is used.
His food dislikes from the taste profile (hub/parts/taste/taste.py) leave out every dish that names one,
in Danish or English, and are listed in the answer; a dislike scoped to a context, like potato on
pizza, only leaves out dishes that name both. This module only reads; buying goes through the
purchase module (hub/parts/purchases/purchase), whose Uber Eats provider builds on these reads and the ids
menu() keeps on each dish.
"""

import datetime as dt
import http.client
import json
import logging
import math
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from ... import localenv, owner, parts, settings
from . import pizza

log_ = logging.getLogger(__name__)

ID = "food"
TITLE = "Food delivery"

BASE = "https://www.ubereats.com/_p/api/"
LOCALE = "dk"
AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
TIMEOUT = 15
SEARCH_CACHE_S = 900
MENU_CACHE_S = 1800
BLOCK_S = 120
BLOCK_MAX_S = 600
PHONE_STALE_S = 6 * 3600
LEAN_QUERIES = ("poke", "salat")
COOKIES = Path.home() / ".config" / "diablo" / "ubereats-cookies.txt"
MAX_STORES = 8
DEFAULT_STORES = 5
DEFAULT_ITEMS = 6
MAX_ITEMS = 12
DESC_CHARS = 140
DEFAULT_DEFICIT = 300
DEFAULT_TARGET = 2200
MIN_PRICE_KR = 45
SHARED_PRICE_KR = 280
MAX_DISHES = 15
PER_STORE = 4
MIN_RATING = 4.0
FEES = {"food.service_pct": 11, "food.service_min_kr": 9, "food.service_max_kr": 26,
        "food.small_order_kr": 75, "food.small_order_fee_kr": 9, "food.uber_one_min_kr": 100,
        "food.delivery_guess_kr": 39}

LEAN = (
    "poke", "poké", "bowl", "salat", "salad", "kylling", "chicken", "grill", "sashimi", "nigiri", "sushi",
    "laks", "salmon", "tun", "tuna", "rejer", "shrimp", "edamame", "tofu", "quinoa", "bulgur", "wrap",
    "suppe", "soup", "pho", "fisk", "fish", "kalkun", "turkey", "grøntsager", "vegetables", "ceviche",
    "teriyaki", "tandoori", "shawarma tallerken", "falafel bowl", "dampet", "steamed",
)
HEAVY = (
    "pizza", "pommes", "fries", "burger", "friteret", "fried", "crispy", "tempura", "kebab", "durum",
    "dürüm", "nachos", "cheese", "flødesovs", "cream", "carbonara", "lasagne", "bacon", "mayo",
    "chips", "katsu", "panko", "menu med", "combo", "family", "familie", "xxl", "for 2", "party", "nuggets",
    "vinger", "wings", "spareribs",
)
SKIP_SECTIONS = {
    "drikkevarer", "drikke", "drik", "drinks", "drink", "beverages", "sodavand", "dessert", "desserter",
    "desserts", "tilbehør", "sides", "side", "dip", "dips", "sauce", "saucer", "sauces", "dressing",
    "dressinger", "ekstra", "extra", "extras", "børnemenu", "kids", "snacks", "øl", "beer", "vin", "vine", "wine",
}

_searches = {}
_menus = {}
_blocked = {}
_block_lock = threading.Lock()
CACHES = (_searches, _menus, _blocked)


class FoodError(RuntimeError):
    pass


class Blocked(FoodError):
    pass


TOOLS = owner.fill_all([
    {
        "name": "food_delivery_options",
        "description": (
            "What {owner} can order for delivery right now on Uber Eats, with his calories left today. Call it "
            "whenever he asks what to eat, what to order, what is for dinner, or says he is hungry and wants "
            "takeaway: \"what should I order tonight\" is food_delivery_options with no arguments. It returns "
            "how many kcal he has left for a slight deficit (from meal_status and what his phone says he burned) "
            "and dishes from restaurants open and delivering to him now, cheapest first by the total he would pay "
            "(dish, delivery fee and an estimated service fee), with descriptions. His budget is tight: rank by "
            "total cost first, then by fit to his calories left. Answer with one to three concrete dishes: the "
            "total in kroner, the restaurant, the dish and your rough kcal estimate. Lean picks (poke, grilled "
            "chicken, sushi, salads over pizza, burgers and fries) when they cost about the same, unless he asks "
            "for something else. Spoken, keep it to a short line or two. query narrows it to a dish or cuisine he named (\"sushi\", "
            "\"thai\"). where is home (the default) or phone for where his phone is now. It only reads; to "
            "buy one, use purchase_search and purchase_quote."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "a dish or cuisine he asked for, like \"sushi\"; left out, lean food"},
                "where": {"type": "string", "enum": ["home", "phone"], "description": "deliver to home (default) or to the phone's location"},
                "stores": {"type": "integer", "description": f"how many restaurants to read, 1 to {MAX_STORES}, default {DEFAULT_STORES}"},
            },
        },
    },
    {
        "name": "pizza_size",
        "description": (
            "How big a pizza really is: its diameter in cm with a range and a confidence, its area in cm², and "
            "calories for the whole pizza scaled by that area, with what the estimate rests on. Call it when he asks "
            "how big a pizza is, whether a family pizza is worth it, which of two pizzas is more food, or how many "
            "calories a pizza is. Give store and item for an Uber Eats dish (\"how big is the pepperoni from Pizzeria "
            "Roma\"), or image_url or file for a picture. It reads the size from the menu text or the store's own "
            "sizes first; without one it measures the dish photo against things of known size in it (plates, "
            "cutlery, cans, the box, and toppings such as pepperoni slices and olives), correcting for the camera's "
            "tilt, and otherwise uses the style's typical size and says so. Metric only. Spoken, give the size, the "
            "area and the calories in one line."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "store": {"type": "string", "description": "the restaurant on Uber Eats, as he named it"},
                "item": {"type": "string", "description": "the dish on its menu, like \"Pepperoni\" or \"Familie Hawaii\""},
                "image_url": {"type": "string", "description": "an https address of a picture of the pizza"},
                "file": {"type": "string", "description": "the id of a picture he attached"},
                "style": {"type": "string", "enum": sorted(pizza.STYLES), "description": "the base, when he said it"},
                "photo": {"type": "string", "enum": ["auto", "always", "never"],
                          "description": "measure the photo: auto (default) only when the menu gives no size, always to cross-check it"},
                "where": {"type": "string", "enum": ["home", "phone"], "description": "where to look the store up from, home by default"},
            },
        },
    },
])


def _flat(text, limit=None):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if limit and len(text) > limit:
        text = text[:limit - 3].rstrip(" ,.;:") + "..."
    return text


def _pair(text):
    try:
        lat, lon = (float(part) for part in str(text or "").split(","))
    except ValueError:
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return lat, lon


def phone_location(now=None):
    now = time.time() if now is None else now
    raw = settings.get("phone.report")
    try:
        report = json.loads(raw) if raw else {}
    except ValueError:
        return None
    location = (report or {}).get("location") or {}
    try:
        lat, lon = float(location["lat"]), float(location["lon"])
    except (KeyError, TypeError, ValueError):
        return None
    taken = _stamp(location.get("ts")) or _stamp(settings.get("phone.received"))
    if not taken or now - taken > PHONE_STALE_S:
        return None
    return lat, lon


def _stamp(value):
    """Unix seconds from seconds, milliseconds or an ISO time; None when it is none of those."""
    try:
        stamp = float(value)
    except (TypeError, ValueError):
        try:
            stamp = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
        except ValueError:
            return None
    return stamp / 1000 if stamp > 1e12 else stamp or None


def where(choice=None, now=None):
    """(lat, lon, label) to deliver to: home from local.env, else the phone's recent location."""
    home = _pair(localenv.get("DIABLO_DELIVERY_AT"))
    if choice != "phone" and home:
        return home[0], home[1], "home"
    phone = phone_location(now)
    if phone:
        return phone[0], phone[1], "where his phone is"
    if choice == "phone":
        raise FoodError("his phone has not sent a recent location")
    raise FoodError("no delivery location: set DIABLO_DELIVERY_AT=lat,lon in ~/.config/diablo/local.env on the hub, "
                    "or let his phone report where it is")


def cookie_path():
    return Path(localenv.get("DIABLO_UBEREATS_COOKIES") or COOKIES).expanduser()


def session_cookies(path=None, now=None):
    """name=value pairs for ubereats.com from a Netscape cookies.txt, unexpired ones only."""
    now = time.time() if now is None else now
    path = Path(path).expanduser() if path else cookie_path()
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return []
    pairs = []
    for line in lines:
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_"):]
        parts = line.split("\t")
        if line.startswith("#") or len(parts) < 7 or not parts[0].lstrip(".").endswith("ubereats.com"):
            continue
        expires = _int(parts[4], 0)
        if expires and expires < now:
            continue
        if parts[5] and parts[5] != "uev2.loc":
            pairs.append(f"{parts[5]}={parts[6]}")
    return pairs


def _cookie(lat, lon):
    loc = {"address": {"address1": "", "title": ""}, "latitude": lat, "longitude": lon}
    return "; ".join(session_cookies() + ["uev2.loc=" + urllib.parse.quote(json.dumps(loc, separators=(",", ":")))])


def _cookies_changed_since(moment):
    try:
        return cookie_path().stat().st_mtime > moment
    except OSError:
        return False


def blocked_for(now=None):
    now = time.time() if now is None else now
    until = _blocked.get("until", 0)
    if until and _cookies_changed_since(_blocked.get("since", until)):
        with _block_lock:
            if _blocked.get("until") == until:
                _blocked.clear()
        return 0
    return max(0, math.ceil(until - now))


def settle(started):
    """A lookup that reached Uber Eats with no captcha resets the backoff, unless a captcha came in meanwhile."""
    with _block_lock:
        if _blocked.get("since", 0) < started:
            _blocked.clear()


def _wait(seconds):
    return f"{seconds} s" if seconds < 60 else f"{math.ceil(seconds / 60)} min"


def _captcha(seconds):
    return Blocked(f"Uber Eats is asking this network for a captcha; trying again in {_wait(seconds)}")


def post(endpoint, body, lat, lon):
    left = blocked_for()
    if left:
        raise _captcha(left)
    request = urllib.request.Request(
        f"{BASE}{endpoint}?localeCode={LOCALE}",
        data=json.dumps(body).encode(),
        headers={"x-csrf-token": "x", "content-type": "application/json", "user-agent": AGENT,
                 "accept-language": "da-DK,da;q=0.9,en;q=0.8", "cookie": _cookie(lat, lon)},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        try:
            text = error.read(2000).decode("utf-8", "replace")
        except Exception:
            text = ""
        if error.code in (403, 429) or challenged(text):
            block()
        raise FoodError(f"Uber Eats answered {error.code} to {endpoint}")
    except (OSError, ValueError, http.client.HTTPException) as error:
        raise FoodError(f"Uber Eats did not answer: {error}")
    text = raw[:4000].decode("utf-8", "replace")
    try:
        payload = json.loads(raw)
    except ValueError:
        if challenged(text) or text.lstrip().startswith("<"):
            block()
        raise FoodError(f"Uber Eats sent something that is not JSON for {endpoint}")
    if not isinstance(payload, dict) or payload.get("status") != "success" or not isinstance(payload.get("data"), dict):
        if challenged(text):
            block()
        raise FoodError(f"Uber Eats refused {endpoint}")
    return payload["data"]


def challenged(text):
    low = str(text or "").lower()
    return "botdefense" in low or "captcha" in low


def block(now=None):
    now = time.time() if now is None else now
    with _block_lock:
        quiet = now - _blocked.get("until", 0) > BLOCK_MAX_S
        strikes = 1 if quiet else _blocked.get("strikes", 0) + 1
        wait = min(BLOCK_S * 2 ** (strikes - 1), BLOCK_MAX_S)
        _blocked.update(strikes=strikes, since=now, until=now + wait)
    raise _captcha(wait)


def _search_body(query):
    return {"userQuery": query, "date": "", "startTime": 0, "endTime": 0, "sortAndFilters": [], "vertical": "ALL",
            "searchSource": "SEARCH_BAR", "displayType": "SEARCH_RESULTS", "searchType": "GLOBAL_SEARCH",
            "keyName": "", "cacheKey": "", "recaptchaToken": ""}


def _money(text):
    text = str(text or "")
    match = re.search(r"(\d+(?:[.,]\d+)?)\s*kr", text) or re.search(r"kr\.?\s*(\d+(?:[.,]\d+)?)", text)
    return float(match.group(1).replace(",", ".")) if match else None


def store_summary(store):
    """A search result as {uuid, name, eta, fee, rating}, or None when it does not deliver now."""
    if not isinstance(store, dict) or not store.get("storeUuid"):
        return None
    payload = (store.get("tracking") or {}).get("storePayload") or {}
    action = str(store.get("actionUrl") or "")
    if payload.get("isOrderable") is False or "diningMode=PICKUP" in action or "diningMode=PIC" in action:
        return None
    if store.get("isStoreOpeningSoon"):
        return None
    eta = ((payload.get("etdInfo") or {}).get("dropoffETARange") or {})
    fee = None
    for meta in store.get("meta") or []:
        if meta.get("badgeType") == "FARE":
            fee = _money(meta.get("text"))
    rating = (store.get("rating") or {}).get("text")
    try:
        rating = float(str(rating).replace(",", ".")) if rating else None
    except ValueError:
        rating = None
    return {
        "uuid": store["storeUuid"],
        "name": _flat((store.get("title") or {}).get("text")) or "a restaurant",
        "eta": [eta.get("min"), eta.get("max")] if eta.get("min") is not None else None,
        "fee": fee,
        "rating": rating,
    }


def search(query, lat, lon):
    data = post("getSearchFeedV1", _search_body(query), lat, lon)
    found = []
    for item in data.get("feedItems") or []:
        stores = [item.get("store")] + list((item.get("carousel") or {}).get("stores") or [])
        for store in stores:
            summary = store_summary(store)
            if summary:
                found.append(summary)
    return found


def skipped_section(title):
    """A section of drinks, sides, sauces or desserts, judged by the first word of its title."""
    words = re.findall(r"\w+", title.lower())
    return bool(words) and words[0] in SKIP_SECTIONS


def _starts(word, low):
    return re.search(r"(?<!\w)" + re.escape(word), low) is not None


def _score(item):
    low = f"{item['title']} {item['desc']}".lower()
    score = sum(1 for word in LEAN if word in low) - 2 * sum(1 for word in HEAVY if _starts(word, low))
    return score - 3 * (item["kr"] > SHARED_PRICE_KR)


def menu(uuid, lat, lon):
    """{name, open, items} for one store, items as {title, desc, kr, section}, available ones only."""
    data = post("getStoreV1", {"storeUuid": uuid, "diningMode": "DELIVERY", "time": {"asap": True},
                               "cbType": "EATER_ENDORSED"}, lat, lon)
    items, seen = [], set()
    for sections in (data.get("catalogSectionsMap") or {}).values():
        for section in sections or []:
            payload = ((section or {}).get("payload") or {}).get("standardItemsPayload") or {}
            title = _flat((payload.get("title") or {}).get("text"))
            if skipped_section(title):
                continue
            for item in payload.get("catalogItems") or []:
                key = item.get("uuid") or item.get("title")
                if key in seen or item.get("isSoldOut") or item.get("isAvailable") is False:
                    continue
                price = item.get("price")
                if not isinstance(price, (int, float)) or price / 100 < MIN_PRICE_KR:
                    continue
                seen.add(key)
                items.append({"title": _flat(item.get("title"), 80).lstrip("_ "), "desc": _flat(item.get("itemDescription"), DESC_CHARS),
                              "kr": round(price / 100), "section": title, "image": item.get("imageUrl") or None,
                              "uuid": item.get("uuid"), "section_uuid": item.get("sectionUuid"),
                              "subsection_uuid": item.get("subsectionUuid")})
    return {
        "name": _flat(data.get("title")),
        "open": bool(data.get("isOpen")) and data.get("isOrderable") is not False,
        "items": items,
    }


def lean_items(items, limit):
    ranked = sorted(enumerate(items), key=lambda pair: (-_score(pair[1]), pair[0]))
    return [item for _, item in ranked[:limit]]


def _cached(store, key, seconds, make):
    hit = store.get(key)
    if hit and time.monotonic() - hit[0] < seconds:
        return hit[1]
    value = make()
    store[key] = (time.monotonic(), value)
    return value


def gather(query, lat, lon, stores):
    """Open stores with their menus. Searches and menus come from the cache when fresh; a challenge
    stops asking at once and keeps what was already read."""
    place = (round(lat, 3), round(lon, 3))
    merged, order, stopped = {}, [], None
    started, reached = time.time(), []

    def ask(word):
        found = search(word, lat, lon)
        reached.append(word)
        return found

    for word in [query] if query else list(LEAN_QUERIES):
        try:
            found = _cached(_searches, (place, word.lower()), SEARCH_CACHE_S, lambda: ask(word))
        except FoodError as error:
            stopped = error
            break
        for summary in found:
            if summary["uuid"] not in merged:
                merged[summary["uuid"]] = summary
                order.append(summary["uuid"])
    out, read = [], 0
    for uuid in order:
        if len(out) >= stores or read >= stores * 2:
            break
        hit = _menus.get((place, uuid))
        if hit and time.monotonic() - hit[0] < MENU_CACHE_S:
            card = hit[1]
        elif stopped is None:
            read += 1
            try:
                card = menu(uuid, lat, lon)
                reached.append(uuid)
                _menus[(place, uuid)] = (time.monotonic(), card)
            except Blocked as error:
                stopped = error
                continue
            except FoodError as error:
                log_.warning("uber eats: %s", error)
                continue
        else:
            continue
        if card["open"] and card["items"]:
            out.append(dict(merged[uuid], name=card["name"] or merged[uuid]["name"], items=card["items"]))
    if reached and stopped is None:
        settle(started)
    if not out and stopped is not None:
        raise stopped
    return out


def budget(now=None):
    """(line, kcal left): what he ate, what he burns by the end of the day, and what is left."""
    goals, health, meals = parts.other("meals", "goals"), parts.other("health", "health"), parts.other("meals", "meals")
    now = time.time() if now is None else now
    report = health and health.current(now)
    eaten = health.eaten(report, now)[0] if health else sum(m["kcal"] or 0 for m in meals.today_meals(now)) if meals else 0
    deficit = _int(settings.get("food.deficit_kcal"), DEFAULT_DEFICIT)
    target = _int(settings.get("food.target_kcal"), None)
    recent = meals.recent_days(now) if meals else []
    aim = goals.every(recent, now)[goals.KCAL] if goals else {"by": None}
    said = [f"eaten {eaten} kcal today"]
    if target:
        said.append(f"his set target is {target} kcal")
    elif goals and aim["by"] == goals.HIM:
        target = aim["high"]
        said.append(f"his target is {goals.bounds(aim)}")
    elif goals and aim["by"] in (goals.MEASURED, goals.LOW_BURN):
        target = max(goals.KCAL_FLOOR, goals.to(goals.burn_average(recent) - deficit, 50))
        said.append(f"his target is {goals.bounds(aim)}, so {target} for a {deficit} kcal deficit on an average day")
    elif report and report.get("total_kcal"):
        burned = report["total_kcal"]
        projected = project(report)
        target = projected - deficit
        said.append(f"burned {burned} so far, about {projected} by the end of the day, so {target} for a {deficit} kcal deficit")
    else:
        target = DEFAULT_TARGET - deficit
        said.append(f"no burn data from his phone today, so a plain {target} kcal day")
    left = target - eaten
    return "Calories: " + ", ".join(said) + f". About {max(left, 0)} kcal left.", left


def project(report):
    total = report["total_kcal"]
    active = report.get("active_kcal") or 0
    done = max(report["until"] - report["since"], 3600)
    rest = max(report.get("day_end", report["since"] + 86400) - report["until"], 0)
    return int(round(total + max(total - active, 0) / done * rest))


def _int(value, default):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def fees():
    return {key: _int(settings.get(key), default) for key, default in FEES.items()}


def service_fee(kr, rates):
    fee = min(max(kr * rates["food.service_pct"] / 100, rates["food.service_min_kr"]), rates["food.service_max_kr"])
    if kr < rates["food.small_order_kr"]:
        fee += rates["food.small_order_fee_kr"]
    return int(round(fee))


def uber_one(now=None):
    """True while his Uber One runs: food.uber_one_until is its last day, YYYY-MM-DD."""
    now = time.time() if now is None else now
    try:
        until = dt.date.fromisoformat(str(settings.get("food.uber_one_until") or "").strip())
    except ValueError:
        return False
    return dt.date.fromtimestamp(now) <= until


def against_taste(items, rules, query="", left_out=None):
    """The items that name none of his food dislikes. A dislike he wants to come to like stays, flagged;
    every dish left out is appended to left_out."""
    taste = parts.other("taste", "taste")
    if taste is None:
        return list(items)
    kept = []
    for item in items:
        rule = taste.avoided(f"{item['title']} {item['desc']}", rules, query or "", item.get("section") or "")
        if rule is None:
            kept.append(item)
        elif taste.dropped(rule):
            if left_out is not None:
                left_out.append(item)
        else:
            kept.append(dict(item, flag=taste.words_of(rule[0])))
    return kept


def dishes(found, query, rates, member=False, rules=(), left_out=None):
    """Every dish worth naming, as dicts with its store and total, cheapest total first."""
    out = []
    for store in found:
        if store.get("rating") is not None and store["rating"] < MIN_RATING:
            continue
        items = [i for i in store["items"] if i["kr"] <= SHARED_PRICE_KR and (query or _score(i) > -2)]
        items = against_taste(items, rules, query, left_out)
        known = store.get("fee") is not None
        fee = int(round(store["fee"])) if known else rates["food.delivery_guess_kr"]
        for item in sorted(lean_items(items, MAX_ITEMS), key=lambda i: i["kr"])[:PER_STORE]:
            service = service_fee(item["kr"], rates)
            delivery = 0 if member and item["kr"] >= rates["food.uber_one_min_kr"] else fee
            out.append(dict(item, store=store, delivery=delivery, service=service, fee_known=known or not delivery,
                            total=item["kr"] + delivery + service))
    out.sort(key=lambda d: (d["total"], -_score(d)))
    return out[:MAX_DISHES]


def dish_line(index, dish):
    store = dish["store"]
    if not dish["delivery"] and dish["store"].get("fee") != 0:
        delivery = "free delivery with Uber One"
    elif dish.get("fee_known", True):
        delivery = f"delivery {dish['delivery']}"
    else:
        delivery = f"delivery fee not shown, counted as {dish['delivery']}"
    bits = [f"dish {dish['kr']}", delivery, f"service about {dish['service']}"]
    about = []
    if store.get("eta"):
        low, high = store["eta"]
        about.append(f"{low} min" if low == high or high is None else f"{low} to {high} min")
    if store.get("rating"):
        about.append(f"rated {store['rating']:g}")
    line = f"{index}. {dish['total']} kr total: {dish['title']} at {store['name']} ({', '.join(bits + about)})"
    line += f": {dish['desc']}" if dish["desc"] else ""
    line += f" [taste: he {dish['flag']}]" if dish.get("flag") else ""
    size = pizza_line(dish, store)
    return line + (f" [{size}]" if size else "")


def pizza_line(dish, store):
    """Size, area and calories of a pizza whose menu states its size, else None; no photo, so it costs nothing."""
    if not pizza.is_pizza(dish["title"], dish.get("desc"), dish.get("section")):
        return None
    if not pizza.from_text(dish["title"], dish.get("desc", ""), dish.get("section", ""), store.get("items") or ()):
        return None
    return pizza.short(pizza.estimate(dish["title"], dish.get("desc", ""), dish.get("section", ""), store.get("items") or ()))


def options(query=None, choice=None, stores=DEFAULT_STORES, now=None):
    query = _flat(query, 60)
    stores = min(max(_int(stores, DEFAULT_STORES), 1), MAX_STORES)
    lat, lon, label = where(choice, now)
    found = gather(query, lat, lon, stores)
    line, _left = budget(now)
    lines = [line]
    asked = f' for "{query}"' if query else ""
    rates = fees()
    member = uber_one(now)
    taste = parts.other("taste", "taste")
    rules = taste.food_rules() if taste else []
    left_out = []
    listed = dishes(found, query, rates, member, rules, left_out)
    dislikes = taste.food_line(rules, query) if taste else ""
    if dislikes:
        lines.append(dislikes + (f" Left out {len(left_out)} dishes." if left_out else ""))
    if not listed:
        lines.append(f"Nothing on Uber Eats is open and delivering to {label}{asked} right now"
                     + (" that he would eat." if left_out else "."))
        return "\n".join(lines)
    lines.append(f"Open on Uber Eats and delivering to {label} now{asked}, cheapest first by the total in kr: the dish, "
                 f"the delivery fee and Uber's service fee, estimated at {rates['food.service_pct']}% "
                 f"({rates['food.service_min_kr']} to {rates['food.service_max_kr']} kr) since only the checkout "
                 "knows it."
                 + (f" He has Uber One: no delivery fee from {rates['food.uber_one_min_kr']} kr of food." if member else "")
                 + " Calories are for you to estimate from each dish:")
    lines.extend(dish_line(index, dish) for index, dish in enumerate(listed, 1))
    lines.append("Suggest one to three of the cheapest dishes that fit what is left: the total in kroner, the "
                 "restaurant, the dish and rough kcal.")
    return "\n".join(lines)


def _words(text):
    return re.findall(r"\w+", str(text or "").casefold())


def _match(query, text):
    """How well a name he said fits a title: the share of his words found in it, more when it is all there.
    Words like pizza, med and size words count only when they are all he said."""
    want, have = _words(query), _words(text)
    want = [w for w in want if w not in pizza.FILLER] or want
    if not want or not have:
        return 0.0
    hits = sum(1 for w in want if any(h.startswith(w) or (w.startswith(h) and len(h) > 2) for h in have))
    return hits / len(want) + (0.5 if " ".join(want) in " ".join(have) else 0)


def find_dish(store_name, item_name, choice=None):
    """(dish, menu) for a dish on Uber Eats by the store's and the dish's names; dish is None when not found."""
    lat, lon, _label = where(choice)
    place = (round(lat, 3), round(lon, 3))
    word = _flat(store_name or item_name, 60)
    started, reached = time.time(), []

    def ask(read, *args):
        value = read(*args, lat, lon)
        reached.append(True)
        return value

    found = _cached(_searches, (place, word.lower()), SEARCH_CACHE_S, lambda: ask(search, word))
    if store_name:
        found = sorted((s for s in found if _match(store_name, s["name"]) > 0), key=lambda s: -_match(store_name, s["name"]))[:1]
    try:
        return _find_on_menus(found, word, item_name, place, ask)
    finally:
        if reached:
            settle(started)


def _find_on_menus(found, word, item_name, place, ask):
    if not found:
        raise FoodError(f"no store called {word} delivers here on Uber Eats now")
    card = None
    for summary in found[:3]:
        uuid = summary["uuid"]
        card = _cached(_menus, (place, uuid), MENU_CACHE_S, lambda: ask(menu, uuid))
        card = dict(card, name=card["name"] or summary["name"])
        if not item_name:
            continue
        scored = [(i, _match(item_name, i["title"])) for i in card["items"]]
        best = max(scored, key=lambda pair: (pair[1], -len(pair[0]["title"])), default=(None, 0))
        if best[1] >= 0.5:
            return best[0], card
    return None, card


def _picture(file_id):
    from ... import files

    record = files.get(file_id)
    if not record or not str(record.get("media_type", "")).startswith("image/"):
        raise pizza.PizzaError(f"no attached picture {str(file_id)[:40]}")
    if Path(record["path"]).stat().st_size > pizza.IMAGE_BYTES:
        raise pizza.PizzaError(f"the picture is over {pizza.IMAGE_BYTES // 1_000_000} MB")
    return Path(record["path"]).read_bytes()


def pizza_size(arguments):
    store_name, item_name = _flat(arguments.get("store"), 80), _flat(arguments.get("item"), 80)
    url, file_id = str(arguments.get("image_url") or "").strip(), str(arguments.get("file") or "").strip()
    if not (store_name or item_name or url or file_id):
        return "pizza_size needs a store and a dish on Uber Eats, an image_url or an attached file."
    title = desc = section = name = ""
    items = ()
    if store_name or item_name:
        dish, card = find_dish(store_name, item_name, arguments.get("where"))
        if dish is None:
            pizzas = [i["title"] for i in (card or {}).get("items", ()) if pizza.is_pizza(i["title"], i["desc"], i["section"])]
            where_ = f" on {card['name']}'s menu" if card else ""
            listed = f" Its pizzas: {', '.join(pizzas[:12])}." if pizzas else ""
            return f"No dish called {item_name or 'that'}{where_}.{listed}"
        title, desc, section, items = dish["title"], dish["desc"], dish["section"], card["items"]
        name = f"{dish['title']} at {card['name']}"
        url = url or dish.get("image") or ""
    measure_photo = {"always": True, "never": False}.get(arguments.get("photo"))
    word = pizza.size_word(title) or pizza.size_word(item_name)
    image, note = None, ""
    wanted = measure_photo or (measure_photo is None and not pizza.from_text(title, desc, section, items, word))
    if wanted and (url or file_id):
        try:
            image = _picture(file_id) if file_id else pizza.fetch_image(url)
        except (pizza.PizzaError, OSError) as error:
            note = f"\nThe photo could not be read: {error}."
    result = pizza.estimate(title, desc, section, items, image, arguments.get("style"), measure_photo, word=word)
    return pizza.report(result, name) + note


def call(name, arguments):
    arguments = arguments or {}
    try:
        if name == "food_delivery_options":
            return options(arguments.get("query"), arguments.get("where"), arguments.get("stores", DEFAULT_STORES))
        if name == "pizza_size":
            return pizza_size(arguments)
    except Blocked as error:
        hint = "" if session_cookies() else (
            ". The hub has no Uber Eats login yet: he logs in at ubereats.com in Zen on his desktop and runs "
            "scripts/ubereats-login.sh from the diablo checkout there, which also keeps this from happening")
        return f"not available: {error}{hint}."
    except FoodError as error:
        return f"not available: {error}"
    raise LookupError(name)


def panel(section):
    return []
