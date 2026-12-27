"""What he lets each tool do (hub/permissions.py), with tools of the test's own."""

import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import devices, gate, permissions, questions, server, settings, toolcall, tools
from hub.part import ACT, MONEY, READ, SPEAK
from tests.test_outside import DONE, HEADERS, Case, tool


def boil_card(arguments):
    return {"question": "Shall I boil the kettle?", "yes": "Yes, boil the kettle", "no": "No, leave the kettle off"}


def light_card(arguments):
    return {"question": "Shall I turn on the kitchen light?", "yes": "Yes, turn the light on", "no": "No, leave the light off"}


def buy_card(arguments):
    return {"question": "Shall I buy a new kettle?", "yes": "Yes, buy the kettle", "no": "No, don't buy it"}


class TestPermissions(Case):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.dict(tools.BY_NAME, {"kettle_buy": tool("kettle_buy", MONEY, card="tests.test_permissions:buy_card"),
                                                          "kettle_boil": tool("kettle_boil", ACT, card="tests.test_permissions:boil_card"),
                                                          "kettle_light": tool("kettle_light", ACT, locked=True, card="tests.test_permissions:light_card")}))
        self.enterContext(mock.patch.object(tools, "LISTED", [tools.BY_NAME[name] for name in ("mail_look", "kettle_boil", "kettle_send", "kettle_buy", "kettle_light")]))
        self.client = TestClient(server.app, headers=HEADERS)

    def put(self, name, gate, his=True):
        with mock.patch.object(devices, "his", return_value=his):
            return self.client.put(f"/v1/permissions/{name}", json={"gate": gate})

    def test_the_list_has_what_does_something_and_the_ways_it_can_have(self):
        listed = {each["name"]: each for part in self.client.get("/v1/permissions").json()["parts"] for each in part["tools"]}
        self.assertEqual({name: (each["gate"], each["ways"]) for name, each in listed.items()}, {
            "kettle_boil": ("allow", ["allow", "ask", "never"]), "kettle_light": ("allow", ["allow", "ask", "never"]),
            "kettle_send": ("ask", ["ask", "never"]), "kettle_buy": ("ask", ["ask", "never"])})

    def test_a_tool_set_to_ask_asks_in_every_turn_and_runs_once_after_his_yes(self):
        self.say("Boil the kettle and turn on the light")
        self.assertEqual(self.run_tool(), "done")
        for name in ("kettle_boil", "kettle_light"):
            self.assertEqual(self.put(name, "ask").status_code, 200)
            DONE.clear()
            self.assertIn("Not run yet", self.run_tool(name))
            questions.choose(self.card(), [0], source="phone")
            self.assertEqual((self.run_tool(name), len(DONE)), ("done", 1))
            self.assertIn("Not run yet", self.run_tool(name))
            questions.cancel("main")
        self.assertEqual(self.asked, [])

    def test_one_that_asks_by_itself_only_sometimes_asks_here_the_other_times(self):
        guests = tool("kettle_party", lambda arguments: SPEAK if arguments.get("people") else ACT, asks=True)
        self.enterContext(mock.patch.dict(tools.BY_NAME, {"kettle_party": guests}))
        self.assertEqual((gate.waits(guests, {}, "main"), gate.waits(guests, {"people": ["Alex"]}, "main")), (False, False))
        self.put("kettle_party", "ask")
        self.assertEqual((gate.waits(guests, {}, "main"), gate.waits(guests, {"people": ["Alex"]}, "main")), (True, False))

    def test_one_that_always_asks_on_its_own_card_gets_no_second_one(self):
        own = tool("kettle_order", ACT, asks=True)
        self.enterContext(mock.patch.dict(tools.BY_NAME, {"kettle_order": own}))
        self.assertEqual((permissions.of(own), permissions.ways(own)), ("ask", ["ask", "never"]))
        self.assertEqual(self.run_tool("kettle_order"), "done")

    def test_a_sessions_tool_set_to_ask_runs_in_the_session_after_the_yes(self):
        self.put("kettle_boil", "ask")
        checked = []

        def check(name, arguments):
            checked.append(name)
            return gate.clear(tools.BY_NAME[name], arguments, toolcall.Call())
        ways = {"hub": lambda *_: self.fail("it ran in the hub"), "check": check}
        self.assertIn("Not run yet", self.run_tool(**ways))
        questions.choose(self.card(), [0], source="phone")
        self.assertEqual((self.run_tool(**ways), len(DONE), checked), ("done", 1, ["kettle_boil"] * 2))

    def test_a_blocked_tool_still_looks_things_up(self):
        both = tool("kettle_log", lambda arguments: READ if arguments.get("action") == "list" else ACT)
        self.enterContext(mock.patch.dict(tools.BY_NAME, {"kettle_log": both}))
        self.put("kettle_log", "never")
        self.assertEqual(self.run_tool("kettle_log", {"action": "list"}), "done")
        self.assertIn("Blocked", self.run_tool("kettle_log", {"action": "clear"}))
        press = tool("kettle_press", lambda arguments: READ, asks=True)
        self.enterContext(mock.patch.dict(tools.BY_NAME, {"kettle_press": press}))
        self.put("kettle_press", "never")
        self.assertIn("Blocked", self.run_tool("kettle_press"))

    def test_two_choices_at_once_are_both_kept(self):
        names = ["kettle_boil", "kettle_light", "kettle_send", "kettle_buy"]
        slow = settings.set_setting
        with mock.patch.object(settings, "set_setting", lambda *given: (time.sleep(0.02), slow(*given))), ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda name: permissions.choose(name, "never"), names))
        self.assertTrue(all(map(permissions.blocked, names)))

    def test_never_runs_nothing_and_puts_up_no_card(self):
        self.put("kettle_send", "never")
        self.assertIn("Blocked", self.run_tool("kettle_send", {"to": "Alex", "text": "hi"}))
        self.assertEqual((DONE, self.card()), ([], None))
        self.put("kettle_send", "ask")
        self.assertEqual(settings.get(permissions.KEY), "{}")

    def test_paying_is_never_allowed_as_a_whole(self):
        self.assertEqual(self.put("kettle_buy", "allow").status_code, 400)
        settings.set_setting(permissions.KEY, '{"kettle_buy": "allow"}')
        self.assertIn("Not run yet", self.run_tool("kettle_buy"))
        self.assertEqual(self.put("mail_look", "never").status_code, 404)

    def test_a_tool_of_the_api_brain_alone_is_not_there_to_choose(self):
        real = [each for each in tools.OWNERS if tools.BY_NAME[each].brain == "api"]
        self.assertIn("run_shell", real)
        with mock.patch.object(tools, "LISTED", [tools.BY_NAME[name] for name in real]):
            self.assertEqual(self.client.get("/v1/permissions").json()["parts"], [])
        self.assertEqual(self.put("run_shell", "never").status_code, 404)

    def test_only_he_changes_one_and_not_through_the_settings_either(self):
        self.assertEqual(self.put("kettle_boil", "ask", his=False).status_code, 403)
        self.assertEqual(self.client.put(f"/v1/settings/{permissions.KEY}", json={"value": "{}"}).status_code, 403)


if __name__ == "__main__":
    unittest.main()
