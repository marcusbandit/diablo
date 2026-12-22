"""A set card pauses the game behind it, always lets it go again, and steps aside when asked.

The games here are stand-ins: Python processes started under a script that looks like Steam's
reaper, seen through a /proc that holds only them. Nothing else on the machine is looked at."""
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from test_pushup_rename import PUSHUP, load_pushup

sys.path.insert(0, str(PUSHUP))

import catalog  # noqa: E402
import games  # noqa: E402

PYTHON = os.path.realpath(sys.executable)
SERVER = "import socket, time; s = socket.socket(); s.bind(('127.0.0.1', 0)); s.listen(); print(s.getsockname()[1], flush=True); c = s.accept(); time.sleep(600)"
CLIENT = f"""
import socket, subprocess, sys, time
server = subprocess.Popen([sys.executable, "-c", {SERVER!r}], stdout=subprocess.PIPE, text=True)
link = socket.create_connection(("127.0.0.1", int(server.stdout.readline())))
extra = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
if "online" in sys.argv:
    extra.bind(("0.0.0.0", 0))
print(server.pid, flush=True)
time.sleep(600)
"""
IDLE = "import time; print('up', flush=True); time.sleep(600)"


def state(pid):
    found = games.stat(pid)
    return found[0] if found else "gone"


def until(check, seconds=5):
    ends = time.time() + seconds
    while time.time() < ends:
        if check():
            return True
        time.sleep(0.02)
    return False


class GameCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.proc = self.tmp / "proc"
        self.proc.mkdir()
        self.state = self.tmp / "state"
        self.frozen = self.state / "pushup" / "frozen.json"
        for patch in (mock.patch.object(games, "PROC", self.proc), mock.patch.object(games, "FROZEN", self.frozen),
                      mock.patch.dict(os.environ, {"XDG_STATE_HOME": str(self.state)})):
            patch.start()
            self.addCleanup(patch.stop)

    def show(self, *pids):
        for pid in pids:
            (self.proc / str(pid)).symlink_to(f"/proc/{pid}")

    def start(self, argv, **kw):
        proc = subprocess.Popen(argv, stdout=subprocess.PIPE, text=True, **kw)
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        self.show(proc.pid)
        return proc

    def end(self, pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def under_steam(self, *words, folder=None):
        """A process started the way Steam starts a game: (its first printed line, its pid)."""
        (self.tmp / "SteamLaunch").write_text('shift 2\n"$@" &\necho $!\nwait\n')
        folder = folder or Path(PYTHON).parent
        reaper = self.start(["reaper", "SteamLaunch", "AppId=999", "--", *words], executable="/bin/sh", cwd=self.tmp,
                            env={**os.environ, "STEAM_COMPAT_INSTALL_PATH": str(folder)})
        lines = sorted([reaper.stdout.readline(), reaper.stdout.readline()], key=lambda x: x.strip() == "up")
        return reaper, [x.strip() for x in lines]

    def game(self, *args):
        """The stand-in: a client with a local server. Returns (client pid, server pid)."""
        reaper, (a, b) = self.under_steam(PYTHON, "-c", CLIENT, *args)
        up = {int(a): 0, int(b): 0}
        for pid in up:
            self.addCleanup(self.end, pid)
            self.show(pid)
            up[pid] = games.stat(pid)[1]
        client = next(pid for pid, parent in up.items() if parent == reaper.pid)
        return client, next(pid for pid in up if pid != client)

    def window(self, pid, **more):
        return {"pid": pid, "class": "example", "title": "Example", **more}


class TestFinding(GameCase):
    def test_a_steam_game_is_its_window_and_its_local_server(self):
        client, server = self.game()
        game = games.find(self.window(client))
        self.assertEqual((game.pid, game.pids, game.app), (client, {client, server}, "999"))

    def test_an_ordinary_window_is_not_a_game(self):
        app = self.start([PYTHON, "-c", IDLE])
        app.stdout.readline()
        self.assertIsNone(games.find(self.window(app.pid)))
        # Steam's own small window carries the game's title, and no reaper above it.
        self.assertIsNone(games.find(self.window(app.pid, **{"class": "steam", "title": "FakeGame"})))

    def test_a_wrapper_that_steam_started_is_not_the_game(self):
        _, (pid, _) = self.under_steam(PYTHON, "-c", IDLE, folder=self.tmp / "steamapps/common/FakeGame")
        self.addCleanup(self.end, int(pid))
        self.show(int(pid))
        self.assertIsNone(games.find(self.window(int(pid))))

    def test_a_launcher_mark_alone_is_not_enough(self):
        # A browser opened from Prism inherits its mark: only the Java process is the game.
        app = self.start([PYTHON, "-c", IDLE], env={**os.environ, "INST_ID": "example"})
        app.stdout.readline()
        self.assertIsNone(games.find(self.window(app.pid)))

    def test_no_window_no_game(self):
        for window in ({}, {"pid": -1}, {"pid": 0}, {"pid": 1}, {"pid": 2 ** 22 + 5}):
            self.assertIsNone(games.find(window))


class TestJudging(GameCase):
    def test_talking_to_its_own_local_server_is_single_player(self):
        client, _ = self.game()
        self.assertEqual(games.judge(games.find(self.window(client))), ("solo", ""))

    def test_a_socket_open_to_other_machines_is_online(self):
        client, _ = self.game("online")
        self.assertEqual(games.judge(games.find(self.window(client)))[0], "online")

    def test_never_pause_games_is_obeyed_by_name_and_by_app(self):
        client, _ = self.game()
        game = games.find(self.window(client))
        self.assertEqual(games.judge(game, [game.name.upper()])[0], "unsure")
        self.assertEqual(games.judge(game, [999])[0], "unsure")

    def test_connections_that_cannot_be_read_are_unsure(self):
        client, _ = self.game()
        game = games.find(self.window(client))
        for part in ("sockets", "net"):
            with self.subTest(part=part), mock.patch.object(games, part, side_effect=PermissionError):
                self.assertEqual(games.judge(game)[0], "unsure")

    def test_a_missing_table_is_only_fine_for_ipv6(self):
        for gone, fine in (("tcp6", True), ("udp6", True), ("tcp", False), ("udp", False)):
            folder = self.proc / "7" / "net"
            folder.mkdir(parents=True, exist_ok=True)
            for table in ("tcp", "tcp6", "udp", "udp6"):
                (folder / table).write_text("header\n")
            (folder / gone).unlink()
            with self.subTest(gone=gone):
                if fine:
                    self.assertEqual(games.net(7), {})
                else:
                    self.assertRaises(OSError, games.net, 7)

    def test_anti_cheat_means_online_wherever_the_game_keeps_it(self):
        client, _ = self.game()
        game = games.find(self.window(client))
        for i, inside in enumerate(("EasyAntiCheat", "Game/BattlEye", "Game/Binaries/Win64/start_protected_game.exe")):
            with self.subTest(inside=inside):
                game.folder = str(self.tmp / f"install{i}")
                Path(game.folder, inside).mkdir(parents=True)
                self.assertEqual(games.judge(game)[0], "online")

    def test_a_folder_that_cannot_be_read_is_unsure(self):
        client, _ = self.game()
        game = games.find(self.window(client))
        game.folder = str(self.tmp / "nowhere")
        self.assertEqual(games.judge(game)[0], "unsure")

    def test_a_zombie_in_the_tree_changes_nothing(self):
        client, _ = self.game()
        game = games.find(self.window(client))
        dead = self.start([PYTHON, "-c", "pass"])
        self.assertTrue(until(lambda: state(dead.pid) == "Z"))
        game.around.add(dead.pid)
        self.assertEqual(games.judge(game), ("solo", ""))

    def test_a_local_peer_outside_the_game_is_unsure(self):
        client, server = self.game()
        game = games.find(self.window(client))
        game.pids = {client}
        self.assertEqual(games.judge(game)[0], "unsure")

    def test_playing_through_steams_own_connection_is_online(self):
        client, _ = self.game()
        game = games.find(self.window(client))
        steam = self.start([PYTHON, "-c", "import socket, time; open('/proc/self/comm', 'w').write('steam'); "
                            "s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(('0.0.0.0', 0)); "
                            "print('up', flush=True); time.sleep(600)"])
        steam.stdout.readline()
        self.assertEqual(games.judge(game)[0], "online")

    def test_one_web_request_that_goes_away_is_still_single_player(self):
        client, server = self.game()
        game = games.find(self.window(client))
        here, there = games.ipaddress.ip_address("198.51.100.7"), games.ipaddress.ip_address("203.0.113.9")
        real = games.net

        def rows(kind, port):
            return lambda pid: {**real(pid), **{i: (kind, (here, 50000), (there, port), games.ESTABLISHED) for i in games.sockets(client)
                                                if real(pid).get(i, ("",))[0] != "tcp"}}

        with mock.patch.object(games, "WEB_WAIT_S", 0.01):
            with mock.patch.object(games, "net", side_effect=[rows("tcp", 443)(client), real(client)]):
                held = games.sockets(client)
                with mock.patch.object(games, "sockets", side_effect=lambda pid: held if pid == client else set()):
                    self.assertNotEqual(games.judge(game)[0], "online")
            for kind, port in (("tcp", 443), ("tcp", 25565), ("udp", 443)):
                with self.subTest(kind=kind, port=port), mock.patch.object(games, "net", side_effect=rows(kind, port)):
                    self.assertEqual(games.judge(game)[0], "online")

    def test_which_sockets_reach_other_machines(self):
        ip = games.ipaddress.ip_address
        home, any_, far = (ip("127.0.0.1"), 5000), (ip("0.0.0.0"), 5000), (ip("198.51.100.7"), 5000)
        none = (ip("0.0.0.0"), 0)
        for row, want in {("tcp", home, home, games.ESTABLISHED): False, ("tcp", any_, far, games.ESTABLISHED): True,
                          ("tcp", home, none, games.LISTEN): False, ("tcp", any_, none, games.LISTEN): True,
                          ("tcp", any_, far, games.CLOSE_WAIT): False, ("udp", home, none, 7): False,
                          ("udp", any_, none, 7): True, ("udp", any_, far, 1): True}.items():
            with self.subTest(row=row):
                self.assertEqual(games.reaches_out(row), want)

    def test_kernel_addresses_read_right(self):
        self.assertEqual(games.address("0100007F:1F90"), (games.ipaddress.ip_address("127.0.0.1"), 8080))
        self.assertEqual(games.address("0000000000000000FFFF00000100007F:0050"), (games.ipaddress.ip_address("127.0.0.1"), 80))
        self.assertTrue(games.address("00000000000000000000000001000000:0050")[0].is_loopback)


class TestAlwaysWakes(GameCase):
    def setUp(self):
        super().setUp()
        self.client, self.server = self.game()
        self.found = games.find(self.window(self.client))

    def frozen_now(self):
        return (state(self.client), state(self.server)) == ("T", "T")

    def runs(self):
        return until(lambda: "T" not in (state(self.client), state(self.server)))

    def test_release_wakes_all_of_it(self):
        hold = games.freeze(self.found)
        self.assertTrue(until(self.frozen_now))
        # The window goes first, both ways, so client and server each find fresh data on waking.
        self.assertEqual([[pid for pid, _ in group] for group in json.loads(self.frozen.read_text())], [[self.client], [self.server]])
        hold.release()
        hold.release()
        self.assertTrue(self.runs())
        self.assertFalse(self.frozen.exists())

    def test_killing_the_daemon_wakes_it(self):
        code = ("import sys, time; sys.path.insert(0, sys.argv[1]); import games; "
                "c, s = int(sys.argv[2]), int(sys.argv[3]); "
                "hold = games.freeze(games.Game('Example', c, {c, s})); print(hold.proc.pid, flush=True); time.sleep(600)")
        daemon = self.start([PYTHON, "-c", code, str(PUSHUP), str(self.client), str(self.server)])
        guard = int(daemon.stdout.readline())
        self.addCleanup(self.end, guard)
        self.assertTrue(until(self.frozen_now))
        daemon.kill()
        self.assertTrue(self.runs())

    def test_stopping_the_guard_wakes_it(self):
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            with self.subTest(sig=sig):
                hold = games.freeze(self.found)
                self.assertTrue(until(self.frozen_now))
                hold.proc.send_signal(sig)
                self.assertTrue(self.runs())
                hold.release()

    def test_a_killed_guard_leaves_enough_to_wake_it(self):
        hold = games.freeze(self.found)
        self.assertTrue(until(self.frozen_now))
        hold.proc.kill()
        hold.proc.wait()
        self.assertTrue(self.frozen_now())
        self.assertTrue(games.thaw())
        self.assertTrue(self.runs())
        self.assertFalse(games.thaw())
        hold.release()

    def test_it_is_called_frozen_once_it_has_stopped_on_a_busy_box_too(self):
        cpu = min(os.sched_getaffinity(0))
        busy = [self.start([PYTHON, "-c", "print(1, flush=True)\nwhile True: pass"]) for _ in range(3)]
        for each in busy:
            each.stdout.readline()
            os.sched_setaffinity(each.pid, {cpu})
        for pid in (self.client, self.server):
            os.sched_setaffinity(pid, {cpu})
            os.setpriority(os.PRIO_PROCESS, pid, 19)
        seen = []
        for _ in range(8):
            hold = games.freeze(self.found)
            seen.append((state(self.client), state(self.server)))
            hold.release()
        self.assertEqual(seen, [("T", "T")] * 8)

    def test_a_recycled_pid_is_left_alone(self):
        os.kill(self.server, signal.SIGSTOP)
        self.assertTrue(until(lambda: state(self.server) == "T"))
        self.frozen.parent.mkdir(parents=True, exist_ok=True)
        self.frozen.write_text(json.dumps([[[self.server, 1]], []]))
        games.thaw()
        time.sleep(0.1)
        self.assertEqual(state(self.server), "T")

    def test_a_game_that_quit_is_not_frozen(self):
        self.end(self.server)
        self.assertTrue(until(lambda: state(self.server) in ("Z", "gone")))
        self.assertIsNone(games.freeze(self.found))
        self.assertTrue(until(lambda: state(self.client) != "T"))


class TestCards(GameCase):
    """The daemon's side: every way a card can end lets the game go."""

    def setUp(self):
        super().setUp()
        self.m = load_pushup(self.tmp / "home")
        self.m.pause_game = self.m.real_pause_game
        self.client, self.server = self.game()
        self.cfg = {**self.m.load_config(), "sound": False, "sets": 1, "earliest": "00:00", "game_pause_seconds": 20, "game_match_minutes": 5}
        for name, value in (("hypr_env", lambda: {}), ("pause_videos", lambda: []), ("session_locked", lambda: False),
                            ("run", lambda cmd, env=None, **kw: json.dumps(self.window(self.client)) if "activewindow" in cmd else "")):
            patch = mock.patch.object(self.m, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.seen, self.calls = [], []

    def frozen_now(self):
        return (state(self.client), state(self.server)) == ("T", "T")

    def remind(self, *replies):
        it = iter(replies)

        def card(args, env=None, stop=None):
            self.calls.append(args)
            self.seen.append(self.frozen_now())
            reply = next(it)
            if isinstance(reply, Exception):
                raise reply
            return reply if isinstance(reply, str) else json.dumps(reply)

        with mock.patch.object(self.m, "overlay", side_effect=card):
            return self.m.remind(self.cfg)

    def told(self, i):
        return json.loads(self.calls[i][self.calls[i].index("--game") + 1])

    def test_every_ending_wakes_it(self):
        for reply in ({"result": "done", "did": 12}, {"result": "skip"}, {"result": "pass"}, "", "stopped"):
            with self.subTest(reply=reply):
                self.seen.clear()
                self.remind(reply)
                self.assertEqual(self.seen, [True])
                self.assertTrue(until(lambda: not self.frozen_now()))

    def test_it_runs_on_through_a_snooze(self):
        self.remind({"result": "snooze", "minutes": 5}, {"result": "rested"}, {"result": "skip"})
        self.assertEqual(self.seen, [True, False, True])
        self.assertFalse(self.frozen_now())

    def test_hold_up_gives_the_game_back_and_the_same_card_returns(self):
        self.remind({"result": "aside", "way": "pause", "at": 2, "value": 17}, {"result": "rested"}, {"result": "skip"})
        self.assertEqual(self.seen, [True, False, True])
        bubble, back = self.calls[1], self.calls[2]
        self.assertEqual(bubble[bubble.index("--rest-for") + 1], "20")
        self.assertIn("--aside", bubble)
        self.assertEqual(back[back.index("--options") + 1], self.calls[0][self.calls[0].index("--options") + 1])
        self.assertEqual((back[back.index("--swap") + 1], back[back.index("--value") + 1]), ("2", "17"))

    def test_hold_up_is_neither_logged_nor_a_skip(self):
        logged = []

        def peek(args, env=None, stop=None):
            logged.append(self.m.read_log())
            return json.dumps([{"result": "aside", "way": "match"}, {"result": "rested"}, {"result": "pass"}][len(logged) - 1])

        with mock.patch.object(self.m, "overlay", side_effect=peek):
            self.m.remind(self.cfg)
        self.assertEqual(logged, [[], [], []])

    def test_the_set_is_still_owed_if_the_daemon_restarts_meanwhile(self):
        due = []

        def peek(args, env=None, stop=None):
            due.append(self.m.read_float(self.m.NEXT_DUE) - time.time())
            return json.dumps([{"result": "aside", "way": "match"}, {"result": "rested"}, {"result": "pass"}][len(due) - 1])

        with mock.patch.object(self.m, "overlay", side_effect=peek):
            self.m.remind(self.cfg)
        # Later than the wait itself: a daemon that is down as it ends must not find the set already past.
        self.assertTrue(310 < due[1] < 340, due[1])

    def test_a_wait_can_be_snoozed_by_voice(self):
        self.remind({"result": "aside", "way": "match"}, {"result": "snooze", "minutes": 10}, {"result": "rested"}, {"result": "skip"})
        self.assertEqual(self.seen, [True, False, False, True])
        self.assertEqual([c[c.index("--rest-for") + 1] for c in self.calls[1:3]], ["300", "600"])

    def test_what_he_tabbed_past_comes_back_as_it_was(self):
        self.remind({"result": "aside", "way": "pause", "at": 4, "swapped": ["push-ups"]}, {"result": "rested"}, {"result": "skip"})
        self.assertEqual(json.loads(self.calls[2][self.calls[2].index("--swapped") + 1]), ["push-ups"])

    def test_a_video_started_meanwhile_is_paused_too(self):
        videos = iter([[], [{"name": "mpv", "url": ""}]])
        with mock.patch.object(self.m, "pause_videos", lambda: next(videos)):
            self.remind({"result": "aside", "way": "match"}, {"result": "rested"}, {"result": "skip"})
        self.assertIn("--paused", self.calls[2])

    def test_each_wait_is_used_up_for_this_set(self):
        pause, match, back = {"result": "aside", "way": "pause"}, {"result": "aside", "way": "match"}, {"result": "rested"}
        self.remind(pause, back, match, back, pause, back, {"result": "skip"})
        left = [(self.told(i)["pauses"], self.told(i)["matches"]) for i in (0, 2, 4, 6)]
        self.assertEqual(left, [(2, 2), (1, 2), (1, 1), (0, 1)])
        self.calls.clear()
        self.remind({"result": "skip"})
        self.assertEqual((self.told(0)["pauses"], self.told(0)["matches"]), (2, 2))

    def test_the_limits_come_from_the_config(self):
        self.cfg.update(game_pauses=1, game_matches=0, game_match_minutes=3, game_pause_seconds="soon")
        self.remind({"result": "aside", "way": "pause"}, {"result": "rested"}, {"result": "skip"})
        self.assertEqual({k: self.told(0)[k] for k in ("pauses", "matches", "match_minutes")},
                         {"pauses": 1, "matches": 0, "match_minutes": 3})
        self.assertEqual(self.calls[1][self.calls[1].index("--rest-for") + 1], "20")

    def test_pausing_can_be_turned_off(self):
        self.cfg["pause_games"] = False
        self.remind({"result": "skip"})
        self.assertEqual(self.seen, [False])
        self.assertEqual(self.told(0)["state"], "unsure")

    def test_a_failure_while_looking_leaves_the_game_running_and_the_card_up(self):
        with mock.patch.object(games, "judge", side_effect=RuntimeError("boom")):
            self.remind({"result": "skip"})
        self.assertEqual(self.seen, [False])
        self.assertNotIn("--game", self.calls[0])

    def test_no_game_no_word_of_one(self):
        with mock.patch.object(self.m, "run", lambda *a, **kw: "{}"):
            self.remind({"result": "skip"})
        self.assertEqual(self.seen, [False])
        self.assertNotIn("--game", self.calls[0])


class TestNames(unittest.TestCase):
    def test_every_move_says_how_to_do_it_in_one_plain_line(self):
        for name in [*catalog.EXERCISES, *catalog.STRETCHES]:
            with self.subTest(name=name):
                line = catalog.how(name)
                self.assertTrue(line)
                self.assertLessEqual(len(line), 90)
                self.assertFalse({"\n", chr(0x2013), chr(0x2014)} & set(line))


if __name__ == "__main__":
    unittest.main()
