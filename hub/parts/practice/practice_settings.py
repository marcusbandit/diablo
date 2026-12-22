"""The practice settings a screen shows and changes in one place: which language, the level of the Japanese in ordinary
replies, how long a session runs, which kinds of question it asks, the coach and the mix (#825).

Each lives in a setting of its own. Those that were there before keep their keys: practice.language, japanese.level,
japanese.coach and japanese.mix. A session's length is practice.length, a number of questions or 0 for a session that
runs until he stops it, and its kinds practice.kinds, the ids of the kinds he wants, comma separated, empty for all of
them. practice.py reads both when a session starts (start()) and honours them for the whole of it.

The level samples come from the language's profile, so a second language shows its own.
"""

from ... import answers, lang, settings
from . import coach, japanese, language

LENGTH = "practice.length"
KINDS = "practice.kinds"
LENGTHS = (5, 10, 15, 20, 0)
# The ids a screen knows a kind of question by, and the kind practice.py asks.
KIND_IDS = {"mean": answers.MEAN, "repeat": answers.SAY_AFTER, "say": answers.SAY, "reply": answers.REPLY}
_ON = ("on", "1", "true", "yes")


def _names(profile):
    """What each kind of question is called on a screen, in the language of the profile where that matters."""
    return {"mean": "What it means", "repeat": "Repeat after me", "say": f"Say it in {profile.name}", "reply": f"Answer in {profile.name}"}


def length(get=settings.get):
    """The number of questions a session asks, 0 when it runs until he stops it."""
    try:
        value = int(str(get(LENGTH) or "0").strip())
    except ValueError:
        return 0
    return value if value in LENGTHS else 0


def kind_ids(get=settings.get):
    """The ids of the kinds of question he wants, every one when none is set."""
    wanted = [part.strip() for part in str(get(KINDS) or "").split(",") if part.strip() in KIND_IDS]
    return list(dict.fromkeys(wanted)) or list(KIND_IDS)


def kinds(get=settings.get):
    """The kinds of question practice.py may ask, or None for all of them."""
    wanted = kind_ids(get)
    return None if len(wanted) == len(KIND_IDS) else [KIND_IDS[one] for one in wanted]


def _on(value):
    return str(value or "").strip().lower() in _ON


def read(get=settings.get):
    """GET /v1/coach/settings."""
    profile = language.active(get)
    return {
        "language": {"value": profile.code, "options": [{"code": one.code, "name": one.name} for one in lang.PROFILES.values()]},
        "level": {"value": japanese.level(get), "max": japanese.MAX, "samples": list(profile.level_samples())},
        "length": {"value": length(get), "options": list(LENGTHS)},
        "kinds": {"value": kind_ids(get), "options": [{"id": key, "name": name} for key, name in _names(profile).items()]},
        "coach": _on(get("japanese.coach") or "off"),
        "mix": japanese.mixing(get),
    }


def check(changes):
    """The changes of a PUT made plain, {key: value}, or ValueError naming the first that cannot be."""
    out = {}
    if changes.get("language") is not None:
        profile = lang.get(changes["language"])
        if profile is None:
            raise ValueError("language")
        out["language"] = profile.code
    if changes.get("level") is not None:
        try:
            level = int(changes["level"])
        except (TypeError, ValueError):
            raise ValueError("level") from None
        if not 0 <= level <= japanese.MAX:
            raise ValueError("level")
        out["level"] = level
    if changes.get("length") is not None:
        try:
            value = int(changes["length"])
        except (TypeError, ValueError):
            raise ValueError("length") from None
        if value not in LENGTHS:
            raise ValueError("length")
        out["length"] = value
    if changes.get("kinds") is not None:
        wanted = changes["kinds"]
        if isinstance(wanted, str) or not isinstance(wanted, (list, tuple)) or not wanted or any(one not in KIND_IDS for one in wanted):
            raise ValueError("kinds")
        out["kinds"] = list(dict.fromkeys(wanted))
    for key in ("coach", "mix"):
        if changes.get(key) is not None:
            if not isinstance(changes[key], bool):
                raise ValueError(key)
            out[key] = changes[key]
    return out


def write(changes, put=settings.set_setting, get=settings.get):
    """Stores what check() let through. Says whether the coach was switched on or off, so the caller starts or ends a session:
    a form that sends the switch as it already stood changes nothing about the session."""
    if "language" in changes:
        put(language.SETTING, changes["language"])
    if "level" in changes:
        japanese.store(changes["level"], put)
    if "length" in changes:
        put(LENGTH, str(changes["length"]))
    if "kinds" in changes:
        put(KINDS, ",".join(changes["kinds"]))
    if "mix" in changes:
        put("japanese.mix", "on" if changes["mix"] else "off")
    if "coach" in changes:
        was = coach.coaching(get)
        put("japanese.coach", "on" if changes["coach"] else "off")
        return changes["coach"] != was
    return False
