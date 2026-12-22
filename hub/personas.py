"""Who speaks: Diablo or Milim. Two names, two voices and two brains.

Diablo takes code, T3, the fleet and serious work; Milim takes the everyday: reminders,
meals, the lights, small talk and errands at home. This module is the one place that knows
them: their names as Whisper spells them, the settings key that holds each one's voice, how
a turn is routed to one of them, and which of the two a stored message or fact belongs to.
The hub, the ears (voice/) and every client read the voice from here, so a voice is set once,
in the hub's settings, and heard the same on the desk speakers, the phone, the web app and
Telegram.

Each persona has a brain of her own (2026-12-09): her own claude session, her own charter,
her own rolling history and summary, and her own facts beside a shared layer both read.

    history     a message belongs to the persona in its meta, else Diablo. A reply stores
                who gave it and the line it answers carries the same name, so a persona's
                window is only her own turns; the other one's newest turns come as short
                pointer lines (hub/rolling.py), never as turns of her own.
    facts       a fact tagged persona/<name> is that persona's own; every other fact is the
                shared layer about the owner that both read. A save is shared unless it says
                shared false, so a forgotten flag never hides a fact about him from the other
                one. save_tags() and merged_tags() keep that rule in one place.

It imports nothing from the hub, so the ears can use it without pulling in the database.
"""

import re
import threading
import time

DIABLO, MILIM = "diablo", "milim"
PERSONAS = (DIABLO, MILIM)
NAMES = {DIABLO: "Diablo", MILIM: "Milim"}

# The settings key that holds each voice. Diablo keeps the key every client already reads.
VOICE_KEYS = {DIABLO: "tts_voice_id", MILIM: "milim.voice_id"}
FISH_MODEL = "s3-pro"
FISH_KEYS = {DIABLO: "fish.voice_id", MILIM: "milim.fish_voice_id"}
FISH_DEFAULTS = {DIABLO: "678035d6b95945398596c1137bbde937", MILIM: "91f2fedea8bc4465a6c668b2776be809"}
# Each Fish voice has its own pace (prosody.speed), calibrated so a spoken reply runs at about
# 200 words a minute (docs/voice.md). The two voices read at different natural speeds.
FISH_SPEED_KEYS = {DIABLO: "fish.speed", MILIM: "milim.fish_speed"}
FISH_SPEED_DEFAULTS = {DIABLO: "1.22", MILIM: "1.15"}
# The calibrated pace of the voice each persona speaks in by default, once a kept catalogue voice
# replaced the built in one (hub/parts/voices/voicebook.py): her Fish pace over it is how much faster than normal
# she speaks.
FISH_BASE_KEYS = {DIABLO: "fish.base_speed", MILIM: "milim.fish_base_speed"}

KOKORO_KEYS = {DIABLO: "kokoro.voice", MILIM: "milim.kokoro_voice"}
KOKORO_DEFAULTS = {DIABLO: "bm_george", MILIM: "af_heart"}
KOKORO_JA_KEYS = {DIABLO: "kokoro.ja_voice", MILIM: "milim.kokoro_ja_voice"}
KOKORO_JA_DEFAULTS = {DIABLO: "jm_kumo", MILIM: "jf_alpha"}

# How Whisper writes each name. The owner's accent gives Milim as Melim, Mellim, Milym
# and the like; the second vowel is never an e, so the Danish "mellem" stays a word.
SAID = {
    DIABLO: re.compile(r"\b(?:dia+blo'?s?|diabolo|dia blo|diavolo)\b", re.I),
    MILIM: re.compile(r"\b(?:m(?:i|ee|e|y)l{1,2}(?:i|y|ee)m{1,2}'?s?|m[ie] lim)\b", re.I),
}
ANY_NAME = re.compile("|".join(f"(?:{p.pattern})" for p in SAID.values()), re.I)
CALLS = r"(?:(?:hey|hi|hello|ok|okay|hej|yo|oi)\W+)?"

# Everyday requests go to Milim. Danish forms ride along, since he speaks both.
EVERYDAY = re.compile(
    r"\b(?:remind(?:er|ers)?|påmind\w*|husk(?:e)? mig|timer|alarm|wake me|"
    r"meals?|dinner|lunch|breakfast|supper|snack|eat|eaten|eating|hungry|food|takeaway|takeout|uber eats|recipe|cook\w*|bake|groceries|grocery|"
    r"shopping list|fridge|kitchen|aftensmad|frokost|morgenmad|sulten|indkøb\w*|opskrift|"
    r"lights?|lamps?|bright(?:er|ness)?|dim(?:mer)?|lys(?:et)?|lamper?n?e?|"
    r"weather|rain|umbrella|vejr(?:et)?|"
    r"laundry|dishes|tidy|clean(?:ing)?|vacuum|errand\w*|parcel|package|"
    r"good (?:morning|night|evening)|godmorgen|godnat|how are you|how's it going|"
    r"tired|bored|sleepy|træt|keder mig)\b",
    re.I,
)
# Serious work stays with Diablo, even when an everyday word rides along.
SERIOUS = re.compile(
    r"\b(?:code|coding|repo|repos|repository|pull request|pr|prs|branch|commit|merge|deploy\w*|build|"
    r"bug|crash\w*|test|tests|t3|thread|threads|project|projects|fleet|server|servers|ssh|machines?|"
    r"computers?|running|pi|hub|cpu|gpu|disk|install|upgrade|refactor|api|script|"
    r"python|rust|kotlin|github|issue|issues|ci|docker|database|logs|mail|email|invoice|school|"
    r"assignment|research|analy[sz]e)\b",
    re.I,
)

# How long a reply's persona counts as the one speaking, for a voice asked for without one.
CURRENT_S = 600
WAKE_RE = re.compile(r"^(?:(?:hey|hi|ok|okay)\s+)?(?:diablo|dia)\b[\s,.!:]*")
WORD_RE = re.compile(r"[a-z0-9æøå']+")
# A line with nothing to route it by ("and tomorrow?") stays with whoever answered this recently.
FOLLOW_S = 180

_lock = threading.Lock()
_last = {"persona": DIABLO, "at": 0.0}


def valid(persona):
    """The persona named, or None when it is not one of them."""
    persona = str(persona or "").strip().lower()
    return persona if persona in PERSONAS else None


def name(persona):
    return NAMES.get(valid(persona) or DIABLO)


def said(text):
    """Every persona whose name is somewhere in the words, in the order they come."""
    found = []
    for match in ANY_NAME.finditer(str(text or "")):
        for persona, pattern in SAID.items():
            if pattern.fullmatch(match.group(0)) and persona not in found:
                found.append(persona)
    return found


def named(text):
    """The persona whose name opens the words ("Milim, lights off", "hey Diablo"), or None."""
    text = str(text or "").lstrip(" \t\n\"'([{")
    for persona, pattern in SAID.items():
        if re.match(CALLS + r"(?:" + pattern.pattern + r")", text, re.I):
            return persona
    return None


def strip_name(text):
    """The words without a name that opens them: "Milim, lights off" is "lights off"."""
    text = str(text or "")
    for pattern in SAID.values():
        found = re.match(r"\s*" + CALLS + r"(?:" + pattern.pattern + r")[\s,.!:;?]*", text, re.I)
        if found:
            return text[found.end():]
    return text


def words(text):
    """The words of a line, low, without a "hey Diablo" or a name that opens it."""
    low = WAKE_RE.sub("", " ".join(str(text or "").replace("’", "'").lower().split()), count=1)
    return WORD_RE.findall(strip_name(low).lower())


def kind(text):
    """Which persona the kind of request belongs to: Diablo for serious work, Milim for the
    everyday, None when the words say neither."""
    text = str(text or "")
    if SERIOUS.search(text):
        return DIABLO
    if EVERYDAY.search(text):
        return MILIM
    return None


def route(text, addressed=None, now=None, spoken=False):
    """Who answers a turn.

    A spoken turn (spoken: the desk ears, or the phone after its wake word) with a wake word goes to
    the persona whose name woke it, whatever the subject: "Diablo, when would I wake up if I cooked
    now" is Diablo's. Only a name that opens the words beats it, so "Milim, ..." after a Diablo wake
    is still hers. A spoken follow-up with no wake word stays with whoever answered in the last
    FOLLOW_S, so "and if I cook later?" never jumps to the other one mid conversation; past that it
    goes by kind.

    A typed turn goes by a name that opens the words, then Milim when a client addressed her, then
    the kind of request, so an everyday line typed in an app goes to Milim, then the one addressed,
    then whoever answered in the last FOLLOW_S, then Diablo."""
    addressed = valid(addressed)
    if spoken:
        return named(text) or addressed or following(FOLLOW_S, now) or kind(text) or DIABLO
    return named(text) or (MILIM if addressed == MILIM else None) or kind(text) or addressed or recent(FOLLOW_S, now)


def picked(text, agent):
    """Who a line goes to when the app's agent picker stands on one of them: a name that opens the
    words, for that line alone, else the one picked. None when he left it on automatic."""
    agent = valid(agent)
    return (named(text) or agent) if agent else None


def voice(settings, persona):
    """The voice id of a persona from a settings mapping (anything with get). Milim falls back to
    Diablo's voice while hers is unset, so a missing setting never leaves a reply silent."""
    persona = valid(persona) or DIABLO
    own = str(settings.get(VOICE_KEYS[persona]) or "").strip()
    return own or str(settings.get(VOICE_KEYS[DIABLO]) or "").strip()


def kokoro_voice(settings, persona, japanese=False):
    """The persona's local Kokoro voice (or her Japanese one), from the settings or the default."""
    persona = valid(persona) or DIABLO
    keys, defaults = (KOKORO_JA_KEYS, KOKORO_JA_DEFAULTS) if japanese else (KOKORO_KEYS, KOKORO_DEFAULTS)
    return str(settings.get(keys[persona]) or "").strip() or defaults[persona]


def fish_voice(settings, persona):
    """The persona's Fish Audio voice. Milim falls back to Diablo's while hers is unset."""
    persona = valid(persona) or DIABLO
    own = str(settings.get(FISH_KEYS[persona]) or "").strip()
    if own:
        return own
    if persona == MILIM and not str(settings.get(FISH_KEYS[DIABLO]) or "").strip():
        return FISH_DEFAULTS[MILIM]
    return str(settings.get(FISH_KEYS[DIABLO]) or "").strip() or FISH_DEFAULTS[DIABLO]


def fish_speed(settings, persona):
    """The persona's Fish pace as the setting holds it, a string; her own default while unset."""
    persona = valid(persona) or DIABLO
    return str(settings.get(FISH_SPEED_KEYS[persona]) or "").strip() or FISH_SPEED_DEFAULTS[persona]


def fish_base(settings, persona):
    """The calibrated pace of the persona's default voice, a float: 1.0 of set_speech_rate."""
    persona = valid(persona) or DIABLO
    try:
        return float(str(settings.get(FISH_BASE_KEYS[persona]) or "").strip() or FISH_SPEED_DEFAULTS[persona])
    except (TypeError, ValueError):
        return float(FISH_SPEED_DEFAULTS[persona])


def voiced(settings, persona):
    """A copy of the settings with tts_voice_id, fish.voice_id and fish.speed set to this
    persona's, for code that reads them directly (the phrase bank, lip sync)."""
    out = dict(settings)
    out[VOICE_KEYS[DIABLO]] = voice(settings, persona)
    out[FISH_KEYS[DIABLO]] = fish_voice(settings, persona)
    out[FISH_SPEED_KEYS[DIABLO]] = fish_speed(settings, persona)
    return out


def spoke(persona, at=None):
    """Notes who answered last, so a voice asked for without a persona uses theirs."""
    persona = valid(persona) or DIABLO
    with _lock:
        _last.update(persona=persona, at=time.time() if at is None else at)
    return persona


def following(within, now=None):
    """Whoever answered in the last `within` seconds, or None when nobody did."""
    now = time.time() if now is None else now
    with _lock:
        return _last["persona"] if _last["at"] and now - _last["at"] <= within else None


def recent(within, now=None):
    """Whoever answered in the last `within` seconds, else Diablo."""
    now = time.time() if now is None else now
    with _lock:
        return _last["persona"] if now - _last["at"] <= within else DIABLO


def current(now=None):
    """Whoever answered in the last CURRENT_S, else Diablo: the voice for speech asked for
    without a persona, like the phone reading out the reply it just got."""
    return recent(CURRENT_S, now)


def of(persona):
    """The persona named, Diablo when it is missing or unknown: how a stored row is read."""
    return valid(persona) or DIABLO


def other(persona):
    return DIABLO if of(persona) == MILIM else MILIM


def brain_key(conv, persona):
    """The name of a persona's brain in a conversation: the conversation itself for Diablo, so his
    stored session and settings keys stay as they were, and conv.milim for her."""
    return str(conv) if of(persona) == DIABLO else f"{conv}.{of(persona)}"


def of_message(message):
    """Whose a stored message is: the persona in its meta, else Diablo."""
    meta = (message or {}).get("meta") if isinstance(message, dict) else None
    return of((meta or {}).get("persona") if isinstance(meta, dict) else None)


OWN_PREFIX = "persona/"


def own_tag(persona):
    return OWN_PREFIX + of(persona)


def owner(tags):
    """The persona a fact belongs to, or None for a shared fact."""
    for tag in tags or ():
        if str(tag).startswith(OWN_PREFIX):
            return valid(str(tag)[len(OWN_PREFIX):])
    return None


def sees(tags, persona):
    """Whether a persona reads this fact: every shared one, and her own."""
    found = owner(tags)
    return found is None or found == of(persona)


def save_tags(tags, persona, shared=None):
    """The tags a fact a persona saves is stored with: shared, the way every fact about the owner is,
    unless she says shared false, and then in her own store."""
    tags = [str(t) for t in tags or () if str(t).strip() and not str(t).startswith(OWN_PREFIX)]
    return tags + [own_tag(persona)] if shared is False else tags


def merged_tags(old, new):
    """The tags of a fact saved again: every tag of both, and shared when either side was shared or
    the two belong to different personas, so a save never hides a fact from someone who read it."""
    tags = list(dict.fromkeys(list(old or []) + list(new or [])))
    if owner(old) is not None and owner(old) == owner(new):
        return tags
    return [t for t in tags if not str(t).startswith(OWN_PREFIX)]
