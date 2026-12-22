import asyncio
import base64
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import db, devices, duty, events, server, settings
from hub.parts.desktop import interview
from voice import quiet

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
QUESTIONS = ["What would make you open the app every day", "Which friends would join first?", "What should it never do?"]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        self.state = Path(self.tmp.name) / "interviews.json"
        for patch in (mock.patch.object(events, "publish"), mock.patch.object(interview, "STATE", self.state)):
            patch.start()
            self.addCleanup(patch.stop)
        self.said = []
        self.where = ("free", "")

    def say(self, line):
        self.said.append(line)
        return {"ok": True}

    def start(self, **extra):
        body = {"from": "the app thread", "title": "the new app", "questions": QUESTIONS, **extra}
        item = interview.create(body)
        line, _ = interview.tick(desk=lambda now: self.where, say=self.say)
        return item, line


class TestCreate(Base):
    def test_questions_are_needed(self):
        with self.assertRaises(interview.Problem) as caught:
            interview.create({"questions": ["  "]})
        self.assertEqual(caught.exception.status, 400)

    def test_answers_save_only_to_markdown(self):
        with self.assertRaises(interview.Problem):
            interview.create({"questions": ["Why?"], "save": {"path": "~/.bashrc"}})

    def test_the_same_client_id_gives_the_same_interview(self):
        first = interview.create({"questions": ["Why?"], "client_id": "x1"})
        again = interview.create({"questions": ["Why?"], "client_id": "x1"})
        self.assertEqual(first["id"], again["id"])
        self.assertEqual(len(interview.listed()), 1)


class TestAsking(Base):
    def test_nothing_is_asked_while_he_is_away_or_busy(self):
        for where in (("away", "screen locked"), ("busy", "a turn is running")):
            self.where = where
            item = interview.create({"questions": ["Why?"]})
            line, _ = interview.tick(desk=lambda now: self.where, say=self.say)
            self.assertIsNone(line)
            self.assertEqual(interview.get(item["id"])["state"], "queued")
        self.assertEqual(self.said, [])

    def test_the_first_question_is_said_with_who_asks_and_how_to_steer(self):
        item, line = self.start()
        self.assertIn("the app thread has 3 questions for you about the new app", line)
        self.assertIn("skip, repeat or later", line)
        self.assertTrue(line.endswith("What would make you open the app every day?"))
        self.assertEqual(interview.get(item["id"])["state"], "asking")
        self.assertTrue(interview.asking())

    def test_an_answer_is_kept_in_his_words_and_the_next_question_follows(self):
        item, _ = self.start()
        found = interview.answer("If my  friends are there and it is quick")
        self.assertEqual(found["say"], "Which friends would join first?")
        self.assertIn(found["reply"], interview.ACKS)
        kept = interview.get(item["id"])["questions"][0]
        self.assertEqual((kept["state"], kept["answer"]), ("answered", "If my friends are there and it is quick"))

    def test_skip_repeat_and_also(self):
        item, _ = self.start()
        interview.answer("my friends")
        again = interview.answer("say that again")
        self.assertEqual((again["reply"], again["say"]), ("", "Which friends would join first?"))
        added = interview.answer("also when it is fast")
        self.assertEqual((added["reply"], added["say"]), ("Added.", "Which friends would join first?"))
        interview.answer("skip")
        kept = interview.get(item["id"])["questions"]
        self.assertEqual(kept[0]["answer"], "my friends when it is fast")
        self.assertEqual(kept[1]["state"], "skipped")

    def test_the_last_answer_ends_it(self):
        item, _ = self.start()
        for text in ("one", "two", "three"):
            found = interview.answer(text)
        self.assertTrue(found["done"])
        self.assertEqual(found["say"], "")
        self.assertEqual(interview.get(item["id"])["state"], "done")
        self.assertIsNone(interview.answer("anything"))

    def test_later_pauses_and_it_resumes_where_it_was(self):
        item, _ = self.start()
        interview.answer("my friends")
        found = interview.answer("not now")
        self.assertIn("other 2 later", found["reply"])
        self.assertIsNone(interview.asking())
        line, _ = interview.tick(desk=lambda now: self.where, say=self.say)
        self.assertIsNone(line)
        line, _ = interview.tick(now=time.time() + interview.number("later_s") + 1, desk=lambda now: self.where,
                                 say=self.say)
        self.assertEqual(line, "Back to the new app, sir. 2 left. Which friends would join first?")

    def test_an_unanswered_question_pauses_and_is_asked_again(self):
        item, _ = self.start()
        later = time.time() + interview.number("answer_s") + 1
        interview.tick(now=later, desk=lambda now: ("busy", ""), say=self.say)
        self.assertIsNone(interview.asking(now=later))
        self.assertEqual(interview.get(item["id"])["state"], "queued")
        line, _ = interview.tick(now=later + interview.number("retry_s") + 1, desk=lambda now: self.where, say=self.say)
        self.assertTrue(line.startswith("Back to the new app"))

    def test_a_long_line_starting_with_a_steer_word_is_an_answer(self):
        self.start()
        self.assertEqual(interview.classify("next question is a good one but honestly it depends on the price"),
                         "answer")
        self.assertEqual(interview.classify("Skip"), "skip")
        self.assertEqual(interview.classify("stop the questions for now"), "later")
        self.assertEqual(interview.classify("cancel the interview"), "cancel")


class TestReviewCases(Base):
    def test_an_answer_that_starts_with_to_add_is_an_answer(self):
        item, _ = self.start()
        interview.answer("one")
        interview.answer("To add friends from my contacts")
        kept = interview.get(item["id"])["questions"]
        self.assertEqual((kept[0]["answer"], kept[1]["answer"]), ("one", "To add friends from my contacts"))

    def test_a_typed_answer_goes_to_the_named_interview_only(self):
        first, _ = self.start()
        second = interview.create({"questions": ["Why?"]})
        with self.assertRaises(interview.Problem) as caught:
            interview.answer_by_id(second["id"], "Daily")
        self.assertEqual(caught.exception.status, 409)
        self.assertEqual(interview.get(first["id"])["questions"][0]["state"], "open")
        self.assertEqual(interview.get(second["id"])["state"], "queued")

    def test_finish_runs_once_when_two_callers_race(self):
        item, _ = self.start(save={"path": "~/a.md"})
        interview.cancel(item["id"])
        saves = []

        def desk(args):
            saves.append(args)
            time.sleep(0.05)
            return {"ok": True, "path": "~/a.md"}

        async def deliver(text, kind, client_id=None):
            await asyncio.sleep(0.05)

        async def both():
            await asyncio.gather(interview.finish(item["id"], deliver=deliver, desk=desk),
                                 interview.finish(item["id"], deliver=deliver, desk=desk))

        asyncio.run(both())
        self.assertEqual(len(saves), 1)

    def test_pruning_keeps_what_was_never_told(self):
        def many(state):
            for n in range(interview.KEEP_DONE + 5):
                state["interviews"].append({"id": f"old{n}", "state": "done", "told": {"app": True}, "questions": []})
            state["interviews"].insert(0, {"id": "untold", "state": "expired", "told": None, "questions": [],
                                           "title": "x", "from": "y", "save": None, "notify": None})
        interview.update(many)
        item, _ = self.start()
        interview.cancel(item["id"])

        async def deliver(text, kind, client_id=None):
            return None

        asyncio.run(interview.finish(item["id"], deliver=deliver))
        ids = [i["id"] for i in interview.load()["interviews"]]
        self.assertIn("untold", ids)
        self.assertNotIn("old0", ids)


class TestFinish(Base):
    def test_finish_saves_notes_the_app_and_tells_the_thread_once(self):
        item, _ = self.start(save={"path": "~/notes/app.md", "heading": "## interview"},
                             notify={"thread_id": "t-1", "environment": "box"})
        for text in ("one", "skip", "three"):
            interview.answer(text)
        calls, notes, sends = [], [], []

        def desk(args):
            calls.append(json.loads(base64.urlsafe_b64decode(args[1])))
            return {"ok": True, "path": "~/notes/app.md"}

        async def deliver(text, kind, client_id=None):
            notes.append(text)

        def call_tool(env, name, arguments, timeout):
            sends.append((env, name, arguments))

        for _ in range(2):
            asyncio.run(interview.finish(item["id"], deliver=deliver, call_tool=call_tool, desk=desk))
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["heading"], "## interview")
        self.assertIn("### 2. Which friends would join first?\n\nSkipped.", calls[0]["text"])
        self.assertIn("2 answered, 1 skipped", notes[0])
        self.assertEqual(sends[0][:2], ("box", "t3_thread_send"))
        self.assertIn("### 3. What should it never do?\n\nthree", sends[0][2]["message"])
        self.assertEqual(interview.get(item["id"])["told"], {"app": True, "thread": True})

    def test_expired_interviews_are_finished(self):
        item = interview.create({"questions": ["Why?"]})
        _, finished = interview.tick(now=time.time() + interview.number("expires_s") + 1,
                                     desk=lambda now: self.where, say=self.say)
        self.assertEqual(finished, [item["id"]])
        self.assertEqual(interview.get(item["id"])["state"], "expired")


class TestSaveFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)

    def save(self, path, heading, text):
        encoded = base64.urlsafe_b64encode(json.dumps({"path": path, "heading": heading, "text": text}).encode())
        return quiet.save(encoded.decode(), home=self.home)

    def test_a_new_heading_goes_at_the_end(self):
        note = self.home / "notes" / "app.md"
        note.parent.mkdir()
        note.write_text("# App\n\nSome text.\n")
        self.assertEqual(self.save("~/notes/app.md", "## interview", "### 1. Why?\n\nBecause.\n"),
                         {"ok": True, "path": "~/notes/app.md"})
        self.assertEqual(note.read_text(), "# App\n\nSome text.\n\n## interview\n\n### 1. Why?\n\nBecause.\n")

    def test_an_existing_heading_gets_it_at_the_end_of_its_section(self):
        note = self.home / "app.md"
        note.write_text("## interview\n\nOld.\n\n## other\n\nKeep.\n")
        self.save("app.md", "## interview", "New.")
        self.assertEqual(note.read_text(), "## interview\n\nOld.\n\nNew.\n\n## other\n\nKeep.\n")

    def test_nothing_outside_home_or_not_markdown(self):
        for path in ("/etc/passwd.md", "~/../x.md", "~/notes.txt"):
            with self.subTest(path=path):
                self.assertFalse(self.save(path, "## x", "y")["ok"])


class TestServer(Base):
    def setUp(self):
        super().setUp()
        for target in (server, devices, duty):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        self.client = TestClient(server.app)

    def test_a_spoken_answer_skips_the_brain_and_says_the_next_question(self):
        made = self.client.post("/v1/interviews", headers=HEADERS,
                                json={"from": "a thread", "title": "the app", "questions": QUESTIONS}).json()
        self.assertEqual((made["from"], made["state"]), ("a thread", "queued"))
        interview.tick(desk=lambda now: self.where, say=self.say)
        ask = mock.AsyncMock()
        with mock.patch.object(server.brains, "ask", ask), mock.patch("hub.events.publish") as told:
            response = self.client.post("/v1/chat", headers=HEADERS,
                                        json={"text": "When my friends are on it", "source": "voice"})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        ask.assert_not_called()
        self.assertIn({"kind": "turn", "section": body["section"], "source": "voice", "state": "done", "id": body["id"]},
                      [call.args[0] for call in told.call_args_list])
        self.assertEqual((body["backend"], body["say"], body["interview"]),
                         ("interview", "Which friends would join first?", made["id"]))
        got = self.client.get(f"/v1/interviews/{made['id']}", headers=HEADERS).json()
        self.assertEqual(got["questions"][0]["answer"], "When my friends are on it")

    def test_a_turn_from_another_agent_is_never_taken_as_his_answer(self):
        self.client.post("/v1/interviews", headers=HEADERS, json={"questions": QUESTIONS})
        interview.tick(desk=lambda now: self.where, say=self.say)
        turn = server.brains.Turn(text="Fine.", backend="claude")
        ask = mock.AsyncMock(return_value=turn)
        with mock.patch.object(server.brains, "ask", ask), mock.patch.object(server, "publish"):
            response = self.client.post("/v1/chat", headers=HEADERS, json={"text": "build is green", "source": "t3"})
        self.assertEqual(response.status_code, 200)
        ask.assert_called_once()
        self.assertEqual(interview.listed()[0]["questions"][0]["state"], "open")

    def test_a_resent_spoken_answer_gets_the_stored_reply(self):
        self.client.post("/v1/interviews", headers=HEADERS, json={"questions": QUESTIONS})
        interview.tick(desk=lambda now: self.where, say=self.say)
        with mock.patch("hub.events.publish"):
            first = self.client.post("/v1/chat", headers=HEADERS,
                                     json={"text": "Daily", "source": "voice", "client_id": "c1"}).json()
            again = self.client.post("/v1/chat", headers=HEADERS,
                                     json={"text": "Daily", "source": "voice", "client_id": "c1"})
        self.assertEqual((again.status_code, again.json()["id"]), (200, first["id"]))
        self.assertEqual(interview.listed()[0]["questions"][1]["state"], "open")

    def test_a_typed_answer_and_cancel(self):
        made = self.client.post("/v1/interviews", headers=HEADERS, json={"questions": QUESTIONS}).json()
        with mock.patch("hub.events.publish"):
            typed = self.client.post(f"/v1/interviews/{made['id']}/answer", headers=HEADERS, json={"text": "Daily"})
        self.assertEqual(typed.json()["say"], "Which friends would join first?")
        with mock.patch.object(interview, "save_answers", return_value={"ok": True, "path": None}), \
                mock.patch("hub.deliver.deliver", mock.AsyncMock()):
            cancelled = self.client.post(f"/v1/interviews/{made['id']}/cancel", headers=HEADERS).json()
        self.assertEqual(cancelled["state"], "cancelled")
        self.assertEqual(self.client.get("/v1/interviews/nope", headers=HEADERS).status_code, 404)


if __name__ == "__main__":
    unittest.main()
