"""When his line ends and which of his words are in it (ears.record), with every read done the moment it is asked for.

AS_BEFORE was written down by playing the same table through ears.record as it was before anything was read in the pause
(origin/main at 85534390). The turn may never end sooner than that, and never with fewer of his words."""

import random
import sys
import threading
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from voice import ears, wake

LOUD, SOFT, FAINT = 0.8, 0.4, 0.1
"""How sure the voice detector is of a sound: talk, words too soft for it, and words it takes for the room."""

LINE, MORE = "Please find me a quiet place to work near the harbour.", "and uh"
THINKS = "I was thinking about the old lighthouse and"

CASES = {
    "a short command": [(1.0, LOUD, "Next song.")],
    "a short command and something soft": [(1.0, LOUD, "Next song."), (0.56, 0, ""), (0.32, SOFT, "please")],
    "two seconds of talk": [(2.2, LOUD, "What is on for tomorrow?")],
    "two seconds and something soft": [(2.2, LOUD, "What is on for tomorrow?"), (0.8, 0, ""), (0.4, SOFT, MORE)],
    "four seconds": [(4.0, LOUD, LINE)],
    "eight seconds": [(8.0, LOUD, LINE)],
    "four seconds ending on and": [(4.0, LOUD, THINKS)],
    "eight seconds ending on and": [(8.0, LOUD, THINKS)],
    "a long thoughtful pause": [(4.0, LOUD, THINKS), (4.0, 0, ""), (1.5, LOUD, "the boats beside it.")],
    "a long thoughtful pause with something soft": [(4.0, LOUD, THINKS), (2.4, 0, ""), (0.32, SOFT, "uh"), (1.2, 0, ""), (1.5, LOUD, "the boats beside it.")],
    **{f"four seconds and something soft after {gap}": [(4.0, LOUD, LINE), (gap, 0, ""), (0.4, SOFT, MORE)]
       for gap in (0.24, 0.4, 0.8, 1.04, 1.2, 1.44, 1.52, 1.68, 2.4)},
    **{f"eight seconds and something soft after {gap}": [(8.0, LOUD, LINE), (gap, 0, ""), (0.4, SOFT, MORE)]
       for gap in (0.4, 1.2, 2.0, 3.04, 3.6, 4.0, 4.8)},
    "several soft words": [(4.0, LOUD, LINE), (0.48, 0, ""), (0.32, SOFT, "or"), (0.4, 0, ""), (0.32, SOFT, "maybe"), (0.32, 0, ""), (0.16, SOFT, "the")],
    "several soft words after long talk": [(8.0, LOUD, LINE), (1.44, 0, ""), (0.32, SOFT, "or"), (1.2, 0, ""), (0.32, SOFT, "maybe"), (0.8, 0, ""), (0.24, SOFT, "the")],
    "four seconds and a word the detector does not hear": [(4.0, LOUD, LINE), (1.2, 0, ""), (0.4, FAINT, MORE)],
    "eight seconds and a word the detector does not hear": [(8.0, LOUD, LINE), (3.68, 0, ""), (0.4, FAINT, MORE)],
}

AS_BEFORE = {
    "a short command": (1.08, "Next song."),
    "a short command and something soft": (1.08, "Next song."),
    "two seconds of talk": (2.04, "What is on for tomorrow?"),
    "two seconds and something soft": (2.04, "What is on for tomorrow?"),
    "four seconds": (2.16, LINE),
    "eight seconds": (4.64, LINE),
    "four seconds ending on and": (4.56, THINKS),
    "eight seconds ending on and": (7.04, THINKS),
    "a long thoughtful pause": (2.1, f"{THINKS} the boats beside it."),
    "a long thoughtful pause with something soft": (2.18, f"{THINKS} uh the boats beside it."),
    "four seconds and something soft after 0.24": (4.56, f"{LINE} {MORE}"),
    "four seconds and something soft after 0.4": (4.56, f"{LINE} {MORE}"),
    "four seconds and something soft after 0.8": (4.56, f"{LINE} {MORE}"),
    "four seconds and something soft after 1.04": (4.56, f"{LINE} {MORE}"),
    "four seconds and something soft after 1.2": (4.56, f"{LINE} {MORE}"),
    "four seconds and something soft after 1.44": (4.56, f"{LINE} {MORE}"),
    "four seconds and something soft after 1.52": (4.56, f"{LINE} {MORE}"),
    "four seconds and something soft after 1.68": (4.56, f"{LINE} {MORE}"),
    "four seconds and something soft after 2.4": (2.16, LINE),
    "eight seconds and something soft after 0.4": (7.04, f"{LINE} {MORE}"),
    "eight seconds and something soft after 1.2": (7.04, f"{LINE} {MORE}"),
    "eight seconds and something soft after 2.0": (7.04, f"{LINE} {MORE}"),
    "eight seconds and something soft after 3.04": (7.04, f"{LINE} {MORE}"),
    "eight seconds and something soft after 3.6": (7.04, f"{LINE} {MORE}"),
    "eight seconds and something soft after 4.0": (7.04, f"{LINE} {MORE}"),
    "eight seconds and something soft after 4.8": (4.64, LINE),
    "several soft words": (4.56, f"{LINE} or maybe the"),
    "several soft words after long talk": (7.04, f"{LINE} or maybe the"),
    "four seconds and a word the detector does not hear": (4.56, f"{LINE} {MORE}"),
    "eight seconds and a word the detector does not hear": (7.04, f"{LINE} {MORE}"),
}


class Detector:
    def reset(self):
        pass

    def prob(self, chunk):
        return float(np.max(np.abs(chunk)))


def reads():
    return [each for each in threading.enumerate() if each.name.startswith("early")]


class Told:
    """The audio of a case in blocks, and what a reader with good ears makes of any piece of it. Quiet follows for ever."""

    START = 10.0

    def __init__(self, parts):
        self.parts, self.at, sounds = [], 0, []
        for number, (seconds, level, words) in enumerate(parts):
            count = int(round(seconds * wake.RATE))
            level = level + number * 1e-3 if level else 0.0
            sounds.append(np.full(count, level, dtype=np.float32))
            if words:
                self.parts.append((np.float32(level), count, words))
        self.sound = np.concatenate(sounds)
        loud = np.flatnonzero(self.sound >= ears.SPEECH_PROB)
        self.quiet_from = (loud[-1] + 1) / wake.RATE

    def read(self, timeout=1.0):
        for each in reads():
            each.join(5)
        block = self.sound[self.at:self.at + wake.CHUNK]
        block = np.concatenate([block, np.zeros(wake.CHUNK - len(block), dtype=np.float32)])
        stamp = self.START + self.at / wake.RATE
        self.at += wake.CHUNK
        return stamp, block

    def words(self, clip):
        return " ".join(words for level, count, words in self.parts if np.count_nonzero(clip == level) >= 0.7 * count)


def ended(parts, record=None, **how):
    """(seconds of quiet the line ended after, its words)."""
    told = Told(parts)
    heard = (record or ears.record)(told, {}, 0.0, Detector(), probe=told.words, early=lambda words: None, **how)
    text = heard.text if heard.text is not None else told.words(heard[0])
    return round(float(heard.until) - told.START - told.quiet_from, 2), text


class TestAsBefore(unittest.TestCase):
    def test_no_line_ends_sooner_or_with_fewer_words(self):
        for name, parts in CASES.items():
            with self.subTest(case=name):
                quiet, text = ended(parts, ahead=True)
                before, words = AS_BEFORE[name]
                self.assertGreaterEqual(quiet, before)
                self.assertLess(quiet, before + 0.2)
                self.assertEqual(text, words)

    def test_nor_does_any_of_a_few_hundred_made_up_ones(self):
        dice = random.Random(1107)
        for number in range(300):
            parts = [(dice.choice((0.8, 2.5, 4.0, 7.0)), LOUD, dice.choice((LINE, THINKS, "Next song.")))]
            for _ in range(dice.randrange(4)):
                parts.append((dice.randrange(1, 60) * 0.08, 0, ""))
                parts.append((dice.randrange(2, 8) * 0.08, dice.choice((LOUD, SOFT, SOFT, FAINT)), dice.choice(("and", "uh", "maybe", "the red one."))))
            with self.subTest(number=number, parts=parts):
                before, words = ended(parts)
                quiet, text = ended(parts, ahead=True)
                self.assertGreaterEqual(quiet, before)
                self.assertEqual(text, words)

    def test_the_words_of_a_quiet_pause_are_there_when_they_are_asked_for(self):
        for name, waited in (("four seconds", False), ("eight seconds", False),
                             ("four seconds and something soft after 1.44", True),
                             ("eight seconds and a word the detector does not hear", True)):
            with self.subTest(case=name):
                told, asked = Told(CASES[name]), []

                def probe(clip):
                    asked.append(threading.current_thread() is threading.main_thread())
                    return told.words(clip)

                ears.record(told, {}, 0.0, Detector(), probe=probe, early=lambda words: None, ahead=True)
                self.assertEqual(any(asked), waited)


if __name__ == "__main__":
    unittest.main()
