"""Artifacts keep every version, refuse an edit of an old one and survive a failover (#909, docs/artifacts.md)."""

import asyncio
import json
import os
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

from hub import agent, brains, db, devices, duty, events, files, lockguard, mcp_server, packs, parts, questions, server, streamer, tools, web
from hub.parts.artifacts import artifacts
from hub.parts.standby import standby
from hub.parts.artifacts import tool

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
CHART = {"type": "bar", "labels": ["a", "b"], "series": [{"name": "one", "values": [1, None]}]}


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = str(Path(self.tmp.name) / "diablo.db")
        db.init(self.path)
        self.config = {"hub_token": TOKEN}
        for module in (server, standby, duty, devices, mcp_server, tool):
            patch = mock.patch.object(module, "get_config", side_effect=lambda: self.config)
            patch.start()
            self.addCleanup(patch.stop)
        duty.now = standby._state = {"state": "mirror"}
        self.client = TestClient(server.app)
        self.said = []
        patch = mock.patch.object(events, "publish", side_effect=self.said.append)
        patch.start()
        self.addCleanup(patch.stop)

    def make(self, title="Packing list", content="# Packing\n\n- socks\n", kind="markdown", **more):
        return artifacts.create(kind, title, content, **more)

    def call(self, name, conv="main", turn="", **arguments):
        return tool.call(name, arguments, conv, turn, "diablo")


class TestVersions(Case):
    def test_an_edit_is_a_new_version_at_the_same_id(self):
        made = self.make()
        after = artifacts.update(made["id"], 1, edits=[{"find": "- socks", "replace": "- socks\n- a towel"}], note="a towel")
        self.assertEqual((after["id"], after["version"]), (made["id"], 2))
        found = artifacts.get(made["id"])
        self.assertIn("a towel", found["content"])
        self.assertEqual([(v["version"], v["note"]) for v in found["versions"]], [(2, "a towel"), (1, "")])
        self.assertEqual(artifacts.get(made["id"], 1)["content"], "# Packing\n\n- socks\n")

    def test_an_edit_based_on_an_old_version_is_refused(self):
        made = self.make()
        artifacts.update(made["id"], 1, content="two")
        with self.assertRaises(artifacts.ArtifactProblem) as refused:
            artifacts.update(made["id"], 1, content="three")
        self.assertEqual(refused.exception.status, 409)
        self.assertEqual(artifacts.get(made["id"])["content"], "two")
        self.assertTrue(self.call("artifact_update", id=made["id"], base_version=1, content="x").startswith("refused"))
        with self.assertRaises(artifacts.ArtifactProblem):
            artifacts.update(made["id"], None, content="three")

    def test_two_edits_of_one_version_at_once_leave_one_winner(self):
        made = self.make()
        results = []

        def edit(text):
            try:
                results.append(artifacts.update(made["id"], 1, content=text)["version"])
            except artifacts.ArtifactProblem as problem:
                results.append(problem.status)

        threads = [threading.Thread(target=edit, args=(f"text {i}",)) for i in range(6)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(sorted(results), [2] + [409] * 5)

    def test_an_edit_lands_only_where_it_is_clear(self):
        made = self.make(content="one two one")
        for edits in ([{"find": "one", "replace": "x"}], [{"find": "three", "replace": "x"}], [{"find": "", "replace": "x"}], [], ["x"],
                      [{"find": "two", "replace": "2"}, {"find": "two", "replace": "3"}]):
            with self.assertRaises(artifacts.ArtifactProblem):
                artifacts.update(made["id"], 1, edits=edits)
        self.assertEqual(artifacts.get(made["id"])["version"], 1)
        artifacts.update(made["id"], 1, edits=[{"find": "one", "replace": "x", "all": True}])
        self.assertEqual(artifacts.get(made["id"])["content"], "x two x")

    def test_the_same_content_again_makes_no_version(self):
        made = self.make(content="same")
        self.assertEqual(artifacts.update(made["id"], 1, content="same", title="New name")["version"], 1)
        self.assertEqual(artifacts.get(made["id"])["title"], "New name")

    def test_restoring_adds_the_old_one_as_the_newest(self):
        made = self.make(content="first")
        artifacts.update(made["id"], 1, content="second")
        self.assertEqual(artifacts.restore(made["id"], 1)["version"], 3)
        found = artifacts.get(made["id"])
        self.assertEqual((found["content"], found["versions"][0]["restored"]), ("first", 1))
        self.assertEqual(artifacts.get(made["id"], 2)["content"], "second")
        with self.assertRaises(artifacts.ArtifactProblem):
            artifacts.restore(made["id"], 9)

    def test_the_database_itself_refuses_to_lose_a_version(self):
        made = self.make()
        for sql in ("DELETE FROM artifacts", "DELETE FROM artifact_versions", "UPDATE artifact_versions SET content = ''"):
            with self.assertRaises(sqlite3.DatabaseError):
                with db._lock:
                    db._conn.execute(sql)
            db._conn.rollback()
        self.assertEqual(artifacts.get(made["id"])["content"], "# Packing\n\n- socks\n")

    def test_the_file_cleanup_does_not_know_them(self):
        made = self.make(now=1.0)
        store = Path(self.tmp.name) / "files"
        with mock.patch.dict("os.environ", {"DIABLO_HUB_FILES": str(store)}):
            files.save(b"x", "x.txt", "text/plain")
            files.prune(now=1e12)
        self.assertEqual(artifacts.get(made["id"])["version"], 1)

    def test_a_deleted_one_comes_back_whole(self):
        made = self.make()
        artifacts.update(made["id"], 1, content="two")
        artifacts.change(made["id"], deleted=True)
        self.assertEqual(artifacts.listing(), [])
        self.assertEqual([row["id"] for row in artifacts.listing(deleted=True)], [made["id"]])
        with self.assertRaises(artifacts.ArtifactProblem):
            artifacts.update(made["id"], 2, content="three")
        artifacts.change(made["id"], deleted=False)
        self.assertEqual(len(artifacts.get(made["id"])["versions"]), 2)

    def test_content_is_checked_for_its_kind(self):
        good = artifacts.create("chart", "Sales", CHART)
        self.assertEqual(json.loads(artifacts.get(good["id"])["content"]), CHART)
        for kind, content in (("chart", "{"), ("chart", {**CHART, "type": "radar"}), ("chart", {**CHART, "labels": ["a"]}),
                              ("chart", {**CHART, "series": [{"name": "x", "values": ["1", 2]}]}), ("chart", "[" * 100_000),
                              ("chart", '{"type":"bar","labels":["a"],"series":[{"values":[NaN]}]}'),
                              ("svg", "<p>no</p>"), ("html", ""), ("html", 4), ("music", "x"), ("html", "x" * (artifacts.LIMIT + 1))):
            with self.assertRaises(artifacts.ArtifactProblem, msg=(kind, str(content)[:40])):
                artifacts.create(kind, "Title", content)
        with self.assertRaises(artifacts.ArtifactProblem):
            artifacts.create("html", "  ", "<p>x</p>")


class TestListing(Case):
    def test_pinned_first_then_the_newest_change(self):
        old, new = self.make("Old", now=10.0), self.make("New", now=20.0)
        self.assertEqual([row["title"] for row in artifacts.listing()], ["New", "Old"])
        artifacts.change(old["id"], pinned=True, now=5.0)
        self.assertEqual([row["title"] for row in artifacts.listing()], ["Old", "New"])

    def test_a_mark_moves_none_and_a_new_version_does(self):
        old, new = self.make("Old", now=10.0), self.make("New", now=20.0)
        artifacts.change(old["id"], pinned=True, now=30.0)
        artifacts.change(old["id"], pinned=False, title="Older", now=40.0)
        self.assertEqual([(row["title"], row["written"]) for row in artifacts.listing()], [("New", 20.0), ("Older", 10.0)])
        artifacts.update(old["id"], 1, content="again", now=50.0)
        self.assertEqual([row["written"] for row in artifacts.listing()], [50.0, 20.0])
        for one, at in ((old, 70.0), (new, 60.0)):
            artifacts.change(one["id"], deleted=True, now=at)
        self.assertEqual([row["title"] for row in artifacts.listing(deleted=True)], ["Older", "New"])

    def test_one_kind_and_a_limit_that_says_so(self):
        for n in range(3):
            self.make(f"Page {n}", kind="markdown", now=10.0 + n)
        self.make("Code", kind="code", now=5.0)
        self.assertEqual([row["title"] for row in artifacts.listing(kind="code")], ["Code"])
        self.assertEqual([row["title"] for row in artifacts.listing(limit=2)], ["Page 2", "Page 1"])

    def test_every_word_must_be_in_the_title_or_the_newest_content(self):
        made = self.make("Læseliste", "Bøger om havet, 100%")
        for query in ("laeseliste", "BØGER læse", "100%", ""):
            self.assertEqual([row["id"] for row in artifacts.listing(query)], [made["id"]], query)
        for query in ("bjerge", "havet bjerge", "_"):
            self.assertEqual(artifacts.listing(query), [], query)
        artifacts.update(made["id"], 1, content="Bjerge")
        self.assertEqual(artifacts.listing("havet"), [])

    def test_a_snippet_is_words_and_never_markup(self):
        made = self.make("Page", "<head><title>t</title></head><style>p{}</style><!-- c --><p class='a'>Hello <b>you</b></p><script>1", kind="html")
        self.assertEqual(artifacts.listing()[0]["snippet"], "Hello you")
        self.assertEqual(artifacts.listing()[0]["id"], made["id"])
        for kind, content, said in (
            ("markdown", "# Plan\n\n- **Train** at [nine](https://example.com)\n\n| a | b |\n|---|---|\n", "Plan Train at nine a b"),
            ("table", 'Town,"Trains, a day",\nSometown,38,x\n', "Town, Trains, a day"),
            ("chart", json.dumps(CHART), ", ".join(one["name"] for one in CHART["series"]) if len(CHART["series"]) > 1 else ", ".join(CHART["labels"])),
        ):
            self.assertEqual(artifacts.snippet(kind, content), said)
        for cut in range(1, 80):
            artifacts.snippet("chart", json.dumps(CHART)[:cut])
            artifacts.snippet("table", 'a,"b\n' * cut)


class TestTools(Case):
    def test_the_brain_makes_changes_and_finds_one(self):
        said = self.call("artifact_create", kind="html", title="Dice", content="<button>Roll</button>")
        found = artifacts.listing()[0]
        self.assertIn(found["id"], said)
        self.assertIn("version 2", self.call("artifact_update", id=found["id"], base_version=1,
                                             edits=[{"find": "Roll", "replace": "Throw"}], note="another word"))
        self.assertIn("<button>Throw</button>", self.call("artifact_read", id=found["id"]))
        self.assertIn("older version 1", self.call("artifact_read", id=found["id"], version=1))
        self.assertIn("Dice", self.call("artifact_find", query="throw"))
        self.assertEqual(self.call("artifact_find", query="nothing"), "none found")
        self.assertEqual([e["version"] for e in self.said if e["kind"] == "artifact"], [1, 2])

    def test_a_long_one_is_read_in_parts(self):
        made = self.make(content="a" * tool.READ_CHARS + "tail")
        first = self.call("artifact_read", id=made["id"])
        self.assertIn(f"go on with from_char {tool.READ_CHARS}", first)
        self.assertNotIn("tail", first)
        self.assertTrue(self.call("artifact_read", id=made["id"], from_char=tool.READ_CHARS).endswith("\n\ntail"))

    def test_every_action_of_artifact_change(self):
        made = self.make(content="one")
        artifacts.update(made["id"], 1, content="two")
        for action, more, check in (("rename", {"title": "Bag"}, lambda a: a["title"] == "Bag"), ("pin", {}, lambda a: a["pinned"]),
                                    ("unpin", {}, lambda a: not a["pinned"]), ("delete", {}, lambda a: a["deleted"]),
                                    ("undelete", {}, lambda a: not a["deleted"]), ("restore", {"version": 1}, lambda a: a["content"] == "one")):
            self.call("artifact_change", id=made["id"], action=action, **more)
            self.assertTrue(check(artifacts.get(made["id"])), action)
        for wrong in ({"action": "burn"}, {"action": "rename"}, {"action": "restore"}):
            self.assertTrue(self.call("artifact_change", id=made["id"], **wrong).startswith("not done"), wrong)

    def test_a_wrong_call_is_an_answer_and_never_an_error(self):
        for name in tool.TOOL_NAMES - {"artifact_find"}:
            for arguments in ({}, {"id": "nope"}, {"id": 4, "base_version": True}, None):
                self.assertTrue(tool.call(name, arguments).startswith("not done"), (name, arguments))

    def test_a_strange_number_or_half_an_emoji_is_refused_or_mended(self):
        made = self.make()
        for number in (10**30, "9" * 40, -1, 1.5):
            self.assertTrue(self.call("artifact_read", id=made["id"], version=number).startswith("not done"), number)
        self.assertEqual(self.client.get(f"/v1/artifacts/{made['id']}?version={10**30}", headers=HEADERS).status_code, 400)
        self.assertTrue(self.call("artifact_create", kind="html", title="x", content="\ud83d").startswith("not done"))
        self.assertTrue(self.call("artifact_read", id="\ud83d").startswith("not done"))
        self.assertEqual(self.call("artifact_find", query="\ud83d"), "none found")
        self.call("artifact_change", id=made["id"], action="rename", title="Bag \ud83d")
        self.assertEqual(artifacts.get(made["id"])["title"], "Bag ?")
        self.assertIn("socks", self.call("artifact_read", id=made["id"], from_char=float("inf")))

    def test_both_brains_have_them_behind_tool_search(self):
        api = {entry["function"]["name"] for entry in agent.tools()}
        listed = {tool["name"]: tool for tool in mcp_server.tools()}
        for name in tool.TOOL_NAMES:
            self.assertIn(name, api)
            self.assertNotIn("_meta", listed[name])
        self.assertIn("mcp__diablo__artifact_update", packs.render("artifacts"))
        self.assertIn("Dice", agent._call_tool("artifact_create", {"kind": "html", "title": "Dice", "content": "<p>1</p>"}, {"conv": "main"}))

    def test_the_locked_desk_and_a_stream_read_none(self):
        self.assertEqual({name for name in tool.TOOL_NAMES if lockguard.allowed(f"mcp__diablo__{name}")}, {"artifact_create"})
        self.assertLessEqual({"artifact_read", "artifact_find", "artifact_show"}, tools.private())

    def test_a_claude_session_goes_through_the_hub_and_falls_back_to_the_database(self):
        def through(url, headers, json, timeout):
            return self.client.post(url[url.index("/v1/"):], headers=headers, json=json)

        def away(*args, **kwargs):
            raise httpx.ConnectError("no hub")

        def slow(*args, **kwargs):
            raise httpx.ReadTimeout("slow")

        arguments = {"kind": "code", "title": "Script", "content": "print(1)", "lang": "Python"}
        self.assertIn("made artifact", tool.through_hub("artifact_create", arguments, "main", "", "", post=through))
        self.assertEqual(artifacts.listing()[0]["label"], "python")
        self.assertIn("made artifact", tool.through_hub("artifact_create", arguments, "main", "", "", post=away))
        self.assertEqual(len(artifacts.listing()), 2)
        self.assertIn("did not confirm", tool.through_hub("artifact_create", arguments, "main", "", "", post=slow))
        self.assertEqual(len(artifacts.listing()), 2)
        with mock.patch.dict(os.environ, {"DIABLO_CONVERSATION": "main", "DIABLO_TURN": "side-1"}), mock.patch.object(tool.httpx, "post", through):
            self.assertIn("made artifact", mcp_server.call("artifact_create", arguments))
        self.assertEqual(db._conn.execute("SELECT turn FROM artifact_touched ORDER BY id").fetchall()[-1][0], "side-1")


class TestReplies(Case):
    def test_a_turn_carries_the_artifacts_it_touched_once(self):
        self.call("artifact_create", kind="html", title="Dice", content="<p>1</p>", conv="sec-games")
        made = artifacts.listing()[0]
        self.call("artifact_update", id=made["id"], base_version=1, content="<p>2</p>", conv="sec-games")
        self.assertEqual(artifacts.claim("main", 0), [])
        self.assertEqual(artifacts.claim("sec-games", made["created"]),
                         [{"kind": "artifact", "title": "Dice", "version": "v2", "facts": ["Web page"], "artifact": made["id"], "n": 2, "type": "html"}])
        self.assertEqual(artifacts.claim("sec-games", 0), [])

    def test_a_turn_beside_another_takes_only_its_own(self):
        self.call("artifact_create", kind="html", title="Mine", content="<p>1</p>", turn="side-1")
        self.assertEqual(artifacts.claim("main", 0, None), [])
        self.assertEqual([b["title"] for b in artifacts.claim("main", 0, "side-1")], ["Mine"])

    def test_showing_one_puts_its_card_up_and_a_deleted_one_never_shows(self):
        made = self.make()
        self.call("artifact_show", id=made["id"])
        self.assertEqual([b["artifact"] for b in artifacts.claim("main", 0)], [made["id"]])
        self.call("artifact_show", id=made["id"])
        artifacts.change(made["id"], deleted=True)
        self.assertEqual(artifacts.claim("main", 0), [])
        self.assertIn("deleted", self.call("artifact_show", id=made["id"]))

    def test_both_reply_paths_claim_them(self):
        self.assertIn(artifacts.claim, parts.hooks("shown in turn"))
        self.assertEqual(Path(brains.__file__).read_text().count("+ shown_in_turn(conv,"), 2)
        self.assertIn("brains.shown_in_turn(conv, started, None)", Path(server.__file__).read_text())

    def test_the_main_turn_keeps_its_own_beside_a_turn_that_ends_first(self):
        with mock.patch.dict(questions.turns, {"main": "main-turn"}):
            self.call("artifact_create", kind="html", title="Mine", content="<p>1</p>")
        self.assertEqual(artifacts.claim("main", 0, "side-1"), [])
        self.assertEqual([b["title"] for b in artifacts.claim("main", 0, "main-turn")], ["Mine"])


class TestRoutes(Case):
    def test_reading_listing_and_changing(self):
        made = self.make()
        rows = self.client.get("/v1/artifacts?q=socks", headers=HEADERS).json()["artifacts"]
        self.make("Another", now=1.0)
        self.assertEqual([self.client.get(f"/v1/artifacts?limit={n}", headers=HEADERS).json()["more"] for n in (1, 2)], [True, False])
        self.assertEqual([row["id"] for row in rows], [made["id"]])
        done = self.client.patch(f"/v1/artifacts/{made['id']}", headers=HEADERS, json={"title": "Bag", "pinned": True})
        self.assertEqual((done.json()["title"], done.json()["pinned"]), ("Bag", True))
        artifacts.update(made["id"], 1, content="two")
        self.assertEqual(self.client.get(f"/v1/artifacts/{made['id']}?version=1", headers=HEADERS).json()["shown"], 1)
        stale = self.client.post(f"/v1/artifacts/{made['id']}/restore", headers=HEADERS, json={"version": 1, "base_version": 1})
        self.assertEqual(stale.status_code, 409)
        back = self.client.post(f"/v1/artifacts/{made['id']}/restore", headers=HEADERS, json={"version": 1, "base_version": 2})
        self.assertEqual(back.json()["version"], 3)
        self.assertEqual(artifacts.get(made["id"])["versions"][0]["by"], "owner")
        self.assertEqual(self.client.get("/v1/artifacts/nope", headers=HEADERS).status_code, 404)
        self.assertEqual(len([e for e in self.said if e["kind"] == "artifact"]), 2)

    def test_every_route_needs_the_token(self):
        made = self.make()
        for method, path in (("GET", ""), ("GET", f"/{made['id']}"), ("PATCH", f"/{made['id']}"), ("POST", f"/{made['id']}/restore"), ("POST", "/tool")):
            self.assertEqual(self.client.request(method, f"/v1/artifacts{path}", json={}).status_code, 403, (method, path))

    def test_a_long_one_is_scrubbed_for_a_streamed_desk_too(self):
        line = "meet at 12.34567, 45.67891\n"
        for content in (line, "x" * 300_000 + "\n" + "y" * 300_000 + "\n" + line, "z" * 500_000 + line):
            made = self.make(content=content)
            with mock.patch.object(streamer, "on", return_value=False):
                self.assertEqual(self.client.get(f"/v1/artifacts/{made['id']}", headers=HEADERS).json()["content"], content)
            with mock.patch.object(streamer, "on", return_value=True), mock.patch.object(web, "desk_caller", return_value=True):
                shown = self.client.get(f"/v1/artifacts/{made['id']}", headers=HEADERS).json()["content"]
            self.assertNotIn("12.34567", shown)
            self.assertIn(streamer.HIDDEN, shown)

    def test_only_artifact_tools_run_through_the_tool_route(self):
        self.assertEqual(self.client.post("/v1/artifacts/tool", headers=HEADERS, json={"name": "run_shell"}).status_code, 404)


class TestStandby(Case):
    def setUp(self):
        super().setUp()
        self.away = str(Path(self.tmp.name) / "standby.db")

    def mirror(self):
        """A copy of this database, the way the standby has it."""
        Path(self.away).unlink(missing_ok=True)
        db.snapshot_to(self.away)

    def take(self, row):
        return self.client.post("/v1/artifacts/take", headers=HEADERS, json={"artifact": json.loads(json.dumps(row))})

    def handed(self):
        """What the standby hands over, taken in at home, twice, as a retried handover does."""
        db.init(self.away)
        rows = [artifacts.whole(one) for one in artifacts.changed_since(99.0)]
        db.init(self.path)
        for _ in range(2):
            numbers = {row["id"]: {int(k): v for k, v in self.take(row).json()["versions"].items()} for row in rows}
        return numbers

    def contents(self, artifact_id):
        return [artifacts.get(artifact_id, v["version"])["content"] for v in reversed(artifacts.get(artifact_id)["versions"])]

    def test_what_a_standby_saved_comes_home_once(self):
        kept = self.make(content="one", now=10.0)
        self.mirror()
        db.init(self.away)
        artifacts.update(kept["id"], 1, content="from the standby", now=100.0)
        made = self.make("New there", now=101.0)
        self.handed()
        self.assertEqual(self.contents(kept["id"]), ["one", "from the standby"])
        self.assertEqual(artifacts.get(made["id"])["title"], "New there")

    def test_a_primary_back_from_an_older_copy_gets_every_version(self):
        kept, renamed = self.make(content="one", now=10.0), None
        home = Path(self.tmp.name) / "older.db"
        db.snapshot_to(str(home))
        artifacts.update(kept["id"], 1, content="two", now=20.0)
        renamed = self.make("Only in the newer copy", now=21.0)
        self.mirror()
        db.init(self.away)
        artifacts.update(kept["id"], 2, content="three", now=100.0)
        artifacts.change(renamed["id"], title="Renamed there", now=101.0)
        self.path = str(home)
        self.handed()
        self.assertEqual(self.contents(kept["id"]), ["one", "two", "three"])
        self.assertEqual(artifacts.get(renamed["id"])["title"], "Renamed there")

    def test_a_version_saved_on_both_boxes_keeps_both(self):
        kept = self.make(content="one", now=10.0)
        self.mirror()
        artifacts.update(kept["id"], 1, content="home", now=50.0)
        db.init(self.away)
        artifacts.update(kept["id"], 1, content="away A", now=100.0)
        artifacts.update(kept["id"], 2, content="away B", now=101.0)
        artifacts.restore(kept["id"], 2, now=102.0)
        numbers = self.handed()
        self.assertEqual(numbers[kept["id"]], {1: 1, 2: 3, 3: 4, 4: 5})
        self.assertEqual(self.contents(kept["id"]), ["one", "home", "away A", "away B", "away A"])
        self.assertEqual(artifacts.get(kept["id"])["versions"][0]["restored"], 3)
        said = [{"id": 1, "meta": {"objects": [{**artifacts.block(kept), "n": 2, "version": "v2"}, {"kind": "code"}]}}, {"id": 2, "meta": None},
                {"id": 3, "meta": {"about": {"id": kept["id"], "title": "x", "version": 2}}}, {"id": 4, "meta": {"about": {"id": "gone", "version": 2}}}]
        moved = artifacts.renumbered(said, numbers)
        self.assertEqual([(o.get("n"), o.get("version")) for o in moved[0]["meta"]["objects"]], [(3, "v3"), (None, None)])
        self.assertEqual(moved[1], said[1])
        self.assertEqual([m["meta"]["about"]["version"] for m in moved[2:]], [3, 2])

    def test_each_mark_keeps_its_newest_change(self):
        one, two = self.make("One", now=10.0), self.make("Two", now=11.0)
        self.mirror()
        artifacts.change(one["id"], title="One at home", pinned=True, deleted=True, now=50.0)
        artifacts.update(two["id"], 1, content="edited at home", now=110.0)
        db.init(self.away)
        artifacts.update(one["id"], 1, content="edited away", now=100.0)
        artifacts.change(two["id"], title="Two away", now=100.0)
        self.handed()
        found = artifacts.get(one["id"])
        self.assertEqual((found["title"], found["pinned"], found["deleted"], found["content"]), ("One at home", True, True, "edited away"))
        found = artifacts.get(two["id"])
        self.assertEqual((found["title"], found["content"]), ("Two away", "edited at home"))

    def test_a_shape_it_does_not_know_is_refused_whole(self):
        good = {**artifacts.whole(self.make(now=10.0)["id"]), "id": "0123456789ab"}
        for row in ({}, {"id": 4}, {**good, "versions": [{"version": "1"}]}, {**good, "versions": []}, {**good, "id": "../x"}, {**good, "kind": "music"}):
            self.assertEqual(self.take(row).status_code, 400, row)
        self.assertEqual(self.take(good).json(), {"id": "0123456789ab", "versions": {"1": 1}})

    def test_an_active_standby_takes_writes_and_a_mirror_takes_none(self):
        self.config = {"hub_token": TOKEN, "standby": {"primary": "http://pi.test:8755"}}
        made = self.make()
        self.assertEqual(self.client.patch(f"/v1/artifacts/{made['id']}", headers=HEADERS, json={"pinned": True}).status_code, 503)
        duty.now = standby._state = {"state": "active"}
        self.assertEqual(self.client.patch(f"/v1/artifacts/{made['id']}", headers=HEADERS, json={"pinned": True}).status_code, 200)


class TestHandover(Case):
    def drained(self, status, answer):
        self.config = {"hub_token": TOKEN, "standby": {"primary": "http://pi.test:8755"}}
        duty.now = standby._state = {"state": "active", "first_message": 1, "first_fact": 1, "active_since": 50.0}
        made = self.make(now=60.0)
        db.add_message("phone", "assistant", "Here.", {"section": "diablo", "objects": [artifacts.block(made)]})
        sent, pulled = [], []

        class Client:
            async def post(self, url, headers, json, timeout):
                sent.append((url.split("/v1/")[1], json))
                if url.endswith("/take"):
                    return httpx.Response(status, json=answer, request=httpx.Request("POST", url))
                return httpx.Response(200, json={"messages": 1, "facts": 0}, request=httpx.Request("POST", url))

        async def pull(client, force=False):
            pulled.append(True)

        with mock.patch.object(standby, "pull", pull), mock.patch.object(brains, "close_all", mock.AsyncMock()), \
                mock.patch.object(brains, "any_busy", return_value=False):
            try:
                asyncio.run(standby._drain(Client()))
            except httpx.HTTPStatusError:
                pass
        return sent, pulled

    def test_artifacts_go_first_and_the_replies_name_them_by_their_number_there(self):
        sent, pulled = self.drained(200, {"id": "x", "versions": {"1": 4}})
        self.assertEqual([where for where, _ in sent], ["artifacts/take", "standby/replay"])
        self.assertEqual(sent[0][1]["artifact"]["versions"][0]["content"], "# Packing\n\n- socks\n")
        self.assertEqual(sent[1][1]["messages"][0]["meta"]["objects"][0]["version"], "v4")
        self.assertEqual((pulled, standby._state["state"]), ([True], "mirror"))

    def test_one_the_hub_did_not_take_keeps_this_copy(self):
        for status in (404, 400):
            sent, pulled = self.drained(status, {})
            self.assertEqual((len(sent), pulled, standby._state["state"]), (1, [], "draining"))


if __name__ == "__main__":
    unittest.main()
