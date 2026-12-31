"""A line said to a locked phone (docs/api.md, "Where a line came from"): held to what the locked desk may do."""

import json
import unittest
from unittest import mock

from hub import approval, brains, db, devices, lockguard, questions, risky, server
from tests import test_message_origin

ASK = {"question": "Shall I delete the old lamp notes?", "options": [{"label": "Yes, delete them"}, {"label": "No, keep the notes"}]}
SAID = {"source": "phone", "client": "assist", "input": "voice"}


class TestLockedPhone(test_message_origin.Base):
    chat = test_message_origin.TestChat.chat

    def setUp(self):
        super().setUp()
        self.client = test_message_origin.TestClient(server.app)
        db.create_device("Test Fold", devices._hash("device-token"))
        self.headers = {"X-Diablo-Token": "device-token"}
        read = mock.patch.object(server, "read_lock", lockguard.for_turn)
        read.start()
        self.addCleanup(read.stop)

    def answered(self, said, **body):
        asked = questions.ask("main", ASK)
        kwargs, out = self.chat(self.headers, text=said, **SAID, **body)
        return questions.get(asked["id"])["state"], kwargs, out

    def test_the_turn_is_restricted_and_the_line_keeps_the_lock(self):
        kwargs, out = self.chat(self.headers, text="what is in my mail", locked=True, **SAID)
        self.assertEqual(kwargs["origin"], "phone assistant with its screen locked on Test Fold")
        self.assertTrue(lockguard.for_turn(kwargs["origin"]).restricted)
        lock = db.get_message(out["user_id"])["meta"]["origin"]["attached"][0]
        self.assertEqual((lock["kind"], lock["value"]), ("lock", "Locked"))

    def test_an_open_phone_and_one_that_does_not_say_are_as_before(self):
        for body in ({"locked": False}, {"locked": None}, {}):
            kwargs, out = self.chat(self.headers, text="what is in my mail", **body, **SAID)
            self.assertEqual(kwargs["origin"], "phone assistant on Test Fold")
            self.assertFalse(lockguard.for_turn(kwargs["origin"]).restricted)
            self.assertNotIn("lock", [each["kind"] for each in db.get_message(out["user_id"])["meta"]["origin"]["attached"]])

    def test_a_question_waits_until_the_phone_is_open(self):
        self.assertEqual(self.answered("Yes, delete them", locked=True)[0], "pending")
        self.assertEqual(self.answered("Yes, delete them", locked=False)[0], "answered")
        self.assertEqual(self.answered("Yes, delete them")[0], "answered")

    def test_a_harmless_question_is_answered(self):
        asked = questions.ask("main", {"question": "Tea or coffee?", "harmless": True, "options": [{"label": "Tea"}, {"label": "Coffee"}]})
        self.chat(self.headers, text="Tea", locked=True, **SAID)
        self.assertEqual(questions.get(asked["id"])["state"], "answered")

    def test_an_order_said_to_a_locked_screen_is_no_yes_of_his(self):
        action = risky.found("Bash", {"command": "gh pr merge 12 -R acme/lamp"})[0]
        for locked, counts in ((True, False), (False, True)):
            _, out = self.chat(self.headers, text="merge pull request 12 in acme/lamp", locked=locked, **SAID)
            path = lockguard.turn_path("main")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"message": out["user_id"]}))
            self.assertEqual(bool(approval.given(action, "main")), counts)


if __name__ == "__main__":
    unittest.main()
