import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import answering, brains, db, devices, events, lockguard, questions, server
from hub.parts.telegram import bot
from hub.parts.desktop import choicecards, choices, onscreen

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
SCREEN = {"x": 0, "y": 0, "w": 1920, "h": 1080}
WAKE = {
    "question": "What time should you get up every day?",
    "header": "Wake time",
    "options": [{"label": "Ten", "description": "Early"}, {"label": "Half past ten"}, {"label": "Eleven"}],
    "recommended": 2,
}
OWN_WORDS = "Let us make it a quarter past, starting tomorrow."


class Cards(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        choices._current.update(show="", question="", conv="")
        self.sent = []
        for patch in (mock.patch.object(events, "_deliver", side_effect=self.sent.append),
                      mock.patch("hub.parts.desktop.monitor.desktop_screen", return_value=SCREEN),
                      mock.patch.object(choices, "from_desk", return_value=True),
                      mock.patch.object(questions, "listeners", [self.listen])):
            patch.start()
            self.addCleanup(patch.stop)

    def listen(self, question):
        choicecards.on_question(question, start=lambda job: job())

    def ask(self, conv="main", **extra):
        question = questions.ask(conv, dict(WAKE, **extra), origin="desktop app")
        self.assertTrue(self.up(question["id"]))
        return question

    def up(self, question_id=None):
        found = []
        for row in onscreen.items():
            source = (onscreen.get(row["id"])["data"].get("source") or {}) if row["kind"] == "choices" else {}
            if source and (question_id is None or source.get("question") == question_id):
                found.append(row["id"])
        return found

    def cleared(self):
        return any(e.get("kind") == "screen" and (e.get("marks") or {}).get("clear") for e in self.sent)

    def assertDown(self):
        self.assertEqual(self.up(), [])
        self.assertTrue(self.cleared())


class TestSettled(Cards):
    def test_an_option_picked_takes_them_down(self):
        questions.choose(self.ask(), [2], source="desktop")
        self.assertDown()

    def test_an_answer_in_his_own_words_takes_them_down(self):
        questions.choose(self.ask(), [], OWN_WORDS, "voice")
        self.assertDown()

    def test_cancel_question_takes_them_down(self):
        self.ask()
        self.assertIsNotNone(questions.cancel("main"))
        self.assertDown()

    def test_a_newer_question_takes_the_old_cards_down(self):
        old = self.ask()
        new = self.ask(question="Which alarm sound?", header="Alarm")
        self.assertEqual(questions.get(old["id"])["state"], "superseded")
        self.assertEqual(self.up(old["id"]), [])
        self.assertEqual(len(self.up(new["id"])), 1)

    def test_expiry_takes_them_down(self):
        question = self.ask()
        questions.sweep(now=question["expires"] + 1)
        self.assertEqual(questions.get(question["id"])["state"], "expired")
        self.assertDown()

    def test_cards_drawn_again_after_a_restart_still_come_down(self):
        question = self.ask()
        choices._current.update(show="", question="", conv="")
        onscreen.hide(self.up()[0])
        onscreen.show(onscreen.items(history=True)[0]["id"])
        self.assertEqual(len(self.up(question["id"])), 1)
        self.sent.clear()
        questions.choose(question, [0], source="desktop")
        self.assertDown()


class TestLines(Cards):
    def test_a_telegram_line_that_is_no_answer_leaves_them_up(self):
        question = self.ask()
        answered, note = asyncio.run(bot.take_answer(mock.Mock(reply_to_message=None), "Give me a moment to think about this."))
        self.assertIsNone(answered)
        self.assertIn(question["id"], note)
        self.assertEqual(len(self.up(question["id"])), 1)

    def test_a_telegram_answer_in_his_own_words_takes_them_down(self):
        question = self.ask()
        with mock.patch.object(answering.jev, "choose", return_value={"answer": "own", "answer_confidence": 0.95}):
            answered, note = asyncio.run(bot.take_answer(mock.Mock(reply_to_message=None), OWN_WORDS))
        self.assertEqual(answered["answer"]["text"], OWN_WORDS)
        self.assertIsNone(note)
        self.assertEqual(questions.get(question["id"])["state"], "answered")
        self.assertDown()

    def test_a_telegram_option_number_answers_and_takes_them_down(self):
        question = self.ask()
        self.assertEqual(asyncio.run(bot.take_answer(mock.Mock(reply_to_message=None), "2"))[0]["id"], question["id"])
        self.assertDown()


class TestSpokenTurn(Cards):
    def setUp(self):
        super().setUp()
        for target in (server, devices):
            patch = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            patch.start()
            self.addCleanup(patch.stop)
        self.client = TestClient(server.app)

    def say(self, text, source="voice", guard=None):
        turn = brains.Turn(text="Eleven it is, sir.", backend="claude")
        with mock.patch.object(server.brains, "ask", mock.AsyncMock(return_value=turn)) as ask, \
                mock.patch.object(server, "publish"), \
                mock.patch.object(server.lockguard, "for_turn", return_value=guard or lockguard.Guard()):
            response = self.client.post("/v1/chat", headers=HEADERS, json={"text": text, "source": source})
        self.assertEqual(response.status_code, 200)
        return ask

    def test_a_spoken_answer_in_his_own_words_answers_and_takes_them_down(self):
        question = self.ask()
        with mock.patch.object(answering.jev, "choose", return_value={"answer": "own", "answer_confidence": 0.95}):
            ask = self.say(OWN_WORDS)
        self.assertIn("in his own words", ask.call_args.args[1])
        self.assertEqual(questions.get(question["id"])["state"], "answered")
        self.assertDown()

    def test_a_spoken_defer_leaves_the_question_and_its_cards_up(self):
        question = self.ask()
        ask = self.say("Give me a moment to think about this.")
        self.assertEqual(ask.call_args.args[1], "Give me a moment to think about this.")
        self.assertTrue(any(question["id"] in n and "does not answer" in n for n in ask.call_args.kwargs["notes"]))
        self.assertEqual(questions.get(question["id"])["state"], "pending")
        self.assertEqual(len(self.up(question["id"])), 1)

    def test_a_line_the_judge_could_not_read_leaves_them_up(self):
        question = self.ask()
        with mock.patch.object(answering.jev, "choose", side_effect=RuntimeError("down")):
            self.say("I was hoping for something in between")
        self.assertEqual(questions.get(question["id"])["state"], "pending")
        self.assertEqual(len(self.up(question["id"])), 1)

    def test_a_spoken_option_answers_and_takes_them_down(self):
        question = self.ask()
        self.say("3")
        self.assertEqual(questions.get(question["id"])["state"], "answered")
        self.assertDown()

    def test_a_line_from_another_agent_leaves_them_up(self):
        question = self.ask()
        self.say(OWN_WORDS, source="t3")
        self.assertEqual(len(self.up(question["id"])), 1)

    def test_an_answer_a_locked_desk_may_not_give_leaves_them_up(self):
        question = self.ask()
        self.say("3", guard=lockguard.Guard(kind="voice", screen="locked", restricted=True))
        self.assertEqual(questions.get(question["id"])["state"], "pending")
        self.assertEqual(len(self.up(question["id"])), 1)


if __name__ == "__main__":
    unittest.main()
