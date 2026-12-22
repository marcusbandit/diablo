"""The chat apps with a chat of their own (hub/parts/chats): who is answered, the code that says whose account it is, how a
reply is cut, what the page can do and what the hub sends there by itself."""

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi import FastAPI
from fastapi.testclient import TestClient

from hub import brains, chatapps, db, files, questions, web
from hub.parts.chats import keeping, pairing, routes, store, talk
from hub.parts.chats.words import WORDS

PICK = {"header": "Lamp", "question": "Which lamp shall I turn on?", "options": ["Desk", "Shelf"]}
HTTPS = {"DIABLO_HTTPS_URL": "https://hub.example.com"}


class Pigeon(talk.Talk):
    app, name = "pigeon", "Pigeon"
    limit = 60
    out = []

    async def post(self, text):
        self.out.append(text)
        return len(self.out)

    async def recard(self, question, message):
        self.out.append((message, question["state"]))

    async def picture(self, path, name, media_type, caption):
        self.out.append((name, caption))


def app(**more):
    return chatapps.App(**{"id": "pigeon", "name": "Pigeon", "steps": (chatapps.Step(do=("Press it.",), fields=(chatapps.Field("token", "Token", "pg-"),)),),
                           "connect": mock.AsyncMock(return_value=None), "leave": mock.AsyncMock(return_value="Take it off your phone."), "chat": Pigeon, "mode": lambda: "replies", **more})


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db.init(str(Path(tmp.name) / "diablo.db"))
        self.app = app()
        Pigeon.out = []
        for each in (mock.patch.object(files, "root", return_value=Path(tmp.name) / "files"), mock.patch.object(talk, "apps", return_value=[self.app]),
                     mock.patch.dict(os.environ, HTTPS),
                     mock.patch.dict(keeping._states, {"pigeon": chatapps.State("on", name="bird")}, clear=True), mock.patch.dict(pairing._codes, clear=True)):
            each.start()
            self.addCleanup(each.stop)

    def hears(self, text="hello", sender="him", chat="c1", reply="Done, sir.", **more):
        with mock.patch.object(brains, "ask", mock.AsyncMock(return_value=brains.Turn(text=reply, backend="claude"))) as ask:
            asyncio.run(talk.heard(Pigeon(chat, more.get("shared", False)), talk.Line(id=1, sender=sender, chat=chat, text=text, **more)))
        return ask


class TestWhoIsAnswered(Case):
    def test_nobody_is_before_the_code(self):
        for text in ("hello", "/status", "/help", "ABCDEFGH"):
            self.hears(text).assert_not_called()
        self.assertEqual((Pigeon.out, store.owner("pigeon"), db.get_messages(10)), ([], None, []))

    def test_the_code_makes_the_account_his(self):
        code = pairing.mint("pigeon").code
        self.hears(f" {code[:4].lower()} {code[4:].lower()} ", name="Alex Example").assert_not_called()
        self.assertEqual({key: store.owner("pigeon")[key] for key in ("owner", "name", "chat")}, {"owner": "him", "name": "Alex Example", "chat": "c1"})
        self.assertEqual(Pigeon.out, [WORDS["paired"]])

    def test_the_same_account_can_be_paired_again(self):
        store.bind("pigeon", "him", "Alex Example", "c1")
        before = store.owner("pigeon")["since"]
        code = pairing.mint("pigeon").code
        self.hears(code).assert_not_called()
        self.assertGreater(store.owner("pigeon")["since"], before)
        self.assertEqual((Pigeon.out, pairing._codes, db.get_messages(10)), ([WORDS["paired"]], {}, []))
        self.hears("hello").assert_called_once()
        self.hears(code, sender="eve").assert_not_called()
        self.assertEqual(store.owner("pigeon")["owner"], "him")

    def test_a_code_ends_by_time_and_by_wrong_ones(self):
        code = pairing.mint("pigeon", now=100).code
        self.assertFalse(pairing.claim("pigeon", code, now=100 + pairing.GOOD_S + 1))
        code = pairing.mint("pigeon").code
        self.assertFalse(pairing.claim("other", code))
        for _ in range(3):
            pairing.claim("pigeon", "this is no code")
        for _ in range(pairing.TRIES):
            self.assertFalse(pairing.claim("pigeon", "00000000"))
        self.assertFalse(pairing.claim("pigeon", code))

    def test_a_code_in_a_shared_chat_counts_for_nothing(self):
        self.hears(pairing.mint("pigeon").code, shared=True)
        self.assertEqual((store.owner("pigeon"), Pigeon.out), (None, []))

    def test_a_stranger_hears_nothing_and_leaves_nothing(self):
        store.bind("pigeon", "him", chat="c1")
        for shared in (False, True):
            self.hears("open the door", sender="eve", chat="c2", shared=shared).assert_not_called()
        self.assertEqual((Pigeon.out, db.get_messages(10), store.owner("pigeon")["chat"]), ([], [], "c1"))


class TestShared(Case):
    def talks(self, text, turn=None):
        """What each chat got, by its name, for a line of his in a channel."""
        got = []

        async def post(chat, words):
            got.append((chat.chat, words))
            return len(got)

        ask = mock.AsyncMock(return_value=turn)
        with mock.patch.object(brains, "ask", ask), mock.patch.object(Pigeon, "post", post):
            asyncio.run(talk.heard(Pigeon("team", shared=True), talk.Line(id=1, sender="him", chat="team", text=text, shared=True)))
        return got

    def test_what_a_command_says_goes_to_his_own_chat(self):
        with mock.patch.object(talk.watchlist, "running", return_value=[{"title": "A quiet plan", "state": "open"}]):
            got = self.talks("/status")
        self.assertEqual({chat for chat, _ in got}, {"c1"})
        self.assertIn("A quiet plan", " ".join(words for _, words in got))

    def test_an_artifact_goes_to_his_own_chat(self):
        got = self.talks("draw it", brains.Turn(text="Done, sir.", backend="claude", objects=[{"kind": "artifact", "artifact": "a1", "title": "Plan"}]))
        self.assertEqual([chat for chat, _ in got], ["team", "c1"])
        self.assertIn("#/artifact/a1", got[1][1])

    def test_a_question_comes_also_when_a_picture_does_not(self):
        q = questions.public(questions.ask("main", PICK))
        with mock.patch.object(Pigeon, "extras", mock.AsyncMock(side_effect=RuntimeError("no upload"))):
            got = [words for _, words in self.talks("draw it", brains.Turn(text="Done, sir.", backend="claude", objects=[q]))]
        self.assertEqual(got[0], "Done, sir.")
        self.assertIn(chatapps.WORDS["unshown"][:20], " ".join(got))
        self.assertIn("Which lamp shall I turn on?", " ".join(got))

    def test_why_a_turn_failed_stays_out(self):
        got = self.talks("open it", brains.Turn(text="", backend="claude", error="cannot reach box-7", note="on the spare brain"))
        self.assertEqual(got, [("team", chatapps.WORDS["failed"])])

    def setUp(self):
        super().setUp()
        store.bind("pigeon", "him", chat="c1")

    def test_he_answers_only_when_named(self):
        self.hears("hello", chat="team", shared=True, named=False).assert_not_called()
        ask = self.hears("hello", chat="team", shared=True)
        self.assertEqual(ask.call_args.kwargs["origin"], "chat app pigeon, where other people read along")
        self.assertEqual(store.owner("pigeon")["chat"], "c1")

    def test_what_is_private_stays_out(self):
        self.hears("mail?", chat="team", shared=True, reply="The card is 4242 4242 4242 4242.")
        self.assertEqual(Pigeon.out, ["The card is hidden."])

    def test_a_question_neither_shows_nor_takes_an_answer_there(self):
        q = questions.ask("main", PICK)
        with mock.patch.object(brains, "ask", mock.AsyncMock(return_value=brains.Turn(text="Which?", backend="claude", objects=[questions.public(q)]))):
            chat = Pigeon("team", shared=True)
            with mock.patch.object(Pigeon, "alone", return_value=None):
                asyncio.run(talk.heard(chat, talk.Line(id=1, sender="him", chat="team", text="1", shared=True)))
        self.assertEqual((Pigeon.out, questions.get(q["id"])["state"]), (["Which?"], "pending"))

    def test_a_long_answer_names_no_address_there(self):
        self.hears("tell me", chat="team", shared=True, reply="word " * 100)
        self.assertEqual(len(Pigeon.out), 3)
        self.assertTrue(Pigeon.out[-1].endswith("..."))
        self.assertNotIn("hub.example.com", "".join(Pigeon.out))


class TestTalk(Case):
    def setUp(self):
        super().setUp()
        store.bind("pigeon", "him", chat="c1")

    def test_the_commands(self):
        with mock.patch.object(brains, "stop", mock.AsyncMock(side_effect=[True, False, False])), mock.patch.object(brains, "reset", mock.AsyncMock()) as fresh, \
                mock.patch.object(brains, "describe", return_value="brain claude"):
            for text in ("/stop", "/stop", "/new", "/status", "/help"):
                self.hears(text).assert_not_called()
            fresh.assert_awaited_once()
        self.assertEqual(Pigeon.out, [WORDS["stopped"], WORDS["nothing"], WORDS["fresh"], "brain claude", *talk.pieces(WORDS["help"], Pigeon.limit)])
        self.hears("/lamp on").assert_called_once()

    def test_a_long_answer_ends_with_a_link_to_the_whole(self):
        self.hears("tell me", reply="word " * 100)
        reply = [row for row in db.get_messages(10) if row["role"] == "assistant"][0]
        self.assertEqual(len(Pigeon.out), 3)
        self.assertTrue(Pigeon.out[-1].endswith(f"https://hub.example.com/app/#/s/diablo/{reply['id']}"))

    def test_a_code_block_is_whole_in_each_piece(self):
        text = "Look:\n```\n" + "\n".join(f"line {n}" for n in range(30)) + "\n```\nDone."
        cut = list(talk.pieces(text, 80))
        self.assertTrue(all(piece.count("```") % 2 == 0 and len(piece) <= 80 for piece in cut), cut)
        for n in range(30):
            self.assertEqual(sum(f"line {n}\n" in piece + "\n" for piece in cut), 1, n)
        self.assertEqual("".join(talk.pieces("x" * 200, 60)), "x" * 200)

    def test_files_go_along_and_one_too_big_is_told(self):
        async def read():
            return b"milk"

        ask = self.hears("", pieces=(talk.Piece(read, "list.txt", "text/plain", 4), talk.Piece(read, "film.mp4", "video/mp4", files.FILE_BYTES + 1)))
        self.assertEqual(ask.call_args.args[1], WORDS["look"])
        self.assertIn("milk", " ".join(ask.call_args.kwargs["notes"]))
        self.assertEqual(Pigeon.out[0], WORDS["too_big"])
        line = [row for row in db.get_messages(10) if row["role"] == "user"][0]
        self.assertEqual([each["name"] for each in line["meta"]["attachments"]], ["list.txt"])

    def test_an_artifact_comes_as_a_link(self):
        asyncio.run(Pigeon("c1").extras([{"kind": "artifact", "title": "Plan", "artifact": "a1"}]))
        self.assertEqual(Pigeon.out, ["Plan: https://hub.example.com/app/#/artifact/a1"])

    def test_a_question_is_numbered_and_changes_when_it_closes(self):
        q = questions.ask("main", {**PICK, "approval": {"approve": 1, "fields": [{"label": "Room", "value": "Hall"}]}})
        with mock.patch.object(Pigeon, "limit", 4000):
            asyncio.run(chatapps.show(Pigeon("c1"), q))
        for words in ("**Lamp**", "Room: Hall", "1. Desk", "2. Shelf", WORDS["number"]):
            self.assertIn(words, Pigeon.out[0])
        questions.choose(questions.get(q["id"]), [1], source="phone")
        asyncio.run(talk.redrawn(questions.get(q["id"])))
        self.assertEqual(Pigeon.out[1], (1, "answered"))
        self.assertIn("You chose: Shelf", talk.card_text(questions.get(q["id"])))

    def test_the_hub_sends_there_only_what_belongs_there(self):
        for mode, came, went in (("replies", "chat app pigeon", "Pigeon"), ("replies", "web app", ""), ("all", "web app", "Pigeon")):
            Pigeon.out = []
            object.__setattr__(self.app, "mode", lambda mode=mode: mode)
            self.assertEqual(asyncio.run(talk.copy("<b>Mail</b>", "html", None, None, came)), went)
            self.assertEqual(Pigeon.out, ["**Mail**"] if went else [])
        keeping._states["pigeon"] = chatapps.State("off")
        self.assertEqual(asyncio.run(talk.copy("Mail", "plain", None, None, "chat app pigeon")), "")

    def test_a_message_that_comes_twice_counts_once(self):
        self.assertEqual([talk.twice("pigeon", each) for each in ("a", "a", "b")], [False, True, False])


class TestRoutes(Case):
    def setUp(self):
        super().setUp()
        self.caller = {"master": False, "device": {"name": "example phone"}}
        api = FastAPI()
        api.include_router(routes.router)
        api.dependency_overrides[web.require_token] = lambda: self.caller
        self.http = TestClient(api)

    def test_the_page_holds_no_key(self):
        found = self.http.get("/v1/chatapps").json()["apps"][0]
        self.assertEqual((found["id"], found["state"], found["bot"], found["owned"], found["owner"]), ("pigeon", "on", "bird", False, ""))
        self.assertEqual(found["steps"][0]["fields"], [{"key": "token", "label": "Token"}])

    def test_setting_up_checks_first(self):
        self.assertEqual(self.http.post("/v1/chatapps/pigeon", json={"values": {}}).status_code, 400)
        self.assertIn("pg-", self.http.post("/v1/chatapps/pigeon", json={"values": {"token": "nope"}}).json()["detail"])
        self.app.connect.side_effect = chatapps.Refused("No such token.")
        self.assertEqual(self.http.post("/v1/chatapps/pigeon", json={"values": {"token": "pg-1"}}).json()["detail"], "No such token.")
        self.app.connect.side_effect = None
        self.assertEqual(self.http.post("/v1/chatapps/pigeon", json={"values": {"token": " pg-1 ", "more": "x"}}).status_code, 200)
        self.app.connect.assert_awaited_with({"token": "pg-1"})
        self.assertEqual(self.http.post("/v1/chatapps/crow", json={}).status_code, 404)

    def test_what_he_typed_is_tried_page_by_page(self):
        def check(values):
            return self.http.post("/v1/chatapps/pigeon/check", json={"values": values})

        self.assertEqual(check({"token": "pg-1"}).json()["steps"][0]["do"], ["Press it."])
        object.__setattr__(self.app, "check", mock.AsyncMock(return_value=(chatapps.Step(do=("Now this.",)),)))
        self.assertEqual(check({"token": " pg-1 "}).json()["steps"][0]["do"], ["Now this."])
        self.app.check.assert_awaited_once_with({"token": "pg-1"})
        self.assertEqual((check({"token": ""}).status_code, check({"token": "nope"}).status_code), (400, 400))
        self.app.check.side_effect = chatapps.Refused("No such token.")
        self.assertEqual(check({"token": "pg-1"}).json()["detail"], "No such token.")
        self.app.connect.assert_not_awaited()

    def test_a_code_needs_an_open_line_and_leaving_forgets_him(self):
        self.assertRegex(self.http.post("/v1/chatapps/pigeon/code").json()["code"], f"^[{pairing.LETTERS}]{{8}}$")
        store.bind("pigeon", "him", "Alex Example", "c1")
        self.assertEqual(self.http.get("/v1/chatapps").json()["apps"][0]["owner"], "Alex Example")
        gone = self.http.delete("/v1/chatapps/pigeon").json()
        self.assertEqual((gone["apps"][0]["owned"], gone["left"]), (False, "Take it off your phone."))
        self.app.leave.assert_awaited_once()
        self.assertEqual(pairing._codes, {})
        keeping._states.clear()
        self.assertEqual(self.http.post("/v1/chatapps/pigeon/code").status_code, 409)

    def test_a_key_that_was_copied_masked_is_refused_with_why(self):
        got = self.http.post("/v1/chatapps/pigeon", json={"values": {"token": "pg-\u2022\u2022\u2022"}})
        self.assertEqual((got.status_code, got.json()["detail"]), (400, "Token has a character that does not belong in it. Copy it again."))

    def test_the_brain_can_make_nobody_the_owner(self):
        for self.caller in ({"master": True}, {"master": False, "device": {"name": "new phone", "waits": 1.0}}):
            for method, path in (("POST", ""), ("POST", "/check"), ("POST", "/code"), ("DELETE", "")):
                self.assertEqual(self.http.request(method, f"/v1/chatapps/pigeon{path}", json={"values": {"token": "pg-1"}}).status_code, 403, path)
        self.app.connect.assert_not_awaited()


class TestKeeping(unittest.TestCase):
    def keeps(self, session, configured, then):
        async def run():
            task = asyncio.create_task(keeping.keep("pigeon", "Pigeon", configured, session))
            try:
                await then()
            finally:
                await keeping.ended(task)

        with mock.patch.dict(keeping._states, clear=True), mock.patch.object(keeping, "WAITS_S", (0.01,)):
            asyncio.run(asyncio.wait_for(run(), 5))

    def test_it_waits_for_the_set_up_then_stays_and_starts_over_when_it_changes(self):
        held, seen = {"token": ""}, []

        async def session(token):
            seen.append(token)
            keeping.say("pigeon", "on")
            await asyncio.Event().wait()

        async def then():
            await asyncio.sleep(0.05)
            self.assertEqual((seen, keeping.state("pigeon").is_), ([], "off"))
            for token in ("one", "two"):
                held["token"] = token
                keeping.wake("pigeon")
                await asyncio.sleep(0.05)
            self.assertEqual((seen, keeping.state("pigeon").is_), (["one", "two"], "on"))

        self.keeps(session, lambda: held["token"], then)

    def test_a_line_that_knows_when_it_works_again_waits_until_then(self):
        tries = []

        async def session(token):
            tries.append(token)
            raise keeping.Later("Blocked for now.", 0.2)

        async def then():
            await asyncio.sleep(0.12)
            self.assertEqual((len(tries), keeping.state("pigeon").problem), (1, "Blocked for now."))
            await asyncio.sleep(0.2)
            self.assertEqual(len(tries), 2)

        self.keeps(session, lambda: "one", then)

    def test_a_broken_line_is_tried_again_and_a_refused_one_is_not(self):
        tries = []

        async def session(token):
            tries.append(token)
            if len(tries) < 4:
                raise OSError("down")
            raise chatapps.Refused("Set it up again.")

        async def then():
            await asyncio.sleep(0.3)
            self.assertEqual(len(tries), 4)
            self.assertEqual(keeping.state("pigeon"), chatapps.State("problem", "Set it up again."))

        with self.assertLogs(keeping.logger, "WARNING"):
            self.keeps(session, lambda: "one", then)


if __name__ == "__main__":
    unittest.main()
