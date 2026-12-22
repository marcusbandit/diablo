import asyncio
import datetime as dt
import gzip
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
from fastapi.testclient import TestClient

from hub import db, devices, duty, events, lockguard, mcp_server, modules, server, settings, toolcall, tools
from hub.parts.fleetview import fleetview
from hub.parts.phone import phone
from hub.parts.phone import routes as phone_routes

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
NOW = dt.datetime(2026, 3, 10, 14, 30, tzinfo=dt.timezone.utc).timestamp()


def trip(**over):
    body = {
        "active": True,
        "app": "com.google.android.apps.maps",
        "destination": "Example Street 12",
        "eta": "14:32",
        "eta_ts": NOW + 840,
        "remaining_distance": "5.3 km",
        "remaining_time": "14 min",
        "remaining_s": 840,
        "next": "Turn right onto Main St",
        "next_distance": "200 m",
        "lines": ["14 min (5.3 km)", "Turn right onto Main St"],
        "started": NOW - 600,
        "updated": NOW - 20,
        "tz": "UTC",
    }
    body.update(over)
    return body


def audit():
    return {
        "generated": NOW, "device": "Example phone", "sdk": 36,
        "apps": [
            {
                "package": "com.example.music", "label": "Example Music", "version": "1.2", "system": False, "launchable": True,
                "activities": [{
                    "name": "com.example.music.SearchActivity", "permission": None,
                    "filters": [{"actions": ["android.intent.action.VIEW"], "categories": ["android.intent.category.BROWSABLE"],
                                 "data": [{"scheme": "examplemusic", "host": "search"}], "auto_verify": False}],
                }],
                "services": [], "receivers": [{"name": "com.example.music.MediaButtonReceiver", "permission": None,
                                               "filters": [{"actions": ["android.intent.action.MEDIA_BUTTON"]}]}],
                "providers": [],
                "shortcuts": [{"id": "liked", "label": "Liked songs", "long_label": "Play liked songs", "intents": [], "source": "static"}],
                "capabilities": [{"name": "actions.intent.GET_THING", "intents": [], "parameters": []}],
                "dynamic_shortcuts": "read",
            },
            {
                "package": "com.example.settings", "label": "Settings", "system": True, "launchable": True,
                "activities": [], "services": [], "receivers": [], "providers": [], "shortcuts": [], "capabilities": [],
            },
        ],
    }


class PhoneCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        phone.queue.items.clear()
        phone._hooks_cache.clear()


class TestTrip(PhoneCase):
    def test_cleaning_caps_and_drops(self):
        kept = phone.clean_trip(trip(lines=["x" * 500] + [f"line {n}" for n in range(12)], extra="dropped",
                                     destination="  Example\n Street 12  ", updated=(NOW - 20) * 1000), now=NOW)
        self.assertEqual(len(kept["lines"]), 8)
        self.assertEqual(len(kept["lines"][0]), 200)
        self.assertNotIn("extra", kept)
        self.assertEqual(kept["destination"], "Example Street 12")
        self.assertEqual(kept["updated"], NOW - 20)

    def test_nonsense_is_refused(self):
        for bad in ([], trip(active="yes"), trip(remaining_s=-5), trip(eta_ts="soon"), trip(lines="a"),
                    trip(destination=12), trip(started=NOW + 3600, updated=NOW - 20)):
            with self.assertRaises(phone.TripError):
                phone.clean_trip(bad, now=NOW)

    def test_active_trip_line(self):
        phone.record_trip(trip(), now=NOW)
        line = phone.trip_line(NOW)
        self.assertEqual(line, "On a Google Maps trip to Example Street 12: arriving 14:32, in 14 min, 5.3 km left. "
                               "Next: turn right onto Main St in 200 m. Read 20 s ago.")

    def test_no_destination_uses_the_notification(self):
        phone.record_trip(trip(destination=None, eta=None, remaining_time=None, remaining_distance=None, next=None), now=NOW)
        line = phone.trip_line(NOW)
        self.assertIn("On a Google Maps trip: arriving 14:44, in 14 min.", line)
        self.assertIn("The notification says: 14 min (5.3 km); Turn right onto Main St.", line)

    def test_a_quiet_trip_may_be_over(self):
        phone.record_trip(trip(started=NOW - 1800, updated=NOW - 900), now=NOW - 900)
        line = phone.trip_line(NOW)
        self.assertIn("Last heard 15 min ago, so the trip may be over.", line)
        self.assertIsNone(phone.current_trip(NOW))

    def test_an_ended_trip_says_when(self):
        phone.record_trip(trip(started=NOW - 3600, updated=NOW - 1800), now=NOW - 1800)
        phone.record_trip({"active": False, "updated": NOW - 1500}, now=NOW - 1500)
        stored, _ = phone.stored_trip()
        self.assertFalse(stored["active"])
        self.assertEqual(stored["destination"], "Example Street 12")
        self.assertEqual(phone.trip_line(NOW), "No trip is running on his phone. The last one to Example Street 12 ended at 14:05, 25 min ago.")
        self.assertEqual(phone.trip_line(NOW + 5 * 3600), phone.NO_TRIP)

    def test_no_trip(self):
        self.assertEqual(toolcall.run("phone_trip", {}), phone.NO_TRIP)
        self.assertEqual(phone.panel({}), [])

    def test_panel_only_while_a_trip_runs(self):
        phone.record_trip(trip(updated=time.time() - 10), now=time.time())
        [block] = phone.panel({})
        self.assertEqual(block["kind"], "stats")
        self.assertEqual(block["title"], "Trip to Example Street 12")
        self.assertEqual([i["label"] for i in block["items"]], ["Arrive", "Left", "Distance"])
        self.assertEqual(block["caption"], "Next: Turn right onto Main St, 200 m")
        phone.record_trip({"active": False}, now=time.time())
        self.assertEqual(phone.panel({}), [])

    def test_phone_status_carries_a_fresh_trip(self):
        settings.set_setting("phone.report", json.dumps({"device": "Example phone", "battery": {"level": 80}}))
        settings.set_setting("phone.received", str(time.time()))
        self.assertNotIn("Google Maps", fleetview.phone_status())
        phone.record_trip(trip(updated=time.time() - 5), now=time.time())
        self.assertIn("On a Google Maps trip to Example Street 12", fleetview.phone_status())
        phone.record_trip(trip(updated=time.time() - 1200), now=time.time() - 1200)
        self.assertNotIn("Google Maps", fleetview.phone_status())

    def test_tools_are_wired(self):
        self.assertEqual(tools.part_of("phone_trip"), "phone")
        self.assertIn("phone_trip", [tool["name"] for tool in mcp_server.tools()])
        self.assertTrue(lockguard.allowed("phone_trip"))
        self.assertTrue(lockguard.allowed("phone_hooks"))
        self.assertFalse(lockguard.allowed("phone_command"))
        self.assertEqual(events.plain_step("phone_command: {}"), "your phone")


class TestSpecs(PhoneCase):
    def test_a_good_spec_passes(self):
        spec = phone.validate_spec({
            "op": "activity", "action": "android.intent.action.VIEW", "data": "examplemusic://search/abc",
            "component": "com.example.music/.SearchActivity", "flags": ["NEW_TASK", "NEW_TASK"],
            "extras": {"q": "abc", "n": 3, "on": True, "tags": ["a"], "count": {"type": "long", "value": 5}},
        })
        self.assertEqual(spec["flags"], ["NEW_TASK"])
        self.assertNotIn("foreground", spec)
        self.assertTrue(spec["label"])

    def test_bad_specs_are_refused(self):
        bad = [
            {"op": "teleport", "action": "a.b"},
            {"op": "activity", "action": "a.b", "colour": "red"},
            {"op": "activity", "action": "a.b", "flags": ["FLAG_ACTIVITY_NEW_TASK"]},
            {"op": "activity", "action": "a.b", "extras": {f"k{n}": n for n in range(33)}},
            {"op": "activity", "action": "a.b", "extras": {"k": {"type": "int", "value": "x"}}},
            {"op": "activity", "action": "a.b", "extras": {"k": {"type": "int", "value": 2 ** 40}}},
            {"op": "activity", "action": "a.b", "data": "no scheme here"},
            {"op": "activity", "component": "com.example.app"},
            {"op": "activity", "data": "https://example.com"},
            {"op": "service", "action": "a.b"},
            {"op": "activity", "action": "a.b", "foreground": False},
            {"op": "media_key", "key": "louder"},
            {"op": "media_key", "key": "play", "action": "a.b"},
            {"op": "activity", "action": "a b"},
        ]
        for spec in bad:
            with self.assertRaises(phone.CommandError, msg=json.dumps(spec)):
                phone.validate_spec(spec)

    def test_builtins_expand(self):
        nav = phone.expand("navigate", {"place": "Example Street 12, Sometown", "mode": "walk"})
        self.assertEqual(nav["data"], "google.navigation:q=Example%20Street%2012%2C%20Sometown&mode=w")
        self.assertEqual(nav["package"], phone.MAPS)
        route = phone.expand("route", {"destination": "Sometown", "stops": ["Stop A", "Stop B"], "origin": "Home", "mode": "bike"})
        self.assertEqual(route["data"], "https://www.google.com/maps/dir/?api=1&origin=Home&destination=Sometown"
                                        "&waypoints=Stop%20A%7CStop%20B&travelmode=bicycling&dir_action=navigate")
        alarm = phone.expand("alarm", {"hour": 7, "minute": 30, "label": "Gym", "days": [2, 4, 2]})
        self.assertEqual(alarm["action"], "android.intent.action.SET_ALARM")
        self.assertEqual(alarm["extras"]["android.intent.extra.alarm.HOUR"], {"type": "int", "value": 7})
        self.assertEqual(alarm["extras"]["android.intent.extra.alarm.DAYS"], {"type": "int_array", "value": [2, 4]})
        self.assertEqual(alarm["extras"]["android.intent.extra.alarm.SKIP_UI"], {"type": "bool", "value": True})
        self.assertEqual(alarm["label"], "alarm at 07:30 (Gym)")
        timer = phone.expand("timer", {"seconds": 300})
        self.assertEqual(timer["extras"]["android.intent.extra.alarm.LENGTH"], {"type": "int", "value": 300})
        self.assertEqual(phone.expand("open_url", {"url": "https://example.com/a"})["data"], "https://example.com/a")
        app = phone.expand("open_app", {"package": "com.example.music"})
        self.assertEqual(app["categories"], ["android.intent.category.LAUNCHER"])
        self.assertEqual(phone.expand("call", {"number": "+45 00 00 00 00"})["data"], "tel:+4500000000")
        text = phone.expand("message", {"number": "12345678", "text": "On my way"})
        self.assertEqual((text["data"], text["extras"]), ("smsto:12345678", {"sms_body": "On my way"}))
        self.assertEqual(phone.expand("media", {"key": "next"}), {"op": "media_key", "key": "next", "label": "media next"})

    def test_a_call_by_name_goes_to_the_phone_to_look_up(self):
        self.assertEqual(phone.expand("call", {"name": "Alex Example"}), {"op": "call", "name": "Alex Example", "label": "call Alex Example"})
        picked = phone.expand("call", {"name": "Alex Example", "number": "+45 00 00 00 01"})
        self.assertEqual((picked["op"], picked["number"]), ("call", "+4500000001"))
        self.assertEqual(phone.validate_spec({"op": "call", "name": "  Sam  Example "})["label"], "call Sam Example")

    def test_a_picked_number_keeps_only_what_dials(self):
        picked = phone.expand("call", {"name": "Sam", "number": "030/123 4567"})
        self.assertEqual(picked["number"], "0301234567")
        self.assertEqual(phone.expand("call", {"name": "Sam", "number": "+45 (00) 00+01"})["number"], "+45000001")

    def test_a_call_waits_only_briefly_for_the_phone(self):
        queue = phone.Commands()
        call = queue.add(phone.expand("call", {"name": "Sam"}), now=1000)
        timer = queue.add(phone.expand("timer", {"seconds": 60}), now=1000)
        self.assertEqual(call["expires"], 1000 + phone.CALL_TTL_S)
        self.assertEqual(timer["expires"], 1000 + phone.COMMAND_TTL_S)
        with self.assertRaises(LookupError):
            queue.claim(call["id"], now=1000 + phone.CALL_TTL_S + 1)
        line = phone.command_line(queue.answer(call, now=1001))
        self.assertTrue(line.startswith("Not called yet (call Sam)"))
        self.assertIn("do not send it again", line)

    def test_a_notification_may_carry_answer_buttons(self):
        spec = {"op": "notify", "title": "Reminder due", "text": "Stretch.", "question": "q0123abcd",
                "choices": ["Done", "In 10 minutes", "Dismiss"]}
        out = phone.validate_spec(spec)
        self.assertEqual((out["question"], out["choices"]), ("q0123abcd", spec["choices"]))
        self.assertNotIn("question", phone.validate_spec({"op": "notify", "title": "Built", "text": "Green."}))
        bad = (dict(spec, question="../chat"), dict(spec, choices=[]), dict(spec, choices=["a"] * 4),
               {"op": "notify", "title": "x", "text": "y", "choices": ["Done"]},
               {"op": "activity", "action": "a.b", "question": "q0123abcd", "choices": ["Done"]})
        for wrong in bad:
            with self.assertRaises(phone.CommandError, msg=str(wrong)):
                phone.validate_spec(wrong)

    def test_a_call_spec_is_checked(self):
        for spec in ({"op": "call"}, {"op": "call", "name": "x" * 101}, {"op": "call", "name": "Alex", "number": "soon"},
                     {"op": "call", "name": "Alex", "action": "android.intent.action.CALL"},
                     {"op": "activity", "action": "android.intent.action.VIEW", "name": "Alex"}):
            with self.assertRaises(phone.CommandError, msg=str(spec)):
                phone.validate_spec(spec)

    def test_a_call_that_found_several_tells_him_nobody_was_called(self):
        spec = {"op": "call", "name": "Alex", "label": "call Alex"}
        several = {"state": "failed", "spec": spec, "detail": "2 contacts could be meant, so nobody was called yet: Alex A, mobile, 01; Alex B, mobile, 02. Ask him which"}
        self.assertTrue(phone.command_line(several).startswith("Nobody was called (call Alex): 2 contacts could be meant"))
        old = {"state": "failed", "spec": spec, "detail": "unknown op call"}
        self.assertIn("too old for calls by name", phone.command_line(old))

    def test_builtins_refuse_bad_args(self):
        for command, args in (("navigate", {}), ("navigate", {"place": "x", "mode": "fly"}), ("alarm", {"hour": 25}), ("alarm", {"hour": "--7", "minute": 0}), ("alarm", {"hour": "²", "minute": 0}),
                              ("timer", {"seconds": 0}), ("open_url", {"url": "javascript:alert(1)"}),
                              ("call", {"number": "call me"}), ("route", {"destination": "x", "stops": ["a"] * 10}),
                              ("nothing_like_this", {})):
            with self.assertRaises(phone.CommandError, msg=command):
                phone.expand(command, args)


class TestRecipes(PhoneCase):
    def recipe(self, **over):
        body = {
            "name": "music_search", "app": "com.example.music", "description": "Search Example Music",
            "params": ["query", "limit"],
            "intent": {"op": "activity", "action": "android.intent.action.VIEW", "data": "examplemusic://search/{query}",
                       "package": "com.example.music",
                       "extras": {"q": "{query}", "limit": {"type": "int", "value": "{limit}"}}},
        }
        body.update(over)
        return body

    def test_save_expand_list_forget(self):
        self.assertIn("Saved music_search", toolcall.run("phone_recipe_save", self.recipe()))
        spec = phone.expand("music_search", {"query": "rock & roll", "limit": 5})
        self.assertEqual(spec["data"], "examplemusic://search/rock%20%26%20roll")
        self.assertEqual(spec["extras"]["q"], "rock & roll")
        self.assertEqual(spec["extras"]["limit"], {"type": "int", "value": 5})
        self.assertEqual(spec["label"], "Search Example Music")
        with self.assertRaises(phone.CommandError):
            phone.expand("music_search", {"query": "x"})
        listed = toolcall.run("phone_recipes", {"app": "example.music"})
        self.assertIn("music_search (com.example.music)", listed)
        self.assertIn("navigate(place, mode?)", listed)
        self.assertIn("Replaced", toolcall.run("phone_recipe_save", self.recipe()))
        self.assertEqual(toolcall.run("phone_recipe_forget", {"name": "music_search"}), "Forgotten.")
        self.assertNotIn("music_search", phone.load_recipes())

    def test_bad_recipes_are_refused(self):
        for body in (self.recipe(name="navigate"), self.recipe(params=["query"]), self.recipe(app="not a package"),
                     self.recipe(description=""), self.recipe(intent={"op": "teleport"})):
            self.assertTrue(toolcall.run("phone_recipe_save", body).startswith("Not saved"), body)


class ClientCase(PhoneCase):
    def setUp(self):
        super().setUp()
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        for name, value in (("allowed", True), ("is_standby", False)):
            gate = mock.patch.object(duty, name, return_value=value)
            gate.start()
            self.addCleanup(gate.stop)
        self.published = []
        for target in (phone_routes, events):
            publish = mock.patch.object(target, "publish", side_effect=self.published.append)
            publish.start()
            self.addCleanup(publish.stop)
        self.client = TestClient(server.app)


class TestHookRecipes(ClientCase):
    def body(self, **over):
        body = {"app": "com.example.music", "hook": "activity|com.example.music.PlayerActivity",
                "title": "Open the player", "intent": {"op": "activity", "component": "com.example.music/com.example.music.PlayerActivity",
                                                         "flags": ["NEW_TASK"]}}
        body.update(over)
        return body

    def add(self, **over):
        return self.client.post("/v1/phone/recipes", json=self.body(**over), headers=HEADERS)

    def test_a_hook_is_saved_under_its_title_and_found_again(self):
        saved = self.add()
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json(), {"ok": True, "name": "open_the_player", "replaced": False})
        self.assertEqual(self.add().json()["replaced"], True)
        listed = self.client.get("/v1/phone/recipes?app=com.example.music", headers=HEADERS).json()["recipes"]
        self.assertEqual(listed, [{"name": "open_the_player", "app": "com.example.music",
                                   "hook": "activity|com.example.music.PlayerActivity", "description": "Open the player"}])
        self.assertEqual(self.client.get("/v1/phone/recipes?app=com.example.other", headers=HEADERS).json()["recipes"], [])
        spec = phone.expand("open_the_player")
        self.assertEqual(spec["component"], "com.example.music/com.example.music.PlayerActivity")
        self.assertIn("open_the_player (com.example.music): Open the player", toolcall.run("phone_recipes", {}))

    def test_the_same_title_in_two_apps_keeps_both(self):
        first = self.add().json()["name"]
        other = self.add(app="com.example.radio", hook="activity|com.example.radio.PlayerActivity",
                         intent={"op": "activity", "component": "com.example.radio/.PlayerActivity"}).json()["name"]
        self.assertEqual(first, "open_the_player")
        self.assertNotEqual(other, first)
        self.assertTrue(other.startswith("open_the_player_"))
        self.assertEqual(len(phone.load_recipes()), 2)

    def test_a_title_that_is_a_builtin_or_has_no_letters_still_gets_a_valid_name(self):
        self.assertTrue(self.add(title="Navigate").json()["name"].startswith("navigate_"))
        self.assertEqual(self.add(hook="shortcut|9", title="42").json()["name"], "hook_42")

    def test_forget_by_name(self):
        name = self.add().json()["name"]
        self.assertEqual(self.client.delete(f"/v1/phone/recipes/{name}", headers=HEADERS).status_code, 200)
        self.assertEqual(self.client.get("/v1/phone/recipes", headers=HEADERS).json()["recipes"], [])
        self.assertEqual(self.client.delete(f"/v1/phone/recipes/{name}", headers=HEADERS).status_code, 404)

    def test_bad_hooks_are_refused(self):
        for over in ({"title": ""}, {"hook": ""}, {"intent": {"op": "teleport"}}, {"app": "not a package"}, {"intent": None}):
            self.assertEqual(self.add(**over).status_code, 400, over)
        self.assertEqual(self.client.post("/v1/phone/recipes", json=[1], headers=HEADERS).status_code, 400)

    def test_a_hook_id_that_is_too_long_is_refused_not_cut(self):
        self.assertEqual(self.add(hook="activity|" + "x" * 300).status_code, 400)

    def test_diablo_replacing_a_hook_recipe_keeps_its_hook(self):
        name = self.add().json()["name"]
        toolcall.run("phone_recipe_save", {"name": name, "app": "com.example.music", "description": "Play",
                                           "intent": {"op": "activity", "action": "android.intent.action.VIEW"}})
        listed = self.client.get("/v1/phone/recipes", headers=HEADERS).json()["recipes"]
        self.assertEqual([r["name"] for r in listed], [name])

    def test_two_adds_at_once_with_the_same_title_never_share_a_name(self):
        from concurrent.futures import ThreadPoolExecutor
        def add(n):
            return self.add(app=f"com.example.app{n}", hook=f"activity|com.example.app{n}.Main",
                            intent={"op": "activity", "component": f"com.example.app{n}/.Main"}).json()["name"]
        with ThreadPoolExecutor(8) as pool:
            names = list(pool.map(add, range(8)))
        self.assertEqual(len(set(names)), 8)
        self.assertEqual(len(phone.load_recipes()), 8)

    def test_recipes_diablo_saved_himself_are_not_hook_rows(self):
        toolcall.run("phone_recipe_save", {"name": "music_search", "app": "com.example.music", "description": "Search",
                                           "intent": {"op": "activity", "action": "android.intent.action.VIEW"}})
        self.assertEqual(self.client.get("/v1/phone/recipes", headers=HEADERS).json()["recipes"], [])


class TestCommandQueue(ClientCase):
    def send(self, body):
        return self.client.post("/v1/phone/commands", json=body, headers=HEADERS)

    def test_claim_and_result(self):
        sent = self.send({"command": "navigate", "args": {"place": "Sometown"}, "wait": 0})
        self.assertEqual(sent.status_code, 200, sent.text)
        answer = sent.json()
        self.assertEqual(answer["state"], "pending")
        command_id = answer["id"]
        [event] = [e for e in self.published if e.get("kind") == "phone_command"]
        self.assertEqual((event["id"], event["spec"]["package"]), (command_id, phone.MAPS))
        listed = self.client.get("/v1/phone/commands", headers=HEADERS).json()["commands"]
        self.assertEqual([c["id"] for c in listed], [command_id])
        claim = self.client.post(f"/v1/phone/commands/{command_id}/claim", headers=HEADERS)
        self.assertEqual(claim.status_code, 200)
        self.assertEqual(claim.json()["spec"]["label"], "navigation to Sometown")
        self.assertEqual(self.client.post(f"/v1/phone/commands/{command_id}/claim", headers=HEADERS).status_code, 409)
        self.assertEqual(self.client.get("/v1/phone/commands", headers=HEADERS).json()["commands"], [])
        done = self.client.post(f"/v1/phone/commands/{command_id}/result", json={"ok": True, "detail": "started"}, headers=HEADERS)
        self.assertEqual(done.json()["state"], "done")
        self.assertEqual(self.client.post(f"/v1/phone/commands/{command_id}/result", json={"ok": False}, headers=HEADERS).status_code, 409)
        self.assertEqual(self.client.get(f"/v1/phone/commands/{command_id}", headers=HEADERS).json()["state"], "done")

    def test_unknown_bad_and_stranger(self):
        self.assertEqual(self.client.post("/v1/phone/commands/nope/claim", headers=HEADERS).status_code, 404)
        self.assertEqual(self.send({"command": "navigate", "args": {}}).status_code, 400)
        self.assertEqual(self.send({"intent": {"op": "teleport"}}).status_code, 400)
        self.assertEqual(self.client.post("/v1/phone/commands", json={"command": "media", "args": {"key": "next"}},
                                          headers={"X-Diablo-Token": "nope"}).status_code, 403)

    def test_expiry(self):
        command_id = self.send({"intent": {"op": "media_key", "key": "play_pause"}, "wait": 0}).json()["id"]
        phone.queue.items[command_id]["expires"] = time.time() - 1
        self.assertEqual(self.client.get("/v1/phone/commands", headers=HEADERS).json()["commands"], [])
        self.assertEqual(self.client.post(f"/v1/phone/commands/{command_id}/claim", headers=HEADERS).status_code, 404)
        self.assertEqual(self.client.get(f"/v1/phone/commands/{command_id}", headers=HEADERS).json()["state"], "expired")

    def test_the_sender_waits_for_the_phone(self):
        async def run():
            transport = httpx.ASGITransport(app=server.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://hub.example.com", headers=HEADERS) as client:
                sender = asyncio.create_task(client.post(
                    "/v1/phone/commands", json={"command": "timer", "args": {"seconds": 60}, "wait": 5}))
                pending = []
                for _ in range(200):
                    pending = (await client.get("/v1/phone/commands")).json()["commands"]
                    if pending:
                        break
                    await asyncio.sleep(0.01)
                [command] = pending
                await client.post(f"/v1/phone/commands/{command['id']}/claim")
                await client.post(f"/v1/phone/commands/{command['id']}/result", json={"ok": False, "detail": "no clock app"})
                return (await asyncio.wait_for(sender, 10)).json()

        started = time.monotonic()
        answers = [asyncio.run(run())]
        self.assertLess(time.monotonic() - started, 4)
        [answer] = answers
        self.assertEqual((answer["state"], answer["detail"]), ("failed", "no clock app"))
        self.assertEqual(phone.command_line(answer), "His phone could not run it (timer for 1 min): no clock app.")

    def test_the_tool_posts_to_the_hub(self):
        def post(url, headers, json, timeout):
            self.assertTrue(url.endswith("/v1/phone/commands"))
            self.assertEqual(headers, {"X-Diablo-Token": TOKEN})
            return self.client.post("/v1/phone/commands", json=dict(json, wait=0), headers=headers)

        with mock.patch("httpx.post", side_effect=post), mock.patch("hub.config.get_config", return_value={"hub_token": TOKEN}):
            line = toolcall.run("phone_command", {"command": "navigate", "args": {"place": "Sometown"}})
            self.assertTrue(line.startswith("Sent (navigation to Sometown), but the phone has not picked it up yet"), line)
            self.assertTrue(toolcall.run("phone_command", {"command": "navigate", "args": {}}).startswith("Not sent: place is missing"))
        self.assertEqual(phone.command_line({"state": "done", "spec": {"label": "navigation to Sometown"}, "detail": ""}),
                         "Started on his phone: navigation to Sometown.")


class TestHooks(PhoneCase):
    def setUp(self):
        super().setUp()
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        for name, value in (("allowed", True), ("is_standby", False)):
            gate = mock.patch.object(duty, name, return_value=value)
            gate.start()
            self.addCleanup(gate.stop)
        self.client = TestClient(server.app)

    def test_no_audit_yet(self):
        self.assertEqual(json.loads(toolcall.run("phone_hooks", {})), {"error": phone.NO_HOOKS})
        self.assertEqual(self.client.get("/v1/phone/hooks", headers=HEADERS).status_code, 404)

    def test_gzip_and_plain_uploads(self):
        packed = gzip.compress(json.dumps(audit()).encode())
        response = self.client.post("/v1/phone/hooks", content=packed, headers=dict(HEADERS, **{"Content-Encoding": "gzip"}))
        self.assertEqual(response.json(), {"ok": True, "apps": 2})
        self.assertTrue((Path(self.tmp.name) / "phone" / "phone-hooks.json.gz").exists())
        self.assertTrue(settings.get("phone.hooks_at"))
        response = self.client.post("/v1/phone/hooks", content=json.dumps(audit()).encode(),
                                    headers=dict(HEADERS, **{"Content-Type": "application/json"}))
        self.assertEqual(response.json()["apps"], 2)
        self.assertEqual(self.client.post("/v1/phone/hooks", content=b"[1, 2]", headers=HEADERS).status_code, 400)
        self.assertEqual(self.client.post("/v1/phone/hooks", content=b"\x1f\x8bnot gzip", headers=HEADERS).status_code, 400)

    def test_the_three_views(self):
        phone.store_hooks(json.dumps(audit()).encode(), now=NOW)
        over = json.loads(toolcall.run("phone_hooks", {}))
        self.assertEqual(over["apps_total"], 2)
        music = over["apps"][0]
        self.assertEqual((music["package"], music["activities"], music["schemes"], music["hosts"]),
                         ("com.example.music", 1, ["examplemusic"], ["search"]))
        one = json.loads(toolcall.run("phone_hooks", {"app": "example music"}))
        self.assertEqual(one["activities"][0]["name"], "com.example.music.SearchActivity")
        found = json.loads(toolcall.run("phone_hooks", {"query": "MEDIA_BUTTON"}))
        self.assertEqual([(m["package"], m["kind"]) for m in found["matches"]], [("com.example.music", "receiver")])
        found = json.loads(toolcall.run("phone_hooks", {"query": "liked"}))
        self.assertEqual([m["kind"] for m in found["matches"]], ["shortcut"])
        self.assertIn("error", json.loads(toolcall.run("phone_hooks", {"app": "nothing"})))
        self.assertEqual(self.client.get("/v1/phone/hooks?query=examplemusic", headers=HEADERS).json()["total"], 1)
        self.assertEqual(len(self.client.get("/v1/phone/hooks?full=true", headers=HEADERS).json()["apps"]), 2)

    def test_big_answers_are_cut(self):
        big = audit()
        filters = [{"actions": [f"com.example.ACTION_{n}" for n in range(40)],
                    "data": [{"scheme": "https", "host": f"h{n}.example.com", "path": "/x" * 20} for n in range(40)]}]
        big["apps"][0]["activities"] = [{"name": f"com.example.music.A{n}", "permission": None, "filters": filters}
                                        for n in range(30)]
        big["apps"] += [{"package": f"com.example.app{n}", "label": f"App {n} " + "x" * 200, "system": True,
                         "activities": [], "services": [], "receivers": [], "providers": []} for n in range(400)]
        phone.store_hooks(json.dumps(big).encode(), now=NOW)
        self.assertLessEqual(len(toolcall.run("phone_hooks", {})), phone.OVERVIEW_BYTES)
        one = json.loads(toolcall.run("phone_hooks", {"app": "com.example.music"}))
        self.assertIn("trimmed", one)
        self.assertEqual(len(one["activities"]), 30)
        self.assertLessEqual(len(json.dumps(one)), phone.APP_BYTES + 200)


if __name__ == "__main__":
    unittest.main()
