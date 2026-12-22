"""Session-scoped rules and memory for live mode (audio triggers, phrase aliases, and standing rules)."""

import re
import time
from dataclasses import dataclass, field

from . import liveclauses

_AUDIO_RULE = re.compile(
    r"\b(?:every(?:\s+single)?\s+time|whenever|if|when)\s+i\s+"
    r"(?P<trigger>double[\s-]?clap|clap(?:\s+twice)?|snap(?:\s+my\s+fingers)?|finger[\s-]?snap)\b"
    r"(?:[\s,]+(?:you\s+(?:are\s+to|should|must|will|can)|please|just|automatically|always))*"
    r"[\s,:]*(?:do\s+|go\s+)?(?P<action>.+?)\s*$",
    re.I,
)
_PHRASE_RULE = re.compile(
    r"\b(?:every(?:\s+single)?\s+time|whenever|when)\s+i\s+say\s+[\"'`]?(.+?)[\"'`]?\s*(?:,|then\b|you\s+(?:are\s+to|should|must|will))\s*"
    r"(?:you\s+(?:are\s+to|should|must|will|can)\s+|please\s+|just\s+|do\s+)?(?P<action>.+?)\s*$",
    re.I,
)
_MEMORY_RULE = re.compile(
    r"^\W*(?:(?:okay|ok|hey|and|also|please)\W+)*(?:remember(?:\s+that)?|from\s+now\s+on|for\s+this\s+session|new\s+rule)\b[\s,:]+(?P<rule>.+?)\s*$",
    re.I,
)
_FORGET_AUDIO = re.compile(
    r"\b(?:forget|remove|delete|clear|stop\s+listening\s+for)\s+(?:the\s+|my\s+)?(?P<trigger>double[\s-]?clap|claps?|snaps?)(?:\s+rule)?\b",
    re.I,
)
_CLEAR_RULES = re.compile(
    r"\b(?:clear|forget|reset)\s+(?:all\s+)?(?:the\s+|my\s+)?(?:session\s+)?rules\b",
    re.I,
)


def _norm_trigger(raw):
    low = " ".join(str(raw or "").lower().split())
    if "double" in low or "twice" in low:
        return "double_clap"
    if "snap" in low:
        return "snap"
    return "clap"


def _norm_phrase(text):
    return " ".join(re.findall(r"[a-z0-9']+", str(text or "").lower()))


def _clean_action(raw):
    text = str(raw or "").strip(" .?!,;")
    text = re.sub(r"^(?:you\s+(?:are\s+to|should|must|will|can)\s+|to\s+|please\s+|just\s+)+", "", text, flags=re.I)
    text = re.sub(r"\s+(?:for\s+the\s+rest\s+of\s+(?:this|the)\s+session|from\s+now\s+on|every\s+time|for\s+me)\s*$", "", text, flags=re.I)
    return text.strip(" .?!,;")


@dataclass
class Rule:
    kind: str
    trigger: str
    action: str
    clauses: list = field(default_factory=list)
    created_at: float = 0.0

    def label(self):
        if self.kind == "audio":
            return f"{self.trigger} -> {self.action}"
        if self.kind == "phrase":
            return f'"{self.trigger}" -> {self.action}'
        return self.action[:60]


class RuleBook:
    """In-memory rules learned during a live session."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.rules = []

    def parse_and_store(self, text):
        """Parses a rule instruction if present. Returns (handled, summary) or (False, '')."""
        raw = " ".join(str(text or "").split())
        if not raw:
            return False, ""
        if _CLEAR_RULES.search(raw):
            self.rules.clear()
            return True, "Cleared session rules"
        forgot = _FORGET_AUDIO.search(raw)
        if forgot:
            trig = _norm_trigger(forgot.group("trigger"))
            before = len(self.rules)
            self.rules = [r for r in self.rules if not (r.kind == "audio" and r.trigger == trig)]
            if len(self.rules) < before:
                return True, f"Forgot {trig} rule"
            return True, f"No {trig} rule set"
        audio = _AUDIO_RULE.search(raw)
        if audio:
            trig = _norm_trigger(audio.group("trigger"))
            action = _clean_action(audio.group("action"))
            if not action:
                return False, ""
            clauses = liveclauses.extract_all(action, over=True)
            self.rules = [r for r in self.rules if not (r.kind == "audio" and r.trigger == trig)]
            rule = Rule("audio", trig, action, clauses, self.clock())
            self.rules.append(rule)
            return True, f"Rule: {rule.label()}"
        phrase = _PHRASE_RULE.search(raw)
        if phrase:
            trig = _norm_phrase(phrase.group(1))
            action = _clean_action(phrase.group("action"))
            if not trig or not action:
                return False, ""
            clauses = liveclauses.extract_all(action, over=True)
            self.rules = [r for r in self.rules if not (r.kind == "phrase" and r.trigger == trig)]
            rule = Rule("phrase", trig, action, clauses, self.clock())
            self.rules.append(rule)
            return True, f"Rule: {rule.label()}"
        mem = _MEMORY_RULE.match(raw)
        if mem:
            body = _clean_action(mem.group("rule"))
            if not body:
                return False, ""
            nested = _AUDIO_RULE.search(body) or _PHRASE_RULE.search(body)
            if nested:
                return self.parse_and_store(body)
            rule = Rule("memory", "", body, [], self.clock())
            self.rules.append(rule)
            return True, f"Remembered: {body[:50]}"
        return False, ""

    def for_audio(self, kind):
        target = _norm_trigger(kind)
        return [r for r in self.rules if r.kind == "audio" and r.trigger == target]

    def match_phrase(self, text):
        said = _norm_phrase(text)
        if not said:
            return None
        for rule in reversed(self.rules):
            if rule.kind == "phrase" and (said == rule.trigger or f" {rule.trigger} " in f" {said} "):
                return rule
        return None

    def wants_audio_triggers(self):
        return {r.trigger for r in self.rules if r.kind == "audio"}

    def prompt_lines(self):
        return [r.label() for r in self.rules]

    def summary_list(self):
        return [{"kind": r.kind, "trigger": r.trigger, "action": r.action} for r in self.rules]
