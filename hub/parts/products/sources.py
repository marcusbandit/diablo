"""Where a product is looked up by its number. Only the number goes out.

A source is a function of the code that answers a product, or None when it does not know it, and raises Away when it
cannot say. SOURCES names them; the setting products.source picks one, and off asks nobody."""

import collections
import threading
import time

import httpx

from ... import settings
from . import amounts
from .amounts import KCAL, KJ, SALT_IN_SODIUM, number

TIMEOUT_S = 8
MAX_BYTES = 2_000_000
OFF_URL = "https://world.openfoodfacts.org"
OFF_API = "v3.2"
OFF_FIELDS = ("code,product_name,generic_name,brands,quantity,product_quantity,product_quantity_unit,serving_size,"
              "serving_quantity,serving_quantity_unit,nutriments")
OFF_NAMES = {"protein_g": "proteins", "carbs_g": "carbohydrates", "fat_g": "fat", "saturated_fat_g": "saturated-fat",
             "fibre_g": "fiber", "sugar_g": "sugars", "salt_g": "salt"}
OFF_MILLIGRAMS = {"calcium_mg": "calcium", "iron_mg": "iron", "potassium_mg": "potassium", "vitamin_c_mg": "vitamin-c"}
OFF_A_MINUTE = 12
OFF_MISSES = ("product_not_found", "product_found_with_a_different_product_type")

_calls = collections.deque()
_lock = threading.Lock()


class Away(RuntimeError):
    """The source gave no answer: "offline" when it cannot be reached, "busy" when it was asked too often."""


def wait_turn(now=None):
    """Keeps the hub under the source's own limit a minute."""
    now = time.monotonic() if now is None else now
    with _lock:
        while _calls and now - _calls[0] >= 60:
            _calls.popleft()
        if len(_calls) >= OFF_A_MINUTE:
            raise Away("busy")
        _calls.append(now)


def agent():
    contact = " ".join(str(settings.get("products.contact") or "").split())
    return f"Diablo/1.0 ({contact})" if contact else "Diablo/1.0"


def off_values(listed, suffix):
    """The numbers of a nutriments table for 100 g or a serving. What it does not hold stays out."""
    raw = {ours: listed.get(f"{theirs}_{suffix}") for ours, theirs in OFF_NAMES.items()}
    for ours, theirs in OFF_MILLIGRAMS.items():
        grams = number(listed.get(f"{theirs}_{suffix}"))
        raw[ours] = None if grams is None else grams * 1000
    if number(raw["salt_g"]) is None and number(listed.get(f"sodium_{suffix}")) is not None:
        raw["salt_g"] = number(listed[f"sodium_{suffix}"]) * SALT_IN_SODIUM
    raw[KCAL] = listed.get(f"energy-kcal_{suffix}")
    if number(raw[KCAL]) is None:
        kj = number(listed.get(f"energy-kj_{suffix}"))
        kj = number(listed.get(f"energy_{suffix}")) if kj is None else kj
        raw[KCAL] = None if kj is None else kj / KJ
    return amounts.values_of(raw)


def off_product(found, code, base):
    listed = found.get("nutriments") if isinstance(found.get("nutriments"), dict) else {}
    pack = amounts.size(found.get("product_quantity"), found.get("product_quantity_unit")) or amounts.size_in(found.get("quantity"))
    serving = amounts.size(found.get("serving_quantity"), found.get("serving_quantity_unit")) or amounts.size_in(found.get("serving_size"))
    values, basis = off_values(listed, "100g"), (pack or serving or {"unit": amounts.GRAM})["unit"]
    if not values:
        values = off_values(listed, "serving")
        basis = amounts.SERVING if values else basis
    for key in amounts.doubts(values, basis):
        values.pop(key)
    brand = str(found.get("brands") or "").split(",")[0]
    return {"code": code, "name": found.get("product_name") or found.get("generic_name") or brand, "brand": brand, "basis": basis,
            "serving": serving, "pack": pack, "values": values, "source": "openfoodfacts", "link": f"{base}/product/{code}"}


def openfoodfacts(code, get=None):
    """Open Food Facts, read by its v3 API: 15 reads a minute at most, and open data under the ODbL, so the app names it."""
    wait_turn()
    base = str(settings.get("products.source_url") or OFF_URL).strip().rstrip("/")
    try:
        answer = (get or httpx.get)(f"{base}/api/{OFF_API}/product/{code}", params={"fields": OFF_FIELDS},
                                    headers={"User-Agent": agent()}, timeout=TIMEOUT_S)
    except httpx.HTTPError as error:
        raise Away("offline") from error
    if answer.status_code in (429, 503):
        raise Away("busy")
    try:
        body = answer.json() if len(answer.content) <= MAX_BYTES else None
    except ValueError:
        body = None
    if not isinstance(body, dict):
        raise Away("offline")
    found = body.get("product")
    if isinstance(found, dict) and answer.status_code == 200:
        return off_product(found, code, base)
    said = body.get("result") if isinstance(body.get("result"), dict) else {}
    if said.get("id") in OFF_MISSES:
        return None
    raise Away("offline")


SOURCES = {"openfoodfacts": openfoodfacts}
TITLES = {"openfoodfacts": "Open Food Facts"}


def look_up(code):
    find = SOURCES.get(str(settings.get("products.source") or "").strip().lower())
    return find(code) if find else None
