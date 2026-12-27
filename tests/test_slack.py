"""Slack (hub/parts/slack) against one in this process (tests/fakeslack.py): the line, who is answered, cards, files and set up."""

import asyncio
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx

import fakeslack as fake
from hub import brains, chatapps, db, files, happened, questions, settings, stt, tts
from hub.parts.chats import keeping, pairing, store, talk
from hub.parts.slack import app, line, wire

PICK = {"header": "Lamp", "question": "Which lamp shall I turn on?", "options": ["Desk", "Shelf"]}


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db.init(str(Path(tmp.name) / "diablo.db"))
        self.slack = fake.Slack()
        self.ask = mock.AsyncMock(return_value=brains.Turn(text="Done, sir.", backend="claude"))
        for each in (mock.patch.object(wire, "transport", httpx.MockTransport(self.slack)), mock.patch.object(files, "root", return_value=Path(tmp.name) / "files"),
                     mock.patch.object(brains, "ask", self.ask), mock.patch.dict(talk._seen, clear=True), mock.patch.dict(keeping._states, clear=True), mock.patch.dict(line.now),
                     mock.patch.dict(os.environ, {"DIABLO_HTTPS_URL": "https://hub.example.com", "DIABLO_CONNECTION_KEYS": str(Path(tmp.name) / "keys.json")})):
            each.start()
            self.addCleanup(each.stop)
        store.bind("slack", fake.HIM, "Alex Example", fake.DM)

    def on_the_line(self, then):
        """Runs then() while the hub's session is open to the fake."""
        async def run():
            async with self.slack.line():
                with mock.patch.object(wire, "socket", mock.AsyncMock(return_value=self.slack.address)):
                    session = asyncio.create_task(line.session((fake.APP_TOKEN, fake.BOT_TOKEN)))
                    await self.slack.until(lambda: keeping.state("slack").is_ == "on")
                    try:
                        await then()
                    finally:
                        await keeping.ended(session)

        asyncio.run(asyncio.wait_for(run(), 10))

    def posts(self):
        return self.slack.named("chat.postMessage")


class TestLine(Case):
    def test_a_message_is_answered_once_and_receipted(self):
        async def then():
            await self.slack.says("events_api", fake.message("lamps &amp; <b> &lt;on&gt;"), "e1")
            await self.slack.says("events_api", fake.message("lamps &amp; <b> &lt;on&gt;"), "e2")
            await self.slack.until(lambda: self.posts() and len(self.slack.acks) == 2)
            await asyncio.sleep(0.05)

        self.on_the_line(then)
        self.assertEqual(self.ask.await_count, 1)
        self.assertEqual(self.ask.call_args.args[1], "lamps & <b> <on>")
        self.assertEqual([(each["channel"], each["markdown_text"], each.get("thread_ts")) for each in self.posts()], [(fake.DM, "Done, sir.", None)])
        self.assertEqual(self.slack.acks, ["e1", "e2"])
        self.assertIsNone(line.configured())
        self.assertEqual(line.now["token"], "")

    def test_an_answer_that_ends_while_the_line_is_gone_still_arrives(self):
        ends = asyncio.Event()

        async def slow(*_, **__):
            await ends.wait()
            return brains.Turn(text="Done, sir.", backend="claude")

        self.ask.side_effect = slow

        async def then():
            await self.slack.says("events_api", fake.message("lamps on"))
            await self.slack.until(lambda: self.ask.await_count)
            await self.slack.socket.send('{"type": "disconnect", "reason": "refresh_requested"}')
            await asyncio.sleep(0.05)
            ends.set()
            await self.slack.until(self.posts)

        self.on_the_line(then)
        self.assertEqual(self.posts()[0]["markdown_text"], "Done, sir.")

    def test_a_stranger_a_bot_and_an_edit_get_silence(self):
        async def then():
            for n, payload in enumerate((fake.message("hi", user=fake.STRANGER), fake.mention("hi", user=fake.STRANGER), fake.message("hi", bot_id="B1"),
                                         fake.message("hi", subtype="message_changed"), fake.message("hi", user=fake.ME),
                                         {"event": {"type": "message", "channel_type": "channel", "channel": fake.CHANNEL, "user": fake.HIM, "text": "hi", "ts": "9.1"}})):
                payload["event"]["ts"] = f"17{n}.1"
                await self.slack.says("events_api", payload, f"e{n}")
            await self.slack.says("interactive", {"type": "block_actions", "user": {"id": fake.STRANGER}, "channel": {"id": fake.DM}, "actions": [{"value": "q:q1:0"}]}, "e8")
            await self.slack.says("slash_commands", {"command": "/diablo", "text": "stop", "user_id": fake.STRANGER, "channel_id": fake.CHANNEL}, "e9")
            await self.slack.until(lambda: len(self.slack.acks) == 8)
            await asyncio.sleep(0.05)

        self.on_the_line(then)
        self.ask.assert_not_awaited()
        self.assertEqual((self.posts(), db.get_messages(10)), ([], []))

    def test_a_mention_is_answered_in_its_thread(self):
        async def then():
            await self.slack.says("events_api", fake.mention("what is on?"))
            await self.slack.until(self.posts)

        self.on_the_line(then)
        self.assertEqual(self.ask.call_args.args[1], "what is on?")
        self.assertIn("other people read along", self.ask.call_args.kwargs["origin"])
        self.assertEqual((self.posts()[0]["channel"], self.posts()[0]["thread_ts"]), (fake.CHANNEL, "1700000200.000001"))

    def test_a_command_cannot_end_its_own_code_block(self):
        command = "sudo true ``` ; sudo rm -r /srv/example"

        async def then():
            await line.Slack(fake.DM).code(command)

        self.on_the_line(then)
        self.assertEqual(self.posts()[0]["blocks"][0]["elements"], [{"type": "rich_text_preformatted", "elements": [{"type": "text", "text": command}]}])

    def test_a_card_shows_its_text_as_it_is(self):
        body = "Hi *Alex*, see [the plan](https://example.com/x)\n<!channel> ~now~"
        q = questions.ask("main", {"header": "Shall I send the mail to Alex?", "question": "Shall I send this mail to Alex?", "options": ["Send it", "No, don't send it"],
                                   "approval": {"fields": [{"label": "To", "value": "_alex_@example.com"}], "body": body, "approve": 1}})
        drawn = line.blocks(q)
        self.assertEqual([block["type"] for block in drawn], ["rich_text", "actions"])
        texts = [(each["type"], piece["text"]) for each in drawn[0]["elements"] for piece in each["elements"]]
        self.assertIn(("rich_text_quote", body), texts)
        self.assertIn(("rich_text_section", "To: _alex_@example.com\n"), texts)

    def test_a_tap_answers_and_changes_the_card(self):
        q = questions.ask("main", PICK)

        async def then():
            await chatapps.show(line.Slack(fake.DM), q)
            card = self.posts()[0]
            buttons = card["blocks"][1]["elements"]
            self.assertEqual([each["text"]["text"] for each in buttons], ["1. Desk", "2. Shelf"])
            await self.slack.says("interactive", {"type": "block_actions", "user": {"id": fake.HIM}, "channel": {"id": fake.DM}, "actions": [{"value": buttons[1]["value"]}]})
            await self.slack.until(lambda: len(self.posts()) == 2)

        self.on_the_line(then)
        self.assertEqual(questions.get(q["id"])["answer"]["labels"], ["Shelf"])
        changed = self.slack.named("chat.update")[0]
        self.assertEqual((changed["ts"], len(changed["blocks"])), (questions.get(q["id"])["slack"]["message"], 1))

    def test_a_purchase_cannot_be_said_yes_to(self):
        q = questions.ask("main", {**PICK, "options": ["Buy it", "No, don't buy it"], "money": True})

        async def then():
            await self.slack.says("interactive", {"type": "block_actions", "user": {"id": fake.HIM}, "channel": {"id": fake.DM}, "actions": [{"value": f"q:{q['id']}:0"}]})
            await self.slack.until(self.posts)

        self.on_the_line(then)
        self.assertEqual((questions.get(q["id"])["state"], self.posts()[0]["markdown_text"]), ("pending", questions.WORDS["money"]))

    def test_the_command_from_a_channel_is_answered_in_his_own_chat(self):
        async def then():
            await self.slack.says("slash_commands", {"command": "/diablo", "text": "stop", "user_id": fake.HIM, "channel_id": fake.CHANNEL})
            await self.slack.until(self.posts)

        with mock.patch.object(brains, "stop", mock.AsyncMock(return_value=True)):
            self.on_the_line(then)
        self.assertEqual((self.posts()[0]["channel"], self.posts()[0]["markdown_text"]), (fake.DM, "Stopped."))

    def test_a_command_beside_a_colleague_is_answered_in_his_own_chat(self):
        async def then():
            await self.slack.says("slash_commands", {"command": "/diablo", "text": "status", "user_id": fake.HIM, "channel_id": "D0COLLEAGUE"})
            await self.slack.says("events_api", fake.mention("/status"))
            await self.slack.until(lambda: len(self.posts()) == 2)

        self.on_the_line(then)
        self.assertEqual({each["channel"] for each in self.posts()}, {fake.DM})
        self.assertEqual([each.get("thread_ts") for each in self.posts()], [None, None])

    def test_the_code_binds_the_account_that_sent_it(self):
        store.forget("slack")
        code = pairing.mint("slack").code

        async def then():
            await self.slack.says("events_api", fake.message(code))
            await self.slack.until(self.posts)

        self.on_the_line(then)
        self.assertEqual({key: store.owner("slack")[key] for key in ("owner", "name", "chat")}, {"owner": fake.HIM, "name": "Alex Example", "chat": fake.DM})

    def test_somebody_else_naming_him_starts_only_what_he_asked_for(self):
        for waits in (False, True):
            told, self.slack.acks = mock.AsyncMock(), []
            keeping._states.clear()

            async def then():
                await self.slack.says("events_api", fake.mention("is the lamp fixed?", user=fake.STRANGER, ts=f"18{waits:d}.1"))
                await self.slack.until(lambda: self.slack.acks)
                await asyncio.sleep(0.1)

            with mock.patch.object(happened, "waited_for", return_value=waits), mock.patch.object(happened, "tell", told):
                self.on_the_line(then)
            self.assertEqual(told.await_count, int(waits))
        event = told.await_args.args[0]
        self.assertEqual((event.title, event.fields), ("Robin Example in Slack: is the lamp fixed?", {"from": "Robin Example", "app": "Slack"}))
        self.assertFalse(event.proven)
        self.assertEqual((self.posts(), self.ask.await_count), ([], 0))

    def test_a_revoked_token_is_not_tried_again(self):
        self.slack.broken["auth.test"] = "token_revoked"
        with self.assertRaises(chatapps.Refused):
            asyncio.run(line.session((fake.APP_TOKEN, fake.BOT_TOKEN)))


class TestFiles(Case):
    def test_a_picture_goes_along(self):
        async def then():
            await self.slack.says("events_api", fake.message("", subtype="file_share", files=[
                {"name": "lamp.png", "mimetype": "image/png", "size": 9, "url_private": "https://files.slack.com/lamp.png"}]))
            await self.slack.until(self.posts)

        self.on_the_line(then)
        self.assertEqual(self.ask.call_args.kwargs["images"], [(b"\x89PNG lamp", "image/png")])

    def test_the_token_goes_to_no_other_host(self):
        for url in ("https://files.example.com/lamp.png", "http://files.slack.com/lamp.png", "https://files.slack.com.example.com/x", ""):
            with self.assertRaises(wire.Problem):
                asyncio.run(wire.fetch(fake.BOT_TOKEN, url))

    def test_a_voice_note_is_answered_with_one(self):
        self.slack.files["https://files.slack.com/note.m4a"] = (b"m4a", "audio/mp4")

        async def then():
            await self.slack.says("events_api", fake.message("", subtype="file_share", files=[
                {"name": "audio_message.m4a", "subtype": "slack_audio", "mimetype": "audio/mp4", "size": 3, "url_private": "https://files.slack.com/note.m4a"}]))
            await self.slack.until(lambda: self.slack.named("files.completeUploadExternal"))

        with mock.patch.object(stt, "available", return_value=True), mock.patch.object(stt, "transcribe", return_value=("lamp on", "en")) as heard, \
                mock.patch.object(tts, "available", return_value=True), mock.patch.object(tts, "speak", return_value=b"spoken"):
            self.on_the_line(then)
        self.assertEqual(heard.call_args.args, (b"m4a", "audio_message.m4a"))
        self.assertEqual(list(self.slack.uploads.values()), [b"spoken"])
        self.assertEqual(self.slack.named("files.completeUploadExternal")[0]["channel_id"], fake.DM)


class TestSetUp(Case):
    def connect(self, app_token=fake.APP_TOKEN, bot_token=fake.BOT_TOKEN):
        asyncio.run(app.connect({"app_token": app_token, "bot_token": bot_token}))

    def test_both_tokens_are_tried_before_they_are_kept(self):
        for change, words in ((lambda: self.connect(app_token=fake.APP_TOKEN + "old"), "app_token"), (lambda: self.connect(bot_token="xoxb-old"), "bot_token")):
            with self.assertRaises(chatapps.Refused) as refused:
                change()
            self.assertEqual(str(refused.exception), line.PROBLEMS[words])
        self.slack.app = "A0OTHER"
        with self.assertRaises(chatapps.Refused) as refused:
            self.connect()
        self.assertEqual(str(refused.exception), line.PROBLEMS["apart"])
        self.assertIsNone(line.configured())
        self.slack.app = "A0EXAMPLE"
        self.connect()
        self.assertEqual(line.configured(), (fake.APP_TOKEN, fake.BOT_TOKEN))
        self.assertNotIn(fake.BOT_TOKEN, str(settings.get_all()))
        asyncio.run(app.leave())
        self.assertIsNone(line.configured())

    def test_the_first_token_is_tried_on_its_own_page(self):
        asyncio.run(app.check({"app_token": fake.APP_TOKEN}))
        with self.assertRaises(chatapps.Refused):
            asyncio.run(app.check({"app_token": fake.APP_TOKEN + "old"}))
        self.assertIsNone(line.configured())

    def test_no_call_to_everyone_leaves_here(self):
        self.assertNotIn("<!", line.tame("<!channel> and <!here>"))

    def test_slack_can_make_the_app_from_what_it_is_given(self):
        self.assertTrue(app.NEW_APP.startswith("https://api.slack.com/apps?new_app=1&manifest_json=%7B%22"))
        self.assertTrue(app.MANIFEST["settings"]["socket_mode_enabled"])


if __name__ == "__main__":
    unittest.main()
