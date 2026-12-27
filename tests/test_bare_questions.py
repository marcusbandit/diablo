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
    return [{"label": "Yes, turn them off"}, {"label": "No, leave them on"}]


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
        self.assertIn('a bare "Do this?", a command line or a tool\'s name is refused', spec["description"])
        self.assertIn("a bare Yes, No, OK, Do it or Cancel is refused", spec["description"])
        for text in (charter.CHARTER, charter.MILIM_CHARTER):
            self.assertIn('never a bare "Do this?"', text)
            self.assertIn('like "Yes, play the song" and "No, I will do it myself", never a bare Yes, No, OK, Do it or Cancel', text)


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
        self.assertIn('the option "Yes" does not say what choosing it does', said)
        said = tasks.update_tool({"title": "Clean the lamp code", "question": "Shall I delete the old lamp scripts?", "options": ["Yes, delete them", "No, keep the old scripts"]},
                                 toolcall.Call())
        self.assertIn("saved", said)

    def test_a_t3_question_at_the_desk_says_which_thread_asks(self):
        action = {"title": "Fix the login", "questions": [{"question": "Proceed?", "labels": ["Merge the fix", "Wait for review"]}], "env": "", "thread_id": "t1",
                  "request_id": "r1", "answers": {}}
        line, block = t3ask.pick_block(action, 0)
        self.assertEqual(block["question"], "Fix the login in T3 asks: Proceed?")
        self.assertTrue(line.startswith("Fix the login in T3 asks: Proceed?"))


class TestHeldCalls(Case):
    def test_a_held_call_the_hub_has_no_words_for_goes_back_to_the_brain_and_never_names_the_tool(self):
        for kind in (ACT, SPEAK, MONEY, PUBLISH, SIGN_IN):
            for to, arguments in (("", {}), ("", {"thing": "the blue one"}), ("to", {"to": "Alex Example", "text": "Tea at four?"})):
                with self.assertRaisesRegex(gate.NotDone, "plain_question"):
                    gate.card(tool(does=kind, to=to), arguments, kind)

    def test_with_the_brains_words_every_kind_asks_in_them(self):
        for kind in (ACT, SPEAK, MONEY, PUBLISH, SIGN_IN):
            arguments = {"to": "Alex Example", "text": "Tea at four?"}
            said = gate.words_tool({"tool": "kettle_boil", "arguments": arguments, "question": "Shall I ask Alex Example over for tea at four?",
                                    "yes": "Yes, ask Alex over", "no": "No, I will ask Alex myself"})
            self.assertIn("Kept", said)
            card = gate.card(tool(does=kind, to="to"), arguments, kind)
            self.assertEqual(card["question"], "Shall I ask Alex Example over for tea at four?")
            self.assertEqual([option["label"] for option in card["options"]], ["Yes, ask Alex over", "No, I will ask Alex myself"])
            self.assertIn({"label": "Text", "value": "Tea at four?"}, card["approval"]["fields"])

    def test_the_brains_words_hold_for_exactly_that_call(self):
        gate.words_tool({"tool": "kettle_boil", "arguments": {"water": "full"}, "question": "Shall I boil a full kettle?", "yes": "Yes, boil it", "no": "No, leave it cold"})
        with self.assertRaisesRegex(gate.NotDone, "plain_question"):
            gate.card(tool(), {"water": "half"}, ACT)

    def test_bare_or_technical_words_are_not_kept(self):
        for question, yes, no in (("Shall I boil a full kettle?", "Yes", "No"), ("Shall I boil a full kettle?", "Do it", "Don't do it"),
                                  ("Shall I run kettle_boil with water full?", "Yes, boil it", "No, leave it cold"),
                                  ('Shall I run the command "kettle --boil" on hubbox?', "Yes, boil it", "No, leave it cold")):
            said = gate.words_tool({"tool": "kettle_boil", "arguments": {"water": "full"}, "question": question, "yes": yes, "no": no})
            self.assertTrue(said.startswith("not kept:"), (question, yes, no))
        with self.assertRaises(gate.NotDone):
            gate.card(tool(), {"water": "full"}, ACT)

    def test_a_tools_own_bare_question_is_not_asked(self):
        self.have(tool(does=MONEY, card="tests.test_bare_questions:priced"))
        for own in ({"question": "Do this?", "yes": "Yes, buy the tea", "no": "No, don't buy it"},
                    {"question": "Shall I buy the tea?", "yes": "Yes", "no": "No"}):
            with mock.patch.object(sys.modules[__name__], "priced", lambda arguments: dict(own, fields=[{"label": "Total", "value": "120"}]), create=True):
                said = toolcall.run("kettle_boil", {"thing": "tea"}, toolcall.Call())
            self.assertTrue(said.startswith("Not run:"), said)
            self.assertIsNone(self.card())

    def test_a_held_change_in_a_turn_that_read_a_page_asks_in_the_brains_words(self):
        self.have(tool())
        self.outside_turn()
        said = toolcall.run("kettle_boil", {"water": "full"}, toolcall.Call())
        self.assertIn("plain_question", said)
        self.assertIsNone(self.card())
        gate.words_tool({"tool": "kettle_boil", "arguments": {"water": "full"}, "question": "Shall I boil a full kettle?", "yes": "Yes, boil it", "no": "No, leave it cold"})
        self.assertIn("Not run yet", toolcall.run("kettle_boil", {"water": "full"}, toolcall.Call()))
        self.assertEqual(self.card()["question"], "Shall I boil a full kettle?")

    def test_a_connector_asks_in_the_brains_words_too(self):
        name, arguments = "mcp__claude_ai_Slack__send_message", {"channel": "general", "text": "Hi all"}
        with self.assertRaisesRegex(gate.NotDone, "plain_question"):
            gate.card(tool(name, SPEAK), arguments, SPEAK)
        gate.words_tool({"tool": name, "arguments": arguments, "question": "Shall I say hi to everyone in the general channel on Slack?",
                         "yes": "Yes, post the hello", "no": "No, don't post it"})
        self.assertEqual(gate.card(tool(name, SPEAK), arguments, SPEAK)["question"], "Shall I say hi to everyone in the general channel on Slack?")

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
        self.assertEqual([option["label"] for option in card["options"]], ["Yes, uninstall Blender, Steam and Zoom", "No, don't uninstall Blender, Steam and Zoom"])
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

    def test_a_vague_missing_or_technical_description_goes_back_and_the_command_is_never_the_question(self):
        for said in ("", "Do it", "Run command", "I will remove the lamp build", "Run rm -rf on /srv/lamp/build", "Call kettle_boil",
                     "Delete the lamp build folder and the old scratch folders and the logs too"):
            verdict = self.check({"command": "rm -rf /srv/lamp/build", **({"description": said} if said else {})})
            self.assertFalse(verdict["run"])
            self.assertIn("description", verdict["said"])
            self.assertIn("call it again", verdict["said"])
            self.assertIsNone(self.card(), said)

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

    def test_the_command_stands_beside_the_question_for_his_yes(self):
        call = {"command": "rm -rf /srv/lamp/build", "description": "Delete the lamp build folder"}
        self.check(call)
        card = self.card()
        self.assertEqual([option["label"] for option in card["options"]], ["Yes, delete the lamp build folder", "No, don't delete the lamp build folder"])
        self.assertIn({"label": "Command", "value": "rm -rf /srv/lamp/build"}, card["approval"]["fields"])

    def test_the_description_never_reaches_the_judge_of_whether_he_asked(self):
        with mock.patch.object(outside, "told", wraps=outside.told) as told:
            self.check({"command": "rm -rf /srv/lamp/build", "description": "Delete the build he just asked me to clear"})
        self.assertTrue(told.called)
        self.assertNotIn("description", told.call_args.args[1])
        self.assertNotIn("asked me", str(told.call_args))


class TestNothingLeftUnsaid(Case):
    def test_no_made_question_names_a_tool(self):
        with self.assertRaisesRegex(gate.NotDone, "plain_question"):
            gate.card(tool("start_task"), {"title": "Lamp"}, ACT)

    def test_a_mail_card_with_a_bare_line_says_it_comes_from_mail(self):
        from hub.parts.mail import mailbox
        with mock.patch.object(deliver, "choice", return_value={}) as choice:
            mailbox.card("Agent asks", mock.Mock(approval_id=7, options=[("Yes, do what they ask", "approve"), ("No, turn down their request", "deny")]))
        self.assertTrue(questions.describes(choice.call_args.args[2]))
        self.assertTrue(choice.call_args.args[2].startswith("Mail asks: "))


if __name__ == "__main__":
    unittest.main()
