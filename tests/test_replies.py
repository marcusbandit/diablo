import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import brains, context, db, devices, personas, replies, server

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}


class ReplyCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        self.client = TestClient(server.app)

    def chat(self, text="hi", reply="Done.", fail=False, **body):
        turn = brains.Turn(text=reply, backend="claude")
        ask = mock.AsyncMock(side_effect=RuntimeError("down")) if fail else mock.AsyncMock(return_value=turn)
        with mock.patch.object(server.brains, "ask", ask), mock.patch.object(server, "publish"):
            response = self.client.post("/v1/chat", headers=HEADERS, json={"text": text, "source": "phone", **body})
        return response, ask

    def turn(self, text, reply, client_id, **body):
        response, _ = self.chat(text, reply, client_id=client_id, **body)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()


class TestReplyTurn(ReplyCase):
    def test_a_reply_keeps_a_link_and_the_turn_gets_the_original_in_full(self):
        long = "Your flight leaves at 07:40 from gate B12. " * 20
        first = self.turn("When do I fly?", long, "c1")
        response, ask = self.chat("Move this an hour later", "Moved.", client_id="c2", reply_to=first["id"])
        self.assertEqual(response.status_code, 200, response.text)
        stored = db.get_message(response.json()["user_id"])
        link = stored["meta"]["reply_to"]
        self.assertEqual(link["id"], first["id"])
        self.assertEqual(link["speaker"], "diablo")
        self.assertEqual(link["source"], "phone")
        self.assertLessEqual(len(link["excerpt"]), replies.EXCERPT_CHARS)
        self.assertTrue(link["excerpt"].startswith("Your flight leaves"))
        note = ask.call_args.kwargs["notes"][-1]
        self.assertIn(f"message #{first['id']}", note)
        self.assertIn("your own message", note)
        self.assertIn("from phone", note)
        self.assertIn(long.strip(), note)
        self.assertEqual(ask.call_args.args[1], "Move this an hour later")

    def test_the_turn_reads_the_original_by_id_not_the_excerpt(self):
        first = self.turn("hi", "First words.", "c1")
        with db._lock:
            db._conn.execute("UPDATE messages SET text = ? WHERE id = ?", ("Words changed after the link was made.", first["id"]))
            db._conn.commit()
        _, ask = self.chat("What about this?", client_id="c2", reply_to=first["id"])
        self.assertIn("Words changed after the link was made.", ask.call_args.kwargs["notes"][-1])

    def test_a_reply_to_his_own_line_says_so(self):
        first = self.turn("Buy oat milk", "Noted.", "c1")
        _, ask = self.chat("Make it two", client_id="c2", reply_to=first["user_id"])
        note = ask.call_args.kwargs["notes"][-1]
        self.assertIn("a message of his own", note)
        self.assertIn("Buy oat milk", note)
        self.assertEqual(db.get_message(db.get_messages(10)[-2]["id"])["meta"]["reply_to"]["speaker"], "marcus")

    def test_only_a_message_in_the_same_conversation_can_be_replied_to(self):
        first = self.turn("hi", "hello", "c1")
        for bad in (9999,):
            response, ask = self.chat("x", reply_to=bad, client_id="c2")
            self.assertEqual(response.status_code, 404)
            ask.assert_not_called()
        response, ask = self.chat("x", reply_to=first["id"], section="workout", client_id="c3")
        self.assertEqual(response.status_code, 404)
        ask.assert_not_called()

    def test_a_failed_turn_keeps_no_reply_line(self):
        first = self.turn("hi", "hello", "c1")
        before = len(db.get_messages(50))
        response, _ = self.chat("about that", reply_to=first["id"], client_id="c2", fail=True)
        self.assertEqual(response.status_code, 502)
        self.assertEqual(len(db.get_messages(50)), before)

    def test_answer_again_keeps_the_reply(self):
        first = self.turn("hi", "Your table is at eight.", "c1")
        second = self.turn("Make this nine", "Done.", "c2", reply_to=first["id"])
        response, ask = self.chat("Make this nine", "Moved to nine.", client_id="g1", regenerates=second["id"])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(any("Your table is at eight." in n for n in ask.call_args.kwargs["notes"]))

    def test_an_edit_keeps_the_quote_of_the_line_it_replaces(self):
        first = self.turn("hi", "Your table is at eight.", "c1")
        second = self.turn("Make this nine", "Done.", "c2", reply_to=first["id"])
        response, ask = self.chat("Make this half past nine", "Moved.", client_id="c3", edits=second["user_id"])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(db.get_message(response.json()["user_id"])["meta"]["reply_to"]["id"], first["id"])
        self.assertIn("Your table is at eight.", ask.call_args.kwargs["notes"][-1])

    def test_a_retry_is_answered_even_when_the_quoted_line_is_gone(self):
        first = self.turn("hi", "hello", "c1")
        one = self.turn("this one", "Yes.", "c2", reply_to=first["id"])
        db.delete_message(first["id"])
        response, ask = self.chat("this one", client_id="c2", reply_to=first["id"])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["id"], one["id"])
        ask.assert_not_called()

    def test_the_same_client_id_answers_from_what_is_stored(self):
        first = self.turn("hi", "hello", "c1")
        one = self.turn("this one", "Yes.", "c2", reply_to=first["id"])
        response, ask = self.chat("this one", client_id="c2", reply_to=first["id"])
        self.assertEqual(response.json()["id"], one["id"])
        ask.assert_not_called()

    def test_history_carries_the_link(self):
        first = self.turn("hi", "hello", "c1")
        self.turn("about that", "Yes.", "c2", reply_to=first["id"])
        lines = self.client.get("/v1/sections/diablo/messages", headers=HEADERS).json()["messages"]
        linked = [m for m in lines if (m.get("meta") or {}).get("reply_to")]
        self.assertEqual(len(linked), 1)
        self.assertEqual(linked[0]["meta"]["reply_to"]["id"], first["id"])
        lines = self.client.get("/v1/history?limit=10", headers=HEADERS).json()["messages"]
        self.assertEqual([m["reply_to"]["id"] for m in lines if m.get("reply_to")], [first["id"]])


class TestReplyPersona(ReplyCase):
    def test_a_reply_to_milims_line_goes_to_her(self):
        first = db.add_message("phone", "assistant", "Water, now.", {"section": "diablo", "persona": "milim"})
        response, ask = self.chat("Already did this", client_id="c1", reply_to=first)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(ask.call_args.kwargs["persona"], "milim")
        self.assertIn("your own message", ask.call_args.kwargs["notes"][-1])

    def test_naming_the_other_one_wins(self):
        first = db.add_message("phone", "assistant", "Water, now.", {"section": "diablo", "persona": "milim"})
        _, ask = self.chat("Diablo, is this right?", client_id="c1", reply_to=first)
        self.assertEqual(ask.call_args.kwargs["persona"], "diablo")
        self.assertIn("a message from Milim", ask.call_args.kwargs["notes"][-1])

    def test_persona_for_leaves_his_own_lines_to_routing(self):
        mine = {"id": 1, "role": "user", "text": "x", "meta": {}}
        self.assertIsNone(replies.persona_for(mine, "and this"))
        self.assertIsNone(replies.persona_for(None, "and this"))
        theirs = {"id": 2, "role": "assistant", "text": "x", "meta": {"persona": "milim"}}
        self.assertEqual(replies.persona_for(theirs, "and this"), personas.MILIM)
        self.assertIsNone(replies.persona_for(theirs, "and this", addressed="diablo"))


class TestReplyWords(unittest.TestCase):
    def test_files_with_no_words_are_named(self):
        message = {"id": 3, "role": "user", "text": replies.ATTACHED_ONLY, "ts": 1, "source": "phone",
                   "meta": {"attachments": [{"id": "f1", "name": "receipt.jpg"}]}}
        self.assertEqual(replies.excerpt(message), "Attached: receipt.jpg")
        self.assertIn("Attached: receipt.jpg", replies.note(message, "diablo", now=100))

    def test_cards_are_named_in_the_note(self):
        message = {"id": 4, "role": "assistant", "text": "Here it is.", "ts": time.time() - 120, "source": "telegram",
                   "meta": {"section": "workout", "objects": [{"kind": "mail", "subject": "Your order"}]}}
        note = replies.note(message, "diablo")
        self.assertIn("mail card \"Your order\"", note)
        self.assertIn("from telegram, section workout", note)
        self.assertIn("2 min ago", note)

    def test_a_code_the_hub_told_him_is_not_quoted(self):
        message = {"id": 5, "role": "assistant", "text": "Example: 318274 is your Example login code.", "ts": 1, "source": "hub",
                   "meta": {"objects": [{"kind": "mail", "subject": "318 274 is your code", "code": "318274"}]}}
        note = replies.note(message, "diablo", now=100)
        self.assertIn("(left out) is your Example login code", note)
        self.assertNotIn("274", note)

    def test_the_rolling_window_shows_what_a_line_replied_to(self):
        turn = {"said": "make it nine", "reply": "Done.", "age": 30, "source": "phone", "section": "diablo",
                "replying": {"id": 7, "speaker": "milim", "excerpt": "Your table is at eight."}}
        line = context._turn_line(turn, True, me="diablo")
        self.assertIn("replying to Milim's #7 \"Your table is at eight.\"", line)
        self.assertIn("your #7", context._turn_line(turn, True, me="milim"))


if __name__ == "__main__":
    unittest.main()
