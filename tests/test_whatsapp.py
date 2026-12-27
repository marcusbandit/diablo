"""WhatsApp (hub/parts/whatsapp) against an invented bridge: linking, who is answered, what goes both ways, and how the line ends.
Nothing here reaches WhatsApp or starts the real program."""

import asyncio
import hashlib
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]

import httpx

import fakewhatsapp as fake
from hub import brains, chatapps, db, files, outside, questions, stt, tts
from hub.parts.chats import keeping, keys, marks, pairing, program, store, talk
from hub.parts.whatsapp import app, bridge, line

PICK = {"header": "Lamp", "question": "Which lamp shall I turn on?", "options": ["Desk", "Shelf"]}


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        db.init(str(self.tmp / "diablo.db"))
        self.bridge = fake.Bridge(linked=True)
        self.ask = mock.AsyncMock(return_value=brains.Turn(text="**Done**, sir.", backend="claude"))
        for each in (mock.patch.object(bridge, "transport", httpx.MockTransport(self.bridge)), mock.patch.object(program, "running", self.bridge.running),
                     mock.patch.object(program, "ready", mock.AsyncMock(side_effect=self.ready)), mock.patch.object(program, "room", return_value=2000),
                     mock.patch.object(tts, "_ffmpeg", return_value="/bin/true"), mock.patch.object(files, "root", return_value=self.tmp / "files"),
                     mock.patch.object(brains, "ask", self.ask), mock.patch.dict(talk._seen, clear=True), mock.patch.dict(keeping._states, clear=True), mock.patch.dict(line.now),
                     mock.patch.dict(os.environ, {"DIABLO_HTTPS_URL": "https://hub.example.com", "DIABLO_HUB_DB": str(self.tmp / "diablo.db"),
                                                  "DIABLO_CONNECTION_KEYS": str(self.tmp / "keys" / "keys.json")})):
            each.start()
            self.addCleanup(each.stop)

    async def ready(self, which):
        return program.folder(which) / "program-1"

    def on_the_line(self, then, number="spare", linked=fake.ME, wait=True):
        """Runs then() while the hub's session is open to the fake, and gives how the session ended."""
        async def run():
            keys.put("whatsapp", bridge.ADDRESS, {"number": number, "linked": linked})
            session = asyncio.create_task(line.session((number, linked)))
            state = lambda: keeping.state("whatsapp")
            if wait:
                await self.bridge.until(lambda: state().is_ == "on" or state().scan or session.done())
            try:
                await then()
                await asyncio.sleep(0)
            finally:
                if not session.done():
                    session.cancel()
                self.ended = (await asyncio.gather(session, return_exceptions=True))[0]

        asyncio.run(asyncio.wait_for(run(), 10))


class TestSpareNumber(Case):
    def setUp(self):
        super().setUp()
        store.bind("whatsapp", fake.HIM, "Alex Example", fake.HIM)

    def test_a_message_is_answered_once(self):
        async def then():
            for _ in range(2):
                self.assertEqual(await self.bridge.tells("message", fake.message("lamps on")), 200)
            await self.bridge.until(lambda: self.bridge.sent)
            await asyncio.sleep(0.05)

        self.on_the_line(then)
        self.assertEqual((self.ask.await_count, self.ask.call_args.args[1]), (1, "lamps on"))
        self.assertEqual([(each["kind"], each["phone"], each["message"]) for each in self.bridge.sent], [("message", fake.HIM, "*Done*, sir.")])
        self.assertIsNone(line.own(fake.HIM))

    def test_others_groups_and_his_own_lines_from_that_number_get_silence(self):
        async def then():
            for number, given in enumerate((fake.message("hi", chat=fake.STRANGER, sender=fake.STRANGER), fake.message("hi", chat="12036@g.us"),
                                            fake.message("hi", chat="status@broadcast"), fake.message("hi", chat=fake.HIM, sender=fake.ME, mine=True))):
                await self.bridge.tells("message", {**given, "id": f"X{number}"})
            await asyncio.sleep(0.1)

        self.on_the_line(then)
        self.assertEqual((self.ask.await_count, self.bridge.sent), (0, []))

    def test_nothing_counts_without_the_signature(self):
        async def then():
            self.assertEqual(await self.bridge.tells("message", fake.message("lamps on"), secret="guessed"), 401)
            await asyncio.sleep(0.05)

        self.on_the_line(then)
        self.assertEqual(self.ask.await_count, 0)

    def test_a_question_is_answered_with_its_number(self):
        q = questions.ask("main", PICK)

        async def then():
            await chatapps.show(line.own(fake.HIM), q)
            await self.bridge.tells("message", fake.message("2"))
            await self.bridge.until(lambda: questions.get(q["id"])["state"] == "answered")

        self.on_the_line(then)
        self.assertIn("1. Desk\n2. Shelf", self.bridge.sent[0]["message"])
        self.assertIn("Reply with the number.", self.bridge.sent[0]["message"])
        self.assertEqual(questions.get(q["id"])["answer"]["labels"], ["Shelf"])

    def test_a_card_and_a_command_go_out_as_they_are_written(self):
        q = questions.ask("main", {"header": "Run it", "question": "Remove hub/__init__.py and ~~old~~?", "options": ["Yes, remove them", "No, keep the files"],
                                   "approval": {"fields": [], "body": "# See [the plan](https://example.com)", "approve": 1}})

        async def then():
            chat = line.own(fake.HIM)
            await chat.card(q)
            await chat.code("rm '```' hub/__init__.py")
            await chat.code("rm -rf *.log ~/_old_")

        self.on_the_line(then)
        card, command, other = (each["message"] for each in self.bridge.sent)
        self.assertTrue(card.startswith("*Run it*\n```Remove hub/__init__.py and ~~old~~?```\n"))
        self.assertIn("> # See [the plan](https://example.com)\n", card)
        self.assertEqual(command, "```rm '`\u2060`\u2060`' hub/__init__.py```")
        self.assertEqual(other, "```\nrm -rf *.log ~/_old_\n```")

    def test_a_picture_comes_in_and_leaves_nothing_on_disk(self):
        self.bridge.media["IN1"] = b"\x89PNG lamp"

        async def then():
            await self.bridge.tells("message", fake.message("is it on?", image={"url": "https://example.com/x"}))
            await self.bridge.until(lambda: self.bridge.sent)
            self.assertEqual(list((self.bridge.data / "statics").rglob("*.bin")), [])

        self.on_the_line(then)
        self.assertEqual(len(db.get_messages(5)[0]["meta"]["attachments"]), 1)
        self.assertEqual(self.bridge.sent[0]["message"], "*Done*, sir.")

    def test_a_path_outside_its_folder_is_not_read(self):
        (self.tmp / "secret").write_text("no")
        for path in ("../../secret", "/etc/hostname", "statics/media/../../../../secret"):
            with self.assertRaises(bridge.Problem):
                bridge.taken(self.tmp / "bridges" / "data", path)
        self.assertTrue((self.tmp / "secret").exists())

    def test_a_voice_note_is_answered_as_one(self):
        self.bridge.media["IN1"] = b"OggS"

        async def then():
            await self.bridge.tells("message", fake.message(audio={"url": "https://example.com/x"}))
            await self.bridge.until(lambda: self.bridge.sent)

        with mock.patch.object(stt, "available", return_value=True), mock.patch.object(stt, "transcribe", return_value=("lamp on", "en")) as heard, \
                mock.patch.object(tts, "available", return_value=True), mock.patch.object(tts, "speak", return_value=b"OggS back"):
            self.on_the_line(then)
        self.assertEqual(heard.call_args.args, (b"OggS", "voice.ogg"))
        self.assertEqual((self.bridge.sent[0]["kind"], self.bridge.sent[0]["files"]), ("audio", {"audio": ("voice.ogg", b"OggS back")}))

    def test_a_picture_and_a_file_go_out(self):
        (self.tmp / "a.png").write_bytes(b"\x89PNG")

        async def then():
            chat = line.own(fake.HIM)
            await chat.picture(str(self.tmp / "a.png"), "week.png", "image/png", "The **week**")
            await chat.file(str(self.tmp / "a.png"), "week.pdf", "application/pdf", "")
            await chat.speak(b"OggS")

        self.on_the_line(then)
        self.assertEqual([(each["kind"], each["files"], each.get("caption"), each.get("ptt")) for each in self.bridge.sent], [
            ("image", {"image": ("week.png", b"\x89PNG")}, "The *week*", None), ("file", {"file": ("week.pdf", b"\x89PNG")}, "", None),
            ("audio", {"audio": ("voice.ogg", b"OggS")}, None, "true")])

    def test_signed_out_on_the_phone_ends_it_with_why(self):
        kept = program.folder(bridge.PROGRAM) / "data" / "account.db"

        async def then():
            kept.write_text("keys")
            await self.bridge.tells("device.logged_out", {"code": 401})
            await asyncio.sleep(0.1)

        self.on_the_line(then)
        self.assertFalse(kept.exists())
        self.assertEqual(str(self.ended), line.PROBLEMS["out"])
        self.assertIsInstance(self.ended, chatapps.Refused)
        self.assertIsNone(line.configured())
        self.assertFalse(program.folder(bridge.PROGRAM).joinpath("data").exists())

    def test_a_ban_and_a_crash_end_it_differently(self):
        async def banned():
            await self.bridge.tells("device.temporary_ban", {"code": 101, "expires_in_seconds": 7200})
            await asyncio.sleep(0.1)

        async def crashed():
            self.bridge.process.ended.set()
            await asyncio.sleep(0.1)

        self.on_the_line(banned)
        self.assertEqual((str(self.ended), self.ended.wait_s), (line.PROBLEMS["banned"], 7200))
        self.assertIsNotNone(line.configured())
        keeping._states.clear()
        self.on_the_line(crashed)
        self.assertIsInstance(self.ended, bridge.Problem)
        self.assertIsNotNone(line.configured())

    def test_it_starts_again_with_the_device_it_has(self):
        async def then():
            pass

        for _ in range(2):
            keeping._states.clear()
            self.on_the_line(then)
            self.assertIsInstance(self.ended, asyncio.CancelledError)
        self.assertEqual([call for call in self.bridge.calls if call[:2] == ("POST", "/devices")], [])

    def test_what_came_while_it_was_away_is_answered_once_it_is_signed_in(self):
        self.bridge.online = False

        async def then():
            await self.bridge.until(lambda: any(path.endswith("/status") for _, path, _ in self.bridge.calls))
            for number in range(2):
                await self.bridge.tells("message", fake.message(f"line {number}", id=f"W{number}"))
            await asyncio.sleep(0.05)
            self.assertEqual(self.ask.await_count, 0)
            self.bridge.online = True
            await self.bridge.until(lambda: self.ask.await_count == 2)

        self.on_the_line(then, wait=False)
        self.assertEqual([call.args[1] for call in self.ask.call_args_list], ["line 0", "line 1"])

    def test_a_yes_to_another_message_is_no_yes_to_the_card(self):
        async def then():
            chat = line.own(fake.HIM)
            card = {"id": "q", "whatsapp": {"message": "3EB0AAAA"}}
            with mock.patch.object(chatapps.answering, "card_said", return_value=(card, 0)), mock.patch.object(chatapps, "answer_card", mock.AsyncMock(return_value="Done.")):
                for replied, taken in (("3EB0BBBB", False), ("3EB00000", False), ("AC123", False), ("3EB0AAAA", True), (None, True)):
                    self.assertEqual(await chatapps.card_said(chat, chatapps.Said(id="X", replies_to=replied), "yes"), taken, replied)

        self.on_the_line(then)

    def test_what_he_forwards_is_read_and_is_no_order(self):
        q = questions.ask("main", PICK)

        async def then():
            await self.bridge.tells("message", fake.message("1", id="F1", forwarded=True))
            await self.bridge.until(lambda: self.ask.await_count == 1)
            await self.bridge.tells("message", fake.message("/stop", id="F2", forwarded=True))
            await self.bridge.until(lambda: self.ask.await_count == 2)

        self.on_the_line(then)
        self.assertEqual(questions.get(q["id"])["state"], "pending")
        self.assertEqual([call.args[1] for call in self.ask.call_args_list], ["Forwarded:\n1", "Forwarded:\n/stop"])
        self.assertIn(talk.FORWARDED, self.ask.call_args.kwargs["notes"])
        self.assertEqual((self.ask.call_args.kwargs["order"], self.ask.call_args.kwargs["untrusted"]), ("", outside.FORWARDED))
        self.assertTrue(all(row["meta"]["forwarded"] for row in db.get_messages(5) if row["role"] == "user"))

    def test_a_forwarded_voice_note_is_a_file_and_not_his_voice(self):
        self.bridge.media["IN1"] = b"OggS"

        async def then():
            await self.bridge.tells("message", fake.message(audio={"url": "https://example.com/x"}, forwarded=True))
            await self.bridge.until(lambda: self.bridge.sent)

        with mock.patch.object(stt, "transcribe") as heard:
            self.on_the_line(then)
        self.assertEqual((heard.call_count, len(db.get_messages(5)[0]["meta"]["attachments"])), (0, 1))

    def test_the_bridge_listens_here_alone_and_knows_its_secrets_from_the_environment(self):
        async def then():
            pass

        self.on_the_line(then)
        env = self.bridge.env
        self.assertEqual((env["APP_HOST"], env["APP_UI_ENABLED"], env["MCP_ENABLED"], env["APP_STATICS_REQUIRE_AUTH"]), ("127.0.0.1", "false", "false", "true"))
        self.assertTrue(env["WHATSAPP_WEBHOOK"].startswith("http://127.0.0.1:"))
        self.assertIn("mode=memory", env["CHAT_STORAGE_URI"])
        self.assertEqual(env["CHAT_STORAGE_MAX_OPEN_CONNS"], "1")
        self.assertNotIn("HOME", env)


class TestOwnNumber(Case):
    def test_only_his_chat_with_himself_is_read_and_each_reply_says_whose_it_is(self):
        store.bind("whatsapp", fake.ME, "+4520000001", fake.ME)

        async def then():
            await self.bridge.tells("message", fake.message("hi", chat=fake.HIM, sender=fake.HIM, id="A"))
            await self.bridge.tells("message", fake.message("on my way", chat=fake.HIM, sender=fake.ME, mine=True, id="B"))
            await self.bridge.tells("message", fake.message("lamps on", chat=fake.ME, sender=fake.ME, mine=True, id="C"))
            await self.bridge.until(lambda: self.bridge.sent)
            await self.bridge.tells("message", fake.message("*Diablo*\nDone", chat=fake.ME, sender=fake.ME, mine=True, id="OUT1"))
            await asyncio.sleep(0.05)

        self.on_the_line(then, number="own")
        self.assertEqual([call.args[1] for call in self.ask.call_args_list], ["lamps on"])
        self.assertEqual([(each["phone"], each["message"]) for each in self.bridge.sent], [(fake.ME, "*Diablo*\n*Done*, sir.")])


class TestLinking(Case):
    def setUp(self):
        super().setUp()
        self.bridge.linked = False

    def test_he_scans_a_code_and_his_own_number_needs_no_other_one(self):
        old = program.folder(bridge.PROGRAM) / "data" / "old.db"
        old.parent.mkdir(parents=True)
        old.write_text("another device")

        async def then():
            self.assertTrue(keeping.state("whatsapp").scan.startswith("data:image/png;base64,"))
            await self.bridge.scans()
            await self.bridge.until(lambda: keeping.state("whatsapp").is_ == "on")

        self.on_the_line(then, number="own", linked="")
        self.assertFalse(old.exists())
        self.assertEqual(keeping.state("whatsapp").scan, "")
        self.assertEqual({key: store.owner("whatsapp")[key] for key in ("owner", "chat")}, {"owner": fake.ME, "chat": fake.ME})
        self.assertEqual(line.configured(), ("own", fake.ME))
        self.assertFalse(app.pairs())

    def test_a_spare_number_waits_for_the_pairing_code(self):
        async def then():
            await self.bridge.scans()
            await self.bridge.until(lambda: keeping.state("whatsapp").is_ == "on")
            self.assertIsNone(store.owner("whatsapp"))
            await self.bridge.tells("message", fake.message(pairing.mint("whatsapp").code))
            await self.bridge.until(lambda: self.bridge.sent)

        self.on_the_line(then, linked="")
        self.assertTrue(app.pairs())
        self.assertEqual(store.owner("whatsapp")["owner"], fake.HIM)
        self.assertEqual(self.ask.await_count, 0)

    def test_a_code_nobody_scans_is_renewed_and_then_given_up(self):
        self.bridge.good_s = 5

        async def then():
            await self.bridge.until(lambda: len([1 for _, path, _ in self.bridge.calls if path.endswith("/login")]) > 1)
            await asyncio.sleep(0.3)

        with mock.patch.object(line, "LINK_S", 0.3), mock.patch.object(line, "PAIRS_S", 0.05), mock.patch.object(bridge.Bridge, "code", mock.AsyncMock(return_value=(fake.PNG, 0.1))):
            async def short():
                await asyncio.sleep(0.6)
            self.on_the_line(short, linked="")
        self.assertEqual(str(self.ended), line.PROBLEMS["late"])
        self.assertIsNone(line.configured())

    def test_too_little_memory_is_said_before_anything_starts(self):
        with mock.patch.object(program, "room", return_value=200):
            with self.assertRaises(chatapps.Refused) as refused:
                asyncio.run(app.connect({"number": "own"}))
            self.assertEqual(str(refused.exception), app.PROBLEMS["memory"])

            async def then():
                pass

            self.on_the_line(then)
        self.assertIsInstance(self.ended, keeping.Later)
        self.assertEqual(self.bridge.starts, 0)

    def test_leaving_takes_the_hub_off_his_linked_devices(self):
        self.bridge.linked = True

        async def then():
            self.assertEqual(await app.leave(), "")

        self.on_the_line(then)
        self.assertIn("/devices/4520000001:7@s.whatsapp.net/logout", [path for _, path, _ in self.bridge.calls])
        self.assertFalse(self.bridge.linked)
        self.assertIsNone(line.configured())

    def test_leaving_says_what_is_left_when_whatsapp_could_not_be_told(self):
        self.bridge.linked, self.bridge.online = True, False

        async def then():
            await self.bridge.until(lambda: line.now["open"])
            self.assertEqual(await app.leave(), line.PROBLEMS["stays"])

        self.on_the_line(then, wait=False)
        keys.put("whatsapp", bridge.ADDRESS, {"number": "own", "linked": fake.ME})
        self.assertEqual(asyncio.run(app.connect({"number": "spare"})), line.PROBLEMS["stays"])
        self.assertEqual(asyncio.run(app.leave()), "")

    def test_a_code_scanned_as_it_runs_out_still_links(self):
        async def then():
            await self.bridge.until(lambda: not keeping.state("whatsapp").scan)
            await self.bridge.scans()
            await self.bridge.until(lambda: keeping.state("whatsapp").is_ == "on")

        with mock.patch.object(bridge.Bridge, "code", mock.AsyncMock(return_value=(fake.PNG, 0.1))) as code:
            self.on_the_line(then, linked="")
        self.assertEqual(code.await_count, 1)


class TestProgram(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        patch = mock.patch.dict(os.environ, {"DIABLO_HUB_DB": str(self.tmp / "diablo.db")})
        patch.start()
        self.addCleanup(patch.stop)
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as held:
            held.writestr("README.md", "read me")
            held.writestr("linux-test", "#!/bin/sh\necho $$ > pid\ncat /proc/self/oom_score_adj > last\nexec sleep 30\n")
        self.packed = packed.getvalue()

    def program(self, sha=None):
        build = program.Build("https://example.com/it.zip", sha or hashlib.sha256(self.packed).hexdigest(), "linux-test")
        return program.Program(id="test", version="1", takes_mb=10, builds={os.uname().machine: build})

    def ready(self, which):
        with mock.patch.object(program, "transport", httpx.MockTransport(lambda request: httpx.Response(200, content=self.packed))):
            return asyncio.run(program.ready(which))

    def test_forgetting_what_was_never_here_makes_no_folder(self):
        program.forget(self.program())
        self.assertFalse(program.home().exists())
        self.ready(self.program())
        program.forget(self.program())
        self.assertEqual(list(program.home().iterdir()), [])

    def test_the_one_file_it_was_checked_to_be_is_taken(self):
        place = self.ready(self.program())
        self.assertTrue(place.read_text().startswith("#!/bin/sh"))
        self.assertEqual(stat.S_IMODE(place.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(place.parent.stat().st_mode), 0o700)
        self.assertEqual([each.name for each in place.parent.iterdir()], ["program-1"])

    def test_any_other_file_is_not(self):
        with self.assertRaises(program.Missing):
            self.ready(self.program("0" * 64))
        self.assertEqual(list(program.folder(self.program()).iterdir()), [])
        with self.assertRaises(program.Missing):
            asyncio.run(program.ready(program.Program(id="test", version="1", takes_mb=10, builds={})))

    def test_it_runs_with_little_around_it_and_ends_with_the_line(self):
        place = self.ready(self.program())

        async def run():
            async with program.running(place) as process:
                for _ in range(200):
                    if (place.parent / "last").exists() and (place.parent / "last").read_text():
                        break
                    await asyncio.sleep(0.02)
                self.assertIsNone(process.returncode)
            return process.returncode

        self.assertIsNotNone(asyncio.run(run()))
        self.assertEqual((place.parent / "last").read_text().strip(), "900")


    def test_a_session_does_not_come_across_the_keys(self):
        command = program.hook_entry()["hooks"][0]["command"]
        place = program.home() / "whatsapp" / "data" / "storages" / "whatsapp.db"
        for tool, passes in ((f"cp {place} /tmp/x", False), ("cd ~/diablo-hub && ls bridges/", False), ("find ~/diablo-hub/bridges", False),
                             ("cat hub/parts/whatsapp/bridge.py", True), ("build two bridges", True), ("ls footbridges/", True)):
            ran = subprocess.run(["sh", "-c", command], input=json.dumps({"tool_input": {"command": tool}}), text=True, capture_output=True)
            self.assertEqual(ran.returncode, 0 if passes else 2, tool)


class TestMarks(unittest.TestCase):
    def test_markdown_as_whatsapp_writes_it(self):
        self.assertEqual(marks.starred("# Today\n**Two** things, ~~three~~: [plan](https://example.com/a) `**x**`"),
                         "*Today*\n*Two* things, ~three~: plan: https://example.com/a `**x**`")
        self.assertEqual(marks.bare("# Today\n**Two** things `x`"), "Today\nTwo things x")


if __name__ == "__main__":
    unittest.main()
