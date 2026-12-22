"""What he lets each tool do (hub/permissions.py), with tools of the test's own."""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import devices, gate, permissions, questions, server, settings, tools
from hub.part import ACT, MONEY, SPEAK
from tests.test_outside import DONE, HEADERS, Case, tool


class TestPermissions(Case):
    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.dict(tools.BY_NAME, {"kettle_buy": tool("kettle_buy", MONEY)}))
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
        self.assertEqual((gate.asks(guests, {}), gate.asks(guests, {"people": ["Alex"]})), (False, False))
        self.put("kettle_party", "ask")
        self.assertEqual((gate.asks(guests, {}), gate.asks(guests, {"people": ["Alex"]})), (True, False))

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
