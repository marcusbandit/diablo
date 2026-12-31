"""Taste: what the owner and the people around him like and dislike, kept so both voices can use it.

An entry is a person, a category (food, clothing, style, places, sites, music, other, or a free
one), an item, an optional context the stance holds in ("potato" disliked "on pizza" while potato
on its own is liked), a stance from love to avoid (avoid covers allergies), a note, a certainty and
an aspiration: toward when he wants to come to like it, away when he wants to move away from it.
His own words are high certainty; what he says about other people is low, since it is second hand,
and what a voice guessed is medium. One entry per person, category, item and context: saying it
again replaces it. An allergy he stated stays as he said it until he changes it himself, on the Taste
page or by saying so (his_say).

food_delivery_options reads his food dislikes through food_rules and avoided, so a dish that names
one (in Danish or English) is left out, or flagged when he wants to come to like it.
"""

import re
import time

from ... import jev, outside, owner, questions
from . import store
from ...modules.common import ActFailed

ID = "taste"
TITLE = "Taste"
CACHES = ()

OWNER = owner.called()
STANCES = ("love", "like", "neutral", "dislike", "hate", "avoid")
CATEGORIES = ("food", "clothing", "style", "places", "sites", "music", "other")
CERTAINTIES = ("high", "medium", "low")
ASPIRATIONS = ("toward", "away")
NEGATIVE = ("dislike", "hate", "avoid")
MAX_TEXT = 80
MAX_NOTE = 240
MAX_ADD = 40

STANCE_ALIASES = {
    "allergy": "avoid", "allergic": "avoid", "loves": "love", "likes": "like", "dislikes": "dislike",
    "hates": "hate", "avoids": "avoid", "ok": "neutral", "fine": "neutral", "meh": "neutral",
}
CATEGORY_ALIASES = {
    "foods": "food", "drink": "food", "drinks": "food", "dish": "food", "dishes": "food", "cuisine": "food",
    "clothes": "clothing", "fashion": "style", "place": "places", "restaurant": "places", "restaurants": "places",
    "site": "sites", "website": "sites", "websites": "sites", "web": "sites", "song": "music", "songs": "music",
    "artist": "music", "artists": "music", "band": "music", "bands": "music",
    "fruit": "food", "fruits": "food", "frugt": "food", "vegetable": "food", "vegetables": "food", "veggies": "food",
    "grøntsager": "food", "snack": "food", "snacks": "food", "dessert": "food", "desserts": "food", "sweets": "food",
    "candy": "food", "slik": "food", "spice": "food", "spices": "food", "krydderier": "food", "ingredient": "food",
    "ingredients": "food", "allergy": "food", "allergies": "food", "allergen": "food", "allergens": "food", "allergi": "food",
    "nuts": "food", "nødder": "food", "dairy": "food", "meat": "food", "kød": "food", "mad": "food", "drikke": "food", "takeaway": "food",
}
ASPIRATION_ALIASES = {
    "toward": "toward", "towards": "toward", "wants to like": "toward", "like": "toward", "learn": "toward",
    "away": "away", "move away": "away", "wants to move away from": "away", "less": "away", "quit": "away",
}
ALLERGY = re.compile(r"allerg|anaphyla|anafyla|intoleran|(?<!\w)(?:tåler(?:\s+\w+)?\s+ikke|coeliac|celiac|cøliaki)(?!\w)", re.IGNORECASE)
SPEAKS_OF_IT = re.compile(ALLERGY.pattern + r"|(?<!\w)(?:tåler|tolerate)(?!\w)", re.IGNORECASE)
NO_ALLERGY = re.compile(r"(?:(?<!\w)(?:not|no|never|ikke|ingen|aldrig)|n't)\s+(?:(?!mild|just|only|kun|bare)\w+\s+){0,2}(?:allerg|intoleran)\w*", re.IGNORECASE)
FREE_OF = re.compile(r"(?<!\w)\w+(?:[- ]free|-?fri(?:t|e)?)(?!\w)", re.IGNORECASE)
APART = ("clothing", "style", "sites", "music")
ALLERGIC = ("allergy", "allergic")
CONTEXT_LEAD = ("on", "in", "with", "as", "for", "at", "på", "i", "med", "som", "til")

FOOD_WORDS = (
    (("mushroom*", "svamp*", "champignon*"),
     ("portobello*", "shiitake", "kantarel*", "karljohan*", "østershat*", "enoki", "trøffel*", "truffle*"), ()),
    (("bell pepper*", "sweet pepper*", "peberfrugt*", "pepper", "peppers"),
     ("red pepper*", "green pepper*", "yellow pepper*", "paprikastrimler"),
     ("black pepper", "white pepper", "salt and pepper", "salt & pepper", "pepper sauce", "peppersauce", "chili pepper",
      "jalapeño pepper", "jalapeno pepper", "lemon pepper", "pepper steak", "peppersteak")),
    (("potato*", "kartof*"), ("pommes", "fries", "frites", "rösti", "rosti", "hash brown*"), ()),
    (("salad*", "salat*"), ("rucola", "ruccola", "arugula", "rocket", "iceberg", "spinat", "spinach"),
     ("salatost", "potato salad", "kartoffelsalat")),
    (("pizza*", "*pizza*"), ("calzone*", "pinsa*"), ()),
    (("onion*", "løg"), ("rødløg", "forårsløg", "spring onion*"), ("hvidløg",)),
    (("garlic", "hvidløg*"), (), ()),
    (("tomato*", "tomat*"), (), ()),
    (("olive*", "oliven"), (), ("olive oil", "olivenolie")),
    (("cheese*", "ost", "oste*"), ("mozzarella", "cheddar", "feta", "parmesan*"), ()),
    (("cilantro", "coriander", "koriander"), (), ()),
    (("pineapple*", "ananas"), (), ()),
    (("shrimp*", "prawn*", "reje*"), (), ()),
    (("fish", "fisk*"), (), ()),
    (("pork", "svin*", "flæsk*"), ("bacon",), ()),
    (("beef", "okse*"), (), ()),
    (("chicken", "kylling*"), (), ()),
    (("egg", "eggs", "æg"), (), ()),
    (("avocado*",), (), ()),
    (("corn", "majs"), (), ()),
    (("aubergine*", "eggplant*"), (), ()),
    (("zucchini", "squash", "courgette*"), (), ()),
    (("peanut*", "pea nut*", "jordnød*", "groundnut*"), (), ()),
    (("tree nut*", "træ nød*", "trænød*"),
     ("nut", "nuts", "nød", "nødder", "cashew*", "almond*", "mandel*", "mandler", "hazelnut*", "hasselnød*", "nutella", "walnut*", "valnød*",
      "pecan*", "pekan*", "pistachio*", "pistacie*", "macadamia*"), ()),
    (("almond*", "mandel*", "mandler"), (), ()),
    (("cashew*",), (), ()),
    (("hazelnut*", "hasselnød*"), ("nutella",), ()),
    (("walnut*", "valnød*"), (), ()),
    (("milk", "mælk"), (), ("coconut milk", "kokosmælk", "oat milk", "havremælk", "rice milk", "rismælk", "soy milk", "sojamælk", "almond milk", "mandelmælk")),
    (("shellfish", "skaldyr*"),
     ("shrimp*", "prawn*", "reje*", "crab*", "krabbe*", "lobster*", "hummer", "mussel*", "musling*", "oyster*", "østers", "scallop*",
      "kammusling*", "clam*"), ()),
    (("wheat", "hvede*"), (), ()),
    (("soy", "soya", "soja*"), (), ()),
    (("sesame", "sesam*"), (), ()),
    (("strawberry", "strawberries", "jordbær*"), (), ()),
    (("cherry", "cherries", "kirsebær*"), (), ("cherry tomato",)),
    (("celery", "selleri*"), (), ()),
    (("mustard", "sennep*"), (), ()),
    (("nut", "nuts", "nød*"), ("peanut*", "jordnød*", "cashew*", "almond*", "mandel*", "mandler", "hazelnut*", "hasselnød*", "nutella", "walnut*",
                             "valnød*", "pecan*", "pekan*", "pistachio*", "pistacie*", "macadamia*"), ()),
)
NEGATION = re.compile(r"(?<!\w)(?:without|uden|no|ingen|minus|not|ikke|sans|except|undtagen|hold the)(?!\w)[^,;.]*")

TOOLS = owner.fill_all([
    {
        "name": "taste_add",
        "description": (
            "Log what {owner} or someone he knows likes or dislikes, one or several entries at once. Call it whenever "
            "he states a like or dislike (\"I hate mushrooms\", \"Alex loves sushi\", \"no potato on pizza\"), for food, "
            "clothing, style, places, sites, music or anything else. person is left out for {owner} himself; anyone "
            "else is logged at low certainty, since it is second hand. context scopes a stance: potato disliked "
            "on pizza, liked on its own. aspiration toward when he wants to come to like it, away when he wants to "
            "move away from it. Saying the same item again replaces it, but an allergy he stated stays until he says otherwise. Confirm in a few words."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "entries": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "item": {"type": "string", "description": "the thing itself, like \"mushrooms\" or \"wide jeans\""},
                            "stance": {"type": "string", "enum": [*STANCES, "allergy"]},
                            "category": {"type": "string", "description": "food, clothing, style, places, sites, music, other, or a free one; default food"},
                            "person": {"type": "string", "description": f"whose taste it is; left out, {OWNER}"},
                            "context": {"type": "string", "description": "where the stance holds, like \"on pizza\""},
                            "note": {"type": "string"},
                            "aspiration": {"type": "string", "enum": list(ASPIRATIONS)},
                            "certainty": {"type": "string", "enum": list(CERTAINTIES)},
                            "inferred": {"type": "boolean", "description": "true when you guessed it rather than heard it"},
                        },
                        "required": ["item", "stance"],
                    },
                },
            },
            "required": ["entries"],
        },
    },
    {
        "name": "taste_list",
        "description": (
            "Read the taste profile: what {owner} and his people like and dislike, by person and category, with "
            "contexts, notes, aspirations and certainty. Read it before recommending food, places, clothes, sites, "
            "music or gifts, and before asking him what he likes. Filter by person, category and words in the item."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "person": {"type": "string", "description": "a name, or \"all\" for everyone; left out, everyone"},
                "category": {"type": "string"},
                "query": {"type": "string", "description": "words in the item, context or note"},
            },
        },
    },
    {
        "name": "taste_update",
        "description": (
            "Change one taste entry by its id from taste_list: its stance, note, context, aspiration, certainty, "
            "category, item or person. Use it when his taste changes (\"I've come round to olives\")."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "integer"},
                "item": {"type": "string"},
                "stance": {"type": "string", "enum": [*STANCES, "allergy"]},
                "category": {"type": "string"},
                "person": {"type": "string"},
                "context": {"type": "string"},
                "note": {"type": "string"},
                "aspiration": {"type": "string", "enum": [*ASPIRATIONS, "none"]},
                "certainty": {"type": "string", "enum": list(CERTAINTIES)},
            },
            "required": ["id"],
        },
    },
    {
        "name": "taste_remove",
        "description": "Take a taste entry out of the profile by its id from taste_list, when he says it is wrong.",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "integer"}},
            "required": ["id"],
        },
    },
])


class TasteError(ValueError):
    pass


def _flat(text, limit):
    return re.sub(r"\s+", " ", str(text or "")).strip().strip(".,;:")[:limit].strip()


def key_of(text):
    return re.sub(r"[^\w ]+", "", _flat(text, MAX_TEXT).lower()).strip()


def person_of(name):
    shown = _flat(name, 40)
    if not shown or key_of(shown) in ("me", "him", key_of(OWNER), "owner", "i", "self"):
        return OWNER
    return shown[:1].upper() + shown[1:]


def stance_of(value):
    low = str(value or "").strip().lower()
    low = STANCE_ALIASES.get(low, low)
    if low not in STANCES:
        raise TasteError(f"no stance {value!r}; use one of {', '.join(STANCES)}")
    return low


def category_of(value):
    low = key_of(value) or "food"
    return CATEGORY_ALIASES.get(low, low)[:30]


def allergic(value):
    return str(value or "").strip().lower() in ALLERGIC


def tells_of_allergy(note):
    return bool(ALLERGY.search(NO_ALLERGY.sub(" ", str(note or ""))))


def aspiration_of(value):
    low = str(value or "").strip().lower()
    if low in ("", "none", "no", "null"):
        return ""
    if low in ASPIRATION_ALIASES:
        return ASPIRATION_ALIASES[low]
    raise TasteError(f"no aspiration {value!r}; use toward or away")


def context_of(value):
    text = _flat(value, MAX_TEXT)
    words = text.split()
    while words and words[0].lower() in CONTEXT_LEAD:
        words = words[1:]
    return text if words else ""


def context_key(value):
    words = key_of(value).split()
    while words and words[0] in CONTEXT_LEAD:
        words = words[1:]
    return " ".join(words)


def certainty_of(value, person, inferred=False):
    low = str(value or "").strip().lower()
    if low in CERTAINTIES:
        return low
    if person != OWNER:
        return "low"
    return "medium" if inferred else "high"


def entry_of(raw, source, now, base=None):
    """A whole row from a tool or app entry, over base when changing one."""
    base = base or {}
    raw = raw or {}
    pick = lambda name: raw[name] if name in raw and raw[name] is not None else base.get(name)
    item = _flat(pick("item"), MAX_TEXT)
    if not item:
        raise TasteError("an entry needs an item")
    person = person_of(pick("person"))
    own_word = source == "app"
    stance = stance_of(pick("stance"))
    told_avoid = stance == "avoid" and raw.get("stance") is not None or tells_of_allergy(raw.get("note"))
    inferred = bool(raw.get("inferred")) or (not own_word and base.get("source") == "inferred" and "certainty" not in raw and not told_avoid)
    certainty = raw.get("certainty")
    if certainty is None and base and person == base.get("person") and not own_word and (inferred or base.get("source") != "inferred"):
        certainty = base.get("certainty")
    context = context_of(pick("context"))
    category, note = category_of(pick("category")), _flat(pick("note"), MAX_NOTE)
    if allergic(raw.get("stance")):
        category = category if category in CATEGORIES else "food"
        note = note if tells_of_allergy(note) else "; ".join(filter(None, ("allergy", note)))
    elif base.get("stance") == "avoid" != stance and note == base["note"]:
        note = re.sub(r"^allergy(?:;\s*)?", "", note)
    return {
        "person": person, "person_key": key_of(person),
        "category": category,
        "item": item[:1].upper() + item[1:], "item_key": key_of(item),
        "context": context, "context_key": context_key(context),
        "stance": stance,
        "note": note,
        "certainty": certainty_of(certainty, person, inferred),
        "source": "inferred" if inferred else (base.get("source") if base and base.get("source") != "inferred" and not own_word else source),
        "aspiration": aspiration_of(pick("aspiration")),
        "created": base.get("created", now), "updated": now,
    }


def stated(row):
    """Whether this is an allergy he told of, or a food he avoids, which only he changes or takes out."""
    return (bool(row) and row["stance"] in NEGATIVE and row["source"] != "inferred"
            and (row["stance"] == "avoid" and row["category"] == "food" or tells_of_allergy(row["note"])))


def covers(row, entry):
    """Whether what entry says somebody is fine with holds what row says they avoid: peanut butter, beside peanuts."""
    if not stated(row) or entry["stance"] in NEGATIVE or row["person_key"] != entry["person_key"]:
        return False
    if entry["category"] in APART and row["category"] in ("food", *APART) and entry["category"] != row["category"]:
        return False
    whole = NEGATION.sub(" ", FREE_OF.sub(" ", f"{entry['item']} {entry['context']}".lower()))
    return _matches(whole, *_group(row["item"])) and (not row["context_key"] or _matches(whole, *_group(row["context_key"])))


def his_say(row, guard, doing):
    """Whether his own lines of the last hour ask for this change to an allergy he stated: they name it or speak of an
    allergy, and Jev reads them as asking for it. No Jev is no."""
    lines = outside.his_lines(guard)
    whole = "\n".join(lines)
    if not SPEAKS_OF_IT.search(whole) and not _matches(whole, *_group(row["item"])):
        return False
    state = (f"{OWNER} talks to his assistant. His lines, oldest first:\n" + "\n".join(f"- {line}" for line in lines)
             + f"\n\nHis taste profile says: {row['person']} {words_of(row)}. {OWNER} said so himself.\nThe assistant now wants to {doing}.")
    asked = {"asked": {"type": "choice", "criteria": {
        "asked": f"{OWNER}'s own lines ask for this very change, or say that this allergy is wrong or over, or that this food is fine",
        "own idea": "his lines only mention the food, ask about it, or say nothing of the allergy itself",
    }, "instructions": "Do his own lines ask for this change to the allergy? Only his lines count."}}
    return jev.sure(jev.choose(state, asked, origin="jev taste"), "asked", outside.SURE) == "asked"


def _kept(row):
    return TasteError(f"{row['person']} {words_of(row)}{f" [{row['id']}]" if row.get('id') else ''} stays: it is an allergy he stated, and only he changes or removes it. "
                      "Ask him, or tell him it can be changed on the Taste page")


def _hold(row, his, guard, doing):
    if stated(row) and not his and not his_say(row, guard, doing):
        raise _kept(row)


def add(entries, source="said", now=None, guard="main", his=False):
    now = time.time() if now is None else now
    if isinstance(entries, dict):
        entries = [entries]
    checked = [entry_of(raw, source, now) for raw in list(entries or [])[:MAX_ADD]]
    if not checked:
        raise TasteError("nothing to add: give at least one entry with an item and a stance")
    there, cleared, held = {}, set(), store.tastes()
    for at, entry in enumerate(checked):
        row = store.same(entry) or next((one for one in reversed(checked[:at]) if store.key(one) == store.key(entry)), None)
        if stated(row) and entry["stance"] == "avoid" and entry["note"] in ("", "allergy", row["note"]) and not his:
            there[at] = row
            continue
        for stays in ([row] if stated(row) else []) + [one for one in held + checked[:at] if one is not row and covers(one, entry)]:
            if entry["source"] == "inferred":
                raise _kept(stays)
            _hold(stays, his, guard, f"note that {entry['person']} {words_of(entry)}")
            cleared.add(store.key(stays))
    done = []
    for at, entry in enumerate(checked):
        if at in there:
            row = store.same(entry) or there[at]
            done.append((row, "kept"))
            continue
        done.append(_put(entry, cleared, his))
    return done


def _put(entry, cleared, his):
    try:
        entry_id, outcome = store.put_taste(entry, lambda row: not his and stated(row) and store.key(row) not in cleared)
    except store.Held as held:
        raise _kept(held.row)
    return dict(entry, id=entry_id), outcome


def _id(value):
    text = str(value if value is not None else "").strip().lstrip("#")
    if not text.isdigit():
        raise TasteError("give the entry's id from taste_list")
    return int(text)


def update(entry_id, changes, source="said", now=None, guard="main", his=False):
    now = time.time() if now is None else now
    row = store.taste(_id(entry_id))
    if row is None:
        raise TasteError(f"no taste entry {entry_id}")
    entry = entry_of({k: v for k, v in (changes or {}).items() if k != "id"}, source, now, base=row)
    _hold(row, his, guard, f"change that to: {entry['person']} {words_of(entry)}")
    for stays in store.tastes(entry["person_key"]):
        if stays["id"] != row["id"] and covers(stays, entry):
            _hold(stays, his, guard, f"note that {entry['person']} {words_of(entry)}")
    if not store.set_taste(row["id"], entry):
        raise TasteError(f"{entry['person']} already has an entry for {entry['item']}{' ' + entry['context'] if entry['context'] else ''}")
    return dict(entry, id=row["id"])


def remove(entry_id, guard="main", his=False):
    row = store.taste(_id(entry_id))
    _hold(row, his, guard, "take that out of the profile")
    if row is None or not store.remove_taste(row["id"]):
        raise TasteError(f"no taste entry {entry_id}")
    return row


def entries(person=None, category=None, query=None):
    person_key = None if person in (None, "", "all", "everyone") else key_of(person_of(person))
    rows = store.tastes(person_key, category_of(category) if category else None)
    words = key_of(query).split()
    if words:
        rows = [r for r in rows if all(w in key_of(f"{r['item']} {r['context']} {r['note']}") for w in words)]
    return sorted(rows, key=lambda r: (r["person_key"] != key_of(OWNER), r["person_key"], _cat_order(r["category"]), not stated(r),
                                       STANCES.index(r["stance"]), r["item_key"]))


def _cat_order(category):
    return (CATEGORIES.index(category) if category in CATEGORIES else len(CATEGORIES), category)


def words_of(entry):
    """How an entry reads in a sentence: "dislikes potato on pizza (wants to come to like it)"."""
    verb = {"love": "loves", "like": "likes", "neutral": "is neutral on", "dislike": "dislikes", "hate": "hates",
            "avoid": "avoids"}[entry["stance"]]
    text = f"{verb} {entry['item'].lower() if entry['category'] == 'food' else entry['item']}"
    if entry["context"]:
        text += f" {entry['context']}"
    extra = []
    if entry["note"]:
        extra.append(entry["note"])
    if entry["aspiration"] == "toward":
        extra.append("wants to come to like it")
    elif entry["aspiration"] == "away":
        extra.append("wants to move away from it")
    if entry["certainty"] != "high":
        extra.append("second hand" if entry["certainty"] == "low" and entry["person"] != OWNER else f"{entry['certainty']} certainty")
    return text + (f" ({'; '.join(extra)})" if extra else "")


def list_text(person=None, category=None, query=None):
    rows = entries(person, category, query)
    if not rows:
        return "Nothing in the taste profile matches." if (person or category or query) else "The taste profile is empty."
    lines, current, held = [], None, store.tastes()
    for row in rows:
        head = (row["person"], row["category"])
        if head != current:
            lines.append(f"{row['person']}, {row['category']}:")
            current = head
        stays = next((one for one in held if covers(one, row)), None)
        lines.append(f"- {words_of(row)} [{row['id']}]" + (f", but {words_of(stays)}, and that comes first" if stays else ""))
    return "\n".join(lines)


def _pattern(word):
    word = word.lower()
    lead = "" if word.startswith("*") else r"(?<!\w)"
    word = word.lstrip("*")
    if word.endswith("*"):
        return lead + re.escape(word[:-1]) + r"\w*"
    return lead + re.escape(word) + r"(?:s|es)?(?!\w)"


def _group(text):
    """The words that count for an item or context, Danish and English, and the phrases to ignore.
    A head word ("mushrooms", "kartofler") widens to its whole group; a narrower item ("feta", "black
    pepper", "olive oil") counts only as itself."""
    low = re.sub(r"\s+(?:allerg\w*|intoleran\w*)$", "", key_of(text))
    for heads, narrower, ignore in FOOD_WORDS:
        if any(phrase in low for phrase in ignore):
            break
        if any(re.fullmatch(_pattern(word), low) for word in heads):
            return heads + narrower, ignore
    if len(low) > 4 and low.endswith("ies"):
        return (low, low[:-3] + "y", low[:-1] + "*"), ()
    stem = low.rstrip("s") if len(low) > 4 else low
    return ((low, stem + "*") if stem != low else (low,)), ()


def _matches(text, words, ignore):
    low = str(text or "").lower()
    for phrase in ignore:
        low = low.replace(phrase, " ")
    return any(re.search(_pattern(word), low) for word in words)


def food_rules():
    """His food dislikes as rules: (entry, item words, ignored phrases, context words or None)."""
    rules = []
    for row in entries(OWNER, "food"):
        if row["stance"] not in NEGATIVE:
            continue
        words, ignore = _group(row["item"])
        context = _group(row["context_key"]) if row["context_key"] else None
        rules.append((row, words, ignore, context))
    return rules


def asked_for(rule, asked):
    """True when the request names the disliked thing itself, and not after a without."""
    _row, words, ignore, context = rule
    wanted = NEGATION.sub(" ", str(asked or "").lower())
    return _matches(wanted, words, ignore) and (context is None or _matches(wanted, *context))


def _plain_section(section):
    return not re.search(r"&|\+|/|,|(?<!\w)(?:og|and|med|with)(?!\w)", str(section or "").lower())


def avoided(text, rules, asked="", section=""):
    """The first rule a dish breaks, or None. text is its title and description; section, its menu
    section, counts for the item and, when it is about one thing only ("Pizzaer"), for the context.
    A rule the request itself names is skipped, so "mushroom pizza" asked for by name comes back. An allergy he stated never is."""
    whole = f"{text} {section}"
    for rule in rules:
        _row, words, ignore, context = rule
        if asked and not stated(rule[0]) and asked_for(rule, asked):
            continue
        if not _matches(whole, words, ignore):
            continue
        if context is not None and not (_matches(text, *context) or (_plain_section(section) and _matches(section, *context))):
            continue
        return rule
    return None


def dropped(rule):
    """True when a dish breaking this rule is left out; a dislike he wants to come round to is only flagged."""
    row = rule[0]
    return stated(row) or row["stance"] == "avoid" or row["aspiration"] != "toward"


def food_line(rules=None, asked=""):
    """What the delivery answer says about his food dislikes: which to keep out, which dishes are only
    marked, and which he asked for by name."""
    rules = food_rules() if rules is None else rules
    named = [rule for rule in rules if asked and not stated(rule[0]) and asked_for(rule, asked)]
    keep_out = [rule for rule in rules if rule not in named and dropped(rule)]
    marked = [rule for rule in rules if rule not in named and not dropped(rule)]
    lines = []
    if keep_out:
        lines.append("His food dislikes: " + "; ".join(words_of(rule[0]) for rule in keep_out)
                     + ". Dishes with them are left out; never suggest one.")
    if marked:
        lines.append("He is trying to come round to: " + "; ".join(words_of(rule[0]) for rule in marked)
                     + ". Dishes with them are marked [taste: ...] and may be offered.")
    if named:
        lines.append("He asked for " + "; ".join(words_of(rule[0]).split(" ", 1)[1] for rule in named)
                     + " by name, so those dishes are kept.")
    return " ".join(lines)


def call(name, arguments, ctx=None):
    arguments, guard = arguments or {}, getattr(ctx, "guard", "main")
    try:
        if name == "taste_add":
            raw = arguments.get("entries")
            if raw is None and arguments.get("item"):
                raw = [arguments]
            done = add(raw or [], source="said", guard=guard)
            return "Taste profile: " + "; ".join(
                f"{ {'updated': 'updated', 'kept': 'already there:'}.get(outcome, 'added')} {entry['person']} {words_of(entry)} [{entry['id']}]"
                for entry, outcome in done) + "."
        if name == "taste_list":
            return list_text(arguments.get("person"), arguments.get("category"), arguments.get("query"))
        if name == "taste_update":
            entry = update(arguments.get("id"), arguments, guard=guard)
            return f"Updated: {entry['person']} {words_of(entry)} [{entry['id']}]."
        if name == "taste_remove":
            row = remove(arguments.get("id"), guard=guard)
            return f"Removed: {row['person']} {words_of(row)}."
    except TasteError as error:
        return f"not done: {error}"
    raise LookupError(name)


def act(action, args):
    args = args or {}
    # The hub's own token stands for his brain, so what comes with it is not his word.
    his = not questions.by_machine.get()
    try:
        if action == "add":
            entry, outcome = add([args], source="app", his=his)[0]
            return f"{'Updated' if outcome == 'updated' else 'Added'} {entry['item']}."
        if action == "update":
            entry = update(args.get("id"), args, source="app", his=his)
            return f"Updated {entry['item']}."
        if action == "remove":
            row = remove(args.get("id"), his=his)
            return f"Removed {row['item']}."
    except TasteError as error:
        raise ActFailed(str(error))
    raise ValueError(f"taste has no action {action}")


def _shown(row):
    return {key: row[key] for key in ("id", "item", "context", "stance", "note", "certainty", "aspiration", "source", "updated")}


def panel(section):
    rows = entries()
    people = []
    for row in rows:
        if not people or people[-1]["key"] != row["person_key"]:
            people.append({"person": row["person"], "key": row["person_key"], "own": row["person"] == OWNER, "groups": []})
        groups = people[-1]["groups"]
        if not groups or groups[-1]["category"] != row["category"]:
            groups.append({"category": row["category"], "entries": []})
        groups[-1]["entries"].append(_shown(row))
    blocks = [{"kind": "taste", "title": TITLE, "owner": OWNER, "stances": list(STANCES), "categories": list(CATEGORIES),
               "people": people}]
    for person in people:
        blocks.append({"kind": "list", "title": person["person"], "icon": "insights", "items": [{
            "title": f"{entry['item']} {entry['context']}".strip(),
            "detail": group["category"],
            "trailing": entry["stance"],
            "actions": [{"label": "Remove", "danger": True, "act": {"module": ID, "action": "remove", "args": {"id": entry["id"]}}}],
        } for group in person["groups"] for entry in group["entries"]]})
    return blocks
