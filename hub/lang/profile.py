"""One language's profile: what practice needs to know about it (hub/lang/__init__.py).

one_for_another is ((English, words), ...): asked for any of that English, any of those words is right. asked_instead is
((word, the word asked for in its place), ...): the first is never the target of a question, and the two answer for each
other whatever the question says. leaning holds the small words and endings nobody says alone, which are only ever asked
inside a whole sentence.
"""

import re
from dataclasses import dataclass, field
from typing import Callable


def _nothing(text):
    return []


def _none(text):
    return None


def _no(word):
    return False


def _as_written(word):
    return word


@dataclass(frozen=True)
class Profile:
    code: str
    name: str
    stt_code: str
    chars: str
    spaced: bool = True
    romanized_ok: bool = True
    reading_aid: str = ""
    scores_pronunciation: bool = False
    pitch_standard: str | None = None
    levels: Callable[[], tuple] = tuple
    level_samples: Callable[[], tuple] = tuple
    grammar: Callable[[], tuple] = tuple
    tokenize: Callable[[str], list] = _nothing
    readings: Callable[[str], list] = _nothing
    romanize: Callable[[str], str | None] = _none
    romanized: Callable[[str], bool] = _no
    read: Callable[[str], str | None] = _as_written
    one_for_another: tuple = ()
    asked_instead: tuple = ()
    leaning: frozenset = frozenset()
    script: re.Pattern = field(init=False, repr=False, compare=False)
    run: re.Pattern = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        object.__setattr__(self, "script", re.compile(f"[{self.chars}]"))
        object.__setattr__(self, "run", re.compile(f"[{self.chars}]+"))

    def written(self, text):
        """Whether text holds any of this language's own script."""
        return bool(self.script.search(str(text or "")))
