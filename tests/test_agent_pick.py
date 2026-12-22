import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import brains, db, devices, personas, questions, selfrestart, server
from hub.parts.workout import cardwords
from hub.parts.desktop import interview
from hub.parts.workout import workout

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
EVERYDAY = "remind me to buy milk"
SERIOUS = "check the CI on the hub"


class TestPicked(unittest.TestCase):
    def test_automatic_picks_nobody(self):
        for agent in (None, "", "auto", "raphael"):
            self.assertIsNone(personas.picked("Milim, lights off", agent), agent)

    def test_the_picked_one_gets_every_subject(self):
        for line in (EVERYDAY, SERIOUS, "and tomorrow?"):
            self.assertEqual(personas.picked(line, "diablo"), personas.DIABLO, line)
            self.assertEqual(personas.picked(line, "milim"), personas.MILIM, line)

    def test_a_name_that_opens_the_line_wins(self):
        self.assertEqual(personas.picked("Milim, lights off", "diablo"), personas.MILIM)
        self.assertEqual(personas.picked("hey Diablo, lights off", "milim"), personas.DIABLO)
        self.assertEqual(personas.picked("tell Diablo hello", "milim"), personas.MILIM)


class TestAgentPick(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        personas.spoke(personas.DIABLO, at=0)
        self.addCleanup(personas.spoke, personas.DIABLO, 0)
        self.client = TestClient(server.app)

    def chat(self, text, source="phone", **body):
        ask = mock.AsyncMock(return_value=brains.Turn(text="Done.", backend="claude"))
        with mock.patch.object(server.brains, "ask", ask), mock.patch.object(server, "publish"):
            response = self.client.post("/v1/chat", headers=HEADERS, json={"text": text, "source": source, **body})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json(), ask

    def answers(self, text, **body):
        out, ask = self.chat(text, **body)
        self.assertEqual(ask.call_args.kwargs["persona"], out["persona"])
        self.assertEqual(db.get_message(out["user_id"])["meta"]["persona"], out["persona"])
        return out["persona"]

    def test_without_a_pick_the_hub_decides_as_before(self):
        self.assertEqual(self.answers(EVERYDAY), personas.MILIM)
        self.assertEqual(self.answers(SERIOUS), personas.DIABLO)
        self.assertEqual(self.answers("Milim, " + SERIOUS), personas.MILIM)

    def test_the_picked_one_answers_whatever_the_subject(self):
        for source in ("phone", "web"):
            self.assertEqual(self.answers(EVERYDAY, source=source, agent="diablo"), personas.DIABLO)
            self.assertEqual(self.answers(SERIOUS, source=source, agent="milim"), personas.MILIM)

    def test_a_name_moves_one_line_and_the_pick_holds_for_the_next(self):
        self.assertEqual(self.answers("Diablo, " + EVERYDAY, agent="milim"), personas.DIABLO)
        self.assertEqual(self.answers(SERIOUS, agent="milim"), personas.MILIM)

    def test_an_unknown_agent_is_automatic(self):
        self.assertEqual(self.answers(EVERYDAY, agent="raphael"), personas.MILIM)

    def test_a_pick_is_no_spoken_turn(self):
        _, ask = self.chat(EVERYDAY, agent="milim")
        self.assertNotIn("his_line", ask.call_args.kwargs)
        self.assertNotIn("intro_gate", ask.call_args.kwargs)

    def test_a_reply_to_the_other_ones_line_goes_to_the_pick(self):
        first, _ = self.chat(EVERYDAY)
        self.assertEqual(first["persona"], personas.MILIM)
        self.assertEqual(self.answers("make it two", reply_to=first["id"], agent="diablo"), personas.DIABLO)

    def test_a_line_answers_only_the_picked_ones_questions(self):
        asked = questions.ask("main", {"question": "Which colour shall the lamp be?", "options": ["Red", "Blue"]}, persona=personas.DIABLO)
        self.assertEqual(self.answers("Blue", agent="milim"), personas.MILIM)
        self.assertEqual(questions.get(asked["id"])["state"], "pending")
        out, ask = self.chat("Blue", agent="diablo")
        self.assertEqual(out["persona"], personas.DIABLO)
        self.assertEqual(questions.get(asked["id"])["state"], "answered")
        self.assertIn(asked["id"], ask.call_args.args[1])

    def test_diablos_interview_only_takes_lines_said_to_him(self):
        found = {"interview": {"id": "i1"}, "reply": "Noted.", "say": "", "done": False}
        with mock.patch.object(interview, "answer", return_value=found) as answered:
            self.assertEqual(self.answers("my friends", agent="milim"), personas.MILIM)
            answered.assert_not_called()
            self.assertEqual(self.chat("my friends", agent="diablo")[0]["interview"], "i1")

    def test_a_workout_card_command_stays_with_the_pick(self):
        with mock.patch.object(selfrestart, "ears_view", return_value={"age": 1}), \
                mock.patch.object(workout, "card_turn", return_value=cardwords.SAY["paused"]):
            self.assertEqual(self.chat("pause", agent="milim")[0]["persona"], personas.MILIM)
            self.assertEqual(self.chat("pause")[0]["persona"], personas.DIABLO)


if __name__ == "__main__":
    unittest.main()
