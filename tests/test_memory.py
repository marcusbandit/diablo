import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import agent, db, devices, learn, lockguard, mcp_server, memory, server, standby

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        db.set_setting("brain.backend", "api")
        for module in (server, standby, devices):
            patch = mock.patch.object(module, "get_config", side_effect=lambda: {"hub_token": TOKEN})
            patch.start()
            self.addCleanup(patch.stop)
        self.events = []
        patch = mock.patch.object(server, "publish", self.events.append)
        patch.start()
        self.addCleanup(patch.stop)
        self.client = TestClient(server.app)

    def legacy(self, text, tags):
        """A fact stored before the hub kept marks: no fact_marks row at all."""
        with db._lock:
            cur = db._conn.execute("INSERT INTO facts (ts, text, tags) VALUES (?, ?, ?)", (1000.0, text, json.dumps(tags)))
            db._conn.commit()
        return cur.lastrowid


class TestStages(Case):
    def test_a_fact_from_before_the_marks_keeps_a_sensible_stage(self):
        told = self.legacy("Marcus likes his lamps warm", ["home"])
        heard = self.legacy("Sam Example is his flatmate", ["people", "learned"])
        self.assertEqual(db.get_fact(told)["stage"], "confirmed")
        self.assertEqual((db.get_fact(heard)["stage"], db.get_fact(heard)["heard"]), ("mentioned", 1))
        self.assertEqual(db.hear_fact(heard, 7)["stage"], "learned")
        self.assertEqual(db.get_fact(heard)["sources"], [7])

    def test_heard_told_edited_let_go_and_back(self):
        fact = db.add_fact("Marcus runs on Sundays", ["learned"], source=3)
        self.assertEqual(db.get_fact(fact)["stage"], "mentioned")
        db.hear_fact(fact, 5)
        db.hear_fact(fact, 3)
        self.assertEqual((db.get_fact(fact)["stage"], db.get_fact(fact)["heard"], db.get_fact(fact)["sources"]), ("learned", 3, [5, 3]))
        self.assertEqual(db.state_fact("  marcus runs on sundays ", ["sport"], source=9), fact)
        self.assertEqual(db.get_fact(fact)["stage"], "confirmed")
        self.assertEqual(db.get_fact(fact)["tags"], ["learned", "sport"])
        self.assertEqual(db.let_go(fact, "stale")["stage"], "let_go")
        self.assertEqual(db.get_facts(), [])
        self.assertEqual(db.get_facts_tagged("sport"), [])
        self.assertEqual(db.restore_fact(fact)["stage"], "confirmed")
        edited = db.edit_fact(fact, "Marcus runs on Saturdays")
        self.assertEqual((edited["text"], edited["stage"], edited["tags"]), ("Marcus runs on Saturdays", "confirmed", ["learned", "sport"]))
        self.assertIsNotNone(edited["edited"])
        with self.assertRaises(ValueError):
            db.let_go(fact, "bored")
        self.assertIsNone(db.let_go(4242, "stale"))
        self.assertIsNone(db.edit_fact(4242, "x"))
        self.assertIsNone(db.confirm_fact(4242))

    def test_sources_keep_the_newest_eight(self):
        fact = db.add_fact("Marcus drinks tea", [], source=1)
        for message in range(2, 12):
            db.hear_fact(fact, message)
        self.assertEqual(db.get_fact(fact)["sources"], list(range(4, 12)))

    def test_each_stage_is_capped_on_its_own_and_counts_every_match(self):
        for i in range(5):
            db.add_fact(f"A told fact about example {i}", [], stated=True)
        db.add_fact("One guess about the example garden", [])
        page = memory.view(limit=2)
        groups = {g["stage"]: g for g in page["groups"]}
        self.assertEqual((groups["confirmed"]["count"], len(groups["confirmed"]["facts"])), (5, 2))
        self.assertEqual(len(groups["mentioned"]["facts"]), 1)
        self.assertEqual(memory.export()["count"], 6)

    def test_counts_cover_everything(self):
        db.add_fact("A guess about the example garden", [])
        twice = db.add_fact("Heard twice about the example car", [])
        db.hear_fact(twice)
        db.add_fact("Told outright about the example flat", [], stated=True)
        db.let_go(db.add_fact("Gone and let go of", []), "contradicted")
        self.assertEqual(db.fact_counts(), {"mentioned": 1, "learned": 1, "confirmed": 1, "let_go": 1})


class TestSearch(Case):
    def test_percent_underscore_and_backslash_are_plain_characters(self):
        db.add_fact("Battery charged to 100% overnight", [])
        db.add_fact("The repo lives at example_repo", [])
        db.add_fact("A path like C:\\example", [])
        db.add_fact("Nothing special here", [])
        self.assertEqual([f["text"] for f in db.get_facts(q="_")], ["The repo lives at example_repo"])
        self.assertEqual([f["text"] for f in db.get_facts(q="100%")], ["Battery charged to 100% overnight"])
        self.assertEqual([f["text"] for f in db.get_facts(q="%")], ["Battery charged to 100% overnight"])
        self.assertEqual([f["text"] for f in db.get_facts(q="\\")], ["A path like C:\\example"])
        self.assertEqual(len(db.get_facts(q="e")), 4)

    def test_search_finds_tags_and_scopes(self):
        kept = db.add_fact("Marcus likes his coffee black", ["drinks"])
        gone = db.add_fact("Marcus drinks a lot of soda", ["drinks"])
        db.let_go(gone, "stale")
        self.assertEqual([f["id"] for f in db.get_facts(q="drinks")], [kept])
        self.assertEqual([f["id"] for f in db.get_facts(q="drinks", scope="let_go")], [gone])
        self.assertEqual([f["id"] for f in db.get_facts(q="drinks", scope="all")], [gone, kept])


class TestRoutes(Case):
    def test_the_page_groups_every_stage_with_labels_counts_and_reasons(self):
        db.add_fact("A guess about the example garden", ["learned"])
        twice = db.add_fact("Heard twice about the example car", ["learned"])
        db.hear_fact(twice)
        told = db.add_fact("Told outright about the example flat", [], stated=True)
        db.let_go(db.add_fact("The example bakery is open late", []), "stale")
        page = self.client.get("/v1/memory", headers=HEADERS).json()
        self.assertEqual([g["stage"] for g in page["groups"]], list(memory.ORDER))
        self.assertEqual([g["label"] for g in page["groups"]], [memory.STAGE[s] for s in memory.ORDER])
        self.assertEqual([g["count"] for g in page["groups"]], [1, 1, 1, 1])
        self.assertEqual(page["total"], 3)
        self.assertEqual([r["id"] for r in page["reasons"]], ["stale", "contradicted"])
        flat = {f["id"]: f for g in page["groups"] for f in g["facts"]}
        self.assertEqual(flat[twice]["about"], memory.heard_line(2))
        self.assertTrue(flat[told]["told"])
        gone = page["groups"][3]["facts"][0]
        self.assertEqual((gone["reason"], gone["reason_label"]), ("stale", memory.REASON["stale"]))

        found = self.client.get("/v1/memory", params={"q": "example car"}, headers=HEADERS).json()
        self.assertEqual([g["count"] for g in found["groups"]], [0, 1, 0, 0])
        self.assertEqual(found["total"], 3)
        self.assertEqual(self.client.get("/v1/memory").status_code, 403)

    def test_one_fact_says_where_it_came_from(self):
        said = db.add_message("telegram", "user", "Remember that Sam Example is my flatmate", None)
        app = db.add_message("phone", "user", "Sam Example moved in last week", {"section": "diablo"})
        chat = db.add_message("api", "user", "Sam Example again", {"chat": "c1"})
        fact = db.add_fact("Sam Example is his flatmate", ["learned"], source=said)
        db.hear_fact(fact, app)
        db.hear_fact(fact, chat)
        db.hear_fact(fact, 999999)
        out = self.client.get(f"/v1/facts/{fact}", headers=HEADERS).json()["fact"]
        self.assertEqual([s["id"] for s in out["sources"]], [chat, app, said])
        first = out["sources"][-1]
        self.assertEqual((first["section"], first["who"], first["channel"], first["channel_label"]),
                         ("diablo", "You", "telegram", memory.CHANNEL["telegram"]))
        self.assertEqual(out["sources"][1]["section"], "diablo")
        self.assertIsNone(out["sources"][0]["section"])
        self.assertEqual(out["stage"], "learned")
        self.assertEqual(self.client.get("/v1/facts/4242", headers=HEADERS).status_code, 404)

    def test_edit_forget_restore_and_confirm(self):
        fact = db.add_fact("Marcus drinks coffee black", ["learned"])
        edited = self.client.patch(f"/v1/facts/{fact}", json={"text": "  Marcus drinks  tea "}, headers=HEADERS)
        self.assertEqual(edited.status_code, 200)
        self.assertEqual((edited.json()["fact"]["text"], edited.json()["fact"]["stage"]), ("Marcus drinks tea", "confirmed"))
        self.assertEqual(self.client.patch(f"/v1/facts/{fact}", json={"text": " "}, headers=HEADERS).status_code, 400)
        self.assertEqual(self.client.patch("/v1/facts/4242", json={"text": "x"}, headers=HEADERS).status_code, 404)
        self.assertEqual(self.client.post(f"/v1/facts/{fact}/forget", json={"reason": "bored"}, headers=HEADERS).status_code, 400)
        gone = self.client.post(f"/v1/facts/{fact}/forget", json={"reason": "contradicted"}, headers=HEADERS).json()["fact"]
        self.assertEqual((gone["stage"], gone["reason_label"]), ("let_go", memory.REASON["contradicted"]))
        self.assertEqual(self.client.get("/v1/facts", headers=HEADERS).json()["facts"], [])
        back = self.client.post(f"/v1/facts/{fact}/restore", headers=HEADERS).json()["fact"]
        self.assertEqual((back["stage"], back["reason"]), ("confirmed", None))
        guess = db.add_fact("A guess about the example garden", ["learned"])
        self.assertEqual(self.client.post(f"/v1/facts/{guess}/confirm", headers=HEADERS).json()["fact"]["stage"], "confirmed")
        self.assertEqual(self.client.post("/v1/facts/4242/restore", headers=HEADERS).status_code, 404)
        self.assertEqual([e["change"] for e in self.events], ["edited", "let_go", "restored", "confirmed"])

    def test_a_fact_posted_as_learned_is_heard_not_confirmed(self):
        first = self.client.post("/v1/facts", json={"text": "Marcus runs on Sundays", "tags": ["learned"]}, headers=HEADERS).json()["id"]
        self.assertEqual(db.get_fact(first)["stage"], "mentioned")
        self.client.post("/v1/facts", json={"text": "marcus runs on sundays", "tags": ["learned"]}, headers=HEADERS)
        self.assertEqual(db.get_fact(first)["stage"], "learned")
        wrong = db.add_fact("Marcus lives in Exampletown", ["learned"])
        db.let_go(wrong, "contradicted")
        self.assertEqual(self.client.post("/v1/facts", json={"text": "Marcus lives in Exampletown", "tags": ["learned"]}, headers=HEADERS).json(), {"id": wrong})
        self.assertEqual(db.get_fact(wrong)["stage"], "let_go")
        told = self.client.post("/v1/facts", json={"text": "Marcus lives in Exampletown", "tags": ["learned"], "told": True}, headers=HEADERS).json()["id"]
        self.assertEqual((told, db.get_fact(wrong)["stage"]), (wrong, "confirmed"))

    def test_posting_a_fact_again_confirms_it(self):
        fact = db.add_fact("Marcus drinks tea", ["learned"])
        self.assertEqual(self.client.post("/v1/facts", json={"text": "marcus drinks tea"}, headers=HEADERS).json(), {"id": fact})
        self.assertEqual(db.get_fact(fact)["stage"], "confirmed")
        self.assertEqual(self.client.post("/v1/facts", json={"text": "  "}, headers=HEADERS).status_code, 400)
        listed = self.client.get("/v1/facts", params={"scope": "all"}, headers=HEADERS).json()
        self.assertEqual(listed["counts"]["confirmed"], 1)
        self.assertEqual(self.client.get("/v1/facts", params={"scope": "x"}, headers=HEADERS).status_code, 400)

    def test_export_is_markdown_by_stage(self):
        db.add_fact("A guess about the example garden", ["learned"])
        twice = db.add_fact("Heard twice about the example car", ["learned"])
        db.hear_fact(twice)
        db.add_fact("Told outright about the example flat", [], stated=True)
        db.let_go(db.add_fact("The example bakery is open late", []), "stale")
        out = self.client.get("/v1/memory/export", headers=HEADERS).json()
        text = out["markdown"]
        self.assertTrue(text.startswith(f"# {memory.EXPORT_TITLE}\n"))
        self.assertEqual(out["count"], 4)
        self.assertRegex(out["filename"], r"^diablo-memory-\d{4}-\d{2}-\d{2}\.md$")
        order = [text.index(f"## {memory.STAGE[s]}") for s in memory.ORDER]
        self.assertEqual(order, sorted(order))
        self.assertIn(f"- Heard twice about the example car ({memory.heard_line(2).lower()})", text)
        self.assertIn(f"- The example bakery is open late ({memory.REASON['stale'].lower()})", text)
        self.assertIn("- Told outright about the example flat\n", text)


class TestBrainTools(Case):
    def through_hub(self):
        """The MCP server's writes go to the hub's own routes; here they reach the test client."""
        def post(url, headers=None, json=None, timeout=None):
            return self.client.post(url.split("/v1/", 1)[1].join(["/v1/", ""]), headers=headers, json=json)
        patch = mock.patch.object(mcp_server.httpx, "post", post)
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.object(mcp_server, "get_config", side_effect=lambda: {"hub_token": TOKEN})
        patch.start()
        self.addCleanup(patch.stop)

    def test_save_fact_records_the_message_it_answers_through_the_hub(self):
        self.through_hub()
        said = db.add_message("telegram", "user", "Remember my landlord is Alex Example", None)
        turn = Path(self.tmp.name) / "turn.json"
        lockguard.note_turn(turn, "telegram", said)
        with mock.patch.dict(os.environ, {"DIABLO_CONVERSATION": "main", "DIABLO_TURN_FILE": str(turn)}):
            self.assertEqual(mcp_server.call("save_fact", {"text": "Alex Example is his landlord", "tags": ["learned"]}), "fact saved")
        fact = db.get_facts()[0]
        self.assertEqual((fact["stage"], fact["sources"]), ("confirmed", [said]))
        self.assertEqual([e["kind"] for e in self.events], ["memory"])
        self.assertEqual(agent._call_tool("save_fact", {"text": " "}), "nothing to save")

    def test_recall_shows_ids_and_forget_and_confirm_reach_the_hub(self):
        self.through_hub()
        fact = db.add_fact("Marcus lives in Exampletown", ["learned"])
        listing = agent._call_tool("recall_facts", {"query": "Exampletown"})
        self.assertEqual(listing, f"[{fact}] Marcus lives in Exampletown ({memory.STAGE['mentioned'].lower()})")
        with mock.patch.dict(os.environ, {"DIABLO_CONVERSATION": "main"}):
            self.assertTrue(mcp_server.call("forget_fact", {"id": fact, "reason": "contradicted"}).startswith("let go"))
            self.assertEqual(mcp_server.call("forget_fact", {"id": 4242, "reason": "stale"}), "no fact 4242")
            self.assertTrue(mcp_server.call("confirm_fact", {"id": fact}).startswith("confirmed"))
        self.assertEqual([e["change"] for e in self.events], ["let_go", "confirmed"])
        self.assertEqual(db.get_fact(fact)["stage"], "confirmed")
        names = {tool["name"] for tool in mcp_server.tools()}
        self.assertLessEqual({"forget_fact", "confirm_fact"}, names)

    def test_with_the_hub_away_the_write_goes_straight_to_the_store(self):
        fact = db.add_fact("Marcus lives in Exampletown", ["learned"])
        published = []

        def away(*args, **kwargs):
            raise mcp_server.httpx.ConnectError("no hub")
        with mock.patch.object(mcp_server.httpx, "post", away), mock.patch.object(memory.events, "publish", published.append), \
                mock.patch.dict(os.environ, {"DIABLO_CONVERSATION": "main"}):
            self.assertTrue(mcp_server.call("forget_fact", {"id": fact, "reason": "stale"}).startswith("let go"))
        self.assertEqual(db.get_fact(fact)["reason"], "stale")
        self.assertEqual(published, [{"kind": "memory", "change": "let_go", "id": fact}])

    def test_a_refusal_is_said_and_nothing_is_written(self):
        fact = db.add_fact("Marcus lives in Exampletown", ["learned"])
        refused = mock.Mock(status_code=503, text="standby")
        with mock.patch.object(mcp_server.httpx, "post", return_value=refused), mock.patch.dict(os.environ, {"DIABLO_CONVERSATION": "main"}):
            self.assertTrue(mcp_server.call("forget_fact", {"id": fact, "reason": "stale"}).startswith("the hub refused that"))
        self.assertEqual(db.get_fact(fact)["stage"], "mentioned")

    def test_the_api_brain_changes_the_store_and_tells_the_apps(self):
        fact = db.add_fact("Marcus lives in Exampletown", ["learned"])
        published = []
        with mock.patch.object(memory.events, "publish", published.append):
            self.assertTrue(agent._call_tool("confirm_fact", {"id": fact}).startswith("confirmed"))
            self.assertEqual(agent._call_tool("forget_fact", {"id": "x"}), "give the fact's id from recall_facts")
        self.assertEqual(published, [{"kind": "memory", "change": "confirmed", "id": fact}])


class TestFactsBlock(Case):
    def setUp(self):
        super().setUp()
        learn._shown.clear()

    def test_a_warm_session_is_told_once_that_a_fact_was_let_go(self):
        flat = db.add_fact("Sam Example is his flatmate", [])
        note = learn.facts_for_turn("main:t1", "who lives here", "s1")
        learn.facts_seen(note, "s1")
        db.let_go(flat, "stale")
        told = learn.facts_for_turn("main:t1", "who lives here", "s1")
        self.assertIn(learn.CONTEXT_GONE, told.text)
        self.assertIn("- Sam Example is his flatmate", told.text.split(learn.CONTEXT_GONE)[1])
        learn.facts_seen(told, "s1")
        self.assertEqual(learn.facts_for_turn("main:t1", "who lives here", "s1").text, "")
        self.assertNotIn("flatmate", learn.facts_for_turn("main:t2", "who lives here", "s2").text)


if __name__ == "__main__":
    unittest.main()
