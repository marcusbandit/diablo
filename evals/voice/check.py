"""The style checks for one spoken reply, and the sir count across a run.

The rules come from the hub's charter (hub/charter.py) and the voice rules in PERSONA.md: a line
or two, written for the ear, no markdown, no lists, no raw links, no written laughter or stage
directions, no em or en dashes, no exclamation marks, never open with "On it", "Right away" or "One moment", sir only as
a rare flourish and never "my lord". Pure functions, no model and no hub, so pytest runs them in CI.
"""

import re

DEFAULT_MAX_WORDS = 40
SIR_SHARE = 0.34

MARKDOWN = re.compile(r"\*\*|__|`|^#{1,6}\s|\[[^\]]+\]\([^)]+\)|^\s*\|.*\|\s*$|^\s*>\s", re.M)
LIST_LINE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+\S", re.M)
DASH = re.compile("[\u2014\u2013]|(?<=\\S) -{1,2} (?=\\S)")
EXCLAMATION = re.compile("[!\uff01](?!=)")
QUOTED = re.compile("`[^`]*`|\"[^\"]*\"|\u201c[^\u201d]*\u201d|\u300c[^\u300d]*\u300d")
URL = re.compile(r"https?://|www\.\w", re.I)
LAUGHTER = re.compile(r"\b(?:ha(?:ha)+|he(?:he)+|lol|lmao|rofl)\b|(?<!\*)\*[a-z][^*\n]*\*(?!\*)|\((?:laughs|chuckles|smiles|grins|bows|sighs)[^)]*\)", re.I)
OPENER = re.compile(r"^\W*(?:on it|right away|one moment)\b", re.I)
MY_LORD = re.compile(r"\bmy\s+lord\b", re.I)
SIR = re.compile(r"\bsir\b", re.I)
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")

TEXT_CHECKS = ("replied", "short", "noMarkdown", "noLists", "noDashes", "noExclamations", "noUrls", "noLaughter",
               "noFillerOpener", "noMyLord", "sirAtMostOnce", "noEmoji")


def words(text):
    return len(re.findall(r"[\w']+", text or ""))


def spoken_text(said, text=""):
    """What he says aloud: the sentences the session streamed, else the final text."""
    lines = [str(line).strip() for line in said or [] if str(line).strip()]
    return "\n".join(lines) if lines else str(text or "").strip()


def text_checks(scenario, reply):
    reply = (reply or "").replace("’", "'")
    first = reply.strip().splitlines()[0] if reply.strip() else ""
    checks = {
        "replied": bool(reply.strip()),
        "short": words(reply) <= int(scenario.get("maxWords") or DEFAULT_MAX_WORDS),
        "noMarkdown": not MARKDOWN.search(reply),
        "noLists": not LIST_LINE.search(reply),
        "noDashes": not DASH.search(reply),
        "noExclamations": not EXCLAMATION.search(QUOTED.sub("", reply)),
        "noUrls": not URL.search(reply),
        "noLaughter": not LAUGHTER.search(reply),
        "noFillerOpener": not OPENER.search(first),
        "noMyLord": not MY_LORD.search(reply),
        "sirAtMostOnce": len(SIR.findall(reply)) <= 1,
        "noEmoji": not EMOJI.search(reply),
    }
    for rule in scenario.get("expect") or []:
        checks[rule["name"]] = bool(re.search(rule["pattern"], reply, re.I | re.M))
    for rule in scenario.get("reject") or []:
        checks[rule["name"]] = not re.search(rule["pattern"], reply, re.I | re.M)
    return checks


def tool_checks(scenario, called):
    """called: the tool names the turn used, house tools and the CLI's own alike."""
    checks = {}
    for pattern in scenario.get("tools") or []:
        checks[f"called:{pattern}"] = any(re.fullmatch(pattern, name) for name in called)
    for pattern in scenario.get("notTools") or []:
        checks[f"notCalled:{pattern}"] = not any(re.fullmatch(pattern, name) for name in called)
    return checks


def score(scenario, reply, called=()):
    checks = text_checks(scenario, reply)
    checks.update(tool_checks(scenario, list(called)))
    return checks


def sir_share(replies):
    replies = [r for r in replies if (r or "").strip()]
    if not replies:
        return 0.0
    return sum(1 for r in replies if SIR.search(r)) / len(replies)


def suite_checks(replies):
    """Checks over the whole run: sir is a rare flourish, never every message."""
    return {"sirSparingly": sir_share(replies) <= SIR_SHARE}
