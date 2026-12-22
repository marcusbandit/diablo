import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import answers
from hub.parts.practice import practice_words
from hub.answers import CLOSE, ECHO, GIVE_UP, HINT, HUM, MEAN, REPEAT, REPLY, RIGHT, SAY, SAY_AFTER, STOP, UNSURE, WAIT


def asked(line, kind=MEAN):
    item = dict(practice_words.BY_LINE[line], kind=kind)
    if kind in (SAY, SAY_AFTER):
        item["accept"] = [item["line"], item["reading"]]
    return item


class MeaningCase(unittest.TestCase):
    def judged(self, line, text):
        return answers.judge(text, asked(line))[0]

    def test_a_clear_answer_is_right_however_it_is_put(self):
        for line, said in (("天気", "Weather."), ("天気", "It means weather."), ("天気", "I think it's the weather, right?"),
                           ("天気", "Whether."), ("ありがとう", "Thank you."), ("ありがとう", "thanks a lot"), ("電車", "trains"),
                           ("猫が好きです", "I love cats!"), ("水をください", "Um, water please"), ("おやすみ", "Goodnight.")):
            self.assertEqual(self.judged(line, said), RIGHT, said)

    def test_another_answer_is_left_for_the_model(self):
        for line, said in (("天気", "the sun"), ("天気", "weather or train"), ("猫が好きです", "I hate cats"), ("電車", "a blue bus")):
            self.assertEqual(self.judged(line, said), UNSURE, said)

    def test_repeating_the_line_is_not_an_answer(self):
        for said in ("天気", "てんき", "tenki", "Tenki, tenki.", "天気、天気", "Um, tenki", "I said tenki"):
            self.assertEqual(self.judged("天気", said), ECHO, said)
        for said in ("猫が好きです", "neko ga suki", "Neko ga...", "猫が", "suki desu"):
            self.assertEqual(self.judged("猫が好きです", said), ECHO, said)

    def test_fillers_and_fragments_are_not_an_answer(self):
        for said in ("", "Um.", "Hmm...", "uh, so", "えっと"):
            self.assertIn(self.judged("天気", said), (HUM, WAIT), said)

    def test_asking_whether_to_say_it_is_the_repeat_it_comes_with(self):
        for said in ("天気 shall I say it again?", "Tenki. Do I have to repeat it?", "I just said it", "天気. What do you want me to say?"):
            self.assertEqual(self.judged("天気", said), ECHO, said)
        for said in ("Can I say it to my boss?", "How do I say it?", "When do you say it?"):
            self.assertEqual(self.judged("天気", said), UNSURE, said)

    def test_a_question_after_the_answer_leaves_it_an_answer(self):
        for line, said, aside in (("天気", "Weather. Why is it two kanji?", "Why is it two kanji?"),
                                  ("天気", "Tenki, weather. What is the first kanji?", "What is the first kanji?")):
            self.assertEqual((self.judged(line, said), answers.asked(said)[1]), (RIGHT, aside))
        self.assertEqual(self.judged("天気", "Weather? Or is it the train?"), UNSURE)
        self.assertEqual(self.judged("天気", "Weather, is it the train?"), UNSURE)
        for said in ("Is it weather?", "what does it mean", "天気", "the sun"):
            self.assertEqual(answers.asked(said), (said, ""))

    def test_an_answer_that_is_a_question_is_no_question_of_his_own(self):
        for line, said in (("駅はどこですか", "駅はどこですか。 Where is the station?"), ("駅はどこですか", "Um, where is the station?"),
                           ("犬", "Dog. Is that right?"), ("犬", "Dog, isn't it?")):
            self.assertEqual((self.judged(line, said), answers.aside(RIGHT, said, asked(line))), (RIGHT, ""), said)
        self.assertEqual(answers.aside(RIGHT, "Dog. Why is it one kanji?", asked("犬")), "Why is it one kanji?")

    def test_an_everyday_english_word_is_a_guess_and_not_a_repeat(self):
        for line, said in (("食べる", "table"), ("いいね", "fine"), ("雨", "name"), ("友達", "today"), ("大丈夫", "job"), ("本", "phone"), ("明日", "sit"), ("どこ", "doctor"), ("天気", "Tenkey."), ("犬", "okay"), ("犬", "I'm okay")):
            self.assertEqual(self.judged(line, said), UNSURE, (line, said))
        self.assertEqual(self.judged("元気", "Um, well"), RIGHT)
        self.assertEqual(self.judged("私", "I said watashi."), ECHO)

    def test_the_meaning_after_a_repeat_is_judged_alone(self):
        self.assertEqual(answers.judge("Tenki, tenki. Weather.", asked("天気"))[0], RIGHT)
        self.assertEqual(answers.judge("天気, um, it means weather", asked("天気"))[0], RIGHT)
        verdict, left = answers.judge("Neko ga suki. I have a dog.", asked("猫が好きです"))
        self.assertEqual(verdict, UNSURE)
        self.assertIn("dog", left)
        self.assertNotIn("neko", left)
        self.assertEqual(self.judged("天気", "tenki, I don't know"), GIVE_UP)

    def test_lines_that_steer_go_through_at_once(self):
        for said, verdict in (("I don't know.", GIVE_UP), ("No idea", GIVE_UP), ("Skip it", GIVE_UP), ("Say that again?", REPEAT),
                              ("One more time, please", REPEAT), ("Can I have a hint?", HINT), ("Let me think", WAIT),
                              ("Stop", STOP), ("That's enough for today", STOP), ("turn off coach mode", STOP), ("もう一度", REPEAT),
                              ("わかりません", GIVE_UP)):
            self.assertEqual(self.judged("天気", said), verdict, said)

    def test_a_word_that_is_also_an_answer_stays_the_answer(self):
        self.assertEqual(self.judged("ちょっと待って", "Wait a moment"), RIGHT)
        self.assertEqual(self.judged("いいえ", "No."), RIGHT)
        self.assertEqual(self.judged("何", "What?"), RIGHT)


class SpeakingCase(unittest.TestCase):
    def judged(self, line, text, kind=SAY):
        return answers.judge(text, asked(line, kind))[0]

    def test_his_japanese_is_the_answer_in_any_writing(self):
        for said in ("駅", "えき", "エキ", "eki", "Eki.", "駅です", "えき、えき"):
            self.assertEqual(self.judged("駅", said), RIGHT, said)
            self.assertEqual(self.judged("駅", said, SAY_AFTER), RIGHT, said)

    def test_a_likely_mishearing_is_close_and_never_a_miss(self):
        for said in ("iki", "いき", "ike"):
            self.assertIn(self.judged("駅", said), (RIGHT, CLOSE), said)

    def test_another_word_is_left_for_the_model(self):
        self.assertEqual(self.judged("お茶", "みず"), UNSURE)

    def test_steering_still_works(self):
        self.assertEqual(self.judged("駅", "I don't know"), GIVE_UP)
        self.assertEqual(self.judged("駅", "stop please"), STOP)

    def test_a_small_question_takes_any_expected_reply(self):
        item = dict(practice_words.PROMPTS[0], kind=REPLY)
        for said in ("元気です", "はい、元気です", "genki desu"):
            self.assertEqual(answers.judge(said, item)[0], RIGHT, said)
        self.assertEqual(answers.judge("ラーメンを食べました", item)[0], UNSURE)


class BankCase(unittest.TestCase):
    def test_every_line_accepts_its_own_answers_and_no_repeat_of_itself(self):
        for item in practice_words.BANK:
            open_item = dict(item, kind=MEAN)
            for answer in item["accept"]:
                self.assertEqual(answers.judge(answer, open_item)[0], RIGHT, (item["line"], answer))
            for repeat in (item["line"], item["reading"]):
                self.assertEqual(answers.judge(repeat, open_item)[0], ECHO, repeat)
                self.assertEqual(answers.judge(repeat, dict(item, kind=SAY, accept=[item["line"], item["reading"]]))[0], RIGHT, repeat)


class AsideCase(unittest.TestCase):
    def test_japanese_with_english_around_it_is_still_the_answer(self):
        item = dict(practice_words.BY_LINE["犬"], kind=SAY_AFTER, accept=["犬", "いぬ"])
        for said in ("イヌ Also, is that the kanji for a dog?", "Inu. Is that the kanji for a dog?", "犬, what does it mean?", "いぬ I like that one."):
            self.assertEqual(answers.judge(said, item)[0], RIGHT, said)
        self.assertEqual(answers.asked("イヌ Also, is that the kanji for a dog?"), ("イヌ ", "Also, is that the kanji for a dog?"))
        for said in ("What is the kanji for a dog?", "What does 犬 mean?", "How do you write 犬?", "I can't say 犬", "Is it 猫 or 犬?",
                     "犬 or 猫?", "犬 means what?", "犬, no, 猫", "What is inu?", "What's 犬?", "Why is 犬 read like that?"):
            self.assertEqual(answers.judge(said, item)[0], UNSURE, said)
        self.assertNotEqual(answers.judge("犬 again please", item)[0], RIGHT)
        for said, rest in (("犬, turn off the lights", "turn off the lights"), ("Inu. Stop.", "Stop.")):
            self.assertEqual((answers.judge(said, item)[0], answers.aside(RIGHT, said, item)), (RIGHT, rest))
        self.assertEqual(answers.judge("どういたしまして", dict(practice_words.BY_LINE["犬"], kind=SAY, accept=["どういたしまして"]))[0], RIGHT)


class SmallWordsCase(unittest.TestCase):
    def test_a_small_english_word_is_an_answer_and_not_a_bit_of_sound(self):
        for line, words in (("今日", ("now", "my")), ("猫", ("you", "he", "low", "egg", "all", "3"))):
            for word in words:
                self.assertEqual(answers.judge(word, asked(line))[0], answers.UNSURE, (line, word))

    def test_a_number_may_come_as_digits(self):
        self.assertEqual(answers.judge("3", {"kind": MEAN, "line": "三", "reading": "さん", "accept": ["three"]})[0], RIGHT)

    def test_leave_is_an_answer_and_leaving_practice_is_a_stop(self):
        self.assertEqual(answers.control("leave"), "")
        for line in ("leave the practice", "exit coach mode", "close the session", "stop"):
            self.assertEqual(answers.control(line), answers.STOP, line)


if __name__ == "__main__":
    unittest.main()
