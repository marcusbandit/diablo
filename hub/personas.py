"""Who speaks: Diablo or Milim. One butler session underneath, two names and two voices.

Diablo takes code, T3, the fleet and serious work; Milim takes the everyday: reminders,
meals, the lights, small talk and errands at home. This module is the one place that knows
them: their names as Whisper spells them, the settings key that holds each one's voice, and
how a turn is routed to one of them. The hub, the ears (voice/) and every client read the
voice from here, so a voice is set once, in the hub's settings, and heard the same on the
desk speakers, the phone, the web app and Telegram.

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

# How Whisper writes each name. Marcus's Danish accent gives Milim as Melim, Mellim, Milym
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
    r"meals?|dinner|lunch|breakfast|supper|snack|eat|eaten|eating|hungry|food|recipe|cook\w*|bake|groceries|grocery|"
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


def kind(text):
    """Which persona the kind of request belongs to: Diablo for serious work, Milim for the
    everyday, None when the words say neither."""
    text = str(text or "")
    if SERIOUS.search(text):
        return DIABLO
    if EVERYDAY.search(text):
        return MILIM
    return None


def route(text, addressed=None, now=None):
    """Who answers a turn: a name that opens the words (Diablo's only when the ears did not already
    wake on it, since a wake turn's words often start with the name that woke them), then Milim when she was addressed (her wake
    word, or a client that says so), then the kind of request, so an everyday one goes to Milim even
    when the ears woke on Diablo, the house's own name, then the one addressed, then whoever
    answered in the last FOLLOW_S, then Diablo."""
    addressed = valid(addressed)
    called = named(text)
    if called and not (called == DIABLO and addressed == DIABLO):
        return called
    return (MILIM if addressed == MILIM else None) or kind(text) or addressed or recent(FOLLOW_S, now)


def voice(settings, persona):
    """The voice id of a persona from a settings mapping (anything with get). Milim falls back to
    Diablo's voice while hers is unset, so a missing setting never leaves a reply silent."""
    persona = valid(persona) or DIABLO
    own = str(settings.get(VOICE_KEYS[persona]) or "").strip()
    return own or str(settings.get(VOICE_KEYS[DIABLO]) or "").strip()


def voiced(settings, persona):
    """A copy of the settings with tts_voice_id set to this persona's voice, for code that reads
    tts_voice_id directly (the phrase bank, lip sync)."""
    out = dict(settings)
    out[VOICE_KEYS[DIABLO]] = voice(settings, persona)
    return out


def spoke(persona, at=None):
    """Notes who answered last, so a voice asked for without a persona uses theirs."""
    persona = valid(persona) or DIABLO
    with _lock:
        _last.update(persona=persona, at=time.time() if at is None else at)
    return persona


def recent(within, now=None):
    """Whoever answered in the last `within` seconds, else Diablo."""
    now = time.time() if now is None else now
    with _lock:
        return _last["persona"] if now - _last["at"] <= within else DIABLO


def current(now=None):
    """Whoever answered in the last CURRENT_S, else Diablo: the voice for speech asked for
    without a persona, like the phone reading out the reply it just got."""
    return recent(CURRENT_S, now)


def note(persona):
    """The per-turn line that tells the session Milim speaks this turn; Diablo's turns carry none."""
    return f"[speaking as {name(persona)}]"


def notes(persona):
    """The notes for a turn: Milim's line, or None for Diablo, whose turns stay as they were."""
    return [note(persona)] if valid(persona) == MILIM else None
