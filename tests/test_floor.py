"""One conversation floor at the desk: Diablo and Milim take turns (voice/floor.py).

Desk replays a stretch at the desk on a clock of its own: his lines, when each answer lands, and how long every
spoken line takes. The real ears decide who speaks when; nothing is played and no model is asked."""

import threading
import unittest
from unittest import mock

from hub import personas
from voice import burst, ears, floor, timeline

D, M = personas.DIABLO, personas.MILIM
WORD_S = 0.4
STEP = 0.1


class Captions:
    def __init__(self):
        self.heard = []

    def begin(self):
        self.heard = []

    def words_heard(self):
        return [line for line in self.heard if line]


class Desk:
    """lines: log of (when, who, voice, text) for every line that began to play."""

    def __init__(self):
        self.now = 0.0
        self.log, self.windows, self.events = [], [], []
        self.captions = Captions()
        self.speaker = mock.Mock(persona=D, speaking=False, short=False, missed=[], sent=[], lines=[], line="")
        self.group = burst.Burst(clock=lambda: self.now)
        self.jobs = {}
        self.playing = self.count = 0

    def at(self, when, do):
        self.count += 1
        self.events.append((when, self.count, do))
        self.events.sort()

    def asks(self, when, who, name, takes=None, reply="", text="", first=(), asks="", topic="", talk=1.5):
        """He calls who at when and talks; the answer is in takes seconds after his line."""
        self.at(when, ("line", who, name, takes, reply, text or name, first, asks, topic, talk))

    def due(self, kind=None):
        return self.events and self.events[0][0] <= self.now + 1e-6 and (kind is None or self.kind() == kind)

    def kind(self):
        do = self.events[0][2]
        return do[0] if isinstance(do, tuple) else "do"

    def tick(self):
        self.now = round(self.now + STEP, 3)
        while self.due("do"):
            self.events.pop(0)[2]()

    def play(self, mic, speaker, words, cfg, detector, tap, tl=None, marks=(), on_heard=None, on_done=None):
        self.playing += 1
        assert self.playing == 1, "two voices at once"
        voice, who = speaker.persona, ears.speaking_as(tl)
        try:
            for line in (part for each in ([words] if isinstance(words, str) else words) for part in burst.lines_of(each)):
                self.log.append((self.now, who, voice, str(line)))
                on_heard()
                self.captions.heard.append("")
                said = []
                for word in str(line).split():
                    for _ in range(round(WORD_S / STEP)):
                        if self.due("line"):
                            called = self.events[0][2][1]
                            tl.note(cut_off=True, cut_by=called if called != who else None)
                            ears.address(called)
                            return True
                        self.tick()
                    said.append(word)
                    self.captions.heard[-1] = " ".join(said)
            on_done()
            return False
        finally:
            self.playing -= 1

    def line(self, who, name, takes, reply, text, first, asks, topic, talk, window=None):
        tl = timeline.Timeline("wake")
        tl.note(persona=who, text=text, client_id=name)
        self.group.floor.turn(tl)
        ears.address(who)
        ears.CALLED["persona"] = None if window else who
        ears.new_reply()
        for _ in range(round(talk / STEP)):
            self.tick()
        ears.took_line(tl)
        if ears.DISMISS.match(text):
            ears.dismiss({"hub_url": "http://hub"}, self.speaker, tl)
            return
        if takes is None:
            return
        job = self.group.start(lambda say: "", tl, text, run=False)
        self.jobs[name] = job
        for after, words in first:
            self.at(self.now + after, lambda words=words: job["early"].append(words))

        def lands():
            ears.goes_to(tl, who)
            tl.asks, tl.topic = asks, topic
            job["words"] = reply
            self.group.finish(job)

        self.at(self.now + takes, lands)

    def run(self, until, cfg=None):
        cfg = {"hub_url": "http://hub", **(cfg or {})}
        with mock.patch.object(ears, "PENDING", self.group), mock.patch.object(ears, "captions", self.captions), \
                mock.patch.object(ears, "speak_until_named", side_effect=self.play), \
                mock.patch.object(ears, "hubclient") as self.hub, mock.patch.object(ears, "presence") as self.presence, \
                mock.patch.object(ears.httpx, "post") as self.post, mock.patch.object(ears, "tour"), \
                mock.patch.object(ears.phrases, "pick", side_effect=self.bye), mock.patch.object(ears, "set_state"), \
                mock.patch.object(ears, "FOLLOW_S", 0.0), mock.patch.dict(ears.SPEAKER, speaker=self.speaker), \
                mock.patch.object(timeline.Timeline, "save", lambda tl: None):
            self.speaker.play_wav.side_effect = lambda wav: self.log.append((self.now, wav, wav, "Goodbye."))
            while self.now < until:
                if self.due("line"):
                    self.line(*self.events.pop(0)[2][1:])
                elif self.group.has_speech():
                    if ears.say_ready(None, self.speaker, cfg, mock.Mock(), None) is False:
                        self.window(cfg)
                else:
                    self.tick()
        return self

    def window(self, cfg):
        go, length = ears.again(False, cfg)
        if not go:
            return
        started, who = self.now, ears.OPEN_QUESTION["persona"]
        ears.answer_window(length)
        while self.now < started + length:
            if self.due("line"):
                self.windows.append((started, who, "called"))
                return
            if self.due("answer"):
                _, name, takes, reply = self.events.pop(0)[2]
                self.windows.append((started, who, "answered"))
                self.line(ears.ADDRESSED["persona"], name, takes, reply, name, (), "", "", 1.5, window=length)
                return
            self.tick()
        self.windows.append((started, who, "closed"))

    def bye(self, cfg, kind):
        return ("Goodbye.", cfg.get("who"))

    def said(self, who=None):
        return [text for _, each, _, text in self.log if who in (None, each)]

    def when(self, text):
        return next(when for when, _, _, line in self.log if line == text)


class FloorCase(unittest.TestCase):
    def setUp(self):
        self.desk = Desk()
        for cleanup in (ears.REPLIED.clear, ears.new_reply, lambda: ears.asking(""), lambda: ears.answer_window(None),
                        lambda: ears.address(D), lambda: ears.CALLED.update(persona=None),
                        lambda: ears.LAST_LINE.update(text="", who=None)):
            cleanup()
            self.addCleanup(cleanup)
        patcher = mock.patch.object(personas, "voiced", side_effect=lambda cfg, who: {"who": who})
        patcher.start()
        self.addCleanup(patcher.stop)

    def bound(self):
        """Every line went out in the voice of the one whose answer it is."""
        for _, who, voice, text in self.desk.log:
            self.assertEqual(who, voice, text)


class TestTheFourCases(FloorCase):
    def test_a_finished_answer_does_not_wait_for_the_other_one_and_its_question_gets_its_time(self):
        desk = self.desk
        desk.asks(0, D, "plan", 25, "The plan is ready.")
        desk.asks(4, M, "soup", 3, "Tomato soup takes an hour. Shall I put it on the list?")
        desk.run(60)
        self.assertLess(desk.when("Tomato soup takes an hour."), 9.0, "said the moment it was in")
        self.assertEqual([window[1:] for window in desk.windows], [(M, "closed")])
        opened = desk.windows[0][0]
        self.assertGreaterEqual(desk.when("The plan is ready."), opened + ears.QUESTION_FOLLOW_S)
        self.bound()

    def test_sending_one_away_keeps_the_answer_and_the_question_of_the_other(self):
        desk = self.desk
        desk.asks(0, D, "backup", 8, "The backup is done. Shall I delete the old one?")
        desk.asks(3, M, "song", 30, "It is an old waltz.")
        desk.asks(10, M, "never mind", text="Never mind.")
        desk.run(60)
        self.assertEqual(desk.said(M), ["Goodbye."])
        self.assertIn("Shall I delete the old one?", desk.said(D))
        self.assertEqual([window[1] for window in desk.windows], [D])
        self.assertEqual([call.kwargs["json"]["persona"] for call in desk.post.call_args_list], [M])
        desk.presence.clear.assert_called_once_with("reply", M)
        self.bound()

    def test_an_older_answer_waits_while_he_waits_for_the_one_he_called(self):
        desk = self.desk
        desk.asks(0, D, "report", 12, "The report is sent.")
        desk.asks(6, M, "train", 12, "The train leaves at nine.")
        desk.run(60)
        self.assertEqual([who for _, who, _, _ in desk.log], [M, D, D])
        ended = desk.when("The train leaves at nine.") + 5 * WORD_S
        self.assertGreaterEqual(desk.log[1][0], ended + floor.HANDOVER_S - STEP)
        self.assertLess(desk.log[1][0], ended + floor.HANDOVER_S + 0.5)
        self.bound()

    def test_a_long_wait_lets_the_older_answer_in_short_and_about_what(self):
        desk = self.desk
        long = " ".join(f"Shelf number {n} is tidy and labelled now." for n in range(1, 12))
        desk.asks(0, D, "shelves", 10, long, topic="Sorting the book shelves")
        desk.asks(5, M, "trip", 70, "The trip costs ninety.")
        desk.run(120)
        called = 6.5
        self.assertAlmostEqual(desk.log[0][0], called + floor.HOLD_S, delta=0.3)
        self.assertEqual(desk.log[0][3], "On your earlier request: Sorting the book shelves.")
        his = desk.said(D)[1:]
        self.assertEqual(his[-1], ears.REST_IN_CHAT)
        self.assertLessEqual(sum(len(line) + 1 for line in his[:-1]), floor.LATE_CHARS + 1)
        self.assertTrue(long.startswith(" ".join(his[:-1])), "its own words")
        self.assertTrue(desk.jobs["shelves"]["tl"].info["unread"])
        self.assertEqual(desk.said(M), ["The trip costs ninety."])
        self.bound()


class TestTakingTurns(FloorCase):
    def test_answers_that_land_together_go_one_after_the_other_the_one_he_called_last_first(self):
        desk = self.desk
        desk.asks(0, D, "one", 8, "The lamp is fixed.")
        desk.asks(2, M, "two", 6, "The cake is sliced.")
        desk.run(40)
        self.assertEqual([who for _, who, _, _ in desk.log], [M, D, D])
        self.assertEqual(desk.said(D), ["On your earlier request, sir.", "The lamp is fixed."])
        self.assertEqual(desk.said(M), ["The cake is sliced."])
        self.bound()

    def test_calling_the_other_one_over_an_answer_keeps_the_rest_for_later(self):
        desk = self.desk
        desk.asks(0, D, "garden", 5, "The roses need water, and the lawn can wait until Sunday. The shed is locked.")
        desk.asks(10.2, M, "milk", 4, "Two litres.", talk=2)
        desk.run(60)
        before = [text for when, who, _, text in desk.log if who == D and when < 10.3]
        after = [text for when, who, _, text in desk.log if who == D and when > 10.3]
        self.assertEqual(before, ["The roses need water, and the lawn can wait until Sunday."])
        self.assertEqual(after, ["Continuing where we left off.", "and the lawn can wait until Sunday.", "The shed is locked."])
        self.assertLess(desk.when("Two litres."), desk.when("The shed is locked."))
        states = [call.kwargs["state"] for call in desk.hub.report_place.call_args_list if call.kwargs["client_id"] == "garden"]
        self.assertEqual([state for state in states if state], ["cut", "all"])
        heard = desk.hub.report_place.call_args_list[-1].args[1]
        self.assertNotIn("Continuing where we left off.", heard)
        self.bound()

    def test_lines_written_but_not_said_yet_survive_the_cut(self):
        desk = self.desk
        desk.asks(0, D, "garden", 12, "The gate is shut now.", first=((1, "The roses need water."), (1.1, "The lawn can wait."),
                                                                        (1.2, "The shed is locked.")))
        desk.asks(3.5, M, "milk", 3, "Two litres.")
        desk.run(60)
        self.assertEqual(desk.said(D), ["The roses need water.", "Continuing where we left off.", "The roses need water.",
                                        "The lawn can wait.", "The shed is locked.", "The gate is shut now."])
        self.bound()

    def test_the_rest_is_not_said_once_he_talks_to_that_one_again(self):
        desk = self.desk
        desk.asks(0, D, "garden", 5, "The roses need water. The lawn can wait until Sunday. The shed is locked.")
        desk.asks(8.5, M, "milk", 15, "Two litres.")
        desk.asks(14, D, "shed", 3, "Yes, since noon.")
        desk.run(60)
        self.assertNotIn("The shed is locked.", desk.said())
        self.assertIn("Yes, since noon.", desk.said(D))
        self.bound()

    def test_the_rest_is_dropped_after_a_while(self):
        desk = self.desk
        desk.asks(0, D, "garden", 5, "The roses need water. The lawn can wait until Sunday.")
        desk.asks(8.5, M, "film", 300, "It ends well.")
        desk.run(20, {"ears.floor_wait_s": "120"})
        job = desk.jobs["garden"]
        self.assertEqual(desk.group.size(D), 1)
        desk.now = job["cut"] + floor.RESUME_S + 1
        self.assertEqual(desk.group.size(D), 0)
        self.assertEqual(desk.group.take_covered(), [job])

    def test_his_own_name_over_an_answer_drops_the_rest_as_before(self):
        desk = self.desk
        desk.asks(0, D, "garden", 5, "The roses need water. The lawn can wait until Sunday.")
        desk.asks(8.5, D, "time", 3, "It is nine.")
        desk.run(40)
        self.assertEqual(desk.said(), ["The roses need water.", "The lawn can wait until Sunday.", "It is nine."])

    def test_an_answer_landing_mid_reply_changes_nothing_about_the_voice(self):
        desk = self.desk
        desk.asks(0, M, "walk", 9, "Forty minutes. Want the route?")
        desk.asks(3, D, "mail", 4, "Two letters came. One is a bill for the water. Shall I pay it?")
        desk.run(60)
        self.assertGreater(desk.when("Shall I pay it?"), 10.5, "hers landed while he spoke")
        self.assertEqual([window[1] for window in desk.windows], [D, M])
        self.bound()

    def test_the_answer_to_a_question_goes_to_whoever_asked(self):
        desk = self.desk
        desk.asks(0, D, "mail", 14, "One letter is a bill. Shall I pay it?")
        desk.asks(3, M, "walk", 6, "Forty minutes.")
        desk.at(24, ("answer", "Yes, pay it.", 3, "Paid."))
        desk.run(60)
        self.assertEqual([window[1:] for window in desk.windows], [(D, "answered")])
        self.assertEqual(desk.log[-1][1:], (D, D, "Paid."))
        self.bound()

    def test_a_question_he_cut_in_the_middle_still_gets_its_window(self):
        desk = self.desk
        question = "Which lamp shall I fix first? One, the hall lamp. Two, the desk lamp."
        desk.asks(0, D, "lamps", 4, "Both are broken. " + question, asks=question)
        desk.asks(9.5, M, "milk", 3, "Two litres.")
        desk.run(60)
        self.assertEqual(desk.said(D)[-2:], ["One, the hall lamp.", "Two, the desk lamp."])
        self.assertEqual(desk.said(D).count("Which lamp shall I fix first?"), 1)
        self.assertEqual([window[1] for window in desk.windows], [D])

    def test_an_answer_that_lands_under_the_cut_line_keeps_its_question(self):
        desk = self.desk
        desk.asks(0, D, "garden", 4, "The shed is locked. Shall I water them?", asks="Shall I water them?",
                  first=((1, "The roses in the back garden need water before the evening comes."),))
        desk.asks(6.5, M, "milk", 3, "Two litres.")
        desk.run(60)
        self.assertEqual(desk.said(D)[-2:], ["The shed is locked.", "Shall I water them?"])
        self.assertEqual(desk.said(D).count("The shed is locked."), 1)
        self.assertEqual([window[1] for window in desk.windows], [D])
        self.assertFalse(desk.jobs["garden"]["tl"].asks_end)

    def test_a_cut_burst_with_written_lines_is_said_once(self):
        desk = self.desk
        desk.asks(0, D, "oven", 12, "The oven is off now.")
        desk.asks(3, D, "door", 6, "The door of it is shut.", first=((5, "The tray is clean again."),))
        desk.asks(16.2, M, "milk", 3, "Two litres.")
        desk.run(60)
        cut = next(at for at, (when, who, _, _) in enumerate(desk.log) if who == M)
        self.assertEqual(desk.log[cut - 1][3], "The tray is clean again.", "he cut the newest answer")
        after = [text for _, who, _, text in desk.log[cut:] if who == D]
        for line in ("The tray is clean again.", "The door of it is shut.", "The oven is off now."):
            self.assertEqual(after.count(line), 1, after)

    def test_a_cut_answer_that_takes_long_is_still_said_when_it_lands(self):
        desk = self.desk
        desk.asks(0, D, "garden", 230, "The whole garden is done.", first=((1, "The roses in the back need water."),))
        desk.asks(4, M, "milk", 3, "Two litres.")
        desk.run(260)
        self.assertEqual(desk.said(D)[-1], "The whole garden is done.")

    def test_what_is_written_after_the_cut_survives_his_next_line_to_the_same_one(self):
        desk = self.desk
        desk.asks(0, D, "garden", 30, "The whole garden is done.",
                  first=((1, "The roses in the back need water."), (8, "The lawn is cut.")))
        desk.asks(4, M, "milk", 20, "Two litres.")
        desk.asks(12, D, "time", 3, "It is nine.")
        desk.run(90)
        self.assertEqual(desk.said(D).count("The roses in the back need water."), 1)
        self.assertIn("The lawn is cut.", desk.said(D))
        self.assertIn("The whole garden is done.", desk.said(D))
        states = [call.kwargs["state"] for call in desk.hub.report_place.call_args_list if call.kwargs["client_id"] == "garden"]
        self.assertEqual(states[-1], "part", "he never heard all of it")

    def test_a_late_answer_keeps_its_question_wherever_it_stands(self):
        desk = self.desk
        long = " ".join(f"Shelf number {n} of the shed has been empty since spring." for n in range(1, 7))
        desk.asks(0, D, "shed", 10, f"{long} Shall I clear the shed? It frees two shelves.")
        desk.asks(4, M, "milk", 3, "Two litres.")
        desk.run(60)
        self.assertEqual(desk.said(D)[-2:], [ears.REST_IN_CHAT, "Shall I clear the shed?"])
        self.assertEqual([window[1] for window in desk.windows], [D])

    def test_a_late_answer_leaves_out_that_it_was_starting(self):
        desk = self.desk
        desk.asks(0, D, "logs", 8, "The logs are clean.", first=((3, "On it, checking the logs now."),))
        desk.at(1.6, lambda: desk.jobs["logs"]["tl"].note(intro="On it, checking the logs now."))
        desk.asks(2, M, "milk", 3, "Two litres.")
        desk.run(40)
        self.assertEqual(desk.said(D), ["On your earlier request, sir.", "The logs are clean."])

    def test_a_cut_in_the_line_that_leads_up_to_an_answer_is_no_part_of_it(self):
        desk = self.desk
        desk.asks(0, D, "shelves", 8, "The roses need water. The shed is locked.", topic="Sorting the big garden shelves")
        desk.asks(2, M, "milk", 3, "Two litres.")
        desk.asks(10.5, M, "film", 3, "It ends well.")
        desk.run(60)
        lead = "On your earlier request: Sorting the big garden shelves."
        self.assertEqual(desk.said(D), [lead, lead, "The roses need water.", "The shed is locked."])
        heard = [call.args[1] for call in desk.hub.report_place.call_args_list if call.kwargs["client_id"] == "shelves"][-1]
        self.assertEqual(heard, ["The roses need water.", "The shed is locked."])

    def test_be_quiet_drops_what_he_had_just_cut_off_too(self):
        for words, left in (("Stop talking.", 0), ("Never mind.", 1)):
            with self.subTest(words):
                desk = self.desk = Desk()
                desk.asks(0, D, "garden", 5, "The roses need water. The lawn can wait until Sunday.")
                desk.asks(8.5, M, words, text=words)
                desk.run(40)
                self.assertEqual(desk.said(D).count("The lawn can wait until Sunday."), 1 + left)

    def test_both_are_sent_away_when_he_names_both(self):
        desk = self.desk
        desk.asks(0, D, "one", 20, "The lamp is fixed.")
        desk.asks(2, M, "two", 20, "The cake is sliced.")
        desk.asks(6, M, "bye", text="That's all, thanks Diablo, thanks Milim.")
        desk.run(60)
        self.assertEqual(desk.said(), ["Goodbye."])


class TestOneOfThemAlone(FloorCase):
    def test_a_lone_answer_and_a_burst_are_said_as_before(self):
        for who in (D, M):
            with self.subTest(who):
                desk = self.desk = Desk()
                desk.asks(0, who, "a", 5, "The lamp is fixed.", first=((1, "Looking at it."),))
                desk.asks(20, who, "b", 9, "The oven is off.")
                desk.asks(23, who, "c", 3, "The door is shut.")
                desk.run(60)
                self.assertEqual(desk.said(), ["Looking at it.", "The lamp is fixed.", "The door is shut.", "The oven is off."])
                self.assertAlmostEqual(desk.when("Looking at it."), 2.5, delta=0.2)
                self.assertAlmostEqual(desk.when("The lamp is fixed."), 6.5, delta=0.2)
                self.assertAlmostEqual(desk.when("The door is shut."), 30.5 + burst.QUIET_S, delta=0.2)
                self.bound()


class TestRest(unittest.TestCase):
    def test_no_clause_he_heard_whole_comes_twice(self):
        lines = ["The roses need water, and the lawn can wait.", "The shed is locked."]
        for heard, want in (
                ([], lines),
                (["The roses need"], lines),
                (["The roses need water, and"], ["and the lawn can wait.", "The shed is locked."]),
                (["The roses need water, and the lawn can wait.", "The"], ["The shed is locked."]),
                (["The roses need water, and the lawn can wait."], ["The shed is locked."]),
                (["The roses need water, and the lawn can wait.", "The shed is locked."], [])):
            self.assertEqual(floor.rest_of(lines, heard), want, heard)

    def test_a_word_or_two_left_is_nothing_to_come_back_for(self):
        self.assertEqual(floor.rest_of(["The roses need water, right now."], ["The roses need water, right"]), [])

    def test_a_question_he_was_stopped_in_is_asked_again_whole(self):
        line = "Shall I stop the lamps now, or the fans?"
        self.assertEqual(floor.rest_of([line, "It takes a minute."], ["Shall I stop the lamps now,"]), [line, "It takes a minute."])
        self.assertEqual(floor.rest_of([line, "It takes a minute."], [line]), ["It takes a minute."])

    def test_only_a_title_that_says_something_is_a_topic(self):
        self.assertEqual(floor.topic("Sorting the book shelves."), "Sorting the book shelves")
        for title in ("Huh", "", None, "One two three four five six seven eight", "First. Then more"):
            self.assertEqual(floor.topic(title), "", title)

    def test_the_lead_lines_are_one_plain_sentence(self):
        for who in personas.PERSONAS:
            for kind in ("late", "resume"):
                for about in ("", "Sorting the book shelves"):
                    line = floor.lead(who, kind, about)
                    self.assertTrue(line.endswith("."))
                    self.assertTrue(line.isascii() and not set(line) & set("!?"), line)

    def test_the_wait_comes_from_the_settings(self):
        self.assertEqual(floor.wait_s({}), floor.HOLD_S)
        self.assertEqual(floor.wait_s({"ears.floor_wait_s": "35"}), 35.0)
        self.assertEqual(floor.wait_s({"ears.floor_wait_s": "soon"}), floor.HOLD_S)


class TestBinding(unittest.TestCase):
    def setUp(self):
        self.group = burst.Burst()
        for patcher in (mock.patch.object(ears, "PENDING", self.group), mock.patch.dict(ears.SPEAKER, speaker=mock.Mock(persona=D)),
                        mock.patch.object(ears, "show_persona")):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(ears.ADDRESSED.update, persona=D)

    def turn(self, who):
        tl = timeline.Timeline()
        tl.note(persona=who)
        self.group.floor.turn(tl)
        return tl

    def test_an_answer_never_takes_the_voice_from_the_one_speaking(self):
        tl = self.turn(D)
        self.group.floor.begin(D)
        ears.goes_to(tl, M)
        self.assertEqual((tl.info["persona"], ears.SPEAKER["speaker"].persona, ears.ADDRESSED["persona"]), (M, D, M))

    def test_a_line_handed_over_shows_only_what_its_own_one_feels(self):
        read, shown = [], []
        with mock.patch.object(ears.feelings, "soon", read.append), \
                mock.patch.object(ears.feelings, "react", side_effect=lambda text, ask, persona: f"{persona}'s"), \
                mock.patch.object(ears, "_set_state", side_effect=lambda state, **extra: shown.append(extra["feeling"])), \
                mock.patch.object(ears, "_last_state", "thinking"), \
                mock.patch.dict(ears.STICKY, feeling={"feeling": "sad", "persona": D, "at": 1e12, "why": "heard"}):
            tl = self.turn(D)
            tl.note(text="What is for dinner?")
            ears.hears(tl)
            ears.goes_to(tl, M)
            for work in read:
                work()
        self.assertEqual([(felt["feeling"], felt["persona"]) for felt in shown], [(f"{M}'s", M)])

    def test_an_older_answer_never_changes_who_he_is_talking_to(self):
        old = self.turn(D)
        self.turn(D)
        ears.goes_to(old, M)
        self.assertEqual((old.info["persona"], ears.SPEAKER["speaker"].persona, ears.ADDRESSED["persona"]), (M, D, D))

    def test_the_speaker_says_a_whole_reply_in_the_voice_it_began_in(self):
        from voice import tts

        made, gate = [], threading.Event()

        class Quiet(tts.Speaker):
            def fetch_face(self, text, cfg, eyes_wait=0.0, made_ready=True):
                made.append((text, self.persona))
                return b"", None

        speaker = Quiet({}, mock.Mock(), spawn=lambda path: None, gap=lambda: 0.0)

        def lines():
            yield "First."
            speaker.persona = M
            gate.set()
            yield "Second."

        with mock.patch("voice.state.is_deaf", return_value=False), mock.patch.object(speaker, "prime"):
            speaker.say_stream(lines(), {})
        self.assertTrue(gate.is_set())
        self.assertEqual(made, [("First.", D), ("Second.", D)])


if __name__ == "__main__":
    unittest.main()
