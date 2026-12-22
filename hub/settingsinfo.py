"""What every setting of the hub is: its type, default, allowed values, whether it is a key, and its part.

The ones worth a place on a settings page are ROWS, each with a label and a group. A client draws them as they come
and saves one with PUT /v1/settings-info/{key}, which checks the value first. Every other setting is described from
its default. GET /v1/settings-info, docs/api.md.
"""

import re

from . import brainlist, components, events, sandbox, session, settings, sttbackends, voices
from .part import CHOICE, NUMBER, SWITCH, TEXT, TIMES, Row

ON = ("1", "on", "true", "yes")
OFF = ("0", "off", "false", "no")
GROUPS = (("auto", "Auto"), ("voice", "Voice"), ("speaks", "On his own"), ("himself", "Himself"))
TIME = r"([01]?\d|2[0-3]):[0-5]\d"
TIMES_RE = re.compile(rf"^{TIME}-{TIME}$")
# Which part (hub/part.py) a setting belongs to, by its key or the start of it. A setting not here is the core's.
PARTS = {start: part.id for part in components.COMPONENTS for start in part.keys}
PARTS.update((row.key, part.id) for part in components.COMPONENTS for row in part.page)
ROWS = (
    Row("route.max_tier", "auto", "Hardest work Auto can pick", CHOICE, tuple(
        (tier, brainlist.BY_ID[f"tier.{tier}"].label) for tier in ("voice", "standard", "chat", "deep"))),
    Row("tts.order", "voice", "Text to speech", CHOICE, (
        ("fish,cartesia,openai,kokoro,piper", "Fish Audio"), ("cartesia,fish,openai,kokoro,piper", "Cartesia"),
        ("openai,fish,cartesia,kokoro,piper", "OpenAI"), ("kokoro,piper,fish,cartesia,openai", "On your computer"))),
    Row("transcription.backends", "voice", "Speech to text", CHOICE, (
        ("local,cloud", "On your computer"), ("cloud,local", "Groq"), ("eleven,local,cloud", "ElevenLabs"))),
    Row("learn.facts", "himself", "Remembers facts from conversations"),
    Row("learn.skills", "himself", "Learns new skills"),
    Row("restart.allowed", "himself", "Can restart himself"),
    *(row for part in components.COMPONENTS for row in part.page),
)
BY_KEY = {row.key: row for row in ROWS}
CHOICES = {
    "brain.backend": settings.BRAIN_BACKENDS,
    "brain.claude.effort": brainlist.CLAUDE_LEVELS,
    "brain.api.effort": brainlist.LEVELS,
    "brain.tools": session.WAYS,
    "brain.sandbox": sandbox.WAYS,
}


def _stt():
    return {key: value for key, value in settings.get_all().items() if key.startswith("transcription") and key != "transcription.backends"}


def _usable(key, value):
    """Whether what a choice puts first is set up, so a page can leave out a voice with no key."""
    row = BY_KEY.get(key)
    if row is not None and row.usable:
        return bool(components.BY_ID[part_of(key)].load(row.usable)(value))
    first = value.partition(",")[0]
    if key == "tts.order":
        return voices.configured(first, settings.get) and (first not in ("cartesia", "openai") or bool(settings.get("tts_api_key")))
    if key == "transcription.backends":
        return first in [each["name"] for each in sttbackends.configured({"transcription.backends": value, **_stt()})]
    return True


def part_of(key):
    """The id of the part a setting belongs to, empty for the core."""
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
