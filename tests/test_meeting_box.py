"""Diablo's seat in an online meeting (hub/parts/meetings/box): which links it takes, what it makes of a page, and a whole meeting with a real
Chrome in its sandbox, real WebRTC over TCP and people who speak (fakemeeting.py)."""

import asyncio
import contextlib
import json
import logging
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hub.parts.meetings import seats
from hub.parts.meetings.box import parcel, reach, rooms, sound

try:
    import httpx
    import uvicorn
    from playwright.async_api import async_playwright
    from websockets.asyncio.client import connect
    from websockets.exceptions import ConnectionClosed, InvalidStatus

    import fakemeeting
    from hub.parts.meetings.box import seat, service
except ImportError:
    seat = service = fakemeeting = None
READY = os.environ.get("DIABLO_BROWSER_TESTS") == "must" or bool(seat and seat.program() and shutil.which("bwrap") and shutil.which("openssl"))
KEY = "a-key-of-the-tests"


def button(name, ref="e1", **more):
    return {"role": "button", "name": name, "ref": ref, **more}


def field(name, ref="e2", text=""):
    return {"role": "textbox", "name": name, "ref": ref, "text": text}


class WhichLinks(unittest.TestCase):
    def test_a_link_to_a_meeting_is_taken_and_nothing_else_of_it_kept(self):
        for link, room, address in (
            ("https://meet.google.com/abc-defg-hij?authuser=1&pli=1", "meet", "https://meet.google.com/abc-defg-hij?hl=en"),
            ("https://zoom.us/j/123456789", "zoom", "https://zoom.us/j/123456789"),
            ("https://example-org.zoom.us/j/12345678901?pwd=aB3.1&tk=personal&uname=Alex", "zoom", "https://example-org.zoom.us/j/12345678901?pwd=aB3.1"),
            ("https://teams.live.com/meet/9312345678901?p=Word1", "teams", "https://teams.live.com/meet/9312345678901?p=Word1"),
            ("https://teams.microsoft.com/l/meetup-join/19%3ameeting_Ab12%40thread.v2/0?context=%7b%22Tid%22%3a%22x%22%7d", "teams",
             "https://teams.microsoft.com/l/meetup-join/19%3ameeting_Ab12%40thread.v2/0?context=%7B%22Tid%22%3A%22x%22%7D"),
        ):
            found = rooms.room_for(link)
            self.assertIsNotNone(found, link)
            self.assertEqual((found[0].id, found[1]), (room, address))

    def test_every_other_link_is_refused(self):
        for link in ("", None, "http://meet.google.com/abc-defg-hij", "https://meet.google.com/", "https://meet.google.com/new", "https://meet.google.com/abc-defg-hij/more",
                     "https://meet.google.com.example.com/abc-defg-hij", "https://alex@meet.google.com/abc-defg-hij", "https://meet.google.com:8443/abc-defg-hij",
                     "https://accounts.google.com/signin", "https://zoom.us/signin", "https://zoom.us/s/123456789", "https://zoom.us/j/123456789/../../signin", "https://notzoom.us/j/123456789",
                     "https://teams.microsoft.com/", "https://login.microsoftonline.com/common/oauth2", "https://meet.example.com/room/open", "javascript:alert(1)", "https://zoom.us\\@example.com/j/123456789",
                     "https://meet.google.com/abc-defg-hij\n"[:-1] + "\x00"):
            self.assertIsNone(rooms.room_for(link), link)

    def test_the_page_of_the_tests_is_only_known_to_the_tests(self):
        with mock.patch.dict(os.environ, {rooms.EXAMPLE: "1"}):
            self.assertEqual(rooms.room_for("https://meet.example.com/room/open")[0].id, "example")

    def test_a_page_stays_with_its_service(self):
        meet, zoom, teams = rooms.Meet(), rooms.Zoom(), rooms.Teams()
        for room, address, goes in ((meet, "https://meet.google.com/abc-defg-hij?hl=en", ""), (meet, "https://accounts.google.com/v3/signin", "sign_in"), (meet, "https://workspace.google.com/", "away"),
                                    (zoom, "https://app.zoom.us/wc/123456789/join", ""), (zoom, "https://zoom.us/signin?from=x", "sign_in"), (zoom, "https://zoom.us.example.com/", "away"),
                                    (zoom, "http://zoom.us/j/123456789", "away"), (teams, "https://login.microsoftonline.com/common", "sign_in"), (teams, "file:///etc/passwd", "away"), (teams, "about:blank", "")):
            self.assertEqual(room.goes(address), goes, address)


class WhereItMayGo(unittest.IsolatedAsyncioTestCase):
    def test_only_the_hosts_and_networks_of_the_service(self):
        for service, host, may in (("meet", "meet.google.com", True), ("meet", "lh3.googleusercontent.com", True), ("meet", "142.250.82.17", True), ("meet", "2001:4860:4864:6::9", True), ("meet", "docs.google.com", False),
                                   ("meet", "meet.google.com.example.com", False), ("meet", "203.0.113.9", False), ("zoom", "app.zoom.us", True), ("zoom", "notzoom.us", False), ("zoom", "170.114.4.4", True),
                                   ("teams", "teams.live.com", True), ("teams", "statics.teams.cdn.office.net", True), ("teams", "52.113.1.1", True), ("teams", "meet.google.com", False), ("", "meet.google.com", False)):
            self.assertEqual(reach.reaches(service, host), may, (service, host))
        self.assertLessEqual({"meet", "zoom", "teams"}, set(reach.NAMES) & set(reach.NETWORKS))

    async def test_a_name_that_is_his_own_box_is_refused_also_when_it_is_one_of_the_service(self):
        async def look_up(host, port):
            return ["127.0.0.1"]

        door = reach.Door(look_up=look_up, own=list)
        for door.service in ("", "zoom"):
            with self.assertRaises(reach.Refused):
                await door.address("app.zoom.us", 443)


class WhatAPageSays(unittest.TestCase):
    ways = {
        "meet": (rooms.Meet(), ("Your name", "Ask to join", "Turn off camera", "Leave call"), ("Dit navn", "Anmod om at deltage", "Slå kamera fra", "Forlad opkald")),
        "zoom": (rooms.Zoom(), ("Your Name", "Join", "Stop my video", "Leave"), ("Dit navn", "Deltag", "Stop video", "Forlad")),
        "teams": (rooms.Teams(), ("Type your name", "Join now", "Turn camera off", "Leave (Ctrl+Shift+H)"), ("Skriv dit navn", "Deltag nu", "Slå kamera fra", "Forlad")),
    }

    def test_he_writes_his_name_turns_the_camera_off_and_joins_in_both_languages(self):
        for service, (room, *languages) in self.ways.items():
            for name, join, camera, leave in languages:
                page = [{"role": "generic", "children": [field(name), button(camera, "e3"), button(join, "e4")]}]
                self.assertEqual(room.step(page, "Diablo, an assistant"), ("name", "e2", "Diablo, an assistant"), service)
                page = [{"role": "generic", "children": [field(name, text="Diablo, an assistant"), button(camera, "e3"), button(join, "e4")]}]
                self.assertEqual(room.step(page, "Diablo, an assistant"), ("camera_off", "e3", None), service)
                self.assertEqual(room.step(page, "Diablo, an assistant", ("camera_off",)), ("join", "e4", None), service)
                self.assertEqual(room.state([button(leave)]), "in", service)

    def test_a_join_button_that_waits_for_the_name_is_not_pressed(self):
        self.assertIsNone(rooms.Meet().step([field("Your name", text="Diablo"), button("Ask to join", disabled=True)], "Diablo"))

    def test_a_browser_is_picked_where_an_app_is_offered(self):
        self.assertEqual(rooms.Teams().step([button("Join on the Teams app"), button("Continue on this browser", "e7")], "Diablo")[:2], ("browser", "e7"))
        self.assertEqual(rooms.Zoom().step([button("Launch Meeting"), {"role": "link", "name": "Join from your browser", "ref": "e7"}], "Diablo")[:2], ("browser", "e7"))

    def test_what_stands_in_the_way_is_told_apart(self):
        for room, words, state in (
            (rooms.Meet(), "Please wait until a meeting host brings you into the call", "waiting"), (rooms.Meet(), "Asking to be let in...", "waiting"),
            (rooms.Meet(), "You can't join this video call", "refused"), (rooms.Meet(), "No one responded to your request to join the call", "refused"),
            (rooms.Meet(), "You've been removed from the meeting", "removed"), (rooms.Meet(), "Sign in to join this meeting", "sign_in"),
            (rooms.Zoom(), "Host has joined. We've let them know you're here and will let you in soon", "waiting"), (rooms.Zoom(), "This meeting has been ended by host", "ended"),
            (rooms.Zoom(), "You have been removed", "removed"), (rooms.Zoom(), "Sign in to join this meeting", "sign_in"), (rooms.Zoom(), "This meeting link is invalid (3,001)", "refused"),
            (rooms.Teams(), "Someone will let you in shortly", "waiting"), (rooms.Teams(), "Sorry, but you were denied access to the meeting.", "refused"),
            (rooms.Teams(), "You've been removed from this meeting", "removed"), (rooms.Teams(), "Enter your email to continue", "sign_in"),
            (rooms.Teams(), "Verify you're human", "captcha"), (rooms.Meet(), "I'm not a robot", "captcha"), (rooms.Zoom(), "Weekly plan", ""),
        ):
            self.assertEqual(room.state([{"role": "generic", "children": [{"role": "heading", "name": words}]}]), state, words)
            self.assertEqual(room.state([{"role": "generic", "children": [words]}]), state, words)

    def test_a_waiting_room_with_a_leave_button_is_not_the_meeting(self):
        page = [{"role": "main", "children": ["Someone will let you in shortly", button("Leave")]}]
        self.assertEqual(rooms.Teams().state(page), "waiting")

    def test_nobody_types_his_way_to_an_end_of_the_meeting(self):
        said = {"role": "list", "name": "Chat messages", "children": [{"role": "listitem", "children": ["Robin Example", "You've been removed from the meeting"]}]}
        for page in ([said], [said, button("Leave call")]):
            self.assertIn(rooms.Meet().state(page, True), ("", "in"))
        self.assertEqual(rooms.Meet().state([button("Leave call"), {"role": "status", "text": "Robin: The meeting has ended"}], True), "in")

    def test_people_the_speaker_and_the_chat(self):
        room = rooms.Meet()
        page = [{"role": "list", "name": "Participants", "children": [{"role": "listitem", "name": "Diablo (You)"}, {"role": "listitem", "children": ["Robin Example", button("More")]}]},
                {"role": "listitem", "name": "Robin Example is speaking"},
                {"role": "log", "name": "Chat messages", "children": [{"role": "listitem", "children": [{"role": "strong", "text": "Robin Example"}, {"role": "time", "text": "10:24"}, {"role": "paragraph", "text": "Hello there"}]}]}]
        self.assertEqual((room.people(page), room.speaker(page), room.chat(page)), (["Diablo (You)", "Robin Example"], "Robin Example", [("Robin Example", "Hello there")]))
        self.assertEqual((room.people([]), room.speaker([]), room.chat([])), (None, "", None))

    def test_only_what_is_new_in_the_chat_is_told(self):
        a, b, c = ("Robin", "one"), ("Kim", "two"), ("Robin", "three")
        edited, d = ("Robin", "three, no, four"), ("Kim", "five")
        for before, now, new in (([], [a], [a]), ([a], [a], []), ([a, b], [a, b, c], [c]), ([a, b], [b, c], [c]), ([a], [a, a], [a]), ([a, b, c], [a, c], []), ([a, b, c], [a, c, d], [d]),
                                 ([a, b, c], [a, b, edited], [edited]), ([a, b, c], [d, b, c], []), ([a, b, a], [a, b], []), ([c], [a, b, c], []), ([a, b], [b, a], [a]), ([a, b], [], [])):
            self.assertEqual(rooms.fresh(before, now), new)


@unittest.skipUnless(service, "needs playwright, starlette and websockets")
class WhatTheSeatRemembers(unittest.TestCase):
    def seat(self):
        self.now, self.heard = 0.0, []
        found = seat.Seat(None, "", "Diablo", "I take notes.", None, clock=lambda: self.now)
        found.tell = self.heard.append
        return found

    def test_a_chat_that_is_still_filling_makes_nothing_new_again(self):
        a, b, c, d = ("Robin", "one"), ("Kim", "two"), ("Robin", "three"), ("Kim", "four")
        for readings, told in ((([a, b, c], [], [a, b, c]), "one two three"), (([b, a, c], [b], [b, a, c]), "two one three"), (([a, b, c], [], [d], [a, b, c, d]), "one two three four")):
            found = self.seat()
            for each in readings:
                found.read(each)
            self.assertEqual(" ".join(each["text"] for each in self.heard), told)

    def test_a_notice_nobody_could_hear_of_is_kept_for_the_next_line(self):
        found = self.seat()
        found.tell = None
        found.unwritten()
        self.now = 30.0
        self.assertTrue(found.unwritten())
        found.tell = self.heard.append
        found.unwritten()
        self.assertEqual((self.heard, found.outbox), ([{"kind": "unwritten", "text": "I take notes."}], []))


class WhatIsHeard(unittest.IsolatedAsyncioTestCase):
    def ears(self):
        self.now, self.out = 0.0, []
        return sound.Ears(self.out.append, lambda: self.now)

    def test_time_goes_on_by_the_sound_alone(self):
        ears, piece = self.ears(), b"\x01\x00" * 160
        for _ in range(100):
            self.now += 0.02
            ears.put("page", piece)
            ears.fill()
        self.assertEqual(self.out, [piece] * 100)
        self.now += 2
        ears.fill()
        self.assertEqual((len(self.out), self.out[-1]), (190, sound.SILENCE))
        for _ in range(100):
            ears.put("page", piece)
        self.assertLessEqual(len(self.out), 211)

    def test_two_frames_of_a_page_are_mixed_and_nothing_wraps_around(self):
        self.assertEqual(sound.mixed([struct.pack("<2h", 30000, -5), struct.pack("<2h", 30000, 7)]), struct.pack("<2h", 32767, 2))
        ears = self.ears()
        self.now = 0.1
        ears.put("page", b"\x01\x00" * 160)
        ears.put("frame", b"\x01")
        self.assertEqual(len(self.out), 1)

    async def test_what_he_says_waits_until_the_page_asks_and_can_be_dropped(self):
        mouth = sound.Mouth()
        asked = asyncio.create_task(mouth.more())
        await asyncio.sleep(0)
        mouth.play(bytes(16000 * 5))
        self.assertEqual(mouth.left(), 5000)
        first = await asked
        self.assertEqual((first["hush"], len(first["sound"]) * 3 // 4 // 16000, mouth.left()), (False, 1, 5000))
        mouth.hush()
        self.assertEqual((mouth.left(), await mouth.more()), (0, {"hush": True, "sound": ""}))
        older = asyncio.create_task(mouth.more())
        await asyncio.sleep(0)
        newer = asyncio.create_task(mouth.more())
        self.assertIsNone(await older)
        mouth.play(bytes(320))
        self.assertTrue((await newer)["sound"])


class HowItIsInstalled(unittest.TestCase):
    def test_everything_it_imports_is_sent_along(self):
        sent = {each.name for each in parcel.files()}
        self.assertLessEqual({"service.py", "seat.py", "rooms.py", "reach.py", "sound.py", "sound.js", "parcel.py", "outside.py", "inside.py", "outfit.sh", "install.sh", "requirements.txt", "diablo-meeting.socket", "diablo-meeting.service"}, sent)
        with tempfile.TemporaryDirectory() as folder:
            there = Path(folder) / "meeting"
            there.mkdir()
            for each in parcel.files():
                shutil.copy(each, there / each.name)
            code = "import sys; sys.path.insert(0, sys.argv[1]); from meeting import parcel; print(parcel.version()); " + ("import meeting.service" if service else "")
            said = subprocess.run([sys.executable, "-c", code, folder], capture_output=True, text=True, cwd=folder)
            self.assertEqual((said.stdout.strip(), said.stderr), (parcel.version(), ""))

    def test_the_unit_has_a_limit_and_no_swap(self):
        unit = (parcel.HERE / "diablo-meeting.service").read_text()
        for line in ("MemorySwapMax=0", "OOMPolicy=continue", "CPUQuota=200%"):
            self.assertIn(line, unit)
        self.assertRegex(unit, r"MemoryMax=\d+[MG]\n")
        self.assertIn("8764", (parcel.HERE / "install.sh").read_text())
        subprocess.run(["sh", "-n", str(parcel.HERE / "install.sh")], check=True)


class Hub:
    """The hub's end of a line: what came over it, and what goes out."""

    def __init__(self, line):
        self.line, self.said, self.heard, self.came, self.closed = line, [], bytearray(), [], None
        self.work = asyncio.create_task(self.listen())

    async def listen(self):
        try:
            async for got in self.line:
                if isinstance(got, bytes):
                    self.came.append((time.time(), len(self.heard)))
                    self.heard += got
                else:
                    self.said.append(json.loads(got))
        except ConnectionClosed:
            pass
        self.closed = self.line.close_code

    def last(self, kind):
        return next((each for each in reversed(self.said) if each["kind"] == kind), None)

    def states(self):
        return [each["state"] for each in self.said if each["kind"] == "state"]

    async def until(self, ready, seconds=15):
        """Waits for something, and says what there was when it does not come."""
        end = time.monotonic() + seconds
        while not (found := ready()):
            if time.monotonic() > end:
                raise AssertionError(f"it did not come: {self.said[-12:]}")
            await asyncio.sleep(0.02)
        return found

    async def tell(self, **what):
        await self.line.send(json.dumps(what))


class Served(unittest.IsolatedAsyncioTestCase):
    """The service as the hub finds it, on a port of its own."""

    chrome = None

    async def serve(self):
        asyncio.get_running_loop().set_debug(False)
        self.enterContext(mock.patch.object(logging.getLogger("asyncio"), "disabled", True))
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="dme-")))
        self.enterContext(mock.patch.dict(os.environ, {rooms.EXAMPLE: "1"}))
        self.desk = service.Desk(KEY, self.home, self.chrome)
        listening = socket.create_server(("127.0.0.1", 0))
        self.port = listening.getsockname()[1]
        self.serving = asyncio.create_task(service.run(self.desk, listening))
        self.addAsyncCleanup(self.end)
        self.client = await self.enterAsyncContext(httpx.AsyncClient(base_url=f"http://127.0.0.1:{self.port}", headers={service.KEY: KEY}, trust_env=False, timeout=30))

    async def end(self):
        await self.desk.stop()
        self.serving.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self.serving

    async def join(self, kind, say=""):
        got = await self.client.post("/join", json={"link": f"https://meet.example.com/room/{kind}", "name": "Diablo, an assistant", "say": say})
        self.assertEqual((got.status_code, got.json().get("room")), (200, "example"), got.text)
        return await self.line(got.json()["seat"])

    async def line(self, name, key=KEY):
        held = await self.enterAsyncContext(connect(f"ws://127.0.0.1:{self.port}/line?seat={name}", additional_headers={service.KEY: key}, proxy=None))
        return Hub(held)


class NoChrome:
    """A browser that never gets anywhere, for what the service does without one."""

    def __init__(self, home):
        self.home = home

    async def start(self, service=""):
        await asyncio.sleep(60)

    async def end(self):
        pass


@unittest.skipUnless(service, "needs playwright, starlette and websockets")
class WhatTheHubIsTold(Served):
    chrome = NoChrome

    async def asyncSetUp(self):
        await self.serve()

    async def test_only_the_hub_with_its_key_is_answered(self):
        self.assertEqual((await self.client.get("/health", headers={service.KEY: "wrong"})).status_code, 403)
        self.assertEqual((await self.client.get("/health")).json(), {"version": parcel.version(), "program": bool(seat.program()), "seat": "", "state": ""})
        for link, name, problem in (("https://example.com/", "Diablo", "link"), ("https://meet.example.com/room/open", " ", "name")):
            got = await self.client.post("/join", json={"link": link, "name": name})
            self.assertEqual((got.status_code, got.json()), (409, {"problem": problem}))
        with self.assertRaises(InvalidStatus):
            await self.line("nothing")

    async def test_one_meeting_at_a_time_and_a_newer_line_takes_the_place_of_the_older(self):
        first = await self.join("open")
        self.assertEqual((await self.client.post("/join", json={"link": "https://meet.example.com/room/open", "name": "Diablo"})).json(), {"problem": "busy"})
        self.assertEqual((await self.client.get("/health")).json()["state"], "opening")
        with self.assertRaises(InvalidStatus):
            await self.line(self.desk.seat.id, "wrong")
        second = await self.line(self.desk.seat.id)
        await first.until(lambda: first.closed == service.REPLACED)
        await second.until(lambda: second.states() == ["opening"])
        self.assertIsNotNone(self.desk.seat.tell)
        self.assertFalse(self.desk.idle())

    async def test_it_ends_when_no_meeting_is_on(self):
        self.desk.clock = lambda: self.desk.used + service.IDLE_S + 1
        self.assertTrue(self.desk.idle())
        self.desk.seat = mock.Mock(over=False, leave=mock.AsyncMock())
        self.assertFalse(self.desk.idle())


@unittest.skipUnless(READY, "needs Chrome, bwrap, openssl and playwright")
class ARealMeeting(Served):
    async def asyncSetUp(self):
        self.meeting = fakemeeting.Meeting()
        await self.meeting.start()
        self.addAsyncCleanup(self.meeting.stop)
        self.chrome = lambda home: seat.Chrome(home, reach.Door(look_up=self.meeting.look_up, connect=self.meeting.connect, own=list), trust_any=True)
        await self.serve()

    async def with_others(self):
        playwright = await self.enterAsyncContext(async_playwright())
        browser = await playwright.chromium.launch(executable_path=seat.program(), args=fakemeeting.others_flags())
        self.addAsyncCleanup(browser.close)
        self.others = fakemeeting.Others(self.meeting, browser)
        await self.others.start()

    def nothing_is_left(self):
        self.assertEqual(list(self.home.glob("guest-*")), [])

    async def test_the_line_of_the_hub_sits_in_it_too(self):
        await self.with_others()
        await self.others.come("Robin Example", 180)
        address = f"http://127.0.0.1:{self.port}"
        for where in (mock.patch.object(seats, "address", lambda: address), mock.patch.object(seats, "key", lambda: KEY)):
            self.enterContext(where)
        line = await seats.join("https://meet.example.com/room/open", "Diablo, an assistant", "I take notes for Alex")
        said, heard = fakemeeting.voice("Diablo, when is Alex back"), bytearray()

        async def listen():
            async for piece in line.heard():
                heard.extend(piece)

        listening = asyncio.create_task(listen())
        while not line.names or self.meeting.wrote != ["I take notes for Alex"]:
            await asyncio.sleep(0.05)
        at, start = len(heard), await self.others.say("Robin Example", said)
        await asyncio.sleep(max(0, start + len(said) / 16000 + 1 - time.time()))
        self.assertEqual(line.speaker(), "Robin Example")
        self.assertGreater(fakemeeting.alike(said, bytes(heard[at:]))[0], 0.9)
        at = len(self.meeting.pcm)
        line.play(said)
        await asyncio.sleep(line.left() + 0.6)
        self.assertGreater(fakemeeting.alike(said, bytes(self.meeting.pcm[at:]))[0], 0.9)
        await line.write("I am leaving now")
        await line.hang_up("limit")
        await listening
        self.assertEqual((line.ended, self.meeting.wrote[-1], self.meeting.left), ("limit", "I am leaving now", True))
        self.nothing_is_left()

    async def test_he_sits_in_a_meeting_hears_and_is_heard(self):
        await self.with_others()
        await self.others.come("Robin Example", 180)
        await self.others.come("Kim Example")
        hub = await self.join("open", say="I take notes for Alex")
        await hub.until(lambda: hub.last("people"))
        self.assertEqual((self.meeting.name, self.meeting.devices, hub.last("people")["names"]), ("Diablo, an assistant", [["audioinput", "Microphone"]], ["Robin Example", "Kim Example"]))
        await hub.until(lambda: self.meeting.wrote == ["I take notes for Alex"])
        await self.they_are_heard(hub)
        await self.he_is_heard(hub)
        await self.he_stops_when_told(hub)
        await self.the_chat_goes_both_ways(hub)
        await self.people_come_and_go(hub)
        await self.meeting.over("The meeting has ended")
        await hub.until(lambda: hub.closed)
        self.assertEqual((hub.states(), hub.closed), (["opening", "in", "alone", "in", "ended"], 1000))
        self.assertEqual(self.meeting.asked, ["open"])
        self.nothing_is_left()

    async def they_are_heard(self, hub):
        said = fakemeeting.voice("Good morning everybody, shall we begin with the numbers")
        start, at = await self.others.say("Robin Example", said), len(hub.heard)
        await hub.until(lambda: hub.last("speaker") and hub.last("speaker")["who"] == "Robin Example")
        await asyncio.sleep(max(0, start + len(said) / 16000 + 0.8 - time.time()))
        like, after = fakemeeting.alike(said, bytes(hub.heard[at:]))
        self.assertGreater(like, 0.9)
        self.late("they are heard after", hub.came, at + int(after * 16000), start)
        self.assertAlmostEqual(len(hub.heard[at:]) / 16000, time.time() - start, delta=0.5)

    async def he_is_heard(self, hub):
        said, at, here = fakemeeting.voice("The meeting on Thursday moves to ten"), len(self.meeting.pcm), len(hub.heard)
        start = time.time()
        for each in range(0, len(said), 320):
            await hub.line.send(said[each:each + 320])
        await hub.until(lambda: hub.last("left") and hub.last("left")["ms"] > 1000)
        await hub.until(lambda: hub.last("left")["ms"] == 0)
        self.assertAlmostEqual(time.time() - start, len(said) / 16000, delta=0.4)
        await asyncio.sleep(0.6)
        like, after = fakemeeting.alike(said, bytes(self.meeting.pcm[at:]))
        self.assertGreater(like, 0.9)
        self.late("he is heard after", self.meeting.pieces, at + int(after * 16000), start)
        self.assertLess(max(fakemeeting.shape(bytes(hub.heard[here:]))), 100, "his own voice came back")

    def late(self, what, came, at, start):
        late = next(when for when, size in came if size >= at) - start
        print(f"{what} {late * 1000:.0f} ms")
        self.assertLess(late, 1.0)

    async def he_stops_when_told(self, hub):
        at = len(self.meeting.pcm)
        await hub.line.send(fakemeeting.tone(440, 5))
        await asyncio.sleep(1.2)
        await hub.tell(kind="hush")
        await hub.until(lambda: hub.last("left")["ms"] == 0, 1)
        await hub.line.send(fakemeeting.tone(700, 0.5))
        await asyncio.sleep(1.5)
        heard = bytes(self.meeting.pcm[at:])
        loud = [each > 500 for each in fakemeeting.shape(heard)]
        self.assertAlmostEqual(sum(loud) / 100, 1.7, delta=0.5)
        first = fakemeeting.begins(heard) * 2
        self.assertGreater(fakemeeting.power(heard[first + 1600:first + 9600], 440), 0.9)
        end = len(loud) - 1 - loud[::-1].index(True)
        self.assertGreater(fakemeeting.power(heard[(end - 35) * 160:(end - 5) * 160], 700), 0.9)

    async def the_chat_goes_both_ways(self, hub):
        await hub.tell(kind="chat", text="The notes are in the folder")
        await hub.until(lambda: self.meeting.wrote[-1] == "The notes are in the folder")
        await self.meeting.tell("chat", who="Kim Example", text="Thank you. The meeting has ended")
        await hub.until(lambda: hub.last("chat"))
        self.assertEqual([each for each in hub.said if each["kind"] == "chat"], [{"kind": "chat", "n": 1, "who": "Kim Example", "text": "Thank you. The meeting has ended"}])

    async def people_come_and_go(self, hub):
        with mock.patch.object(seat, "PEOPLE_S", 0.5):
            for name in ("Robin Example", "Kim Example"):
                await self.others.go(name)
            await hub.until(lambda: hub.states()[-1:] == ["alone"])
            await self.others.come("Sam Example")
            await hub.until(lambda: hub.last("people")["names"] == ["Sam Example"])
        at, said = len(hub.heard), fakemeeting.tone(520, 1)
        start = await self.others.say("Sam Example", said)
        await asyncio.sleep(max(0, start - time.time()) + 1.8)
        heard = bytes(hub.heard[at:])
        first = fakemeeting.begins(heard) * 2
        self.assertGreater(fakemeeting.power(heard[first + 1600:first + 11200], 520), 0.9)

    async def test_he_waits_until_he_is_let_in_and_goes_when_he_is_removed(self):
        hub = await self.join("waiting")
        await hub.until(lambda: hub.states() == ["opening", "waiting"])
        await asyncio.sleep(1)
        self.assertEqual((hub.states(), bytes(hub.heard)), (["opening", "waiting"], b""))
        await self.meeting.let_in()
        await hub.until(lambda: hub.states()[-1:] == ["alone"])
        await self.meeting.over("You've been removed from the meeting")
        await hub.until(lambda: hub.closed)
        self.assertEqual(hub.states(), ["opening", "waiting", "in", "alone", "removed"])
        self.nothing_is_left()

    async def test_what_takes_a_person_or_an_account_is_said_and_left(self):
        async def tried(kind):
            held, states = seat.Seat(*rooms.room_for(f"https://meet.example.com/room/{kind}"), "Diablo", "", self.chrome(self.home / kind)), []
            held.attach(lambda what: states.append((what["state"], what["why"])))
            held.begin()
            await held.work
            self.assertEqual(list((self.home / kind).iterdir()), [])
            return states[1:]

        self.assertEqual(await asyncio.gather(*(tried(kind) for kind in ("puzzle", "member", "away"))), [[("captcha", "")], [("sign_in", "")], [("refused", "elsewhere")]])

    async def test_nothing_on_the_page_reaches_another_host(self):
        hub = await self.join("leaks")
        await hub.until(lambda: hub.states()[-1:] == ["alone"])
        refused = self.desk.seat.chrome.way_out.refused
        await hub.until(lambda: {"garden.example.org", "tracker.example.org", "collector.example.org", "socket.example.org"} <= refused)
        self.assertLessEqual(self.meeting.looked, {"meet.example.com", "turn.example.com"})

    async def test_without_a_chat_the_notice_goes_back_and_he_still_sees_who_is_there(self):
        await self.with_others()
        await self.others.come("Robin Example")
        self.enterContext(mock.patch.object(seat, "UNWRITTEN_S", 1))
        self.enterContext(mock.patch.object(seat, "PEOPLE_S", 0.5))
        hub = await self.join("chatless", say="I take notes for Alex")
        await hub.until(lambda: hub.last("unwritten") == {"kind": "unwritten", "text": "I take notes for Alex"})
        await hub.until(lambda: hub.last("people") and hub.last("people")["names"] == ["Robin Example"])
        await self.others.go("Robin Example")
        await hub.until(lambda: hub.states()[-1:] == ["alone"])
        self.assertEqual(self.meeting.wrote, [])

    async def test_a_page_he_does_not_know_ends_it_and_a_newer_line_hears_what_it_missed(self):
        await self.with_others()
        await self.others.come("Robin Example", 180)
        hub = await self.join("open", say="I take notes for Alex")
        await hub.until(lambda: hub.last("people") and self.meeting.wrote)
        await self.meeting.tell("speaking", who="Robin Example")
        await self.meeting.tell("chat", who="Robin Example", text="Diablo, when is Alex back?")
        await hub.until(lambda: hub.last("chat") and hub.last("speaker") and hub.last("speaker")["who"])
        again = await self.line(self.desk.seat.id)
        await again.until(lambda: again.last("chat"))
        self.assertEqual((again.last("chat"), again.last("speaker")["who"]), ({"kind": "chat", "n": 1, "who": "Robin Example", "text": "Diablo, when is Alex back?"}, "Robin Example"))
        with mock.patch.object(seat, "GONE_S", 1):
            await self.meeting.over("You lost your connection. Rejoin")
            await again.until(lambda: again.closed)
        self.assertEqual(again.last("state"), {"kind": "state", "state": "crashed", "why": "astray"})
        self.nothing_is_left()

    async def a_page_that_plays_by_itself_is_heard(self, hub):
        """Without a track of anybody, what the page plays counts. His own voice is on that page in three ways and still not heard."""
        await hub.until(lambda: fakemeeting.begins(bytes(hub.heard)) is not None)
        await hub.line.send(fakemeeting.tone(440, 1.5))
        at = len(hub.heard)
        await asyncio.sleep(1.2)
        self.assertGreater(fakemeeting.power(bytes(hub.heard[at + 3200:]), 600), 0.95)
        await self.meeting.tell("element")
        await asyncio.sleep(0.6)
        at = len(hub.heard)
        await asyncio.sleep(0.6)
        self.assertGreater(fakemeeting.power(bytes(hub.heard[at:]), 800), 0.95)

    async def test_he_leaves_by_the_door_when_asked_and_when_the_hub_is_gone(self):
        hub = await self.join("itself")
        await self.a_page_that_plays_by_itself_is_heard(hub)
        await hub.tell(kind="leave")
        await hub.until(lambda: hub.closed)
        self.assertEqual((hub.last("state"), self.meeting.left), ({"kind": "state", "state": "ended", "why": "he"}, True))
        self.meeting.left = False
        hub = await self.join("open")
        await hub.until(lambda: hub.states()[-1:] == ["alone"])
        with mock.patch.object(seat, "LINE_S", 1):
            await hub.line.close()
            await hub.until(lambda: self.desk.seat.over)
        again = await self.line(self.desk.seat.id)
        await again.until(lambda: again.closed)
        self.assertEqual((again.last("state")["why"], self.meeting.left), ("line", True))
        self.nothing_is_left()
