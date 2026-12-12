"""How busy the hub's box is: hub/load.py and GET /v1/load."""

import asyncio
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from hub import brains, busy, closing, db, devices, events, load, selfrestart, server, standby

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
QUIET = {"cores": 4, "load": [1.4, 1.4, 1.6], "cpu_pressure": 3.0, "memory_available_mb": 2200,
         "memory_pressure": 0.0, "io_pressure": 0.4, "swap_rate": 0.0}


class Judge(unittest.TestCase):
    def test_the_quiet_pi_is_calm(self):
        self.assertEqual(load.judge(QUIET, {"turns": 1}, 20), ("calm", []))

    def test_every_core_spinning_is_busy_not_overloaded(self):
        level, why = load.judge(dict(QUIET, load=[4.7, 2.1, 1.8], cpu_pressure=54.0), {"turns": 1}, 250)
        self.assertEqual(level, "busy")
        self.assertEqual(why, ["cpu_pressure"])

    def test_low_memory_or_a_stalled_loop_is_overloaded(self):
        self.assertEqual(load.judge(dict(QUIET, memory_available_mb=200), {}, 0), ("overloaded", ["memory"]))
        self.assertEqual(load.judge(QUIET, {}, 2500), ("overloaded", ["lag_ms"]))
        self.assertEqual(load.judge(dict(QUIET, swap_rate=900.0), {}, 0)[0], "overloaded")

    def test_many_turns_at_once_read_busy(self):
        self.assertEqual(load.judge(QUIET, {"turns": 3}, 0), ("busy", ["turns"]))

    def test_missing_numbers_never_count(self):
        self.assertEqual(load.judge({"cores": 4}, {}, 0), ("calm", []))


class ProcFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.proc = Path(self.tmp.name)

    def add(self, pid, ppid, comm, rss_pages, cmdline=""):
        folder = self.proc / str(pid)
        folder.mkdir()
        fields = ["S", str(ppid)] + ["0"] * 19 + [str(rss_pages)]
        (folder / "stat").write_text(f"{pid} ({comm}) " + " ".join(fields))
        (folder / "cmdline").write_text(cmdline.replace(" ", "\0"))

    def test_the_hub_counts_only_what_it_started(self):
        page_mb = 1024 * 1024 // load.PAGE
        self.add(1, 0, "systemd", 10)
        self.add(10, 1, "uvicorn", 100 * page_mb)
        self.add(11, 10, "claude", 170 * page_mb, "claude -p")
        self.add(12, 11, "python", 30 * page_mb, "python -m hub.mcp_server")
        self.add(13, 10, "ssh", 5 * page_mb, "ssh box")
        self.add(20, 1, "syncthing", 250 * page_mb)
        table = load.processes(str(self.proc))
        self.assertEqual(len(table), 6)
        mine = load.started_by_hub(table, root=10, proc=str(self.proc))
        self.assertEqual(mine, {"processes": 3, "memory_mb": 205, "claude": 1, "mcp": 1})

    def test_pressure_memory_and_swap_parse(self):
        self.assertEqual(load.pressure("some avg10=4.46 avg60=5.36 avg300=3.27 total=1\nfull avg10=0.17 avg60=0 avg300=0 total=1"),
                         {"some": 4.46, "full": 0.17})
        self.assertEqual(load.meminfo("MemTotal:  3868672 kB\nMemAvailable: 2291712 kB\n")["MemAvailable"], 2238)
        self.assertEqual(load.vmstat("pswpin 12\npswpout 30\npgfault 9"), {"pswpin": 12, "pswpout": 30})

    def test_swap_rate_is_pages_per_second_between_samples(self):
        (self.proc / "meminfo").write_text("MemTotal: 4096000 kB\nMemAvailable: 2048000 kB\nSwapTotal: 2048000 kB\nSwapFree: 1948000 kB\n")
        (self.proc / "vmstat").write_text("pswpin 1100\npswpout 900\n")
        box, swaps = load.system({"pswpin": 100, "pswpout": 900}, 10.0, proc=str(self.proc))
        self.assertEqual(box["swap_rate"], 100.0)
        self.assertEqual(box["swap_used_mb"], 98)
        self.assertEqual(swaps, {"pswpin": 1100, "pswpout": 900})

    def test_restarts_of_the_last_day(self):
        path = self.proc / "restarts.jsonl"
        now = 1_000_000.0
        rows = [{"ts": now - 2 * 86400, "outcome": "restarting", "reason": "old"},
                {"ts": now - 600, "outcome": "refused", "reason": "busy"},
                {"ts": now - 300, "outcome": "restarting", "reason": "merged on main: a fix"}]
        path.write_text("\n".join(json.dumps(row) for row in rows) + "\nnot json\n")
        self.assertEqual(load.restarts(path, now), {"day": 1, "last_at": now - 300, "last_reason": "merged on main: a fix"})
        self.assertEqual(load.restarts(self.proc / "missing.jsonl", now)["day"], 0)


class Endpoint(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for target in (server, devices, standby):
            patch = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            patch.start()
            self.addCleanup(patch.stop)
        self.client = TestClient(server.app)
        busy.running.clear()
        self.addCleanup(busy.running.clear)

    def test_load_needs_a_token(self):
        self.assertEqual(self.client.get("/v1/load").status_code, 403)

    def test_load_reports_the_box_and_what_the_hub_runs(self):
        busy.running[1] = {"conv": "main", "origin": "", "since": time.time(), "words": "asking a helper", "step": "Task: look"}
        with mock.patch.object(brains, "STATE", Path(self.tmp.name)):
            load.sample()
        reply = self.client.get("/v1/load", headers=HEADERS)
        self.assertEqual(reply.status_code, 200)
        body = reply.json()
        self.assertIn(body["level"], ("calm", "busy", "overloaded"))
        self.assertEqual(body["hub"]["turns"], 1)
        self.assertEqual(body["hub"]["subagents"], 1)
        self.assertEqual(body["hub"]["watched_threads"], 0)
        self.assertGreater(body["hub"]["box_processes"], 0)
        self.assertGreater(body["box"]["cores"], 0)
        self.assertEqual(body["role"], "primary")
        self.assertIn("lag_ms", body)


class Restart(unittest.TestCase):
    def test_a_restart_tells_the_streams_then_ends_them(self):
        queue = asyncio.Queue()
        events.subscribers.add(queue)
        self.addCleanup(events.subscribers.discard, queue)
        with mock.patch.object(selfrestart, "assess", return_value={"safe": True, "reasons": []}), \
             mock.patch.object(selfrestart, "SETTLE_S", 0), \
             mock.patch.object(selfrestart.settings, "set_setting"), mock.patch.object(selfrestart, "record"), \
             mock.patch.object(selfrestart.os, "kill") as kill:
            asyncio.run(selfrestart.perform("main", "merged on main: a fix"))
        self.addCleanup(closing.reset)
        first = queue.get_nowait()
        self.assertEqual(first["kind"], "restarting")
        self.assertEqual(first["reason"], "merged on main: a fix")
        self.assertTrue(closing.closing())
        kill.assert_called_once()


if __name__ == "__main__":
    unittest.main()
