"""Which Claude model the hub uses for its own small work, and the one it never uses.

The owner asked on 2026-12-16 that Haiku is used nowhere. A small decision (pick one, yes or no, which of these) is
code plus Jev (hub/jev.py). What has to read or write text runs on Opus, at medium effort. A setting that still
names Haiku is read as Opus here (hub/settings.py), is stored as Opus from then on, and what was stored before is
moved once when the hub starts (moved()). Nothing else about a setting changes.

Claude Code picks Haiku by itself for small work inside a session, such as reading a web page. ENV names Opus for
that too, and hub/claudeauth.py gives it to every claude process the hub starts.
"""

import re

OPUS = "claude-opus-5-6"
EFFORT = "medium"
ROUTED = "anthropic/claude-opus-5.6"
RETIRED = "haiku"
ENV = {"ANTHROPIC_DEFAULT_HAIKU_MODEL": OPUS, "ANTHROPIC_SMALL_FAST_MODEL": OPUS}

_KEY = re.compile(r"(?:^|[._])model(?:$|[._])|^route\.(?:tier\.|spoken)|^japanese\.tutor$|^brain\.scheduled$|^rank\.")
_ROUTED = re.compile(rf"~?anthropic/(?:claude-)?(?:[\d.]+-)*{RETIRED}[\w.:-]*", re.I)
_NAME = re.compile(rf"(?:claude-)?(?:[\d.]+-)*{RETIRED}[\w.:-]*", re.I)


def current(name):
    """A model name as it is used: Opus for any Haiku, every other name as it is. OpenRouter spells its Opus another way."""
    return _NAME.sub(OPUS, _ROUTED.sub(ROUTED, str(name))) if RETIRED in str(name or "").lower() else name


def same(one, other):
    """Whether two names mean the same Claude model, the short name of Opus included."""
    full = [OPUS if name == "opus" else name for name in (current(one), current(other))]
    return full[0] == full[1]


def setting(key, value):
    """The value of a setting as it counts, so a model setting never names Haiku."""
    return current(value) if isinstance(value, str) and _KEY.search(str(key)) else value


def moved(rows):
    """[(key, new value)] for the stored settings that still name Haiku."""
    return [(row["key"], setting(row["key"], row["value"])) for row in rows if setting(row["key"], row["value"]) != row["value"]]
