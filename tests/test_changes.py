import asyncio
import json
import random
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
from fastapi.testclient import TestClient

<<<<<<< tests/test_changes.py
from hub import changes, db, devices, duty, history, server, standby
from hub.parts.health import store as healthstore

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
PRIMARY = "http://pi.test:8755"


def everything(path):
    """Every row of every table, the search tables and the id counters, but not a device's last_seen."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        held = {}
        for table, (columns, _) in changes._tables(conn).items():
            held[table] = sorted((repr([row[c] for c in columns if c != "last_seen"]) for row in conn.execute(f"SELECT * FROM {table}")))
        for table in history.SEARCHED:
            held[table] = sorted(repr(tuple(row)) for row in conn.execute(f"SELECT rowid, body FROM {table}"))
            conn.execute(f"INSERT INTO {table} ({table}) VALUES ('integrity-check')")
        held["changes"] = [tuple(row) for row in conn.execute("SELECT * FROM changes ORDER BY seq")]
        held["sequence"] = sorted(tuple(row) for row in conn.execute("SELECT * FROM sqlite_sequence"))
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        return held
    finally:
        conn.rollback()
        conn.close()


class TwoHubs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.main, self.spare = (str(Path(self.tmp.name) / f"{name}.db") for name in ("main", "spare"))
        db.init(self.main)
        self.addCleanup(lambda: db._conn.close())

    def on(self, path):
        db._conn.close()
        db.init(path)

    def copy(self):
        """The whole copy a standby takes, with the main hub left open."""
        self.on(self.main)
        self.assertTrue(changes.ensure())
        Path(self.spare).unlink(missing_ok=True)
        db.snapshot_to(self.spare)

    def asked(self):
        self.on(self.spare)
        last = changes.cursor()
        self.on(self.main)
        found = changes.delta(*last)
        return found if found is None else json.loads(json.dumps(found))

    def pull(self):
        found = self.asked()
        self.assertIsNotNone(found)
        if found["lines"]:
            self.on(self.spare)
            changes.apply(found)
            self.on(self.main)
        return found


class TestDelta(TwoHubs):
    def scribble(self, rng, n):
        """One write of the kinds the hub does, through its own functions."""
        ids = [row["id"] for row in db._conn.execute("SELECT id FROM messages")] or [0]
        some = rng.choice(ids)
        rng.choice((
            lambda: db.add_message(rng.choice(("voice", "phone")), rng.choice(("user", "assistant")), f"lamp {n} køkken æble",
                                   {"client_id": f"c{n}", "section": "diablo", "threads": [f"t{n % 5}"], "did": f"looked {n}"}),
            lambda: db.add_message("voice", "user", None, None),
            lambda: db.delete_message(some),
            lambda: db.supersede([some], n),
            lambda: db.set_message_threads({some: [f"t{n % 5}"]}),
            lambda: db._conn.execute("UPDATE messages SET text = ? WHERE id = ?", (f"reworded {n}", some)),
            lambda: db.set_setting(f"state.{n % 7}", rng.choice(("on", "", "naïve \u2028 'quoted' \"twice\"", "0.1"))),
            lambda: db.add_fact(f"likes tea {n % 9}", ["home"]),
            lambda: db.create_thread(f"t{n % 5}", f"Topic {n % 5}"),
            lambda: db.update_thread(f"t{n % 5}", title=f"Named {n}"),
            lambda: history.add_steps([{"ts": n + .1, "call": f"k{n % 40}", "kind": "call", "tool": "Bash", "text": f"ls {n}"}], f"/f{n % 3}", n),
            lambda: history.add_talk({"from": "diablo", "to": "milim", "at": n + .25, "said": "tea?", "reply": "yes"}),
            lambda: healthstore.put_health_records([{"id": f"h{n % 30}", "kind": "steps", "start": n * 1.1, "end": n * 1.1 + 5, "data": {"count": n}}],
                                                   [f"h{(n + 7) % 30}"]),
            lambda: db.add_usage(n / 3, "groq", "m", "tokens", 1.5, 1, 2, None, "jev", True),
            lambda: db.create_device(f"phone {n}", f"hash{n}"),
        ))()
        db._conn.commit()

    def test_a_mirror_fed_with_changes_equals_the_main_hub(self):
        rng = random.Random(11)
        for n in range(60):
            self.scribble(rng, n)
        self.copy()
        for round_ in range(12):
            for n in range(rng.randint(0, 40)):
                self.scribble(rng, 1000 * (round_ + 1) + n)
            self.pull()
            self.assertEqual(everything(self.spare), everything(self.main))
        self.on(self.spare)
        self.assertTrue(history.search("reworded")["messages"])

    def test_a_sum_kept_in_memory_does_not_outlive_the_rows_it_came_from(self):
        walk = {"id": "walk", "kind": "steps", "start": 10.0, "end": 20.0, "data": {"count": 5}}
        healthstore.put_health_records([walk], received=30.0)
        self.copy()
        healthstore.put_health_records([dict(walk, data={"count": 9})], received=30.0)
        found = self.asked()
        self.on(self.spare)
        self.assertEqual(healthstore.health_totals("steps", "count", 0, 100)[0]["total"], 5)
        changes.apply(found)
        self.assertEqual(healthstore.health_totals("steps", "count", 0, 100)[0]["total"], 9)

    def test_the_mirror_keeps_and_searches_on_its_own_after_a_delta(self):
        self.copy()
        first = db.add_message("voice", "user", "the green parrot", None)
        self.pull()
        self.on(self.spare)
        db.delete_message(first)
        self.assertEqual([m["text"] for m in history.search("parrot")["gone"]], ["the green parrot"])
        with self.assertRaises(sqlite3.IntegrityError):
            db._conn.execute("DELETE FROM messages_gone")

    def test_a_key_that_moves_leaves_no_old_row(self):
        db.set_setting("before", "1")
        self.copy()
        db._conn.execute("UPDATE settings SET key = 'after' WHERE key = 'before'")
        db._conn.commit()
        self.pull()
        self.assertEqual(everything(self.spare)["settings"], everything(self.main)["settings"])

    def test_a_device_that_only_polls_changes_nothing(self):
        device = db.create_device("phone", "hash")
        self.copy()
        tag = standby.etag()
        db.touch_device(device)
        self.assertEqual(self.pull()["lines"], [])
        self.assertEqual(standby.etag(), tag)
        db.revoke_device(device)
        self.assertNotEqual(standby.etag(), tag)
        self.pull()
        self.assertEqual(everything(self.spare)["devices"], everything(self.main)["devices"])

    def test_a_write_on_the_standby_means_a_whole_copy(self):
        self.copy()
        self.on(self.spare)
        db.set_setting("local", "1")
        self.on(self.main)
        self.assertIsNone(self.asked())
        db.set_setting("other", "1")
        self.assertIsNone(self.asked())

    def test_a_write_on_the_standby_while_the_answer_travels_is_noticed(self):
        self.copy()
        db.set_setting("other", "1")
        found = self.asked()
        self.on(self.spare)
        db.set_setting("local", "1")
        with self.assertRaises(changes.Apart):
            changes.apply(found)
        self.assertIsNone(db.get_setting("other"))

    def test_a_main_hub_back_from_a_backup_means_a_whole_copy(self):
        self.copy()
        shutil.copyfile(self.spare, self.main + ".kept")
        db.set_setting("lost", "1")
        self.pull()
        db._conn.close()
        shutil.copyfile(self.main + ".kept", self.main)
        db.init(self.main)
        self.assertIsNone(self.asked())
        db.set_setting("new", "1")
        self.assertIsNone(self.asked())

    def test_a_table_that_was_not_logged_starts_the_log_over(self):
        self.copy()
        db._conn.execute("CREATE TABLE later (id TEXT PRIMARY KEY, what TEXT)")
        db._conn.execute("INSERT INTO later VALUES ('a', 'unseen')")
        db._conn.commit()
        self.assertIsNone(self.asked())
        self.copy()
        db._conn.execute("INSERT INTO later VALUES ('b', 'seen')")
        db._conn.commit()
        self.pull()
        self.assertEqual(everything(self.spare), everything(self.main))

    def test_a_table_without_a_key_is_never_half_mirrored(self):
        db._conn.execute("CREATE TABLE loose (what TEXT)")
        self.assertFalse(changes.ensure())
        self.assertIsNone(changes.delta(1, 1))
        self.assertNotIn("changes-", standby.etag())

    def test_an_older_main_hub_feeds_a_newer_standby(self):
        self.copy()
        self.on(self.spare)
        db._conn.execute("ALTER TABLE facts ADD COLUMN mood TEXT")
        self.on(self.main)
        db.add_fact("likes tea", [])
        self.pull()
        self.on(self.spare)
        self.assertEqual([f["text"] for f in db.get_facts()], ["likes tea"])

    def test_a_newer_main_hub_makes_an_older_standby_copy(self):
        self.copy()
        self.on(self.main)
        db._conn.execute("ALTER TABLE facts ADD COLUMN mood TEXT")
        self.assertEqual(self.asked()["lines"], [])
        db.add_fact("likes tea", [])
        found = self.asked()
        self.on(self.spare)
        with self.assertRaises(changes.Apart):
            changes.apply(found)
        self.assertEqual(db.get_facts(), [])

    def test_rows_that_do_not_add_up_write_nothing(self):
        self.copy()
        db.set_setting("other", "1")
        found = self.asked()
        found["counts"]["facts"] = 3
        self.on(self.spare)
        with self.assertRaises(changes.Apart):
            changes.apply(found)
        self.assertIsNone(db.get_setting("other"))
        db.delete_message(db.add_message("voice", "user", "triggers are back", None))
        self.assertEqual(len(history.search("triggers")["gone"]), 1)

    def test_a_long_log_is_trimmed_and_who_is_behind_copies(self):
        self.copy()
        with mock.patch.object(changes, "TRIM_AT", 50), mock.patch.object(changes, "KEEP", 20):
            for n in range(60):
                db.set_setting("state", str(n))
            self.assertIsNone(self.asked())
            self.assertLess(db._conn.execute("SELECT COUNT(*) FROM changes").fetchone()[0], 30)
            self.copy()
            db.set_setting("state", "last")
            self.pull()
        with mock.patch.object(changes, "MAX_LINES", 5):
            for n in range(9):
                db.set_setting("state", str(n))
            self.assertIsNone(self.asked())

    def test_a_great_deal_of_text_is_a_whole_copy(self):
        self.copy()
        db.add_message("voice", "user", "a" * 400, None)
        with mock.patch.object(changes, "MAX_CHARS", 500):
            self.assertIsNotNone(self.asked())
            db.add_message("voice", "user", "b" * 400, None)
            self.assertIsNone(self.asked())

    def test_a_table_made_while_the_triggers_wait_for_their_turn_is_logged(self):
        other = sqlite3.connect(self.main, isolation_level=None)
        self.addCleanup(other.close)
        other.execute("BEGIN IMMEDIATE")
        waiting = threading.Thread(target=changes.ensure)
        waiting.start()
        waiting.join(0.2)
        self.assertTrue(waiting.is_alive())
        other.execute("CREATE TABLE later (id TEXT PRIMARY KEY, what TEXT)")
        other.execute("COMMIT")
        waiting.join(10)
        self.assertTrue(changes.ensure())
        before = changes.cursor()
        other.execute("INSERT INTO later VALUES ('a', 'seen')")
        self.assertEqual(len(changes.delta(*before)["lines"]), 1)

    def test_a_write_while_the_delta_is_read_waits_for_the_next_one(self):
        self.copy()
        db.set_setting("first", "1")
        self.on(self.spare)
        last = changes.cursor()
        self.on(self.main)
        self.assertTrue(changes.ensure())
        tables = changes._tables

        def meanwhile(conn):
            db.set_setting("second", "1")
            db.add_fact("likes tea", [])
            return tables(conn)
        with mock.patch.object(changes, "_tables", side_effect=meanwhile):
            found = changes.delta(*last)
        self.assertEqual(len(found["lines"]), 1)
        self.on(self.spare)
        changes.apply(json.loads(json.dumps(found)))
        self.assertEqual((db.get_setting("first"), db.get_setting("second")), ("1", None))
        self.on(self.main)
        self.pull()
        self.assertEqual(everything(self.spare), everything(self.main))

    def test_a_write_on_the_mirror_waits_until_its_triggers_are_back(self):
        kept = db.add_message("voice", "user", "the green parrot", None)
        self.copy()
        db.set_setting("first", "1")
        found = self.asked()
        self.on(self.spare)
        write, waited = changes._write, []

        def slowly(conn, delta):
            taking = threading.Thread(target=db.delete_message, args=(kept,))
            taking.start()
            taking.join(0.2)
            waited.append((taking, taking.is_alive()))
            write(conn, delta)
        with mock.patch.object(changes, "_write", side_effect=slowly):
            changes.apply(found)
        waited[0][0].join(10)
        self.assertTrue(waited[0][1])
        self.assertEqual(len(history.search("parrot")["gone"]), 1)

    def test_a_hub_no_standby_asks_keeps_no_log(self):
        db.set_setting("state", "1")
        self.assertIsNone(changes.cursor())


class TestPull(TwoHubs):
    """standby.pull against the real routes of the main hub, both in this process: a request opens
    the main hub's database and leaves the standby's open again."""

    def setUp(self):
        super().setUp()
        self.config = {"hub_token": TOKEN}
        for module in (server, standby, duty, devices):
            patch = mock.patch.object(module, "get_config", side_effect=lambda: self.config)
            patch.start()
            self.addCleanup(patch.stop)
        duty.now = standby._state = {"state": "mirror"}
||||||| /tmp/claude-1000/tb
=======
from hub import changes, db, devices, history, server, standby
from hub.parts.health import store as healthstore

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
PRIMARY = "http://pi.test:8755"


def everything(path):
    """Every row of every table, the search tables and the id counters, but not a device's last_seen."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        held = {}
        for table, (columns, _) in changes._tables(conn).items():
            held[table] = sorted((repr([row[c] for c in columns if c != "last_seen"]) for row in conn.execute(f"SELECT * FROM {table}")))
        for table in history.SEARCHED:
            held[table] = sorted(repr(tuple(row)) for row in conn.execute(f"SELECT rowid, body FROM {table}"))
            conn.execute(f"INSERT INTO {table} ({table}) VALUES ('integrity-check')")
        held["changes"] = [tuple(row) for row in conn.execute("SELECT * FROM changes ORDER BY seq")]
        held["sequence"] = sorted(tuple(row) for row in conn.execute("SELECT * FROM sqlite_sequence"))
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        return held
    finally:
        conn.rollback()
        conn.close()


class TwoHubs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.main, self.spare = (str(Path(self.tmp.name) / f"{name}.db") for name in ("main", "spare"))
        db.init(self.main)
        self.addCleanup(lambda: db._conn.close())

    def on(self, path):
        db._conn.close()
        db.init(path)

    def copy(self):
        """The whole copy a standby takes, with the main hub left open."""
        self.on(self.main)
        self.assertTrue(db.log_changes())
        Path(self.spare).unlink(missing_ok=True)
        db.snapshot_to(self.spare)

    def asked(self):
        self.on(self.spare)
        last = db.last_change()
        self.on(self.main)
        found = db.changes_since(*last)
        return found if found is None else json.loads(json.dumps(found))

    def pull(self):
        found = self.asked()
        self.assertIsNotNone(found)
        if found["lines"]:
            self.on(self.spare)
            db.take_changes(found)
            self.on(self.main)
        return found


class TestDelta(TwoHubs):
    def test_a_usage_report_reads_the_calls_a_pull_changed(self):
        for n in range(3):
            db.add_usage(86400 * 30.5 + n, "groq", "m", "tokens", 1, 2, 3, 0.5, "desk", True)
        self.copy()
        db._conn.execute("UPDATE usage_calls SET cost = 2 WHERE id = 2")
        db._conn.commit()
        found = self.asked()
        self.on(self.spare)
        self.assertEqual(db.usage_totals(0)["groq"]["cost"], 1.5)
        db.take_changes(found)
        self.assertEqual(db.usage_totals(0)["groq"]["cost"], 3.0)

    def scribble(self, rng, n):
        """One write of the kinds the hub does, through its own functions."""
        ids = [row["id"] for row in db._conn.execute("SELECT id FROM messages")] or [0]
        some = rng.choice(ids)
        rng.choice((
            lambda: db.add_message(rng.choice(("voice", "phone")), rng.choice(("user", "assistant")), f"lamp {n} køkken æble",
                                   {"client_id": f"c{n}", "section": "diablo", "threads": [f"t{n % 5}"], "did": f"looked {n}"}),
            lambda: db.add_message("voice", "user", None, None),
            lambda: db.delete_message(some),
            lambda: db.supersede([some], n),
            lambda: db.set_message_threads({some: [f"t{n % 5}"]}),
            lambda: db._conn.execute("UPDATE messages SET text = ? WHERE id = ?", (f"reworded {n}", some)),
            lambda: db.set_setting(f"state.{n % 7}", rng.choice(("on", "", "naïve \u2028 'quoted' \"twice\"", "0.1"))),
            lambda: db.add_fact(f"likes tea {n % 9}", ["home"]),
            lambda: db.create_thread(f"t{n % 5}", f"Topic {n % 5}"),
            lambda: db.update_thread(f"t{n % 5}", title=f"Named {n}"),
            lambda: history.add_steps([{"ts": n + .1, "call": f"k{n % 40}", "kind": "call", "tool": "Bash", "text": f"ls {n}"}], f"/f{n % 3}", n),
            lambda: history.add_talk({"from": "diablo", "to": "milim", "at": n + .25, "said": "tea?", "reply": "yes"}),
            lambda: healthstore.put_health_records([{"id": f"h{n % 30}", "kind": "steps", "start": n * 1.1, "end": n * 1.1 + 5, "data": {"count": n}}],
                                                   [f"h{(n + 7) % 30}"]),
            lambda: db.add_usage(n / 3, "groq", "m", "tokens", 1.5, 1, 2, None, "jev", True),
            lambda: db.create_device(f"phone {n}", f"hash{n}"),
        ))()
        db._conn.commit()

    def test_a_mirror_fed_with_changes_equals_the_main_hub(self):
        rng = random.Random(11)
        for n in range(60):
            self.scribble(rng, n)
        self.copy()
        for round_ in range(12):
            for n in range(rng.randint(0, 40)):
                self.scribble(rng, 1000 * (round_ + 1) + n)
            self.pull()
            self.assertEqual(everything(self.spare), everything(self.main))
        self.on(self.spare)
        self.assertTrue(history.search("reworded")["messages"])

    def test_a_sum_kept_in_memory_does_not_outlive_the_rows_it_came_from(self):
        walk = {"id": "walk", "kind": "steps", "start": 10.0, "end": 20.0, "data": {"count": 5}}
        healthstore.put_health_records([walk], received=30.0)
        self.copy()
        healthstore.put_health_records([dict(walk, data={"count": 9})], received=30.0)
        found = self.asked()
        self.on(self.spare)
        self.assertEqual(healthstore.health_totals("steps", "count", 0, 100)[0]["total"], 5)
        changes.apply(found)
        self.assertEqual(healthstore.health_totals("steps", "count", 0, 100)[0]["total"], 9)

    def test_the_mirror_keeps_and_searches_on_its_own_after_a_delta(self):
        self.copy()
        first = db.add_message("voice", "user", "the green parrot", None)
        self.pull()
        self.on(self.spare)
        db.delete_message(first)
        self.assertEqual([m["text"] for m in history.search("parrot")["gone"]], ["the green parrot"])
        with self.assertRaises(sqlite3.IntegrityError):
            db._conn.execute("DELETE FROM messages_gone")

    def test_a_key_that_moves_leaves_no_old_row(self):
        db.set_setting("before", "1")
        self.copy()
        db._conn.execute("UPDATE settings SET key = 'after' WHERE key = 'before'")
        db._conn.commit()
        self.pull()
        self.assertEqual(everything(self.spare)["settings"], everything(self.main)["settings"])

    def test_a_device_that_only_polls_changes_nothing(self):
        device = db.create_device("phone", "hash")
        self.copy()
        tag = standby.etag()
        db.touch_device(device)
        self.assertEqual(self.pull()["lines"], [])
        self.assertEqual(standby.etag(), tag)
        db.revoke_device(device)
        self.assertNotEqual(standby.etag(), tag)
        self.pull()
        self.assertEqual(everything(self.spare)["devices"], everything(self.main)["devices"])

    def test_a_write_on_the_standby_means_a_whole_copy(self):
        self.copy()
        self.on(self.spare)
        db.set_setting("local", "1")
        self.on(self.main)
        self.assertIsNone(self.asked())
        db.set_setting("other", "1")
        self.assertIsNone(self.asked())

    def test_a_write_on_the_standby_while_the_answer_travels_is_noticed(self):
        self.copy()
        db.set_setting("other", "1")
        found = self.asked()
        self.on(self.spare)
        db.set_setting("local", "1")
        with self.assertRaises(changes.Apart):
            db.take_changes(found)
        self.assertIsNone(db.get_setting("other"))

    def test_a_main_hub_back_from_a_backup_means_a_whole_copy(self):
        self.copy()
        shutil.copyfile(self.spare, self.main + ".kept")
        db.set_setting("lost", "1")
        self.pull()
        db._conn.close()
        shutil.copyfile(self.main + ".kept", self.main)
        db.init(self.main)
        self.assertIsNone(self.asked())
        db.set_setting("new", "1")
        self.assertIsNone(self.asked())

    def test_a_table_that_was_not_logged_starts_the_log_over(self):
        self.copy()
        db._conn.execute("CREATE TABLE later (id TEXT PRIMARY KEY, what TEXT)")
        db._conn.execute("INSERT INTO later VALUES ('a', 'unseen')")
        db._conn.commit()
        self.assertIsNone(self.asked())
        self.copy()
        db._conn.execute("INSERT INTO later VALUES ('b', 'seen')")
        db._conn.commit()
        self.pull()
        self.assertEqual(everything(self.spare), everything(self.main))

    def test_a_table_without_a_key_is_never_half_mirrored(self):
        db._conn.execute("CREATE TABLE loose (what TEXT)")
        self.assertFalse(db.log_changes())
        self.assertIsNone(db.changes_since(1, 1))
        self.assertNotIn("changes-", standby.etag())

    def test_an_older_main_hub_feeds_a_newer_standby(self):
        self.copy()
        self.on(self.spare)
        db._conn.execute("ALTER TABLE facts ADD COLUMN mood TEXT")
        self.on(self.main)
        db.add_fact("likes tea", [])
        self.pull()
        self.on(self.spare)
        self.assertEqual([f["text"] for f in db.get_facts()], ["likes tea"])

    def test_a_newer_main_hub_makes_an_older_standby_copy(self):
        self.copy()
        self.on(self.main)
        db._conn.execute("ALTER TABLE facts ADD COLUMN mood TEXT")
        self.assertEqual(self.asked()["lines"], [])
        db.add_fact("likes tea", [])
        found = self.asked()
        self.on(self.spare)
        with self.assertRaises(changes.Apart):
            db.take_changes(found)
        self.assertEqual(db.get_facts(), [])

    def test_rows_that_do_not_add_up_write_nothing(self):
        self.copy()
        db.set_setting("other", "1")
        found = self.asked()
        found["counts"]["facts"] = 3
        self.on(self.spare)
        with self.assertRaises(changes.Apart):
            db.take_changes(found)
        self.assertIsNone(db.get_setting("other"))
        db.delete_message(db.add_message("voice", "user", "triggers are back", None))
        self.assertEqual(len(history.search("triggers")["gone"]), 1)

    def test_a_long_log_is_trimmed_and_who_is_behind_copies(self):
        self.copy()
        with mock.patch.object(changes, "TRIM_AT", 50), mock.patch.object(changes, "KEEP", 20):
            for n in range(60):
                db.set_setting("state", str(n))
            self.assertIsNone(self.asked())
            self.assertLess(db._conn.execute("SELECT COUNT(*) FROM changes").fetchone()[0], 30)
            self.copy()
            db.set_setting("state", "last")
            self.pull()
        with mock.patch.object(changes, "MAX_LINES", 5):
            for n in range(9):
                db.set_setting("state", str(n))
            self.assertIsNone(self.asked())

    def test_a_great_deal_of_text_is_a_whole_copy(self):
        self.copy()
        db.add_message("voice", "user", "a" * 400, None)
        with mock.patch.object(changes, "MAX_CHARS", 500):
            self.assertIsNotNone(self.asked())
            db.add_message("voice", "user", "b" * 400, None)
            self.assertIsNone(self.asked())

    def test_a_table_made_while_the_triggers_wait_for_their_turn_is_logged(self):
        other = sqlite3.connect(self.main, isolation_level=None)
        self.addCleanup(other.close)
        other.execute("BEGIN IMMEDIATE")
        waiting = threading.Thread(target=db.log_changes)
        waiting.start()
        waiting.join(0.2)
        self.assertTrue(waiting.is_alive())
        other.execute("CREATE TABLE later (id TEXT PRIMARY KEY, what TEXT)")
        other.execute("COMMIT")
        waiting.join(10)
        self.assertTrue(db.log_changes())
        before = db.last_change()
        other.execute("INSERT INTO later VALUES ('a', 'seen')")
        self.assertEqual(len(db.changes_since(*before)["lines"]), 1)

    def test_a_write_while_the_delta_is_read_waits_for_the_next_one(self):
        self.copy()
        db.set_setting("first", "1")
        self.on(self.spare)
        last = db.last_change()
        self.on(self.main)
        self.assertTrue(db.log_changes())
        tables = changes._tables

        def meanwhile(conn):
            db.set_setting("second", "1")
            db.add_fact("likes tea", [])
            return tables(conn)
        with mock.patch.object(changes, "_tables", side_effect=meanwhile):
            found = db.changes_since(*last)
        self.assertEqual(len(found["lines"]), 1)
        self.on(self.spare)
        db.take_changes(json.loads(json.dumps(found)))
        self.assertEqual((db.get_setting("first"), db.get_setting("second")), ("1", None))
        self.on(self.main)
        self.pull()
        self.assertEqual(everything(self.spare), everything(self.main))

    def test_a_write_on_the_mirror_waits_until_its_triggers_are_back(self):
        kept = db.add_message("voice", "user", "the green parrot", None)
        self.copy()
        db.set_setting("first", "1")
        found = self.asked()
        self.on(self.spare)
        write, waited = changes._write, []

        def slowly(conn, delta, searched):
            taking = threading.Thread(target=db.delete_message, args=(kept,))
            taking.start()
            taking.join(0.2)
            waited.append((taking, taking.is_alive()))
            write(conn, delta, searched)
        with mock.patch.object(changes, "_write", side_effect=slowly):
            db.take_changes(found)
        waited[0][0].join(10)
        self.assertTrue(waited[0][1])
        self.assertEqual(len(history.search("parrot")["gone"]), 1)

    def test_a_hub_no_standby_asks_keeps_no_log(self):
        db.set_setting("state", "1")
        self.assertIsNone(db.last_change())


class TestPull(TwoHubs):
    """standby.pull against the real routes of the main hub, both in this process: a request opens
    the main hub's database and leaves the standby's open again."""

    def setUp(self):
        super().setUp()
        self.config = {"hub_token": TOKEN}
        for module in (server, standby, devices):
            patch = mock.patch.object(module, "get_config", side_effect=lambda: self.config)
            patch.start()
            self.addCleanup(patch.stop)
        standby._state = {"state": "mirror"}
>>>>>>> /tmp/claude-1000/tt
        self.client = TestClient(server.app)
        self.asked_for = []
        self.missing = ()
        db.add_message("phone", "user", "from the main hub", {"section": "diablo"})
        self.on(self.spare)

    def handle(self, request):
        path = request.url.path
        self.asked_for.append(path.rsplit("/", 1)[-1])
        if path in self.missing:
            return httpx.Response(404)
        self.on(self.main)
        self.config = {"hub_token": TOKEN}
        answer = self.client.get(str(request.url.raw_path, "ascii"), headers=dict(request.headers))
        self.config = {"hub_token": TOKEN, "standby": {"primary": PRIMARY}}
        self.on(self.spare)
        return httpx.Response(answer.status_code, content=answer.content, headers={
            k: v for k, v in answer.headers.items() if k in ("etag", standby.SIZE_HEADER.lower(), "content-type")})

    def pulled(self, force=False):
        self.config = {"hub_token": TOKEN, "standby": {"primary": PRIMARY}}
        self.asked_for.clear()

        async def go():
            async with httpx.AsyncClient(transport=httpx.MockTransport(self.handle)) as client:
                return await standby.pull(client, force=force)
        return asyncio.run(go())

    def write(self, text):
        self.on(self.main)
        db.add_message("phone", "user", text, {"section": "diablo"})
        self.on(self.spare)

    def texts(self):
        return [m["text"] for m in db.get_messages(10)]

    def test_one_whole_copy_then_only_changes(self):
        self.assertTrue(self.pulled())
        self.assertEqual(self.asked_for, ["snapshot"])
        self.write("the lamp")
        self.assertTrue(self.pulled())
        self.assertEqual(self.asked_for, ["changes"])
        self.assertEqual(self.texts(), ["from the main hub", "the lamp"])
        self.assertFalse(self.pulled())
        self.assertEqual(self.asked_for, ["changes"])

    def test_a_whole_copy_again_after_eight_hours_or_when_forced(self):
        self.pulled()
        self.write("the lamp")
        self.pulled()
        standby._state["whole_at"] -= standby.WHOLE_EVERY_S
        self.assertTrue(self.pulled())
        self.assertEqual(self.asked_for, ["changes", "snapshot"])
        self.assertTrue(self.pulled(force=True))
        self.assertEqual(self.asked_for, ["snapshot"])

    def test_a_failing_whole_copy_does_not_hold_up_the_changes(self):
        self.pulled()
        standby._state["whole_at"] -= standby.WHOLE_EVERY_S
        self.missing = ("/v1/standby/snapshot",)
        for text in ("the lamp", "the kettle"):
            self.write(text)
            with self.assertRaises(httpx.HTTPStatusError):
                self.pulled()
            self.assertEqual(self.texts()[-1], text)

    def test_a_local_write_goes_even_when_the_main_hub_did_not_change(self):
        self.pulled()
        db.set_setting("local", "1")
        self.assertTrue(self.pulled())
        self.assertEqual(self.asked_for, ["changes", "snapshot"])
        self.assertIsNone(db.get_setting("local"))

    def test_a_local_write_is_replaced_by_a_whole_copy(self):
        self.pulled()
        db.set_setting("local", "1")
        self.write("the lamp")
        self.assertTrue(self.pulled())
        self.assertEqual(self.asked_for, ["changes", "snapshot"])
        self.assertIsNone(db.get_setting("local"))
        self.assertEqual(self.texts(), ["from the main hub", "the lamp"])

    def test_a_main_hub_that_knows_no_changes_still_sends_copies(self):
        self.missing = ("/v1/standby/changes",)
        self.pulled()
        self.write("the lamp")
        self.assertTrue(self.pulled())
        self.assertEqual(self.asked_for, ["changes", "snapshot"])
        self.assertEqual(self.texts(), ["from the main hub", "the lamp"])

    def test_only_the_standby_reads_the_changes(self):
        self.on(self.main)
        db.create_device("phone", devices._hash("phone-token"))
        for token in (None, "wrong", "phone-token"):
            answer = self.client.get("/v1/standby/changes?after=1&mark=1", headers={"X-Diablo-Token": token} if token else {})
            self.assertEqual(answer.status_code, 403)
        self.assertEqual(self.client.get("/v1/standby/changes?after=1&mark=1", headers=HEADERS).status_code, 409)


if __name__ == "__main__":
    unittest.main()
