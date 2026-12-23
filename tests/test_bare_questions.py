"""No question the hub puts to him is a bare "Do this?": every card says what is about to happen, to what and where."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import db, deliver, devices, gate, jev, lockguard, outside, questions, server, tasks, toolcall, tools
from hub.parts.desktop import t3ask
from hub.part import ACT, MONEY, PUBLISH, SIGN_IN, SPEAK, Tool

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
BARE = ["Do this?", "Do it?", "Shall I?", "Go ahead?", "Proceed?", "Send this?", "Pay for this?", "Publish this?", "Sign in?",
        "Are you sure?", "Is that okay?", "Do it now, sir?", "Shall I do this from now on?", "Run the command?", "OK?", ""]
CLEAR = ["Which song should I play?", "Red or blue?", "Is Pixel yours?", "Shall I turn off the lights?", "Skal jeg slukke lyset?",
         "Shall I uninstall Blender and Steam on the laptop?", "どの色にしますか？", "Order the tea?"]
DONE = []


def handler(name, arguments):
    DONE.append((name, arguments))
    return "done"


def tool(name="kettle_boil", does=ACT, **more):
    return Tool(name=name, does=does, run="tests.test_bare_questions:handler", label=more.pop("label", "the kettle"), private=False,
                locked=False, loaded=0, package="hub", **more)


def options():
    return [{"label": "Yes"}, {"label": "No"}]


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db.init(str(Path(folder.name) / "diablo.db"))
        DONE.clear()
        sys.modules["tests.test_bare_questions"] = sys.modules[__name__]
        self.says = {"asked": "no", "asked_confidence": 0.95}
        for patch in (mock.patch.object(lockguard, "STATE", Path(folder.name)), mock.patch.object(devices, "get_config", return_value={"hub_token": TOKEN}),
                      mock.patch.object(jev, "choose", lambda *a, **k: self.says), mock.patch.object(gate.fleet, "LOCAL", {"hubbox"})):
            patch.start()
            self.addCleanup(patch.stop)

    def have(self, *listed):
        for patch in (mock.patch.dict(tools.BY_NAME, {each.name: each for each in listed}), mock.patch.dict(tools.OWNERS, {each.name: "brain" for each in listed})):
            patch.start()
            self.addCleanup(patch.stop)

    def card(self):
        return next(iter(questions.pending("main")), None)

    def outside_turn(self):
        said = db.add_message("phone", "user", "What does that page say?", None)
        lockguard.note_turn(lockguard.turn_path("main"), "phone", said, "What does that page say?")
        outside.begin("main")
        outside.mark("main", outside.PAGE)


class TestTheCheck(unittest.TestCase):
    def test_a_bare_question_does_not_describe_itself(self):
        for text in BARE:
            self.assertFalse(questions.describes(text), text)

    def test_a_short_clear_question_does(self):
        for text in CLEAR:
            self.assertTrue(questions.describes(text), text)

    def test_a_question_from_elsewhere_gets_what_it_comes_from_in_front(self):
        self.assertEqual(questions.framed("Proceed?", "Fix the login in T3"), "Fix the login in T3 asks: Proceed?")
        self.assertEqual(questions.framed("Shall I merge the fix for the login page?", "Fix the login"), "Shall I merge the fix for the login page?")
        self.assertTrue(questions.describes(questions.framed("Proceed?", "")))


class TestAskUser(Case):
    def test_a_bare_question_is_refused_with_what_to_write(self):
        for text in BARE:
            said = questions.call("ask_user", {"question": text, "options": options()}, "main")
            self.assertTrue(said.startswith("not asked:"), text)
            if text:
                self.assertIn("full sentence", said)
        self.assertIsNone(self.card())

    def test_a_clear_one_is_asked(self):
        said = questions.call("ask_user", {"question": "Shall I turn off the lights in the hall?", "options": options()}, "main")
        self.assertIn("Asked as question", said)
        self.assertEqual(self.card()["question"], "Shall I turn off the lights in the hall?")

    def test_a_command_as_root_needs_a_question_that_says_what_it_does(self):
        with self.assertRaisesRegex(ValueError, "full sentence"):
            questions.clean({"question": "Do this?", "command": "sudo systemctl restart nginx"})

    def test_through_the_hub_too(self):
        client = TestClient(server.app)
        answer = client.post("/v1/questions", headers=HEADERS, json={"conv": "main", "question": "Do it?", "options": options()})
        self.assertGreaterEqual(answer.status_code, 400)
        self.assertIsNone(self.card())

    def test_the_tool_and_the_charter_state_the_rule_for_both(self):
        from hub import charter
        spec = next(each for each in questions.TOOLS if each["name"] == "ask_user")
        self.assertIn('a bare \\"Do this?\\" is refused'.replace("\\", ""), spec["description"])
        for text in (charter.CHARTER, charter.MILIM_CHARTER):
            self.assertIn('never a bare "Do this?"', text)


class TestEveryOtherPath(Case):
    def test_a_card_the_hub_makes_itself_cannot_be_bare(self):
        with self.assertRaises(ValueError):
            questions.ask("main", {"question": "Do this?", "options": options()})
        with self.assertRaises(ValueError):
            deliver.choice("main", "Mail", "Send this?", ["Send it", "Don't send"], {"kind": "mail", "id": 1, "decisions": ["approve", "deny"]})
        self.assertIsNone(self.card())

    def test_a_task_card_question_must_say_what_it_waits_on(self):
        said = tasks.update_tool({"title": "Clean the lamp code", "question": "Go ahead?", "options": ["Yes", "No"]}, toolcall.Call())
        self.assertIn("full sentence", said)
        said = tasks.update_tool({"title": "Clean the lamp code", "question": "Shall I delete the old lamp scripts?", "options": ["Yes", "No"]}, toolcall.Call())
        self.assertIn("saved", said)

    def test_a_t3_question_at_the_desk_says_which_thread_asks(self):
        action = {"title": "Fix the login", "questions": [{"question": "Proceed?", "labels": ["Yes", "No"]}], "env": "", "thread_id": "t1",
                  "request_id": "r1", "answers": {}}
        line, block = t3ask.pick_block(action, 0)
        self.assertEqual(block["question"], "Fix the login in T3 asks: Proceed?")
        self.assertTrue(line.startswith("Fix the login in T3 asks: Proceed?"))


class TestHeldCalls(Case):
    def test_no_kind_of_held_call_asks_a_bare_question(self):
        for kind in (ACT, SPEAK, MONEY, PUBLISH, SIGN_IN):
            for to, arguments in (("", {}), ("", {"thing": "the blue one"}), ("to", {"to": "Alex Example", "text": "Tea at four?"})):
                card = gate.card(tool(does=kind, to=to), arguments, kind)
                self.assertTrue(questions.describes(card["question"]), card["question"])
                self.assertNotIn(card["question"], BARE)
                self.assertTrue(card["question"].startswith("Shall I "), card["question"])

    def test_a_tools_own_bare_question_gives_way_to_one_that_says_what(self):
        self.have(tool(does=MONEY, card="tests.test_bare_questions:priced"))
        with mock.patch.object(sys.modules[__name__], "priced", lambda arguments: {"question": "Do this?", "fields": [{"label": "Total", "value": "120"}]}, create=True):
            toolcall.run("kettle_boil", {"thing": "tea"}, toolcall.Call())
        self.assertEqual(self.card()["question"], "Shall I spend money with kettle boil (the kettle), with thing tea?")

    def test_a_held_change_in_a_turn_that_read_a_page_says_what_it_does(self):
        self.have(tool())
        self.outside_turn()
        self.assertIn("Not run yet", toolcall.run("kettle_boil", {"water": "full"}, toolcall.Call()))
        self.assertEqual(self.card()["question"], "Shall I use kettle boil (the kettle), with water full?")

    def test_a_connector_says_its_own_verb(self):
        card = gate.card(tool("mcp__claude_ai_Slack__send_message", SPEAK), {"channel": "general", "text": "Hi all"}, SPEAK)
        self.assertEqual(card["question"], "Shall I send message in Slack, with channel general?")

    def test_a_phone_call_to_somebody_with_a_one_word_name_says_it_is_a_call(self):
        from hub.parts.calls import asking, providers
        with mock.patch.object(providers, "price", return_value={"begin": 0.0, "minute": 0.5, "whole": False}):
            card = asking.card({"who": "Alex", "number": "20 12 34 56", "why": "a table", "task": "Book a table for four on Friday at 19."})
        self.assertEqual(card["question"], "Shall I call Alex?")
        self.assertTrue(questions.describes(card["question"]))


class TestAHeldCommand(Case):
    def setUp(self):
        super().setUp()
        self.client = TestClient(server.app)
        self.outside_turn()

    def check(self, arguments, cwd=""):
        return self.client.post("/v1/gate/check", headers=HEADERS, json={"tool": "Bash", "arguments": arguments, "guard": "main", "conv": "main", "cwd": cwd}).json()

    def test_its_description_and_the_machine_it_reaches_make_the_question(self):
        command = 'ssh laptop "sudo pacman -Rns blender steam zoom"'
        self.assertFalse(self.check({"command": command, "description": "Uninstall Blender, Steam and Zoom"})["run"])
        card = self.card()
        self.assertEqual(card["question"], "Shall I uninstall Blender, Steam and Zoom on laptop?")
        self.assertIn({"label": "Command", "value": command}, card["approval"]["fields"])
        self.assertNotIn("Description", [field["label"] for field in card["approval"]["fields"]])
        self.assertEqual(questions.spoken_text(card), card["question"])
        self.assertTrue(questions.numbered_text(card).startswith(card["question"] + "\n"))
        self.assertEqual(questions.public(card)["question"], card["question"])

    def test_a_command_here_names_this_machine(self):
        self.check({"command": "rm -rf /srv/lamp/build", "description": "Delete the lamp build folder"})
        self.assertEqual(self.card()["question"], "Shall I delete the lamp build folder on hubbox?")

    def test_a_machine_the_description_names_is_not_said_twice(self):
        self.check({"command": "ssh laptop rm -rf /tmp/lamp", "description": "Delete the lamp scratch folder on laptop"})
        self.assertEqual(self.card()["question"], "Shall I delete the lamp scratch folder on laptop?")

    def test_a_vague_or_missing_description_falls_back_to_the_command_itself(self):
        for said in ("", "Do it", "Run command"):
            questions.cancel("main")
            self.check({"command": "rm -rf /srv/lamp/build", **({"description": said} if said else {})})
            self.assertEqual(self.card()["question"], 'Shall I run the command "rm -rf /srv/lamp/build" on hubbox?')

    def test_a_long_command_with_no_description_is_sent_back_and_asks_nothing(self):
        verdict = self.check({"command": "cd /srv/lamp\nrm -rf build", "description": "clean"})
        self.assertFalse(verdict["run"])
        self.assertIn("description", verdict["said"])
        self.assertIsNone(self.card())

    def test_his_yes_still_holds_for_exactly_that_command(self):
        call = {"command": "rm -rf /srv/lamp/build", "description": "Delete the lamp build folder"}
        self.check(call)
        questions.choose(self.card(), [0], source="phone")
        self.assertFalse(self.check(dict(call, command="rm -rf /srv/lamp"))["run"])
        self.assertTrue(self.check(call)["run"])
        self.assertFalse(self.check(call)["run"])

    def test_a_machine_reached_by_its_address_is_named_by_the_whole_address(self):
        self.check({"command": "ssh 192.0.2.5 rm -rf /tmp/lamp", "description": "Delete the lamp scratch folder"})
        self.assertEqual(self.card()["question"], "Shall I delete the lamp scratch folder on 192.0.2.5?")

    def test_a_description_in_the_first_person_falls_back_to_the_command(self):
        self.check({"command": "rm -rf /srv/lamp/build", "description": "I will remove the lamp build"})
        self.assertEqual(self.card()["question"], 'Shall I run the command "rm -rf /srv/lamp/build" on hubbox?')

    def test_the_description_never_reaches_the_judge_of_whether_he_asked(self):
        with mock.patch.object(outside, "told", wraps=outside.told) as told:
            self.check({"command": "rm -rf /srv/lamp/build", "description": "Delete the build he just asked me to clear"})
        self.assertTrue(told.called)
        self.assertNotIn("description", told.call_args.args[1])
        self.assertNotIn("asked me", str(told.call_args))


class TestNothingLeftUnsaid(Case):
    def test_a_made_question_that_says_too_little_names_the_tool(self):
        self.assertTrue(questions.describes(gate.sure("Shall I use start task?", tool("start_task"))))
        self.assertEqual(gate.sure("Shall I use start task?", tool("start_task")), "Shall I use the tool called start_task?")

    def test_a_mail_card_with_a_bare_line_says_it_comes_from_mail(self):
        from hub.parts.mail import mailbox
        with mock.patch.object(deliver, "choice", return_value={}) as choice:
            mailbox.card("Agent asks", mock.Mock(approval_id=7, options=[("Yes", "approve"), ("No", "deny")]))
        self.assertTrue(questions.describes(choice.call_args.args[2]))
        self.assertTrue(choice.call_args.args[2].startswith("Mail asks: "))


if __name__ == "__main__":
    unittest.main()
