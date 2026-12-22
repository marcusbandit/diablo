"""The index of letters behind the search (hub/grams.py)."""
import asyncio
import contextlib
import random
import sqlite3
import sys
import time
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import db, grams
from tests.test_db_speed import Speed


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


if __name__ == "__main__":
    unittest.main()
