import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import agent, brains, charter, coach, db, lockguard, mcp_server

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
        self.assertIn("coach mode on", said)
        self.assertIn("first practice line", said)
        coach.tool({"action": "off"}, self.store.get, self.store.put, NOW)
        self.assertFalse(coach.coaching(self.store.get))

    def test_a_right_word_climbs_the_boxes_and_a_missed_one_comes_back_tomorrow(self):
        row = coach.mark("天気", True, "てんき", "weather", now=NOW)
        self.assertEqual((row["box"], row["due"]), (1, NOW + DAY))
        row = coach.mark("天気", True, now=NOW + DAY)
        self.assertEqual((row["box"], row["due"]), (2, NOW + 3 * DAY))
        self.assertEqual((row["reading"], row["meaning"]), ("てんき", "weather"))
        row = coach.mark("天気", False, now=NOW + 3 * DAY)
        self.assertEqual(row["box"], 0)
        self.assertEqual(row["due"], NOW + 3 * DAY + coach.MISSED_S)
        self.assertEqual((row["right_count"], row["wrong_count"]), (2, 1))
        self.assertEqual(row["last_wrong"], NOW + 3 * DAY)
        tries = db._conn.execute("SELECT right FROM japanese_tries WHERE word = '天気' ORDER BY at").fetchall()
        self.assertEqual([t[0] for t in tries], [1, 1, 0])

    def test_the_top_box_stays_the_top(self):
        box = len(coach.DAYS)
        self.assertEqual(coach.schedule(box, True, NOW), (box, NOW + coach.DAYS[-1] * DAY))

    def test_the_note_names_due_words_lowest_box_first(self):
        coach.mark("はい", True, "", "yes", now=NOW - 10 * DAY)
        coach.mark("天気", False, "てんき", "weather", now=NOW - DAY)
        coach.mark("猫", True, "ねこ", "cat", now=NOW)
        self.store.values["japanese.coach"] = "on"
        note = coach.note("next one", self.store.get, self.store.put, NOW)
        self.assertTrue(note.startswith("[japanese coach on, level 0 of 5"))
        self.assertIn("天気 (てんき, weather; missed yesterday", note)
        self.assertLess(note.index("天気"), note.index("はい"))
        self.assertNotIn("猫", note)

    def test_nothing_due_asks_for_a_new_word(self):
        self.store.values["japanese.coach"] = "on"
        self.assertIn("one new word", coach.note("ok", self.store.get, self.store.put, NOW))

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
        self.assertEqual(db.japanese_counts(NOW + 2 * DAY), {"words": 2, "due": 2})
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
        self.assertIn("1 words practised, 1 due again", said)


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
