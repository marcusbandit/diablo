import asyncio
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import answerwindow, db, intro, personas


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


NOW = 1_000_000.0


def row(number, role, text, persona=None, ago=60, **meta):
    return {"id": number, "ts": NOW - ago, "source": "voice", "role": role, "text": text,
            "meta": {**({"persona": persona} if persona else {}), **meta}}


def told(rows, persona=personas.MILIM, before=None, asked=None):
    return intro.before_line(persona, asked, before, NOW, rows)


def window(said="", question="Which voice do you want?", options=("Ado", "Mira")):
    return answerwindow.Asked(question=question, said=said, persona=personas.DIABLO, options=list(options))


def heard(kind, topic="other", kind_sure=0.95, topic_sure=0.95):
    return {intro.KIND: kind, f"{intro.KIND}_confidence": kind_sure, intro.TOPIC: topic, f"{intro.TOPIC}_confidence": topic_sure, "ms": 200}


class TestWhatJevReads(unittest.TestCase):
    def test_the_question_she_just_asked_is_there(self):
        rows = [row(1, "user", "Let us play the airport again.", personas.MILIM, ago=90),
                row(2, "assistant", "You are at the gate and a loudspeaker speaks up. What is it telling you?", personas.MILIM, ago=40),
                row(3, "user", "That the plane leaves soon, maybe?", personas.MILIM, ago=1)]
        self.assertIn("What is it telling you?", told(rows, before=3))
        self.assertNotIn("plane leaves soon", told(rows, before=3))

    def test_a_reply_without_a_question_stays_here(self):
        self.assertEqual(told([row(1, "assistant", "The fern is watered.", personas.MILIM)]), "")

    def test_an_old_question_stays_here(self):
        self.assertEqual(told([row(1, "assistant", "Did you water the plants?", personas.MILIM, ago=2500)]), "")

    def test_the_other_ones_question_stays_here(self):
        self.assertEqual(told([row(1, "assistant", "Shall I start the build?", personas.DIABLO)]), "")

    def test_pushed_scheduled_and_withdrawn_lines_are_passed_over(self):
        rows = [row(1, "assistant", "Shall I sort the garden log?", personas.DIABLO, ago=60),
                row(2, "assistant", "Is the backup wanted?", personas.DIABLO, ago=30, pushed=True, kind="restart"),
                {**row(3, "assistant", "Is the list ready?", personas.DIABLO, ago=20), "source": "schedule"},
                row(4, "assistant", "Wrong one?", personas.DIABLO, ago=10, superseded_by=9)]
        self.assertIn("Shall I sort the garden log?", told(rows, personas.DIABLO))

    def test_a_long_reply_gives_only_its_end(self):
        found = told([row(1, "assistant", "word " * 400 + "Shall I start it?", personas.MILIM)])
        self.assertTrue(found.endswith('Shall I start it?"'))
        self.assertLess(len(found), intro.LAST_CHARS + 80)

    def test_links_and_markdown_are_left_out(self):
        found = told([row(1, "assistant", "See **[the page](https://example.com/a?b=c)**. Shall I?", personas.MILIM)])
        self.assertIn("See the page. Shall I?", found)
        self.assertNotIn("example.com", found)

    def test_a_question_asked_aloud_is_the_one_he_answers(self):
        self.assertIn("Which voice do you want?", told([], asked=window()))

    def test_the_two_questions_are_choices_with_a_way_out(self):
        asked = intro.questions()
        self.assertEqual(set(asked), {intro.KIND, intro.TOPIC})
        self.assertIn(intro.CHAT, asked[intro.KIND]["criteria"])
        self.assertIn(intro.OTHER, asked[intro.TOPIC]["criteria"])

    def test_a_database_that_fails_still_asks(self):
        with mock.patch.object(intro.db, "get_messages", side_effect=RuntimeError("locked")), \
                mock.patch.object(intro.jev, "choose", return_value=heard("order")) as asked:
            self.assertEqual(intro.ask("Check the mail.", personas.DIABLO)[intro.KIND], "order")
        self.assertIn("Check the mail.", asked.call_args.args[0])


class TestCompose(unittest.TestCase):
    def setUp(self):
        intro._recent.clear()

    def line(self, text, answer, persona=personas.MILIM, asked=None, seed=1):
        return intro.compose(text, persona, answer, asked, random.Random(seed))

    def test_work_gets_a_line_about_its_subject(self):
        lines = intro.LINES[personas.MILIM]
        self.assertIn(self.line("Remind me to water the fern at nine", heard("order", "reminder")), lines["order"]["reminder"])
        self.assertIn(self.line("Is it going to rain this afternoon", heard("lookup", "weather")), lines["lookup"]["weather"])

    def test_an_answer_small_talk_and_a_plain_fact_are_silent(self):
        for kind in ("answer", "chat", "fact"):
            self.assertEqual(self.line("It means a small cat", heard(kind)), intro.SILENT, kind)

    def test_unsure_unknown_or_nothing_is_no_line(self):
        for answer in (None, {}, heard("order", kind_sure=0.2), heard("nonsense")):
            self.assertEqual(self.line("Turn it up a little please", answer), "")

    def test_an_unsure_subject_and_a_few_words_name_none(self):
        plain = intro.LINES[personas.MILIM]["order"]["other"]
        self.assertIn(self.line("Put that thing on the other thing", heard("order", "lights", topic_sure=0.4)), plain)
        self.assertIn(self.line("Yes, please.", heard("order", "calendar")), plain)

    def test_a_subject_with_no_line_of_its_kind_gets_the_plain_one(self):
        self.assertIn(self.line("What did I ask you to remind me of", heard("lookup", "reminder")), intro.LINES[personas.MILIM]["lookup"]["other"])

    def test_a_pick_is_named_when_one_option_was_heard(self):
        self.assertIn("Ado", self.line("I like the auto better.", heard("pick"), asked=window()))
        self.assertIn(self.line("The second one I think", heard("pick"), asked=window()), intro.LINES[personas.MILIM]["pick"])

    def test_a_question_back_in_the_answer_window_is_silent(self):
        self.assertEqual(self.line("What is the difference between them", heard("lookup"), asked=window()), intro.SILENT)

    def test_the_same_line_is_not_said_twice_in_a_row(self):
        said = [self.line("Remind me to water the fern", heard("order", "reminder"), seed=n) for n in range(4)]
        self.assertEqual(len(set(said)), 4)

    def test_sir_stays_rare_and_milim_never_says_it(self):
        lines = [self.line("Remind me to water the fern", heard("order", "reminder"), personas.DIABLO, seed=n) for n in range(200)]
        called = sum(line.endswith(", sir.") for line in lines)
        self.assertTrue(20 <= called <= 80, called)
        self.assertFalse(any("sir" in self.line("Remind me to water the fern", heard("order", "reminder"), seed=n).lower().split() for n in range(50)))


class TestLines(unittest.TestCase):
    def test_every_subject_has_lines_for_both(self):
        self.assertEqual(set(intro.LINES), set(personas.PERSONAS))
        for persona, mine in intro.LINES.items():
            self.assertEqual(set(mine["order"]) | set(mine["lookup"]), set(intro.TOPICS), persona)
            self.assertTrue(intro.OTHER in mine["order"] and intro.OTHER in mine["lookup"])
            self.assertTrue(all("{name}" in line for line in mine["pick_named"]))

    def test_the_lines_follow_the_voice_rules(self):
        for persona, mine in intro.LINES.items():
            lines = [line for kind in ("order", "lookup") for each in mine[kind].values() for line in each] + mine["pick"] + mine["pick_named"]
            self.assertEqual(len(lines), len(set(lines)), persona)
            for line in lines:
                self.assertTrue(line.endswith(".") and len(line.split()) <= 12, line)
                self.assertNotRegex(line, "[\u2013\u2014?!]|\\bsir\\b", line)


class TestAsking(unittest.TestCase):
    def run_gate(self, use):
        calls = Calls()

        async def run():
            g = intro.Gate("look into the build please", personas.MILIM, calls.say, calls.on_brain, beat=True, budget=0.5).start()
            use(g)
            await g.open()
            await g.settle()
            await asyncio.sleep(0)
            return g

        return calls, asyncio.run(run())

    def test_the_turns_own_call_says_what_to_say(self):
        calls, g = self.run_gate(lambda g: g.heard(heard("lookup", "code")))
        self.assertEqual(g.state, "spoken")
        self.assertIn(calls.said[0], intro.LINES[personas.MILIM]["lookup"]["code"])

    def test_no_answer_gives_the_beat(self):
        calls, g = self.run_gate(lambda g: g.heard(None))
        self.assertEqual((g.state, calls.said), ("dropped", []))
        self.assertEqual([beat for beat, _ in calls.brain], [False, True])

    def test_a_turn_that_asks_nothing_itself_asks_here(self):
        with mock.patch.object(intro.jev, "choose", return_value=heard("order", "code")) as asked:
            calls, g = self.run_gate(lambda g: g.ask())
        self.assertEqual((g.state, len(calls.said), asked.call_count), ("spoken", 1, 1))

    def test_a_failed_call_gives_the_beat(self):
        with mock.patch.object(intro.jev, "choose", side_effect=RuntimeError("down")):
            calls, g = self.run_gate(lambda g: g.ask())
        self.assertEqual((g.state, calls.said), ("dropped", []))


class TestSilence(unittest.TestCase):
    def silent(self, beat=True):
        calls = Calls()

        async def run():
            g = gate(calls, line=intro.SILENT, beat=beat).start()
            await g.open()
            await g.settle()
            await asyncio.sleep(0)
            return g

        return calls, asyncio.run(run())

    def test_a_silent_gate_says_nothing_and_plays_no_beat(self):
        calls, g = self.silent()
        self.assertEqual((g.state, g.said, calls.said), ("silent", "", []))
        self.assertEqual([beat for beat, _ in calls.brain], [False, False])
        self.assertEqual(g.timing()["intro_state"], "silent")
        self.assertIn("first thing he hears", g.note())
        self.assertFalse(g.repeats("SILENT"))

    def test_the_brain_goes_on_from_a_line_said_and_corrects_one_that_misread_him(self):
        calls = Calls()

        async def run():
            g = gate(calls).start()
            await g.open()
            await g.settle()
            return g.note()

        note = asyncio.run(run())
        self.assertIn("the rest of that same thought", note)
        self.assertIn("if it misread him", note)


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
