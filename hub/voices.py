"""Which voice says a line, in what order, for the desk (voice/tts.py) and the hub (hub/tts.py).

The setting tts.order lists the voices to try, first to last: fish, cartesia, openai, kokoro,
piper. A cloud voice only takes part when it is set up: Fish once a key is found
(hub/fishaudio.py), Cartesia or OpenAI when tts_provider names it. So with no Fish key the
order is what it always was. A voice out of credits is skipped by the caller for a while, and a
voice that fails hands the line to the next one.
"""

from types import SimpleNamespace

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


def paced(get, speed, persona=None):
    """The settings to write when he is asked to speak at `speed`, a multiplier where 1.0 is his
    normal pace. speech_rate takes it as it is, for Cartesia, OpenAI, Kokoro and Piper. While Fish is
    in the order, the speaking persona's Fish pace becomes her calibrated pace times it, so 1.0 is
    always the calibrated 200 words a minute. Both are written, so a fallback voice follows too."""
    speed = max(0.5, min(2.0, float(speed)))
    out = {"speech_rate": f"{speed:.2f}"}
    if "fish" in wanted(get):
        persona = personas.valid(persona) or personas.DIABLO
        base = personas.fish_base(SimpleNamespace(get=get), persona)
        out[personas.FISH_SPEED_KEYS[persona]] = f"{max(0.5, min(2.0, base * speed)):.2f}"
    return out


def pace(get, persona=None):
    """How fast the persona speaks now, as the multiplier set_speech_rate takes: her Fish pace over
    its calibrated default while Fish is in the order, else speech_rate."""
    if "fish" in wanted(get):
        persona = personas.valid(persona) or personas.DIABLO
        base = personas.fish_base(SimpleNamespace(get=get), persona)
        return round(fishaudio.speed({"fish.speed": personas.fish_speed(SimpleNamespace(get=get), persona)}.get) / base, 2)
    try:
        return float(get("speech_rate") or 1.0)
    except (TypeError, ValueError):
        return 1.0


def voice_id(get, name):
    """The voice id a cloud voice speaks in, from settings already narrowed to one persona
    (personas.voiced)."""
    if name == "fish":
        return str(get("fish.voice_id") or "").strip()
    if name in ("cartesia", "openai"):
        return str(get("tts_voice_id") or "").strip()
    return ""
