import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import agent, brains, charter, coach, db, japanese, lockguard, mcp_server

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
        self.assertIsNone(db.japanese_word("水"))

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
        self.assertIn("1 words practised, 0 learned by ear, 0 learned to say, 1 due again", said)


def learn(word, how=coach.HEARD, start=NOW - 60 * DAY, times=coach.LEARNED):
    at = start
    for _ in range(times):
        at = coach.mark(word, True, how=how, now=at)["due"]
    return at


class CardCase(CoachCase):
    def state(self, word, how=coach.HEARD):
        return coach.state_of(coach.cards()[how].get(word))

    def test_new_then_learning_then_learned(self):
        self.assertEqual(self.state("水"), coach.NEW)
        coach.mark("水", True, now=NOW)
        self.assertEqual(self.state("水"), coach.LEARNING)
        learn("猫")
        self.assertEqual(self.state("猫"), coach.LEARNED_STATE)
        coach.mark("猫", False, now=NOW)
        self.assertEqual(self.state("猫"), coach.LEARNING)

    def test_hearing_and_saying_are_two_cards(self):
        learn("水")
        coach.mark("水", False, how=coach.SAID, now=NOW)
        self.assertEqual(self.state("水"), coach.LEARNED_STATE)
        self.assertEqual(self.state("水", coach.SAID), coach.LEARNING)

    def old_word(self, word, tries, box, due):
        right = sum(1 for _, ok, _ in tries if ok)
        db._conn.execute("INSERT INTO japanese_words (word, reading, meaning, box, due, right_count, wrong_count, added)"
                         " VALUES (?, '', 'x', ?, ?, ?, ?, ?)", (word, box, due, right, len(tries) - right, NOW - 9 * DAY))
        for at, ok, how in tries:
            db._conn.execute("INSERT INTO japanese_tries (word, at, right, how) VALUES (?, ?, ?, ?)", (word, at, int(ok), how))
        db._conn.commit()

    def test_words_from_before_the_cards_keep_their_history(self):
        tries = [(NOW - 5 * DAY, True, "heard"), (NOW - 4 * DAY, True, "heard"), (NOW - 2 * DAY, True, "heard")]
        self.old_word("天気", tries, 3, NOW + 2 * DAY)
        self.old_word("水", [], 2, NOW + DAY)
        held = coach.cards()[coach.HEARD]
        self.assertEqual((held["天気"]["box"], held["天気"]["due"], held["天気"]["right_count"]), (3, NOW + 2 * DAY, 3))
        self.assertEqual((held["水"]["box"], held["水"]["due"]), (2, NOW + DAY))
        self.assertEqual(coach.upgrade(), 0)

    def test_spoken_misses_from_before_are_no_misses_by_ear(self):
        word = {"word": "駅", "due": 5.0, "box": 0, "right_count": 0, "wrong_count": 2, "last_right": None, "last_wrong": 4.0}
        tries = [{"how": "said", "right": 0, "at": at} for at in (3.0, 4.0)]
        card, = coach.from_tries(word, tries)
        self.assertEqual((card["how"], card["wrong_count"], card["due"]), (coach.HEARD, 0, 5.0))
        self.assertEqual(coach.from_tries(word, [])[0]["wrong_count"], 2)

    def test_a_spoken_miss_from_before_the_cards_was_the_ears_not_him(self):
        self.old_word("駅", [(NOW - 5 * DAY, True, "heard"), (NOW - 4 * DAY, False, "said"), (NOW - 3 * DAY, True, "said")], 1, NOW)
        held = coach.cards()
        self.assertEqual(held[coach.HEARD]["駅"]["box"], 1)
        self.assertEqual((held[coach.SAID]["駅"]["box"], held[coach.SAID]["駅"]["wrong_count"]), (1, 0))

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


class KnownCase(CoachCase):
    def known(self):
        return coach.known(self.store.get, NOW)

    def test_only_completed_words_count(self):
        coach.mark("水", True, now=NOW)
        self.assertEqual(self.known(), [])
        learn("猫")
        self.assertEqual(self.known(), ["猫"])

    def test_a_missed_word_leaves_until_he_has_it_again(self):
        due = learn("猫")
        coach.mark("猫", False, now=due)
        self.assertEqual(self.known(), [])
        learn("猫", start=due + DAY)
        self.assertEqual(self.known(), ["猫"])

    def test_the_words_of_finished_levels_count_and_of_this_one_do_not(self):
        self.store.values["japanese.level"] = f"1@{NOW}"
        self.assertIn("ありがとう", self.known())
        self.assertNotIn("了解", self.known())
        coach.mark("ありがとう", False, now=NOW)
        self.assertNotIn("ありがとう", self.known())

    def test_a_phrase_is_his_when_all_its_words_are(self):
        learn("猫")
        self.assertNotIn("猫が好きです", self.known())
        learn("好き")
        self.assertIn("猫が好きです", self.known())

    def test_the_ordinary_note_draws_on_them_for_both(self):
        note = japanese.note("ありがとう", self.store.get, self.store.put, now=NOW, known=["猫", "水"])
        self.assertIn("Use only words he has completed in practice, such as 猫, 水.", note)
        self.assertNotIn("大丈夫", note)
        with mock.patch.object(brains.coach, "coaching", return_value=False), \
                mock.patch.object(brains.coach, "known", return_value=["猫"]), \
                mock.patch.object(brains.japanese, "note", return_value="[japanese]") as made:
            brains.japanese_note("hello")
        self.assertEqual(made.call_args.kwargs["known"], ["猫"])

    def test_the_intro_line_leaves_out_a_missed_word(self):
        rng = mock.Mock(random=lambda: 0.0, sample=lambda words, n: list(words)[:n])
        self.assertIn("はい", japanese.intro_line("hi", self.store.get, rng, NOW))
        self.assertNotIn("はい", japanese.intro_line("hi", self.store.get, rng, NOW, missed={"はい"}))


class WiringCase(unittest.TestCase):
    def test_the_tool_is_offered_everywhere(self):
        self.assertIn("japanese_coach", [t["function"]["name"] for t in agent.TOOLS])
        self.assertIn("japanese_coach", mcp_server.SHARED)
        self.assertIn("japanese_coach", mcp_server.ALWAYS_LOADED)
        self.assertIn("japanese_coach", lockguard.SAFE_HOUSE)

    def test_the_charter_tells_both_personas(self):
        for persona in ("diablo", "milim"):
            self.assertIn("[japanese coach] note", charter.charter(persona))

    def test_the_turn_gets_the_coach_note_while_it_is_on(self):
        with mock.patch.object(brains.coach, "coaching", return_value=True), \
                mock.patch.object(brains.coach, "note", return_value="[japanese coach on]") as note, \
                mock.patch.object(brains.japanese, "note") as chance:
            self.assertEqual(brains.japanese_note("hello"), "[japanese coach on]")
        note.assert_called_once()
        chance.assert_not_called()

    def test_the_turn_gets_the_chance_note_while_it_is_off(self):
        with mock.patch.object(brains.coach, "coaching", return_value=False), \
                mock.patch.object(brains.japanese, "note", return_value="[japanese]"):
            self.assertEqual(brains.japanese_note("hello"), "[japanese]")


if __name__ == "__main__":
    unittest.main()
