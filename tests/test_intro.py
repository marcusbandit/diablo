import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import db, intro, personas


class Calls:
    def __init__(self):
        self.said, self.brain = [], []

    async def say(self, line):
        self.said.append(line)

    async def on_brain(self, beat, wait=None):
        self.brain.append((beat, wait))


def writer(line, delay=0.0, fail=False):
    async def write(text, persona):
        await asyncio.sleep(delay)
        if fail:
            raise RuntimeError("down")
        return line

    return write


def gate(calls, line="Of course, looking into it.", delay=0.0, budget=0.5, beat=True, fail=False):
    return intro.Gate("look into the build", personas.DIABLO, calls.say, calls.on_brain, beat=beat, budget=budget,
                      writer=writer(line, delay, fail))


class TestGate(unittest.TestCase):
    def test_a_quick_intro_is_said_once_with_no_beat(self):
        calls = Calls()

        async def run():
            g = gate(calls).start()
            await g.open()
            state = await g.settle()
            return g, state

        g, state = asyncio.run(run())
        self.assertEqual(state, "spoken")
        self.assertEqual(calls.said, ["Of course, looking into it."])
        self.assertEqual(len(calls.brain), 1)
        self.assertFalse(calls.brain[0][0])
        self.assertGreater(calls.brain[0][1], 0)
        self.assertIn('"Of course, looking into it."', g.note())
        self.assertIsNotNone(g.said_epoch)

    def test_a_late_intro_gives_the_beat_and_is_never_said(self):
        calls = Calls()

        async def run():
            g = gate(calls, delay=1.0, budget=0.1).start()
            await g.open()
            state = await g.settle()
            await asyncio.sleep(0.05)
            return g, state

        g, state = asyncio.run(run())
        self.assertEqual(state, "dropped")
        self.assertEqual(g.why, "too slow")
        self.assertEqual(calls.said, [])
        self.assertEqual([beat for beat, _ in calls.brain], [False, True])
        self.assertLess(g.waited, 0.5, "the main brain waits no longer than the budget")
        self.assertIn("asked to play a short acknowledgement", g.note())

    def test_a_failed_intro_on_a_question_plays_nothing_and_tells_nothing(self):
        calls = Calls()

        async def run():
            g = gate(calls, fail=True, beat=False).start()
            await g.open()
            await g.settle()
            return g

        g = asyncio.run(run())
        self.assertEqual((g.state, g.why), ("dropped", "failed"))
        self.assertEqual([beat for beat, _ in calls.brain], [False, False])
        self.assertIsNone(g.note())

    def test_the_answer_coming_first_drops_the_intro(self):
        calls = Calls()

        async def run():
            g = gate(calls, delay=0.2).start()
            await g.open()
            g.answer_first()
            await asyncio.sleep(0.3)
            return g

        g = asyncio.run(run())
        self.assertEqual((g.state, g.why), ("dropped", "answer first"))
        self.assertEqual(calls.said, [])
        self.assertEqual(len(calls.brain), 1, "no beat once the answer is being said")
        self.assertIsNone(g.note())

    def test_a_turn_that_never_reaches_the_brain_says_nothing(self):
        calls = Calls()

        async def run():
            g = gate(calls, delay=0.2).start()
            g.cancel()
            await asyncio.sleep(0.3)
            return g

        g = asyncio.run(run())
        self.assertEqual(g.state, "cancelled")
        self.assertEqual((calls.said, calls.brain), ([], []))
        self.assertTrue(g.task.done(), "the model call finishes on its own and is never said")

    def test_once_said_it_cannot_be_dropped(self):
        calls = Calls()

        async def run():
            g = gate(calls).start()
            await g.open()
            await g.settle()
            g.answer_first()
            g.cancel()
            return g

        g = asyncio.run(run())
        self.assertEqual(g.state, "spoken")
        self.assertEqual(g.timing()["intro_state"], "spoken")
        self.assertLess(g.timing()["intro_wait_ms"], 100)


class TestAnswered(unittest.TestCase):
    def test_an_intro_that_answered_is_not_said_twice(self):
        calls = Calls()

        async def run():
            g = gate(calls, line="Tokyo is on the east coast, on Tokyo Bay.").start()
            await g.open()
            await g.settle()
            return g

        g = asyncio.run(run())
        self.assertTrue(g.repeats("Tokyo is on the east coast, on Tokyo Bay."))
        self.assertTrue(g.repeats("tokyo is on the east coast on tokyo bay"))
        self.assertFalse(g.repeats("It sits on the Pacific side of Honshu."))
        self.assertIn("reply with exactly those words", g.note())

    def test_each_sentence_of_a_longer_intro_is_matched(self):
        calls = Calls()

        async def run():
            g = gate(calls, line="Mt. Fuji is 3,776 meters tall. It is in Japan.").start()
            await g.open()
            await g.settle()
            return g

        g = asyncio.run(run())
        self.assertTrue(g.repeats("It is in Japan."))
        self.assertTrue(g.repeats("Fuji is 3,776 meters tall."))

    def test_nothing_repeats_an_intro_never_said(self):
        calls = Calls()
        g = gate(calls, line="Tokyo is on the east coast.")
        self.assertFalse(g.repeats("Tokyo is on the east coast."))

    def test_the_streamed_answer_skips_the_line_the_intro_said(self):
        from hub import brains

        calls = Calls()
        said = []

        async def on_say(line):
            said.append(line)

        async def run():
            g = gate(calls, line="Tokyo is on the east coast.").start()
            await g.open()
            await g.settle()
            say = brains.intro_first(g, on_say)
            await say("Tokyo is on the east coast.")
            await say("It sits on Tokyo Bay.")

        asyncio.run(run())
        self.assertEqual(said, ["It sits on Tokyo Bay."])


class TestWords(unittest.TestCase):
    def test_tidy_keeps_one_plain_sentence(self):
        self.assertEqual(intro.tidy('"Of course \u2014 adding it now."'), "Of course, adding it now.")
        self.assertEqual(intro.tidy("**Certainly**, checking the build."), "Certainly, checking the build.")
        self.assertEqual(intro.tidy("Shall I add it?"), "", "the intro never asks")
        self.assertEqual(intro.tidy("   "), "")
        long = "Of course, I will look into it. " + "And then much more " * 10
        self.assertEqual(intro.tidy(long), "Of course, I will look into it.")

    def test_sir_stays_rare_and_milim_never_says_it(self):
        self.assertIn(intro.SIR, intro.prompt("add it", personas.DIABLO, sir=True))
        self.assertIn(intro.NO_SIR, intro.prompt("add it", personas.DIABLO, sir=False))
        self.assertNotIn("sir in this line", intro.prompt("add it", personas.MILIM, sir=True))
        self.assertLess(intro.SIR_SHARE, 0.5)

    def test_the_prompts_carry_the_voice_rules(self):
        for persona in personas.PERSONAS:
            system = intro.quick(persona).system
            for rule in ("No em dashes or en dashes", "kana or kanji, never romaji", "you answer outright",
                         "Never say you will check such a question", "never guess", "never state a fact, a number or a result",
                         "twelve words at most"):
                self.assertIn(rule, system)
            self.assertNotIn("\u2014", system)
            self.assertNotIn("\u2013", system)
        self.assertEqual(intro.quick(personas.DIABLO).model, "claude-haiku-5-5")
        self.assertEqual(intro.quick(personas.DIABLO).effort, "medium")

    def test_a_failed_model_call_is_an_empty_line(self):
        with mock.patch.object(intro, "quick", return_value=mock.Mock(ask=mock.AsyncMock(side_effect=RuntimeError("x")))):
            self.assertEqual(asyncio.run(intro.write("add it", personas.DIABLO)), "")


class TestSettings(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))

    def test_on_by_default_and_a_setting_turns_it_off(self):
        self.assertTrue(intro.enabled())
        self.assertEqual(intro.budget_s(), 2.0)
        db.set_setting("voice.intro", "off")
        self.assertFalse(intro.enabled())

    def test_the_budget_is_kept_sane(self):
        db.set_setting("voice.intro_budget_ms", "50")
        self.assertEqual(intro.budget_s(), 0.3)
        db.set_setting("voice.intro_budget_ms", "nonsense")
        self.assertEqual(intro.budget_s(), 2.0)


if __name__ == "__main__":
    unittest.main()
