"""Artifacts keep every version, refuse an edit of an old one and survive a failover (#909, docs/artifacts.md)."""

import json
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

from hub import agent, artifacts, brains, db, devices, events, files, lockguard, mcp_server, packs, server, standby, streamer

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
        for module in (server, standby, devices, mcp_server):
            patch = mock.patch.object(module, "get_config", side_effect=lambda: self.config)
            patch.start()
            self.addCleanup(patch.stop)
        standby._state = {"state": "mirror"}
        self.client = TestClient(server.app)
        self.said = []
        patch = mock.patch.object(events, "publish", side_effect=self.said.append)
        patch.start()
        self.addCleanup(patch.stop)

    def make(self, title="Packing list", content="# Packing\n\n- socks\n", kind="markdown", **more):
        return artifacts.create(kind, title, content, **more)

    def call(self, name, conv="main", turn="", **arguments):
        return artifacts.call(name, arguments, conv, turn, "diablo")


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
        made = self.make(content="a" * artifacts.READ_CHARS + "tail")
        first = self.call("artifact_read", id=made["id"])
        self.assertIn(f"go on with from_char {artifacts.READ_CHARS}", first)
        self.assertNotIn("tail", first)
        self.assertTrue(self.call("artifact_read", id=made["id"], from_char=artifacts.READ_CHARS).endswith("\n\ntail"))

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
        for name in artifacts.TOOL_NAMES - {"artifact_find"}:
            for arguments in ({}, {"id": "nope"}, {"id": 4, "base_version": True}, None):
                self.assertTrue(artifacts.call(name, arguments).startswith("not done"), (name, arguments))

    def test_both_brains_have_them_behind_tool_search(self):
        api = {entry["function"]["name"] for entry in agent.tools()}
        listed = {tool["name"]: tool for tool in mcp_server.tools()}
        for name in artifacts.TOOL_NAMES:
            self.assertIn(name, api)
            self.assertNotIn("_meta", listed[name])
        self.assertIn("mcp__diablo__artifact_update", packs.render("artifacts"))
        self.assertIn("Dice", agent._call_tool("artifact_create", {"kind": "html", "title": "Dice", "content": "<p>1</p>"}, {"conv": "main"}))

    def test_the_locked_desk_and_a_stream_read_none(self):
        self.assertIn("artifact_create", lockguard.SAFE_HOUSE)
        self.assertFalse((artifacts.TOOL_NAMES - {"artifact_create"}) & lockguard.SAFE_HOUSE)
        self.assertLessEqual({"artifact_read", "artifact_find", "artifact_show"}, streamer.PRIVATE_TOOLS)

    def test_a_claude_session_goes_through_the_hub_and_falls_back_to_the_database(self):
        def through(url, headers, json, timeout):
            return self.client.post(url[url.index("/v1/"):], headers=headers, json=json)

        def away(*args, **kwargs):
            raise httpx.ConnectError("no hub")

        def slow(*args, **kwargs):
            raise httpx.ReadTimeout("slow")

        arguments = {"kind": "code", "title": "Script", "content": "print(1)", "lang": "Python"}
        self.assertIn("made artifact", mcp_server.artifact_through_hub("artifact_create", arguments, "main", post=through))
        self.assertEqual(artifacts.listing()[0]["label"], "python")
        self.assertIn("made artifact", mcp_server.artifact_through_hub("artifact_create", arguments, "main", post=away))
        self.assertEqual(len(artifacts.listing()), 2)
        self.assertIn("did not confirm", mcp_server.artifact_through_hub("artifact_create", arguments, "main", post=slow))
        self.assertEqual(len(artifacts.listing()), 2)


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
        source = Path(brains.__file__).read_text()
        self.assertEqual(source.count("artifacts.claim(conv, started, asking)"), 2)


class TestRoutes(Case):
    def test_reading_listing_and_changing(self):
        made = self.make()
        rows = self.client.get("/v1/artifacts?q=socks", headers=HEADERS).json()["artifacts"]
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

    def test_only_artifact_tools_run_through_the_tool_route(self):
        self.assertEqual(self.client.post("/v1/artifacts/tool", headers=HEADERS, json={"name": "run_shell"}).status_code, 404)


class TestStandby(Case):
    def other_box(self):
        """A copy of this database, the way the standby has it."""
        copy = str(Path(self.tmp.name) / "standby.db")
        db.snapshot_to(copy)
        return copy

    def replay(self, rows):
        return self.client.post("/v1/standby/replay", headers=HEADERS, json={"host": "sparebox", "artifacts": rows})

    def test_what_a_standby_saved_comes_home_once(self):
        kept = self.make(now=10.0)
        copy = self.other_box()
        db.init(copy)
        self.assertEqual(artifacts.get(kept["id"])["version"], 1)
        artifacts.update(kept["id"], 1, content="from the standby", now=100.0)
        made = self.make("New there", now=101.0)
        rows = json.loads(json.dumps(artifacts.written_since(99.0)))
        db.init(self.path)
        for _ in range(2):
            self.assertEqual(self.replay(rows).json()["artifacts"], 2)
            self.assertEqual([(v["version"]) for v in artifacts.get(kept["id"])["versions"]], [2, 1])
            self.assertEqual(artifacts.get(kept["id"])["content"], "from the standby")
            self.assertEqual(artifacts.get(made["id"])["title"], "New there")

    def test_a_version_saved_on_both_boxes_keeps_both(self):
        kept = self.make(now=10.0)
        copy = self.other_box()
        artifacts.update(kept["id"], 1, content="home", now=50.0)
        db.init(copy)
        artifacts.update(kept["id"], 1, content="away", now=100.0)
        artifacts.change(kept["id"], title="Away", pinned=True, now=101.0)
        rows = artifacts.written_since(99.0)
        db.init(self.path)
        self.replay(rows)
        self.replay(rows)
        found = artifacts.get(kept["id"])
        self.assertEqual((found["version"], found["content"], found["title"], found["pinned"]), (3, "away", "Away", True))
        self.assertEqual(artifacts.get(kept["id"], 2)["content"], "home")

    def test_an_older_change_from_the_standby_does_not_win(self):
        kept = self.make(now=10.0)
        rows = [{**{k: v for k, v in kept.items()}, "title": "Stale", "updated": 20.0, "versions": []}]
        artifacts.change(kept["id"], title="Fresh", now=30.0)
        self.replay(rows)
        self.assertEqual(artifacts.get(kept["id"])["title"], "Fresh")

    def test_a_broken_row_never_stops_the_handover(self):
        good = {**self.make(now=10.0), "id": "0123456789ab", "versions": [{"version": 1, "content": "x", "created": 11.0}]}
        rows = [{}, {"id": 4}, {**good, "versions": [{"version": "1"}]}, {**good, "id": "../x"}, {**good, "kind": "music"}, good]
        self.assertEqual(self.replay(rows).json()["artifacts"], 1)
        self.assertEqual(artifacts.get("0123456789ab")["content"], "x")

    def test_an_active_standby_takes_writes_and_a_mirror_takes_none(self):
        self.config = {"hub_token": TOKEN, "standby": {"primary": "http://pi.test:8755"}}
        made = self.make()
        self.assertEqual(self.client.patch(f"/v1/artifacts/{made['id']}", headers=HEADERS, json={"pinned": True}).status_code, 503)
        standby._state = {"state": "active"}
        self.assertEqual(self.client.patch(f"/v1/artifacts/{made['id']}", headers=HEADERS, json={"pinned": True}).status_code, 200)


class TestHandover(Case):
    def drained(self, answer):
        import asyncio

        self.config = {"hub_token": TOKEN, "standby": {"primary": "http://pi.test:8755"}}
        standby._state = {"state": "active", "first_message": 1, "first_fact": 1, "active_since": 50.0}
        self.make(now=60.0)
        sent, pulled = [], []

        class Client:
            async def post(self, url, headers, json, timeout):
                sent.append(json)
                return httpx.Response(200, json=answer, request=httpx.Request("POST", url))

        async def pull(client, force=False):
            pulled.append(True)

        with mock.patch.object(standby, "pull", pull), mock.patch.object(brains, "close_all", mock.AsyncMock()), \
                mock.patch.object(brains, "any_busy", return_value=False):
            try:
                asyncio.run(standby._drain(Client()))
            except ValueError:
                pass
        return sent, pulled

    def test_the_standby_hands_its_artifacts_over_before_it_mirrors_again(self):
        sent, pulled = self.drained({"messages": 0, "facts": 0, "artifacts": 1})
        self.assertEqual([row["title"] for row in sent[0]["artifacts"]], ["Packing list"])
        self.assertEqual((pulled, standby._state["state"]), ([True], "mirror"))

    def test_a_primary_that_does_not_know_them_never_costs_one(self):
        _, pulled = self.drained({"messages": 0, "facts": 0})
        self.assertEqual((pulled, standby._state["state"]), ([], "draining"))


if __name__ == "__main__":
    unittest.main()
