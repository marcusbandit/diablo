"""Japanese practice at the desk (voice/practice.py): when his turn ends, what goes to the hub, and an
answer that starts before the question is over."""

import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import answers
from hub.parts.practice import practice_words
from voice import ears, presence, practice, timeline, tts

BLOCK = np.zeros(1280, dtype=np.float32)


def question(line="天気", kind=answers.MEAN, **more):
    source = practice_words.BY_LINE[line]
    accept = source["accept"] if kind == answers.MEAN else [source["line"], source["reading"]]
    return {"id": "q1", "kind": kind, "line": line, "reading": source["reading"], "meaning": source["meaning"], "accept": accept,
            "status": "asking", "question": f"{line}?", "persona": "milim", "ahead": ["Yes!", "駅?"], "right": 1, "missed": 0, **more}


def reply(item, *say, **more):
    return {"backend": "coach", "coach": item, "say_parts": list(say), **more}


class EndsCase(unittest.TestCase):
    def test_a_clear_answer_ends_at_once(self):
        item = question()
        for text in ("Weather.", "tenki, weather", "I don't know.", "stop"):
            self.assertTrue(practice.ends(item, 0.35, text), text)
            self.assertIsNotNone(practice.settled(item, text), text)

    def test_the_line_said_to_himself_keeps_the_mic_open(self):
        item = question()
        for text, wait in (("天気", practice.ECHO_S), ("tenki tenki", practice.ECHO_S), ("um", practice.THINKING_S), ("", practice.THINKING_S)):
            self.assertIsNone(practice.settled(item, text), text)
            self.assertFalse(practice.ends(item, wait - 0.5, text), text)
            self.assertTrue(practice.ends(item, wait, text), text)

    def test_a_question_after_an_answer_may_be_finished(self):
        item, text = question("犬", answers.SAY_AFTER), "イヌ Also, is that the"
        self.assertIsNone(practice.settled(item, text))
        self.assertFalse(practice.ends(item, 1.6, text))
        self.assertTrue(practice.ends(item, 1.6, "イヌ Also, is that the kanji for a dog?"))

    def test_an_unsettled_answer_waits_a_little_and_a_half_sentence_longer(self):
        item = question()
        self.assertFalse(practice.ends(item, 1.0, "the blue bus."))
        self.assertTrue(practice.ends(item, 1.6, "the blue bus."))
        self.assertFalse(practice.ends(item, 1.6, "it is the"))

    def test_a_guess_may_follow_a_no(self):
        item = question(if_known=True)
        for text in ("No.", "I don't know"):
            self.assertIsNone(practice.settled(item, text), text)
            self.assertFalse(practice.ends(item, practice.CLOSE_S - 0.2, text), text)
            self.assertTrue(practice.ends(item, practice.CLOSE_S, text), text)
        self.assertEqual(practice.settled(item, "No, maybe weather"), answers.RIGHT)
        self.assertEqual(practice.settled(item, "Just tell me"), answers.GIVE_UP)

    def test_thank_you_is_an_answer_here_and_not_noise(self):
        self.assertEqual(practice.settled(question("ありがとう"), "Thank you."), answers.RIGHT)

    def test_his_japanese_ends_the_turn_when_japanese_was_asked_for(self):
        item = question("駅", answers.SAY)
        self.assertTrue(practice.speaking(item))
        self.assertEqual(practice.settled(item, "えき"), answers.RIGHT)
        self.assertFalse(practice.speaking(question()))


class Desk:
    def __init__(self, hears, cut_at=None, answers_back=()):
        self.hears, self.back, self.cut_at = list(hears), list(answers_back), cut_at
        self.said, self.sent, self.silences, self.shown, self.ready, self.on = [], [], [], [], [], True
        self.others = []

    def may(self):
        return self.on

    def other(self, item):
        return bool(self.others and self.others.pop(0))

    def prepare(self, item):
        self.ready.append(item["ahead"])

    def show(self, item, was):
        self.shown.append((item or {}).get("line"))

    def say(self, lines, item):
        self.said.append(" ".join(lines))
        return self.cut_at == len(self.said)

    def listen(self, item):
        heard = self.hears.pop(0)
        return heard if isinstance(heard, practice.Answer) else practice.Answer(heard)

    def send(self, item, heard):
        self.sent.append(heard.text)
        return self.next()

    def silence(self, item, spoke=False):
        self.silences.append(spoke)
        self.next()

    def next(self):
        found = self.back.pop(0) if self.back else None
        if found is None:
            return False
        practice.keep(found)
        return True


class RunCase(unittest.TestCase):
    def setUp(self):
        practice.WAITING.found = practice.WAITING.item = None

    def run_desk(self, desk, first):
        practice.keep(first)
        return practice.run(desk)

    def test_it_goes_on_from_question_to_question_until_it_is_over(self):
        desk = Desk(["weather", "stop"], answers_back=[reply(question("駅"), "Yes!", "駅?"), reply(None, "All 1 right.")])
        self.assertFalse(self.run_desk(desk, reply(question(), "天気?")))
        self.assertEqual(desk.said, ["天気?", "Yes! 駅?", "All 1 right."])
        self.assertEqual(desk.sent, ["weather", "stop"])
        self.assertIsNone(desk.shown[-1])
        self.assertFalse(practice.WAITING.running)

    def test_the_other_ones_answer_goes_between_two_questions(self):
        desk = Desk(["weather", "station"], answers_back=[reply(question("駅"), "Yes!", "駅?"), reply(None, "All right.")])
        desk.others = [True, False]
        self.assertFalse(self.run_desk(desk, reply(question(), "天気?")))
        self.assertEqual(desk.said, ["天気?"])
        self.assertTrue(practice.waiting())
        self.assertFalse(practice.run(desk))
        self.assertEqual(desk.said, ["天気?", "Yes! 駅?", "All right."])

    def test_every_line_is_sent_and_only_no_words_are_silence(self):
        for heard in ("tenki", "let me think", "um"):
            desk = Desk([heard], answers_back=[reply(None, "Right.")])
            self.run_desk(desk, reply(question(), "天気?"))
            self.assertEqual((desk.sent, desk.silences, desk.said), ([heard], [], ["天気?", "Right."]))
        for heard, spoke in (("", True), (practice.Answer(why="failed"), True), (practice.Answer(why="silence"), False)):
            desk = Desk([heard], answers_back=[reply(None)])
            self.run_desk(desk, reply(question(), "天気?"))
            self.assertEqual((desk.sent, desk.silences), ([], [spoke]))

    def test_silence_is_told_and_a_paused_practice_lets_go(self):
        desk = Desk([practice.Answer(why="silence")], answers_back=[reply(dict(question(), status="paused"))])
        self.assertFalse(self.run_desk(desk, reply(question(), "天気?")))
        self.assertEqual((desk.silences, desk.said), ([False], ["天気?"]))

    def test_his_name_over_the_question_gives_a_turn(self):
        self.assertTrue(self.run_desk(Desk([], cut_at=1), reply(question(), "天気?")))

    def test_the_question_waits_for_the_turn_his_name_opened(self):
        self.run_desk(Desk([], cut_at=1), reply(question(), "天気?"))
        self.assertEqual(practice.WAITING.take()["say"], ["天気?"])

    def test_his_name_over_a_reply_in_practice_gives_a_turn(self):
        desk = Desk(["what time is it"])
        with mock.patch.object(desk, "send", return_value=practice.CUT):
            self.assertTrue(self.run_desk(desk, reply(question(), "天気?")))

    def test_a_reply_that_asks_something_leaves_practice_for_his_answer(self):
        asks = dict(reply(question("駅"), "駅?"), backend="claude", later=True)
        desk = Desk(["open a new thread"], answers_back=[asks])
        self.assertFalse(self.run_desk(desk, reply(question(), "天気?")))
        self.assertEqual(desk.said, ["天気?"])
        self.assertTrue(practice.WAITING.later())

    def test_ears_turned_off_end_it_at_once(self):
        desk = Desk(["weather"])
        desk.on = False
        self.assertFalse(self.run_desk(desk, reply(question(), "天気?")))
        self.assertEqual((desk.said, desk.sent, practice.waiting()), ([], [], False))
        self.assertFalse(self.run_desk(Desk([practice.Answer(why="off")]), reply(question(), "天気?")))
        self.assertFalse(practice.waiting())

    def test_a_ready_answer_of_the_main_conversation_goes_first(self):
        desk = Desk([practice.Answer(why="other")])
        self.assertFalse(self.run_desk(desk, reply(question(), "天気?")))
        self.assertEqual((desk.sent, desk.silences), ([], []))
        self.assertEqual(practice.WAITING.take()["say"], ["天気?"])

    def test_the_answer_a_question_came_with_is_said_before_it(self):
        practice.keep(reply(question(), "天気?"))
        self.assertTrue(practice.waiting())
        self.assertFalse(practice.waiting(busy=True))
        practice.WAITING.kept_at -= practice.WAITING.SETTLE_S
        self.assertTrue(practice.waiting(busy=True))

    def test_someone_else_talking_is_not_an_answer(self):
        desk = Desk([practice.Answer(why="not him"), "weather"], answers_back=[reply(None)])
        self.run_desk(desk, reply(question(), "天気?"))
        self.assertEqual(desk.sent, ["weather"])

    def test_only_a_reply_with_practice_in_it_is_kept(self):
        self.assertFalse(practice.keep({"backend": "claude", "reply": "Done."}))
        self.assertFalse(practice.waiting())
        self.assertTrue(practice.keep({"backend": "claude", "reply": "Done.", "coach": question(), "say_parts": ["Back to it.", "天気?"]}))
        self.assertTrue(practice.waiting())


class TailCase(unittest.TestCase):
    """The question plays from 0 to 2.0 on this clock."""

    def blocks(self, loud, cleaned=True, until=2.4):
        out, stamp = [], 0.08
        while stamp <= until + 1e-6:
            out.append((round(stamp, 2), np.full(1280, 0.1 if loud(stamp) else 0.0001, dtype=np.float32), cleaned and stamp <= 2.1))
            stamp += 0.08
        return out

    def lead(self, blocks, now=2.45):
        tail = practice.Tail(clock=lambda: now)
        tail.keep(blocks, 2.0)
        return tail.lead(-42.0, ears.echo.level_db)

    def test_an_answer_that_starts_over_the_end_of_the_question_is_kept_whole(self):
        audio, reached, talking = self.lead(self.blocks(lambda at: at > 1.5))
        self.assertTrue(talking)
        self.assertAlmostEqual(reached, 2.4, places=2)
        self.assertAlmostEqual(len(audio) / 16000, 2.4 - 1.5, delta=0.1)

    def test_what_comes_right_after_the_question_is_kept_too(self):
        audio, reached, talking = self.lead(self.blocks(lambda at: at > 2.15))
        self.assertFalse(talking)
        self.assertLess(len(audio) / 16000, 0.4)

    def test_the_ears_own_voice_is_left_out(self):
        audio, _, talking = self.lead(self.blocks(lambda at: at < 1.6))
        self.assertFalse(talking)
        self.assertLess(len(audio) / 16000, 0.4)
        _, _, talking = self.lead(self.blocks(lambda at: True, cleaned=False))
        self.assertFalse(talking)

    def test_an_old_tail_is_worth_nothing(self):
        self.assertEqual(self.lead(self.blocks(lambda at: True), now=9.0), (None, None, False))


class Vad:
    def reset(self):
        pass

    def prob(self, chunk):
        return 1.0 if float(np.abs(chunk).max()) > 0.01 else 0.0


class LiveMic:
    """Talk for talk_s from the start, then quiet, as fast as it is read."""

    def __init__(self, talk):
        self.at, self.talk = time.monotonic(), talk
        self.start = self.at

    def read(self, timeout=1.0):
        self.at += 0.08
        now = self.at - self.start
        loud = any(a <= now <= b for a, b in self.talk)
        return self.at, np.full(1280, 0.1 if loud else 0.0, dtype=np.float32)

    def backlog(self):
        return 0


class RecordCase(unittest.TestCase):
    def record(self, item, talk, words):
        def probe(clip):
            time.sleep(0.005)
            said = int(np.count_nonzero(np.abs(clip[::1280]) > 0.01)) * 0.08
            return next(text for needs, text in reversed(words) if said >= needs)

        mic = LiveMic(talk)
        with mock.patch.object(mic, "read", side_effect=lambda timeout=1.0, read=mic.read: (time.sleep(0.002), read())[1]):
            heard = ears.record(mic, {}, mic.start, Vad(), probe=probe, no_speech_s=3.0,
                                early=lambda text: {"settled": True} if practice.settled(item, text) else None,
                                ends=lambda quiet, text: practice.ends(item, quiet, text),
                                early_talk_s=practice.EARLY_TALK_S, noise=lambda text: False)
        return heard, mic.at - mic.start

    def test_a_clear_answer_ends_a_moment_after_it(self):
        heard, took = self.record(question("ありがとう"), [(0.1, 0.9)], [(0, ""), (0.3, "Thank you.")])
        self.assertEqual(heard.text, "Thank you.")
        self.assertLess(took, 0.9 + 0.9)

    def test_the_meaning_may_follow_the_repeat_after_a_long_think(self):
        heard, took = self.record(question(), [(0.1, 0.8), (3.2, 4.0)], [(0, ""), (0.3, "Tenki."), (1.1, "Tenki. Weather.")])
        self.assertEqual(heard.text, "Tenki. Weather.")
        self.assertGreater(took, 4.0)


class CarryOnCase(unittest.TestCase):
    """What follows a turn (ears.carry_on), with the turns and practice itself stubbed."""

    def setUp(self):
        practice.WAITING.found = practice.WAITING.item = None
        self.done = []

    def carry(self, windows):
        def run(desk):
            practice.WAITING.take()
            self.done.append("practice")
            return False

        def turn(*rest, **more):
            self.done.append("his answer")
            return None

        with mock.patch.object(practice, "run", side_effect=run), mock.patch.object(ears, "timed_turn", side_effect=turn), \
                mock.patch.object(ears, "follow_up", side_effect=windows):
            ears.carry_on(False, mock.Mock(), mock.Mock(), None, None, mock.Mock(), None)
        return self.done

    def test_a_reply_that_asks_something_is_answered_before_practice_goes_on(self):
        practice.keep(dict(reply(question(), "天気?"), backend="claude", later=True))
        self.assertEqual(self.carry([8.0, 0.0]), ["his answer", "practice"])

    def test_a_question_that_gets_no_window_still_brings_practice_back(self):
        practice.keep(dict(reply(question(), "天気?"), backend="claude", later=True))
        self.assertEqual(self.carry([0.0, 0.0]), ["practice"])

    def test_a_question_the_other_one_asked_is_answered_before_practice_goes_on(self):
        other = next(each for each in ears.personas.PERSONAS if each != question()["persona"])
        for who, done in ((other, ["his answer", "practice"]), (question()["persona"], ["practice"])):
            with self.subTest(who):
                self.done = []
                practice.keep(reply(question(), "天気?"))
                line = ears.Said("Shall I pay it?")
                line.who = who
                ears.REPLY_LINES[:] = [(0.0, line)]
                self.addCleanup(ears.new_reply)
                self.addCleanup(ears.REPLIED.clear)
                ears.REPLIED.set()

                def windows(cfg, left=iter([8.0, 0.0] if who == other else [0.0])):
                    ears.REPLIED.clear()
                    return next(left)

                self.assertEqual(self.carry(windows), done)

    def test_an_answer_still_on_its_way_is_said_before_practice_goes_on(self):
        practice.keep(reply(question(), "天気?"))
        with mock.patch.object(ears.PENDING, "size", return_value=1):
            self.assertEqual(self.carry([0.0]), [])
        self.assertTrue(practice.waiting())

    def test_sending_him_away_ends_practice_on_the_hub(self):
        practice.keep(reply(question(), "天気?"))
        with mock.patch.object(ears.hubclient, "practice_stop") as stop, mock.patch.object(ears.presence, "clear"), \
                mock.patch.object(ears.tour, "Screen"), mock.patch.object(ears.chime, "play"), mock.patch.object(ears, "set_state"):
            for _ in range(2):
                tl = timeline.Timeline()
                tl.note(persona=question()["persona"])
                ears.dismiss({}, None, tl)
        stop.assert_called_once()
        self.assertFalse(practice.waiting())


class SendCase(unittest.TestCase):
    def test_the_line_goes_with_the_question_it_answers_and_is_not_said_as_a_reply(self):
        practice.WAITING.found = None
        sent = {}

        def asked(cfg, text, *rest, **more):
            sent.update(more, text=text)
            return reply(question("駅"), "Yes!", "駅?", verdict="right", reply="Yes! 駅?", persona="milim")

        with mock.patch.object(ears, "ask", side_effect=asked):
            words = ears.answer_words({}, "weather", None, None, None, timeline.Timeline(), practised="q1")
        self.assertEqual((words, sent["practised"], sent["text"]), ("", "q1", "weather"))
        self.assertTrue(practice.waiting())
        practice.WAITING.take()

    def test_every_way_his_line_was_heard_goes_along(self):
        with mock.patch.object(ears, "answer_words", return_value="") as words:
            desk = ears.PracticeDesk(mock.Mock(), mock.Mock(get=lambda: {}), mock.Mock(), None)
            desk.seen = mock.Mock(desktop=None, get=lambda: (None, None))
            desk.send(question(), practice.Answer("Mitts.", tl=timeline.Timeline("practice"), readings=["Mitts.", "三つ"]))
        self.assertEqual(words.call_args.kwargs["readings"], ["Mitts.", "三つ"])
        with mock.patch.object(ears, "ask", return_value=reply(question("駅"), "Yes.")) as asked:
            ears.answer_words({}, "Mitts.", None, None, None, timeline.Timeline(), practised="q1", readings=["Mitts.", "三つ"])
        self.assertEqual(asked.call_args.kwargs["heard"], ["Mitts.", "三つ"])
        practice.WAITING.take()

    def test_what_the_tutor_wrote_ahead_gets_its_audio_while_the_question_is_open(self):
        speaker = mock.Mock()
        desk = ears.PracticeDesk(mock.Mock(), mock.Mock(get=lambda: {}), speaker, None)
        item = question(ahead=["Right.", "駅?"], status="asking")
        with mock.patch.object(ears.hubclient, "practice_ahead", return_value=["Umbrella up, then.", "駅?"]) as ahead:
            desk.opened = item["id"]
            desk.think_ahead(item, ["Right.", "駅?"])
            self.assertIn("Umbrella up, then.", " ".join(speaker.keep_ready.call_args.args[0]))
            speaker.reset_mock()
            desk.opened = "the next one"
            desk.think_ahead(item, ["Right.", "駅?"])
        self.assertEqual(ahead.call_args.args[1], item["id"])
        speaker.keep_ready.assert_not_called()

    def test_a_slow_answer_gets_one_word_while_he_waits(self):
        said = []
        for takes, fills in ((0.3, 1), (0.0, 0)):
            said.clear()
            words = ears.answer_or_background(lambda say: time.sleep(takes) or "", timeline.Timeline(), "the train",
                                              until=threading.Event(), until_s=2.0, fill=lambda: said.append("One moment."), fill_s=0.1)
            self.assertEqual((words, len(said)), ("", fills))

    def test_the_desk_says_the_filler_of_the_question_while_the_hub_thinks(self):
        practice.WAITING.found = None
        speaker = mock.Mock()
        desk = ears.PracticeDesk(mock.Mock(), mock.Mock(get=lambda: {}), speaker, None)
        desk.seen = mock.Mock(desktop=None, get=lambda: (None, None))
        item = question(filler="One moment.")
        desk.prepare(item)
        self.assertIn("One moment.", speaker.keep_ready.call_args.args[0])

        def slow(*rest, **more):
            time.sleep(0.3)
            return reply(question("駅"), "Yes!")

        with mock.patch.object(ears, "ask", side_effect=slow), mock.patch.object(practice, "FILL_S", 0.05):
            self.assertTrue(desk.send(item, practice.Answer("the sky or so", tl=timeline.Timeline("practice"))))
        speaker.say_stream.assert_called_once()
        self.assertEqual(speaker.say_stream.call_args.args[0], ["One moment."])
        practice.WAITING.take()

    def test_a_restart_waits_for_practice(self):
        practice.WAITING.running = True
        try:
            self.assertEqual(ears.busy(), "Japanese practice")
        finally:
            practice.WAITING.running = False


class ReadyCase(unittest.TestCase):
    def test_a_line_made_ahead_is_not_fetched_again(self):
        speaker = tts.Speaker({}, mock.Mock(), spawn=mock.Mock())
        speaker.persona = "milim"
        fetched = []

        with mock.patch.object(speaker, "_fetch", side_effect=lambda text, cfg: fetched.append(text) or b"RIFF"), \
                mock.patch.object(tts.mouth, "face_for", return_value={}), mock.patch.object(tts.mouth, "seconds", return_value=1.0), \
                mock.patch.object(tts.captions, "timings", return_value=([], "even")), \
                mock.patch.object(tts.feelings, "tag_soon", return_value=lambda wait: None):
            speaker.keep_ready(["Yes!", "Yes!"], {})
            self.assertEqual(speaker.fetch_face("Yes!", {})[0], b"RIFF")
            self.assertEqual(fetched, ["Yes!"])
            speaker.persona = "diablo"
            speaker.fetch_face("Yes!", {})
        self.assertEqual(fetched, ["Yes!", "Yes!"])


class SoundCase(unittest.TestCase):
    def test_the_line_said_right_comes_from_its_recording(self):
        wav = ears.wake.wav_bytes(np.zeros(2400, dtype=np.float32), 24000)
        speaker = tts.Speaker({}, mock.Mock(), spawn=mock.Mock())
        desk = ears.PracticeDesk(mock.Mock(), mock.Mock(get=lambda: {}), speaker, None)
        item = question("友達", answers.SAY_AFTER, ahead=[], tone={"model": "m1"}, status="asking", persona="diablo")
        with mock.patch.object(ears.hubclient, "practice_model", return_value=wav) as asked, mock.patch.object(speaker, "_make_ready", return_value={}), \
                mock.patch.object(ears.hubclient, "practice_ahead", return_value=[]), mock.patch.object(speaker, "_fetch") as voice:
            desk.prepare(item)
            found, face = speaker.fetch_face("友達。", {})
        self.assertEqual((bytes(found), face["caption"]["text"]), (wav, "友達。"))
        self.assertEqual(asked.call_args.args[1], "m1")
        voice.assert_not_called()

    def test_without_a_recording_the_voice_says_it(self):
        speaker = tts.Speaker({}, mock.Mock(), spawn=mock.Mock())
        with mock.patch.object(speaker, "_fetch", return_value=b"RIFF") as voice, mock.patch.object(tts.mouth, "face_for", return_value={}), \
                mock.patch.object(tts.mouth, "seconds", return_value=1.0), mock.patch.object(tts.feelings, "tag_soon", return_value=lambda wait: None):
            speaker.keep_recording("友達。", lambda: None, {})
            self.assertEqual(speaker.fetch_face("友達。", {})[0], b"RIFF")
        voice.assert_called_once()

    def test_his_answer_goes_to_the_hub_to_be_looked_at_unless_that_is_off(self):
        for value, sent in (("on", 1), ("off", 0)):
            desk = ears.PracticeDesk(mock.Mock(), mock.Mock(get=lambda: {"japanese.accent": value}), mock.Mock(), None)
            audio = np.zeros(1600, dtype=np.float32)
            heard = mock.MagicMock(text="友達")
            heard.__iter__.return_value = iter((audio, True))
            with mock.patch.object(ears, "record", return_value=heard), mock.patch.object(ears, "talk_ok", return_value=(True, 1.0)), \
                    mock.patch.object(ears.recordings, "keep"), mock.patch.object(ears, "set_state"), mock.patch.object(ears, "own_voice"), \
                    mock.patch.object(ears, "live_words"), mock.patch.object(ears.TAIL, "lead", return_value=(None, None, False)), \
                    mock.patch.object(ears.speakers, "Hold"), mock.patch.object(ears.hubclient, "practice_voice") as voice:
                self.assertEqual(desk._listen(question("友達", answers.SAY)).text, "友達")
            self.assertEqual(voice.call_count, sent)
            if sent:
                self.assertEqual((voice.call_args.args[1], voice.call_args.args[2][:4]), ("友達", b"RIFF"))

    def test_a_hub_that_is_gone_is_no_trouble(self):
        with mock.patch.object(ears.hubclient.httpx, "post", side_effect=ears.httpx.ConnectError("gone")) as post:
            ears.hubclient.practice_voice({"hub_url": "http://127.0.0.1:9", "hub_token": "t"}, "友達", b"RIFF")
            for _ in range(100):
                if post.called:
                    break
                time.sleep(0.01)
        self.assertEqual(post.call_args.kwargs["headers"]["X-Text"], "%E5%8F%8B%E9%81%94")


class WordsCase(unittest.TestCase):
    def test_only_the_words_of_somebody_else_are_taken_down(self):
        for why, noise in (("not him", True), ("failed", False), ("silence", False)):
            with self.subTest(why):
                desk = ears.PracticeDesk.__new__(ears.PracticeDesk)
                desk.tl = mock.Mock()
                with mock.patch.object(desk, "_listen", return_value=practice.Answer(why=why)):
                    desk.listen({})
                desk.tl.drop_live.assert_called_once_with(noise=noise)


class CardCase(unittest.TestCase):
    def test_one_card_for_the_session_that_never_shows_what_he_is_to_say(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(presence, "STATE_DIR", Path(folder)), \
                mock.patch.object(presence, "FILE", Path(folder) / "presence.json"):
            presence.show_practice(question())
            presence.show_practice(question("駅", answers.SAY), {"line": "天気", "meaning": "weather", "right": True})
            cards = presence._read()
            self.assertEqual(len(cards), 1)
            shown = cards[0]["practice"]
            self.assertEqual((shown["ask"], shown["say"], shown["was"]["line"]), ("", "station", "天気"))
            self.assertNotIn("駅", str(cards))
            steps = [{"moras": [["え", 1], ["き", 0]], "drop": False}]
            more = {"colour": "red", "word": "駅", "pitch": steps}
            presence.show_practice(question("駅", answers.SAY, **more))
            shown = presence._read()[0]["practice"]
            self.assertEqual((shown["colour"], shown["word"], shown["pitch"]), ("red", "", None))
            presence.show_practice(question("駅", **more))
            shown = presence._read()[0]["practice"]
            self.assertEqual({key: shown[key] for key in more}, more)
            mine = {"id": "q", "client_id": "c", "text": "Echi?", "understood": "駅", "verdict": "unclear", "mark": "unheard"}
            presence.show_practice(question("駅", answers.SAY, last=mine, question="How do you say station?"))
            shown = presence._read()[0]["practice"]
            self.assertEqual((shown["last"], shown["question"], shown["was"]["line"]), (mine, "How do you say station?", "天気"))
            presence.show_practice(None)
            self.assertEqual(presence._read(), [])

    def test_the_big_line_carries_its_words_and_what_the_hub_adds(self):
        """#825: the card breaks the line only between its words, and shows the session's pips and the language when
        the hub sends them; without them it is the card it was."""
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(presence, "STATE_DIR", Path(folder)), \
                mock.patch.object(presence, "FILE", Path(folder) / "presence.json"), \
                mock.patch("voice.morae.cut", return_value=[("天", 0), ("気", 0)]):
            presence.show_practice(question())
            card = presence._read()[0]
            self.assertEqual((card["title"], card["practice"]["parts"]), ("Japanese", ["天", "気"]))
            self.assertFalse({"results", "size", "language"} & set(card["practice"]))
            language = {"code": "ja", "name": "Nihongo", "pitch_standard": "Tokyo", "reading_aid": "furigana"}
            presence.show_practice(question(results=["right", "missed"], size=10, language=language))
            card = presence._read()[0]
            self.assertEqual(card["title"], "Nihongo")
            self.assertEqual({key: card["practice"][key] for key in ("results", "size", "language")},
                             {"results": ["right", "missed"], "size": 10, "language": language})
            presence.show_practice(question("駅", answers.SAY))
            self.assertNotIn("parts", presence._read()[0]["practice"])

    def test_words_are_cut_with_their_spaces_and_a_line_that_cannot_be_cut_is_left_whole(self):
        with mock.patch("voice.morae.cut", return_value=[("I", 0), ("am", 1), ("here.", 2)]):
            self.assertEqual(presence.cut_words("I am  here."), ["I ", "am  ", "here."])
        with mock.patch("voice.morae.cut", return_value=[("明日は", 0), ("雪", 0)]):
            self.assertEqual(presence.cut_words("明日は雨"), [])
        with mock.patch("voice.morae.cut", side_effect=RuntimeError("no reader")):
            self.assertEqual(presence.cut_words("明日は雨"), [])
        self.assertEqual(presence.cut_words("  "), [])


if __name__ == "__main__":
    unittest.main()
