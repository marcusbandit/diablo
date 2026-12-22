import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import db
from hub.parts.hue import hue

BRIDGE = {"hue_bridge_ip": "10.0.0.2", "hue_app_key": "key", "hue_lamps": json.dumps({"up": "3", "right": "4", "left": "5"})}

LIGHTS = {
    "3": {"state": {"on": True, "bri": 254, "xy": [0.6, 0.3], "ct": 300},
          "capabilities": {"control": {"colorgamut": [[0.69, 0.30], [0.17, 0.70], [0.15, 0.06]], "ct": {"min": 153, "max": 500}}}},
    "4": {"state": {"on": False, "bri": 100, "xy": [0.3, 0.3], "ct": 400},
          "capabilities": {"control": {"colorgamut": [[0.69, 0.30], [0.17, 0.70], [0.15, 0.06]], "ct": {"min": 153, "max": 500}}}},
    "5": {"state": {"on": True, "bri": 200, "ct": 370},
          "capabilities": {"control": {"ct": {"min": 222, "max": 454}}}},
}

SCENES = {
    "sRelax": {"name": "Relax", "type": "GroupScene", "group": "2", "lights": ["3", "4", "5"],
               "lightstates": {"3": {"on": True, "xy": [0.6, 0.3]}, "5": {"on": True, "ct": 454}}},
    "sRead": {"name": "Read", "type": "GroupScene", "group": "2", "lights": ["3", "5"]},
    "sOther": {"name": "Hallway", "type": "GroupScene", "group": "7", "lights": ["9"]},
    "sLight": {"name": "Single", "type": "LightScene", "lights": ["3"]},
}


class Reply:
    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data

    def raise_for_status(self):
        pass


class HueCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for key, value in BRIDGE.items():
            db.set_setting(key, value)


class TestLampStates(HueCase):
    def test_every_lamp_comes_from_one_read_with_its_caps(self):
        with mock.patch.object(hue.httpx, "get", return_value=Reply(LIGHTS)) as get:
            states = hue.lamp_states()
        self.assertEqual(get.call_count, 1)
        self.assertEqual(get.call_args.args[0], "http://10.0.0.2/api/key/lights")
        by_id = {s["id"]: s for s in states}
        self.assertEqual(list(by_id), ["left", "up", "right"])
        self.assertEqual(by_id["left"]["caps"], {"color": False, "ct": [2203, 4505]})
        self.assertEqual(by_id["left"]["ct"], 2703)
        self.assertEqual(by_id["up"]["caps"], {"color": True, "ct": [2000, 6536]})
        self.assertTrue(by_id["up"]["on"])
        self.assertFalse(by_id["right"]["on"])

    def test_an_unreachable_bridge_gives_no_lamps(self):
        with mock.patch.object(hue.httpx, "get", side_effect=hue.httpx.ConnectError("down")):
            self.assertEqual(hue.lamp_states(), [])


class Bridge:
    """A v1 bridge as it really behaves: a write answers success and is stored at once, even for a
    lamp it cannot reach, and a lamp that missed the command reports its real state a moment later."""

    def __init__(self, lights, deaf=(), deaf_times=1):
        self.lights = json.loads(json.dumps(lights))
        self.deaf = {light: deaf_times for light in deaf}
        self.puts = []

    def get(self, url, timeout=None):
        if url.endswith("/lights"):
            self.settle()
            return Reply(self.lights)
        return Reply(self.lights[url.rsplit("/", 1)[-1]])

    def put(self, url, json=None, timeout=None):
        light = url.split("/lights/")[1].split("/")[0]
        self.puts.append((light, dict(json)))
        before = dict(self.lights[light]["state"])
        self.lights[light]["state"].update(json)
        if self.deaf.get(light):
            self.deaf[light] -= 1
            self.lights[light]["missed"] = before
        return Reply([{"success": {f"/lights/{light}/state/{k}": v}} for k, v in json.items()])

    def settle(self):
        for info in self.lights.values():
            missed = info.pop("missed", None)
            if missed is not None and info["state"].get("reachable") is not False:
                info["state"] = missed


def room(**changes):
    lights = json.loads(json.dumps(LIGHTS))
    for light, state in changes.items():
        lights[light.lstrip("_")]["state"].update(state)
    return lights


REAL_SLEEP = time.sleep


def this_thread_sleeps(hook):
    """Patch hue's sleep for this test's thread only.

    hue.time is the time module itself, so the patch reaches every thread. A worker another test
    left running must sleep for real, or it lands in the hook too.
    """
    caller = threading.current_thread()

    def sleep(seconds):
        if threading.current_thread() is caller:
            return hook(seconds)
        return REAL_SLEEP(seconds)

    return mock.patch.object(hue.time, "sleep", side_effect=sleep)


class TestHueLight(HueCase):
    def run_with(self, bridge, *args, **kwargs):
        with mock.patch.object(hue.httpx, "get", side_effect=bridge.get), \
                mock.patch.object(hue.httpx, "put", side_effect=bridge.put):
            return hue.hue_light(*args, **kwargs)

    def test_every_lamp_is_named_with_what_it_really_did(self):
        bridge = Bridge(room(_4={"on": True}))
        result = self.run_with(bridge, "off", "all")
        self.assertEqual(result, "ceiling light: off, floor lamp: off, desk lamp: off")
        self.assertTrue(all(not info["state"]["on"] for info in bridge.lights.values()))

    def test_a_lamp_that_missed_the_command_gets_it_once_more(self):
        bridge = Bridge(room(_4={"on": True}), deaf=["5"])
        result = self.run_with(bridge, "off", "all")
        self.assertEqual(result, "ceiling light: off, floor lamp: off, desk lamp: off")
        self.assertEqual([light for light, _ in bridge.puts], ["3", "4", "5", "5"])

    def test_a_lamp_still_on_after_two_tries_is_said_plainly(self):
        bridge = Bridge(room(_4={"on": True}), deaf=["3", "5"], deaf_times=2)
        result = self.run_with(bridge, "off", "all")
        self.assertEqual(result, "ceiling light: still on after two tries, floor lamp: off, "
                                 "desk lamp: still on after two tries")

    def test_an_unreachable_lamp_is_named_and_not_called_off(self):
        bridge = Bridge(room(_4={"on": True, "reachable": False}))
        result = self.run_with(bridge, "off", "all")
        self.assertIn("floor lamp: not reachable, the bridge cannot switch it", result)
        self.assertNotIn("floor lamp: off", result)
        self.assertEqual([light for light, _ in bridge.puts], ["3", "4", "5"])

    def test_brightness_that_did_not_take_is_reported(self):
        bridge = Bridge(room(), deaf=["3"], deaf_times=2)
        result = self.run_with(bridge, "on", "ceiling", brightness=80)
        self.assertEqual(result, "ceiling light: on at 100% brightness after two tries")

    def test_without_verify_nothing_is_read_back(self):
        bridge = Bridge(room(), deaf=["5"])
        with mock.patch.object(hue.httpx, "get", side_effect=bridge.get) as get, \
                mock.patch.object(hue.httpx, "put", side_effect=bridge.put):
            result = hue.hue_light("off", "desk", verify=False)
        self.assertEqual(result, "desk lamp: off")
        self.assertFalse(any(call.args[0].endswith("/lights") for call in get.call_args_list))

    def test_a_bridge_that_gives_no_read_back_says_so(self):
        bridge = Bridge(room())
        def reads(url, timeout=None):
            if url.endswith("/lights"):
                raise hue.httpx.ConnectError("gone")
            return bridge.get(url)
        with mock.patch.object(hue.httpx, "get", side_effect=reads), \
                mock.patch.object(hue.httpx, "put", side_effect=bridge.put):
            result = hue.hue_light("off", "desk")
        self.assertEqual(result, "desk lamp: sent, but the bridge gave no read-back")


    def test_a_newer_change_during_the_check_is_not_undone(self):
        bridge = Bridge(room(), deaf=["5"])
        later = []

        def meanwhile(seconds):
            if not later:
                later.append(hue.hue_light("on", "desk", verify=False))

        with this_thread_sleeps(meanwhile):
            result = self.run_with(bridge, "off", "desk")
        self.assertEqual(result, "desk lamp: off")
        self.assertEqual(later, ["desk lamp: on"])
        self.assertEqual([patch["on"] for _, patch in bridge.puts], [False, True])
        self.assertTrue(bridge.lights["5"]["state"]["on"])

    def test_a_write_that_fails_on_one_lamp_still_switches_and_checks_the_rest(self):
        bridge = Bridge(room())
        def put(url, json=None, timeout=None):
            if "/lights/4/" in url:
                raise hue.httpx.ConnectTimeout("slow")
            return bridge.put(url, json=json)
        with mock.patch.object(hue.httpx, "get", side_effect=bridge.get), \
                mock.patch.object(hue.httpx, "put", side_effect=put):
            result = hue.hue_light("off", "all")
        self.assertEqual(result, "ceiling light: off, floor lamp: the bridge did not answer, desk lamp: off")
        self.assertEqual(result.missed, {"right"})
        self.assertFalse(result.failed())

    def test_a_bridge_that_is_down_says_so_once(self):
        with mock.patch.object(hue.httpx, "get", side_effect=hue.httpx.ConnectError("down")):
            result = hue.hue_light("off", "all")
        self.assertEqual(result, "the bridge did not answer, sir")
        self.assertTrue(result.failed())

    def test_a_refused_retry_is_called_refused(self):
        bridge = Bridge(room(), deaf=["5"])
        def put(url, json=None, timeout=None):
            if bridge.puts:
                return Reply([{"error": {"type": 201}}])
            return bridge.put(url, json=json)
        with mock.patch.object(hue.httpx, "get", side_effect=bridge.get), \
                mock.patch.object(hue.httpx, "put", side_effect=put):
            self.assertEqual(hue.hue_light("off", "desk"), "desk lamp: refused")

    def test_a_lost_second_read_keeps_what_the_first_one_saw(self):
        bridge = Bridge(room(), deaf=["5"], deaf_times=2)
        reads = []
        def get(url, timeout=None):
            if url.endswith("/lights"):
                reads.append(url)
                if len(reads) == 2:
                    raise hue.httpx.ConnectError("gone")
            return bridge.get(url)
        with mock.patch.object(hue.httpx, "get", side_effect=get), \
                mock.patch.object(hue.httpx, "put", side_effect=bridge.put):
            result = hue.hue_light("off", "desk")
        self.assertEqual(result, "desk lamp: still on, and gave no read-back after a second try")

    def test_several_lamps_by_name_are_changed_and_checked_together(self):
        bridge = Bridge(room())
        sleeps = []
        with this_thread_sleeps(sleeps.append):
            result = self.run_with(bridge, "on", ["up", "right"], color="#00ff00")
        self.assertEqual(result, "ceiling light: on, color #00ff00, floor lamp: on, color #00ff00")
        self.assertEqual(len(sleeps), 1)


class TestPanelTap(HueCase):
    def tap(self, bridge, action, args):
        from hub.parts.hue import lights
        lights._cache.clear()
        with mock.patch.object(hue.httpx, "get", side_effect=bridge.get), \
                mock.patch.object(hue.httpx, "put", side_effect=bridge.put):
            return lights.act(action, args)

    def test_a_tap_on_a_lamp_that_cannot_be_reached_fails(self):
        from hub.modules.common import ActFailed
        bridge = Bridge(room(_4={"reachable": False}))
        with self.assertRaises(ActFailed) as failed:
            self.tap(bridge, "toggle", {"lamp": "floor"})
        self.assertIn("not reachable", str(failed.exception))

    def test_all_off_with_one_lamp_away_still_counts_and_names_it(self):
        bridge = Bridge(room(_4={"reachable": False}))
        result = self.tap(bridge, "scene", {"name": "off"})
        self.assertIn("desk lamp: off", result)
        self.assertIn("floor lamp: not reachable", result)

class TestScenes(HueCase):
    def test_only_the_rooms_group_scenes_are_listed_with_colours_when_known(self):
        with mock.patch.object(hue.httpx, "get", return_value=Reply(SCENES)):
            listed = hue.scenes()
        self.assertEqual([s["name"] for s in listed], ["Read", "Relax", "Single"])
        relax = next(s for s in listed if s["id"] == "sRelax")
        self.assertEqual(len(relax["colors"]), 2)
        self.assertTrue(all(c.startswith("#") and len(c) == 7 for c in relax["colors"]))
        read = next(s for s in listed if s["id"] == "sRead")
        self.assertNotIn("colors", read)
        self.assertEqual((read["group"], relax["group"]), ("2", "2"))

    def test_recalling_a_scene_puts_it_on_its_group(self):
        with mock.patch.object(hue.httpx, "get", return_value=Reply(SCENES)), \
                mock.patch.object(hue.httpx, "put", return_value=Reply([{"success": {"/groups/2/action/scene": "sRelax"}}])) as put:
            result = hue.recall_scene("sRelax")
        self.assertEqual(result, "Relax: scene on")
        self.assertEqual(put.call_args.args[0], "http://10.0.0.2/api/key/groups/2/action")
        self.assertEqual(put.call_args.kwargs["json"], {"scene": "sRelax"})

    def test_a_scene_without_a_group_is_listed_and_recalled_through_group_zero(self):
        with mock.patch.object(hue.httpx, "get", return_value=Reply(SCENES)), \
                mock.patch.object(hue.httpx, "put", return_value=Reply([{"success": {}}])) as put:
            listed = hue.scenes()
            self.assertIn("sLight", [s["id"] for s in listed])
            self.assertEqual(hue.recall_scene("sLight"), "Single: scene on")
        self.assertEqual(put.call_args.args[0], "http://10.0.0.2/api/key/groups/0/action")

    def test_a_known_group_and_name_skip_the_scene_read(self):
        with mock.patch.object(hue.httpx, "get") as get, \
                mock.patch.object(hue.httpx, "put", return_value=Reply([{"success": {}}])) as put:
            self.assertEqual(hue.recall_scene("sRelax", "2", "Relax"), "Relax: scene on")
        get.assert_not_called()
        self.assertEqual(put.call_args.args[0], "http://10.0.0.2/api/key/groups/2/action")

    def test_a_refusal_an_unknown_id_and_a_dead_bridge_each_say_so(self):
        with mock.patch.object(hue.httpx, "get", return_value=Reply(SCENES)):
            with mock.patch.object(hue.httpx, "put", return_value=Reply([{"error": {"type": 201}}])):
                self.assertEqual(hue.recall_scene("sRelax"), "Relax: refused")
            self.assertEqual(hue.recall_scene("nope"), "unknown scene nope")
        with mock.patch.object(hue.httpx, "get", side_effect=hue.httpx.ConnectError("down")):
            self.assertIn("did not answer", hue.recall_scene("sRelax"))

    def test_without_a_bridge_there_are_no_scenes(self):
        db.set_setting("hue_bridge_ip", "")
        self.assertEqual(hue.scenes(), [])
        self.assertIn("no hue bridge", hue.recall_scene("sRelax"))


class TestLampNames(unittest.TestCase):
    def test_each_lamp_answers_to_its_name_its_word_and_its_extras(self):
        names, aliases = hue._parse("left=desk lamp,up=ceiling light|overhead|top, right=")
        self.assertEqual(names, {"left": "desk lamp", "up": "ceiling light", "right": "right"})
        targets = hue._targets(names, aliases)
        for word, slot in (("desk", "left"), ("the desk lamp", "left"), ("ceiling", "up"), ("overhead", "up"),
                           ("the top", "up"), ("right", "right")):
            self.assertEqual(targets[word], slot, word)
        self.assertNotIn("lamp", targets)

    def test_without_names_each_lamp_answers_to_its_slot(self):
        self.assertEqual(hue._parse("left,up,right")[0], {"left": "left", "up": "up", "right": "right"})
        self.assertEqual(hue._targets(*hue._parse("left,up,right"))["the up"], "up")

    def test_jev_hears_every_word_a_lamp_answers_to(self):
        from hub.parts.hue import quick

        self.assertEqual(hue.TARGETS["overhead"], "up")
        self.assertEqual(quick.TARGETS["ceiling light"], "the ceiling light, the overhead")
        self.assertEqual(quick.TARGETS["desk lamp"], "the desk lamp")
