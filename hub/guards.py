"""The PreToolUse hooks every claude session of the hub starts with, in the order they stand in front of its tools."""

import json
import shlex

from . import character, connectors, lockguard, outside, parts, rules, streamer

GMAIL = "mcp__claude_ai_Gmail__"


def gmail_entry():
    """The PreToolUse hook that refuses the Gmail connector and names the tools to use instead, when a part has them."""
    said = "refused: his mail never goes through the claude.ai Gmail connector." + "".join(f" {way()}" for way in parts.hooks("instead of Gmail"))
    return {"matcher": f"{GMAIL}.*",
            "hooks": [{"type": "command", "command": f"cat >/dev/null; printf '%s\\n' {shlex.quote(said)} >&2; exit 2"}]}


def hook_settings(conv):
    """The --settings json that puts the PreToolUse guard in front of every tool in a claude session, with
    the hub's other hooks behind it: guests, streamer mode, the Gmail connector, which is refused whatever the
    screen says, those a part took over, the rules of hub/rules.py and the check for turns that read text from outside
    (hub/outside.py), then those the parts bring (the moment "tool guards"). This list
    is the one place a further hook of the core is added."""
    return json.dumps({"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": lockguard.hook_command(conv)}]},
                                                character.hook_entry(conv), streamer.hook_entry(conv), gmail_entry(), *connectors.refusals(),
                                                *rules.entries(conv), *outside.entries(conv), *(guard() for guard in parts.hooks("tool guards"))]}})
