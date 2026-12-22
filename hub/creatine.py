"""Creatine he takes as a supplement, measured in ml and counted in estimated grams.

He measures creatine monohydrate with level scoops, so a dose is kept as the ml he said. Grams are worked
out when they are shown: ml times one density, the setting meals.creatine_g_per_ml (default 0.6 g/ml), so
a corrected density changes every day at once. A day holds any number of doses and they add up. The
daily tick in hub/checkins.py stays the answer to "taken today"; the doses are how much.

A dose comes from a logged meal ("creatine 6.5 ml", "two 5 ml scoops"), which the meal log reads here first and
the meal estimate second, or from a backfill (hub/creatinefill.py). Every gram figure is an estimate.
"""

import re

from . import settings
from .parts.meals import store

DENSITY_KEY = "meals.creatine_g_per_ml"
DENSITY_DEFAULT = 0.6
MAX_DOSE_ML = 40
MAX_DOSES = 12

NUMBER_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
AMOUNT = r"(?P<amt>(?P<n>\d+(?:[.,]\d+)?)\s*ml\b)"
COUNT = r"(?:(?P<before>\d+|" + "|".join(NUMBER_WORDS) + r")(?:\s*(?:x|×)\s*|\s+times\s+|\s+(?:level\s+|flad\s+)?))?"
AFTER = (r"(?:\s*(?:x|×)\s*(?P<times>\d+)\b|(?:\s+(?:of\s+)?(?:creatine|kreatin))?"
         r"\s+(?P<twice>twice|two times|three times|2 times|3 times|to gange)\b)?")
DOSE = re.compile(r"(?<![\w.,])" + COUNT + AMOUNT + AFTER, re.IGNORECASE)
AMOUNT_HINT = re.compile(r"\d|\bml\b|scoop|skefuld", re.IGNORECASE)
CREATINE = re.compile(r"\b(?:creatine|kreatin)\b", re.IGNORECASE)
SCOOP = re.compile(r"\s*(?:level\s+|flad\s+)?(?:scoops?|skefulde?r?|skeer?)\b", re.IGNORECASE)
FILLER = {"of", "is", "was", "about", "around", "approx", "x"}
LIQUID = re.compile(r"\s*(?:of\s+)?(?:water|milk|juice|coffee|latte|tea|vand|mælk|kaffe|matcha|smoothie|shake|oat)", re.IGNORECASE)


def density():
    """Grams in one ml of the powder, from the setting; the default when it is missing or not a positive number."""
    try:
        value = float(str(settings.get(DENSITY_KEY) or "").replace(",", "."))
    except (TypeError, ValueError):
        return DENSITY_DEFAULT
    return value if 0 < value < 5 else DENSITY_DEFAULT


def grams(ml, per_ml=None):
    return round(ml * (density() if per_ml is None else per_ml), 1)


def times_of(found):
    if found.group("before"):
        word = found.group("before").lower()
        return int(word) if word.isdigit() else NUMBER_WORDS[word]
    if found.group("times"):
        return int(found.group("times"))
    if found.group("twice"):
        word = found.group("twice").lower()
        return 3 if word.startswith(("three", "3")) else 2
    return 1


def plain(between, stops=False):
    """Whether only a filler word, or punctuation unless stops is set, stands between an amount and creatine."""
    if stops and re.search(r"[,;:.]", between):
        return False
    return all(word.lower() in FILLER for word in re.findall(r"[^\W\d_]+", between))


def parse(text):
    """The doses of creatine in ml a line says he took, one number per scoop taken, or [] when it gives no amount
    next to creatine. An amount counts when a scoop follows it or creatine stands right beside it, so a 30 ml
    espresso in the same line is not a dose; "two 5 ml scoops" is two doses of 5 and "creatine 6.5 ml" one of 6.5."""
    text = str(text or "")
    if not CREATINE.search(text):
        return []
    named = [(m.start(), m.end()) for m in CREATINE.finditer(text)]
    doses = []
    for found in DOSE.finditer(text):
        ml = float(found.group("n").replace(",", "."))
        times = times_of(found)
        if not 0 < ml <= MAX_DOSE_ML or not 1 <= times <= 6:
            continue
        start, end = found.span("amt")
        scoop = SCOOP.match(text[end:end + 40])
        near_before = any(0 <= start - stop <= 30 and plain(text[stop:start]) for _, stop in named)
        near_after = any(0 <= first - end <= 30 and plain(text[end:first], stops=True) for first, _ in named)
        if not (scoop or near_before or near_after) or (not scoop and LIQUID.match(text[end:])):
            continue
        doses.extend([ml] * times)
    return doses[:MAX_DOSES]


def day_of(ts):
    from .modules import meals

    return meals.day_of(ts).isoformat()


def note_meal(meal_id, ts, doses):
    """Keeps the doses a logged meal holds; nothing changes when it gives none."""
    cleaned = [round(float(ml), 2) for ml in doses or () if 0 < float(ml) <= MAX_DOSE_ML][:MAX_DOSES]
    store.set_creatine_doses(meal_id, day_of(ts), ts, cleaned, "meal")
    return cleaned


def meal_doses(meal_id):
    return [d["ml"] for d in store.creatine_doses_of(meal_id)]


def day_doses(day):
    return store.creatine_doses(day, day)


def summary(day, food_g=0.0):
    """One day's creatine: the supplement in ml and estimated grams, the food's estimate, and the total. Every
    gram is an estimate. food_g is what the day's food nutrients add up to."""
    doses = day_doses(day)
    ml = round(sum(d["ml"] for d in doses), 2)
    per_ml = density()
    supplement = round(ml * per_ml, 1)
    food = round(float(food_g or 0), 1)
    return {"day": day, "ml": ml, "doses": len(doses), "supplement_g": supplement, "food_g": food,
            "total_g": round(supplement + food, 1), "density": per_ml, "estimated": True,
            "backfilled": sum(1 for d in doses if d["estimated"])}
