import threading
import time
import unittest
from unittest import mock

from voice import burst, ears, timeline


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def said(parts):
    return [" ".join(part["lines"]) for part in parts]


class BurstCase(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.group = burst.Burst(clock=self.clock)

    def start(self, heard):
        return self.group.start(lambda say: "", None, heard, run=False)

    def finish(self, job, words):
        job["words"] = words
        self.group.finish(job)

    def ready(self):
        return self.group.has_speech()


class TestLoneTurn(BurstCase):
    def test_a_lone_answer_is_spoken_the_moment_it_is_in(self):
        job = self.start("what time is it")
        self.assertFalse(self.ready())
        self.finish(job, "Nine.")
        self.assertTrue(self.ready())
        self.assertEqual(self.group.take(), ([job], None))

    def test_a_lone_turn_says_its_first_line_while_it_works(self):
        job = self.start("launch it")
        job["early"].append("On it.")
        self.assertTrue(self.group.has_speech())
        self.assertEqual(self.group.take_early(), [(job, ["On it."])])
        self.assertFalse(self.group.has_speech())


class TestExpectedLine(unittest.TestCase):
    def test_an_announced_first_line_keeps_the_turn_in_front_until_it_comes(self):
        group = burst.Burst()
        came = threading.Event()

        def work(say):
            say.expect(1.0)
            time.sleep(0.4)
            say("Of course, checking it.")
            came.wait(2)
            return "Done."

        job = group.start(work, None, "check it")
        started = time.monotonic()
        settled = group.settle(job, 0.1, 0.05)
        self.assertGreater(time.monotonic() - started, 0.3, "the short wait stretched to the announced line")
        self.assertFalse(settled)
        self.assertEqual(job["early"], ["Of course, checking it."])
        came.set()

    def test_without_an_announcement_the_wait_stays_short(self):
        group = burst.Burst()
        came = threading.Event()
        job = group.start(lambda say: came.wait(2) and "Done.", None, "check it")
        started = time.monotonic()
        self.assertFalse(group.settle(job, 0.1, 0.05))
        self.assertLess(time.monotonic() - started, 0.3)
        came.set()


class TestRapidTurns(BurstCase):
    def test_five_rapid_turns_are_answered_after_the_last(self):
        jobs = [self.start(name) for name in "ABCDE"]
        for name, job in zip("ABCD", jobs):
            self.finish(job, f"Reply {name}.")
            self.clock.now += 5
            self.assertFalse(self.ready(), name)
        self.assertEqual(self.group.take(), ([], None))
        self.finish(jobs[-1], "Reply E.")
        self.assertFalse(self.ready())
        self.clock.now += burst.QUIET_S - 0.1
        self.assertFalse(self.ready())
        self.clock.now += 0.2
        self.assertTrue(self.ready())
        taken, parts = self.group.take()
        self.assertEqual(taken, jobs)
        self.assertEqual(said(parts), [f"Reply {n}." for n in "EDCBA"])
        self.assertTrue(all(part["all"] for part in parts))
        self.assertEqual(self.group.take(), ([], None))
        self.assertEqual(self.group.size(), 0)

    def test_answers_landing_out_of_order_wait_for_every_one(self):
        a, b = self.start("A"), self.start("B")
        self.finish(b, "Reply B.")
        self.clock.now += burst.STRAGGLE_S - 1
        self.assertFalse(self.ready())
        self.finish(a, "Reply A.")
        self.clock.now += burst.QUIET_S
        self.assertTrue(self.ready())
        self.assertEqual(self.group.take()[0], [a, b])

    def test_a_turn_that_joins_never_answers_inline(self):
        a = self.start("A")
        self.assertTrue(self.group.alone(a))
        b = self.start("B")
        self.assertFalse(self.group.alone(b))
        self.finish(a, "Reply A.")
        self.finish(b, "Reply B.")
        self.assertFalse(self.group.alone(b))

    def test_an_unsaid_answer_holds_the_next_turn_too(self):
        a = self.start("A")
        self.finish(a, "Reply A.")
        b = self.start("B")
        self.assertFalse(self.group.alone(b))
        self.finish(b, "Reply B.")
        self.clock.now += burst.QUIET_S
        self.assertTrue(self.ready())
        self.assertEqual(self.group.take()[0], [a, b])

    def test_first_lines_stop_once_a_second_turn_joins(self):
        a = self.start("A")
        a["early"].append("On it.")
        self.start("B")
        self.assertEqual(self.group.take_early(), [])
        self.assertFalse(self.group.has_speech())

    def test_unsaid_first_lines_go_with_the_answer(self):
        a, b = self.start("A"), self.start("B")
        a["early"].append("Launching the build.")
        self.finish(a, "It passed.")
        self.finish(b, "Lights off.")
        self.clock.now += burst.QUIET_S
        self.assertTrue(self.ready())
        self.assertEqual(said(self.group.take()[1]), ["Lights off.", "Launching the build. It passed."])

    def test_a_turn_in_the_quiet_after_the_answers_joins_them(self):
        a, b = self.start("A"), self.start("B")
        self.finish(a, "Reply A.")
        self.finish(b, "Reply B.")
        self.assertFalse(self.ready())
        c = self.start("C")
        self.clock.now += burst.QUIET_S
        self.assertFalse(self.ready())
        self.finish(c, "Reply C.")
        self.clock.now += burst.QUIET_S
        taken, parts = self.group.take()
        self.assertEqual(taken, [a, b, c])
        self.assertEqual(said(parts), ["Reply C.", "Reply B.", "Reply A."])

    def test_a_straggler_is_left_behind_and_speaks_alone_later(self):
        a, b = self.start("A"), self.start("B")
        self.finish(b, "Reply B.")
        self.clock.now += burst.QUIET_S
        self.assertFalse(self.ready())
        self.clock.now += burst.STRAGGLE_S
        self.assertTrue(self.ready())
        self.assertEqual(self.group.take(), ([b], None))
        self.assertEqual(self.group.thinking(), 1)
        self.finish(a, "Reply A.")
        self.assertTrue(self.ready())
        self.assertEqual(self.group.take(), ([a], None))

    def test_a_quick_turn_behind_a_slow_one_speaks_after_the_straggle_wait(self):
        a, b = self.start("A"), self.start("B")
        self.clock.now += 1
        self.finish(b, "Reply B.")
        self.clock.now += burst.STRAGGLE_S - 0.1
        self.assertFalse(self.ready())
        self.clock.now += 0.2
        self.assertTrue(self.ready())
        self.assertEqual(self.group.take()[0], [b])
        self.assertEqual(self.group.thinking(), 1)

    def test_a_slow_newest_turn_does_not_hold_the_earlier_answers(self):
        x = self.start("X")
        self.finish(x, "Reply X.")
        self.clock.now += 1
        self.start("Y")
        self.clock.now += burst.STRAGGLE_S
        self.assertTrue(self.ready())
        self.assertEqual(self.group.take()[0], [x])

    def test_a_left_behind_turn_never_says_its_first_line_late(self):
        a, b = self.start("A"), self.start("B")
        a["early"].append("On it.")
        self.finish(b, "Reply B.")
        self.clock.now += burst.STRAGGLE_S
        self.assertTrue(self.ready())
        self.group.take()
        self.assertEqual(self.group.take_early(), [])
        self.assertFalse(self.group.has_speech())
        self.finish(a, "Reply A.")
        self.assertEqual(self.group.take(), ([a], None))
        self.assertEqual(burst.answer_of(a), "On it. Reply A.")

    def test_never_mind_drops_a_burst_waiting_to_be_said(self):
        a, b = self.start("A"), self.start("B")
        self.finish(a, "Reply A.")
        self.finish(b, "Reply B.")
        self.assertEqual(self.group.drop_all(), [a, b])
        self.clock.now += 10
        self.assertFalse(self.ready())
        self.assertEqual(self.group.size(), 0)

    def test_the_quiet_window_comes_from_the_settings(self):
        self.assertEqual(burst.quiet_s({}), burst.QUIET_S)
        self.assertEqual(burst.quiet_s({"ears.burst_quiet_s": "3.5"}), 3.5)
        self.assertEqual(burst.quiet_s({"ears.burst_quiet_s": "nonsense"}), burst.QUIET_S)
        self.assertEqual(burst.quiet_s({"ears.burst_quiet_s": 99}), 15.0)
        self.assertEqual(burst.quiet_s({"ears.burst_quiet_s": 0}), 0.0)


class TestPlan(unittest.TestCase):
    def plan(self, *replies, whole=False):
        jobs = [{"tl": None, "early": [], "words": words} for words in replies]
        return jobs, burst.plan(jobs, whole)

    def test_the_newest_comes_first_and_every_answer_keeps_its_own_words(self):
        jobs, parts = self.plan("The build passed. All 40 tests are green.", "The lights are off.")
        self.assertEqual(said(parts), ["The lights are off.", "The build passed. All 40 tests are green."])
        self.assertEqual([part["job"] for part in parts], jobs[::-1])

    def test_a_repeated_answer_is_said_once_for_both(self):
        jobs, parts = self.plan("Centered.", "", "Centered.")
        self.assertEqual(said(parts), ["Centered."])
        self.assertEqual((parts[0]["job"], parts[0]["same"]), (jobs[2], [jobs[0]]))

    def test_the_newest_is_whole_and_the_earlier_ones_share_the_room(self):
        newest = " ".join(f"Option {n} is a fine pick." for n in range(1, 80))
        long = " ".join(f"Step {n} went well." for n in range(1, 80)) + " Shall I go on?"
        _, parts = self.plan("The oven is off.", long, newest)
        self.assertEqual(said(parts)[0], newest)
        self.assertTrue(said(parts)[1].startswith("Step 1 went well. Step 2"))
        self.assertTrue(said(parts)[1].endswith("Shall I go on?"))
        self.assertLess(len(said(parts)[1]), burst.EARLIER_CHARS + 40)
        self.assertEqual([part["all"] for part in parts], [True, False, False])
        self.assertEqual(parts[2]["lines"], [])

    def test_an_earlier_japanese_paragraph_stops_at_a_sentence_too(self):
        paragraph = "今日は朝から空が青くて、庭の花がきれいです。" * 60
        _, parts = self.plan(paragraph, "Done.")
        self.assertFalse(parts[1]["all"])
        self.assertTrue(said(parts)[1].endswith("です。"))
        self.assertLessEqual(len(said(parts)[1]), burst.EARLIER_CHARS)
        self.assertEqual(said(self.plan(paragraph, "Done.", whole=True)[1])[1], paragraph)

    def test_an_answer_that_opens_with_a_number_keeps_it(self):
        self.assertEqual(said(self.plan("The oven is off.", "42. Anything else?")[1])[0], "42. Anything else?")

    def test_whole_leaves_nothing_out(self):
        long = " ".join(f"Step {n} went well." for n in range(1, 80))
        _, parts = self.plan("The oven is off.", long, "Done.", whole=True)
        self.assertEqual(said(parts), ["Done.", long, "The oven is off."])
        self.assertTrue(all(part["all"] for part in parts))

    def test_a_line_that_only_said_it_was_starting_is_not_said_once_it_is_done(self):
        tl = timeline.Timeline()
        tl.note(intro="Looking into it now.")
        job = {"tl": tl, "early": ["Looking into it now."], "words": "The oven is off."}
        self.assertEqual(said(burst.plan([job, {"tl": None, "early": [], "words": "Done."}])), ["Done.", "The oven is off."])
        self.assertEqual(burst.answer_of(job), "Looking into it now. The oven is off.")


class TestEarsSayEveryAnswer(unittest.TestCase):
    """Five turns, each slower than INLINE_WAIT_S, through the real answer_or_background and
    say_ready: every answer said as a reply of its own, after the last one is in."""

    def burst(self, replies, cut_on=None, persona=None):
        clock, self.voices = Clock(), []
        group = burst.Burst(clock=clock)
        gates = {name: threading.Event() for name in replies}
        told, saved = [], []

        def speak(mic, speaker, words, cfg, detector, tap, tl=None, first=False):
            told.append((words, tl.info.get("who"), ears.MORE["on"]))
            self.voices.append(tl.info.get("persona"))
            return tl.info.get("who") == cut_on

        with mock.patch.object(ears, "PENDING", group), mock.patch.object(ears, "INLINE_WAIT_S", 0.05), \
                mock.patch.object(ears, "say_answer", side_effect=speak), mock.patch.object(ears, "hubclient") as hub, \
                mock.patch.object(ears, "thinking_changed"), mock.patch.object(ears, "feedback"), \
                mock.patch.object(timeline.Timeline, "save", lambda tl: saved.append(tl)):
            jobs = []
            for name in replies:
                def work(say, name=name):
                    if name == "A":
                        say("On it.")
                    gates[name].wait(2)
                    return replies[name]
                tl = timeline.Timeline()
                tl.note(who=name, client_id=f"ears-{name}", **({"persona": persona} if persona else {}))
                self.assertIsNone(ears.answer_or_background(work, tl, f"order {name}"))
                jobs.append(group.jobs[-1])
                clock.now += 1
            for job, name in zip(jobs, replies):
                self.assertEqual(told, [])
                gates[name].set()
                job["done"].wait(2)
                self.assertFalse(ears.say_ready(None, None, {}, None, None))
            clock.now += burst.QUIET_S
            cut = ears.say_ready(None, None, {}, None, None)
        self.assertEqual(len(saved), len(replies))
        self.assertFalse(ears.MORE["on"])
        return told, cut, hub

    def test_rapid_turns_through_the_ears(self):
        told, cut, _ = self.burst({name: f"Reply {name}." for name in "ABCDE"})
        self.assertFalse(cut)
        self.assertEqual(told, [("Reply E.", "E", True), ("Reply D.", "D", True), ("Reply C.", "C", True),
                                ("Reply B.", "B", True), (["On it.", "Reply A."], "A", False)])

    def test_his_name_drops_the_answers_behind_the_one_he_stopped(self):
        told, cut, hub = self.burst({name: f"Reply {name}." for name in "ABC"}, cut_on="B")
        self.assertTrue(cut)
        self.assertEqual([who for _, who, _ in told], ["C", "B"])
        hub.report_cut.assert_called_once_with({}, "ears-A", [], "")
        self.assertEqual(hub.report_place.call_args.kwargs["state"], "none")

    def test_what_did_not_fit_is_said_to_be_in_the_chat(self):
        long = " ".join(f"Step {n} went well." for n in range(80)) + " Shall I go on?"
        told, _, hub = self.burst({"A": "The oven is off.", "B": long, "C": "Done."}, persona="milim")
        self.assertEqual(self.voices, ["milim"] * 3)
        self.assertEqual([who for _, who, _ in told], ["C", "B", None])
        self.assertEqual(told[1][0][-1], "Shall I go on?")
        self.assertEqual(told[-1], (ears.REST_IN_CHAT, None, False))
        self.assertEqual((hub.report_place.call_args.kwargs["client_id"], hub.report_place.call_args.kwargs["state"]), ("ears-A", "none"))

    def test_a_quick_lone_turn_still_answers_inline(self):
        group = burst.Burst()
        with mock.patch.object(ears, "PENDING", group), mock.patch.object(ears, "INLINE_WAIT_S", 0.5):
            self.assertEqual(ears.answer_or_background(lambda say: "Nine.", timeline.Timeline(), "time"), "Nine.")
        self.assertEqual(group.size(), 0)

    def test_a_quick_turn_behind_an_unsaid_one_joins_it(self):
        group = burst.Burst()
        gate = threading.Event()
        with mock.patch.object(ears, "PENDING", group), mock.patch.object(ears, "INLINE_WAIT_S", 0.05), \
                mock.patch.object(ears, "thinking_changed"), mock.patch.object(ears, "feedback"):
            self.assertIsNone(ears.answer_or_background(lambda say: gate.wait(2) and "Slow.", timeline.Timeline(), "A"))
            self.assertIsNone(ears.answer_or_background(lambda say: "Quick.", timeline.Timeline(), "B"))
        gate.set()
        self.assertEqual(group.size(), 2)

    def test_never_mind_cancels_a_burst_whose_answers_are_all_in(self):
        clock = Clock()
        group = burst.Burst(clock=clock)
        for name in "AB":
            job = group.start(lambda say: "", None, name, run=False)
            group.finish(job)
        group.has_speech()
        with mock.patch.object(ears, "PENDING", group), \
                mock.patch.object(ears, "cancel_thinking", wraps=lambda cfg, who=None: len(group.drop_all(who))) as cancel, \
                mock.patch.object(ears, "thinking_changed"), mock.patch.object(ears, "feedback"):
            words = ears.local_line(None, mock.Mock(get=mock.Mock(return_value={})), None, "Never mind.",
                                    timeline.Timeline())
        self.assertEqual(words, "")
        cancel.assert_called_once()
        self.assertEqual(group.size(), 0)


if __name__ == "__main__":
    unittest.main()
