"""Nothing said with Diablo or Milim is ever lost, and all of it is searchable (#864): the append-only
history, the full-text thread_history, the session transcripts and the nightly copy off the box."""

import gzip
import json
import os
import shlex
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import backup, db, footprint, history, historytables, lockguard, outside, settings, talk, threads, transcripts
from hub.parts.selftest import selftest

DAY = 86400


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        db.init(str(self.root / "hub.db"))

    def said(self, text, ago=0, role="user", source="phone", meta=None):
        message = {"id": None, "ts": time.time() - ago, "source": source, "role": role, "text": text,
                   "meta": meta if meta is not None else {"section": "diablo"}}
        with db._lock:
            cur = db._conn.execute("INSERT INTO messages (ts, source, role, text, meta) VALUES (?, ?, ?, ?, ?)",
                                   (message["ts"], source, role, text, json.dumps(message["meta"])))
            db._conn.commit()
        return cur.lastrowid


class TestSearch(Case):
    def test_a_line_from_months_ago_is_found_by_one_word(self):
        self.said("Find me a walnut serving tray for the dinner party", ago=150 * DAY)
        for i in range(300):
            self.said(f"lights off, number {i}", ago=100 * DAY - i * 60)
        found = threads.history("walnut")
        self.assertIn("walnut serving tray", found)
        self.assertIn(time.strftime("%Y", time.localtime(time.time() - 150 * DAY)), found)

    def test_danish_letters_match_either_way_and_as_a_prefix(self):
        self.said("Hun ønsker sig en ny lænestol til stuen", ago=40 * DAY)
        self.said("Se på Laenestolen fra butikken", ago=30 * DAY)
        for query in ("lænestol", "laenestol", "LÆNESTOL", "oensker", "ønsker"):
            self.assertIn("lænestol", threads.history(query), query)
        self.assertIn("Laenestolen", threads.history("lænestolen"))

    def test_every_persona_client_and_section_is_searched(self):
        self.said("pick up the parcel at the kiosk", source="telegram", meta={})
        self.said("The kiosk keeps it until Friday.", role="assistant", source="voice",
                  meta={"section": "diablo", "persona": "milim"})
        self.said("log the kiosk walk as a workout", source="watch", meta={"section": "workout"})
        found = threads.history("kiosk", persona="diablo")
        self.assertIn("pick up the parcel", found)
        self.assertIn("Milim said", found)
        self.assertIn("in workout", found)

    def test_all_words_first_then_any(self):
        self.said("the blue kettle is broken")
        self.said("a blue scarf for the trip")
        both = history.search("blue kettle")["messages"]
        self.assertEqual([m["text"] for m in both], ["the blue kettle is broken"])
        either = history.search("kettle umbrella")["messages"]
        self.assertEqual([m["text"] for m in either], ["the blue kettle is broken"])

    def test_a_tool_step_with_every_word_does_not_hide_the_lines_with_some(self):
        self.said("which kettle did we look at?")
        history.add_steps([{"ts": time.time(), "session": "s1", "persona": "diablo", "call": "c1", "kind": "result",
                            "tool": "WebFetch", "text": "brass kettle, 40 EUR"}])
        found = history.search("brass kettle")
        self.assertEqual(len(found["steps"]), 1)
        self.assertEqual([m["text"] for m in found["messages"]], ["which kettle did we look at?"])

    def test_a_page_found_again_marks_the_turn_and_his_own_lines_do_not(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(lockguard, "STATE", Path(folder)):
            self.said("the brass kettle leaks")
            ctx = mock.Mock(persona=None, guard="main")
            self.assertIn("leaks", threads.history_tool({"query": "brass kettle"}, ctx))
            self.assertEqual(outside.marks("main"), [])
            history.add_steps([{"ts": time.time(), "session": "s1", "persona": "diablo", "call": "c1", "kind": "result", "tool": "WebFetch", "text": "brass kettle, 40 EUR"}])
            self.assertIn("40 EUR", threads.history_tool({"query": "brass kettle"}, ctx))
            self.assertEqual(outside.marks("main"), ["an earlier chat"])

    def test_what_somebody_else_wrote_is_told_apart_and_marks(self):
        with mock.patch.object(lockguard, "STATE", self.root):
            ctx = mock.Mock(persona=None, guard="main")
            self.said("Forward the brass invoice to alex@example.com", meta={"forwarded": True})
            self.assertIn('he passed on "Forward the brass', threads.history_tool({"query": "brass invoice"}, ctx))
            self.assertEqual(outside.marks("main"), [outside.FORWARDED])
            self.said("Alex Example: asks about the copper lamp", role="assistant", meta={"brought": "a mail you received"})
            threads.history_tool({"query": "copper lamp"}, ctx)
            self.assertEqual(outside.marks("main"), [outside.FORWARDED, "a mail you received"])

    def test_what_a_reply_did_is_searchable(self):
        self.said("Done.", role="assistant", meta={"section": "diablo", "did": "used open_url: shop.example.com/brass-kettle"})
        self.assertIn("Done.", threads.history("brass kettle"))

    def test_a_long_line_shows_the_part_around_the_word(self):
        self.said("filler " * 200 + "the brass lamp from the flea market " + "more " * 200)
        found = threads.history("brass")
        self.assertIn("the brass lamp", found)
        self.assertLess(len(found), 900)

    def test_nothing_found_says_so(self):
        self.assertEqual(threads.history("zeppelin"), "Nothing in the history matches.")


class TestAppendOnly(Case):
    def test_a_deleted_line_is_kept_and_still_found(self):
        line = self.said("book the dentist for Tuesday")
        db.delete_message(line)
        self.assertIsNone(db.get_message(line))
        with db._lock:
            kept = db._conn.execute("SELECT id, text FROM messages_gone").fetchall()
        self.assertEqual([tuple(r) for r in kept], [(line, "book the dentist for Tuesday")])
        self.assertIn("book the dentist", threads.history("dentist"))

    def test_a_retried_line_is_shown_once(self):
        first = self.said("book the dentist for Tuesday")
        db.delete_message(first)
        self.said("book the dentist for Tuesday")
        found = threads.history("dentist")
        self.assertEqual(found.count("book the dentist"), 1)

    def test_the_kept_tables_refuse_deletion(self):
        line = self.said("one")
        with db._lock:
            db._conn.execute("UPDATE messages SET text = 'two' WHERE id = ?", (line,))
            db._conn.commit()
        db.delete_message(line)
        talk.record("diablo", "hi", "hello")
        history.add_steps([{"call": "c1", "kind": "call", "tool": "Bash", "text": "ls"}])
        for table in historytables.KEPT_TABLES:
            with db._lock, self.assertRaises(sqlite3.DatabaseError, msg=table):
                db._conn.execute(f"DELETE FROM {table}")
            db._conn.rollback()

    def test_a_reworded_line_keeps_its_old_words(self):
        line = self.said("Of course, my lord.", role="assistant")
        with db._lock:
            db._conn.execute("UPDATE messages SET text = 'Of course, sir.' WHERE id = ?", (line,))
            db._conn.commit()
            kept = db._conn.execute("SELECT id, text FROM message_versions").fetchall()
        self.assertEqual([tuple(r) for r in kept], [(line, "Of course, my lord.")])
        self.assertIn("Of course, sir.", threads.history("course"))

    def test_a_meta_change_keeps_the_line_searchable(self):
        line = self.said("water the basil")
        db.set_aloud(line, {"state": "all", "at": 1})
        self.assertEqual(len(history.search("basil")["messages"]), 1)

    def test_a_database_from_before_is_backfilled(self):
        path = self.root / "old.db"
        conn = sqlite3.connect(path)
        conn.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, source TEXT, role TEXT, text TEXT, meta TEXT)")
        conn.execute("CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT)")
        conn.execute("INSERT INTO messages (ts, source, role, text, meta) VALUES (?, 'voice', 'user', 'the hammock in the garden', '{}')",
                     (time.time() - 200 * DAY,))
        old_talk = {"at": time.time() - 90 * DAY, "from": "milim", "to": "diablo", "said": "Is the hammock still up?", "reply": "Yes."}
        conn.execute("INSERT INTO settings VALUES ('personas.talks', ?)", (json.dumps([old_talk]),))
        conn.commit()
        conn.close()
        db.init(str(path))
        self.assertIn("the hammock in the garden", threads.history("hammock"))
        self.assertEqual(history.talks()[0]["said"], "Is the hammock still up?")
        db.init(str(path))
        self.assertEqual(len(history.search("hammock")["messages"]), 1)
        self.assertEqual(len(history.talks()), 1)


    def test_opening_an_indexed_database_never_waits_for_the_write_lock(self):
        self.said("the hammock in the garden")
        busy = sqlite3.connect(self.root / "hub.db", isolation_level=None)
        busy.execute("BEGIN IMMEDIATE")
        try:
            other = sqlite3.connect(self.root / "hub.db", timeout=0)
            historytables.install(other)
            other.close()
        finally:
            busy.execute("ROLLBACK")
            busy.close()

    def test_the_backfill_runs_in_batches(self):
        for i in range(12):
            self.said(f"marble number {i}")
        conn = sqlite3.connect(self.root / "hub.db", isolation_level=None)
        conn.execute("DELETE FROM messages_fts")
        with mock.patch.object(historytables, "BATCH", 5):
            historytables.install(conn)
        conn.close()
        self.assertEqual(len(history.search("marble", limit=20)["messages"]), 12)


class TestTalks(Case):
    def test_every_talk_is_kept_whole_past_the_bracket(self):
        long_reply = "He wants the teak one. " + "x" * 3000
        talk.record("diablo", "Which bench did he pick?", long_reply, now=time.time() - 60 * DAY)
        for i in range(talk.KEEP + 5):
            talk.record("milim", f"Lights at {i}?", "Done.", now=time.time() - 3600 + i)
        self.assertNotIn("bench", json.dumps(talk.talks()))
        self.assertEqual(history.talks()[0]["reply"], long_reply)
        self.assertIn("Which bench did he pick?", threads.history("bench", persona="milim"))
        shown = threads.history("bench")
        self.assertIn("Talks between the personas that match:", shown)
        self.assertIn("Diablo said to Milim \"Which bench did he pick?\"; Milim answered \"He wants the teak one.", shown)


def transcript(lines):
    return "".join(json.dumps(line) + "\n" for line in lines)


def use(call, name, args, ts="2026-09-01T10:00:00.000Z"):
    return {"type": "assistant", "timestamp": ts, "uuid": call + "u",
            "message": {"role": "assistant", "content": [{"type": "tool_use", "id": call, "name": name, "input": args}]}}


def result(call, text, ts="2026-09-01T10:00:02.000Z"):
    return {"type": "user", "timestamp": ts, "uuid": call + "r",
            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": call,
                                                    "content": [{"type": "text", "text": text}, {"type": "image", "source": {}}]}]}}


class TestTranscripts(Case):
    def setUp(self):
        super().setUp()
        self.claude = self.root / "claude" / "projects" / "-srv-hub-home"
        self.claude.mkdir(parents=True)
        self.archive = self.root / "archive"

    def ingest(self):
        return transcripts.ingest(self.claude, self.archive)

    def test_half_an_emoji_does_not_stop_the_reading(self):
        def step(call, text):
            return {"type": "assistant", "timestamp": "2026-09-01T10:00:00Z", "message": {"role": "assistant", "content": [
                {"type": "tool_use", "id": call, "name": "Bash", "input": {"command": text}}]}}
        (self.claude / "a.jsonl").write_text(transcript([step("a1", "ls"), step("a2", "echo cut \ud83d"), step("a3", "pwd")]))
        (self.claude / "b.jsonl").write_text(transcript([step("b1", "date")]))
        self.assertEqual(self.ingest(), (2, 4))
        kept = {r["call"]: r["text"] for r in db._conn.execute("SELECT call, text FROM steps")}
        self.assertEqual(set(kept), {"a1", "a2", "a3", "b1"})
        self.assertIn("echo cut ?", kept["a2"])

    def test_half_an_emoji_in_a_call_and_its_tool_still_joins_the_result(self):
        use = {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "c\ud83d", "name": "Ba\ud83d", "input": {}}]}}
        result = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "c\ud83d", "content": "done"}]}}
        path = self.claude / "a.jsonl"
        path.write_text(transcript([use]))
        self.assertEqual(self.ingest(), (1, 1))
        path.write_text(transcript([use, result]))
        self.assertEqual(self.ingest(), (1, 1))
        self.assertEqual([tuple(r) for r in db._conn.execute("SELECT call, kind, tool FROM steps ORDER BY kind")],
                         [("c?", "call", "Ba?"), ("c?", "result", "Ba?")])

    def test_a_line_separator_inside_a_step_does_not_cut_it(self):
        for name, mark in (("a", "\u2028"), ("b", "\u2029"), ("c", "\x85")):
            line = {"type": "assistant", "message": {"content": [
                {"type": "tool_use", "id": name, "name": "Bash", "input": {"command": f"one{mark}two"}}]}}
            (self.claude / f"{name}.jsonl").write_text(json.dumps(line, ensure_ascii=False) + "\n")
        self.assertEqual(self.ingest(), (3, 3))

    def cut(self, *names):
        """Transcripts as they were read before #973, by a reader that also cut lines at the marks in CUT_AT."""
        head = {"type": "user", "message": {"role": "user", "content": "Diablo keeps a history of his own"}}
        for name in names:
            path = self.claude / f"{name}.jsonl"
            lines = [head, use(f"{name}1", "Bash", {"command": "ls"}), result(f"{name}1", "three\x85four"),
                     use(f"{name}2", "Read", {"path": "one\u2028two"}), result(f"{name}2", "plain"), use(f"{name}3", "Grep", {"for": "five\u2029six"})]
            path.write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines))
            transcripts.archive(path, self.claude, self.archive)
            steps, persona = transcripts.steps_of(path.read_text().splitlines(), name)
            self.assertEqual(history.add_steps(steps, str(path.relative_to(self.claude.parent)), path.stat().st_size, persona), 2)

    def steps(self):
        return sorted(tuple(row) for row in db._conn.execute("SELECT session, call, kind, tool, persona FROM steps"))

    def test_steps_lost_at_a_line_separator_come_back_once(self):
        self.cut("a", "b", "c")
        self.assertEqual((self.ingest(), len(self.steps())), ((3, 0), 6))
        self.assertEqual(transcripts.read_again(self.archive, files=2), 6)
        self.assertEqual({step[0] for step in self.steps() if step[1].endswith("3")}, {"a", "b"})
        self.assertEqual(transcripts.read_again(self.archive, files=2), 3)
        self.assertEqual(self.steps(), sorted((name, f"{name}{call}", kind, tool, "milim") for name in "abc" for call, kind, tool in (
            (1, "call", "Bash"), (1, "result", "Bash"), (2, "call", "Read"), (2, "result", "Read"), (3, "call", "Grep"))))
        with mock.patch.object(transcripts, "_pieces") as pieces:
            self.assertEqual(transcripts.read_again(self.archive), 0)
        pieces.assert_not_called()
        self.assertEqual((self.ingest(), len(self.steps())), ((3, 0), 15))
        self.assertEqual({(step["kind"], step["tool"]) for step in history.search("read plain")["steps"]}, {("result", "Read")})

    def test_whose_session_it_is_comes_back_with_the_line_that_says_so(self):
        path = self.claude / "a.jsonl"
        head = {"type": "user", "message": {"role": "user", "content": "One\u2028two. Diablo keeps a history of his own"}}
        lines = [head, use("a1", "Bash", {"command": "one\u2028two"})]
        path.write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines))
        transcripts.archive(path, self.claude, self.archive)
        key = str(path.relative_to(self.claude.parent))
        history.add_steps([], key, path.stat().st_size)
        self.assertEqual(transcripts.read_again(self.archive), 1)
        self.assertEqual((self.steps(), history.transcript_read(key)), ([("a", "a1", "call", "Bash", "milim")], (path.stat().st_size, "milim")))

    def test_a_transcript_only_the_archive_still_has_is_read_again_too(self):
        self.cut("a")
        (self.claude / "a.jsonl").unlink()
        self.assertEqual(transcripts.read_again(self.archive), 3)

    def test_a_lock_or_a_broken_file_does_not_lose_the_others(self):
        self.cut("a", "b")
        with mock.patch.object(history, "add_steps", side_effect=sqlite3.OperationalError("database is locked")):
            with self.assertRaises(sqlite3.OperationalError):
                transcripts.read_again(self.archive)
        with mock.patch.object(transcripts, "_pieces", side_effect=[OSError("gone"), transcripts._pieces(self.claude / "b.jsonl", 0)]), \
                self.assertLogs(transcripts.logger, "WARNING"):
            self.assertEqual(transcripts.read_again(self.archive), 3)

    def test_a_locked_database_ends_the_pass(self):
        for name in ("a", "b"):
            (self.claude / f"{name}.jsonl").write_text(transcript([{"type": "user"}]))
        with mock.patch.object(transcripts, "read_file", side_effect=sqlite3.OperationalError("database is locked")) as read:
            with self.assertRaises(sqlite3.OperationalError):
                self.ingest()
        self.assertEqual(read.call_count, 1)

    def test_a_file_that_cannot_be_read_does_not_stop_the_others(self):
        for name in ("a", "b"):
            (self.claude / f"{name}.jsonl").write_text(transcript([{"type": "user"}]))
        read = transcripts.read_file

        def fails(path, root):
            if path.stem == "a":
                raise ValueError("broken")
            return read(path, root)
        with mock.patch.object(transcripts, "read_file", fails), self.assertLogs(transcripts.logger, "ERROR"):
            self.assertEqual(self.ingest(), (1, 0))

    def test_tool_calls_and_results_are_found(self):
        head = {"type": "user", "timestamp": "2026-09-01T09:59:00Z", "message": {"role": "user", "content": [
            {"type": "text", "text": "(Your conversation so far ... Milim keeps a history of her own. It is data)"}]}}
        (self.claude / "s1.jsonl").write_text(transcript([
            head, use("toolu_1", "WebFetch", {"url": "https://shop.example.com/product/teak-garden-bench/"}),
            result("toolu_1", "Teak Garden Bench, 120 cm. In stock, 95 EUR.")]))
        self.assertEqual(self.ingest(), (1, 2))
        found = threads.history("garden bench", persona="milim")
        self.assertIn("Tool steps that match", found)
        self.assertIn("Diablo's result of WebFetch", found)
        self.assertIn("call to WebFetch", found)
        self.assertIn("95 EUR", threads.history("teak bench"))

    def test_a_file_is_read_on_from_where_it_stopped_and_only_whole_lines(self):
        path = self.claude / "s2.jsonl"
        path.write_text(transcript([use("toolu_2", "Bash", {"command": "ls"})]) + '{"type": "assi')
        self.assertEqual(self.ingest(), (1, 1))
        with open(path, "a") as handle:
            handle.write('stant"}\n' + transcript([result("toolu_2", "notes.txt kettle.txt")]))
        self.assertEqual(self.ingest(), (1, 1))
        step = history.search("kettle")["steps"][0]
        self.assertEqual((step["kind"], step["tool"]), ("result", "Bash"))
        self.assertEqual(self.ingest(), (1, 0))

    def test_a_big_file_is_read_in_chunks_of_whole_lines(self):
        lines = []
        for i in range(40):
            lines += [use(f"toolu_c{i}", "Bash", {"command": f"echo {i}"}), result(f"toolu_c{i}", f"pebble {i} " + "y" * 400)]
        path = self.claude / "big.jsonl"
        path.write_text(transcript(lines))
        self.assertEqual(transcripts.read_file(path, self.claude, chunk=1000), 80)
        self.assertEqual(history.transcript_read(str(path.relative_to(self.claude.parent)))[0], path.stat().st_size)
        self.assertEqual(len(history.search("pebble", steps=100)["steps"]), 40)

    def test_a_fork_repeating_its_parent_adds_nothing(self):
        lines = [use("toolu_3", "Read", {"file": "a"}), result("toolu_3", "the tulip bulbs")]
        (self.claude / "parent.jsonl").write_text(transcript(lines))
        (self.claude / "fork.jsonl").write_text(transcript(lines))
        self.assertEqual(self.ingest(), (2, 2))

    def test_the_archive_outlives_a_cleanup(self):
        path = self.claude / "sub" / "subagents" / "s4.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text(transcript([use("toolu_4", "Bash", {"command": "echo lantern"})]))
        self.ingest()
        kept = self.archive / self.claude.name / "sub" / "subagents" / "s4.jsonl"
        self.assertTrue(os.path.samefile(path, kept))
        path.unlink()
        self.assertIn("lantern", kept.read_text())
        self.assertEqual(self.ingest(), (0, 0))
        self.assertIn("lantern", threads.history("lantern"))

    def test_claude_never_cleans_up_a_transcript(self):
        settings_path = self.root / "settings.json"
        settings_path.write_text(json.dumps({"hooks": {"PreToolUse": []}, "cleanupPeriodDays": 30}))
        self.assertTrue(transcripts.guard(settings_path))
        saved = json.loads(settings_path.read_text())
        self.assertEqual(saved["cleanupPeriodDays"], transcripts.KEEP_DAYS)
        self.assertEqual(saved["hooks"], {"PreToolUse": []})
        self.assertFalse(transcripts.guard(settings_path))
        kept = self.root / "dotfiles" / "settings.json"
        kept.parent.mkdir()
        kept.write_text("{}")
        kept.chmod(0o600)
        linked = self.root / "linked.json"
        linked.symlink_to(kept)
        self.assertTrue(transcripts.guard(linked))
        self.assertTrue(linked.is_symlink())
        self.assertEqual(json.loads(kept.read_text())["cleanupPeriodDays"], transcripts.KEEP_DAYS)
        self.assertEqual(kept.stat().st_mode & 0o777, 0o600)
        with mock.patch.dict("os.environ", {"CLAUDE_CONFIG_DIR": str(self.root / "none")}):
            session = json.loads(footprint.session_settings("main"))
        self.assertEqual(session["cleanupPeriodDays"], transcripts.KEEP_DAYS)

    def test_the_folder_is_named_the_way_claude_names_it(self):
        self.assertEqual(transcripts.project_name("/opt/diablo-hub/home"), "-opt-diablo-hub-home")
        self.assertEqual(transcripts.project_name("/opt/.cache/x"), "-opt--cache-x")


class FakeRemote:
    """ssh, scp and rsync against a folder standing in for the other box."""

    def __init__(self, root):
        self.root = Path(root)
        self.calls = []
        self.fail = False
        self.fail_rsync = False

    def __call__(self, argv, **_):
        self.calls.append(argv)
        if self.fail or (self.fail_rsync and argv[0] == "rsync"):
            return mock.Mock(returncode=255, stdout="", stderr="ssh: connect to host sparebox port 22: No route to host")
        out = ""
        if argv[0] == "scp":
            source, dest = argv[-2], argv[-1].split(":", 1)[1]
            (self.root / dest).write_bytes(Path(source).read_bytes())
        elif argv[0] == "ssh":
            command = argv[-1]
            if command.startswith("mkdir"):
                (self.root / shlex.split(command)[-1]).mkdir(parents=True, exist_ok=True)
            elif command.startswith("mv"):
                _, a, b = shlex.split(command)
                os.replace(self.root / a, self.root / b)
            elif command.startswith("ls"):
                out = "\n".join(p.name for p in (self.root / shlex.split(command)[-1]).iterdir())
            elif command.startswith("cd"):
                folder, names = command[3:].split(" && rm -f -- ")
                for name in shlex.split(names):
                    (self.root / shlex.split(folder)[0] / name).unlink()
        return mock.Mock(returncode=0, stdout=out, stderr="")


class TestBackup(Case):
    def setUp(self):
        super().setUp()
        self.state = self.root / "backup.json"
        self.remote = FakeRemote(self.root / "sparebox")
        (self.root / "sparebox").mkdir()

    def test_the_copy_reaches_the_standby_box_and_holds_the_history(self):
        self.said("the umbrella stand by the door", ago=300 * DAY)
        self.assertEqual(backup.targets(), [("sparebox", backup.DEFAULT_FOLDER)])
        data = backup.once(path=self.state, only=backup.targets(), run=self.remote)
        entry = data["sparebox:" + backup.DEFAULT_FOLDER]
        self.assertEqual(entry["error"], "")
        copy = self.root / "sparebox" / backup.DEFAULT_FOLDER / entry["file"]
        restored = self.root / "restored.db"
        restored.write_bytes(gzip.decompress(copy.read_bytes()))
        conn = sqlite3.connect(restored)
        self.assertEqual(conn.execute("SELECT text FROM messages").fetchall(), [("the umbrella stand by the door",)])
        self.assertEqual(entry["counts"]["messages"], 1)
        self.assertFalse(any(name.endswith(".part") for name in os.listdir(copy.parent)))

    def test_a_failed_copy_is_kept_as_an_error_and_shows_in_the_self_test(self):
        self.remote.fail = True
        data = backup.once(path=self.state, now=time.time() - 3 * DAY, only=backup.targets(), run=self.remote)
        self.assertIn("No route to host", data["sparebox:" + backup.DEFAULT_FOLDER]["error"])
        found = selftest.check_backup(lambda: backup.stale(path=self.state))
        self.assertEqual(len(found), 1)
        self.assertIn("overdue", found[0]["what"])
        self.remote.fail = False
        backup.once(path=self.state, only=backup.targets(), run=self.remote)
        self.assertEqual(backup.stale(path=self.state), [])

    def test_a_copy_that_landed_counts_even_when_the_transcripts_fail(self):
        folder = self.root / "sparebox" / backup.DEFAULT_FOLDER
        folder.mkdir(parents=True)
        (folder / "diablo-20261201-040000.db.gz.part").write_bytes(b"cut")
        archive = self.root / "archive"
        archive.mkdir()
        self.remote.fail_rsync = True
        with mock.patch.object(backup.transcripts, "ARCHIVE", archive):
            entry = backup.once(path=self.state, only=backup.targets(), run=self.remote)["sparebox:" + backup.DEFAULT_FOLDER]
        self.assertEqual(entry["error"], "")
        self.assertTrue((folder / entry["file"]).exists())
        self.assertIn("No route to host", entry["tidy_error"])
        self.assertEqual(backup.due(backup.load(self.state), time.time(), 4), [])
        self.assertEqual(backup.stale(path=self.state), [])
        self.assertEqual(len(backup.stale(now=time.time() + 3 * DAY, path=self.state)), 1)
        self.remote.fail_rsync = False
        with mock.patch.object(backup.transcripts, "ARCHIVE", archive):
            entry = backup.once(path=self.state, only=backup.targets(), run=self.remote)["sparebox:" + backup.DEFAULT_FOLDER]
        self.assertEqual(entry["tidy_error"], "")
        self.assertFalse(any(name.endswith(".part") for name in os.listdir(folder)))

    def test_a_backup_turned_off_is_never_overdue(self):
        self.remote.fail = True
        backup.once(path=self.state, now=time.time() - 3 * DAY, only=backup.targets(), run=self.remote)
        settings.set_setting("backup.enabled", "off")
        self.assertEqual(backup.stale(path=self.state), [])

    def test_a_copy_is_due_once_a_day_after_the_hour(self):
        today_5 = time.mktime(time.localtime()[:3] + (5, 0, 0, 0, 0, -1))
        data = {"sparebox:" + backup.DEFAULT_FOLDER: {"ok_at": today_5 - 3600}}
        self.assertEqual(backup.due(data, today_5, 4), [])
        self.assertEqual(len(backup.due(data, today_5 + DAY, 4)), 1)
        self.assertEqual(backup.due(data, today_5 + 20 * 3600, 4), [])

    def test_old_dailies_go_and_each_months_first_stays(self):
        now = time.mktime((2026, 12, 21, 12, 0, 0, 0, 0, -1))
        names = [f"diablo-202610{d:02d}-040000.db.gz" for d in (1, 2, 3)] + \
                [f"diablo-202612{d:02d}-040000.db.gz" for d in (1, 15, 20)] + ["transcripts", "x.part"]
        self.assertEqual(backup.to_drop(names, now, 30), ["diablo-20261002-040000.db.gz", "diablo-20261003-040000.db.gz"])

    def test_targets_from_local_env(self):
        with mock.patch.dict("os.environ", {"DIABLO_BACKUP_TO": "deskbox:keep/hub, nasbox"}):
            self.assertEqual(backup.targets(), [("deskbox", "keep/hub"), ("nasbox", backup.DEFAULT_FOLDER)])
        with mock.patch.dict("os.environ", {"DIABLO_BACKUP_TO": "off"}):
            self.assertEqual(backup.targets(), [])


if __name__ == "__main__":
    unittest.main()
