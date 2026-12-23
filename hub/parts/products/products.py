"""Food off a package: a scan finds the product, a photo of its nutrition label fills in what is missing, and what he ate
of it goes into the meal log (docs/products.md)."""

import logging
import re
import threading
import time

from ..meals import meals
from ..meals.entries import clean
from . import amounts, codes, label, sources, store
from .amounts import BASES, SERVING

log_ = logging.getLogger(__name__)

FRESH_S = 90 * 86400
RETRY_S = 86400
AGAIN_S = 15 * 60
CHOICES = 6
SOURCES_OWN = ("label", "him")
COMMON = {"and", "with", "the", "med", "og", "for", "pack", "light", "original", "classic", "organic", "ekologisk", "okologisk"}

_logging = threading.Lock()


class ProductError(ValueError):
    pass


def name_key(name):
    return re.sub(r"[\W_]+", " ", str(name or "").lower()).strip()


def words(name):
    return {word for word in name_key(name).split() if len(word) > 2 and not word.isdigit()} - COMMON


def tidy(raw):
    """A product as it is stored, from a source or from him: only known fields, with sane numbers."""
    basis = raw.get("basis") if raw.get("basis") in BASES else amounts.GRAM
    sized = {key: amounts.size(raw[key].get("amount"), raw[key].get("unit")) if isinstance(raw.get(key), dict) else None
             for key in ("serving", "pack")}
    return {"name": clean(raw.get("name"), 80), "brand": clean(raw.get("brand"), 60), "basis": basis, **sized,
            "values": amounts.values_of(raw.get("values")), "photo": str(raw.get("photo") or "")[:64] or None,
            "link": str(raw.get("link") or "") or None}


def missing(product):
    return ([] if product["name"] else ["name"]) + amounts.missing(product)


def shown(product):
    """A product as the app draws it."""
    return {**{key: product.get(key) for key in ("id", "code", "name", "brand", "basis", "serving", "pack", "values", "source", "link")},
            "source_title": sources.TITLES.get(product["source"]), "units": amounts.units(product), "missing": missing(product)}


def keep(raw, source, now, code=None, product_id=None):
    data = tidy(raw)
    return store.get(store.put(data, name_key(data["name"]), source, now, code=code, product_id=product_id))


def stale(product, now):
    """Whether the source may know more by now. What he said or photographed himself is never asked again."""
    if product["source"] in SOURCES_OWN:
        return False
    return now - product["updated"] > (RETRY_S if missing(product) else FRESH_S)


def find(code, now):
    """(product or None, why the source could not be asked or None), his own products first."""
    known = store.by_code(code)
    if known and not stale(known, now) or codes.own(code):
        return known, None
    try:
        found = sources.look_up(code)
    except sources.Away as error:
        return known, str(error)
    except Exception:
        log_.exception("the product source failed")
        return known, "offline"
    if found is None:
        return known, None
    return keep(found, found["source"], now, code=code), None


def just_logged(product_id, now):
    """When this product went into the log a moment ago, so a second scan of it is not a second meal by accident."""
    for row in meals.store.meals(since=now - AGAIN_S, until=now):
        if any(food.get("product") == product_id for food in (row["detail"].get("items") or [])):
            return row["ts"]
    return None


def scan(text, kind="", now=None):
    """What a scanned or typed code is: its state, and the product when there is one."""
    now = time.time() if now is None else now
    state, code = codes.read(text, kind)
    if state != codes.FOUND:
        return {"state": "no_code" if state == codes.NONE else "wrong_code"}
    product, away = find(code, now)
    out = {"code": code, "own": codes.own(code)}
    if product is None:
        return {**out, "state": away or "missing"}
    store.touch(product["id"], now)
    return {**out, "state": "incomplete" if missing(product) else "found", "product": shown(product),
            "logged_at": just_logged(product["id"], now)}


def brand_fits(one, other):
    one, other = name_key(one), name_key(other)
    return not one or not other or one == other


def belongs(draft, code=None):
    """Whose label this is: (how, product or None, choices). how is scan, code or name when it is clear, and ask when it is
    not: a name that fits several products, one that is not the scanned product's, or none at all."""
    scanned = store.by_code(code) if code else None
    alike = [p for p in store.named(name_key(draft["name"])) if brand_fits(p["brand"], draft["brand"])] if draft["name"] else []
    choices = [scanned, *alike, *store.recent(CHOICES)]
    choices = list({p["id"]: p for p in choices if p and p["name"]}.values())[:CHOICES]
    if code:
        other = draft["code"] and draft["code"] != code
        said, known = words(draft["name"]), words(scanned["name"]) if scanned else set()
        if other or said and known and not said & known:
            return "ask", None, choices
        return "scan", scanned, []
    if draft["code"]:
        return "code", store.by_code(draft["code"]), []
    if draft["name"] and len(alike) <= 1:
        return "name", alike[0] if alike else None, []
    return "ask", None, choices


def read_label(file_id, code=None, vision=None):
    """A photo of a label as a draft he checks. Nothing is stored. A photo of only a barcode answers its code."""
    if code:
        state, code = codes.read(code)
        if state != codes.FOUND:
            raise ProductError("that is not a product number")
    try:
        record, data = meals.stored_photo(file_id)
        draft = label.read(data, vision)
    except (meals.MealError, label.LabelError) as error:
        raise ProductError(str(error)) from error
    if not draft["label"]:
        return {"state": "code", "code": draft["code"]}
    how, product, choices = belongs(draft, code)
    if product:
        draft.update({key: draft[key] or product[key] for key in ("name", "brand", "serving", "pack")})
        if how == "scan" and product["name"]:
            draft["name"], draft["brand"] = product["name"], product["brand"] or draft["brand"]
    return {"state": "label", "belongs": how, "product": product["id"] if product else None,
            "choices": [{key: p[key] for key in ("id", "name", "brand")} for p in choices],
            "draft": {**{key: draft[key] for key in ("name", "brand", "basis", "serving", "pack", "values", "doubts")},
                      "code": code if how == "scan" else draft["code"], "photo": record["id"]}}


def save(raw, now=None):
    """Keeps a product with the numbers he checked, so the next scan of it finds them."""
    now = time.time() if now is None else now
    data = tidy(raw)
    code = None
    if raw.get("code"):
        state, code = codes.read(raw["code"])
        if state != codes.FOUND:
            raise ProductError("that is not a product number")
    old = None
    if raw.get("id") is not None:
        old = store.get(raw["id"])
        if old is None:
            raise ProductError("no such product")
    elif code:
        old = store.by_code(code)
    if not data["name"]:
        raise ProductError("the product needs a name")
    if not data["values"]:
        raise ProductError("the product needs at least one number from its label")
    if old and old["basis"] == data["basis"]:
        data["values"] = {**{key: value for key, value in old["values"].items() if key not in label.KEYS}, **data["values"]}
    if old and not data["photo"]:
        data["photo"] = old.get("photo")
    source = "label" if raw.get("photo") else "him"
    return shown(keep(data, source, now, code=code, product_id=old["id"] if old else None))


def log(product_id, amount, unit, client_id=None, source="app", ago_min=None, now=None):
    """Puts what he ate of a product in the meal log, with the numbers of its label scaled to the amount. A client that
    sends the same client_id again logs nothing twice."""
    product = store.get(product_id)
    if product is None:
        raise ProductError("no such product")
    try:
        food = amounts.eaten(product, amount, unit)
    except ValueError as error:
        raise ProductError(str(error)) from error
    raw = {"name": food["name"], "grams": food.get("grams"), "base": food}
    with _logging:
        try:
            meal = meals.log_items([raw], source=source, now=now, ago_min=ago_min, client_id=client_id, what=food["name"])
        except meals.MealError as error:
            raise ProductError(str(error)) from error
    store.touch(product_id, time.time() if now is None else now)
    return meal
