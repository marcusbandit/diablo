"""Replies the phone app reads aloud by itself (#617): what the brain is told, and what the phone may report."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from hub import brains, charter, character, cues, db, devices, lockguard, origin, personas, questions, server, sumup

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
PHONE = {"X-Diablo-Token": "device-phone"}
LAPTOP = {"X-Diablo-Token": "device-laptop"}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db.init(str(Path(tmp.name) / "diablo.db"))
        for target in (server, devices):
            patch = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            patch.start()
            self.addCleanup(patch.stop)
        db.create_device("Test Fold", devices._hash("device-phone"))
        db.create_device("Test laptop", devices._hash("device-laptop"))
        self.client = TestClient(server.app)


class TestTurn(Base):
    def chat(self, headers=PHONE, reply="Done.", **body):
        ask = mock.AsyncMock(return_value=brains.Turn(text=cues.read(reply), backend="claude"))
        with mock.patch.object(server.brains, "ask", ask), mock.patch.object(server, "publish"):
            response = self.client.post("/v1/chat", headers=headers, json={"text": "hi", "source": "phone", **body})
        self.assertEqual(response.status_code, 200, response.text)
        return ask.call_args.kwargs, response.json()

    def test_a_typed_line_with_it_on_tells_the_brain_the_answer_is_read_aloud(self):
        kwargs, out = self.chat(aloud=True)
        line = kwargs["notes"][0]
        self.assertTrue(line.startswith("(Came in typed through the phone app on Test Fold."), line)
        self.assertIn("read aloud to him", line)
        self.assertIn("not as a transcript", line)
        stored = db.get_message(out["user_id"])["meta"]["origin"]
        self.assertTrue(stored["aloud"])
        self.assertEqual(stored["input"], "typed")

    def test_it_is_not_a_spoken_turn(self):
        plain, _ = self.chat()
        kwargs, _ = self.chat(aloud=True)
        self.assertEqual(kwargs["origin"], plain["origin"])
        self.assertFalse(character.spoken(kwargs["origin"]))
        self.assertFalse(brains.aloud(kwargs["origin"]))
        self.assertEqual(lockguard.kind_of(kwargs["origin"]), "")
        self.assertNotIn("on_say", kwargs)
        self.assertNotIn("intro_gate", kwargs)

    def test_with_it_off_the_line_reads_as_before(self):
        kwargs, out = self.chat()
        self.assertEqual(kwargs["notes"][0], "(Came in typed through the phone app on Test Fold. "
                                             "Your answer goes back to the phone app on Test Fold, as text.)")
        self.assertNotIn("aloud", db.get_message(out["user_id"])["meta"]["origin"])

    def test_no_other_client_can_ask_for_it(self):
        for source in ("web", "desktop", "fleet"):
            kwargs, out = self.chat(HEADERS, source=source, aloud=True)
            self.assertIn("as text.)", kwargs["notes"][0], source)
            self.assertNotIn("aloud", db.get_message(out["user_id"])["meta"]["origin"], source)

    def test_the_text_he_sees_has_no_cues(self):
        _, out = self.chat(reply="[satisfied] The lamps are off.", aloud=True)
        self.assertEqual(out["reply"], "The lamps are off.")
        self.assertEqual(out["expressive"], "[satisfied] The lamps are off.")
        self.assertEqual(db.get_message(out["id"])["text"], "The lamps are off.")

    def test_an_answer_to_a_card_can_be_read_aloud_too(self):
        asked = questions.ask("main", {"question": "Tea or coffee?", "options": [{"label": "Tea"}, {"label": "Coffee"}]})
        ask = mock.AsyncMock(return_value=brains.Turn(text="Tea it is.", backend="claude"))
        with mock.patch.object(server.brains, "ask", ask), mock.patch.object(server, "publish"):
            out = self.client.post(f"/v1/questions/{asked['id']}/answer", headers=PHONE,
                                   json={"choices": [0], "source": "phone", "aloud": True}).json()
        self.assertTrue(db.get_message(out["user_id"])["meta"]["origin"]["aloud"])
        self.assertIn("read aloud to him", ask.call_args.kwargs["notes"][0])

    def test_both_charters_allow_cues_there(self):
        for text in (charter.CHARTER, charter.MILIM_CHARTER):
            self.assertIn("whose bracket says your answer is read aloud", text)


class TestReport(Base):
    def reply(self, source):
        db.add_message(source, "user", "What is on today?", {"client_id": "phone-1", "section": "diablo",
                                                             "origin": {"client": source, "device": "Test Fold"}})
        return db.add_message(source, "assistant", "Two things today. The report is due at three.",
                              {"client_id": "phone-1", "section": "diablo"})

    def report(self, headers, message, **body):
        with mock.patch.object(server, "publish"):
            return self.client.post("/v1/voice/place", headers=headers, json={"message": str(message), **body})

    def test_a_phone_tells_what_it_played_of_a_reply_to_a_phone(self):
        message = self.reply("phone")
        self.assertEqual(self.report(PHONE, message, said=["Two things today."], state="cut").status_code, 200)
        meta = db.get_message(message)["meta"]
        self.assertEqual((meta["aloud"]["state"], meta["voice_place"]["word"]), ("cut", 3))

    def test_it_cannot_tell_of_any_other_message(self):
        mine = db.add_message("phone", "user", "Two things today.", {})
        for message in (self.reply("voice"), self.reply("telegram"), mine, 999, "", "²", "9" * 30):
            self.assertEqual(self.report(PHONE, message, said=["Two things today."], state="all").status_code, 403, message)
        self.assertEqual(self.report(HEADERS, "²", state="all").status_code, 200)
        self.assertEqual(self.report(HEADERS, self.reply("voice"), over=True, state="all").status_code, 200)


    def test_another_device_cannot_tell_of_the_phones_reply(self):
        message = self.reply("phone")
        self.assertEqual(self.report(LAPTOP, message, over=True, state="all").status_code, 403)
        self.assertNotIn("aloud", db.get_message(message)["meta"])


class TestSumUp(Base):
    def test_for_the_phone_it_points_at_the_chat_and_asks_nothing(self):
        desk, phone = sumup.quick(personas.DIABLO), sumup.quick(personas.DIABLO, "phone")
        self.assertIsNot(desk, phone)
        self.assertIn("ends with a question mark", desk.system)
        self.assertNotIn("question mark", phone.system)
        self.assertIn("the whole answer is in the chat", phone.system)

    def test_the_endpoint_takes_the_place(self):
        ask = mock.AsyncMock(return_value="It ran long. The rest is in the chat.")
        with mock.patch.object(sumup.quick(personas.DIABLO, "phone"), "ask", ask):
            got = self.client.post("/v1/voice/sum-up", headers=PHONE, json={"text": "Long.", "persona": "diablo", "place": "phone"})
        self.assertEqual(got.json()["say"], "It ran long. The rest is in the chat.")


class TestLine(unittest.TestCase):
    def test_the_note_never_marks_the_turn_as_spoken(self):
        line = origin.reply_line({"client": "phone", "device": "Test Fold", "input": "typed", "aloud": True})
        self.assertNotIn("spoken aloud", line)
        self.assertNotIn("voice note", line)


if __name__ == "__main__":
    unittest.main()
