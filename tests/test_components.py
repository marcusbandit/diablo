import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

import asyncio

from hub import agent, charter, components, db, devices, fleet, lockguard, mcp_server, modules, packs, parts, sections, server, settings, skillbook, toolcall, tools
from hub.parts.t3 import watch
from hub.parts.mail import mailstore
from hub.parts import mail as mail_part, peer as peer_part
from hub.parts.fleet import remote
from hub.parts.t3 import charter as t3_charter
from hub.parts.groceries import store as grocerystore
from hub.parts.meals import store as mealstore
from hub.parts.practice import store as practicestore

REAL_COMPONENTS = True
FLEET = "hubbox hub t3; sparebox standby t3; deskbox desktop t3 wake=00:11:22:33:44:55; lapbox laptop t3; nasbox"
REACHING = {"fleet_run", "fleet_fetch", "fleet_put", "fleet_where", "fleet_power", "wake_desktop", "t3_where",
            "watch_t3_thread", "start_task", "show_on_screen", "act_on_desktop", "hue_light", "mail_agent",
            "room_camera", "room_guard", "people_show"}
TOKEN = "test-token"

FRESH = """
import json
from hub import agent, charter, components, mcp_server, packs
print(json.dumps({
    "on": components.active(),
    "mcp": [tool["name"] for tool in mcp_server.tools()],
    "api": [entry["function"]["name"] for entry in agent.tools()],
    "packs": list(packs.index()),
    "charter": charter.charter(),
}))
"""


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        env = mock.patch.dict(os.environ, {"DIABLO_FLEET": FLEET})
        env.start()
        self.addCleanup(env.stop)
        components.forget()
        self.addCleanup(components.forget)

    def state(self, cid):
        components.forget()
        return components.states()[cid]


class TestFleet(unittest.TestCase):
    def test_entries_carry_roles_t3_and_a_wake_address(self):
        boxes = fleet.parse("hubbox hub t3; deskbox desktop t3 wake=00:11:22:33:44:55; nasbox")
        self.assertEqual([box.host for box in boxes], ["hubbox", "deskbox", "nasbox"])
        self.assertEqual(boxes[1].roles, ("desktop",))
        self.assertTrue(boxes[1].t3)
        self.assertEqual(boxes[1].mac, "00:11:22:33:44:55")
        self.assertEqual(boxes[2].roles, ("other",))
        self.assertFalse(boxes[2].t3)

    def test_code_asks_for_a_box_by_its_role(self):
        with mock.patch.dict(os.environ, {"DIABLO_FLEET": FLEET}):
            self.assertEqual(fleet.by_role("desktop"), "deskbox")
            self.assertEqual(fleet.with_role("laptop"), ["lapbox"])
            self.assertEqual(fleet.t3_hosts(), ["hubbox", "sparebox", "deskbox", "lapbox"])
            self.assertEqual(fleet.work_host(), "sparebox")
            self.assertEqual(fleet.mac("DESKBOX"), "00:11:22:33:44:55")
            self.assertEqual(fleet.roles("nasbox"), ("other",))

    def test_the_older_keys_still_make_a_fleet(self):
        older = {"DIABLO_DESKTOP_HOST": "deskbox", "DIABLO_WOL_MAC": "00:11:22:33:44:55", "DIABLO_LAPTOPS": "lapbox",
                 "DIABLO_FLEET_EXTRA": "nasbox"}
        with mock.patch.dict(os.environ, older):
            os.environ.pop("DIABLO_FLEET")
            self.assertEqual(fleet.by_role("desktop"), "deskbox")
            self.assertEqual(fleet.mac("deskbox"), "00:11:22:33:44:55")
            self.assertEqual(fleet.with_role("laptop"), ["lapbox"])
            self.assertIn("nasbox", fleet.hosts())

    def test_extras_are_reached_but_never_named_in_the_fleet_list(self):
        with mock.patch.dict(os.environ, {"DIABLO_FLEET": FLEET, "DIABLO_FLEET_EXTRA": "workbox"}):
            self.assertIn("workbox", fleet.hosts())
            self.assertNotIn("workbox", [box.host for box in fleet.listed()])

    def test_no_fleet_means_no_machines(self):
        with mock.patch.dict(os.environ, {}):
            for key in ("DIABLO_FLEET", "DIABLO_DESKTOP_HOST", "DIABLO_LAPTOPS", "DIABLO_FLEET_EXTRA"):
                os.environ.pop(key, None)
            self.assertEqual(fleet.hosts(), [])
            self.assertEqual(fleet.by_role("desktop"), "")
            self.assertIn("set DIABLO_FLEET", remote.fleet_run("deskbox", "true"))


class TestStates(Case):
    def test_a_fleet_turns_on_the_desk_t3_and_wake(self):
        for cid in ("desktop", "t3", "wake"):
            self.assertTrue(self.state(cid)["on"], cid)

    def test_wake_needs_a_wake_address_on_the_desktop(self):
        with mock.patch.dict(os.environ, {"DIABLO_FLEET": "hubbox hub t3; deskbox desktop t3"}):
            found = self.state("wake")
        self.assertFalse(found["on"])
        self.assertIn("wake=MAC", found["needs"][0]["needs"])

    def test_hue_is_on_once_the_bridge_is_paired(self):
        self.assertFalse(self.state("hue")["on"])
        settings.set_setting("hue_bridge_ip", "198.51.100.7")
        settings.set_setting("hue_app_key", "invented-key")
        self.assertTrue(self.state("hue")["on"])

    def test_a_component_can_be_switched_off(self):
        settings.set_setting("hue_bridge_ip", "198.51.100.7")
        settings.set_setting("hue_app_key", "invented-key")
        settings.set_setting("components.hue", "off")
        found = self.state("hue")
        self.assertTrue(found["configured"])
        self.assertFalse(found["enabled"])
        self.assertFalse(found["on"])
        self.assertIn("components.hue", components.why_off("hue_light"))

    def test_the_old_switches_still_turn_theirs_off(self):
        with mock.patch.dict(os.environ, {"DIABLO_MAIL": "0", "DIABLO_SPENDWATCH": "0"}):
            self.assertFalse(self.state("mail")["enabled"])
            self.assertFalse(self.state("spendwatch")["on"])
        with mock.patch.dict(os.environ, {"DIABLO_SPENDWATCH": "1"}):
            self.assertTrue(self.state("spendwatch")["on"])

    def test_a_component_follows_the_one_it_needs(self):
        with mock.patch.dict(os.environ, {"DIABLO_HIMALAYA": "/nonexistent/himalaya"}):
            self.assertFalse(self.state("mail")["on"])
            self.assertFalse(self.state("peer")["on"])
            self.assertFalse(self.state("parcels")["on"])

    def test_the_core_is_always_on(self):
        with mock.patch.object(components, "_brain", return_value=False):
            components.forget()
            self.assertTrue(components.on("brain"))

    def test_an_off_tool_says_which_component_and_what_it_lacks(self):
        line = components.why_off("mcp__diablo__hue_light")
        self.assertIn("Hue lights", line)
        self.assertIn("hue_bridge_ip", line)
        self.assertEqual(components.why_off("save_fact"), "")

    def test_every_tool_and_module_named_exists(self):
        names = set(tools.BY_NAME)
        for comp in components.COMPONENTS:
            for tool in comp.tools:
                self.assertIn(tool.name, names, comp.id)
            for module in comp.module_ids:
                self.assertIsNotNone(modules.find(module), comp.id)
            for pack in comp.pack_names:
                self.assertIn(pack, packs.INDEX)

    def test_a_tool_its_module_brings_follows_the_component(self):
        self.assertFalse(components.tool_on("add_reminder", lambda cid: cid != "reminders"))
        self.assertTrue(components.tool_on("add_reminder", lambda cid: True))

    def test_mail_follows_the_accounts_its_code_reads(self):
        with mock.patch.dict(mailstore.DEFAULTS, {"mail.accounts": ""}):
            self.assertFalse(mail_part.accounts())
            settings.set_setting("mail.accounts", "home=you@example.com")
            self.assertTrue(mail_part.accounts())

    def test_the_peer_needs_a_name_to_trust_its_signature(self):
        self.assertTrue(peer_part.name())
        with mock.patch.dict(os.environ, {"DIABLO_PEER_NAME": ""}):
            self.assertFalse(peer_part.name())
            settings.set_setting("mail.names", "robin@example.com=Robin")
            self.assertTrue(peer_part.name())

    def test_the_report_says_what_is_missing(self):
        text = components.report()
        self.assertIn("hue", text)
        self.assertIn("the hue_bridge_ip setting", text)


class TestWhatTheBrainGets(Case):
    def names(self):
        components.forget()
        return {tool["name"] for tool in mcp_server.tools()}

    def test_tools_follow_their_component(self):
        self.assertNotIn("hue_light", self.names())
        settings.set_setting("hue_bridge_ip", "198.51.100.7")
        settings.set_setting("hue_app_key", "invented-key")
        self.assertIn("hue_light", self.names())

    def test_a_call_to_an_off_tool_is_answered_with_why(self):
        self.assertIn("Hue lights", mcp_server.call("hue_light", {"lamps": ["left"], "on": True}))

    def test_the_api_brain_gets_the_same_cut(self):
        components.forget()
        names = {entry["function"]["name"] for entry in agent.tools()}
        self.assertNotIn("hue_light", names)
        self.assertIn("save_fact", names)

    def test_a_module_that_is_off_has_no_panel(self):
        self.assertEqual(modules.panel("lights", {"id": "home"}), [])
        with self.assertRaises(modules.ModuleError):
            modules.act("lights", "scene", {"name": "off"})

    def test_a_module_tool_that_is_off_is_answered_with_why(self):
        settings.set_setting("components.people", "off")
        components.forget()
        self.assertIn("components.people", toolcall.run("people_list", {}))
        self.assertNotIn("people_list", {tool["name"] for tool in mcp_server.tools()})

    def test_load_pack_offers_only_the_packs_that_are_on(self):
        components.forget()
        offered = tools.spec("load_pack")["inputSchema"]["properties"]["names"]["items"]["enum"]
        self.assertIn("t3", offered)
        self.assertNotIn("phone", offered)
        with mock.patch.object(components, "on", lambda cid: cid != "t3"):
            offered = tools.spec("load_pack")["inputSchema"]["properties"]["names"]["items"]["enum"]
        self.assertNotIn("t3", offered)


class TestCharter(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {"DIABLO_FLEET": FLEET})
        env.start()
        self.addCleanup(env.stop)

    def test_text_stays_only_while_its_component_is_on(self):
        body = "a\n@if t3\nb\n@endif\n@if !t3\nc\n@endif\nd"
        self.assertEqual(charter.keep(body, lambda name: True), "a\nb\nd")
        self.assertEqual(charter.keep(body, lambda name: False), "a\nc\nd")

    def test_every_passage_has_a_place(self):
        slots = set(re.findall(r"^@slot (\S+)$", charter.BODY, re.M)) | set(re.findall(r"@\{([\w-]+)\}", charter.BODY))
        named = {passage.slot for part in parts.PARTS if part.charter for passage in part.load(part.charter)}
        self.assertEqual(named, slots)
        self.assertLessEqual(set(re.findall(r"^@if !?([\w-]+)$", charter.BODY, re.M)), slots)

    def test_a_block_can_stand_for_any_of_several(self):
        body = "@if workout|meals\na\n@endif\nb"
        self.assertEqual(charter.keep(body, lambda name: name == "meals"), "a\nb")
        self.assertEqual(charter.keep(body, lambda name: False), "b")

    def test_quick_tools_follow_their_modules(self):
        self.assertNotIn("add_reminder", charter.loaded(lambda name: name != "reminders"))
        self.assertIn("add_reminder", charter.loaded(lambda name: True))

    def test_blocks_nest(self):
        body = "@if desktop\na\n@if wake\nb\n@endif\n@endif\nc"
        self.assertEqual(charter.keep(body, lambda name: name == "wake"), "c")
        self.assertEqual(charter.keep(body, lambda name: name == "desktop"), "a\nc")

    def test_without_t3_the_charter_has_no_t3_section(self):
        whole, _, packed = charter.build(lambda name: name != "t3")
        self.assertNotIn("# T3 Code", whole)
        self.assertNotIn("t3", packed)
        whole, _, packed = charter.build()
        self.assertIn("# T3 Code", whole)
        self.assertIn("t3", packed)

    def test_machines_are_named_from_their_roles(self):
        text = charter.build()[0]
        self.assertIn("- t3-deskbox: his desktop", text)
        self.assertIn("wake_desktop", text)
        self.assertIn("- t3-sparebox:", text)
        self.assertIn(t3_charter.WORK, text)

    def test_no_box_name_is_left_as_a_token(self):
        for text in (*charter.build()[:2], *charter.build()[2].values()):
            for token in ("@t3machines", "@where", "@desktop", "@work", "@loaded", "@always", "@slot", "@if ", "@endif"):
                self.assertNotIn(token, text)

    def test_the_same_components_give_the_same_bytes(self):
        self.assertEqual(charter._built(frozenset({"brain", "t3"})), charter._built(frozenset({"t3", "brain"})))


class TestWorkHost(Case):
    def test_new_work_never_goes_to_a_desktop_or_a_laptop(self):
        settings.set_setting("t3.environments", "deskbox,lapbox")
        with mock.patch.dict(os.environ, {"DIABLO_FLEET": "deskbox desktop t3; lapbox laptop t3"}):
            self.assertEqual(t3_charter.work_host(), "")
            self.assertIn("the always-on server", t3_charter.where_work_runs(lambda name: True))


class TestLockAndLoops(Case):
    def test_a_spoken_turn_with_no_desk_host_counts_as_locked(self):
        with mock.patch.object(lockguard, "host", return_value=""):
            guard = lockguard.for_turn(devices.KINDS["voice"], look=lambda: self.fail("nothing to look at"))
        self.assertTrue(guard.restricted)
        self.assertEqual(guard.screen, "unknown")

    def test_no_host_is_never_probed(self):
        with mock.patch.object(lockguard, "host", return_value=""):
            self.assertEqual(lockguard.probe(run=lambda *a, **k: self.fail("ran a probe")), "unknown")

    def test_task_cards_are_swept_without_t3(self):
        with mock.patch.object(components, "on", lambda cid: cid != "t3"), \
                mock.patch.object(watch.tasks, "prune") as prune, \
                mock.patch.object(watch.tasks, "sweep", return_value=[]) as sweep, \
                mock.patch.object(watch, "_check_watches") as watches:
            asyncio.run(watch.tasks.tidy())
            asyncio.run(watch.check_once(lambda *a, **k: None))
        prune.assert_called_once()
        sweep.assert_called_once()
        watches.assert_not_called()


class TestRoute(Case):
    def test_the_hub_lists_every_component(self):
        with mock.patch.object(server, "get_config", return_value={"hub_token": TOKEN}), \
                mock.patch.object(devices, "get_config", return_value={"hub_token": TOKEN}):
            reply = TestClient(server.app).get("/v1/components", headers={"X-Diablo-Token": TOKEN})
        self.assertEqual(reply.status_code, 200)
        data = reply.json()
        self.assertEqual([row["id"] for row in data["components"]], [comp.id for comp in components.COMPONENTS])
        self.assertIn("brain", data["on"])
        hue = next(row for row in data["components"] if row["id"] == "hue")
        self.assertEqual([need["met"] for need in hue["needs"]], [False, False])


class TestRooms(Case):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"DIABLO_FLEET": "", "HOME": self.tmp.name, "PATH": "/nonexistent",
                                           "WORKOUT_DIR": f"{self.tmp.name}/pushup", "WORKOUT_INBOX": f"{self.tmp.name}/inbox"})
        env.start()
        self.addCleanup(env.stop)
        defaults = mock.patch.dict(settings.DEFAULTS, {"t3.environments": "", "fleet.url": ""})
        defaults.start()
        self.addCleanup(defaults.stop)
        for key in ("DIABLO_HIMALAYA", "DIABLO_REMIND_BIN", "DIABLO_FLEET_URL", "DIABLO_DELIVERY_AT"):
            os.environ.pop(key, None)
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        self.client = TestClient(server.app, headers={"X-Diablo-Token": TOKEN})

    def rooms(self):
        components.forget()
        return [row["id"] for row in self.client.get("/v1/sections").json()["sections"] if row["on"]]

    def test_a_core_hub_has_only_his_room_and_usage(self):
        self.assertEqual(self.rooms(), ["diablo", "usage"])
        self.assertNotIn("practice", self.client.get("/v1/components").json()["shown"])

    def test_a_room_comes_in_with_the_first_thing_in_it(self):
        grocerystore.add_grocery("Oats", "oats", "app")
        mealstore.add_meal(1.0, "toast", 300, {}, "app")
        practicestore.japanese_said_add({"word": "neko", "line": "neko", "reading": "", "at": 1.0, "right": 1, "problem": "",
                              "detail": {"phrases": [], "kind": ""}})
        inbox = Path(self.tmp.name) / "inbox"
        inbox.mkdir()
        (inbox / "diablo-box.jsonl").write_text('{"ts": 1, "result": "manual"}\n')
        self.assertEqual(self.rooms(), ["diablo", "workout", "usage", "groceries", "meals", "japanese"])
        self.assertIn("practice", self.client.get("/v1/components").json()["shown"])

    def test_a_page_of_a_part_comes_and_goes_with_it(self):
        def pages():
            components.forget()
            return [(page["id"], page["title"]) for page in self.client.get("/v1/components").json()["screens"]]

        kept = [("calendars", "Calendars"), ("skills", "Skills"), ("connections", "Connections"), ("chats", "Chat apps"), ("browser", "Browser"), ("artifacts", "Artifacts"),
                ("calls", "Calls"), ("meetings", "Meetings"), ("pictures", "Pictures"), ("publish", "Online"), ("group", "Group room")]
        self.assertEqual(pages(), kept)
        for key, value in (("practice.language", "ja"), ("components.practice", "on")):
            db.set_setting(key, value)
        self.assertEqual(pages(), [*kept, ("japanese", "Japanese")])
        db.set_setting("components.practice", "off")
        self.assertEqual(pages(), kept)
        db.set_setting("components.calendar", "off")
        self.assertEqual(pages(), kept[1:])
        found = components.screens([comp.id for comp in components.COMPONENTS])
        self.assertEqual([page["id"] for page in found], ["schedules", "calendars", "skills", "connections", "chats", "browser", "artifacts", "calls", "meetings", "pictures", "publish", "group", "japanese"])
        self.assertTrue(all(page["icon"] and page["title"] for page in found))

    def test_a_switch_brings_a_room_in_or_takes_it_out_and_says_so(self):
        with mock.patch.object(server, "publish") as said:
            self.client.put("/v1/settings/components.taste", json={"value": "on"})
            self.assertIn("taste", self.rooms())
            self.client.put("/v1/settings/components.taste", json={"value": "off"})
            self.assertNotIn("taste", self.rooms())
            self.assertEqual(said.call_args_list, [mock.call({"kind": "sections"})] * 2)
            self.client.put("/v1/settings/speech_rate", json={"value": "1.1"})
            self.assertEqual(said.call_count, 2)

    def test_a_standby_shows_the_rooms_of_the_main_hub(self):
        grocerystore.add_grocery("Oats", "oats", "app")
        self.assertIn("groceries", self.rooms())
        db.set_setting("components.groceries", "off")
        with mock.patch("hub.duty.is_standby", return_value=True):
            components.forget()
            listed = {row["id"]: row["on"] for row in sections.listed(sections.all_sections())}
        self.assertTrue(listed["groceries"])
        self.assertFalse(listed["mail"])
        self.assertNotIn("groceries", self.rooms())

    def test_the_main_room_shows_whatever_its_panels_need(self):
        rows = [{"id": name, "name": name, "icon": "folder", "accent": "#112233", "brief": "", "position": 0, "hidden": False,
                 "deleted": False, "updated": 1.0, "panels": ["lights"]} for name in ("diablo", "garden")]
        self.client.put("/v1/sections", json={"sections": rows})
        self.assertEqual(self.rooms(), ["diablo", "garden", "usage"])

    def test_the_list_works_out_each_state_once(self):
        with mock.patch.object(components, "states", wraps=components.states) as read:
            components.listing()
        self.assertEqual(read.call_count, 1)

    def test_a_room_he_made_himself_always_shows(self):
        rows = [{"id": "garden", "name": "Garden", "icon": "folder", "accent": "#112233", "brief": "", "position": 20,
                 "hidden": False, "deleted": False, "updated": 1.0, "on": False}]
        answered = self.client.put("/v1/sections", json={"sections": rows}).json()["sections"]
        self.assertTrue(next(row for row in answered if row["id"] == "garden")["on"])
        self.assertIn("garden", self.rooms())


class TestFreshHub(unittest.TestCase):
    def test_a_hub_with_only_the_core_reaches_no_machine(self):
        with tempfile.TemporaryDirectory() as home:
            env = {key: value for key, value in os.environ.items() if not key.startswith("DIABLO_")}
            env.update(HOME=home, DIABLO_LOCAL_ENV="/nonexistent/local.env", DIABLO_HUB_CONFIG="/nonexistent/hub.toml",
                       DIABLO_HUB_DB=str(Path(home) / "diablo.db"), DIABLO_KEYRING="off", DIABLO_CLAUDE_USAGE="off",
                       PYTHONPATH=str(ROOT))
            env.pop("FISH_API_KEY", None)
            done = subprocess.run([sys.executable, "-c", FRESH], env=env, cwd=home, capture_output=True, text=True,
                                  timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        found = json.loads(done.stdout.strip().splitlines()[-1])
        for cid in ("fleet", "fleetview", "desktop", "wake", "t3", "hue", "mail", "peer", "camera", "people"):
            self.assertNotIn(cid, found["on"])
        self.assertFalse(REACHING & set(found["mcp"]), REACHING & set(found["mcp"]))
        self.assertFalse(REACHING & set(found["api"]), REACHING & set(found["api"]))
        self.assertIn("save_fact", found["mcp"])
        self.assertNotIn("t3", found["packs"])
        self.assertNotIn("# T3 Code", found["charter"])
        self.assertNotIn("@", "".join(line for line in found["charter"].splitlines() if line.startswith("@")))


if __name__ == "__main__":
    unittest.main()
