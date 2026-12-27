import json
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import answering, approval, chatapps, db, devices, gate, lockguard, mcp_server, questions, risky, server, standing, toolcall, tools
from hub.part import ACT, DOES, MONEY, PUBLISH, READ, SIGN_IN, SPEAK, Tool

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
DONE = []


def handler(name, arguments):
    DONE.append((name, arguments))
    return "done"


def worded(arguments):
    """The words a test tool asks him in: a tool of the hub says what it does for him, never its own name."""
    return {"question": "Shall I send the kettle's message?", "yes": "Yes, send the kettle's message", "no": "No, don't send it"}


def tool(name="kettle_send", does=SPEAK, **more):
    more.setdefault("card", "tests.test_gate:worded")
    return Tool(name=name, does=does, run="tests.test_gate:handler", label="the kettle", private=False, locked=False, loaded=0, package="hub", **more)


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db.init(str(Path(folder.name) / "diablo.db"))
        DONE.clear()
        sys.modules["tests.test_gate"] = sys.modules[__name__]
        for patch in (mock.patch.object(lockguard, "STATE", Path(folder.name)), mock.patch.object(devices, "get_config", return_value={"hub_token": TOKEN})):
            patch.start()
            self.addCleanup(patch.stop)

    def have(self, *listed):
        for patch in (mock.patch.dict(tools.BY_NAME, {each.name: each for each in listed}), mock.patch.dict(tools.OWNERS, {each.name: "brain" for each in listed})):
            patch.start()
            self.addCleanup(patch.stop)

    def run_tool(self, name="kettle_send", arguments=None, **more):
        return toolcall.run(name, {"to": "Alex Example", "text": "Tea at four?"} if arguments is None else arguments, toolcall.Call(**more))

    def card(self):
        return next(iter(questions.pending("main")), None)

    def yes(self, **more):
        return questions.choose(self.card(), [0], **more)


class TestWhatAToolDoes(unittest.TestCase):
    def test_every_tool_says_what_it_does(self):
        for each in tools.LISTED:
            self.assertTrue(callable(each.does) or each.does in DOES, f"{each.name} does not say what it does (does= in its tools.py, docs/components.md)")

    def test_only_these_ask_by_themselves(self):
        self.assertEqual({each.name for each in tools.LISTED if each.asks}, {"browser_act", "browser_hand_over", "order_add", "schedule_work", "purchase_quote", "connection_propose", "mail_send", "purchase_confirm", "calendar_create", "calendar_move", "calendar_cancel", "calendar_answer"})

    def test_one_that_has_not_said_counts_as_a_change(self):
        self.assertEqual(gate.does(tool(does=""), {}), ACT)


class TestHisYes(Case):
    def setUp(self):
        super().setUp()
        self.have(tool(to="to"))

    def test_a_read_and_a_change_run_with_no_question_and_no_look_at_the_database(self):
        self.have(tool("kettle_look", READ), tool("kettle_boil", ACT))
        with mock.patch.object(db, "read", side_effect=AssertionError), mock.patch.object(db, "write", side_effect=AssertionError):
            self.assertEqual((self.run_tool("kettle_look"), self.run_tool("kettle_boil")), ("done", "done"))

    def test_the_card_shows_everything_and_nothing_runs_before_his_yes(self):
        said = self.run_tool()
        self.assertIn("Not run yet", said)
        self.assertEqual(DONE, [])
        shown = questions.public(self.card())
        self.assertEqual(shown["question"], "Shall I send the kettle's message?")
        self.assertEqual([option["label"] for option in shown["options"]], ["Yes, send the kettle's message", "No, don't send it"])
        self.assertEqual(shown["approval"]["fields"], [{"label": "To", "value": "Alex Example"}, {"label": "Text", "value": "Tea at four?"}])
        self.assertTrue(shown["approval"]["always"])

    def test_his_yes_runs_it_once(self):
        self.run_tool()
        answered = self.yes()
        self.assertIn("Call kettle_send again now with exactly the same arguments, once.", questions.answer_line(answered))
        self.assertEqual(self.run_tool(), "done")
        self.assertIn("Not run yet", self.run_tool())
        self.assertEqual(len(DONE), 1)

    def test_other_arguments_ask_again(self):
        self.run_tool()
        self.yes()
        self.assertIn("Not run yet", self.run_tool(arguments={"to": "Alex Example", "text": "Tea at five?"}))
        self.assertEqual(DONE, [])

    def test_a_no_an_own_word_and_a_yes_with_a_change_run_nothing(self):
        for choices, text in (([1], ""), ([], "make it five"), ([0], "but at five")):
            self.run_tool()
            questions.choose(self.card(), choices, text)
            self.assertIn("Not run yet", self.run_tool())
            questions.cancel("main")
        self.assertEqual(DONE, [])

    def test_a_plain_yes_counts_however_he_gives_it(self):
        for said in ("yes", "ja", "go ahead", "yes please", "send it", "Yes, send it."):
            for give in (lambda: answering.record(self.card(), answering.Verdict("pick", [0], by="jev"), said, "voice"),
                         lambda: questions.choose(self.card(), [], said, "telegram")):
                self.run_tool()
                self.assertIn("again now with exactly the same arguments", questions.answer_line(give()))
                self.assertEqual(self.run_tool(), "done", said)

    def test_a_yes_with_more_in_it_is_none(self):
        for said in ("yes, but at five", "yes, to Sam", "yes, tomorrow", "no", "is that a yes?"):
            self.run_tool()
            questions.choose(self.card(), [], said, "telegram")
            self.assertIn("Not run yet", self.run_tool(), said)
            questions.cancel("main")
        self.assertEqual(DONE, [])

    def test_always_takes_no_words_and_ends_with_the_rule(self):
        self.run_tool()
        with self.assertRaises(questions.Problem):
            questions.choose(self.card(), [], "only this one", always=True)
        self.assertEqual(standing.listing(), [])
        questions.choose(self.card(), [], always=True)
        standing.revoke(standing.listing()[0]["id"])
        self.assertIn("Not run yet", self.run_tool())
        self.assertEqual(DONE, [])

    def test_always_covers_a_text_too_long_for_a_card(self):
        self.run_tool()
        questions.choose(self.card(), [], always=True)
        self.assertEqual(self.run_tool(arguments={"to": "Alex Example", "text": "x" * 5000}), "done")

    def test_his_yes_to_a_text_is_no_yes_to_the_command_in_it(self):
        self.have(tool("kettle_note"))
        self.run_tool("kettle_note", {"text": "Try this:\nsudo systemctl stop nginx\nThat helped."})
        self.yes(source="web")
        action = risky.found("Bash", {"command": "sudo systemctl stop nginx"})[0]
        self.assertIsNone(approval.given(action, "main"))

    def test_a_yes_wears_out(self):
        self.run_tool()
        self.yes(now=time.time() - gate.GOOD_S - 1)
        self.assertIn("Not run yet", self.run_tool())

    def test_two_at_once_spend_one_yes(self):
        self.run_tool()
        self.yes()
        with ThreadPoolExecutor(8) as pool:
            said = list(pool.map(lambda _: self.run_tool(), range(8)))
        self.assertEqual((said.count("done"), len(DONE)), (1, 1))

    def test_a_tool_that_did_nothing_gives_the_yes_back_and_one_that_failed_does_not(self):
        self.run_tool()
        self.yes()
        with mock.patch.object(sys.modules[__name__], "handler", side_effect=gate.NotDone("no water")):
            self.assertEqual(self.run_tool(), "not done: no water")
        with mock.patch.object(sys.modules[__name__], "handler", side_effect=RuntimeError("broke")), self.assertRaises(RuntimeError):
            self.run_tool()
        self.assertIn("Not run yet", self.run_tool())

    def test_always_holds_for_that_tool_and_that_one_only(self):
        self.have(tool("kettle_other", to="to"))
        self.run_tool()
        questions.choose(self.card(), [], always=True)
        self.assertEqual((self.run_tool(), self.run_tool(arguments={"to": "Alex Example", "text": "Another"})), ("done", "done"))
        self.assertIn("Not run yet", self.run_tool(arguments={"to": "Sam Example", "text": "Another"}))
        self.assertIn("Not run yet", self.run_tool("kettle_other"))
        rule = standing.public(standing.listing()[0])
        self.assertEqual(rule["label"], "Write to Alex Example with the kettle")
        standing.revoke(rule["id"])
        self.assertIn("Not run yet", self.run_tool(arguments={"to": "Alex Example", "text": "A third"}))

    def test_the_brain_cannot_offer_an_always_for_a_tool(self):
        asked = questions.ask("main", {"question": "Shall I ask Alex over for tea?", "options": ["Yes, ask Alex over", "No, don't ask Alex"], "approval": {"kind": "speak", "target": "kettle_send", "detail": "Alex Example", "fields": [{"label": "To", "value": "x"}]}})
        self.assertFalse(asked["approval"]["always"])

    def test_one_card_a_turn(self):
        self.run_tool(turn="t1")
        self.assertIn("one at a time", self.run_tool(arguments={"to": "Sam Example", "text": "x"}, turn="t1"))
        self.assertEqual(len(questions.pending("main")), 1)


class TestKinds(Case):
    def test_money_publishing_and_signing_in_take_a_device_of_his(self):
        for kind in (MONEY, PUBLISH, SIGN_IN):
            self.have(tool(does=kind, to="to"))
            self.run_tool()
            card = self.card()
            self.assertEqual(card["approval"]["always"], kind != MONEY)
            mark = questions.by_machine.set(True)
            with self.assertRaises(questions.Problem):
                questions.choose(card, [0])
            questions.by_machine.reset(mark)
            questions.choose(card, [0])
            self.assertEqual(self.run_tool(), "done")
        self.assertIsNone(standing.scope(MONEY, "kettle_send", "Alex Example"))

    def test_paying_is_never_said_yes_to_in_a_chat_app(self):
        self.have(tool(does=MONEY))
        self.run_tool(arguments={"thing": "the blue one"})
        self.assertTrue(questions.public(self.card())["money"])
        with chatapps.answering_there(), self.assertRaises(questions.Problem):
            self.yes()
        self.yes()
        self.assertEqual(self.run_tool(arguments={"thing": "the blue one"}), "done")

    def test_what_it_does_may_hang_on_the_arguments(self):
        self.have(tool(does=lambda arguments: SPEAK if arguments.get("send") else READ))
        self.assertEqual(self.run_tool(arguments={}), "done")
        self.assertIn("Not run yet", self.run_tool(arguments={"send": True}))

    def test_one_that_cannot_say_what_it_does_does_not_run(self):
        self.have(tool(does=lambda arguments: arguments["missing"]))
        self.assertIn("cannot tell", self.run_tool())
        self.have(tool(does="nonsense"))
        self.assertIn("cannot tell", self.run_tool())
        self.assertEqual(DONE, [])

    def test_a_card_of_its_own_asks_again_when_it_reads_differently(self):
        total = {"now": "120"}
        self.have(tool(does=MONEY, card="tests.test_gate:priced"))
        with mock.patch.object(sys.modules[__name__], "priced", lambda arguments: {"question": "Order the tea?", "yes": "Yes, order the tea", "no": "No, don't order it", "fields": [{"label": "Total", "value": total["now"]}]}, create=True):
            self.run_tool()
            self.assertEqual(self.card()["question"], "Order the tea?")
            self.yes()
            total["now"] = "180"
            self.assertIn("Not run yet", self.run_tool())
            self.yes()
            self.assertEqual(self.run_tool(), "done")


class TestTheCard(Case):
    def shown(self, arguments):
        self.have(tool())
        said = self.run_tool(arguments=arguments)
        return said, (self.card() or {}).get("approval")

    def test_a_long_text_stands_in_the_body_as_it_is(self):
        text = "Hello,\n\nTea at four?\n\nDiablo"
        _, shown = self.shown({"to": "Alex", "text": text})
        self.assertEqual((shown["fields"], shown["body"]), ([{"label": "To", "value": "Alex"}], text))

    def test_nothing_is_left_out(self):
        for arguments in ({"to": "Alex", "text": "", "copy": ["a", "b"]}, {"To": "Alex", "to": "Sam"}, {str(n): "x" for n in range(9)}, {"x\u202ey": "z"}, {"blind": "a\nb"}, {}):
            _, shown = self.shown(arguments)
            told = json.dumps(shown, ensure_ascii=False)
            for name, value in arguments.items():
                self.assertIn(gate.spelled(name).replace("\\", "\\\\").lower(), told.lower())
            self.assertTrue(shown["fields"] or shown["body"])
            questions.cancel("main")

    def test_what_cannot_be_seen_is_written_out(self):
        _, shown = self.shown({"text": "Hi\u202e there\u200b"})
        self.assertEqual(shown["body"], "Hi\\u202e there\\u200b")

    def test_too_much_for_a_card_is_not_asked(self):
        said, _ = self.shown({"text": "x" * 4000})
        self.assertIn("cannot be asked", said)
        self.assertIsNone(self.card())

    def test_more_than_telegram_can_hold_is_not_asked(self):
        said, _ = self.shown({**{f"line {n}": "y" * 190 for n in range(5)}, "text": "x\n" * 1400})
        self.assertIn("cannot be asked", said)

    def test_a_question_that_would_be_cut_is_not_asked_and_what_a_card_hides_is_written_out(self):
        own = {"question": "Order the tea?" + " and more" * 40, "yes": "Yes, order the tea", "no": "No, don't order it", "fields": [{"label": "Total", "value": "120"}]}
        self.have(tool(does=MONEY, card="tests.test_gate:priced"))
        with mock.patch.object(sys.modules[__name__], "priced", lambda arguments: own, create=True):
            self.assertIn("cannot be asked", self.run_tool())
            own.update(question="Order\u202e the tea?", fields=[{"label": "Total", "value": "12\u200b0"}])
            self.run_tool()
        self.assertEqual((self.card()["question"], self.card()["approval"]["fields"][0]["value"]), ("Order\\u202e the tea?", "12\\u200b0"))

    def test_clients_hear_that_it_has_to_be_read_in_full(self):
        self.shown({"text": "a\nb"})
        self.assertTrue(questions.public(self.card())["exact"])


class TestFromASession(Case):
    def setUp(self):
        super().setUp()
        self.have(tool(to="to"), tool("kettle_boil", ACT))
        self.client = TestClient(server.app)

    def post(self, url, headers=None, json=None, timeout=None):
        return self.client.post("/v1/gate/run", headers=HEADERS, json=json)

    def call(self, name="kettle_send"):
        with mock.patch.object(mcp_server.httpx, "post", side_effect=self.post) as asked, mock.patch.dict("os.environ", {"DIABLO_TURN": "t1", "DIABLO_CONVERSATION": "main"}):
            said = mcp_server.call(name, {"to": "Alex Example", "text": "Tea?"})
        return said, asked.call_count

    def test_only_a_call_that_needs_his_yes_goes_to_the_hub(self):
        self.assertEqual(self.call("kettle_boil"), ("done", 0))
        said, asked = self.call()
        self.assertEqual((asked, "Not run yet" in said, self.card()["turn"]), (1, True, "t1"))
        self.yes()
        self.assertEqual(self.call(), ("done", 1))
        self.assertIn("Not run yet", self.call()[0])

    def test_with_the_hub_away_nothing_runs(self):
        with mock.patch.object(mcp_server.httpx, "post", side_effect=mcp_server.httpx.ConnectError("down")):
            self.assertIn("not run", mcp_server.call("kettle_send", {"text": "x"}))
        self.assertEqual(DONE, [])

    def test_only_the_hubs_token_may_run_one(self):
        with mock.patch.object(server.devices, "authorized", return_value={"master": False, "device": {"id": 1, "name": "phone", "waits": None}}):
            self.assertEqual(self.client.post("/v1/gate/run", headers=HEADERS, json={"tool": "kettle_send"}).status_code, 403)

    def test_a_locked_desk_is_refused_there_too(self):
        lockguard.arm("main", lockguard.Guard(kind="desk", screen="locked", restricted=True, origin="voice", host="deskbox"))
        said = self.client.post("/v1/gate/run", headers=HEADERS, json={"tool": "kettle_send", "arguments": {"text": "x"}}).json()["text"]
        self.assertNotIn("Not run yet", said)
        self.assertIsNone(self.card())


if __name__ == "__main__":
    unittest.main()
