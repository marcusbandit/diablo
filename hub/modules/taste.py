"""Taste: what the owner and the people around him like and dislike, kept so both voices can use it.

An entry is a person, a category (food, clothing, style, places, sites, music, other, or a free
one), an item, an optional context the stance holds in ("potato" disliked "on pizza" while potato
on its own is liked), a stance from love to avoid (avoid covers allergies), a note, a certainty and
an aspiration: toward when he wants to come to like it, away when he wants to move away from it.
His own words are high certainty; what he says about other people is low, since it is second hand,
and what a voice guessed is medium. One entry per person, category, item and context: saying it
again replaces it.

food_delivery_options reads his food dislikes through food_rules and avoided, so a dish that names
one (in Danish or English) is left out, or flagged when he wants to come to like it.
"""

import re
import time

from .. import db, owner
from .common import ActFailed

ID = "taste"
TITLE = "Taste"
WRITES = ("taste_add", "taste_update", "taste_remove")
CACHES = ()

OWNER = owner.card()
OWNER_KEY = "owner"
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
    "ingredients": "food", "meat": "food", "kød": "food", "mad": "food", "drikke": "food", "takeaway": "food",
}
ASPIRATION_ALIASES = {
    "toward": "toward", "towards": "toward", "wants to like": "toward", "like": "toward", "learn": "toward",
    "away": "away", "move away": "away", "wants to move away from": "away", "less": "away", "quit": "away",
}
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
    (("nut", "nuts", "nød*"), ("peanut*", "jordnød*", "cashew*", "almond*", "mandel*", "mandler"), ("nutella",)),
)
NEGATION = re.compile(r"(?<!\w)(?:without|uden|no|ingen|minus|not|ikke|sans|except|undtagen|hold the)(?!\w)[^,;.]*")

TOOLS = [
    {
        "name": "taste_add",
        "description": (
            f"Log what {owner.called()} or someone he knows likes or dislikes, one or several entries at once. Call it whenever "
            "he states a like or dislike (\"I hate mushrooms\", \"Alex loves sushi\", \"no potato on pizza\"), for food, "
            f"clothing, style, places, sites, music or anything else. person is left out for {owner.called()} himself; anyone "
            "else is logged at low certainty, since it is second hand. context scopes a stance: potato disliked "
            "on pizza, liked on its own. aspiration toward when he wants to come to like it, away when he wants to "
            "move away from it. Saying the same item again replaces it. Confirm in a few words."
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
            f"Read the taste profile: what {owner.called()} and his people like and dislike, by person and category, with "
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
]


class TasteError(ValueError):
    pass


def _flat(text, limit):
    return re.sub(r"\s+", " ", str(text or "")).strip().strip(".,;:")[:limit].strip()


def key_of(text):
    return re.sub(r"[^\w ]+", "", _flat(text, MAX_TEXT).lower()).strip()


def key_for(person):
    """The stored key of a person: the owner's entries keep one fixed key, whatever his name is."""
    return OWNER_KEY if person == OWNER else key_of(person)


def adopt_owner_rows():
    """Entries stored under his name before the key was fixed become his."""
    named = key_of(owner.name())
    if named and named != OWNER_KEY:
        db.rekey_tastes(named, OWNER_KEY, OWNER)


def person_of(name):
    shown = _flat(name, 40)
    if not shown or key_of(shown) in ("me", "him", "owner", "i", "self", key_of(OWNER)):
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
    inferred = bool(raw.get("inferred")) or (not own_word and base.get("source") == "inferred" and "certainty" not in raw)
    certainty = raw.get("certainty")
    if certainty is None and base and key_for(person) == base.get("person_key") and not own_word:
        certainty = base.get("certainty")
    context = context_of(pick("context"))
    return {
        "person": person, "person_key": key_for(person),
        "category": category_of(pick("category")),
        "item": item[:1].upper() + item[1:], "item_key": key_of(item),
        "context": context, "context_key": context_key(context),
        "stance": stance_of(pick("stance")),
        "note": _flat(pick("note"), MAX_NOTE),
        "certainty": certainty_of(certainty, person, inferred),
        "source": "inferred" if inferred else (base.get("source") if base and not own_word else source),
        "aspiration": aspiration_of(pick("aspiration")),
        "created": base.get("created", now), "updated": now,
    }


def add(entries, source="said", now=None):
    now = time.time() if now is None else now
    if isinstance(entries, dict):
        entries = [entries]
    checked = [entry_of(raw, source, now) for raw in list(entries or [])[:MAX_ADD]]
    if not checked:
        raise TasteError("nothing to add: give at least one entry with an item and a stance")
    done = []
    for entry in checked:
        entry_id, outcome = db.put_taste(entry)
        done.append((dict(entry, id=entry_id), outcome))
    return done


def _id(value):
    text = str(value if value is not None else "").strip().lstrip("#")
    if not text.isdigit():
        raise TasteError("give the entry's id from taste_list")
    return int(text)


def update(entry_id, changes, source="said", now=None):
    now = time.time() if now is None else now
    row = db.taste(_id(entry_id))
    if row is None:
        raise TasteError(f"no taste entry {entry_id}")
    entry = entry_of({k: v for k, v in (changes or {}).items() if k != "id"}, source, now, base=row)
    if not db.set_taste(row["id"], entry):
        raise TasteError(f"{entry['person']} already has an entry for {entry['item']}{' ' + entry['context'] if entry['context'] else ''}")
    return dict(entry, id=row["id"])


def remove(entry_id):
    row = db.taste(_id(entry_id))
    if row is None or not db.remove_taste(row["id"]):
        raise TasteError(f"no taste entry {entry_id}")
    return row


def entries(person=None, category=None, query=None):
    adopt_owner_rows()
    person_key = None if person in (None, "", "all", "everyone") else key_for(person_of(person))
    rows = db.tastes(person_key, category_of(category) if category else None)
    for row in rows:
        if row["person_key"] == OWNER_KEY:
            row["person"] = OWNER
    words = key_of(query).split()
    if words:
        rows = [r for r in rows if all(w in key_of(f"{r['item']} {r['context']} {r['note']}") for w in words)]
    return sorted(rows, key=lambda r: (r["person_key"] != OWNER_KEY, r["person_key"], _cat_order(r["category"]),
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
        extra.append("second hand" if entry["certainty"] == "low" and entry["person_key"] != OWNER_KEY else f"{entry['certainty']} certainty")
    return text + (f" ({'; '.join(extra)})" if extra else "")


def list_text(person=None, category=None, query=None):
    rows = entries(person, category, query)
    if not rows:
        return "Nothing in the taste profile matches." if (person or category or query) else "The taste profile is empty."
    lines, current = [], None
    for row in rows:
        head = (row["person"], row["category"])
        if head != current:
            lines.append(f"{row['person']}, {row['category']}:")
            current = head
        lines.append(f"- {words_of(row)} [{row['id']}]")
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
    low = key_of(text)
    for heads, narrower, ignore in FOOD_WORDS:
        if any(phrase in low for phrase in ignore):
            break
        if any(re.fullmatch(_pattern(word), low) for word in heads):
            return heads + narrower, ignore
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
    A rule the request itself names is skipped, so "mushroom pizza" asked for by name comes back."""
    whole = f"{text} {section}"
    for rule in rules:
        _row, words, ignore, context = rule
        if asked and asked_for(rule, asked):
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
    return row["stance"] == "avoid" or row["aspiration"] != "toward"


def food_line(rules=None, asked=""):
    """What the delivery answer says about his food dislikes: which to keep out, which dishes are only
    marked, and which he asked for by name."""
    rules = food_rules() if rules is None else rules
    named = [rule for rule in rules if asked and asked_for(rule, asked)]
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


def call(name, arguments):
    arguments = arguments or {}
    try:
        if name == "taste_add":
            raw = arguments.get("entries")
            if raw is None and arguments.get("item"):
                raw = [arguments]
            done = add(raw or [], source="said")
            return "Taste profile: " + "; ".join(
                f"{'updated' if outcome == 'updated' else 'added'} {entry['person']} {words_of(entry)} [{entry['id']}]"
                for entry, outcome in done) + "."
        if name == "taste_list":
            return list_text(arguments.get("person"), arguments.get("category"), arguments.get("query"))
        if name == "taste_update":
            entry = update(arguments.get("id"), arguments)
            return f"Updated: {entry['person']} {words_of(entry)} [{entry['id']}]."
        if name == "taste_remove":
            row = remove(arguments.get("id"))
            return f"Removed: {row['person']} {words_of(row)}."
    except TasteError as error:
        return f"not done: {error}"
    raise LookupError(name)


def act(action, args):
    args = args or {}
    try:
        if action == "add":
            entry, outcome = add([args], source="app")[0]
            return f"{'Updated' if outcome == 'updated' else 'Added'} {entry['item']}."
        if action == "update":
            entry = update(args.get("id"), args, source="app")
            return f"Updated {entry['item']}."
        if action == "remove":
            row = remove(args.get("id"))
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
            people.append({"person": row["person"], "key": row["person_key"], "own": row["person_key"] == OWNER_KEY, "groups": []})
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
