"""Signal (hub/parts/signal) against an invented signal-cli: linking, who is answered, what goes both ways, and how the line ends.
Nothing here reaches Signal or starts the real program."""

import asyncio
import base64
import hashlib
import io
import os
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]

import fakesignal as fake
from hub import brains, chatapps, db, files, questions, stt, tts
from hub.parts.chats import keeping, keys, marks, pairing, program, store, talk
from hub.parts.signal import app, bridge, line


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        db.init(str(self.tmp / "diablo.db"))
        self.bridge = fake.Bridge(linked=True)
        self.ask = mock.AsyncMock(return_value=brains.Turn(text="**Done**, sir.", backend="claude"))
        for each in (mock.patch.object(program, "running", self.bridge.running), mock.patch.object(program, "ready", mock.AsyncMock(side_effect=self.ready)),
                     mock.patch.object(program, "room", return_value=2000), mock.patch.object(files, "root", return_value=self.tmp / "files"),
                     mock.patch.object(brains, "ask", self.ask), mock.patch.dict(talk._seen, clear=True), mock.patch.dict(keeping._states, clear=True), mock.patch.dict(line.now), mock.patch.object(bridge, "LOOK_IN_S", 0.01), mock.patch.object(line, "SAYS_S", 0.05),
                     mock.patch.dict(os.environ, {"DIABLO_HTTPS_URL": "https://hub.example.com", "DIABLO_HUB_DB": str(self.tmp / "diablo.db"),
                                                  "DIABLO_CONNECTION_KEYS": str(self.tmp / "keys" / "keys.json")})):
            each.start()
            self.addCleanup(each.stop)

    async def ready(self, which):
        return program.folder(which) / "program-1"

    def on_the_line(self, then, number="spare", linked=True, wait=True):
        """Runs then() while the hub's session is open to the fake, and keeps how the session ended."""
        async def run():
            given = (number, fake.ME) if linked else (number, "")
            keys.put("signal", bridge.ADDRESS, dict(zip(("number", "linked"), given)))
            session = asyncio.create_task(line.session(given))
            state = lambda: keeping.state("signal")
            await self.bridge.until(lambda: state().is_ == "on" or state().scan or session.done() or not wait and self.bridge.process)
            try:
                await then()
                await asyncio.sleep(0.02)
                if not wait:
                    await self.bridge.until(session.done)
            finally:
                if not session.done():
                    session.cancel()
                self.ended = (await asyncio.gather(session, return_exceptions=True))[0]

        asyncio.run(asyncio.wait_for(run(), 10))


class TestSpareNumber(Case):
    def setUp(self):
        super().setUp()
        store.bind("signal", fake.HIM, "Alex Example", fake.HIM)

    def test_a_message_is_answered_once(self):
        async def then():
            for _ in range(2):
                self.bridge.tells(fake.message("lamps on"))
            await self.bridge.until(lambda: self.bridge.sent)
            await asyncio.sleep(0.05)

        self.on_the_line(then)
        self.assertEqual((self.ask.await_count, self.ask.call_args.args[1]), (1, "lamps on"))
        self.assertEqual(self.bridge.sent, [{"account": fake.ME, "message": "Done, sir.", "recipient": [fake.HIM]}])
        self.assertIsNone(line.own(fake.HIM))

    def test_others_groups_and_his_own_lines_from_that_number_get_silence_and_leave_no_file(self):
        async def then():
            place = self.bridge.keeps("a.jpg", b"theirs")
            pictures = [{"id": "a.jpg", "contentType": "image/jpeg", "size": 6}]
            for number, given in enumerate((fake.message("hi", fake.STRANGER, attachments=pictures), fake.message("hi", groupInfo={"groupId": "x"}), fake.note("hi", fake.HIM), fake.note("hi"),
                                            {"sourceUuid": fake.HIM, "typingMessage": {"action": "STARTED"}}, {"sourceUuid": fake.HIM, "dataMessage": {"reaction": {"emoji": "x"}}})):
                self.bridge.tells({**given, "timestamp": 1700000000100 + number})
            await asyncio.sleep(0.1)
            self.assertFalse(place.exists())

        self.on_the_line(then)
        self.assertEqual((self.ask.await_count, self.bridge.sent), (0, []))

    def test_a_question_is_answered_with_its_number(self):
        q = questions.ask("main", {"header": "Lamp", "question": "Which __lamp__ shall I turn on?", "options": ["Desk", "Shelf"]})

        async def then():
            await chatapps.show(line.own(fake.HIM), q)
            self.bridge.tells(fake.message("2"))
            await self.bridge.until(lambda: questions.get(q["id"])["state"] == "answered")

        self.on_the_line(then)
        self.assertTrue(self.bridge.sent[0]["message"].startswith("Lamp\nWhich __lamp__ shall I turn on?\n"))
        self.assertIn("2. Shelf", self.bridge.sent[0]["message"])
        self.assertEqual(questions.get(q["id"])["answer"]["labels"], ["Shelf"])

    def test_a_reply_says_which_message_it_is_to(self):
        with mock.patch.dict(line.now, {"me": fake.ME}):
            given = line.read(fake.message("yes", quote={"id": 1700000000000, "text": "Shall I send the mail to Alex?"}))
        self.assertEqual((given.said.replies_to, given.said.replied), ("1700000000000", "Shall I send the mail to Alex?"))

    def test_a_picture_comes_in_and_leaves_nothing_on_disk(self):
        async def then():
            place = self.bridge.keeps("a.jpg", b"\xff\xd8 lamp")
            self.bridge.tells(fake.message("this one", attachments=[{"id": "a.jpg", "contentType": "image/jpeg", "size": 7}]))
            await self.bridge.until(lambda: self.bridge.sent)
            self.assertFalse(place.exists())

        self.on_the_line(then)
        self.assertEqual(self.ask.call_args.kwargs["images"], [(b"\xff\xd8 lamp", "image/jpeg")])

    def test_a_path_outside_its_folder_is_not_read(self):
        (self.tmp / "attachments").mkdir()
        (self.tmp / "secret").write_text("x")
        for name in ("../secret", str(self.tmp / "secret"), "", ".", "gone"):
            with self.assertRaises(bridge.Problem):
                bridge.taken(self.tmp, name)
        self.assertTrue((self.tmp / "secret").exists())

    def test_a_voice_note_is_answered_as_one(self):
        async def then():
            self.bridge.keeps("v.ogg", b"his")
            self.bridge.tells(fake.message(attachments=[{"id": "v.ogg", "contentType": "audio/ogg; codecs=opus", "size": 3, "isVoiceNote": True}]))
            await self.bridge.until(lambda: self.bridge.sent)

        with mock.patch.object(stt, "available", return_value=True), mock.patch.object(stt, "transcribe", return_value=("lamp on", "en")) as heard, \
                mock.patch.object(tts, "available", return_value=True), mock.patch.object(tts, "speak", return_value=b"spoken"):
            self.on_the_line(then)
        self.assertEqual(heard.call_args.args[0], b"his")
        sent = self.bridge.sent[0]
        self.assertEqual((sent["voiceNote"], sent["attachments"]), (True, ["data:audio/ogg;filename=voice.ogg;base64," + base64.b64encode(b"spoken").decode()]))

    def test_a_file_goes_out(self):
        async def then():
            place = self.tmp / "chart.png"
            place.write_bytes(b"chart")
            await line.own(fake.HIM).picture(str(place), "the week, all of it.png", "image/png", "**The** week")

        self.on_the_line(then)
        self.assertEqual((self.bridge.sent[0]["message"], self.bridge.sent[0]["attachments"]),
                         ("The week", ["data:image/png;filename=the%20week%2C%20all%20of%20it.png;base64," + base64.b64encode(b"chart").decode()]))

    def test_signed_out_on_the_phone_ends_it_with_why(self):
        async def gone():
            self.bridge.linked = False
            self.bridge.complains("WARN  LibSignalChatConnection - [connect] Failure: org.example.DeviceDeregisteredException")
            await asyncio.sleep(0.05)

        async def then():
            self.bridge.complains("WARN  SignalAccountFiles - Ignoring +4520000001: User is not registered. (NotRegisteredException)")

        kept = program.folder(bridge.PROGRAM) / "data" / "account.db"
        self.on_the_line(gone)
        self.assertIsInstance(self.ended, bridge.Problem)
        self.assertEqual(line.configured(), ("spare", fake.ME))
        kept.write_text("keys")
        self.bridge.process = None
        keeping._states.clear()
        self.on_the_line(then, wait=False)
        self.assertEqual((type(self.ended), str(self.ended)), (chatapps.Refused, line.PROBLEMS["out"]))
        self.assertFalse(kept.exists())
        self.assertIsNone(line.configured())

    def test_a_complaint_about_one_message_changes_nothing(self):
        async def then():
            self.bridge.complains("WARN  SignalServiceMessageSender - Got an AuthorizationFailedException when trying to send using sealed sender. Falling back.")
            await self.bridge.until(lambda: len([1 for method, _ in self.bridge.calls if method == "listAccounts"]) == 2)
            self.bridge.tells(fake.message("lamps on"))
            await self.bridge.until(lambda: self.bridge.sent)

        self.on_the_line(then)
        self.assertIsInstance(self.ended, asyncio.CancelledError)
        self.assertEqual(line.configured(), ("spare", fake.ME))

    def test_a_new_safety_number_is_said_when_it_is_his(self):
        async def then():
            for sender, problem in ((fake.STRANGER, ""), (fake.HIM, line.PROBLEMS["changed"])):
                self.bridge.tells({"sourceUuid": sender, "timestamp": 1}, "UntrustedIdentityException")
                await asyncio.sleep(0.03)
                self.assertEqual(keeping.state("signal").problem, problem)

        self.on_the_line(then)
        self.assertEqual(self.ask.await_count, 0)

    def test_no_file_of_a_stranger_stays_and_an_old_one_of_his_neither(self):
        def picture(name):
            return {"id": name, "contentType": "image/jpeg", "size": 1}

        async def then():
            theirs = [self.bridge.keeps(name, b"x") for name in ("link.jpg", "quote.jpg", "face.jpg", "edit.jpg", "file.jpg", "file.jpg.preview")]
            old = self.bridge.keeps("old.jpg", b"x")
            os.utime(old, (1, 1))
            self.bridge.tells({**fake.message("hi", fake.STRANGER, attachments=[picture("file.jpg")], previews=[{"url": "https://example.com", "image": picture("link.jpg")}],
                                              quote={"id": 1, "attachments": [{"contentType": "image/jpeg", "thumbnail": picture("quote.jpg")}]},
                                              contacts=[{"avatar": {"attachment": picture("face.jpg")}}])})
            self.bridge.tells({"sourceUuid": fake.STRANGER, "timestamp": 5, "editMessage": {"targetSentTimestamp": 1, "dataMessage": {"message": "x", "attachments": [picture("edit.jpg")]}}})
            await asyncio.sleep(0.05)
            self.assertEqual([each.name for each in [*theirs, old] if each.exists()], [])

        self.on_the_line(then)

    def test_a_long_message_is_read_once(self):
        async def then():
            place = self.bridge.keeps("long.txt", b"lamps on" * 400)
            self.bridge.tells(fake.message("lamps on" * 400, attachments=[{"id": "long.txt", "contentType": "text/x-signal-plain", "size": 3200}]))
            await self.bridge.until(lambda: self.bridge.sent)
            self.assertFalse(place.exists())

        self.on_the_line(then)
        self.assertNotIn("attachments", db.get_messages(5)[0]["meta"])

    def test_an_account_without_a_number_works_as_any_other(self):
        self.bridge.number = None

        async def then():
            self.assertEqual((keeping.state("signal").name, keeping.state("signal").link), ("", ""))
            self.bridge.tells(fake.message("lamps on"))
            await self.bridge.until(lambda: self.bridge.sent)

        self.on_the_line(then)

    def test_a_program_that_reads_nothing_ends_the_call(self):
        async def then():
            with mock.patch.object(self.bridge.process, "drain", asyncio.Event().wait), self.assertRaises(bridge.Problem):
                await line.now["bridge"].call("send", wait_s=0.05, account=fake.ME, message="x")

        self.on_the_line(then)

    def test_a_crash_ends_it_and_each_call_that_waits(self):
        async def then():
            waits = asyncio.create_task(line.now["bridge"].call("finishLink"))
            await asyncio.sleep(0.02)
            self.bridge.process.stops()
            with self.assertRaises(bridge.Problem):
                await waits

        self.on_the_line(then)
        self.assertIsInstance(self.ended, bridge.Problem)
        self.assertEqual(line.configured(), ("spare", fake.ME))

    def test_an_account_it_cannot_open_is_tried_later(self):
        self.bridge.linked = False

        async def then():
            pass

        self.on_the_line(then)
        self.assertIsInstance(self.ended, keeping.Later)

    def test_no_port_and_no_secret_is_in_how_it_starts(self):
        async def then():
            pass

        self.on_the_line(then)
        self.assertEqual(self.bridge.args, ("--config", str(self.bridge.data), "jsonRpc", "--ignore-stories", "--ignore-avatars", "--ignore-stickers"))


class TestOwnNumber(Case):
    def test_only_note_to_self_is_read_and_each_reply_says_whose_it_is(self):
        store.bind("signal", fake.ME, fake.NUMBER, fake.ME)

        async def then():
            for number, given in enumerate((fake.message("hi"), fake.note("on my way", fake.HIM), fake.message("hi", fake.ME), {**fake.note("hi"), "sourceUuid": fake.STRANGER})):
                self.bridge.tells({**given, "timestamp": 1700000000100 + number})
            self.bridge.tells(fake.note("lamps on", at=1700000000200))
            await self.bridge.until(lambda: self.bridge.sent)
            await asyncio.sleep(0.05)

        self.on_the_line(then, number="own")
        self.assertEqual([call.args[1] for call in self.ask.call_args_list], ["lamps on"])
        self.assertEqual(self.bridge.sent, [{"account": fake.ME, "message": "Diablo\nDone, sir.", "noteToSelf": True, "textStyle": ["0:6:BOLD"]}])


class TestLinking(Case):
    def setUp(self):
        super().setUp()
        self.bridge.linked = False

    def test_he_scans_a_code_and_his_own_number_needs_no_other_one(self):
        old = program.folder(bridge.PROGRAM) / "data" / "old.db"
        old.parent.mkdir(parents=True)
        old.write_text("another device")

        async def then():
            self.assertEqual(keeping.state("signal").scan, fake.CODE)
            self.bridge.scans()
            await self.bridge.until(lambda: keeping.state("signal").is_ == "on")

        self.on_the_line(then, number="own", linked=False)
        self.assertFalse(old.exists())
        self.assertEqual((keeping.state("signal").scan, keeping.state("signal").link), ("", ""))
        self.assertEqual({key: store.owner("signal")[key] for key in ("owner", "chat")}, {"owner": fake.ME, "chat": fake.ME})
        self.assertEqual(line.configured(), ("own", fake.ME))
        self.assertFalse(app.pairs())

    def test_a_spare_number_waits_for_the_pairing_code(self):
        async def then():
            self.bridge.scans()
            await self.bridge.until(lambda: keeping.state("signal").is_ == "on")
            self.assertIsNone(store.owner("signal"))
            self.bridge.tells(fake.message(pairing.mint("signal").code))
            await self.bridge.until(lambda: self.bridge.sent)

        self.on_the_line(then, linked=False)
        self.assertTrue(app.pairs())
        self.assertEqual((store.owner("signal")["owner"], self.ask.await_count), (fake.HIM, 0))

    def test_a_code_nobody_scans_is_given_up(self):
        async def then():
            await asyncio.sleep(0.4)

        with mock.patch.object(line, "LINK_S", 0.2):
            self.on_the_line(then, linked=False)
        self.assertEqual(str(self.ended), line.PROBLEMS["late"])
        self.assertIsNone(line.configured())

    def test_leaving_says_what_is_left_on_his_phone(self):
        self.assertIsNone(asyncio.run(app.leave()) or None)
        keys.put("signal", bridge.ADDRESS, {"number": "own", "linked": fake.ME})
        self.assertEqual(asyncio.run(app.connect({"number": "own"})), line.PROBLEMS["stays"])
        keys.put("signal", bridge.ADDRESS, {"number": "own", "linked": fake.ME})
        self.assertEqual(asyncio.run(app.leave()), line.PROBLEMS["stays"])
        self.assertIsNone(line.configured())

    def test_too_little_memory_is_said_before_anything_starts(self):
        with mock.patch.object(program, "room", return_value=500):
            with self.assertRaises(chatapps.Refused) as refused:
                asyncio.run(app.connect({"number": "own"}))
        self.assertEqual(str(refused.exception), app.PROBLEMS["memory"])


class TestPackage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def package(self, *members):
        """An ar archive, which is what a Debian package is."""
        def tar(name, data):
            made = io.BytesIO()
            with tarfile.open(fileobj=made, mode="w:gz") as held:
                entry = tarfile.TarInfo(name)
                entry.size = len(data)
                held.addfile(entry, io.BytesIO(data))
            return made.getvalue()

        whole = b"!<arch>\n"
        for name, inside, data in (("debian-binary", None, b"2.0\n"), ("control.tar.gz", "./control", b"odd"), *members):
            data = tar(inside, data) if inside else data
            whole += f"{name:<16}{0:<12}{0:<6}{0:<6}{100644:<8}{len(data):<10}`\n".encode() + data + b"\n" * (len(data) % 2)
        place = self.tmp / "it.deb"
        place.write_bytes(whole)
        return place, hashlib.sha256(whole).hexdigest()

    def test_the_program_is_taken_out_of_a_debian_package(self):
        place, sha = self.package(("data.tar.gz", "./usr/bin/it", b"the program" * 5000))
        program.unpack(program.Build("https://example.com/it.deb", sha, "./usr/bin/it"), place, self.tmp / "it")
        self.assertEqual((self.tmp / "it").read_bytes(), b"the program" * 5000)

    def test_a_package_without_it_gives_nothing(self):
        for members in ((), (("data.tar.gz", "./usr/bin/other", b"x"),)):
            place, sha = self.package(*members)
            with self.assertRaises(program.Missing):
                program.unpack(program.Build("https://example.com/it.deb", sha, "./usr/bin/it"), place, self.tmp / "it")
        self.assertEqual([each.name for each in self.tmp.iterdir()], ["it.deb"])

    def test_nothing_is_fetched_onto_a_full_disk(self):
        with mock.patch.dict(os.environ, {"DIABLO_HUB_DB": str(self.tmp / "diablo.db")}), mock.patch.object(program.shutil, "disk_usage", return_value=mock.Mock(free=900 * 1024 * 1024)), \
                mock.patch.object(program, "fetch", mock.AsyncMock()) as fetch, self.assertRaises(program.Missing):
            asyncio.run(program.ready(program.Program(id="test", version="1", takes_mb=1, builds={os.uname().machine: program.Build("https://example.com/it", "0")})))
        fetch.assert_not_awaited()


class TestMarks(unittest.TestCase):
    def test_markdown_as_signal_shows_it(self):
        self.assertEqual(marks.bare("# Plan\n**Buy** ~~two~~ [lamps](https://example.com)\n```\nls\n```"), "Plan\nBuy two lamps: https://example.com\nls")


if __name__ == "__main__":
    unittest.main()
