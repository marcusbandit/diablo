"""Lines he typed wait where he can see and change them (hub/lineup.py). Every conversation here is invented."""

import asyncio
import contextlib
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from hub import brains, busy, db, events, lineup, liveturns, personas, questions, server, settings
from test_followup import Case, FakeClaude
from test_typed_stream import ASK, Stream

MASTER = {"master": True}


class Lane(Case):
    """The queue with a chat turn that takes as long as the test says."""

    def setUp(self):
        super().setUp()
        self.ran, self.gates, self.stopped, self.fails = [], {}, [], {}
        self.written = {}
        # How long a line has no turn to see yet, and how many times a stop finds nothing to stop.
        self.preparing, self.unready = 0, 0
        self.told = []
        for store in (busy.running, liveturns.running, lineup._tasks):
            store.clear()
            self.addCleanup(store.clear)
        lineup._looking["soon"] = False
        for patch in (mock.patch.object(lineup, "run_line", self.run_line), mock.patch.object(lineup, "stop_turn", self.stop_turn),
                      mock.patch.object(busy, "ended", [lineup.look_soon]), mock.patch.object(liveturns, "ended", [lineup.look_soon]),
                      mock.patch.object(lineup, "elsewhere", return_value=False),
                      mock.patch.object(events, "publish", side_effect=self.told.append)):
            patch.start()
            self.addCleanup(patch.stop)

    async def run_line(self, body, caller, written=None):
        self.ran.append(body["text"])
        self.written[body["text"]] = written
        gate = self.gates[body["text"]] = asyncio.Event()
        await asyncio.sleep(self.preparing)
        section, persona = body["section"], lineup.persona_of({"body": body})
        live = liveturns.Live(section, "web", body["client_id"], None, persona)
        try:
            await gate.wait()
            if body["text"] in self.fails:
                raise self.fails[body["text"]]
        finally:
            live.end("done")

    async def stop_turn(self, section, persona):
        self.stopped.append((section, persona))
        if self.unready:
            self.unready -= 1
            return False
        for text in self.ran:
            self.gates[text].set()
        return True

    def type(self, text, client_id=None, now=False, caller=MASTER, **more):
        return lineup.add({"text": text, "client_id": client_id or text, "source": "web", **more}, caller, now)

    def lines(self):
        return [(line["text"], line["state"]) for line in lineup.listing()]

    async def finish(self, *texts):
        for text in texts:
            await self.until(lambda: text in self.gates)
            self.gates[text].set()
        await self.still()

    async def until(self, done):
        end = time.monotonic() + 10
        while time.monotonic() < end:
            if done():
                return
            await asyncio.sleep(0.002)
        raise AssertionError("it never came")

    async def still(self):
        for _ in range(20):
            await asyncio.sleep(0)


class TestOrder(Lane):
    def test_the_first_line_runs_at_once_and_the_rest_one_by_one(self):
        async def run():
            for text in ("one", "two", "three"):
                self.type(text)
            await self.still()
            self.assertEqual(self.lines(), [("one", "running"), ("two", "waiting"), ("three", "waiting")])
            await self.finish("one")
            self.assertEqual(self.ran, ["one", "two"])
            await self.finish("two", "three")

        asyncio.run(run())
        self.assertEqual(self.ran, ["one", "two", "three"])
        self.assertEqual(self.lines(), [])

    def test_the_same_line_twice_is_one_line(self):
        async def run():
            self.type("one")
            self.type("one")
            await self.still()
            self.type("one")
            await self.finish("one")
            db.add_message("web", "user", "one", {"section": "diablo", "client_id": "one"})
            db.add_message("web", "assistant", "Done.", {"section": "diablo", "client_id": "one"})
            self.assertIsNone(self.type("one"), "it was answered")
            await self.still()

        asyncio.run(run())
        self.assertEqual(self.ran, ["one"])

    def test_a_turn_of_another_client_goes_first(self):
        async def run():
            other = busy.start(brains.MAIN, "spoken aloud at his desk")
            self.type("typed")
            await self.still()
            self.assertEqual(self.ran, [])
            later = busy.start(brains.MAIN, "spoken aloud at his desk")
            busy.end(other)
            await self.still()
            self.assertEqual(self.ran, [], "a spoken line that waits for the brain goes before it")
            busy.end(later)
            await self.still()
            self.assertEqual(self.ran, ["typed"])
            await self.finish("typed")

        asyncio.run(run())

    def test_other_rooms_the_other_persona_and_background_runs_hold_nothing_up(self):
        async def run():
            deep = busy.start(brains.MAIN, brains.DEEP_ORIGIN)
            self.type("here")
            self.type("Milim, there")
            self.type("elsewhere", section="workout")
            await self.still()
            self.assertEqual(sorted(self.ran), ["Milim, there", "elsewhere", "here"])
            await self.finish(*list(self.ran))
            busy.end(deep)

        asyncio.run(run())

    def test_a_turn_that_never_ended_does_not_block_forever(self):
        async def run():
            key = busy.start(brains.MAIN, "telegram")
            busy.running[key]["since"] -= busy.MAX_AGE_S + 1
            self.type("typed")
            await self.finish("typed")

        asyncio.run(run())
        self.assertEqual(self.ran, ["typed"])


class TestChange(Lane):
    def busy_with(self, *texts):
        self.type("first")
        for text in texts:
            self.type(text)

    def test_a_waiting_line_is_changed_moved_and_taken_back(self):
        async def run():
            self.busy_with("a", "b", "c", "d")
            await self.still()
            lineup.change("a", text="a, better")
            lineup.change("d", before="a")
            lineup.change("b", before=None)
            lineup.remove("c")
            await self.finish("first", "d", "a, better", "b")

        asyncio.run(run())
        self.assertEqual(self.ran, ["first", "d", "a, better", "b"])

    def test_a_running_line_cannot_be_changed_any_more(self):
        async def run():
            self.busy_with()
            await self.still()
            for change in (lambda: lineup.change("first", text="x"), lambda: lineup.remove("first")):
                with self.assertRaises(lineup.Problem) as caught:
                    change()
                self.assertEqual(caught.exception.status, 409)
            with self.assertRaises(lineup.Problem) as caught:
                lineup.remove("nothing")
            self.assertEqual(caught.exception.status, 404)
            await self.finish("first")

        asyncio.run(run())

    def test_a_line_he_edits_does_not_start_and_keeps_its_place(self):
        async def run():
            self.busy_with("a", "b", "c")
            await self.still()
            lineup.change("a", held=True)
            await self.finish("first")
            self.assertEqual(self.ran, ["first", "b"])
            lineup.change("a", text="a, better", held=False)
            await self.finish("b", "a, better", "c")

        asyncio.run(run())
        self.assertEqual(self.ran, ["first", "b", "a, better", "c"])

    def test_send_now_stops_the_reply_and_goes_first(self):
        async def run():
            self.busy_with("a", "b")
            await self.still()
            await lineup.send_now("b")
            await self.still()
            self.assertEqual(self.ran, ["first", "b"])
            self.assertEqual(self.stopped, [("diablo", personas.DIABLO)])
            await self.finish("b", "a")

        asyncio.run(run())

    def test_send_now_with_nothing_running_stops_nothing(self):
        async def run():
            self.type("only")
            await lineup.send_now("only")
            await self.finish("only")

        asyncio.run(run())
        self.assertEqual((self.ran, self.stopped), (["only"], []))


    def test_two_lines_of_a_lane_never_run_at_once(self):
        self.preparing = 0.05

        async def run():
            self.busy_with("a")
            await self.still()
            await lineup.send_now("a")
            await self.still()
            self.assertEqual(self.lines(), [("a", "waiting"), ("first", "running")])
            await self.finish("a")

        asyncio.run(run())
        self.assertEqual(self.ran, ["first", "a"])

    def test_stop_with_nothing_running_says_so(self):
        self.unready = 1

        async def run():
            self.assertFalse(await lineup.stop("diablo"))
            self.assertEqual(lineup._stopping, set())

        asyncio.run(run())

    def test_a_running_line_keeps_its_lane(self):
        """Who gets a line without a name or a subject hangs on who answered last, and that runs out."""
        async def run():
            with mock.patch.object(personas, "recent", return_value=personas.MILIM):
                self.type("and the day after?")
                await self.still()
            self.assertEqual(personas.route("and the day after?"), personas.DIABLO)
            self.assertEqual(lineup.listing()[0]["persona"], personas.MILIM)
            self.type("Diablo, go on")
            await self.still()
            self.assertEqual(self.ran, ["and the day after?", "Diablo, go on"])
            await self.finish(*self.ran)

        asyncio.run(run())


class TestStop(Stream):
    """Stop, against the real brain and a fake CLI, while a turn is still being prepared."""

    def setUp(self):
        super().setUp()
        self.held = {}
        ask = brains._ask

        async def slow(conv, text, *args, **kwargs):
            if text in self.held:
                await self.held[text].wait()
            return await ask(conv, text, *args, **kwargs)

        for store in (busy.running, lineup._tasks):
            store.clear()
            self.addCleanup(store.clear)
        lineup._looking["soon"] = False
        for patch in (mock.patch.object(brains, "_ask", slow), mock.patch.object(lineup, "STOP_AGAIN_S", 0.002),
                      mock.patch.object(lineup, "run_line", server.run_queued), mock.patch.object(lineup, "stop_turn", server.stop_in),
                      mock.patch.object(busy, "ended", [lineup.look_soon]), mock.patch.object(liveturns, "ended", [lineup.look_soon]),
                      mock.patch.object(lineup, "elsewhere", return_value=False)):
            patch.start()
            self.addCleanup(patch.stop)

    def reply(self, client_id):
        return db.by_client_id(client_id, "diablo")[1]

    def test_it_ends_before_it_has_a_brain(self):
        async def run():
            self.held[ASK] = asyncio.Event()
            with self.claude(FakeClaude(lambda lines: "It is free.", tool=False)):
                task = asyncio.create_task(self.type(ASK))
                await self.until(lambda: liveturns.running)
                self.assertTrue(await lineup.stop("diablo"))
                self.held[ASK].set()
                await asyncio.wait_for(task, 5)

        asyncio.run(run())
        self.assertTrue(self.reply("c1")["meta"]["stopped"])

    def test_so_does_a_line_said_to_the_phone(self):
        async def run():
            self.held[ASK] = asyncio.Event()
            with self.claude(FakeClaude(lambda lines: "It is free.", tool=False)):
                task = asyncio.create_task(self.type(ASK, source="phone", persona="diablo"))
                await self.until(lambda: liveturns.running)
                self.assertTrue(await lineup.stop("diablo"))
                self.held[ASK].set()
                await asyncio.wait_for(task, 5)

        asyncio.run(run())
        self.assertTrue(self.reply("c1")["meta"]["stopped"])

    def test_a_spoken_line_after_it_is_left_alone(self):
        async def run():
            self.held[ASK] = asyncio.Event()
            cli = FakeClaude(lambda lines: "It is noon.")
            with self.claude(cli):
                typed = asyncio.create_task(self.type(ASK))
                await self.until(lambda: liveturns.running)
                self.assertTrue(await lineup.stop("diablo"))
                spoken = asyncio.create_task(self.type("What time is it?", client_id="v1", source="voice"))
                await asyncio.wait_for(cli.working.wait(), 5)
                self.held[ASK].set()
                await asyncio.sleep(0.05)
                cli.work.set()
                await asyncio.wait_for(asyncio.gather(typed, spoken), 5)

        asyncio.run(run())
        self.assertEqual(self.reply("v1")["text"], "It is noon.")
        self.assertTrue(self.reply("c1")["meta"]["stopped"])

    def test_send_now_stops_a_line_that_has_only_just_started(self):
        async def run():
            self.held[ASK] = asyncio.Event()
            with self.claude(FakeClaude(lambda lines: "It is noon.", tool=False)):
                for text, client_id in ((ASK, "c1"), ("What time is it?", "c2")):
                    lineup.add({"text": text, "client_id": client_id, "source": "web"}, MASTER)
                await self.until(lambda: lineup._tasks)
                await lineup.send_now("c2")
                self.held[ASK].set()
                await self.until(lambda: not lineup.listing())

        asyncio.run(run())
        self.assertTrue(self.reply("c1")["meta"]["stopped"])
        self.assertEqual(self.reply("c2")["text"], "It is noon.")


class TestPersona(Lane):
    COOK = "What can I cook for dinner?"

    def test_a_line_for_the_other_persona_does_not_wait_and_stops_nobody(self):
        self.assertEqual(personas.route(self.COOK), personas.MILIM)

        async def run():
            self.type("first")
            await self.still()
            self.type(self.COOK, now=True)
            await self.still()
            self.assertEqual(self.ran, ["first", self.COOK])
            await self.finish("first", self.COOK)

        asyncio.run(run())
        self.assertEqual(self.stopped, [])

    def test_a_reply_to_her_goes_to_her(self):
        hers = db.add_message("web", "assistant", "Soup, maybe.", {"section": "diablo", "persona": personas.MILIM})
        self.assertEqual(lineup.persona_of({"body": {"text": "why that one", "reply_to": hers}}), personas.MILIM)

    def test_an_edit_waits_for_whoever_answers_the_line_it_changes(self):
        async def run():
            live = liveturns.Live("diablo", "web", "old", 41, personas.MILIM)
            self.type("restart the example service", edits=41)
            await self.still()
            self.assertEqual(self.ran, [])
            await lineup.send_now("restart the example service")
            self.assertIn(("diablo", personas.MILIM), self.stopped)
            live.end("done")
            await self.finish("restart the example service")

        asyncio.run(run())


class TestAnswers(Lane):
    """What he was asked after he wrote a line that waited is not answered by it."""

    def setUp(self):
        super().setUp()
        db.listeners.append(questions.link)
        self.addCleanup(db.listeners.remove, questions.link)

    def plain(self):
        card = questions.ask("main", {"question": "Shall I remove the old lamp packages?", "command": "sudo pacman -Rns lampd"})
        blocks = questions.claim("main", 0)
        db.add_message("web", "assistant", questions.put("", blocks), {"section": "diablo", "objects": blocks})
        return card["id"]

    def test_only_a_line_that_waited_says_when_it_was_written(self):
        async def run():
            self.type("one")
            self.type("two")
            await self.finish("one", "two")

        before = time.time()
        asyncio.run(run())
        self.assertIsNone(self.written["one"])
        self.assertTrue(before <= self.written["two"] <= time.time())

    def test_nor_one_typed_while_the_question_was_not_in_a_reply_yet(self):
        card = questions.ask("main", {"question": "Shall I remove the old lamp packages?", "command": "sudo pacman -Rns lampd"})
        asked = questions.get(card["id"])
        self.assertEqual(questions.seen_at(asked), float("inf"))
        written = time.time()
        time.sleep(0.01)
        blocks = questions.claim("main", 0)
        db.add_message("web", "assistant", questions.put("", blocks), {"section": "diablo", "objects": blocks})
        self.assertLess(questions.stamp(asked), written)
        self.assertGreater(questions.seen_at(questions.get(card["id"])), written)
        found, _ = asyncio.run(server.answering_mod.match("main", "yes, do it", before=written))
        self.assertIsNone(found)
        self.assertEqual(questions.get(card["id"])["state"], "pending")

    def through_the_queue(self, asked_first):
        async def run():
            if asked_first:
                card = self.plain()
            key = busy.start(brains.MAIN, "telegram")
            self.type("yes, do it")
            await self.still()
            if not asked_first:
                await asyncio.sleep(0.01)
                card = self.plain()
            busy.end(key)
            await self.until(lambda: not lineup.listing())
            return questions.get(card)

        ask = mock.AsyncMock(return_value=brains.Turn(text="Fine.", backend="claude"))
        with mock.patch.object(lineup, "run_line", server.run_queued), mock.patch.object(brains, "ask", ask):
            return asyncio.run(run()), "\n".join(ask.await_args.kwargs["notes"])

    def test_a_yes_typed_before_the_question_is_no_yes_to_it(self):
        card, notes = self.through_the_queue(asked_first=False)
        self.assertEqual(card["state"], "pending")
        self.assertIn("no yes to anything you asked there", notes)

    def test_a_yes_typed_after_the_question_still_is_one(self):
        card, _ = self.through_the_queue(asked_first=True)
        self.assertEqual((card["state"], (card.get("answer") or {}).get("yes")), ("answered", True), card.get("why"))


class TestLost(Lane):
    def test_a_line_whose_turn_broke_off_stays_and_can_go_again(self):
        self.fails["one"] = HTTPException(status_code=502, detail="the agent failed")

        async def run():
            self.type("one")
            self.type("two")
            await self.finish("one")
            self.assertEqual(self.lines(), [("one", "failed"), ("two", "running")])
            self.assertEqual(lineup.listing()[0]["error"], "the agent failed")
            self.fails.clear()
            self.type("one")
            await self.finish("two")
            await self.finish("one")

        asyncio.run(run())
        self.assertEqual((self.ran, self.lines()), (["one", "two", "one"], []))

    def test_after_a_restart_waiting_lines_go_on_and_a_half_done_one_is_his_to_send(self):
        async def before():
            for text in ("half done", "waits"):
                self.type(text)
            await self.still()
            lineup._write("UPDATE queued_lines SET created = ? WHERE client_id = 'waits'", (time.time() - 3600,))
            db.add_message("web", "user", "half done", {"section": "diablo", "client_id": "half done"})

        with contextlib.suppress(asyncio.CancelledError):
            asyncio.run(before())
        self.assertEqual(dict(self.lines()), {"half done": "running", "waits": "waiting"})
        busy.running.clear()
        liveturns.running.clear()

        async def after():
            lineup.start(self.run_line, self.stop_turn, lambda: False)
            await self.still()
            self.assertEqual(self.lines(), [("half done", "failed"), ("waits", "running")])
            self.assertEqual(lineup.listing()[0]["error"], lineup.RESTARTED)
            self.assertIsNone(db.by_client_id("half done", "diablo")[0])
            await self.finish("waits")

        asyncio.run(after())
        self.assertEqual(self.ran, ["half done", "waits"])

    def test_after_an_outage_the_standby_may_have_answered_a_line_so_it_is_his_to_send(self):
        async def before():
            self.type("first")
            self.type("waits")
            await self.still()

        with contextlib.suppress(asyncio.CancelledError):
            asyncio.run(before())
        settings.set_setting(lineup.ALIVE, time.time() - lineup.GONE_S - 1)
        lineup.settle()
        self.assertEqual(self.lines(), [("first", "failed"), ("waits", "held")])

    def test_a_line_answered_just_before_the_restart_is_done(self):
        async def before():
            self.type("answered")
            await self.still()

        with contextlib.suppress(asyncio.CancelledError):
            asyncio.run(before())
        db.add_message("web", "assistant", "Done.", {"section": "diablo", "client_id": "answered"})
        lineup.settle()
        self.assertEqual(self.lines(), [])

    def test_a_device_he_revoked_sends_nothing(self):
        async def run():
            self.type("one", caller={"master": False, "device": {"id": 77, "name": "old laptop"}})
            await self.still()

        asyncio.run(run())
        self.assertEqual((self.ran, self.lines()), ([], [("one", "failed")]))

    def test_a_standby_answers_none_of_them(self):
        lineup.elsewhere.return_value = True

        async def run():
            self.type("one")
            await self.still()

        asyncio.run(run())
        self.assertEqual((self.ran, self.lines()), ([], [("one", "waiting")]))


class TestRoutes(Lane):
    def setUp(self):
        super().setUp()
        from fastapi.testclient import TestClient

        self.web = TestClient(server.app)
        self.key = busy.start(brains.MAIN, "telegram")

    def call(self, method, path, body=None, token="test-token"):
        return self.web.request(method, path, json=body, headers={"X-Diablo-Token": token})

    def test_every_route_and_what_the_pages_hear(self):
        self.assertEqual(self.call("GET", "/v1/queue", token="wrong").status_code, 403)
        for text in ("a", "b"):
            line = self.call("POST", "/v1/queue", {"text": text, "client_id": text}).json()["line"]
            self.assertEqual((line["text"], line["state"], line["section"]), (text, "waiting", "diablo"))
        self.assertEqual(self.call("PUT", "/v1/queue/b", {"before": "a"}).status_code, 200)
        self.assertEqual(self.call("PUT", "/v1/queue/a", {"text": "a2", "held": True}).json()["line"]["state"], "held")
        self.assertEqual([line["text"] for line in self.call("GET", "/v1/queue?section=diablo").json()["lines"]], ["b", "a2"])
        self.assertEqual(self.call("GET", "/v1/queue?section=workout").json()["lines"], [])
        self.assertEqual(self.call("DELETE", "/v1/queue/b").status_code, 200)
        self.assertEqual(self.call("DELETE", "/v1/queue/b").status_code, 404)
        last = [event for event in self.told if event["kind"] == "queue"][-1]
        self.assertEqual((last["section"], [line["text"] for line in last["lines"]]), ("diablo", ["a2"]))
        self.assertNotIn("device", last["lines"][0])
        self.assertEqual(self.call("POST", "/v1/queue", {"text": " ", "client_id": "c"}).status_code, 400)
        self.assertEqual(self.call("POST", "/v1/queue", {"text": "x", "client_id": "c", "section": "nowhere"}).status_code, 404)

    def test_the_last_change_can_send_it_at_once(self):
        for text in ("a", "b"):
            self.call("POST", "/v1/queue", {"text": text, "client_id": text})
        self.call("PUT", "/v1/queue/b", {"held": True})
        line = self.call("PUT", "/v1/queue/b", {"text": "b2", "held": False, "now": True}).json()["line"]
        self.assertEqual((line["text"], line["state"]), ("b2", "waiting"))
        self.assertEqual(self.lines(), [("b2", "waiting"), ("a", "waiting")])
        self.assertEqual(self.stopped, [("diablo", personas.DIABLO)])

    def test_a_line_names_its_files_and_leaves_out_one_that_is_gone(self):
        kept = {"id": "a" * 16, "name": "menu.pdf", "size": 9, "media_type": "application/pdf", "path": "/tmp/menu.pdf"}
        with mock.patch.object(lineup.files, "get", side_effect=lambda file_id: kept if file_id == kept["id"] else None):
            self.call("POST", "/v1/queue", {"text": "a", "client_id": "a", "attachments": [kept["id"], "b" * 16]})
            line = self.call("GET", "/v1/queue").json()["lines"][0]
        self.assertEqual((line["attachments"], [file["name"] for file in line["files"]]), ([kept["id"], "b" * 16], ["menu.pdf"]))
        self.assertNotIn("path", line["files"][0])

    def test_a_standby_lists_no_lines_it_will_never_run(self):
        self.call("POST", "/v1/queue", {"text": "a", "client_id": "a"})
        with mock.patch.object(lineup, "elsewhere", return_value=True), mock.patch.object(server.standby, "is_standby", return_value=True), \
                mock.patch.dict(server.standby._state, state="active"):
            self.assertEqual(self.call("GET", "/v1/queue").json()["lines"], [])

    def test_now_goes_through_the_real_chat_turn(self):
        self.assertEqual(self.call("POST", "/v1/queue", {"text": "a", "client_id": "a", "now": True}).json()["line"]["state"], "waiting")
        self.assertEqual(self.stopped, [("diablo", personas.DIABLO)])

        async def run():
            with mock.patch.object(lineup, "run_line", server.run_queued), \
                    mock.patch.object(brains, "ask", mock.AsyncMock(return_value=brains.Turn(text="Done.", backend="claude"))):
                busy.end(self.key)
                await self.until(lambda: not lineup.listing())

        with mock.patch.object(server.answering_mod, "match", mock.AsyncMock(return_value=(None, None))):
            asyncio.run(run())
        rows = db.get_messages(5)
        self.assertEqual([(m["role"], m["text"], m["source"]) for m in rows], [("user", "a", "web"), ("assistant", "Done.", "web")])


if __name__ == "__main__":
    unittest.main()
