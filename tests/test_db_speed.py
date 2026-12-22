import asyncio
import contextlib
import datetime
import inspect
import json
import random
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals.speed import seed
from hub import db, grams, questions, server, threads, usagedays


class Speed(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = str(Path(self.tmp.name) / "diablo.db")
        db.init(self.path)
        self.addCleanup(lambda: db._conn.close())

    def plan(self, work):
        """How SQLite reads the tables for the statements work() runs."""
        asked = []
        work()
        conns = [db._conn, *(conn for _, conn in db._reading._idle)]
        for conn in conns:
            conn.set_trace_callback(asked.append)
        try:
            work()
        finally:
            for conn in conns:
                conn.set_trace_callback(None)
        return " | ".join(row["detail"] for sql in asked if sql.lstrip().startswith("SELECT")
                          for row in db._conn.execute("EXPLAIN QUERY PLAN " + sql))


class TestMessageIndexes(Speed):
    def test_the_hot_lookups_never_read_the_whole_table(self):
        for work, index in ((lambda: db.by_client_id("c1", "diablo"), "messages_client"),
                            (lambda: db.reply_by_client_id("c1"), "messages_client"),
                            (lambda: db.chat_messages("web1"), "messages_chat"),
                            (lambda: db.messages_since(1.0), "COVERING INDEX messages_ts"),
                            (lambda: db.flight_replies(1.0, ("old",)), "messages_ts"),
                            (lambda: db.history_counts(("old",)), "INDEX messages_counted")):
            with self.subTest(index):
                plan = self.plan(work)
                self.assertIn(index, plan)
                self.assertNotIn("SCAN messages |", plan + " |")

    def test_a_channel_page_stops_at_its_limit(self):
        for page in ({"sources": ("phone",)}, {"sources": ("phone", "voice"), "hidden_sections": ("old",)}, {"persona": "milim"}):
            plan = self.plan(lambda: db.history(before=50, **page))
            self.assertIn("INTEGER PRIMARY KEY", plan)
            self.assertNotIn("TEMP B-TREE", plan)

    def test_a_number_json_does_not_know_keeps_the_line_findable(self):
        kept = db.add_message("voice", "user", "odd", {"client_id": "c1", "section": "diablo", "size": [float("nan"), float("inf"), 1.5]})
        self.assertEqual(db.by_client_id("c1", "diablo")[0]["meta"]["size"], [None, None, 1.5])
        db.change_message_meta(kept, lambda _: {"client_id": "c2", "section": "diablo", "size": float("-inf")})
        self.assertEqual(db.by_client_id("c2", "diablo")[0]["id"], kept)

    def test_a_meta_that_is_no_json_stops_nothing(self):
        db._conn.execute("DROP INDEX messages_client")
        db._conn.execute("DROP INDEX messages_chat")
        db._conn.execute("DROP INDEX messages_counted")
        db._conn.execute("INSERT INTO messages (ts, source, role, text, meta) VALUES (1, 'voice', 'user', 'broken', '{no')")
        db._conn.commit()
        db._conn.close()
        for _ in range(2):
            db.init(self.path)
        kept = db.add_message("voice", "user", "The lamp, please.", {"client_id": "c1", "section": "diablo", "chat": "web1"})
        self.assertEqual(db.by_client_id("c1", "diablo")[0]["id"], kept)
        self.assertEqual([m["id"] for m in db.chat_messages("web1")], [kept])
        self.assertEqual(db.history_counts()[0], {"voice": 2})

    def test_the_counts_are_what_history_shows(self):
        seed.fill(db._conn, 400)
        db.add_message(None, "user", "no channel", None)
        db.add_message("voice", "user", "taken back", {"superseded_by": 3})
        for hidden in ((), ("mail", "japanese")):
            channels, by_persona = db.history_counts(hidden)
            shown = db.history(limit=10_000, hidden_sections=hidden)
            self.assertEqual(channels, {s or "": sum(m["source"] == s for m in shown) for s in {m["source"] for m in shown}})
            self.assertEqual(by_persona, {p: len(db.history(limit=10_000, hidden_sections=hidden, persona=p)) for p in by_persona})

    def test_messages_since_keeps_the_newest_by_id_oldest_first(self):
        rng = random.Random(3)
        for n in range(60):
            db._conn.execute("INSERT INTO messages (ts, source, role, text) VALUES (?, 'voice', 'user', ?)", (rng.randint(0, 50), str(n)))
        db._conn.commit()
        rows = [(r["id"], r["ts"]) for r in db._conn.execute("SELECT id, ts FROM messages ORDER BY id")]
        for since in (0, 20, 45, 99):
            for limit in (5, 500):
                self.assertEqual([m["id"] for m in db.messages_since(since, limit)], [i for i, ts in rows if ts >= since][-limit:])

    def test_an_edit_moves_a_line_out_of_the_counts(self):
        first = db.add_message("voice", "user", "The lamp, please.", {"section": "diablo"})
        db.supersede([first], first + 1)
        self.assertEqual(db.history_counts()[0], {})
        self.assertEqual(db._conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")


class TestThreadLinks(Speed):
    def slow(self):
        """What the links must equal: every message's own list of threads."""
        held = {}
        for row in db._conn.execute("SELECT id, meta FROM messages"):
            try:
                ids = (json.loads(row["meta"]) or {}).get("threads") or []
            except (TypeError, ValueError):
                ids = []
            for thread in ids:
                held.setdefault(thread, set()).add(row["id"])
        return held

    def links(self):
        held = {}
        for row in db._conn.execute("SELECT thread, message FROM message_threads"):
            held.setdefault(row["thread"], set()).add(row["message"])
        return held

    def as_before(self):
        """The database a hub from before the links left behind."""
        for name in ("messages_linked", "messages_relinked", "messages_unlinked"):
            db._conn.execute(f"DROP TRIGGER {name}")
        db._conn.execute("DROP TABLE message_threads")
        db._conn.execute("DROP TABLE message_threads_from")
        db._conn.commit()

    def test_the_links_follow_every_write(self):
        rng = random.Random(5)
        kept = []
        for n in range(200):
            ids = rng.sample(("t1", "t2", "t3"), rng.randint(0, 3))
            some = rng.choice(kept) if kept else 0
            rng.choice((lambda: kept.append(db.add_message("voice", "user", str(n), {"threads": ids} if ids else None)),
                        lambda: db.set_message_threads({some: ids}),
                        lambda: db.change_message_meta(some, lambda _: {"threads": ids}),
                        lambda: db.delete_message(some)))()
            self.assertEqual(self.links(), self.slow())
        self.assertFalse(db.link_messages())

    def test_an_older_database_answers_the_same_before_during_and_after_the_filling(self):
        seed.fill(db._conn, 1200)
        self.as_before()
        db._conn.execute("INSERT INTO messages (ts, source, role, text, meta) VALUES (1, 'voice', 'user', 'broken', '{no')")
        db._conn.commit()
        for _ in range(2):
            db.init(self.path)

        busy = max(self.slow().items(), key=lambda each: len(each[1]))[0]

        def answers():
            return (db.thread_counts(), [m["id"] for m in db.thread_messages(busy)],
                    [m["id"] for m in db.find_messages(["lamp"], main_sources=("voice",), thread=busy)])
        want = answers()
        steps = 1
        while db.link_messages(100):
            steps += 1
            self.assertEqual(answers(), want)
            if steps == 3:
                taken = db.thread_messages(busy)[-1]["id"]
                db.set_message_threads({taken: ["t-moved"]})
                db.add_message("voice", "user", "new lamp", {"threads": [busy]})
                want = answers()
        self.assertGreater(steps, 10)
        self.assertEqual(answers(), want)
        self.assertEqual(self.links(), self.slow())
        self.assertIn("message_threads", self.plan(lambda: db.thread_messages(busy)))
        self.assertNotIn("SCAN messages", self.plan(lambda: db.thread_messages(busy)))

    def test_odd_lists_of_threads_link_what_the_scan_finds(self):
        odd = ('{"threads": ["t1", "t1", "t2"]}', '{"threads": "[\\"t1\\"]"}', '{"threads": ["t1"]}', '{"threads": null}',
               '{"threads": [null, 3, "t1"]}', '{"threads": "t2"}', "{no", None, "[]")
        ids = [db.add_message("voice", "user", str(n), None) for n in range(2)]
        for one in odd:
            for other in odd:
                for meta in (one, other):
                    db._conn.execute("UPDATE messages SET meta = ? WHERE id = ?", (meta, ids[0]))
                    db._conn.commit()
                    scanned = {row[0] for row in db._conn.execute(
                        f"SELECT each.value FROM messages, {db._threads('messages')} each WHERE messages.id = ? AND each.value IS NOT NULL",
                        (ids[0],))}
                    self.assertEqual(set(self.links()), scanned, (one, other))
            before = self.links()
            fresh = db._conn.execute("INSERT INTO messages (ts, source, role, text, meta) VALUES (1, 'voice', 'user', 'x', ?)", (one,)).lastrowid
            db._conn.commit()
            db.delete_message(fresh)
            self.assertEqual(self.links(), before)

    def test_a_lost_part_is_made_and_filled_again(self):
        ids = [db.add_message("voice", "user", str(n), {"threads": ["t1"]}) for n in range(4)]
        for lost in ("TABLE message_threads", "TABLE message_threads_from", "TRIGGER messages_linked"):
            db._conn.execute(f"DROP {lost}")
            db._conn.commit()
            db._conn.close()
            db.init(self.path)
            self.assertEqual([m["id"] for m in db.thread_messages("t1")], ids)
            while db.link_messages(3):
                pass
            self.assertEqual(self.links(), {"t1": set(ids)})

    def test_opening_a_finished_database_writes_nothing(self):
        db.init(self.path)
        other = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(other.close)
        other.execute("BEGIN IMMEDIATE")
        begun = time.monotonic()
        db.init(self.path)
        self.assertLess(time.monotonic() - begun, 5)
        other.execute("ROLLBACK")

    def test_a_step_that_fails_leaves_nothing_behind(self):
        seed.fill(db._conn, 300)
        self.as_before()
        db.init(self.path)
        marker = "SELECT message FROM message_threads_from"
        before = db._conn.execute(marker).fetchone()[0]
        for write in ("UPDATE ON message_threads_from", "INSERT ON message_threads"):
            db._conn.execute(f"CREATE TEMP TRIGGER stop BEFORE {write} BEGIN SELECT RAISE(ABORT, 'full'); END")
            with self.assertRaises(sqlite3.Error):
                db.link_messages()
            self.assertFalse(db._conn.in_transaction)
            self.assertEqual((self.links(), db._conn.execute(marker).fetchone()[0]), ({}, before))
            db._conn.execute("DROP TRIGGER stop")

    def test_the_hub_fills_them_to_the_end(self):
        seed.fill(db._conn, 1200)
        self.as_before()
        db.init(self.path)
        with unittest.mock.patch.object(threads, "LINK_PAUSE_S", 0):
            asyncio.run(threads.link_all())
        self.assertFalse(db.link_messages())
        self.assertEqual(self.links(), self.slow())
        self.assertIn("threads.link_all()", inspect.getsource(server.on_startup))

    def test_a_page_of_a_thread_goes_back_in_time(self):
        ids = [db.add_message("voice", "user", str(n), {"threads": ["t1"]}) for n in range(9)]
        self.assertEqual([m["id"] for m in db.thread_messages("t1", limit=4)], ids[-4:])
        self.assertEqual([m["id"] for m in db.thread_messages("t1", before=ids[5], limit=4)], ids[1:5])


class TestReadConnections(Speed):
    def slow_read(self, started, release):
        """A read that stays open until release is set, the way a scan of a big table does."""
        with db._reading() as conn:
            rows = conn.execute("SELECT id FROM messages")
            rows.fetchone()
            started.set()
            release.wait(10)
            rows.close()

    def held(self):
        started, release = threading.Event(), threading.Event()
        reader = threading.Thread(target=self.slow_read, args=(started, release))
        reader.start()
        self.assertTrue(started.wait(5))
        self.addCleanup(reader.join, 10)
        self.addCleanup(release.set)
        return reader, release

    def test_a_long_read_blocks_neither_writes_nor_other_reads(self):
        before = [db.add_message("voice", "user", line, None) for line in ("Hello.", "Good evening.")]
        reader, _ = self.held()
        kept = db.add_message("voice", "user", "The lamp, please.", {"section": "diablo"})
        db.set_setting("lamp", "on")
        self.assertEqual(db.get_setting("lamp"), "on")
        self.assertEqual([m["id"] for m in db.history()], [kept, *reversed(before)])
        self.assertTrue(reader.is_alive())

    def test_a_write_is_read_back_at_once_from_every_thread(self):
        wrong = []

        def turns(name):
            for n in range(60):
                db.set_setting(name, str(n))
                if db.get_setting(name) != str(n):
                    wrong.append((name, n))
        workers = [threading.Thread(target=turns, args=(f"state.{i}",)) for i in range(8)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        self.assertEqual(wrong, [])
        self.assertLessEqual(len(db._reading._idle), db._reading.IDLE)

    def test_the_mirror_swaps_its_file_only_between_reads(self):
        db.add_message("voice", "user", "old", None)
        copy = str(Path(self.tmp.name) / "copy.db")
        db.snapshot_to(copy)
        db.add_message("voice", "user", "newer", None)
        reader, release = self.held()
        swap = threading.Thread(target=db.swap_in, args=(copy,))
        swap.start()
        swap.join(0.2)
        self.assertTrue(swap.is_alive())
        release.set()
        swap.join(10)
        self.assertFalse(swap.is_alive())
        self.assertEqual([m["text"] for m in db.history()], ["old"])

    def test_the_file_is_swapped_while_reads_keep_coming(self):
        for n in range(300):
            db.add_message("voice", "user", f"line {n}", None)
        copy = str(Path(self.tmp.name) / "copy.db")
        db.snapshot_to(copy)
        stop = threading.Event()

        def reading():
            while not stop.is_set():
                db.history(words=("nothing",))
        readers = [threading.Thread(target=reading) for _ in range(4)]
        for reader in readers:
            reader.start()
        self.addCleanup(lambda: [reader.join() for reader in readers])
        self.addCleanup(stop.set)
        swap = threading.Thread(target=db.swap_in, args=(copy,), daemon=True)
        swap.start()
        swap.join(10)
        self.assertFalse(swap.is_alive())
        db.set_setting("lamp", "on")
        self.assertEqual(db.get_setting("lamp"), "on")

    def test_a_card_and_another_change_to_its_message_are_both_kept(self):
        asked = {"kind": "question", "id": "q1", "text": "Which lamp?"}
        said = db.add_message("voice", "assistant", "Which lamp?", {"section": "diablo", "objects": [asked]})
        other = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(other.close)
        other.execute("BEGIN IMMEDIATE")
        other.execute("UPDATE messages SET meta = json_set(meta, '$.aloud', 'heard') WHERE id = ?", (said,))
        with unittest.mock.patch.object(questions, "public", lambda question: {**asked, "state": question["state"]}):
            card = threading.Thread(target=questions._patch_message, args=({"id": "q1", "message": said, "state": "answered"},))
            card.start()
            card.join(0.2)
            other.execute("COMMIT")
            card.join(10)
        meta = db.get_message(said)["meta"]
        self.assertEqual((meta["aloud"], meta["objects"][0]["state"]), ("heard", "answered"))

    def test_a_path_put_back_by_hand_reads_its_own_file(self):
        db.set_setting("who", "first")
        self.assertEqual(db.get_setting("who"), "first")
        before = db._conn, db._path
        db.init(str(Path(self.tmp.name) / "other.db"))
        db.set_setting("who", "other")
        self.assertEqual(db.get_setting("who"), "other")
        db._conn.close()
        db._conn, db._path = before
        self.assertEqual(db.get_setting("who"), "first")

    def test_a_read_connection_cannot_write_and_a_failed_one_is_let_go(self):
        with self.assertRaises(sqlite3.OperationalError):
            with db._reading() as conn:
                conn.execute("DELETE FROM settings")
        self.assertEqual(db._reading._idle, [])
        self.assertIsNone(db.get_setting("lamp"))


class TestSearchLetters(Speed):
    """A search finds the same with the index of letters, without it and while it fills."""

    WORDS = ("Straße", "STRASSE", "Kitchen", "kitchens", "lænestol", "LÆNESTOL", "a\"b", "it's", "x*y", "日本語です", "İstanbul",
             "\u212aelvin", "ab", "é", "e\u0301", "NEAR(a b)", "100%", "\U0001f600\U0001f600\U0001f600", "ﬁne", "nul\0nul")

    def setUp(self):
        super().setUp()
        self.addCleanup(grams.forget)
        dice = random.Random(5)
        for _ in range(700):
            db.add_message("phone", "user", " ".join(dice.sample(self.WORDS, 3)), None)

    def fill(self):
        while grams.step(db._reading):
            pass

    def same(self):
        asked = [(word,) for word in self.WORDS] + [("kitchen", "lænestol"), ("ab", "straße"), ("tche", "b"), ("nothing here",), ("",)]
        asked += [(word[1:4],) for word in self.WORDS] + [(word.upper(),) for word in self.WORDS]
        for words in asked:
            found = [[m["id"] for m in db.history(limit=2000, words=words)],
                     [m["id"] for m in db.history(limit=9, before=400, words=words)],
                     [m["id"] for m in db.history(limit=9, after=300, words=words)],
                     [m["id"] for m in db.find_messages(words, 2000, db.MAIN_SOURCES)]]
            with unittest.mock.patch.object(grams, "near", lambda words: None):
                scanned = [[m["id"] for m in db.history(limit=2000, words=words)],
                           [m["id"] for m in db.history(limit=9, before=400, words=words)],
                           [m["id"] for m in db.history(limit=9, after=300, words=words)],
                           [m["id"] for m in db.find_messages(words, 2000, db.MAIN_SOURCES)]]
            self.assertEqual(found, scanned, words)

    def test_the_same_lines_are_found(self):
        self.same()
        grams.step(db._reading)
        self.same()
        self.fill()
        self.assertIsNotNone(grams.near(["kitchen"]))
        self.same()

    def test_a_line_said_changed_or_removed_since_counts_at_once(self):
        self.fill()
        db.add_message("phone", "user", "a zeppelin over the kitchen", None)
        with db._lock:
            db._conn.execute("UPDATE messages SET text = ? WHERE id = 5", ("the zeppelin landed",))
            db._conn.commit()
        self.assertEqual([m["id"] for m in db.history(words=("zeppelin",))], [701, 5])
        self.same()
        self.fill()
        self.assertEqual([m["id"] for m in db.history(words=("zeppelin",))], [701, 5])
        db.delete_message(5)
        self.assertEqual([m["id"] for m in db.history(words=("zeppelin",))], [701])
        self.same()

    def test_a_replay_that_fails_stores_nothing(self):
        db.start_messages_at(900)
        db.add_message("phone", "user", "after the gap", None)
        self.fill()
        line = {"id": 800, "ts": 5.0, "source": "phone", "role": "user", "text": "a zeppelin", "meta": None}
        with self.assertRaises(KeyError):
            db.replay([line, {"id": 801}], [])
        db.set_setting("lamp", "on")
        self.assertIsNone(db.get_message(800))
        db.replay([line], [])
        self.assertEqual([m["id"] for m in db.history(words=("zeppelin",))], [800])

    def test_it_helps_only_once_it_has_read_everything(self):
        with unittest.mock.patch.object(grams, "STEP", 300):
            self.assertTrue(grams.step(db._reading))
            self.assertIsNone(grams.near(["kitchen"]))
            self.fill()
            self.assertIsNotNone(grams.near(["kitchen"]))

    def test_a_word_in_too_many_messages_is_left_to_the_scan_and_a_long_one_is_quick(self):
        self.fill()
        with unittest.mock.patch.object(grams, "MOST", 50):
            self.assertIsNone(grams.near(["kitchen"]))
            self.same()
        begun = time.monotonic()
        self.assertEqual(grams.near(["".join(chr(200 + n % 20000) for n in range(60000))])[0], "[]")
        self.assertLess(time.monotonic() - begun, 1)
        long = "".join(chr(97 + n * n % 26) + chr(97 + n % 25) for n in range(400))
        db.add_message("phone", "user", f"x{long}y", None)
        self.assertEqual([m["id"] for m in db.history(words=(long,))], [701])

    def test_the_file_put_in_its_place_is_read_anew(self):
        copy = self.path + ".copy"
        db.snapshot_to(copy)
        with contextlib.closing(sqlite3.connect(copy)) as other:
            other.execute("DROP TRIGGER messages_text_kept")
            other.execute("UPDATE messages SET text = 'a zeppelin' WHERE id = 7")
            other.commit()
        self.fill()
        db.swap_in(copy)
        self.assertEqual([m["id"] for m in db.history(words=("zeppelin",))], [7])

    def test_a_replayed_line_below_the_newest_is_found(self):
        db.start_messages_at(900)
        db.add_message("phone", "user", "after the gap", None)
        self.fill()
        db.replay([{"id": 800, "ts": 5.0, "source": "phone", "role": "user", "text": "a zeppelin from the standby", "meta": None}], [])
        self.assertEqual([m["id"] for m in db.history(words=("zeppelin",))], [800])
        self.fill()
        self.assertEqual([m["id"] for m in db.history(words=("zeppelin",))], [800])

    def test_another_database_starts_it_over(self):
        self.fill()
        db.init(self.path + ".other")
        self.addCleanup(db.init, self.path)
        self.assertIsNone(grams.near(["kitchen"]))
        self.assertEqual(db.history(words=("kitchen",)), [])

    def test_a_step_begun_on_the_old_database_is_dropped(self):
        @contextlib.contextmanager
        def swapped():
            with db._reading() as conn:
                yield conn
            grams.forget()

        self.assertTrue(grams.step(swapped))
        self.assertIsNone(grams.near(["kitchen"]))

    def test_a_sqlite_without_it_scans(self):
        with unittest.mock.patch.object(grams, "_made", side_effect=sqlite3.OperationalError("no such tokenizer")), \
                self.assertLogs(grams.logger, "ERROR"):
            asyncio.run(grams.run(db._reading))
        self.assertIsNone(grams.near(["kitchen"]))
        self.same()


class TestUsageDays(Speed):
    """The sums kept per day add up to what one query over every call gives."""

    COLUMNS = (
        "COUNT(*) AS calls, SUM(units) AS units, SUM(tokens_in) + SUM(tokens_out) AS tokens, SUM(cost) AS cost,"
        " SUM(ok = 1 AND cost IS NULL) AS unpriced"
    )

    def setUp(self):
        super().setUp()
        self.dice = random.Random(916)
        self.midnight = datetime.datetime.combine(datetime.date.today(), datetime.time()).timestamp()
        for _ in range(600):
            self.call(self.midnight + self.dice.uniform(-20, 0.4) * 86400)
        for edge in (-3 * 86400, -3 * 86400 - 0.001, 0, -0.001):
            self.call(self.midnight + edge)

    def call(self, ts, conn=None):
        dice = self.dice
        row = (ts, dice.choice(("groq", "fish", "claude")), dice.choice(("a", "b", "", None)), "tokens", dice.randrange(9) / 2,
               dice.randrange(50), dice.randrange(50), dice.choice((None, 0.25, 0.5)), "desk", dice.randrange(2))
        if conn is None:
            return db.add_usage(*row)
        conn.execute("INSERT INTO usage_calls (ts, service, model, unit, units, tokens_in, tokens_out, cost, origin, ok)"
                     " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", row)
        conn.commit()

    def asked(self, query, *args):
        return [dict(row) for row in db._conn.execute(query, args)]

    def same(self):
        for since in (0, self.midnight - 25 * 86400, self.midnight - 3 * 86400, self.midnight - 5.3 * 86400, self.midnight, self.midnight + 9e6):
            for until in (None, self.midnight, self.midnight - 86400 * 2.5, self.midnight + 100, self.midnight - 40 * 86400):
                rows = self.asked(
                    "SELECT service, COUNT(*) AS calls, SUM(units) AS units, SUM(tokens_in) AS tokens_in,"
                    " SUM(tokens_out) AS tokens_out, SUM(cost) AS cost, COUNT(cost) AS priced, SUM(1 - ok) AS failed,"
                    " SUM(units * ok) AS units_ok, SUM(ok = 1 AND cost IS NULL) AS unpriced,"
                    " MAX(CASE WHEN ok = 1 AND cost IS NULL THEN ts END) AS unpriced_at"
                    " FROM usage_calls WHERE ts >= ? AND ts < ? GROUP BY service", since, 1e12 if until is None else until)
                self.assertEqual(db.usage_totals(since, until), {row["service"]: row for row in rows}, (since, until))
            self.assertEqual(db.usage_days(since), self.asked(
                f"SELECT service, date(ts, 'unixepoch', 'localtime') AS day, {self.COLUMNS}"
                " FROM usage_calls WHERE ts >= ? GROUP BY service, day ORDER BY day, service", since))
            self.assertEqual(db.usage_models(since), self.asked(
                f"SELECT service, model, {self.COLUMNS}"
                " FROM usage_calls WHERE ts >= ? GROUP BY service, model ORDER BY calls DESC, service, model", since))

    def test_they_match_the_whole_log(self):
        self.same()
        self.same()

    def test_no_calls_at_all_is_nothing(self):
        db.prune_usage(self.midnight + 86400)
        self.assertEqual((db.usage_totals(0), db.usage_days(0), db.usage_models(0)), ({}, [], []))
        self.call(self.midnight - 86400)
        self.same()

    def test_a_call_logged_late_counts_on_its_day(self):
        self.same()
        self.call(self.midnight - 4.5 * 86400)
        self.same()
        other = sqlite3.connect(self.path)
        self.addCleanup(other.close)
        self.call(self.midnight - 1, other)
        self.same()

    def test_pruned_calls_are_gone(self):
        self.same()
        db.prune_usage(self.midnight - 6.5 * 86400)
        self.same()

    def test_calls_another_process_pruned_are_gone(self):
        self.same()
        other = sqlite3.connect(self.path)
        self.addCleanup(other.close)
        other.execute("DELETE FROM usage_calls WHERE ts < ?", (self.midnight - 6.5 * 86400,))
        other.commit()
        self.same()

    def test_a_database_put_in_place_is_read_anew(self):
        kept = self.path + ".kept"
        db.snapshot_to(kept)
        with sqlite3.connect(kept) as other:
            other.execute("UPDATE usage_calls SET units = units + 1, cost = 3")
        other.close()
        self.same()
        db.swap_in(kept)
        self.same()

    def test_a_time_beyond_the_last_call_is_nothing(self):
        for since in (time.time() + 1e6, time.time() * 1000):
            self.assertEqual((db.usage_totals(since), db.usage_days(since), db.usage_models(since)), ({}, [], []))

    def test_a_call_with_a_wrong_clock_does_not_read_every_day_between(self):
        self.call(86400 * 3.5)
        self.call(self.midnight + 86400 * 20000)
        self.same()
        asked = []
        with db._reading() as conn:
            conn.set_trace_callback(asked.append)
        self.addCleanup(conn.set_trace_callback, None)
        db.usage_totals(0)
        self.assertLess(len(asked), 30)

    def test_a_past_day_is_read_once(self):
        db.usage_totals(0)
        summed = []
        real = usagedays._sums
        usagedays._sums = lambda conn, start, end: summed.append(start) or real(conn, start, end)
        self.addCleanup(setattr, usagedays, "_sums", real)
        db.usage_days(self.midnight - 10 * 86400)
        db.usage_models(0)
        self.assertTrue(all(start >= self.midnight for start in summed), summed)


if __name__ == "__main__":
    unittest.main()
