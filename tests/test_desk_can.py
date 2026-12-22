"""The desk says what it can do, and the hub offers the tools that fit it (hub/deskcan.py)."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from hub import charter, components, db, deskcan, devices, duty, packs, part, selfrestart, server, settings, toolcall, tools
from voice.platform import base, linux_hyprland, null

REAL_COMPONENTS = True
FLEET = "hubbox hub t3; deskbox desktop t3; lapbox laptop t3"
TOKEN = "desk-can-token"
ALL = dict.fromkeys(base.REPORTED, True)
NONE = dict.fromkeys(base.REPORTED, False)
DESK = {tool.name for tool in tools.LISTED if tool.desk}


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db.init(str(Path(tmp.name) / "diablo.db"))
        env = mock.patch.dict(os.environ, {"DIABLO_FLEET": FLEET})
        env.start()
        self.addCleanup(env.stop)
        settings.set_setting("lock.host", "deskbox")
        components.forget()
        self.addCleanup(components.forget)

    def hear(self, can, host="deskbox"):
        changed = deskcan.hear(host, can)
        components.forget()
        return changed

    def offered(self):
        return {tool.name for tool in toolcall.offered("session")}


class TestWhatItSaid(Case):
    def test_a_desk_that_never_said_has_everything(self):
        self.assertEqual(deskcan.lacks(), frozenset())
        self.assertLessEqual(DESK, self.offered())

    def test_only_a_plain_no_counts(self):
        self.hear({"overlay": False, "audio": True, "input": None, "windows": "no", "capture": 0})
        self.assertEqual(deskcan.lacks(), {"overlay"})

    def test_garbage_changes_nothing(self):
        self.hear({"overlay": False})
        for said in (None, "", [], ["overlay"], {}, {"overlay": None}, 5, True):
            with self.subTest(said=said):
                self.assertFalse(self.hear(said))
                self.assertEqual(deskcan.lacks(), {"overlay"})

    def test_a_kept_word_nobody_can_read_counts_as_everything(self):
        for kept in ("{", "[]", "null", "5", '{"host": "deskbox"}', '{"host": "deskbox", "can": ["overlay"]}', '{"can": {"overlay": false}}'):
            with self.subTest(kept=kept):
                settings.set_setting(deskcan.KEY, kept)
                self.assertEqual(deskcan.lacks(), frozenset())

    def test_the_last_word_holds_while_the_settings_cannot_be_read(self):
        self.hear({"overlay": False})
        self.assertEqual(components.desk_lacks(), {"overlay"})
        with mock.patch.object(settings, "get", side_effect=OSError("locked")), mock.patch.object(components, "TTL_S", 0):
            self.assertEqual(components.desk_lacks(), {"overlay"})
            components.forget()
            self.assertEqual(components.desk_lacks(), frozenset())
        self.assertEqual(components.desk_lacks(), {"overlay"})

    def test_it_is_the_desktop_that_counts(self):
        self.assertFalse(self.hear(NONE, "lapbox"))
        self.assertFalse(self.hear(NONE, ""))
        self.assertEqual(deskcan.lacks(), frozenset())
        self.assertTrue(self.hear(NONE, "DeskBox.example.com"))
        self.assertEqual(deskcan.lacks(), set(base.REPORTED))
        settings.set_setting("desktop.host", "lapbox")
        self.assertEqual(deskcan.lacks(), frozenset())

    def test_the_same_word_is_written_once(self):
        self.assertTrue(self.hear(NONE))
        self.assertFalse(self.hear(dict(reversed(NONE.items()))))
        self.assertTrue(self.hear(ALL))
        self.assertEqual(deskcan.lacks(), frozenset())


class TestTools(Case):
    def test_a_desk_that_can_do_nothing_leaves_only_what_needs_nothing_of_it(self):
        before = self.offered()
        self.hear(NONE)
        self.assertEqual(before - self.offered(), {name for name in DESK if tools.get(name).offered_to("session")})
        self.assertTrue(components.on("desktop"))

    def test_each_tool_follows_what_it_needs(self):
        self.hear({**ALL, "input": False})
        self.assertEqual(DESK - self.offered(), {"focus_window", "stage_window", "act_on_desktop", "computer_audit"})
        self.hear({**ALL, "overlay": False})
        self.assertEqual(DESK - self.offered(), {"show_on_screen", "open_settings", "calendar_show", "point_on_screen", "draw_diagram",
                                                 "show_timeline", "on_screen"})

    def test_the_reason_says_what_the_desk_lacks(self):
        self.hear({**ALL, "input": False, "overlay": False})
        why = "focus_window is off: His desk is set up, but this needs mouse and keyboard input on the desktop, which it has not got."
        self.assertEqual(components.why_off("mcp__diablo__focus_window"), why)
        self.assertEqual(toolcall.run("focus_window", {"target": "editor"}, toolcall.Call(brain="session")), why)
        self.assertEqual(components.why_off("play_at_desk"), "")
        self.assertIn("    show_on_screen needs a screen overlay on the desktop", components.report().splitlines())
        settings.set_setting("components.desktop", "off")
        components.forget()
        self.assertIn("switched off", components.why_off("focus_window"))

    def test_the_owners_desk_loses_nothing(self):
        before, words = self.offered(), charter.built()
        self.hear(linux_hyprland.LinuxHyprland().report())
        self.assertEqual(self.offered(), before)
        self.assertEqual(charter.built(), words)

    def test_the_screen_pack_goes_with_its_last_tool(self):
        self.assertIn("- screen:", charter.built()[0])
        self.hear({**ALL, "overlay": False})
        self.assertIn("screen", packs.index())
        self.hear(null.NullPlatform().report())
        self.assertNotIn("screen", packs.index())
        self.assertNotIn("- screen:", charter.built()[0])

    def test_the_charter_is_built_from_the_word_it_is_kept_under(self):
        nothing, active = frozenset(deskcan.WORDS), components.active()
        charter._built.cache_clear()
        self.addCleanup(charter._built.cache_clear)
        with mock.patch.object(components, "active", return_value=active), \
                mock.patch.object(components, "desk_lacks", side_effect=[frozenset(), nothing]):
            self.assertIn("- screen:", charter.built()[0])
            self.assertNotIn("- screen:", charter.built()[0])

    def test_a_part_may_need_the_desk_as_a_whole(self):
        kettle = part.Part("kettle", "Kettle", (part.desk("overlay"), part.desk("notify", "a way to tell him")))
        self.assertTrue(components._state(kettle)["on"])
        self.hear(NONE)
        found = components._state(kettle)
        self.assertFalse(found["on"])
        self.assertEqual([need["needs"] for need in found["needs"]], ["a screen overlay on the desktop", "a way to tell him"])

    def test_every_need_is_one_a_desk_reports_and_has_words(self):
        self.assertLessEqual({name for tool in tools.LISTED for name in tool.desk}, set(base.REPORTED))
        self.assertEqual(set(deskcan.WORDS), set(base.REPORTED))

    def test_a_tool_that_reaches_the_desk_says_what_it_needs(self):
        """start_task hands work to Raphael, who needs none of these."""
        self.assertEqual({name for name in tools.BY_NAME if tools.part_of(name) == "desktop"} - DESK, {"start_task"})


class TestReport(Case):
    def setUp(self):
        super().setUp()
        for module in (server, devices, duty):
            patch = mock.patch.object(module, "get_config", return_value={"hub_token": TOKEN})
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(selfrestart._elsewhere.clear)
        self.client = TestClient(server.app)

    def post(self, **body):
        said = self.client.post("/v1/ears/report", headers={"X-Diablo-Token": TOKEN}, json={"state": "asleep", "host": "deskbox", **body})
        self.assertEqual(said.status_code, 200)

    def test_the_tools_follow_the_report_at_once_and_stay_while_the_desk_sleeps(self):
        self.assertIn("show_on_screen", self.offered())
        self.post(can=NONE)
        self.assertNotIn("show_on_screen", self.offered())
        self.post(state="off")
        components.forget()
        self.assertNotIn("show_on_screen", self.offered())
        self.post(can=ALL)
        self.assertIn("show_on_screen", self.offered())

    def test_an_older_desk_and_garbage_cost_nothing(self):
        for body in ({}, {"can": None}, {"can": 5}, {"can": ["overlay"]}, {"can": {"overlay": {"a": 1}}}):
            self.post(**body)
        self.assertLessEqual(DESK, self.offered())

    def test_the_ears_say_it_with_their_report(self):
        try:
            from voice import ears
        except ImportError as missing:
            self.skipTest(str(missing))
        sent = []
        with mock.patch.object(ears.hubclient, "report_ears", lambda cfg, state, **more: sent.append(json.loads(json.dumps(more)))), \
                mock.patch.object(ears, "desk_can", null.NullPlatform().report), mock.patch.object(ears.HubReport, "_run"):
            ears.HubReport({})._tell()
        self.assertEqual(sent, [{"can": NONE}])


if __name__ == "__main__":
    unittest.main()
