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


NOW = 1_000_000.0


def row(number, role, text, persona=None, ago=60, **meta):
    return {"id": number, "ts": NOW - ago, "source": "voice", "role": role, "text": text,
            "meta": {**({"persona": persona} if persona else {}), **meta}}


def talk(rows, persona=personas.MILIM, before=None):
    return intro.conversation(persona, before=before, now=NOW, rows=rows)


class TestConversation(unittest.TestCase):
    AIRPORT = [
        row(1, "user", "Let us play the airport again.", personas.MILIM, ago=90),
        row(2, "assistant", "You are at the gate and a loudspeaker speaks up. What is it telling you?",
            personas.MILIM, ago=40),
        row(3, "user", "That the plane leaves soon, maybe?", personas.MILIM, ago=1),
    ]

    def test_it_holds_what_was_said_before_his_line_in_order_and_not_his_line(self):
        self.assertEqual(talk(self.AIRPORT, before=3).split("\n"), [
            "Marcus, to Milim (1 min ago): Let us play the airport again.",
            "Milim, you (40 s ago): You are at the gate and a loudspeaker speaks up. What is it telling you?",
        ])

    def test_her_last_line_is_whole_while_older_ones_are_cut_short(self):
        older, last = "older " * 100, "word " * 100 + "What does it mean?"
        found = talk([row(1, "assistant", older, personas.MILIM, ago=80), row(2, "assistant", last, personas.MILIM, ago=20)])
        first, second = found.split("\n")
        self.assertLess(len(first), intro.TALK_CHARS + 40)
        self.assertTrue(second.endswith(last))

    def test_a_very_long_last_line_keeps_its_end_where_the_question_is(self):
        found = talk([row(1, "assistant", "word " * 400 + "Shall I start it?", personas.MILIM)])
        self.assertTrue(found.endswith("Shall I start it?"))
        self.assertLess(len(found), intro.TALK_LAST_CHARS + 40)

    def test_the_other_ones_latest_line_is_there_and_named(self):
        found = talk([row(1, "assistant", "Your tea is ready.", personas.MILIM, ago=200),
                      row(2, "assistant", "The build is green again, sir.", personas.DIABLO, ago=30)])
        self.assertIn("Milim, you (3 min ago): Your tea is ready.", found)
        self.assertIn("Diablo (30 s ago): The build is green again, sir.", found)

    def test_her_own_last_line_is_kept_behind_many_others_and_old_talk_is_not(self):
        rows = [row(1, "user", "An old subject.", personas.MILIM, ago=9000),
                row(2, "assistant", "Did you water the plants?", personas.MILIM, ago=2500)]
        rows += [row(n, "user", f"Line {n}.", personas.DIABLO, ago=100 - n) for n in range(3, 20)]
        found = talk(rows).split("\n")
        self.assertEqual(found[0], "Milim, you (41 min ago): Did you water the plants?")
        self.assertEqual(len(found), intro.TALK_LINES + 1)
        self.assertNotIn("An old subject.", "\n".join(found))

    def test_a_quick_line_counts_as_said_and_withdrawn_lines_do_not(self):
        found = talk([row(1, "assistant", "Two eggs.", personas.MILIM, intro="Let me check the fridge."),
                      row(2, "assistant", "Wrong one.", personas.MILIM, superseded_by=9),
                      row(3, "assistant", "It is Paris.", personas.MILIM, intro="It is Paris.")])
        self.assertIn("Let me check the fridge. Two eggs.", found)
        self.assertNotIn("Wrong one.", found)
        self.assertEqual(found.count("It is Paris."), 1)

    def test_a_message_that_went_to_his_phone_was_never_said_here(self):
        found = talk([row(1, "assistant", "Shall I sort the garden log?", personas.DIABLO, ago=60),
                      row(2, "assistant", "The backup is done.", personas.DIABLO, ago=30, pushed=True, kind="restart"),
                      {**row(3, "assistant", "The weekly list is ready.", personas.DIABLO, ago=20), "source": "schedule"},
                      row(4, "assistant", "Have you eaten?", personas.MILIM, ago=10, pushed=False, kind="proactive")],
                     persona=personas.DIABLO)
        self.assertEqual(found.split("\n"), ["Diablo, you (1 min ago): Shall I sort the garden log?",
                                             "Milim (10 s ago): Have you eaten?"])

    def test_of_a_reply_he_stopped_only_what_he_heard_is_kept(self):
        found = talk([row(1, "assistant", "The fern is fine. The fig is dry. Shall I order soil?", personas.MILIM, ago=5,
                          cut_off={"heard": ["The fern is fine."], "cut_in": "The fig is dry.", "at": 1.0})])
        self.assertIn("The fern is fine. The fig is dry. (he stopped you here", found)
        self.assertNotIn("soil", found)

    def test_links_and_markdown_are_left_out(self):
        found = talk([row(1, "assistant", "See **[the page](https://example.com/a?b=c)** now.", personas.MILIM)])
        self.assertTrue(found.endswith(": See the page now."))

    def test_the_prompt_puts_the_conversation_before_his_words(self):
        found = intro.prompt("A cat.", personas.MILIM, nihongo="", talk="Milim, you (9 s ago): What is it?")
        self.assertTrue(found.startswith("The conversation so far:\nMilim, you (9 s ago): What is it?\n\n"))
        self.assertTrue(found.endswith(f"His new words: A cat.\n\n{intro.AT_ONCE}"))
        self.assertTrue(intro.prompt("A cat.", personas.MILIM, nihongo="").startswith("His new words: A cat."))

    def test_the_model_is_handed_the_stored_conversation(self):
        with tempfile.TemporaryDirectory() as tmp:
            db.init(str(Path(tmp) / "diablo.db"))
            db.add_message("voice", "assistant", "What do you call a small cat?", {"persona": personas.MILIM})
            mine = db.add_message("voice", "user", "A kitten.", {"persona": personas.MILIM})
            asked = mock.AsyncMock(return_value="HIS_ANSWER")
            with mock.patch.object(intro, "quick", return_value=mock.Mock(ask=asked)):
                self.assertEqual(asyncio.run(intro.write("A kitten.", personas.MILIM, before=mine)), intro.SILENT)
        sent = asked.call_args.args[0]
        self.assertIn("What do you call a small cat?", sent)
        self.assertEqual(sent.count("A kitten."), 1)

    def test_a_database_that_fails_still_gets_a_line(self):
        asked = mock.AsyncMock(return_value="ORDER: Of course, checking the mail.")
        with mock.patch.object(intro, "quick", return_value=mock.Mock(ask=asked)), \
                mock.patch.object(intro.db, "get_messages", side_effect=RuntimeError("locked")):
            self.assertEqual(asyncio.run(intro.write("Check the mail.", personas.DIABLO)), "Of course, checking the mail.")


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

    def test_a_plain_request_is_pointed_out_and_small_talk_is_not(self):
        for words, asks in (("It is, yes, so please keep that written down.", True), ("Can you read that in German?", True),
                            ("Could you also water the fern?", True), ("I want you to turn it down.", True),
                            ("Remind me to buy a bulb.", True), ("Can you hear me?", False), ("Yes, please.", False),
                            ("Good morning.", False), ("I want you.", False), ("The fern looks fine.", False)):
            with self.subTest(words):
                self.assertEqual(intro.REQUEST in intro.prompt(words, personas.MILIM, nihongo=""), asks)

    def test_an_answer_or_small_talk_is_silent_and_work_gets_its_line(self):
        for written in ("HIS_ANSWER", "CHAT", "HIS_ANSWER.", "**CHAT**", "HIS_ANSWER: Well done!", "CHAT\n\nHe is only tired."):
            self.assertEqual(intro.read(written), intro.SILENT, written)
        self.assertEqual(intro.read("ORDER: Of course, watering reminder for nine."), "Of course, watering reminder for nine.")
        self.assertEqual(intro.read("**LOOKUP:** Let me check the trains."), "Let me check the trains.")
        self.assertEqual(intro.read("PICK: The blue one it is, then."), "The blue one it is, then.")
        self.assertEqual(intro.read("FACT: Tokyo is on the east coast."), "Tokyo is on the east coast.")
        self.assertEqual(intro.read("ORDER: Adding milk to the list. LOOKUP: Let me check the weather."),
                         "Adding milk to the list.")
        self.assertEqual(intro.read("ORDER: Noting the fern's spot.\n\nThe label must come first."), "Noting the fern's spot.")
        self.assertEqual(intro.read("LOOKUP - Let me check that."), "Let me check that.")
        self.assertEqual(intro.read("LOOKUP \u2014 Let me check that."), "Let me check that.")
        for written in ("ORDER: [curious] Checking the build.", "[curious] ORDER: Checking the build."):
            self.assertEqual(intro.read(written), "Checking the build.")
            self.assertEqual(intro.read(written).expressive, "[curious] Checking the build.")
        self.assertEqual(intro.read("ORDER: Sure, asking Alex what he wants for dinner."),
                         "Sure, asking Alex what he wants for dinner.")

    def test_the_models_own_thinking_is_never_said(self):
        for written in ("He wants a reminder, so I will confirm it.", "", "Order in the kitchen it is.", "ORDER:",
                        "ORDER: Let's begin. Hmm, that's a request to start, so I will confirm it.",
                        "ORDER: Turning it up now... wait, I'm sorry, that's not what he asked."):
            self.assertEqual(intro.read(written), "", written)

    def test_a_fact_in_the_answer_window_is_not_given_for_him(self):
        self.assertEqual(intro.read("FACT: It means a small cat.", answering=True), intro.SILENT)
        self.assertEqual(intro.read("PICK: The blue one it is, then.", answering=True), "The blue one it is, then.")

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
            for rule in ("No em dashes or en dashes", "kana or kanji, never romaji", "Answer it outright",
                         "Never say you will check such a question", "never guess", "never state a fact, a number or a result",
                         "twelve words at most", "never think first"):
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
