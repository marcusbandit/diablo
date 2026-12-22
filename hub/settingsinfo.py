"""What every setting of the hub is: its type, default, allowed values, whether it is a key, and its part.

The ones worth a place on a settings page are ROWS, each with a label and a group. A client draws them as they come
and saves one with PUT /v1/settings-info/{key}, which checks the value first. Every other setting is described from
its default. GET /v1/settings-info, docs/api.md.
"""

import re
from dataclasses import dataclass

from . import brainlist, components, events, settings, stt, voices

SWITCH, CHOICE, NUMBER, TEXT, TIMES = "switch", "choice", "number", "text", "times"
ON = ("1", "on", "true", "yes")
OFF = ("0", "off", "false", "no")
GROUPS = (("auto", "Auto"), ("voice", "Voice"), ("speaks", "On his own"), ("himself", "Himself"))
TIME = r"([01]?\d|2[0-3]):[0-5]\d"
TIMES_RE = re.compile(rf"^{TIME}-{TIME}$")
# Which part (hub/components.py) a setting belongs to, by the start of its key. Empty is the core.
PARTS = {"lock": "desktop", "asks": "desktop", "origin": "desktop", "proactive": "desktop", "mail": "mail", "t3": "t3",
         "japanese": "practice", "practice": "practice", "people": "people", "reminders": "reminders",
         "selftest": "selftest", "usage": "spendwatch", "autoship": "autoship", "food": "food", "meals": "meals",
         "bedtime": "phone", "wake": "phone", "phone": "phone", "health": "health", "workout": "workout", "fish": "voices",
         "fleet": "fleetview", "hue_bridge_ip": "hue", "hue_app_key": "hue", "telegram_bot_token": "telegram",
         "delivery": "telegram"}


@dataclass(frozen=True)
class Row:
    key: str
    group: str
    label: str
    type: str = SWITCH
    # (value, label) pairs of a choice.
    options: tuple = ()
    low: float = None
    high: float = None
    step: float = None
    unit: str = ""
    part: str = None


ROWS = (
    Row("route.max_tier", "auto", "Hardest work Auto can pick", CHOICE, tuple(
        (tier, brainlist.BY_ID[f"tier.{tier}"].label) for tier in ("voice", "standard", "chat", "deep"))),
    Row("tts.order", "voice", "Text to speech", CHOICE, (
        ("fish,cartesia,openai,kokoro,piper", "Fish Audio"), ("cartesia,fish,openai,kokoro,piper", "Cartesia"),
        ("openai,fish,cartesia,kokoro,piper", "OpenAI"), ("kokoro,piper,fish,cartesia,openai", "On your computer"))),
    Row("transcription.backends", "voice", "Speech to text", CHOICE, (
        ("local,cloud", "On your computer"), ("cloud,local", "Groq"), ("eleven,local,cloud", "ElevenLabs"))),
    Row("voice.intro", "voice", "Opening line before a long answer", part="desktop"),
    Row("voice.vibes", "voice", "Voice matches the mood", part="voices"),
    Row("ears.barge", "voice", "Interrupt him by talking", part="desktop"),
    Row("ears.silence_s", "voice", "Pause before he answers", NUMBER, low=0.5, high=10, step=0.5, unit="s", part="desktop"),
    Row("proactive.enabled", "speaks", "Offers help when you look stuck"),
    Row("proactive.daily_cap", "speaks", "Max help offers a day", NUMBER, low=0, high=20, step=1),
    Row("proactive.night", "speaks", "Quiet hours", TIMES),
    Row("asks.desk", "speaks", "Asks unanswered questions aloud"),
    Row("reminders.speak", "speaks", "Reads reminders aloud"),
    Row("mail.announce", "speaks", "Tells you about important mail"),
    Row("mail.announce_spoken", "speaks", "Reads important mail aloud"),
    Row("checkins.meal", "speaks", "Asks about meals", part="desktop"),
    Row("checkins.github", "speaks", "Tells you about GitHub", part="desktop"),
    Row("checkins.t3", "speaks", "Tells you when T3 Code needs you", part="t3"),
    Row("upcoming.enabled", "speaks", "Mentions what is coming up", part="reminders"),
    Row("bedtime.reading", "speaks", "Bedtime reminder"),
    Row("wake.routine", "speaks", "Wakes you up"),
    Row("usage.watch", "speaks", "Warns before a service runs out"),
    Row("learn.facts", "himself", "Remembers facts from conversations"),
    Row("learn.skills", "himself", "Learns new skills"),
    Row("restart.allowed", "himself", "Can restart himself"),
    Row("selftest.enabled", "himself", "Tests himself"),
    Row("selftest.fix", "himself", "Fixes what he finds"),
    Row("autoship.enabled", "himself", "Updates himself"),
)
BY_KEY = {row.key: row for row in ROWS}
CHOICES = {
    "brain.backend": settings.BRAIN_BACKENDS,
    "brain.claude.effort": brainlist.CLAUDE_LEVELS,
    "brain.api.effort": brainlist.LEVELS,
}


def _stt():
    return {key: value for key, value in settings.get_all().items() if key.startswith("transcription") and key != "transcription.backends"}


def _usable(key, value):
    """Whether what a choice puts first is set up, so a page can leave out a voice with no key."""
    first = value.partition(",")[0]
    if key == "tts.order":
        return voices.configured(first, settings.get) and (first not in ("cartesia", "openai") or bool(settings.get("tts_api_key")))
    if key == "transcription.backends":
        return first in [each["name"] for each in stt.configured({"transcription.backends": value, **_stt()})]
    return True


def part_of(key):
    """The id of the part a setting belongs to, empty for the core."""
    row = BY_KEY.get(key)
    if row is not None and row.part is not None:
        return row.part
    if key.startswith("components."):
        return key.partition(".")[2]
    return PARTS.get(key, PARTS.get(key.partition(".")[0], ""))


def _guess(key, default):
    """The type of a setting nobody described, from its default."""
    text = str(default).strip().lower()
    if key in CHOICES:
        return CHOICE
    if text in ("on", "off"):
        return SWITCH
    if TIMES_RE.match(text):
        return TIMES
    try:
        float(text)
    except ValueError:
        return TEXT
    return NUMBER


def _on(value):
    return str(value or "").strip().lower() not in ("", *OFF)


def describe(key, value, secret_set=None):
    """One setting as a client gets it. A key has set in place of value."""
    row = BY_KEY.get(key)
    default = settings.DEFAULTS.get(key, "on" if row is not None and row.type == SWITCH else "")
    kind = row.type if row is not None else _guess(key, default)
    options = [{"value": v, "label": label, "ready": _usable(key, v)} for v, label in row.options] if row is not None else []
    options = options or [{"value": v, "label": v, "ready": True} for v in CHOICES.get(key, ())]
    part = part_of(key)
    out = {"key": key, "label": row.label if row is not None else None, "group": row.group if row is not None else None,
           "type": kind, "default": default, "options": options, "secret": secret_set is not None, "part": part or None,
           "on": not part or part not in components.BY_ID or components.on(part)}
    if row is not None and kind == NUMBER:
        out.update(low=row.low, high=row.high, step=row.step, unit=row.unit)
    if secret_set is not None:
        return {**out, "type": TEXT, "default": "", "set": secret_set}
    if kind == SWITCH:
        return {**out, "default": _on(default), "value": _on(value if value != "" else default)}
    return {**out, "value": value}


def described(everything=False):
    """The rows of the settings page in order, then with everything every other setting the hub knows by name."""
    shown, secrets = settings.readable()
    rows = [describe(row.key, shown.get(row.key, "")) for row in ROWS]
    if everything:
        for key in sorted(settings.DEFAULTS):
            if key not in BY_KEY:
                rows.append(describe(key, shown.get(key, ""), secrets.get(key)))
    return {"groups": [{"id": gid, "label": label} for gid, label in GROUPS], "settings": rows}


def checked(key, value):
    """A value for one of the ROWS as it is stored, or a Problem."""
    row = BY_KEY.get(key)
    if row is None:
        raise brainlist.Problem(404, "no such setting")
    text = str(value).strip()
    if row.type == SWITCH:
        if text.lower() not in ON + OFF:
            raise brainlist.Problem(400, "on or off")
        return "on" if text.lower() in ON else "off"
    if row.type == CHOICE and text not in [v for v, _ in row.options]:
        raise brainlist.Problem(400, "not one of the choices")
    if row.type == TIMES and not TIMES_RE.match(text):
        raise brainlist.Problem(400, "two times, such as 23:00-09:00")
    if row.type == NUMBER:
        try:
            number = float(text)
        except ValueError:
            raise brainlist.Problem(400, "not a number") from None
        if not row.low <= number <= row.high:
            raise brainlist.Problem(400, f"between {row.low:g} and {row.high:g}")
        if row.step == 1 and number != int(number):
            raise brainlist.Problem(400, "a whole number")
    return text


def save(key, value):
    """Stores one of the ROWS and answers it as it is described now."""
    value = checked(key, value)
    before = components.showing()
    settings.set_setting(key, value)
    components.forget()
    if components.showing() != before:
        events.publish({"kind": "sections"})
    return describe(key, settings.get(key))
