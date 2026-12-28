"""The reading of everything he has said so far (voice/whole.py), and how the live words take it on (voice/livewords_server.py)."""

import sys
import unittest
from pathlib import Path
from unittest import mock

import httpx
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from voice import livewords, livewords_server, stt, stt_server, whole

SECOND = np.ones(livewords.RATE, dtype=np.float32)


def says(text):
    return lambda audio, told, timeout: {"text": text}


class ReadingCase(unittest.TestCase):
    def test_the_prompt_ends_with_what_he_heard_last(self):
        told = []
        whole.read(SECOND, "How do you ask for 水?", post=lambda audio, said, timeout: told.append(said) or {"text": "x"})
        self.assertTrue(told[0].startswith(whole.JAPANESE) and told[0].endswith("How do you ask for 水?"))
        self.assertLess(len(whole.prompt("word " * 400)), len(whole.JAPANESE) + whole.SAID_CHARS + 2)

    def test_outside_a_talk_about_japanese_nothing_is_told(self):
        told = []
        whole.read(SECOND, None, post=lambda audio, said, timeout: told.append(said) or {"text": "x"})
        self.assertEqual(told, [""])

    def test_a_reading_that_runs_in_circles_is_none(self):
        self.assertIsNone(whole.read(SECOND, "", post=says("ねこ ねこ ねこ ねこ ねこ ねこ ねこ")))
        self.assertEqual(whole.read(SECOND, "", post=says("No, no, it is ねこ")), "No, no, it is ねこ")

    def test_the_prompt_read_back_is_none(self):
        self.assertIsNone(whole.read(SECOND, "", post=says("What does はな mean? It's a flower.")))

    def test_a_particle_he_names_is_written_as_one(self):
        self.assertEqual(whole.particles("So the particle wa comes first, then the o particle"), "So the particle は comes first, then the を particle")
        self.assertEqual(whole.particles("Is that the no particle? The particle no goes there."), "Is that the の particle? The particle の goes there.")
        for text in ("No, we go to the station", "Why is there no particle here?", "The particle no longer stands there"):
            self.assertEqual(whole.particles(text), text)

    def test_a_service_that_is_away_is_left_alone_for_a_while(self):
        asked = []

        def gone(*args):
            asked.append(1)
            raise httpx.ConnectError("no")

        self.assertIsNone(whole.read(SECOND, "", post=gone))
        self.assertIsNone(whole.read(SECOND, "", post=gone))
        self.assertEqual((len(asked), whole.away()), (1, True))

    def test_a_stretch_said_twice_is_seen(self):
        self.assertTrue(whole.twice("I want the tea, I want the tea"))
        self.assertFalse(whole.twice("I want the tea and the water"))


class SettledCase(unittest.TestCase):
    def test_a_later_reading_corrects_the_earlier_words(self):
        first = "So oh char is tea and then comes the rest"
        better = "So お茶 is tea and then comes the rest of it"
        once = livewords.settled(first, first, better)
        self.assertTrue(once.startswith("So oh char"))
        self.assertEqual(livewords.settled(once, better, better), better)

    def test_the_end_follows_at_once(self):
        self.assertEqual(livewords.settled("I think it is nay", "I think it is nay", "I think it is 猫"), "I think it is 猫")

    def test_a_reading_that_wavers_once_never_shows(self):
        line = "The word 水 is water and I say it like that"
        self.assertEqual(livewords.settled(line, line, line.replace("水", "見ず")), line)

    def test_no_reading_leaves_the_words(self):
        self.assertEqual(livewords.settled("All of it", "All of it", ""), "All of it")


class Voice:
    def __init__(self):
        self.talks = True

    def prob(self, chunk):
        return 1.0 if self.talks else 0.0


class SpacesCase(unittest.TestCase):
    def test_a_japanese_word_gets_its_space_when_english_comes_before_it(self):
        self.assertEqual(livewords.settled("鳥を and", "the を and it", "the を and it sings"), "the を and it sings")

    def test_a_word_that_stays_keeps_its_space_before_the_next(self):
        shown = "the を and it sings a song"
        self.assertEqual(livewords.settled(shown, shown, "鳥を and it sings a song"), shown)


class RereaderCase(unittest.TestCase):
    def setUp(self):
        self.now, self.took, self.voice, self.texts = 0.0, 0.2, Voice(), []

    def read(self, audio, said):
        self.now += self.took
        return self.texts.pop(0)

    def rereader(self, **more):
        return livewords_server.Rereader(self.voice, read=self.read, clock=lambda: self.now, **{"said": "", **more})

    def hear(self, again, seconds, talks=True):
        self.voice.talks = talks
        self.now += seconds
        again.take(np.zeros(int(seconds * livewords.RATE), dtype=np.float32))

    def pass_(self, again, text):
        self.texts.append(text)
        audio, closes = again.reading()
        return again.put(again.again(audio), closes)

    def test_a_reading_starts_a_little_before_his_first_sound(self):
        again = self.rereader()
        self.hear(again, 2.0, talks=False)
        self.hear(again, 1.0)
        audio, _ = again.reading()
        self.assertAlmostEqual(len(audio) / livewords.RATE, 1.0 + livewords_server.PAD_S, delta=0.05)

    def test_a_short_japanese_word_is_not_shown_as_english(self):
        again = self.rereader()
        self.hear(again, 1.0)
        again.quick = "とりだ。"
        self.assertEqual(self.pass_(again, "Tory da."), "とりだ。")

    def test_short_english_stays_when_the_fast_reader_hears_english_too(self):
        again = self.rereader()
        self.hear(again, 1.0)
        again.quick = "It's red."
        self.assertEqual(self.pass_(again, "It's red."), "It's red.")

    def test_a_sentence_of_english_is_never_given_up_for_the_fast_reader(self):
        again = self.rereader()
        self.hear(again, 1.0)
        again.quick = "あいしんく"
        self.assertEqual(self.pass_(again, "I think it is a bird."), "I think it is a bird.")

    def test_talk_that_is_not_about_japanese_is_left_alone(self):
        again = self.rereader(said=None)
        self.hear(again, 1.0)
        again.quick = "とりだ。"
        self.assertEqual(self.pass_(again, "Tory da."), "Tory da.")

    def test_a_reading_waits_for_enough_talk_and_then_rests(self):
        again = self.rereader()
        self.hear(again, 0.4)
        self.assertFalse(again.due())
        self.hear(again, 0.8)
        self.assertTrue(again.due())
        self.took = 0.4
        self.assertEqual(self.pass_(again, "I think"), "I think")
        self.hear(again, 0.7)
        self.assertFalse(again.due())
        self.hear(again, 0.7)
        self.assertTrue(again.due())

    def test_a_pause_is_read_at_once(self):
        again = self.rereader()
        self.hear(again, 0.5)
        self.hear(again, 0.4, talks=False)
        self.assertTrue(again.due())
        self.pass_(again, "猫")
        self.hear(again, 2.0, talks=False)
        self.assertFalse(again.due())

    def test_words_said_twice_need_a_second_reading(self):
        again = self.rereader()
        self.hear(again, 1.5)
        self.assertIsNone(self.pass_(again, "the cat is the cat is"))
        self.hear(again, 1.5)
        self.assertEqual(self.pass_(again, "the cat is the cat is"), "the cat is the cat is")

    def test_a_long_line_closes_at_a_pause_and_keeps_what_it_had(self):
        again = self.rereader()
        self.hear(again, livewords_server.SECTION_S + 1)
        self.hear(again, 0.5, talks=False)
        self.assertEqual(self.pass_(again, "The first half."), "The first half.")
        self.assertEqual(again.section, [])
        self.hear(again, 2.0)
        self.assertEqual(self.pass_(again, "And the second."), "The first half. And the second.")

    def test_a_long_line_never_loses_its_start_to_a_reading_that_failed(self):
        again = self.rereader()
        self.hear(again, 10.0)
        self.assertEqual(self.pass_(again, "The first half."), "The first half.")
        self.hear(again, 7.0)
        self.hear(again, 0.5, talks=False)
        self.assertIsNone(self.pass_(again, None))
        self.hear(again, 1.0)
        self.hear(again, 0.5, talks=False)
        self.assertEqual(self.pass_(again, "The first half. And more."), "The first half. And more.")
        self.assertEqual(again.section, [])
        self.hear(again, 2.0)
        self.assertEqual(self.pass_(again, "Then the rest of it."), "The first half. And more. Then the rest of it.")
        self.hear(again, livewords_server.SECTION_MOST_S)
        self.assertIsNone(self.pass_(again, None))
        self.assertEqual((again.section, again.closed[-1]), ([], "Then the rest of it."))

    def test_a_japanese_word_asked_for_is_left_to_the_other_readers(self):
        again = self.rereader(needs_english=True)
        self.hear(again, 1.5)
        self.assertIsNone(self.pass_(again, "駅"))
        self.assertFalse(again.leads())
        self.hear(again, 1.5)
        self.assertEqual(self.pass_(again, "I would say it is 駅"), "I would say it is 駅")

    def test_the_fast_words_lead_again_when_no_reading_comes(self):
        again = self.rereader()
        self.hear(again, 1.5)
        self.pass_(again, "I think")
        self.assertTrue(again.leads())
        self.hear(again, 1.0)
        self.now += livewords_server.STALE_S
        self.assertFalse(again.leads())


class Decoder:
    def words(self, language):
        return mock.Mock(text="The word mid zoo is water")

    def rewritten(self, text):
        return text.replace("watter", "water")


class FinishedLineCase(unittest.TestCase):
    def test_the_finished_line_is_the_whole_reading_with_the_plain_one_beside_it(self):
        readings = []
        with mock.patch.object(stt, "_as_a_whole", return_value=lambda: "The word 水 is watter"):
            text = stt._mixed(Decoder(), "clip.wav", "", readings)
        self.assertEqual((text, readings), ("The word 水 is water", ["The word 水 is water", "The word mid zoo is water"]))

    def test_a_short_answer_without_japanese_script_is_left_to_the_other_reader(self):
        readings = []
        with mock.patch.object(stt, "_as_a_whole", return_value=lambda: "Tory da."):
            self.assertEqual(stt._mixed(Decoder(), "clip.wav", "", readings), "")
        self.assertIn("Tory da.", readings)

    def test_without_a_whole_reading_the_usual_way_is_taken(self):
        readings = []
        with mock.patch.object(stt, "_as_a_whole", return_value=lambda: ""):
            self.assertEqual(stt._mixed(Decoder(), "clip.wav", "", readings), "")
        self.assertEqual(readings, [])


class EnglishAskedCase(unittest.TestCase):
    """What 聞く is in English is the question, and the answer is a word that sounds a little like it."""

    ASKED = "He points at the speaker and says 聞く. What is he telling you, in English?"

    def heard(self, whole_reading, plain, asked=True):
        decoder, readings = mock.Mock(), []
        decoder.words.return_value = mock.Mock(text=plain)
        decoder.rewritten.side_effect = lambda text: text
        with mock.patch.object(stt, "_as_a_whole", return_value=lambda: whole_reading):
            return stt._mixed(decoder, "clip.wav", self.ASKED, readings, asked), readings

    def test_the_asked_word_from_the_prompt_is_not_his(self):
        self.assertEqual(self.heard("聞く。", "Ticket."), ("Ticket.", ["Ticket."]))
        self.assertEqual(self.heard("and 聞く。", "Check it."), ("Check it.", ["Check it."]))
        self.assertEqual(self.heard("エケット。", "A kit."), ("A kit.", ["A kit."]))
        self.assertEqual(self.heard("高いはじめまして。", "A kit.")[0], "A kit.")
        self.assertTrue(whole.prompted("買う。", "He says 水を買う. What is he going to do?"))
        self.assertFalse(whole.prompted("売る。", "He says 水を買う. What is he going to do?"))

    def test_a_short_answer_is_not_looked_for_japanese(self):
        self.assertEqual(self.heard("Ticket.", "Ticket."), ("Ticket.", ["Ticket."]))
        self.assertEqual(self.heard("", "Ticket.")[0], "Ticket.")

    def test_japanese_of_his_own_stays(self):
        self.assertEqual(self.heard("もう一度", "Mo ichido")[0], "もう一度")
        self.assertEqual(self.heard("聞く。", "聞く。")[0], "聞く。")
        self.assertEqual(self.heard("I think 聞く is to listen", "I think kick is to listen")[0], "I think 聞く is to listen")

    def test_any_other_talk_is_read_as_before(self):
        self.assertEqual(self.heard("聞く。", "Ticket.", asked=False)[0], "聞く。")


class CutsCase(unittest.TestCase):
    def test_a_short_clip_is_read_in_one_go(self):
        self.assertEqual(stt_server.cuts([], 20 * stt_server.RATE), [])

    def test_a_long_one_is_cut_at_its_longest_pause(self):
        pieces = [(0, 15), (15.3, 20), (22, 40)]
        cut = stt_server.cuts([(a * stt_server.RATE, b * stt_server.RATE) for a, b in pieces], 40 * stt_server.RATE)
        self.assertEqual(cut, [21 * stt_server.RATE])

    def test_one_without_a_pause_is_cut_all_the_same(self):
        self.assertEqual(stt_server.cuts([], 60 * stt_server.RATE), [int(28 * stt_server.RATE), int(56 * stt_server.RATE)])


if __name__ == "__main__":
    unittest.main()
