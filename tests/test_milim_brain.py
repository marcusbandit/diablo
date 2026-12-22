"""Milim's own brain: her own session, charter, history and memory beside Diablo's, with a shared
layer of facts about Alex and short pointers to what the other one just handled."""

import asyncio
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import agent, brains, charter, context, db, devices, duty, memory, personas, questions, rolling, route, server, threads
from hub.parts.standby import standby
from hub.parts.desktop import said as desksaid
from hub.parts.t3 import said as t3said

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        db.init(str(self.folder / "diablo.db"))
        context._events.clear()
        context._answered.clear()
        duty.now = standby._state = {"state": "mirror"}
        patch = mock.patch.object(context, "STATE", self.folder / "context.json")
        patch.start()
        self.addCleanup(patch.stop)
        brains._sessions.clear()
        self.addCleanup(brains._sessions.clear)

    def turn(self, said, reply, persona=None, ago=60, source="telegram", stamp_user=True):
        ts = time.time() - ago
        user_meta = {"persona": persona} if persona and stamp_user else None
        user = db.add_message(source, "user", said, user_meta)
        answer = db.add_message(source, "assistant", reply, {"persona": persona} if persona else None)
        with db._lock:
            db._conn.execute("UPDATE messages SET ts = ? WHERE id IN (?, ?)", (ts, user, answer))
            db._conn.commit()
        return user, answer


class TestRouting(unittest.TestCase):
    def test_her_name_and_everyday_requests_go_to_her(self):
        for line in ("Milim, how are you", "remind me to call mum at six", "what's for dinner", "lights off"):
            self.assertEqual(personas.route(line, now=0), personas.MILIM, line)

    def test_serious_work_and_his_name_stay_with_diablo(self):
        for line in ("Diablo, open T3", "merge the pull request", "what is running on the fleet"):
            self.assertEqual(personas.route(line, now=0), personas.DIABLO, line)

    def test_each_brain_has_its_own_key(self):
        self.assertEqual(personas.brain_key("main", personas.DIABLO), "main")
        self.assertEqual(personas.brain_key("main", personas.MILIM), "main.milim")
        self.assertEqual(personas.brain_key("main", None), "main")


class TestHistories(Base):
    def test_each_window_holds_only_her_own_turns(self):
        self.turn("open the diablo repo", "Opened, sir.", personas.DIABLO, ago=300)
        self.turn("lights off please", "Lights are off!", personas.MILIM, ago=200)
        self.turn("merge the PR", "Merged, sir.", None, ago=100)
        his = rolling.block(persona=personas.DIABLO)
        hers = rolling.block(persona=personas.MILIM)
        recent_his = his.split("Recent turns, oldest first:")[1].split("What Milim just handled")[0]
        recent_hers = hers.split("Recent turns, oldest first:")[1].split("What Diablo just handled")[0]
        self.assertIn("open the diablo repo", recent_his)
        self.assertIn("merge the PR", recent_his)
        self.assertNotIn("Lights are off!", recent_his)
        self.assertIn("Lights are off!", recent_hers)
        self.assertNotIn("Merged, sir.", recent_hers)

    def test_the_other_ones_newest_turns_come_as_short_pointers(self):
        self.turn("launch a thread to fix the build", "The thread is running, sir.", personas.DIABLO, ago=120)
        self.turn("good morning", "Morning! Coffee first?", personas.MILIM, ago=60)
        hers = rolling.block(persona=personas.MILIM)
        self.assertIn("What Diablo just handled in his own conversation, as pointers, not turns of yours:", hers)
        pointer = hers.split("What Diablo just handled")[1]
        self.assertIn("Diablo said \"The thread is running, sir.\"", pointer)
        self.assertNotIn("you said", pointer)
        his = rolling.block(persona=personas.DIABLO)
        self.assertIn("What Milim just handled in her own conversation", his)
        self.assertIn("Milim said \"Morning! Coffee first?\"", his)

    def test_old_pointers_drop_away(self):
        self.turn("launch a thread", "Running, sir.", personas.DIABLO, ago=rolling.POINTER_S + 60)
        self.turn("good morning", "Morning!", personas.MILIM, ago=30)
        self.assertNotIn("What Diablo just handled", rolling.block(persona=personas.MILIM))

    def test_without_a_persona_the_block_is_the_whole_conversation(self):
        self.turn("open the repo", "Opened.", personas.DIABLO, ago=120)
        self.turn("lights off", "Off!", personas.MILIM, ago=60)
        both = rolling.block()
        self.assertIn("Opened.", both)
        self.assertIn("Off!", both)

    def test_each_persona_has_her_own_summary(self):
        for i in range(rolling.EARLIER_LINES + 1):
            self.turn(f"an old thing {i}", "Kept.", personas.MILIM, ago=40000 - i * 60)
        self.turn("lights off", "Off!", personas.MILIM, ago=30)

        async def fold_with(text):
            async def ask(self_, prompt):
                self.assertIn("an old thing", prompt)
                return text
            with mock.patch.object(threads.Quick, "ask", ask), \
                 mock.patch.object(context, "recap_horizon_s", return_value=86400), \
                 mock.patch.object(rolling, "_num", side_effect=lambda key, default: 1 if key in ("memory.window_turns", "memory.window_min") else default):
                return await rolling.fold(persona=personas.MILIM)

        self.assertTrue(asyncio.run(fold_with("Alex asked Milim for an old thing.")))
        self.assertEqual(json.loads(db.get_setting("memory.summary.milim"))["text"], "Alex asked Milim for an old thing.")
        self.assertFalse(db.get_setting("memory.summary"))
        self.assertIn("Milim", rolling.SUMMARY_SYSTEM.format(name="Milim"))

    def test_a_line_waiting_for_her_reply_is_hers(self):
        db.add_message("voice", "user", "lights off", {"persona": personas.MILIM})
        found = context.turns()
        self.assertEqual(found[0]["persona"], personas.MILIM)

    def test_thread_history_names_the_other_one(self):
        self.turn("what's for dinner", "Pasta for dinner tonight!", personas.MILIM, ago=30)
        text = threads.history("dinner", persona=personas.DIABLO)
        self.assertIn("Milim said \"Pasta for dinner tonight!\"", text)
        self.assertIn("you said \"Pasta for dinner tonight!\"", threads.history("dinner", persona=personas.MILIM))


class TestAnswers(Base):
    def test_a_yes_minutes_later_reaches_the_persona_who_asked(self):
        _, reply = self.turn("anything for groceries?", "Should I add milk?", personas.MILIM, ago=600)
        question = {"id": "q1", "message": reply}
        self.assertEqual(questions.asked_by(question), personas.MILIM)
        self.assertEqual(questions.answer_persona(question, "yes", None), personas.MILIM)
        self.assertEqual(questions.answer_persona(question, "Diablo, yes", None), personas.DIABLO)
        self.assertEqual(questions.answer_persona(question, "yes", "diablo"), personas.DIABLO)
        self.assertEqual(questions.answer_persona(None, "yes", None), personas.DIABLO)

    def test_a_spoken_answer_goes_to_the_wake_word_whatever_the_subject(self):
        self.assertEqual(questions.answer_persona(None, "lights off", "diablo", spoken=True), personas.DIABLO)
        self.assertEqual(questions.answer_persona(None, "lights off", "diablo"), personas.MILIM)
        self.assertEqual(questions.answer_persona(None, "merge the PR", "milim", spoken=True), personas.MILIM)

    def test_an_answer_goes_to_whoever_asked_whatever_the_subject(self):
        _, reply = self.turn("open the repo", "Dim the lights while you work, sir?", None, ago=600)
        question = {"id": "q3", "message": reply}
        self.assertEqual(questions.answer_persona(question, "yes, dim the lights"), personas.DIABLO)
        self.assertEqual(questions.answer_persona(question, "Milim, dim the lights"), personas.MILIM)

    def test_a_linked_question_remembers_who_asked(self):
        stored = {}
        with mock.patch.object(questions, "get", return_value={"id": "q2", "state": "pending"}), \
             mock.patch.object(questions, "_put", side_effect=lambda q, *a, **k: stored.update(q) or True):
            questions.link(7, "phone", {"objects": [{"kind": "question", "id": "q2"}], "persona": "milim"})
        self.assertEqual(stored["persona"], personas.MILIM)
        self.assertEqual(questions.asked_by(stored), personas.MILIM)

    def test_the_api_fallback_answers_in_her_own_character(self):
        self.turn("open the repo", "Opened, sir.", personas.DIABLO, ago=120)
        self.turn("lights off", "Off!", personas.MILIM, ago=60)
        seen = {}

        def chat(messages, tools=None, brain=None):
            seen["messages"] = messages
            return {"role": "assistant", "content": "Here!"}

        with mock.patch.object(agent.llm, "chat", side_effect=chat):
            agent.run_agent("dinner?", {}, ctx={"persona": personas.MILIM})
        system = seen["messages"][0]["content"]
        self.assertTrue(system.startswith("You are Milim"))
        self.assertNotIn("You are his butler", system)
        said = [m["content"] for m in seen["messages"][1:]]
        self.assertIn("Off!", said)
        self.assertNotIn("Opened, sir.", said)


class TestMigration(Base):
    def test_lines_answered_by_milim_move_to_her_history(self):
        hers, her_reply = self.turn("lights off", "Off!", personas.MILIM, ago=120, stamp_user=False)
        his, _ = self.turn("open the repo", "Opened.", personas.DIABLO, ago=60, stamp_user=False)
        plain, _ = self.turn("merge it", "Merged.", None, ago=30)
        stamps = context.persona_stamps(db.messages_between(0, 2 ** 62))
        self.assertEqual(stamps, {hers: personas.MILIM})
        self.assertEqual(db.stamp_personas(stamps), 1)
        self.assertEqual(db.get_message(hers)["meta"]["persona"], personas.MILIM)
        self.assertNotIn("persona", db.get_message(his)["meta"] or {})
        self.assertIsNone(db.get_message(plain)["meta"])
        self.assertEqual(context.persona_stamps(db.messages_between(0, 2 ** 62)), {})

    def test_the_split_runs_once_and_lets_the_shared_session_go(self):
        self.turn("lights off", "Off!", personas.MILIM, ago=60, stamp_user=False)
        db.set_setting(brains.session_key("claude", "main"), "old-shared-session")
        db.set_setting("memory.summary", json.dumps({"text": "both of them", "upto": time.time(), "at": time.time()}))
        server.split_personas()
        self.assertEqual(db.get_setting(brains.session_key("claude", "main")), "")
        self.assertFalse(db.get_setting("memory.summary"))
        self.assertTrue(db.get_setting(context.STAMPED_KEY))
        db.set_setting(brains.session_key("claude", "main"), "his-new-session")
        server.split_personas()
        self.assertEqual(db.get_setting(brains.session_key("claude", "main")), "his-new-session")
        self.assertFalse(brains.split_brains())

    def test_the_heavy_sessions_are_let_go_once_for_both(self):
        keys = [brains.session_key("claude", key) for key in ("main", "main.milim")]
        for key in keys:
            db.set_setting(key, "began-with-every-rule-file")
        side = brains.session_key("claude", "web-12")
        db.set_setting(side, "a-web-chat")
        self.assertTrue(brains.light_sessions())
        self.assertEqual([db.get_setting(key) for key in keys], ["", ""])
        self.assertEqual(db.get_setting(side), "a-web-chat")
        db.set_setting(keys[0], "his-new-session")
        self.assertFalse(brains.light_sessions())
        self.assertEqual(db.get_setting(keys[0]), "his-new-session")


class TestFacts(Base):
    def test_what_she_saves_lands_in_her_own_store(self):
        self.assertEqual(memory.tool("save_fact", {"text": "Milim promised a pancake recipe.", "tags": ["promise"], "shared": False},
                                     persona=personas.MILIM), "fact saved in your own memory")
        fact = db.get_facts(q="pancake")[0]
        self.assertEqual(personas.owner(fact["tags"]), personas.MILIM)
        self.assertEqual(memory.public(fact)["persona"], personas.MILIM)
        self.assertIn("pancake", memory.tool("recall_facts", {"query": "pancake"}, persona=personas.MILIM))
        self.assertIn("(your own)", memory.tool("recall_facts", {"query": "pancake"}, persona=personas.MILIM))
        self.assertEqual(memory.tool("recall_facts", {"query": "pancake"}, persona=personas.DIABLO), "no matching facts")

    def test_facts_about_owner_are_shared(self):
        self.assertEqual(memory.tool("save_fact", {"text": "Alex lives in Sometown.", "tags": ["home", "location"]},
                                     persona=personas.MILIM), "fact saved")
        memory.tool("save_fact", {"text": "Alex wants more music.", "tags": ["goal/music"]}, persona=personas.MILIM)
        memory.tool("save_fact", {"text": "Alex likes short answers.", "tags": ["style"], "shared": True}, persona=personas.MILIM)
        for text in ("Sometown", "more music", "short answers"):
            self.assertIn(text, memory.tool("recall_facts", {"query": text}, persona=personas.DIABLO), text)

    def test_she_is_told_when_her_private_save_became_shared(self):
        db.add_fact("Alex naps at noon.", ["routine"])
        self.assertEqual(memory.tool("save_fact", {"text": "Alex naps at noon.", "tags": ["routine"], "shared": False},
                                     persona=personas.MILIM), "fact saved")

    def test_a_persona_spelled_another_way_is_read_the_same_in_sql(self):
        db.add_message("phone", "assistant", "Hi!", {"persona": "Milim"})
        self.assertEqual(db.history_counts()[1]["milim"], 1)
        self.assertEqual([m["text"] for m in db.history(persona="milim")], ["Hi!"])

    def test_shared_false_keeps_a_manner_order_her_own(self):
        memory.tool("save_fact", {"text": "Milim says hiya.", "tags": ["manner"], "shared": False}, persona=personas.MILIM)
        self.assertEqual(memory.tool("recall_facts", {"query": "hiya"}, persona=personas.DIABLO), "no matching facts")

    def test_every_older_fact_is_shared(self):
        db.add_fact("Alex drinks his coffee black.", ["coffee"])
        for persona in personas.PERSONAS:
            self.assertEqual(len(db.get_facts(q="coffee", persona=persona)), 1)

    def test_the_turn_bracket_carries_only_the_facts_she_reads(self):
        memory.tool("save_fact", {"text": "Diablo keeps the repo notes tidy.", "tags": ["repo"], "shared": False}, persona=personas.DIABLO)
        db.add_fact("Alex has a cat called Example.", ["pet"])
        hers = brains.learn.facts_for_turn("main.milim:-", "what about the repo and the cat", persona=personas.MILIM)
        self.assertIn("Example", hers.text)
        self.assertNotIn("repo notes", hers.text)
        his = brains.learn.facts_for_turn("main:-", "what about the repo and the cat", persona=personas.DIABLO)
        self.assertIn("repo notes", his.text)

    def test_her_own_fact_saved_again_stays_hers(self):
        memory.tool("save_fact", {"text": "Milim calls him captain.", "tags": ["manner"], "shared": False}, persona=personas.MILIM)
        memory.tool("save_fact", {"text": "Milim calls him captain.", "tags": ["manner"], "shared": False}, persona=personas.MILIM)
        self.assertEqual(personas.owner(db.get_facts(q="captain")[0]["tags"]), personas.MILIM)

    def test_saving_the_same_fact_twice_from_both_makes_it_shared(self):
        memory.tool("save_fact", {"text": "Pizza night is Friday.", "tags": ["plan"], "shared": False}, persona=personas.MILIM)
        memory.tool("save_fact", {"text": "Pizza night is Friday.", "tags": ["plan"], "shared": False}, persona=personas.DIABLO)
        facts = db.get_facts(q="Pizza")
        self.assertEqual(len(facts), 1)
        self.assertIsNone(personas.owner(facts[0]["tags"]))

    def test_saving_a_shared_fact_again_never_hides_it(self):
        db.add_fact("Alex runs on Sundays.", ["sport"])
        memory.tool("save_fact", {"text": "Alex runs on Sundays.", "tags": ["sport"], "shared": False}, persona=personas.MILIM)
        self.assertEqual(len(db.get_facts(q="Sundays", persona=personas.DIABLO)), 1)


class TestOwnSessions(Base):
    def ask(self, text, message_id, persona=None):
        db.set_setting("brain.backend", "claude")
        db.set_setting("jev.enabled", "off")
        db.set_setting("threads.enabled", "off")
        seen = {}

        class Fake:
            def __init__(self, conv, lane=False, fork_from=None, turn_key="main", persona=None):
                self.conv, self.lane, self.used, self.tokens, self.busy = conv, None, False, 0, False
                self.persona = personas.of(persona)
                self.seen, self.compacted, self.tasks, self.session_id = {}, False, [], f"session-{self.persona}"

            def alive(self):
                return True

        async def fake_claude(conv, message, images, on_step, decision=None, session=None, on_say=None, persona=None):
            seen.update(message=message, session=session, persona=persona)
            return brains.Turn(text="Done.", backend="claude", session_id="s")

        with mock.patch.object(brains, "run_claude", fake_claude), \
             mock.patch.object(brains, "STATE", self.folder), \
             mock.patch.object(route, "LOG", self.folder / "route.jsonl"), \
             mock.patch.object(brains, "ClaudeSession", Fake), \
             mock.patch.object(rolling, "fold_soon"), \
             mock.patch.object(brains.lockguard, "for_turn", return_value=brains.lockguard.Guard()):
            asyncio.run(brains.ask("main", text, message_id=message_id,
                                   **({"persona": persona} if persona else {})))
        return seen

    def test_her_turn_runs_in_her_own_session_with_her_own_history(self):
        self.turn("merge the PR", "Merged, sir.", personas.DIABLO, ago=90)
        said = db.add_message("telegram", "user", "lights off", {"persona": personas.MILIM})
        seen = self.ask("lights off", said, personas.MILIM)
        self.assertEqual(seen["persona"], personas.MILIM)
        self.assertEqual(seen["session"].persona, personas.MILIM)
        self.assertIs(brains._sessions["main.milim"], seen["session"])
        self.assertNotIn("main", brains._sessions)
        recent = seen["message"].split("Recent turns, oldest first:")[-1]
        self.assertIn("What Diablo just handled", seen["message"])
        self.assertNotIn("Merged, sir.\"; ", recent.split("What Diablo just handled")[0])

    def test_his_turn_runs_as_it_always_did(self):
        said = db.add_message("telegram", "user", "merge the PR", None)
        seen = self.ask("merge the PR", said)
        self.assertIsNone(seen["persona"])
        self.assertNotIn("main.milim", brains._sessions)

    def test_her_tools_know_whose_brain_calls(self):
        env = brains.mcp_config("main", persona=personas.MILIM)["mcpServers"]["diablo"]["env"]
        self.assertEqual(env["DIABLO_PERSONA"], personas.MILIM)
        self.assertEqual(env["DIABLO_CONVERSATION"], "main")
        self.assertEqual(brains.mcp_config("main")["mcpServers"]["diablo"]["env"]["DIABLO_PERSONA"], personas.DIABLO)

    def test_the_stop_button_reaches_her_busy_session(self):
        class Busy:
            busy = True
            killed = False

            def kill(self):
                self.killed = True

        brains._sessions["main.milim"] = busy = Busy()
        self.assertTrue(asyncio.run(brains.stop("main")))
        self.assertTrue(busy.killed)


class TestCharters(unittest.TestCase):
    def test_each_has_her_own_charter(self):
        his, hers = charter.charter(), charter.charter(personas.MILIM)
        self.assertTrue(his.startswith("You are Diablo"))
        self.assertTrue(hers.startswith("You are Milim"))
        self.assertIn("# Milim", his)
        self.assertIn("# Diablo", hers)
        self.assertNotIn("[speaking as Milim]", his + hers)
        self.assertNotIn("You are his butler", hers)
        self.assertIn("# What you are", hers)
        self.assertEqual(charter.charter(personas.MILIM), hers)
        for text in (his, hers):
            self.assertNotIn("\u2014", text)
            self.assertNotIn("\u2013", text)


class TestHistoryApi(Base):
    def setUp(self):
        super().setUp()
        self.config = {"hub_token": TOKEN}
        for patch in (mock.patch.object(server, "get_config", side_effect=lambda: self.config),
                      mock.patch.object(devices, "get_config", side_effect=lambda: self.config),
                      mock.patch.object(duty, "get_config", side_effect=lambda: self.config)):
            patch.start()
            self.addCleanup(patch.stop)
        self.client = TestClient(server.app)

    def test_every_line_says_whose_it_is_and_filters_per_persona(self):
        self.turn("open the repo", "Opened, sir.", None, ago=120)
        self.turn("lights off", "Off!", personas.MILIM, ago=60)
        body = self.client.get("/v1/history", headers=HEADERS).json()
        self.assertEqual([(m["text"], m["persona"]) for m in body["messages"]],
                         [("open the repo", "diablo"), ("Opened, sir.", "diablo"), ("lights off", "milim"), ("Off!", "milim")])
        self.assertEqual(body["personas"], {"diablo": 2, "milim": 2})
        hers = self.client.get("/v1/history", params={"persona": "milim"}, headers=HEADERS).json()
        self.assertEqual([m["text"] for m in hers["messages"]], ["lights off", "Off!"])
        his = self.client.get("/v1/history", params={"persona": "diablo"}, headers=HEADERS).json()
        self.assertEqual([m["text"] for m in his["messages"]], ["open the repo", "Opened, sir."])

    def test_section_messages_say_whose_they_are(self):
        db.add_message("phone", "user", "lights off", {"section": "diablo", "persona": "milim"})
        db.add_message("phone", "assistant", "Off!", {"section": "diablo", "persona": "milim"})
        db.add_message("phone", "user", "open the repo", {"section": "diablo"})
        got = self.client.get("/v1/sections/diablo/messages", headers=HEADERS).json()["messages"]
        self.assertEqual([m["persona"] for m in got], ["milim", "milim", "diablo"])

    def test_a_chat_turn_routed_to_her_is_stored_and_run_as_hers(self):
        asked = {}

        async def fake_ask(conv, text, **kwargs):
            asked.update(kwargs, conv=conv)
            return brains.Turn(text="Off!", backend="claude")

        with mock.patch.object(brains, "ask", fake_ask), \
             mock.patch.object(desksaid, "offered", mock.AsyncMock(return_value=None)), \
             mock.patch.object(t3said, "opened", mock.AsyncMock(return_value=None)):
            reply = self.client.post("/v1/chat", json={"text": "Milim, lights off"}, headers=HEADERS)
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual(reply.json()["persona"], personas.MILIM)
        self.assertEqual(asked["persona"], personas.MILIM)
        self.assertEqual(asked["conv"], "main")
        self.assertNotIn("[speaking as Milim]", json.dumps(asked.get("notes")))
        said = db.get_message(reply.json()["user_id"])
        self.assertEqual(said["meta"]["persona"], personas.MILIM)

    def chat(self, body):
        asked = {}

        async def fake_ask(conv, text, **kwargs):
            asked.update(kwargs, conv=conv)
            return brains.Turn(text="Done.", backend="claude")

        with mock.patch.object(brains, "ask", fake_ask), \
             mock.patch.object(desksaid, "offered", mock.AsyncMock(return_value=None)), \
             mock.patch.object(t3said, "opened", mock.AsyncMock(return_value=None)):
            reply = self.client.post("/v1/chat", json=body, headers=HEADERS)
        self.assertEqual(reply.status_code, 200, reply.text)
        self.assertEqual(asked["persona"], reply.json()["persona"])
        return reply.json()["persona"]

    def test_a_spoken_everyday_question_after_the_diablo_wake_word_is_his(self):
        line = "when would I wake up if I cook dinner now and go to bed later"
        self.assertEqual(self.chat({"text": line, "source": "voice", "persona": "diablo"}), personas.DIABLO)

    def test_a_spoken_code_question_after_the_milim_wake_word_is_hers(self):
        self.assertEqual(self.chat({"text": "merge the pull request on the hub", "source": "voice", "persona": "milim"}),
                         personas.MILIM)

    def test_a_typed_everyday_line_still_goes_to_her(self):
        line = "when would I wake up if I cook dinner now and go to bed later"
        self.assertEqual(self.chat({"text": line, "source": "phone"}), personas.MILIM)
        self.assertEqual(self.chat({"text": line, "source": "web", "persona": "diablo"}), personas.MILIM)
        self.assertEqual(self.chat({"text": "Diablo, " + line, "source": "phone"}), personas.DIABLO)

    def test_the_phones_diablo_wake_word_keeps_an_everyday_question(self):
        line = "when would I wake up if I cook dinner now and go to bed later"
        self.assertEqual(self.chat({"text": line, "source": "phone", "persona": "diablo"}), personas.DIABLO)


if __name__ == "__main__":
    unittest.main()
