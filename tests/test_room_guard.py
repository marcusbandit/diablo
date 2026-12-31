import io
import json
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from guard import __main__ as command
from guard import screen, service, watch
from hub import athome, parts
from hub.parts.camera import guard as tool

WINDOW = "window=0.3,0,0.5,0.4;screens=0.05,0.3,0.15,0.6"
IN_ROOM = {"id": 1, "box": [0.4, 0.2, 0.6, 0.9], "score": 0.9}
AT_WINDOW = {"id": 2, "box": [0.32, 0.05, 0.48, 0.45], "score": 0.9}
OUTSIDE = {"id": 3, "box": [0.35, 0.1, 0.42, 0.38], "score": 0.9}
ON_SCREEN = {"id": 4, "box": [0.06, 0.35, 0.14, 0.55], "score": 0.9}


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class TestZones(unittest.TestCase):
    def setUp(self):
        self.ignored = watch.zones(WINDOW).values()

    def test_only_people_in_the_room_count(self):
        people = [IN_ROOM, OUTSIDE, ON_SCREEN]
        self.assertEqual(watch.inside(people, self.ignored), [IN_ROOM])

    def test_someone_in_front_of_the_window_is_in_the_room(self):
        tall = {"box": [0.32, 0.05, 0.48, 0.85]}
        self.assertEqual(watch.inside([tall], self.ignored), [tall])
        self.assertEqual(watch.inside([AT_WINDOW], self.ignored), [])

    def test_overlapping_zones_count_once(self):
        self.assertAlmostEqual(watch.covered([0, 0, 1, 1], [(0, 0, 0.5, 1), (0, 0, 0.5, 1)]), 0.5)

    def test_a_zone_that_makes_no_sense_is_refused(self):
        for odd in ("window", "window=1,2", "window=0.5,0,0.3,1", "window=0,0,2,1", "window=a,b,c,d"):
            with self.subTest(odd=odd), self.assertRaises(ValueError):
                watch.zones(odd)
        self.assertEqual(watch.zones(""), {})


class TestWatch(unittest.TestCase):
    def setUp(self):
        self.w = watch.Watch(empty_s=600, gone_s=60)
        self.now = 0.0

    def see(self, count, seconds=1):
        came = 0
        for _ in range(int(seconds)):
            self.now += 1
            came += self.w.saw(count, self.now)
        return came

    def test_away_arms_and_home_disarms(self):
        self.assertEqual(self.see(1, 5), 0)
        self.w.told("away")
        self.assertEqual(self.see(1, 30), 1)
        self.w.told("home")
        self.assertFalse(self.w.armed)
        self.assertEqual(self.see(1, 30), 0)

    def test_an_unknown_place_never_disarms(self):
        self.w.told("away")
        self.assertFalse(self.w.told("unknown"))
        self.assertTrue(self.w.armed)
        self.assertEqual(self.see(1), 1)

    def test_an_empty_room_arms_unless_the_phone_is_home(self):
        self.see(0, 590)
        self.assertFalse(self.w.armed)
        self.see(0, 20)
        self.assertTrue(self.w.armed)
        self.w.told("home")
        self.see(0, 1200)
        self.assertFalse(self.w.armed)

    def test_blind_time_is_not_an_empty_room(self):
        self.see(0, 500)
        self.now += 300
        self.see(0, 200)
        self.assertFalse(self.w.armed)

    def test_one_entry_until_the_room_was_empty(self):
        self.w.told("away")
        self.assertEqual(self.see(1, 100) + self.see(0, 50) + self.see(1, 10), 1)
        self.see(0, 65)
        self.assertEqual(self.see(1, 10), 1)

    def test_an_unlock_stands_it_down_unless_the_phone_is_away(self):
        self.w.told("away")
        self.see(1)
        self.assertFalse(self.w.unlocked())
        self.assertTrue(self.w.armed)
        self.w.told("unknown")
        self.assertTrue(self.w.unlocked())
        self.assertFalse(self.w.armed)
        self.assertEqual(self.see(0, 100) + self.see(1, 10), 0)
        self.see(0, 610)
        self.assertTrue(self.w.armed)


class FakeDesk:
    def __init__(self, *answers, looks=()):
        self.answers, self.looks, self.calls = list(answers), list(looks), []

    def lock(self):
        self.calls.append("lock")
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]

    def look(self):
        self.calls.append("look")
        return self.looks.pop(0) if self.looks else screen.LOCKED


class FakeHub:
    def __init__(self, box, fails=0):
        self.box, self.fails, self.said, self.seen = box, fails, [], []

    def tell(self, text, key):
        self.seen.append(list(self.box.calls))
        if self.fails:
            self.fails -= 1
            return False
        self.said.append((text, key))
        return True


class TestGuard(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "guard.json"
        self.clock = Clock()

    def guard(self, *answers, where="away", fails=0, looks=()):
        box = FakeDesk(*(answers or [(screen.LOCKED, False)]), looks=looks)
        settings = service.Settings({"HOME": str(self.path.parent), "DIABLO_GUARD_STATE": str(self.path),
                                     "DIABLO_GUARD_DESK": "deskbox", "DIABLO_GUARD_TOKEN": "invented", "DIABLO_GUARD_IGNORE": WINDOW})
        guard = service.Guard(settings, FakeHub(box, fails), box, clock=self.clock, sleep=lambda s: time.sleep(0.001))
        self.addCleanup(guard.power, False)
        if where:
            guard.watch.told(where)
        return guard

    def see(self, guard, *people, light=60.0, seconds=1):
        for _ in range(seconds):
            self.clock.now += 1
            guard.saw({"people": list(people), "light": light})
            guard.unseen()

    def until(self, check):
        end = time.time() + 5
        while time.time() < end:
            if check():
                return
            time.sleep(0.005)
        self.fail("it never happened")

    def test_locks_first_then_tells_once(self):
        guard = self.guard()
        self.see(guard, IN_ROOM, seconds=20)
        self.until(lambda: guard.last and guard.last["told"])
        self.assertEqual(guard.hub.said[0][0], service.SAYS["locked"])
        self.assertEqual(guard.hub.seen[0][:1], ["lock"])
        self.assertEqual((len(guard.hub.said), guard.desk.calls.count("lock")), (1, 1))

    def test_people_outside_lock_nothing(self):
        guard = self.guard()
        self.see(guard, OUTSIDE, ON_SCREEN, seconds=30)
        self.assertEqual(guard.desk.calls, [])

    def test_a_screen_that_will_not_lock_is_tried_again_and_told(self):
        guard = self.guard((screen.OPEN, False), (screen.OPEN, False), (screen.OPEN, False), (screen.OPEN, False), (screen.LOCKED, False))
        self.see(guard, IN_ROOM)
        self.until(lambda: guard.last and guard.last["lock"] == screen.LOCKED and guard.last["told"])
        self.assertEqual([text for text, _ in guard.hub.said], [service.SAYS["open"]])
        self.assertEqual(guard.desk.calls.count("lock"), 5)

    def test_a_silent_desktop_and_one_locked_already_are_said_so(self):
        for answer, key in (((screen.SILENT, False), "silent"), ((screen.LOCKED, True), "was"), ((screen.NOBODY, False), "nobody")):
            with self.subTest(key=key):
                guard = self.guard(answer)
                self.see(guard, IN_ROOM)
                self.until(lambda: guard.hub.said)
                self.assertEqual(guard.hub.said[0][0], service.SAYS[key])
                guard.power(False)
                self.path.unlink()

    def test_a_message_no_hub_took_is_sent_again_with_the_same_key(self):
        guard = self.guard(fails=3)
        self.see(guard, IN_ROOM)
        self.until(lambda: guard.hub.said)
        self.assertEqual((len(guard.hub.seen), len(guard.hub.said)), (4, 1))

    def test_off_locks_nothing_and_lasts_through_a_restart(self):
        guard = self.guard()
        guard.power(False)
        self.see(guard, IN_ROOM, seconds=5)
        self.assertEqual(guard.desk.calls, [])
        again = self.guard(where=None)
        self.assertFalse(again.on)
        self.assertTrue(again.watch.armed)
        self.assertTrue(again.power(True)["armed"])

    def test_a_restart_keeps_the_entry_so_it_is_not_told_twice(self):
        guard = self.guard()
        self.see(guard, IN_ROOM)
        self.until(lambda: guard.last and guard.last["told"])
        guard.keep()
        again = self.guard(where=None)
        self.see(again, IN_ROOM, seconds=5)
        self.assertEqual(again.desk.calls, [])

    def test_turned_on_with_somebody_in_the_room_locks(self):
        guard = self.guard()
        guard.power(False)
        self.see(guard, IN_ROOM)
        guard.power(True)
        self.see(guard, IN_ROOM)
        self.until(lambda: guard.hub.said)

    def test_blind_is_told_once_while_armed(self):
        guard = self.guard()
        self.see(guard, seconds=5)
        for _ in range(200):
            self.clock.now += 1
            guard.lost()
            guard.unseen()
        self.until(lambda: guard.hub.said)
        self.assertFalse(guard.status()["sees"])
        self.see(guard, seconds=5)
        self.clock.now += 100
        guard.unseen()
        self.see(guard, seconds=70)
        self.assertEqual([text for text, _ in guard.hub.said], [service.SAYS["blind"]])
        self.clock.now += 100
        guard.unseen()
        self.until(lambda: len(guard.hub.said) == 2)

    def test_blind_and_not_armed_says_nothing(self):
        guard = self.guard(where="home")
        self.clock.now += 500
        self.assertFalse(guard.unseen())

    def test_a_dark_room_is_not_an_empty_one(self):
        guard = self.guard()
        self.see(guard, light=3.0, seconds=100)
        self.until(lambda: guard.hub.said)
        self.assertEqual([text for text, _ in guard.hub.said], [service.SAYS["dark"]])
        self.see(guard, IN_ROOM, light=3.0)
        self.until(lambda: "lock" in guard.desk.calls)
        guard = self.guard(where="unknown")
        guard.watch.armed = False
        self.see(guard, light=3.0, seconds=700)
        self.assertFalse(guard.watch.armed)

    def test_an_unlock_during_the_entry_stands_it_down(self):
        guard = self.guard(where="unknown", looks=[screen.LOCKED, screen.SILENT, screen.OPEN])
        guard.watch.armed = True
        self.see(guard, IN_ROOM)
        self.until(lambda: not guard.watch.armed)
        self.assertEqual(guard.desk.calls.count("lock"), 1)

    def test_the_command_says_how_it_stands(self):
        guard = self.guard()
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), service.handler_for(guard))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        port = str(httpd.server_address[1])
        with mock.patch.dict("os.environ", {"DIABLO_CAMERA_BIND": "127.0.0.1", "DIABLO_GUARD_PORT": port, "DIABLO_GUARD_TOKEN": "invented"}):
            said = {}
            for action in ("off", "status", "on"):
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(command.main([action]), 0)
                said[action] = out.getvalue()
        self.assertEqual((said["off"], said["status"]), ("off\n", "off\n"))
        self.assertIn("on, armed: his phone is away", said["on"])
        for body, token, code in (({"on": "yes"}, "invented", 400), ({"on": False}, "", 403), ({"on": False}, "wrong", 403)):
            with self.subTest(code=code, token=token), self.assertRaises(urllib.error.HTTPError) as refused:
                service.ask(f"http://127.0.0.1:{port}/power", body, token)
            self.assertEqual(refused.exception.code, code)
        self.assertTrue(guard.on)

    def test_a_restart_goes_on_with_the_lock_and_the_message(self):
        guard = self.guard()
        with mock.patch.object(service.threading, "Thread"):
            self.see(guard, IN_ROOM)
        self.assertEqual(guard.desk.calls, [])
        again = self.guard(where=None)
        again.resume()
        self.until(lambda: again.last["told"])
        self.until(lambda: (again._read().get("last") or {}).get("told"))
        self.assertEqual((again.desk.calls[0], again.hub.said[0][0]), ("lock", service.SAYS["locked"]))
        once_more = self.guard(where=None)
        once_more.resume()
        self.assertEqual((once_more.desk.calls, once_more.hub.said), ([], []))

    def test_an_older_message_never_marks_a_newer_entry(self):
        guard = self.guard(fails=10 ** 6)
        self.see(guard, IN_ROOM)
        self.until(lambda: guard.hub.seen)
        first = guard.last
        self.see(guard, seconds=70)
        self.see(guard, IN_ROOM)
        guard.note(first, told=True)
        self.assertFalse(guard.last["told"])
        guard.hub.fails = 0
        self.until(lambda: guard.last["told"])


class TestDesk(unittest.TestCase):
    def ask(self, method, out="", code=0, error=None):
        seen = []

        def run(args, **given):
            seen.append((args, given["input"]))
            if error:
                raise error
            return subprocess.CompletedProcess(args, code, stdout=out, stderr="")

        return getattr(screen.Desk("deskbox", run), method)(), seen

    def test_what_the_desktop_answers(self):
        self.assertEqual(self.ask("lock", "locked\n")[0], (screen.LOCKED, False))
        self.assertEqual(self.ask("lock", "was\nlocked\n")[0], (screen.LOCKED, True))
        self.assertEqual(self.ask("lock", "open\n")[0], (screen.OPEN, False))
        self.assertEqual(self.ask("lock", "", 255)[0], (screen.SILENT, False))
        self.assertEqual(self.ask("lock", error=subprocess.TimeoutExpired("ssh", 10))[0], (screen.SILENT, False))
        self.assertEqual(self.ask("look", "open\n")[0], screen.OPEN)
        self.assertEqual(self.ask("lock", "nobody\n")[0], (screen.NOBODY, False))

    def box(self, script, hint_after_lock, active="yes", seat="seat0"):
        """Runs a script for real against a loginctl and a hyprctl of its own."""
        with tempfile.TemporaryDirectory() as folder:
            room = Path(folder)
            (room / "loginctl").write_text(f"""#!/bin/sh
case "$1" in
  list-sessions) echo "1 1000 $(id -un) - 1 manager"; echo "2 1000 $(id -un) {seat} 9 user"; echo "7 1000 $(id -un) - 8 user"; echo "4 0 other seat0 9 user" ;;
  lock-session) echo "$2" >> {room}/locked ;;
  show-session) [ "$4" = Active ] && echo {active} && exit; [ -e {room}/locked ] && echo {hint_after_lock} || echo no ;;
esac
""")
            (room / "hyprctl").write_text("#!/bin/sh\necho false\n")
            for name in ("loginctl", "hyprctl"):
                (room / name).chmod(0o755)
            done = subprocess.run(["sh", "-s"], input=script, capture_output=True, text=True, timeout=20,
                                  env={"PATH": f"{room}:/usr/bin:/bin"})
            asked = (room / "locked").read_text().split() if (room / "locked").exists() else []
        return done.stdout.split(), asked

    def test_locks_the_session_at_the_seat_and_checks_it(self):
        self.assertEqual(self.box(screen.LOCK, "yes"), (["locked"], ["2"]))
        self.assertEqual(self.box(screen.LOCK, "no"), (["open"], ["2"]))
        self.assertEqual(self.box(screen.LOOK, "yes"), (["open"], []))

    def test_a_session_not_on_show_proves_nothing(self):
        self.assertEqual(self.box(screen.LOCK, "yes", active="no"), (["open"], ["2"]))

    def test_nobody_at_the_seat_is_no_open_screen(self):
        self.assertEqual(self.box(screen.LOCK, "yes", seat="-"), (["nobody"], []))
        self.assertEqual(self.box(screen.LOOK, "yes", seat="-"), (["nobody"], []))

    def test_nothing_in_it_can_unlock(self):
        for path in (ROOT / "guard").glob("*.py"):
            self.assertNotIn("unlock-session", path.read_text())


class TestSettings(unittest.TestCase):
    def test_the_desktop_comes_from_the_fleet(self):
        fleet = "hubbox hub t3; deskbox desktop t3 wake=00:11:22:33:44:55; nasbox"
        self.assertEqual(service.Settings({"HOME": "/nowhere", "DIABLO_FLEET": fleet}).desk, "deskbox")
        self.assertEqual(service.Settings({"HOME": "/nowhere", "DIABLO_FLEET": fleet, "DIABLO_GUARD_DESK": "other"}).desk, "other")
        self.assertEqual(service.Settings({"HOME": "/nowhere"}).desk, "")

    def test_the_token_of_either_config(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            self.assertEqual(service.token(home), "")
            (home / "diablo-hub").mkdir()
            (home / "diablo-hub/config.toml").write_text('hub_token = "invented"\n')
            self.assertEqual(service.token(home), "invented")


class TestHub(unittest.TestCase):
    def serve(self, answers):
        asked = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _any(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                asked.append((self.path, self.headers.get("X-Diablo-Token"), json.loads(body) if body else None))
                code, out = answers(self.path)
                data = json.dumps(out).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = _any

        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return f"http://127.0.0.1:{httpd.server_address[1]}", asked

    def test_where_is_unknown_unless_the_hub_says(self):
        for code, out, expected in ((200, {"state": "home"}, "home"), (200, {"state": "away"}, "away"), (200, {"state": "?"}, "unknown"),
                                    (200, [], "unknown"), (404, {}, "unknown"), (500, {}, "unknown")):
            with self.subTest(code=code, out=out):
                url, asked = self.serve(lambda path: (code, out))
                self.assertEqual(service.Hub([url], "t").where(True), expected)
                self.assertEqual(asked[0][:2], ("/v1/phone/home?fresh=1", "t"))
        self.assertEqual(service.Hub(["http://127.0.0.1:1"], "t").where(False), "unknown")

    def test_an_answer_that_breaks_off_is_only_an_error(self):
        with mock.patch.object(service.urllib.request, "urlopen", side_effect=service.http.client.IncompleteRead(b"")):
            self.assertFalse(service.Hub(["http://hub.example.com"], "t").tell("hello", "key"))
            self.assertEqual(service.Hub(["http://hub.example.com"], "t").where(True), "unknown")

    def test_the_standby_takes_a_message_the_main_hub_does_not(self):
        url, asked = self.serve(lambda path: (200, {"ok": True}))
        self.assertTrue(service.Hub(["http://127.0.0.1:1", url], "t").tell("hello", "key"))
        self.assertEqual(asked, [("/v1/notify", "t", {"text": "hello", "kind": "guard", "client_id": "key"})])
        self.assertFalse(service.Hub(["http://127.0.0.1:1"], "t").tell("hello", "key"))


class TestPhoneSays(unittest.TestCase):
    def test_the_desk_never_speaks_for_him(self):
        now = 1_800_000_000.0
        report = {"location": {"lat": 10.0, "lon": 20.0, "ts": now - 10, "accuracy_m": 10}}
        asked = []

        def ask(name, *given):
            asked.append(name)
            return (report, now) if name == "phone report" else {}

        with mock.patch.dict("os.environ", {athome.KEY: "10.0000,20.0000"}), mock.patch.object(parts, "ask", side_effect=ask), \
                mock.patch.object(parts, "hooks", side_effect=AssertionError("asked the desk")):
            self.assertEqual(athome.phone_says(True, now), {"state": "home", "why": "his phone is at home"})
            self.assertEqual(athome.phone_says(False, now)["state"], "unknown")
        self.assertEqual(asked, ["phone report", "last phone report"])


class TestTool(unittest.TestCase):
    def run_tool(self, action, answer):
        calls = []

        def handler(request):
            calls.append((request.method, str(request.url), request.content, request.headers.get("x-diablo-token")))
            return answer(request)

        real = httpx.Client
        with mock.patch.object(tool, "get_config", return_value={"hub_token": "invented"}), \
                mock.patch.dict("os.environ", {"DIABLO_CAMERA_URL": "http://camerabox.example.com:8759"}), \
                mock.patch.object(tool.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw)):
            return tool.tool({"action": action}), calls

    def test_on_off_and_status(self):
        up = {"on": True, "armed": True, "why": "his phone is away", "sees": True}
        said, calls = self.run_tool("status", lambda r: httpx.Response(200, json=up))
        self.assertEqual(said, "the room guard is on and armed: his phone is away")
        self.assertEqual(calls[0][:2], ("GET", "http://camerabox.example.com:8770/status"))
        said, calls = self.run_tool("off", lambda r: httpx.Response(200, json={"on": False}))
        self.assertEqual((said, *calls[0][2:]), ("the room guard is off", b'{"on":false}', "invented"))
        self.assertIn("too dark", self.run_tool("on", lambda r: httpx.Response(200, json=up | {"sees": False, "dark": True}))[0])

    def test_what_goes_wrong_is_said(self):
        self.assertIn("did not turn off", self.run_tool("off", lambda r: httpx.Response(200, json={"on": True}))[0])
        self.assertIn("did not answer", self.run_tool("status", lambda r: httpx.Response(500))[0])
        self.assertIn("no status", self.run_tool("status", lambda r: httpx.Response(200, json=[]))[0])
        self.assertEqual(self.run_tool("open", None), ("action must be on, off or status", []))


if __name__ == "__main__":
    unittest.main()
