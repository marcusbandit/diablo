"""What a product holds, and how much of it was eaten.

A product's numbers stand for 100 g, 100 ml or one serving, as printed. They are kept that way and only scaled when
something is eaten. A number nobody gave stays out; it is never written as zero."""

import re

from ..meals.entries import KEYS, places

KCAL = "kcal"
VALUES = (KCAL, *(key for key in KEYS if key != "creatine_g"))
MAIN = (KCAL, "protein_g", "carbs_g", "fat_g")
GRAM, ML, SERVING, PACK = "g", "ml", "serving", "pack"
BASES = (GRAM, ML, SERVING)
UNITS = (GRAM, ML, SERVING, PACK)
PER = 100
KJ = 4.184
SALT_IN_SODIUM = 2.5
MAX_KCAL_100 = 905
MAX_SERVING_KCAL = 5000
MAX_SIZE = 100000
MAX_EATEN = 5000
MAX_SERVINGS = 50
SIZES = {"g": (GRAM, 1), "gr": (GRAM, 1), "gram": (GRAM, 1), "grams": (GRAM, 1), "kg": (GRAM, 1000), "ml": (ML, 1), "cl": (ML, 10),
         "dl": (ML, 100), "l": (ML, 1000), "ltr": (ML, 1000), "liter": (ML, 1000), "litre": (ML, 1000)}
THOUSANDS = r"[1-9]\d{0,2}(?:[., ]\d{3})+"
SIZE_RE = re.compile(rf"(?:(\d+)\s*[x×*]\s*)?(?<![\d.,])({THOUSANDS}|\d+(?:[.,]\d+)?)\s*(kg|grams?|gr|g|ml|cl|dl|ltr|liter|litre|l)\b", re.IGNORECASE)


def number(value, high=MAX_SIZE):
    if isinstance(value, bool):
        return None
    try:
        found = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return found if 0 <= found <= high else None


def size(amount, unit):
    """{amount, unit} in g or ml, or None."""
    unit, times = SIZES.get(str(unit or "").strip().lower(), (None, 0))
    found = number(amount)
    found = round(found * times, 2) if unit and found else 0
    return {"amount": found, "unit": unit} if 0 < found <= MAX_SIZE else None


def size_in(text):
    """The size a text names, such as "1,5 l", "500 g" or "6 x 330 ml", all of it counted. "1.000 g" is a kilo, since nobody
    prints a gram with three decimals, and so is "1.000 kg"."""
    found = SIZE_RE.search(str(text or ""))
    if not found:
        return None
    figure, unit = re.sub(r"\s", " ", found.group(2)), found.group(3)
    if re.fullmatch(THOUSANDS, figure) and (SIZES[unit.lower()][1] == 1 or " " in figure):
        figure = re.sub(r"[., ]", "", figure)
    one = size(figure.replace(",", "."), unit)
    return one and size(one["amount"] * int(found.group(1) or 1), one["unit"])


def values_of(raw):
    """The known numbers in a dict, or an empty dict."""
    out = {}
    for key in VALUES:
        found = number(raw.get(key)) if isinstance(raw, dict) else None
        if found is not None:
            out[key] = round(found, 3)
    return out


def doubts(values, basis):
    """The keys whose number cannot be right, so he looks at them: more in it than it weighs, a part above its whole, or
    kilojoules given as calories. Calories the main numbers do not explain are no doubt by themselves: alcohol has them."""
    out = set()
    grams = {key: value for key, value in values.items() if key.endswith("_g")}
    if basis != SERVING:
        out.update(key for key, value in grams.items() if value > PER)
        if sum(values.get(key, 0) for key in ("protein_g", "carbs_g", "fat_g")) > PER + 5:
            out.update(key for key in ("protein_g", "carbs_g", "fat_g") if key in values)
    if values.get(KCAL, 0) > (MAX_SERVING_KCAL if basis == SERVING else MAX_KCAL_100):
        out.add(KCAL)
    for part, whole in (("sugar_g", "carbs_g"), ("saturated_fat_g", "fat_g")):
        if part in values and whole in values and values[part] > values[whole] + 0.5:
            out.update((part, whole))
    if all(key in values for key in MAIN):
        told = 4 * values["protein_g"] + 4 * values["carbs_g"] + 9 * values["fat_g"]
        if values[KCAL] > 50 and told > 0 and abs(values[KCAL] / KJ - told) <= 0.15 * told:
            out.add(KCAL)
    return [key for key in VALUES if key in out]


def missing(product):
    """The main numbers a product lacks."""
    return [key for key in MAIN if key not in product["values"]]


def servings_in(product, amount, unit):
    """What `amount` of `unit` comes to in the product's own basis: (times its numbers, size in g or ml or None), or None
    when the product does not say how the two compare."""
    basis, serving, pack = product["basis"], product.get("serving"), product.get("pack")
    if unit == PACK:
        if pack is None:
            return None
        amount, unit = amount * pack["amount"], pack["unit"]
    if unit == SERVING:
        if basis == SERVING:
            return amount, (serving and {"amount": amount * serving["amount"], "unit": serving["unit"]})
        if serving is None:
            return None
        amount, unit = amount * serving["amount"], serving["unit"]
    eaten = {"amount": amount, "unit": unit}
    if basis == SERVING:
        return (amount / serving["amount"], eaten) if serving and serving["unit"] == unit else None
    return (amount / PER, eaten) if unit == basis else None


def units(product):
    """The ways he can say how much, the likeliest first."""
    return [unit for unit in (SERVING, GRAM, ML, PACK) if servings_in(product, 1, unit)]


def title(product):
    name, brand = product["name"], product.get("brand") or ""
    return name if not brand or brand.lower() in name.lower() else f"{brand} {name}"


def plain(value):
    return f"{value:.2f}".rstrip("0").rstrip(".")


def eaten(product, amount, unit):
    """The food entry for an amount of a product, its numbers scaled once from what is printed. A ValueError says why not."""
    amount = number(amount)
    if not amount or unit not in UNITS:
        raise ValueError("say how much of it")
    if unit in (SERVING, PACK) and amount > MAX_SERVINGS:
        raise ValueError("that is too much of it")
    scaled = servings_in(product, amount, unit)
    if scaled is None:
        raise ValueError("the product does not say how much that is")
    times, weight = scaled
    if weight and not 0.5 <= weight["amount"] <= MAX_EATEN:
        raise ValueError("that is too much of it" if weight["amount"] > 1 else "that is too little of it")
    values = {key: value * times for key, value in product["values"].items()}
    kcal = values.pop(KCAL, None)
    food = {"name": title(product), "kcal": None if kcal is None else round(kcal), "product": product["id"]}
    if weight:
        food["grams"] = max(1, round(weight["amount"]))
        if weight["unit"] == ML:
            food["unit"] = ML
    else:
        food["name"] = f"{food['name'][:44]}, {plain(amount)} serving{'s' * (amount != 1)}"
    nutrients = {key: round(value, places(key)) for key, value in values.items()}
    if nutrients:
        food["n"] = nutrients
    return food
