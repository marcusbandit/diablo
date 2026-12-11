"""Reads deploy/local.env.example: every key, the section it sits under and the comment above it.

A section starts at a comment line that stands on its own: `# hub`, `## Hub`, `# == hub ==` or
`# [hub]`. A plain one-line comment counts as a section when it starts in lower case or has a
blank line after it, and never when a key follows it directly. The comment lines right above a key
describe it; a key that follows another key with no comment between shares the first one's.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

KEY = re.compile(r"^(#\s?)?([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)=(.*)$")
DECORATED = re.compile(r"^#{1,3}\s*(?:[-=]{2,}\s*(.+?)\s*[-=]{2,}|\[\s*(.+?)\s*\])\s*$")
SENTENCE_END = re.compile(r"(?<=[a-z0-9)`\]\"'])\.(?=\s+[A-Z(`])")
GENERAL = "general"
SECRET_WORDS = ("TOKEN", "KEY", "SECRET", "PASSWORD", "COOKIE")


@dataclass
class Entry:
    key: str
    example: str
    comment: str
    section: str
    active: bool

    @property
    def label(self):
        return summary(self.comment) or self.key

    @property
    def secret(self):
        return is_secret(self.key)


@dataclass
class Section:
    name: str
    entries: list = field(default_factory=list)


def is_secret(key):
    words = key.upper().split("_")
    return any(word in SECRET_WORDS or word.endswith("TOKEN") for word in words)


def unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def summary(comment):
    text = " ".join(comment.split())
    match = SENTENCE_END.search(text)
    return text[: match.start() + 1] if match else text


def section_name(lines, index):
    line = lines[index].strip()
    if not line.startswith("#") or KEY.match(line):
        return None
    decorated = DECORATED.match(line)
    if decorated:
        return (decorated.group(1) or decorated.group(2)).strip()
    text = line.lstrip("#").strip()
    if not text or len(text) > 40 or "=" in text or text[-1] in ".:,;)!?":
        return None
    if index > 0 and lines[index - 1].strip():
        return None
    following = lines[index + 1].strip() if index + 1 < len(lines) else ""
    if KEY.match(following):
        return None
    if line.startswith("##") or not following or text[0].islower():
        return text
    return None


def parse(text):
    lines = text.splitlines()
    sections = [Section(GENERAL)]
    seen = set()
    comment, shared, after_key = [], "", False
    for index, raw in enumerate(lines):
        line = raw.strip()
        if not line:
            comment, shared, after_key = [], "", False
            continue
        key = KEY.match(line)
        if key:
            described = " ".join(comment) if comment else (shared if after_key else "")
            if key.group(2) not in seen:
                seen.add(key.group(2))
                sections[-1].entries.append(Entry(
                    key=key.group(2), example=unquote(key.group(3)), comment=described,
                    section=sections[-1].name, active=not key.group(1)))
            comment, shared, after_key = [], described, True
            continue
        name = section_name(lines, index)
        if name is not None:
            found = next((s for s in sections if s.name == name), None)
            if found is None:
                found = Section(name)
                sections.append(found)
            else:
                sections.remove(found)
                sections.append(found)
            comment, shared, after_key = [], "", False
            continue
        if line.startswith("#"):
            comment.append(line.lstrip("#").strip())
            after_key = False
    return [section for section in sections if section.entries]


def load(path):
    try:
        return parse(Path(path).read_text())
    except OSError:
        return []


def entries(sections):
    return {entry.key: entry for section in sections for entry in section.entries}
