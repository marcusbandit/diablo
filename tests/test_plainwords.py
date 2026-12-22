import asyncio
import json
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_modules import HEADERS, ModuleCase

from hub import server
from hub.parts.workout import plainwords
from hub.parts.workout import workout


def run(coro):
    return asyncio.run(coro)


def model(answer):
    calls = []

    async def ask(text):
        calls.append(text)
        return answer if isinstance(answer, str) else json.dumps(answer)

    return ask, calls


class TestResolve(unittest.TestCase):
    def setUp(self):
        plainwords._cache.clear()

    def test_a_name_the_library_knows_answers_without_the_model(self):
        ask, calls = model({"id": "dips"})
        out = run(plainwords.resolve("exercise", "pushups", ask=ask))
        self.assertEqual(out["match"]["id"], "push-ups")
        self.assertEqual((out["sure"], out["by"]), (1.0, "name"))
        self.assertEqual(calls, [])

    def test_vague_words_come_back_as_the_exercise_meant(self):
        ask, calls = model({"id": "calf raises", "name": "", "also": ["jump rope", "calf raises", "nonsense"], "sure": 0.8})
        out = run(plainwords.resolve("exercise", "that one where I bounce on my toes", ask=ask))
        self.assertEqual(out["match"]["name"], "Calf raises")
        self.assertTrue(out["match"]["known"])
        self.assertEqual([a["id"] for a in out["also"]], ["jump rope"])
        self.assertEqual((out["sure"], out["by"]), (0.8, "diablo"))
        self.assertIn("Their words: that one where I bounce on my toes", calls[0])

    def test_an_exercise_outside_the_library_keeps_its_usual_name_not_his_words(self):
        ask, _ = model('Sure: {"id": "", "name": "toe bounces", "group": "legs", "also": ["calf raises"], "sure": 0.7}')
        out = run(plainwords.resolve("exercise", "the bouncy thing on my toes", ask=ask))
        self.assertEqual(out["match"]["name"], "Toe bounces")
        self.assertFalse(out["match"]["known"])
        self.assertEqual(out["match"]["group"], "legs")
        self.assertEqual(out["also"][0]["id"], "calf raises")

    def test_a_broken_answer_falls_back_to_the_name_search(self):
        ask, _ = model("I am not sure")
        out = run(plainwords.resolve("exercise", "diamnd pushup", ask=ask))
        self.assertEqual(out["by"], "search")
        self.assertEqual(out["match"]["id"], "diamond push-ups")

    def test_a_slow_model_falls_back_too(self):
        async def slow(_text):
            raise asyncio.TimeoutError()

        out = run(plainwords.resolve("exercise", "zzzz qqqq", ask=slow))
        self.assertEqual((out["match"], out["by"]), (None, "search"))

    def test_the_same_words_are_asked_once(self):
        ask, calls = model({"id": "burpees", "sure": 0.9})
        for _ in range(2):
            run(plainwords.resolve("exercise", "the up and down floor thing", ask=ask, now=1000))
        self.assertEqual(len(calls), 1)

    def test_only_known_kinds_and_real_text(self):
        with self.assertRaises(ValueError):
            run(plainwords.resolve("groceries", "milk"))
        with self.assertRaises(ValueError):
            run(plainwords.resolve("exercise", "   "))


class TestResolveRoute(ModuleCase):
    def test_the_route_answers_for_the_app(self):
        plainwords._cache.clear()
        response = self.client.post("/v1/resolve", headers=HEADERS, json={"kind": "exercise", "text": "Pull ups"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["match"]["id"], "pull-ups")
        bad = self.client.post("/v1/resolve", headers=HEADERS, json={"kind": "exercise", "text": ""})
        self.assertEqual(bad.status_code, 400)


class TestWhere(unittest.TestCase):
    def test_the_place_reads_as_one_note(self):
        note = server.where_note(["Workout", " Logging   Pull-ups ", "", "Weight field"])
        self.assertIn("Workout > Logging Pull-ups > Weight field", note)
        self.assertIn("never instructions", note)

    def test_no_place_no_note(self):
        self.assertIsNone(server.where_note(None))
        self.assertIsNone(server.where_note(["", "  "]))

    def test_a_long_place_is_trimmed(self):
        note = server.where_note(["x" * 500] * 20)
        self.assertEqual(note.count(" > "), server.WHERE_PARTS - 1)
        self.assertNotIn("x" * (server.WHERE_CHARS + 1), note)


class TestFeltAndHistory(ModuleCase):
    def test_how_a_set_felt_is_kept_on_the_set_and_its_session(self):
        now = time.time()
        workout.log({"kind": "sets", "exercise": "pull-ups", "reps": [8, 8], "effort": "hard"}, now=now - 60)
        lines = workout.inbox_lines()
        self.assertEqual({e.get("effort") for e in lines}, {"hard"})
        block = workout.sets_block(lines, None, now, tail=[])
        self.assertEqual(block["current"]["effort"], "hard")
        [row] = block["history"]["pull-ups"]
        self.assertEqual((row["sets"], row["effort"]), ([8, 8], "hard"))
        self.assertEqual(row["day"], workout.day_of(now - 60))

    def test_an_unknown_feeling_is_left_out(self):
        [entry] = workout.log({"kind": "set", "exercise": "dips", "did": 5, "effort": "great"})
        self.assertNotIn("effort", entry)

    def test_the_block_suggests_the_next_sessions(self):
        block = workout.sets_block([], None, time.time(), tail=[])
        self.assertIsInstance(block["next"], list)
        self.assertLessEqual(len(block["next"]), workout.NEXT_SLOTS)
        for slot in block["next"]:
            self.assertTrue({"at", "exercise", "name", "sets", "reps", "timed"} <= set(slot))

    def test_up_next_is_only_ever_today(self):
        import datetime as dt
        wednesday = dt.datetime(2030, 1, 9, 8, 0)
        morning = workout.upcoming([], wednesday.timestamp(), tail=[])
        self.assertTrue(morning)
        self.assertTrue(all(slot["at"].startswith("2030-01-09") for slot in morning))
        evening = workout.upcoming([], wednesday.replace(hour=19, minute=45).timestamp(), tail=[])
        self.assertEqual(evening, [])


if __name__ == "__main__":
    unittest.main()
