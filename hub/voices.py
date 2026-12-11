"""Which voice says a line, in what order, for the desk (voice/tts.py) and the hub (hub/tts.py).

The setting tts.order lists the voices to try, first to last: fish, cartesia, openai, kokoro,
piper. A cloud voice only takes part when it is set up: Fish once a key is found
(hub/fishaudio.py), Cartesia or OpenAI when tts_provider names it. So with no Fish key the
order is what it always was. A voice out of credits is skipped by the caller for a while, and a
voice that fails hands the line to the next one.
"""

from . import fishaudio, personas

DEFAULT_ORDER = ("fish", "cartesia", "openai", "kokoro", "piper")
CLOUD = ("fish", "cartesia", "openai")
LOCAL = ("kokoro", "piper")
KNOWN = CLOUD + LOCAL


def wanted(get):
    """tts.order as a list of known names, each once; the default order when it is empty."""
    raw = str(get("tts.order") or "").replace(" ", ",").lower()
    names = [name for name in (part.strip() for part in raw.split(",")) if name in KNOWN]
    seen = []
    for name in names or DEFAULT_ORDER:
        if name not in seen:
            seen.append(name)
    return seen


def configured(name, get, keyring=True):
    provider = str(get("tts_provider") or "none").strip().lower()
    if name == "fish":
        return bool(fishaudio.key(get, keyring))
    if name in ("cartesia", "openai"):
        return provider == name
    return name in LOCAL


def order(get, local=True, keyring=True):
    """The voices to try for a line, set up ones only. local False leaves Kokoro and Piper out,
    for the hub, which has neither."""
    return [name for name in wanted(get)
            if (local or name not in LOCAL) and configured(name, get, keyring)]


def cloud(get, keyring=True):
    """The first set up cloud voice in the order, or None: the voice the phrase bank and the lip
    sync tuner are made in."""
    found = order(get, local=False, keyring=keyring)
    return found[0] if found else None


def rate_key(get, keyring=True, persona=None):
    """The setting that sets how fast the persona speaks now: her Fish pace (fish.speed,
    milim.fish_speed) while Fish is the voice in front, speech_rate for the others. Fish reads
    faster than Cartesia at the same multiplier, so the two keep their own pace."""
    if cloud(get, keyring) != "fish":
        return "speech_rate"
    return personas.FISH_SPEED_KEYS[personas.valid(persona) or personas.DIABLO]


def voice_id(get, name):
    """The voice id a cloud voice speaks in, from settings already narrowed to one persona
    (personas.voiced)."""
    if name == "fish":
        return str(get("fish.voice_id") or "").strip()
    if name in ("cartesia", "openai"):
        return str(get("tts_voice_id") or "").strip()
    return ""
