"""Discord (hub/parts/discord) against one in this process (tests/fakediscord.py): the line and how it goes on after a break, who is
answered, cards, files, commands and set up."""

import asyncio
import base64
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx

import fakediscord as fake
from hub import brains, chatapps, db, files, happened, questions, settings, stt, tts
from hub.parts.chats import keeping, pairing, store, talk
from hub.parts.discord import app, line, wire

PICK = {"header": "Lamp", "question": "Which lamp shall I turn on?", "options": ["Desk", "Shelf"]}


def ogg(*pages):
    return b"".join(b"OggS\x00\x00" + samples.to_bytes(8, "little") + b"x" * size for samples, size in pages)


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db.init(str(Path(tmp.name) / "diablo.db"))
        self.discord = fake.Discord()
        self.ask = mock.AsyncMock(return_value=brains.Turn(text="Done, sir.", backend="claude"))
        for each in (mock.patch.object(wire, "transport", httpx.MockTransport(self.discord)), mock.patch.object(files, "root", return_value=Path(tmp.name) / "files"),
                     mock.patch.object(brains, "ask", self.ask), mock.patch.dict(talk._seen, clear=True), mock.patch.dict(keeping._states, clear=True),
                     mock.patch.object(line, "_place", line.Place()), mock.patch.dict(line.now), mock.patch.object(line, "AGAIN_S", (0, 0)),
                     mock.patch.dict(os.environ, {"DIABLO_HTTPS_URL": "https://hub.example.com", "DIABLO_CONNECTION_KEYS": str(Path(tmp.name) / "keys.json")})):
            each.start()
            self.addCleanup(each.stop)
        store.bind("discord", fake.HIM, "Alex Example", fake.DM)

    def on_the_line(self, *sessions):
        """Runs each of these while a session of the hub's is open to the fake, one session after the other."""
        async def run():
            async with self.discord.line():
                for then in sessions:
                    keeping._states.clear()
                    session = asyncio.create_task(line.session(fake.TOKEN))
                    await self.discord.until(lambda: keeping.state("discord").is_ == "on" or session.done())
                    try:
                        await then(session)
                    finally:
                        await keeping.ended(session)

        asyncio.run(asyncio.wait_for(run(), 10))


class TestLine(Case):
    def test_a_message_is_answered_once(self):
        async def then(_):
            for seq in (2, 3):
                await self.discord.says("MESSAGE_CREATE", fake.message("lamps on"), seq)
            await self.discord.until(lambda: self.discord.sent)
            await asyncio.sleep(0.05)

        self.on_the_line(then)
        self.assertEqual((self.ask.await_count, self.ask.call_args.args[1]), (1, "lamps on"))
        self.assertEqual([(each["channel"], each["content"], each["allowed_mentions"]) for each in self.discord.sent], [(fake.DM, "Done, sir.", {"parse": []})])
        self.assertNotIn("message_reference", self.discord.sent[0])
        self.assertEqual(self.discord.got[0]["d"]["intents"], 4608)
        self.assertIsNone(line.configured())
        self.assertEqual(line.now["token"], "")

    def test_a_card_shows_its_text_as_it_is(self):
        q = questions.ask("main", {"header": "Shall I send the mail to Alex?", "question": "Shall I send this mail to Alex?", "options": ["Send it", "No, don't send it"],
                                   "approval": {"fields": [{"label": "To", "value": "_alex_@example.com"}], "body": "See [the plan](https://example.com/a_b)\n<@everyone> **now**", "approve": 1}})
        shown = line.Discord(fake.DM)._card(q)[0]
        self.assertIn("To: \\_alex\\_@example.com", shown)
        self.assertIn("> See \\[the plan\\]\\(https://example.com/a\\_b\\)\n> \\<@everyone\\> \\*\\*now\\*\\*", shown)

    def test_no_text_of_a_card_can_hide_another(self):
        ways = ({"header": "https://a.example/**||", "question": "Shall I run the lamp script?", "body": "https://b.example/||"},
                {"header": "Run it", "question": "Shall I run the lamp script?", "body": "https://a.example/" + "x" * 1900 + "|| All of it is deleted. https://b.example/||"})
        for way in ways:
            q = questions.ask("main", {"header": way["header"], "question": way["question"], "options": ["Run it", "No, don't run it"], "approval": {"fields": [], "body": way["body"], "approve": 1}})
            for piece in line.Discord(fake.DM)._card(q):
                self.assertNotIn("||", piece)

    def test_a_command_shows_whole(self):
        given = "sudo true '```' || sudo rm -rf /srv/photos || true"

        async def then(_):
            await line.Discord(fake.DM).code(given)

        self.on_the_line(then)
        shown = self.discord.sent[0]["content"]
        self.assertNotIn("```", shown)
        self.assertNotIn("||", shown)
        self.assertEqual(shown.replace("\\", ""), given)

    def test_an_answer_that_ends_while_the_line_is_gone_still_arrives(self):
        ends = asyncio.Event()

        async def slow(*_, **__):
            await ends.wait()
            return brains.Turn(text="Done, sir.", backend="claude")

        self.ask.side_effect = slow

        async def then(session):
            await self.discord.says("MESSAGE_CREATE", fake.message("lamps on"))
            await self.discord.until(lambda: self.ask.await_count)
            await keeping.ended(session)
            ends.set()
            await self.discord.until(lambda: self.discord.sent)

        self.on_the_line(then)
        self.assertEqual(self.discord.sent[0]["content"], "Done, sir.")

    def test_a_stranger_a_bot_and_what_does_not_name_him_get_silence(self):
        async def then(_):
            said = (fake.message("hi", fake.STRANGER), fake.mention("hi", fake.STRANGER), fake.message("hi", type=7), fake.message("hi", fake.ME),
                    fake.message("hi", webhook_id="1"), fake.message("hi", guild_id=fake.SERVER, channel_id=fake.CHANNEL),
                    fake.message("hi", author={"id": fake.HIM, "username": "x", "bot": True}))
            for n, each in enumerate(said):
                await self.discord.says("MESSAGE_CREATE", {**each, "id": str(5100 + n)})
            await self.discord.says("INTERACTION_CREATE", fake.tap("q:q1:0", fake.STRANGER))
            await self.discord.says("INTERACTION_CREATE", fake.command("stop", fake.STRANGER))
            await asyncio.sleep(0.1)

        self.on_the_line(then)
        self.ask.assert_not_awaited()
        self.assertEqual((self.discord.sent, db.get_messages(10)), ([], []))
        self.assertFalse(self.discord.named("POST", "/callback"))

    def test_a_mention_is_answered_under_it(self):
        async def then(_):
            await self.discord.says("MESSAGE_CREATE", fake.mention("what is on?"))
            await self.discord.until(lambda: self.discord.sent)

        self.on_the_line(then)
        self.assertEqual(self.ask.call_args.args[1], "what is on?")
        self.assertIn("other people read along", self.ask.call_args.kwargs["origin"])
        self.assertEqual((self.discord.sent[0]["channel"], self.discord.sent[0]["message_reference"]["message_id"]), (fake.CHANNEL, "6001"))

    def test_somebody_else_naming_him_is_told_and_not_answered(self):
        told = mock.AsyncMock()

        async def then(_):
            await self.discord.says("MESSAGE_CREATE", fake.mention("is the lamp fixed?", fake.STRANGER))
            await self.discord.until(lambda: told.await_count)

        with mock.patch.object(happened, "waited_for", return_value=True), mock.patch.object(happened, "tell", told):
            self.on_the_line(then)
        self.assertEqual(told.await_args.args[0].title, "Robin Example in Discord: is the lamp fixed?")
        self.assertEqual((self.discord.sent, self.ask.await_count), ([], 0))

    def test_the_next_line_goes_on_where_this_one_stopped(self):
        async def ends(session):
            await self.discord.says("TYPING_START", {}, 41)
            await self.discord.socket.send('{"op": 7}')
            await session

        async def then(_):
            pass

        self.on_the_line(ends, then)
        self.assertEqual([frame["op"] for frame in self.discord.got if frame["op"] != 1], [2, 6])
        resumed = next(frame["d"] for frame in self.discord.got if frame["op"] == 6)
        self.assertEqual((resumed["session_id"], resumed["seq"]), ("s1", 41))
        self.assertEqual(self.discord.closes[0], line.GO_ON)

    def test_a_session_discord_forgot_is_opened_anew(self):
        line._place = line.Place(fake.TOKEN, "old", "", 7)
        self.discord.resumes = False

        async def ends(session):
            await session

        async def then(_):
            pass

        self.on_the_line(ends, then)
        self.assertEqual([frame["op"] for frame in self.discord.got if frame["op"] != 1], [6, 2])

    def test_a_place_that_cannot_be_reached_is_asked_for_anew(self):
        line._place = line.Place(fake.TOKEN, "old", "ws://127.0.0.1:1", 7)
        with self.assertRaises(OSError):
            asyncio.run(line.session(fake.TOKEN))

        async def then(_):
            pass

        self.on_the_line(then)
        self.assertEqual([frame["op"] for frame in self.discord.got if frame["op"] != 1], [6])

    def test_a_line_that_never_says_hello_is_left(self):
        self.discord.greets = False

        async def then(session):
            with self.assertRaises(TimeoutError):
                await session

        with mock.patch.object(line, "HELLO_S", 0.05):
            self.on_the_line(then)

    def test_a_line_that_answers_no_sign_of_life_is_left(self):
        async def run():
            socket = mock.AsyncMock()
            beats = line.Beats(socket, 0.01)
            await asyncio.wait_for(beats.run(), 2)
            return socket

        socket = asyncio.run(run())
        self.assertEqual(socket.send.await_count, 1)
        socket.close.assert_awaited_once_with(line.GO_ON)

    def test_a_revoked_token_is_not_tried_again(self):
        self.discord.broken["GET", "/users/@me"] = 401
        with self.assertRaises(chatapps.Refused):
            asyncio.run(line.session(fake.TOKEN))

        async def closed(session):
            await self.discord.socket.close(4004)
            with self.assertRaises(chatapps.Refused):
                await session

        self.discord.broken.clear()
        self.on_the_line(closed)
        self.assertEqual(line._place.session, "")


class TestCards(Case):
    def test_a_tap_answers_and_changes_the_card(self):
        q = questions.ask("main", PICK)

        async def then(_):
            await chatapps.show(line.Discord(fake.DM), q)
            buttons = self.discord.sent[0]["components"][0]["components"]
            self.assertEqual([each["label"] for each in buttons], ["1. Desk", "2. Shelf"])
            await self.discord.says("INTERACTION_CREATE", fake.tap(buttons[1]["custom_id"]))
            await self.discord.until(lambda: len(self.discord.sent) == 2)

        self.on_the_line(then)
        self.assertEqual((self.discord.sent[0]["flags"], self.discord.named("PATCH", f"/messages/{self.discord.sent[0]['id']}")[0]["flags"]), (wire.NO_PREVIEWS, wire.NO_PREVIEWS))
        self.assertEqual(questions.get(q["id"])["answer"]["labels"], ["Shelf"])
        self.assertEqual(self.discord.named("POST", "/callback"), [{"type": 6}])
        self.assertEqual(self.discord.named("PATCH", f"/messages/{questions.get(q['id'])['discord']['message']}")[0]["components"], [])

    def test_a_purchase_cannot_be_said_yes_to(self):
        q = questions.ask("main", {**PICK, "options": ["Buy it", "No, don't buy it"], "money": True})

        async def then(_):
            await self.discord.says("INTERACTION_CREATE", fake.tap(f"q:{q['id']}:0"))
            await self.discord.until(lambda: self.discord.sent)

        self.on_the_line(then)
        self.assertEqual((questions.get(q["id"])["state"], self.discord.sent[0]["content"]), ("pending", questions.WORDS["money"]))

    def test_a_long_card_is_whole(self):
        q = {"id": "q1", "state": "pending", "header": "Run it", "question": "word " * 700, "options": [{"label": "Yes"}, {"label": "No"}]}

        async def then(_):
            await line.Discord(fake.DM).card(q)

        self.on_the_line(then)
        self.assertEqual(sum(each["content"].count("word") for each in self.discord.sent), 700)
        self.assertTrue(all(len(each["content"]) <= 2000 for each in self.discord.sent))
        self.assertEqual(["components" in each for each in self.discord.sent], [False, True])

    def test_a_command_is_answered_where_only_he_sees_it(self):
        async def then(_):
            await self.discord.says("INTERACTION_CREATE", fake.command("stop"))
            await self.discord.until(lambda: self.discord.named("PATCH", "/messages/@original"))

        with mock.patch.object(brains, "stop", mock.AsyncMock(return_value=True)):
            self.on_the_line(then)
        self.assertEqual(self.discord.named("POST", "/callback"), [{"type": 5, "data": {"flags": wire.ONLY_HIM}}])
        self.assertEqual((self.discord.named("PATCH", "/messages/@original")[0]["content"], self.discord.sent), ("Stopped.", []))


class TestFiles(Case):
    def test_a_picture_goes_along(self):
        async def then(_):
            await self.discord.says("MESSAGE_CREATE", fake.message("", attachments=[
                {"id": "1", "filename": "lamp.png", "content_type": "image/png", "size": 9, "url": "https://cdn.discordapp.com/lamp.png"}]))
            await self.discord.until(lambda: self.discord.sent)

        self.on_the_line(then)
        self.assertEqual(self.ask.call_args.kwargs["images"], [(b"\x89PNG lamp", "image/png")])

    def test_a_file_is_fetched_from_discord_alone(self):
        for url in ("https://files.example.com/lamp.png", "http://cdn.discordapp.com/lamp.png", "https://cdn.discordapp.com.example.com/x", ""):
            with self.assertRaises(wire.Problem):
                asyncio.run(wire.fetch(url))

    def test_a_voice_note_is_answered_with_one(self):
        self.discord.files["https://cdn.discordapp.com/voice.ogg"] = b"his"
        spoken = ogg((0, 30), (48000, 100), (96000, 50))

        async def then(_):
            await self.discord.says("MESSAGE_CREATE", fake.message("", flags=wire.VOICE, attachments=[
                {"id": "1", "filename": "voice-message.ogg", "content_type": "audio/ogg", "size": 3, "url": "https://cdn.discordapp.com/voice.ogg"}]))
            await self.discord.until(lambda: self.discord.sent)

        with mock.patch.object(stt, "available", return_value=True), mock.patch.object(stt, "transcribe", return_value=("lamp on", "en")) as heard, \
                mock.patch.object(tts, "available", return_value=True), mock.patch.object(tts, "speak", return_value=spoken):
            self.on_the_line(then)
        self.assertEqual(heard.call_args.args, (b"his", "voice-message.ogg"))
        sent = self.discord.sent[0]
        self.assertEqual((sent["flags"], sent["files"]), (wire.VOICE, {"voice-message.ogg": spoken}))
        self.assertEqual(sent["attachments"][0]["duration_secs"], 2.0)
        bars = base64.b64decode(sent["attachments"][0]["waveform"])
        self.assertEqual((len(bars), bars[0]), (2, 255))

    def test_a_picture_of_his_is_sent(self):
        async def then(_):
            path = files.root() / "chart.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"chart")
            await line.Discord(fake.DM).picture(str(path), "chart.png", "image/png", "The week")

        self.on_the_line(then)
        self.assertEqual((self.discord.sent[0]["content"], self.discord.sent[0]["files"]), ("The week", {"chart.png": b"chart"}))


class TestSetUp(Case):
    def test_the_token_is_tried_and_gives_the_invitation(self):
        steps = asyncio.run(app.check({"bot_token": fake.TOKEN}))
        self.assertIn(f"client_id={fake.APP}&", steps[1].link)
        self.assertIn("permissions=70643622202368", steps[1].link)
        self.assertIsNone(line.configured())
        asyncio.run(app.connect({"bot_token": fake.TOKEN}))
        self.assertEqual([each["name"] for each in self.discord.named("PUT", "/commands")[0]], ["stop", "new", "status", "help"])
        self.assertEqual(line.configured(), fake.TOKEN)
        self.assertNotIn(fake.TOKEN, str(settings.get_all()) + str(db._conn.execute("SELECT * FROM settings").fetchall()))
        asyncio.run(app.leave())
        self.assertIsNone(line.configured())

    def test_a_wrong_token_and_one_of_a_person_are_refused(self):
        for bot, token, words in ((True, "old", "token"), (True, "\u2022\u2022", "token"), (False, fake.TOKEN, "person")):
            self.discord.bot = bot
            with self.assertRaises(chatapps.Refused) as refused:
                asyncio.run(app.connect({"bot_token": token}))
            self.assertEqual(str(refused.exception), app.PROBLEMS[words])
        self.assertIsNone(line.configured())

    def test_the_code_binds_the_account_that_sent_it(self):
        store.forget("discord")
        code = pairing.mint("discord").code

        async def then(_):
            await self.discord.says("MESSAGE_CREATE", fake.message(code))
            await self.discord.until(lambda: self.discord.sent)

        self.on_the_line(then)
        self.assertEqual({key: store.owner("discord")[key] for key in ("owner", "name", "chat")}, {"owner": fake.HIM, "name": "Alex Example", "chat": fake.DM})


if __name__ == "__main__":
    unittest.main()
