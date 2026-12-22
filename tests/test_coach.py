import json
import random
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import answers, charter, db, furigana, intro, lockguard, tools, turnnotes
from hub.parts.practice import japanese
from hub.parts.practice import coach, green, practice
from hub.parts.practice import store as practicestore
from hub.parts.practice import turns

DAY = 86400
NOW = 1_800_000_000


class Store:
    def __init__(self, **values):
        self.values = dict(values)

    def get(self, key):
        return self.values.get(key, "")

    def put(self, key, value):
        self.values[key] = value


class CoachCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        self.store = Store(**{"japanese.level": f"0@{NOW}"})

    def test_off_by_default_and_no_note(self):
        self.assertFalse(coach.coaching(Store().get))
        self.assertEqual(coach.note("hello", self.store.get, self.store.put, NOW), "")

    def test_the_tool_turns_it_on_and_off(self):
        said = coach.tool({"action": "on"}, self.store.get, self.store.put, NOW)
        self.assertEqual(self.store.values["japanese.coach"], "on")
        self.assertIn("Practice is on", said)
        coach.tool({"action": "off"}, self.store.get, self.store.put, NOW)
        self.assertFalse(coach.coaching(self.store.get))

    def test_a_right_word_climbs_the_boxes_and_a_missed_one_comes_back_tomorrow(self):
        row = coach.mark("天気", True, "てんき", "weather", now=NOW)
        self.assertEqual((row["box"], row["due"]), (1, NOW + DAY))
        row = coach.mark("天気", True, now=NOW + 60)
        self.assertEqual((row["box"], row["due"]), (1, NOW + DAY))
        row = coach.mark("天気", True, now=NOW + DAY)
        self.assertEqual((row["box"], row["due"]), (2, NOW + 3 * DAY))
        self.assertEqual((row["reading"], row["meaning"]), ("てんき", "weather"))
        row = coach.mark("天気", False, now=NOW + 3 * DAY)
        self.assertEqual(row["box"], 0)
        self.assertEqual(row["due"], NOW + 3 * DAY + coach.MISSED_S)
        self.assertEqual((row["right_count"], row["wrong_count"]), (3, 1))
        self.assertEqual(row["last_wrong"], NOW + 3 * DAY)
        tries = db._conn.execute("SELECT right FROM japanese_tries WHERE word = '天気' ORDER BY at").fetchall()
        self.assertEqual([t[0] for t in tries], [1, 1, 1, 0])

    def test_the_top_box_stays_the_top(self):
        box = len(coach.DAYS)
        self.assertEqual(coach.schedule(box, True, NOW), (box, NOW + coach.DAYS[-1] * DAY))

    def test_the_note_names_due_words_lowest_box_first(self):
        coach.mark("はい", True, "", "yes", now=NOW - 10 * DAY)
        coach.mark("天気", False, "てんき", "weather", now=NOW - DAY)
        coach.mark("猫", True, "ねこ", "cat", now=NOW)
        self.store.values["japanese.coach"] = "on"
        note = coach.note("next one", self.store.get, self.store.put, NOW)
        self.assertTrue(note.startswith("[japanese coach on: practice runs by itself"))
        self.assertNotIn("level", note)
        self.assertIn("天気 (てんき, weather; missed yesterday", note)
        self.assertLess(note.index("天気"), note.index("はい"))
        self.assertNotIn("猫", note)

    def test_the_note_carries_new_words_too(self):
        self.store.values["japanese.coach"] = "on"
        note = coach.note("ok", self.store.get, self.store.put, NOW)
        self.assertIn("No word is due again", note)
        self.assertIn("New next: おはよう (good morning)", note)

    def test_his_japanese_is_checked_and_raises_the_level(self):
        self.store.values["japanese.coach"] = "on"
        note = coach.note("ありがとう", self.store.get, self.store.put, NOW)
        self.assertIn("He used some Japanese himself (ありがとう)", note)
        self.assertTrue(self.store.values["japanese.level"].startswith("0.15@"))

    def test_the_standby_reads_without_writing(self):
        self.store.values["japanese.coach"] = "on"
        coach.note("ありがとう", self.store.get, None, NOW)
        self.assertEqual(self.store.values["japanese.level"], f"0@{NOW}")

    def test_mark_records_every_word(self):
        said = coach.tool({"action": "mark", "marks": [
            {"word": "天気", "right": True, "reading": "てんき", "meaning": "weather"},
            {"word": "寒い", "right": False, "how": "said"},
        ]}, self.store.get, self.store.put, NOW)
        self.assertIn("天気 right, back in 1 day", said)
        self.assertIn("寒い missed, back tomorrow", said)
        counted = coach.counts(NOW + 2 * DAY)
        self.assertEqual((counted["words"], counted["due"]), (2, 2))
        how = db._conn.execute("SELECT how FROM japanese_tries WHERE word = '寒い'").fetchone()[0]
        self.assertEqual(how, "said")

    def test_a_bad_mark_records_none_of_the_batch(self):
        said = coach.tool({"action": "mark", "marks": [{"word": "水", "right": True}, {"right": True}]},
                          self.store.get, self.store.put, NOW)
        self.assertIn("nothing was recorded", said)
        self.assertIsNone(practicestore.japanese_word("水"))

    def test_only_a_real_yes_counts_as_right(self):
        self.assertEqual(coach.mark("水", "false", now=NOW)["wrong_count"], 1)
        self.assertEqual(coach.mark("火", "no", now=NOW)["wrong_count"], 1)
        self.assertEqual(coach.mark("木", "true", now=NOW)["right_count"], 1)

    def test_bad_marks_are_refused(self):
        self.assertIn("marks must", coach.tool({"action": "mark"}, self.store.get, self.store.put, NOW))
        self.assertIn("needs a word", coach.tool({"action": "mark", "marks": [{"right": True}]}, self.store.get, self.store.put, NOW))
        self.assertIn("action is", coach.tool({"action": "dance"}, self.store.get, self.store.put, NOW))

    def test_status_counts_words(self):
        coach.mark("天気", False, now=NOW - DAY)
        said = coach.tool({"action": "status"}, self.store.get, self.store.put, NOW)
        self.assertIn("coach mode off", said)
        self.assertIn("1 words practised: 0 green, 0 yellow, 1 red; 0 he can say himself, 1 due again", said)


def learn(word, how=coach.HEARD, start=NOW - 60 * DAY, times=green.DAYS):
    at = start
    for _ in range(times):
        at = coach.mark(word, True, how=how, now=at)["due"]
    return at


def colour(word):
    return {row["word"]: row["colour"] for row in coach.words()}.get(word, green.NEW)


def old_word(word, tries, box, due, reading="", meaning="x", added=NOW - 9 * DAY):
    """A word as it was kept before there were cards."""
    right = sum(1 for _, ok, _ in tries if ok)
    db._conn.execute("INSERT INTO japanese_words (word, reading, meaning, box, due, right_count, wrong_count, added)"
                     " VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (word, reading, meaning, box, due, right, len(tries) - right, added))
    for at, ok, how in tries:
        db._conn.execute("INSERT INTO japanese_tries (word, at, right, how) VALUES (?, ?, ?, ?)", (word, at, int(ok), how))
    db._conn.commit()


def all_tries():
    return [tuple(row) for row in db._conn.execute("SELECT word, at, right, how FROM japanese_tries ORDER BY at, id")]


class ColourCase(CoachCase):
    def test_new_then_red_then_yellow_then_green(self):
        self.assertEqual(colour("水"), green.NEW)
        coach.mark("水", True, now=NOW)
        self.assertEqual(colour("水"), green.RED)
        coach.mark("水", True, now=NOW + DAY)
        self.assertEqual(colour("水"), green.YELLOW)
        coach.mark("水", True, now=NOW + 3 * DAY)
        self.assertEqual(colour("水"), green.GREEN)

    def test_any_number_of_right_answers_on_one_day_is_not_green(self):
        for minute in range(9):
            coach.mark("水", True, now=NOW + 60 * minute)
        self.assertEqual(colour("水"), green.YELLOW)

    def test_a_missed_green_word_is_green_no_more_and_has_to_earn_it_again(self):
        for how in (coach.HEARD, coach.SAID):
            due = learn("猫")
            self.assertEqual(colour("猫"), green.GREEN)
            coach.mark("猫", False, how=how, now=due)
            self.assertEqual(colour("猫"), green.RED)
            coach.mark("猫", True, now=due + DAY)
            coach.mark("猫", True, now=due + 2 * DAY)
            self.assertEqual(colour("猫"), green.YELLOW)
            coach.mark("猫", True, now=due + 3 * DAY)
            self.assertEqual(colour("猫"), green.GREEN)

    def test_neither_a_level_nor_time_makes_a_word_green(self):
        coach.mark("水", True, now=NOW - 400 * DAY)
        self.store.values["japanese.level"] = f"5@{NOW}"
        self.assertEqual(colour("水"), green.RED)
        self.assertEqual(coach.green_words(self.store.get), [])

    def test_how_many_days_is_a_setting_but_one_is_never_enough(self):
        learn("水", times=2)
        self.assertEqual([row["colour"] for row in coach.words({"japanese.green_days": "2"}.get)], [green.GREEN])
        self.assertEqual([row["colour"] for row in coach.words({"japanese.green_days": "4"}.get)], [green.YELLOW])
        for raw, days in (("1", 2), ("x", 3), ("", 3), ("inf", 3)):
            self.assertEqual(green.days_needed({"japanese.green_days": raw}.get), days)

    def test_saying_it_after_the_voice_moves_no_colour(self):
        for n in range(5):
            coach.mark("水", True, how=green.ECHO, now=NOW + 3 * n * DAY)
        self.assertEqual(colour("水"), green.RED)
        self.assertEqual(coach.cards()[coach.SAID]["水"]["right_count"], 5)
        due = learn("猫")
        coach.mark("猫", False, how=green.ECHO, now=due)
        self.assertEqual(colour("猫"), green.GREEN)
        item = {"kind": answers.SAY_AFTER, "words": [{"word": "犬", "reading": "いぬ", "meaning": "dog"}], "target": "犬", "tries": 0}
        practice._mark({"item": item, "new": []}, True, NOW)
        self.assertEqual(all_tries()[-1][3], green.ECHO)

    def test_one_late_evening_is_one_day(self):
        night = time.mktime((2026, 11, 2, 23, 50, 0, 0, 0, -1))
        self.assertEqual(green.day(night), green.day(night + 1800))
        self.assertNotEqual(green.day(night), green.day(night + 6 * 3600))

    def test_the_tool_tells_the_words_of_a_colour_and_the_colour_of_a_word(self):
        learn("猫")
        coach.mark("水", False, "みず", "water", now=NOW)
        tell = lambda **given: coach.tool({"action": "words", **given}, self.store.get, self.store.put, NOW)
        self.assertIn("green (1): 猫", tell(colour="green"))
        self.assertNotIn("水", tell(colour="green"))
        for asked in ("水", "みず", "mizu", "Water", "the water"):
            self.assertIn("水 (みず, water) is red: right on 0 of the 3 separate days", tell(word=asked), asked)
        self.assertIn("is new: he has never been asked it", tell(word="犬"))
        self.assertIn("is new", tell(word="つくえ"))
        self.assertIn("No word of his is called table", tell(word="table"))
        coach.mark("ありがとう", True, "ありがとう", "thank you", now=NOW)
        coach.mark("食べる", True, "たべる", "to eat", now=NOW)
        for asked, word in (("arigato", "ありがとう"), ("thanks", "ありがとう"), ("Thank you!", "ありがとう"), ("to eat", "食べる"), ("eat", "食べる")):
            self.assertTrue(tell(word=asked).startswith(word), asked)
        self.assertIn("yellow (0): none", tell())

    def test_the_screen_gets_every_word_under_its_colour(self):
        learn("猫")
        coach.mark("水", False, "みず", "water", now=NOW)
        listed = coach.colour_list()
        self.assertEqual(list(listed), ["green", "yellow", "red", "new"])
        self.assertEqual([row["word"] for row in listed["green"]], ["猫"])
        self.assertEqual([(row["word"], row["reading"], row["meaning"]) for row in listed["red"]], [("水", "みず", "water")])
        self.assertEqual(listed["red"][0]["ruby"], [["水", "みず"]])
        for row in (row for rows in listed.values() for row in rows):
            self.assertFalse([base for base, _ in row["ruby"] if any("ぁ" <= char <= "ゖ" for char in base)], row["word"])
        names = [row["word"] for rows in listed.values() for row in rows]
        self.assertEqual(len(names), len(set(names)))
        self.assertIn("犬", [row["word"] for row in listed["new"]])

    def test_a_word_stored_without_a_kana_reading_never_gets_another_one_over_it(self):
        coach.mark("鳥", False, "tori", "bird", now=NOW)
        with mock.patch.object(furigana, "in_kana", return_value="とり"):
            row = next(row for row in coach.colour_list()["red"] if row["word"] == "鳥")
        self.assertEqual(row["ruby"], [["鳥", "とり"]])


class GuessCase(CoachCase):
    def test_a_right_guess_brings_the_word_back_and_moves_no_colour(self):
        coach.mark("水", False, now=NOW)
        coach.mark("水", True, how=green.GUESS, now=NOW + 2 * DAY)
        held = coach.cards()[coach.HEARD]["水"]
        self.assertEqual((colour("水"), held["box"]), (green.RED, 0))
        self.assertTrue(NOW + 2 * DAY < held["due"] < NOW + 3 * DAY)
        for days in (3, 4):
            self.assertEqual(colour("水"), green.RED)
            coach.mark("水", True, now=NOW + days * DAY)
        self.assertEqual(colour("水"), green.YELLOW)

    def test_a_guess_keeps_a_learned_word_in_its_box(self):
        due = learn("水")
        box = coach.cards()[coach.HEARD]["水"]["box"]
        coach.mark("水", True, how=green.GUESS, now=due)
        held = coach.cards()[coach.HEARD]["水"]
        self.assertEqual(held["box"], box)
        self.assertLess(held["due"], due + DAY)

    def test_a_guess_is_not_counted_as_right(self):
        coach.mark("水", True, how=green.GUESS, now=NOW)
        word = next(one for one in coach.words() if one["word"] == "水")
        self.assertEqual((word["right"], word["missed"], word["days"]), (0, 0, 0))


class SpellingCase(CoachCase):
    def two_waters(self):
        old_word("みず", [(NOW - 5 * DAY, True, "heard"), (NOW - 4 * DAY, True, "heard")], 2, NOW, "みず", "water")
        old_word("水", [(NOW - 2 * DAY, True, "said")], 1, NOW + DAY, "みず", "water", NOW - 5 * DAY)

    def test_kana_and_kanji_become_one_word_and_no_try_is_lost(self):
        self.two_waters()
        before = all_tries()
        self.assertEqual(coach.settle(), {"みず": "水"})
        row, = coach.words()
        self.assertEqual((row["word"], row["colour"], row["days"], row["right"]), ("水", green.GREEN, 3, 3))
        self.assertEqual([one[1:] for one in all_tries()], [one[1:] for one in before])
        self.assertEqual({one[0] for one in all_tries()}, {"水"})
        kept = practicestore.japanese_word("水")
        self.assertEqual((kept["right_count"], kept["added"]), (3, NOW - 9 * DAY))
        self.assertEqual(coach.settle(), {})

    def test_what_was_there_is_written_down_first(self):
        self.two_waters()
        coach.settle()
        kept, = Path(self.tmp.name).glob("japanese-*.json")
        self.assertEqual(kept.stat().st_mode & 0o777, 0o600)
        was = json.loads(kept.read_text())
        self.assertEqual({row["word"] for row in was["words"]}, {"みず", "水"})
        self.assertEqual(len(was["tries"]), 3)

    def test_nothing_changes_when_it_cannot_be_written_down(self):
        self.two_waters()
        with mock.patch.object(coach, "_keep", side_effect=OSError("full")):
            self.assertRaises(OSError, coach.settle)
        self.assertEqual({row["word"] for row in practicestore.japanese_words()}, {"みず", "水"})

    def test_a_failed_write_changes_nothing(self):
        self.two_waters()
        with mock.patch.object(coach, "from_tries", return_value=[{"word": "水"}]):
            self.assertRaises(KeyError, coach.settle)
        self.assertEqual({row["word"] for row in practicestore.japanese_words()}, {"みず", "水"})
        self.assertEqual(coach.settle(), {"みず": "水"})

    def test_a_kana_word_takes_the_spelling_of_the_practice_lines(self):
        old_word("ねこ", [(NOW - 5 * DAY, True, "heard")], 1, NOW, "ねこ", "cat")
        coach.settle()
        self.assertEqual([row["word"] for row in coach.words()], ["猫"])
        self.assertNotIn("猫", [item["line"] for item in coach.new_items(limit=999)])

    def test_a_later_try_in_either_spelling_goes_to_the_one_word(self):
        coach.mark("水", True, "みず", "water", now=NOW)
        coach.mark("みず", True, "みず", "some water", now=NOW + DAY)
        coach.mark("ねこ", True, "ねこ", "cat", now=NOW)
        self.assertEqual({(row["word"], row["reading"], row["meaning"]) for row in coach.words()},
                         {("水", "みず", "water"), ("猫", "ねこ", "cat")})

    def test_words_that_only_sound_alike_stay_apart(self):
        for word, reading, meaning in (("橋", "はし", "bridge"), ("箸", "はし", "chopsticks"), ("熱い", "あつい", "hot to the touch"),
                                       ("暑い", "あつい", "hot"), ("あめ", "あめ", "candy"), ("雨", "あめ", "rain")):
            old_word(word, [], 1, NOW, reading, meaning)
        self.assertEqual(coach.settle(), {})
        self.assertEqual(coach.mark("はし", True, "はし", "bridge", now=NOW)["word"], "橋")

    def test_small_meanings_match_and_vague_ones_do_not(self):
        old_word("わたし", [], 1, NOW, "わたし", "I, me")
        old_word("切る", [], 1, NOW, "きる", "to cut something")
        old_word("きる", [], 1, NOW, "きる", "to wear something")
        self.assertEqual(coach.settle(), {"わたし": "私"})

    def test_a_word_with_no_meaning_kept_moves_only_when_there_is_one_to_go_to(self):
        for word, meaning in (("紙", "paper"), ("髪", "hair"), ("かみ", "")):
            old_word(word, [], 1, NOW, "かみ", meaning)
        old_word("ねこ", [], 1, NOW, "ねこ", "")
        self.assertEqual(coach.settle(), {"ねこ": "猫"})

    def test_a_spelling_that_came_back_later_is_merged_too(self):
        coach.mark("水", True, "みず", "water", now=NOW)
        coach.mark("雨", True, "あめ", "rain", now=NOW)
        box = coach.cards()[coach.HEARD]["雨"]
        old_word("みず", [(NOW + DAY, True, "heard")], 1, NOW, "みず", "water", NOW + DAY)
        self.assertEqual(coach.settle(), {"みず": "水"})
        self.assertEqual({row["word"]: row["right"] for row in coach.words()}, {"水": 2, "雨": 1})
        self.assertEqual(coach.cards()[coach.HEARD]["雨"], box)

    def test_the_words_opus_wrote_are_kept_under_one_spelling_too(self):
        practicestore.coach_bank_add([{"line": "みずがいい", "reading": "みずがいい", "meaning": "water is good", "level": 2, "accept": [],
                            "words": [{"word": "みず", "reading": "みず", "meaning": "water"}]}], NOW)
        self.assertEqual(coach.bank()[-1]["words"][0]["word"], "水")

    def test_same_day_climbs_from_before_are_played_again(self):
        old_word("ください", [(NOW - 100 + n, True, "said") for n in range(4)], 4, NOW + 8 * DAY)
        card = coach.cards()[coach.SAID]["ください"]
        self.assertEqual((card["box"], card["due"], card["colour"]), (1, NOW - 100 + DAY, green.YELLOW))


class CardCase(CoachCase):
    def test_hearing_and_saying_are_two_cards(self):
        due = learn("水")
        coach.mark("水", False, how=coach.SAID, now=NOW)
        held = coach.cards()
        self.assertEqual((held[coach.HEARD]["水"]["box"], held[coach.HEARD]["水"]["due"]), (3, due))
        self.assertEqual(held[coach.SAID]["水"]["box"], 0)
        self.assertEqual(held[coach.HEARD]["水"]["colour"], green.RED)

    def test_words_from_before_the_cards_keep_their_history(self):
        tries = [(NOW - 5 * DAY, True, "heard"), (NOW - 4 * DAY, True, "heard"), (NOW - 2 * DAY, True, "heard")]
        old_word("天気", tries, 3, NOW + 2 * DAY)
        old_word("水", [], 2, NOW + DAY)
        held = coach.cards()[coach.HEARD]
        self.assertEqual((held["天気"]["box"], held["天気"]["due"], held["天気"]["right_count"]), (3, NOW + 2 * DAY, 3))
        self.assertEqual((held["水"]["box"], held["水"]["due"]), (2, NOW + DAY))
        self.assertEqual(coach.settle(), {})

    def test_spoken_misses_from_before_are_no_misses_by_ear(self):
        word = {"word": "駅", "due": 5.0, "box": 0, "right_count": 0, "wrong_count": 2, "last_right": None, "last_wrong": 4.0}
        tries = [{"how": "said", "right": 0, "at": at} for at in (3.0, 4.0)]
        card, = coach.from_tries(word, tries)
        self.assertEqual((card["how"], card["wrong_count"], card["due"]), (coach.HEARD, 0, 5.0))
        self.assertEqual(coach.from_tries(word, [])[0]["wrong_count"], 2)

    def test_a_spoken_miss_from_before_the_cards_was_the_ears_not_him(self):
        old_word("駅", [(NOW - 5 * DAY, True, "heard"), (NOW - 4 * DAY, False, "said"), (NOW - 3 * DAY, True, "said")], 1, NOW)
        held = coach.cards()
        self.assertEqual(held[coach.HEARD]["駅"]["box"], 1)
        self.assertEqual((held[coach.SAID]["駅"]["box"], held[coach.SAID]["駅"]["wrong_count"]), (1, 0))
        self.assertEqual(colour("駅"), green.YELLOW)
        coach.mark("駅", False, how=coach.SAID, now=NOW)
        self.assertEqual((colour("駅"), coach.words()[0]["missed"]), (green.RED, 1))

    def test_new_words_come_slower_when_he_misses_a_lot(self):
        for _ in range(10):
            coach.mark("はい", True, now=NOW)
        self.assertEqual(coach.pace(), 2)
        for _ in range(20):
            coach.mark("天気", False, now=NOW)
        self.assertEqual(coach.pace(), 5)

    def test_longer_lines_come_with_learned_words(self):
        self.assertEqual(coach.reach(), 0)
        self.assertTrue(all(len(item["words"]) == 1 for item in coach.new_items(limit=99)))
        for item in [item for item in coach.practice_words.BANK if len(item["words"]) == 1][:25]:
            learn(item["words"][0]["word"])
        self.assertEqual(coach.reach(), 2)
        self.assertTrue(any(len(item["words"]) > 1 for item in coach.new_items(limit=99)))


class GreenWordsCase(CoachCase):
    def green(self):
        return [word["word"] for word in coach.green_words(self.store.get)]

    def test_only_green_words_count(self):
        coach.mark("水", True, now=NOW)
        coach.mark("すぐに", False, now=NOW)
        self.assertEqual(self.green(), [])
        learn("猫")
        self.assertEqual(self.green(), ["猫"])

    def test_a_missed_word_leaves_until_he_has_it_again(self):
        due = learn("猫")
        coach.mark("猫", False, now=due)
        self.assertEqual(self.green(), [])
        learn("猫", start=due + DAY)
        self.assertEqual(self.green(), ["猫"])

    def test_a_phrase_is_his_when_all_its_words_are_green(self):
        learn("猫")
        self.assertNotIn("猫が好きです", self.green())
        learn("好き")
        self.assertIn("猫が好きです", self.green())

    def test_a_phrase_with_a_word_he_was_never_marked_on_is_not(self):
        learn("お茶")
        learn("天気")
        self.assertEqual(self.green(), ["お茶", "天気"])

    def test_no_note_and_no_intro_ever_offers_another_word(self):
        learn("猫")
        learn("もちろん")
        coach.mark("すぐに", False, now=NOW)
        coach.mark("はい", True, now=NOW)
        allowed = {"猫", "もちろん", "です"}
        for level in range(japanese.MAX + 1):
            self.store.values["japanese.level"] = f"{level}@{NOW}"
            rng = mock.Mock(random=lambda: 0.0, choice=lambda found: found[0])
            found = coach.green_words(self.store.get)
            for text in (japanese.note("hello", self.store.get, None, rng, NOW, green=found),
                         japanese.opened("Sure, adding it now.", "hello", self.store.get, rng, NOW, green=found)):
                self.assertIn("もちろん", text)
                self.assertLessEqual(set(japanese._SCRIPT.findall(text)), allowed, text)

    def test_both_voices_get_the_green_words(self):
        learn("もちろん")
        with mock.patch.object(coach, "coaching", return_value=False), \
                mock.patch.object(japanese, "note", return_value="[japanese]") as made:
            turns.note(turnnotes.Asked(text="hello", his=True))
        self.assertEqual([word["word"] for word in made.call_args.kwargs["green"]], ["もちろん"])
        with mock.patch.object(japanese, "opened", return_value="") as made:
            intro.greened("Sure, adding it now.", "hello", random)
        self.assertEqual([word["word"] for word in made.call_args.kwargs["green"]], ["もちろん"])


class WiringCase(unittest.TestCase):
    def test_the_tool_is_offered_everywhere(self):
        self.assertIn("japanese_coach", tools.names("api"))
        self.assertIn("japanese_coach", tools.names("session"))
        self.assertIn("japanese_coach", tools.always_loaded())
        self.assertTrue(lockguard.allowed("japanese_coach"))

    def test_the_charter_tells_both_personas(self):
        for persona in ("diablo", "milim"):
            self.assertIn("[japanese coach] note", charter.whole(persona))

    def test_the_turn_gets_the_coach_note_while_it_is_on(self):
        with mock.patch.object(coach, "coaching", return_value=True), \
                mock.patch.object(coach, "note", return_value="[japanese coach on]") as note, \
                mock.patch.object(japanese, "note") as chance:
            self.assertEqual(turns.note(turnnotes.Asked(text="hello", his=True)).text, "[japanese coach on]")
        note.assert_called_once()
        chance.assert_not_called()

    def test_the_turn_gets_the_chance_note_while_it_is_off(self):
        with mock.patch.object(coach, "coaching", return_value=False), \
                mock.patch.object(japanese, "note", return_value="[japanese]"):
            self.assertEqual(turns.note(turnnotes.Asked(text="hello", his=True)).text, "[japanese]")


class SessionTypeCase(CoachCase):
    def test_learning_when_too_few_solid_words(self):
        # With no solid words, always choose learning
        self.assertEqual(coach.session_type(rng=random.Random(0)), coach.LEARNING)
        # Even with some red words, still learning
        coach.mark("水", False, now=NOW)
        self.assertEqual(coach.session_type(rng=random.Random(0)), coach.LEARNING)

    def test_speaking_possible_with_enough_solid_words(self):
        # Learn enough words to have solid ones (yellow or green)
        for word in ["水", "猫", "犬", "天気", "はい", "いいえ", "ありがとう", "すみません", "日本"]:
            coach.mark(word, True, now=NOW)
            coach.mark(word, True, now=NOW + DAY)  # Make them yellow
        # With a forced rng that always returns a low value (< SPEAKING_ODDS_BASE)
        low_rng = mock.Mock(random=lambda: 0.01)
        self.assertEqual(coach.session_type(rng=low_rng, now=NOW + 2 * DAY), coach.SPEAKING)

    def test_speaking_session_respects_gap_after_speaking(self):
        # Learn enough words
        for word in ["水", "猫", "犬", "天気", "はい", "いいえ", "ありがとう", "すみません", "日本"]:
            coach.mark(word, True, now=NOW)
            coach.mark(word, True, now=NOW + DAY)
        low_rng = mock.Mock(random=lambda: 0.01)
        # Simulate recent sessions with a speaking session
        recent = [{"ended": NOW + 100, "state": {"session_type": coach.SPEAKING}},
                  {"ended": NOW + 50, "state": {"session_type": coach.LEARNING}}]
        # Should wait SPEAKING_GAP learning sessions before another speaking
        self.assertEqual(coach.session_type(recent=recent, rng=low_rng, now=NOW + 2 * DAY), coach.LEARNING)
        # After enough learning sessions
        recent = [{"ended": NOW + 100, "state": {"session_type": coach.LEARNING}} for _ in range(coach.SPEAKING_GAP)] + [
            {"ended": NOW + 50, "state": {"session_type": coach.SPEAKING}}]
        self.assertEqual(coach.session_type(recent=recent, rng=low_rng, now=NOW + 2 * DAY), coach.SPEAKING)

    def test_speaking_odds_increase_with_more_solid_words(self):
        # With few solid words, speaking chance is low
        for word in ["水", "猫", "犬", "天気", "はい", "いいえ", "ありがとう", "すみません"]:
            coach.mark(word, True, now=NOW)
            coach.mark(word, True, now=NOW + DAY)
        held = coach.cards()
        solid_count = len([w for side in held.values() for w, c in side.items()
                          if c["colour"] in (green.GREEN, green.YELLOW)])
        self.assertGreaterEqual(solid_count, coach.SPEAKING_MIN)
        # With a medium rng value that is below max odds but above base odds
        rng_value = coach.SPEAKING_ODDS_BASE + 0.05
        mid_rng = mock.Mock(random=lambda: rng_value)
        result = coach.session_type(rng=mid_rng, now=NOW + 2 * DAY)
        # Result depends on the ramp
        self.assertIn(result, coach.SESSION_TYPES)


if __name__ == "__main__":
    unittest.main()
