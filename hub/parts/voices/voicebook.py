"""The catalogue of Fish Audio voices Diablo and Milim may speak in, by gender and mood (docs/voice.md).

The catalogue is a JSON file outside the repo, ~/.config/diablo/voices.json on the hub's box
(DIABLO_VOICES names another), with deploy/voices.example.json as its shape: a list of voices, each
with its Fish model id, a name, a gender (male voices are Diablo's, female ones Milim's), mood tags,
language notes and its calibrated pace. A missing file is an empty catalogue: each persona then
speaks in the voice of her plain setting, fish.voice_id or milim.fish_voice_id, as before.

A reply's voice is chosen on purpose. choose_voice names a mood, a name or an id within the speaking
persona's gender and stores the pick under voice.pick.<persona>; the next spoken reply of that persona
takes it and clears it, and the hub sends the voice with the turn's lines, so the desk speaks it at
once instead of waiting for its once a minute copy of the settings. keep makes the pick her default
by writing the plain setting. With voice.vibes on, a spoken turn now and then carries a note inviting
a mood voice that fits the reply.
"""

import json
import os
import random
import re
import tempfile
import time

from ... import fishaudio, owner, personas, settings

GENDERS = {personas.DIABLO: "male", personas.MILIM: "female"}
MOODS = ("sexiest", "calm", "dramatic", "playful", "formal", "warm", "mysterious", "menacing", "soft", "cheerful")
PICK_KEYS = {personas.DIABLO: "voice.pick.diablo", personas.MILIM: "voice.pick.milim"}
PICK_TTL_S = 900
VIBES_CHANCE = 0.15
FISH_ID = re.compile(r"^[0-9a-f]{32}$")
PACE_WPM = 200.0
REFERENCE = ("4ded85577e3243dcae310903d0ae75cc", 0.98)
PASSAGE = ("The lights in the study are off and the kettle is on. Your next meeting starts in twenty minutes, "
           "and the report you asked for is waiting on your desk. I tidied the mail while you were out: two "
           "letters need an answer today, the rest can wait until tomorrow morning.")


def path():
    return os.path.expanduser(os.environ.get("DIABLO_VOICES") or "~/.config/diablo/voices.json")


def _words(value):
    if isinstance(value, str):
        value = re.split(r"[,\s]+", value)
    out = []
    for word in value or []:
        word = str(word or "").strip().lower()
        if word and word not in out:
            out.append(word)
    return out


def _speed(value):
    try:
        speed = float(value)
    except (TypeError, ValueError):
        return None
    return round(max(fishaudio.SPEEDS[0], min(fishaudio.SPEEDS[1], speed)), 2) if speed > 0 else None


def clean(entry):
    """One catalogue entry in its stored shape, or None when it has no usable id or gender."""
    if not isinstance(entry, dict):
        return None
    voice_id = str(entry.get("id") or "").strip().lower()
    gender = str(entry.get("gender") or "").strip().lower()
    if not FISH_ID.match(voice_id) or gender not in GENDERS.values():
        return None
    out = {"id": voice_id, "name": str(entry.get("name") or "").strip()[:60] or voice_id[:8], "gender": gender,
           "moods": _words(entry.get("moods")), "language": str(entry.get("language") or "").strip()[:120]}
    speed = _speed(entry.get("speed"))
    if speed is not None:
        out["speed"] = speed
    note = str(entry.get("note") or "").strip()[:200]
    if note:
        out["note"] = note
    return out


_cache = {}


def load(where=None):
    """The catalogue's entries; empty when the file is missing or unreadable. Read again only when
    the file changed, since every spoken turn asks."""
    target = where or path()
    try:
        stamp = os.stat(target).st_mtime_ns
    except OSError:
        return []
    kept = _cache.get(target)
    if kept and kept[0] == stamp:
        return [dict(entry) for entry in kept[1]]
    try:
        with open(target, encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError):
        return []
    items = raw.get("voices") if isinstance(raw, dict) else raw
    entries, seen = [], set()
    for item in items if isinstance(items, list) else []:
        entry = clean(item)
        if entry is not None and entry["id"] not in seen:
            seen.add(entry["id"])
            entries.append(entry)
    _cache[target] = (stamp, entries)
    return [dict(entry) for entry in entries]


def save(entries, where=None):
    target = where or path()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=os.path.dirname(target), prefix=".voices-", suffix=".json")
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        json.dump({"voices": entries}, out, ensure_ascii=False, indent=2)
        out.write("\n")
    os.replace(temp, target)


def gender_of(persona):
    return GENDERS[personas.valid(persona) or personas.DIABLO]


def of_gender(entries, gender):
    return [entry for entry in entries if entry["gender"] == gender]


def default_id(persona, get=settings.get):
    """The persona's default Fish voice, her plain setting."""
    return personas.fish_voice(_Get(get), persona)


class _Get:
    def __init__(self, get):
        self.get = get


def find(entries, persona, wanted, rng=random):
    """The entry in the persona's gender that wanted names: an id, a name, or a mood. A mood shared by
    several voices picks one of them at random. None when nothing in her gender fits."""
    wanted = str(wanted or "").strip().lower()
    if not wanted:
        return None
    own = of_gender(entries, gender_of(persona))
    for entry in own:
        if entry["id"] == wanted:
            return entry
    for entry in own:
        if entry["name"].lower() == wanted:
            return entry
    moody = [entry for entry in own if wanted in entry["moods"]]
    if moody:
        return rng.choice(moody)
    named = [entry for entry in own if wanted in entry["name"].lower()]
    return named[0] if named else None


def entry_for(entries, voice_id):
    for entry in entries:
        if entry["id"] == voice_id:
            return entry
    return None


def multiplier(persona, get=settings.get):
    """How much faster than normal the persona speaks now: her Fish pace over its calibrated default,
    what set_speech_rate moves."""
    persona = personas.valid(persona) or personas.DIABLO
    base = personas.fish_base(_Get(get), persona)
    try:
        return float(personas.fish_speed(_Get(get), persona)) / base
    except (TypeError, ValueError):
        return 1.0


def spec(persona, voice_id, get=settings.get, entries=None):
    """{persona, id, name, speed} for the desk: the voice and its pace, the catalogue's calibrated pace
    times the persona's multiplier, or her own Fish pace for a voice the catalogue has no pace for."""
    persona = personas.valid(persona) or personas.DIABLO
    entries = load() if entries is None else entries
    entry = entry_for(entries, voice_id)
    own = personas.fish_speed(_Get(get), persona)
    if entry is not None and entry.get("speed"):
        speed = entry["speed"] * multiplier(persona, get)
    else:
        try:
            speed = float(own)
        except (TypeError, ValueError):
            speed = float(personas.FISH_SPEED_DEFAULTS[persona])
    speed = max(fishaudio.SPEEDS[0], min(fishaudio.SPEEDS[1], speed))
    return {"persona": persona, "id": voice_id, "name": entry["name"] if entry else "", "speed": f"{speed:.2f}"}


def pick(persona, entry, now=None, mood="", turn=None):
    """The persona's next spoken reply goes out in this voice. turn, the message a spoken turn answers,
    binds the pick to that turn's reply, so a turn running beside it never takes it; a pick from a
    typed turn is for whichever spoken reply comes next."""
    persona = personas.valid(persona) or personas.DIABLO
    settings.set_setting(PICK_KEYS[persona], json.dumps({"id": entry["id"], "at": now or time.time(),
                                                         "mood": str(mood or ""), "turn": turn}))


def pending(persona, get=settings.get, now=None, turn=None):
    """The voice id picked for the persona's next spoken reply, or None when none is waiting or it
    belongs to another turn."""
    persona = personas.valid(persona) or personas.DIABLO
    try:
        found = json.loads(get(PICK_KEYS[persona]) or "{}")
    except ValueError:
        return None
    if not isinstance(found, dict) or not FISH_ID.match(str(found.get("id") or "")):
        return None
    if (now or time.time()) - float(found.get("at") or 0) > PICK_TTL_S:
        return None
    if found.get("turn") is not None and turn is not None and found["turn"] != turn:
        return None
    return found["id"]


def clear(persona):
    persona = personas.valid(persona) or personas.DIABLO
    settings.set_setting(PICK_KEYS[persona], "")


def speaking(persona, get=settings.get, now=None, entries=None, turn=None):
    """The spec the persona's reply speaks in now: a waiting pick, marked once, else her default."""
    picked = pending(persona, get, now, turn)
    found = spec(persona, picked or default_id(persona, get), get, entries)
    if picked:
        found["once"] = True
    return found


def take(persona, get=settings.get, now=None, turn=None):
    """speaking() for a spoken reply that is done: a waiting pick it may take is used up."""
    found = speaking(persona, get, now, turn=turn)
    if found.get("once"):
        clear(persona)
    return found


def vibes_on(get=settings.get):
    return str(get("voice.vibes") or "on").strip().lower() not in ("off", "0", "false", "no")


def vibes_chance(get=settings.get):
    try:
        return max(0.0, min(1.0, float(get("voice.vibes_chance") or VIBES_CHANCE)))
    except (TypeError, ValueError):
        return VIBES_CHANCE


def vibes_line(persona, get=settings.get, rng=random, entries=None):
    """The note a spoken turn carries now and then while voice.vibes is on: an invitation to say this
    reply in a mood voice that fits it. Empty on most turns, and when her gender has one voice or none."""
    if not vibes_on(get) or rng.random() >= vibes_chance(get):
        return ""
    own = of_gender(load() if entries is None else entries, gender_of(persona))
    if len(own) < 2:
        return ""
    moods = sorted({mood for entry in own for mood in entry["moods"]})
    return ("[voice vibes: if a mood fits this reply, say it in that voice with choose_voice first; moods: "
            + ", ".join(moods) + "]")


def listing(persona, get=settings.get, entries=None):
    entries = load() if entries is None else entries
    own = of_gender(entries, gender_of(persona))
    default = default_id(persona, get)
    waiting = pending(persona, get)
    if not own:
        return f"no {gender_of(persona)} voices in the catalogue yet; add one with catalogue_voice"
    lines = []
    for entry in own:
        marks = [mark for mark, on in (("default", entry["id"] == default), ("next reply", entry["id"] == waiting)) if on]
        lines.append(f"- {entry['name']} ({entry['id']}): {', '.join(entry['moods']) or 'no moods'}"
                     + (f"; {entry['language']}" if entry.get("language") else "")
                     + (f" [{', '.join(marks)}]" if marks else ""))
    return f"{gender_of(persona).capitalize()} voices:\n" + "\n".join(lines)


def keep(persona, entry, get=settings.get):
    """Makes the entry the persona's default: her plain voice setting, and her pace moved so she
    speaks the new voice as much faster than normal as she spoke the old one."""
    persona = personas.valid(persona) or personas.DIABLO
    times = multiplier(persona, get)
    settings.set_setting(personas.FISH_KEYS[persona], entry["id"])
    if entry.get("speed"):
        settings.set_setting(personas.FISH_BASE_KEYS[persona], f"{entry['speed']:.2f}")
        settings.set_setting(personas.FISH_SPEED_KEYS[persona],
                             f"{max(fishaudio.SPEEDS[0], min(fishaudio.SPEEDS[1], entry['speed'] * times)):.2f}")


def choose(arguments, persona, get=settings.get, entries=None, rng=random, turn=None):
    """choose_voice: with mood or voice, the persona's next spoken reply goes out in that voice; keep
    also makes it her default. With neither, the catalogue of her gender."""
    persona = personas.valid(persona) or personas.DIABLO
    entries = load() if entries is None else entries
    wanted = str(arguments.get("voice") or arguments.get("mood") or "").strip()
    if not wanted:
        return listing(persona, get, entries)
    if wanted.lower() in ("default", "usual", "normal"):
        clear(persona)
        return "back to the usual voice from the next spoken reply"
    entry = find(entries, persona, wanted, rng)
    if entry is None:
        return f"no {gender_of(persona)} voice fits {wanted!r}. " + listing(persona, get, entries)
    if arguments.get("keep"):
        keep(persona, entry, get)
        clear(persona)
        return f"{entry['name']} is now the default voice, from the next spoken reply on"
    pick(persona, entry, mood=str(arguments.get("mood") or ""), turn=turn)
    return f"the next spoken reply goes out in {entry['name']} ({', '.join(entry['moods'])})"


def pace_wpm(words):
    """Words a minute of one fetched passage, from the first word's start to the last word's end."""
    timed = [(start, end) for _, start, end in words or []]
    if len(timed) < 5:
        return None
    span = timed[-1][1] - timed[0][0]
    if span <= 0:
        return None
    return len(PASSAGE.split()) / span * 60


def calibrate(voice_id, api_key, say=None, reference=REFERENCE):
    """The pace that brings this voice to about 200 words a minute: it and the reference voice, whose
    calibrated pace is known, read the same passage at 1.0, and the reference's pace is scaled by how
    much faster this one reads. Measuring both the same way cancels the method's own bias. None when
    either reading fails."""
    say = say or (lambda voice: fishaudio.say(PASSAGE, api_key, voice, "en", 1.0)[1])
    try:
        mine = pace_wpm(say(voice_id))
        ref = pace_wpm(say(reference[0]))
    except (fishaudio.Error, OSError, ValueError) as error:
        raise ValueError(f"could not measure the pace: {error}") from error
    if not mine or not ref:
        return None
    return _speed(reference[1] * ref / mine)


def add(arguments, persona, get=settings.get, info=None, measure=None, where=None):
    """catalogue_voice: adds or updates a voice by its Fish id. The gender defaults to the one Fish
    tags it with, else the speaking persona's; the name and languages to Fish's own; the pace is
    measured. remove true takes it out."""
    voice_id = str(arguments.get("fish_id") or arguments.get("id") or "").strip().lower()
    voice_id = voice_id.rstrip("/").rsplit("/", 1)[-1]
    if not FISH_ID.match(voice_id):
        return "a Fish voice id is 32 hex characters, the end of the voice's page on fish.audio"
    entries = load(where)
    if arguments.get("remove"):
        kept = [entry for entry in entries if entry["id"] != voice_id]
        if len(kept) == len(entries):
            return "that voice is not in the catalogue"
        save(kept, where)
        return "removed from the catalogue"
    key = fishaudio.key(get, keyring=False)
    found = {}
    if info is not None or key:
        try:
            found = (info or (lambda vid: fishaudio.model_info(key, vid)))(voice_id) or {}
        except Exception:
            found = {}
    tags = _words(found.get("tags"))
    old = entry_for(entries, voice_id) or {}
    gender = str(arguments.get("gender") or "").strip().lower() or old.get("gender") or \
        next((tag for tag in ("female", "male") if tag in tags), "") or gender_of(persona)
    if gender in ("diablo", "him", "he"):
        gender = "male"
    if gender in ("milim", "her", "she"):
        gender = "female"
    moods = _words(arguments.get("moods")) or old.get("moods") or [tag for tag in tags if tag in MOODS]
    entry = clean({
        "id": voice_id,
        "name": str(arguments.get("name") or "").strip() or old.get("name") or str(found.get("title") or "").strip(),
        "gender": gender,
        "moods": moods,
        "language": str(arguments.get("language") or "").strip() or old.get("language")
        or ", ".join(found.get("languages") or []),
        "speed": old.get("speed"),
        "note": old.get("note"),
    })
    if entry is None:
        return "gender is male (Diablo's voices) or female (Milim's)"
    if not entry.get("speed") and (measure is not None or key):
        try:
            speed = (measure or (lambda vid: calibrate(vid, key)))(voice_id)
        except Exception:
            speed = None
        if speed:
            entry["speed"] = speed
    entries = [entry if item["id"] == voice_id else item for item in entries]
    if not old:
        entries.append(entry)
    save(entries, where)
    pace = f", pace {entry['speed']}" if entry.get("speed") else ""
    return (f"{'updated' if old else 'added'} {entry['name']} as a {gender} voice, moods: "
            f"{', '.join(entry['moods']) or 'none'}{pace}")


TOOLS = owner.fill_all([
    {
        "name": "choose_voice",
        "description": "Pick the voice your next spoken reply goes out in, from the catalogue of Fish voices: male ones are Diablo's, female ones Milim's, and you only pick from your own. Name a mood (sexiest, calm, dramatic, playful, formal and the others listed) or a voice's name or id; \"default\" goes back to the usual voice. On a spoken turn call it before you write the reply, and that reply is said in the voice; on a typed turn it is for his next spoken reply within 15 minutes. The reply after goes back to your default. keep true makes it your default from then on, only when {owner} asks for that. With no mood or voice it lists your voices and their moods.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "mood": {"type": "string", "description": "a mood tag, such as sexiest, calm, dramatic, playful or formal"},
                "voice": {"type": "string", "description": "a voice's name or Fish id from the catalogue, or default"},
                "keep": {"type": "boolean", "description": "make it the default voice from now on"},
            },
        },
    },
    {
        "name": "catalogue_voice",
        "description": "Add a Fish Audio voice to the voice catalogue by its id, the 32 hex characters at the end of its fish.audio page (a whole link works too), when {owner} hands you one, or change its gender and moods. gender is male for Diablo's voices and female for Milim's; it defaults to what Fish tags the voice with. moods are short tags like sexiest, calm, dramatic, playful, formal. Its name and languages come from Fish and its pace is measured to 200 words a minute. remove true takes a voice out.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "fish_id": {"type": "string"},
                "gender": {"type": "string", "enum": ["male", "female"]},
                "moods": {"type": "array", "items": {"type": "string"}},
                "name": {"type": "string"},
                "language": {"type": "string", "description": "language notes, such as \"ja, reads English with an accent\""},
                "remove": {"type": "boolean"},
            },
            "required": ["fish_id"],
        },
    },
])


def choose_tool(arguments, ctx):
    return choose(arguments, ctx.persona, turn=ctx.message if ctx.spoken else None)


def add_tool(arguments, ctx):
    return add(arguments, ctx.persona)
