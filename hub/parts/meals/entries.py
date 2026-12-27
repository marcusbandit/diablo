"""An entry of the food log as everything reads it: what it is called, meal, snack or drink, its numbers, and what several
of them add up to."""

import re

MAX_TEXT = 400
MAX_WHAT = 60
MEAL, SNACK, DRINK = KINDS = ("meal", "snack", "drink")
SMALL_KCAL = 200
NUTRIENTS = (
    ("protein_g", "protein", "g"),
    ("carbs_g", "carbs", "g"),
    ("fat_g", "fat", "g"),
    ("saturated_fat_g", "saturated fat", "g"),
    ("fibre_g", "fibre", "g"),
    ("sugar_g", "sugar", "g"),
    ("salt_g", "salt", "g"),
    ("calcium_mg", "calcium", "mg"),
    ("iron_mg", "iron", "mg"),
    ("potassium_mg", "potassium", "mg"),
    ("vitamin_c_mg", "vitamin C", "mg"),
    ("creatine_g", "creatine", "g"),
)
KEYS = tuple(key for key, _, _ in NUTRIENTS)

PART_RE = re.compile(r"[,;+&/()]|\b(?:and|with|og|med)\b", re.IGNORECASE)
ADDITIVE_RE = re.compile(r"^(?:\S+ )?(?:creatine|kreatin|sugar|sukker|honey|syrup|sweetener|ice|cream|protein powder|collagen)$")
DRINK_RE = re.compile(
    r"\b(?:latte|macchiato|cappuccino|espresso|americano|cortado|flat white|mocha|frapp[eé]|coffee|kaffe|tea|chai|matcha|"
    r"juice|smoothie|milkshake|shake|soda|cola|coke|pepsi|fanta|sprite|lemonade|water|vand|milk|mælk|cocoa|kakao|"
    r"hot chocolate|kombucha|beer|øl|wine|vin|cider|cocktail|energy drink|red bull|drink)"
    r"(?:\s+(?:zero|light|max|free|black|iced|cold|hot|powder))*$")
SNACK_RE = re.compile(
    r"\b(?:licorice|liquorice|lakrids|cand(?:y|ies)|sweets|slik|chocolates?|chokolade|crisps|chips|popcorn|\w*nuts?|"
    r"almonds?|cashews?|pretzels?|crackers?|cookies?|biscuits?|brownies?|muffins?|(?<!fish )(?<!crab )cakes?|kage|"
    r"ice ?cream|gumm(?:y|ies)|gum|(?:protein|granola|energy|snack|muesli) bars?|apples?|bananas?|oranges?|pears?|"
    r"grapes|\w*berr(?:y|ies)|fruit|frugt)"
    r"(?:\s+(?:bars?|pieces?|slices?|chunks?|bits?))*$")
AMOUNT_RE = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:g|kg|ml|cl|dl|l|mg|grams?|gram)?\b")


def parts_of(text):
    """The separate foods named in a line, in lower case, without amounts and what is only stirred in."""
    text = re.sub(r"\([^)]*\)", " ", str(text or "").lower())
    found = [re.sub(r"\s+", " ", AMOUNT_RE.sub(" ", part)).strip(" .!?:") for part in PART_RE.split(text)]
    return [part for part in found if part and not ADDITIVE_RE.search(part)]


def is_drink(part):
    return bool(DRINK_RE.search(part)) and " in " not in part


def judge(text, foods=(), kcal=None):
    """Meal, snack or drink from the words and the calories alone, for an entry no model has judged."""
    names = [food.get("name") for food in foods or () if isinstance(food, dict) and food.get("name")]
    parts = [part for name in (names or [text]) for part in parts_of(name)]
    other = [part for part in parts if not is_drink(part) and not SNACK_RE.search(part)]
    if not parts:
        return SNACK
    if other:
        return SNACK if kcal is not None and kcal < SMALL_KCAL else MEAL
    return DRINK if all(is_drink(part) for part in parts) else SNACK


def kind_of(detail, text, kcal):
    """The kind an entry carries, or the one its words give while nobody has judged it."""
    if detail.get("kind") in KINDS:
        return detail["kind"]
    return judge(detail.get("what") or text, detail.get("items"), kcal)


def clean(text, limit=MAX_TEXT):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text[:limit].strip()


def short(text):
    text = clean(text, MAX_WHAT).strip(".,;: ")
    return text[:1].upper() + text[1:] if text else ""


def places(key):
    return 2 if key == "creatine_g" else 1


def sum_amounts(rows):
    """The nutrients of several items or meals added up, or None when none of them has any."""
    total, seen = {}, False
    for row in rows:
        found = row.get("n") if "n" in row else row.get("nutrients")
        if not found:
            continue
        seen = True
        for key in KEYS:
            if key in found:
                total[key] = round(total.get(key, 0) + found[key], places(key))
    return total if seen else None


def imported(row):
    """Whether an entry came from another app through Health Connect."""
    return isinstance((row.get("detail") or {}).get("health"), dict)


def shape(row):
    if row is None:
        return None
    detail = row.get("detail") or {}
    return {
        "id": row["id"],
        "ts": row["ts"],
        "what": detail.get("what") or short(row["text"]),
        "kind": kind_of(detail, row["text"], row["kcal"]),
        "kcal": row["kcal"],
        "items": detail.get("items") or [],
        "nutrients": detail.get("nutrients") or None,
        "estimated": bool(detail.get("estimated")),
        "partial": bool(detail.get("partial")),
        "photo": detail.get("photo"),
        "photos": detail.get("photos") or ([detail["photo"]] if detail.get("photo") else []),
        "text": row["text"],
        "source": row["source"],
        "app": (detail["health"].get("app") or "Health Connect") if imported(row) else None,
        "settled": bool(detail.get("settled")),
    }


def has_nutrients(meal):
    """Whether an entry has nutrients worth the name: the creatine alone, which a backfill may have added to an
    old entry, does not make it estimated."""
    return any(key != "creatine_g" for key in meal.get("nutrients") or ())


def day_sums(rows):
    """A day's meals added up: kcal, the nutrients of the meals that have them, and how many have none."""
    with_n = [m for m in rows if has_nutrients(m)]
    return {
        "kcal": sum(m["kcal"] or 0 for m in rows),
        "meals": len(rows),
        "kinds": {kind: sum(1 for m in rows if m["kind"] == kind) for kind in KINDS},
        "nutrients": sum_amounts([m for m in rows if m.get("nutrients")]) or {},
        "with_nutrients": len(with_n),
        "without_nutrients": len(rows) - len(with_n),
        "without_kcal": sum(1 for m in rows if m["kcal"] is None or m["partial"]),
        "estimated": True,
    }
