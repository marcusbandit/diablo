"""The languages the owner can practise, one profile each, and which one he practises now.

The owner asked on 2026-12-17 that practice work for any language, with Japanese first (#818). What is
particular to a language lives in its profile: its script, the code speech recognition knows it by, how
it is cut into words and read, how it is written in Latin letters, its levels with a sample reply at each, its grammar points
and the standard its pitch accent is drawn after (pitch_standard, None for a language without one). A
second language is one more file beside ja.py and one line in PROFILES. Code that only makes sense for
one language asks the profile, never a hard-coded "ja".

The practice part says which language is practised now (hub/parts/practice/language.py), ja when nothing does.
"""

from . import ja
from .profile import Profile as Profile

DEFAULT = "ja"
PROFILES = {profile.code: profile for profile in (ja.PROFILE,)}


def codes():
    return tuple(PROFILES)


def get(code):
    """The profile of a language code, or None."""
    return PROFILES.get(str(code or "").strip().lower())


def active():
    """The profile of the language practised now, or Japanese when no part names one or it cannot be read
    (a voice box without the hub's database)."""
    try:
        from .. import parts
        code = parts.ask("language practised")
    except Exception:
        code = None
    return get(code) or PROFILES[DEFAULT]
