"""The two window verbs: focus only focuses, stage is Super+Shift+Enter on the named window."""

import json
import subprocess
import unittest
from unittest import mock

from hub import route, settings, tools
from hub.parts.desktop import commands as deskwords, desktools
from voice import apps, commands, window


class FakeHyprland:
    """Two windows on one workspace in the stage layout; 0x2 holds the stage. Driven by real mouse/key input only."""

    def __init__(self, layout_on=True):
        self.clients = [
            {"address": "0x1", "mapped": True, "class": "com.t3tools.T3Code", "title": "T3 Code", "workspace": {"id": 1},
             "at": [0, 0], "size": [1000, 1000]},
            {"address": "0x2", "mapped": True, "class": "zen", "title": "Zen Browser", "workspace": {"id": 1},
             "at": [1000, 0], "size": [3000, 1000]},
        ]
        self.active, self.stage, self.layout_on = "0x2", "0x2", layout_on
        self.calls = []
        self.moves = []
        self.keys = []

    def run(self, cmd, **kwargs):
        self.calls.append(cmd)
        if cmd[:3] == ["hyprctl", "-j", "clients"]:
            return self.done(json.dumps(self.clients))
        if cmd[:3] == ["hyprctl", "-j", "activewindow"]:
            cur = next((c for c in self.clients if c["address"] == self.active), {"address": self.active})
            return self.done(json.dumps(cur))
        if cmd[:3] == ["hyprctl", "-j", "activeworkspace"]:
            return self.done(json.dumps({"id": 1}))
        raise AssertionError(f"forbidden non-read hyprctl call: {cmd}")

    def move(self, x, y, **kwargs):
        self.moves.append((int(x), int(y)))
        for c in self.clients:
            cx, cy = c["at"]
            cw, ch = c["size"]
            if cx <= x <= cx + cw and cy <= y <= cy + ch:
                self.active = c["address"]
                break
        return "ok"

    def key(self, combo):
        self.keys.append(combo)
        if combo == window.STAGE_KEY:
            if not self.layout_on:
                return "ok"
            old = next(c for c in self.clients if c["address"] == self.stage)
            new = next(c for c in self.clients if c["address"] == self.active)
            old["at"], new["at"], old["size"], new["size"] = new["at"], old["at"], new["size"], old["size"]
            self.stage = self.active
        return "ok"

    @staticmethod
    def done(out, code=0):
        return subprocess.CompletedProcess([], code, stdout=out, stderr="")


class TestVerbs(unittest.TestCase):
    def setUp(self):
        self.hypr = FakeHyprland()
        for patch in (
            mock.patch("voice.window.subprocess.run", side_effect=self.hypr.run),
            mock.patch("voice.window.desktop.mouse_move_smooth", side_effect=self.hypr.move),
            mock.patch("voice.window.desktop.press_key", side_effect=self.hypr.key),
            mock.patch.object(window, "FOCUS_WAIT_S", 0.0),
        ):
            patch.start()
            self.addCleanup(patch.stop)

    def test_focus_only_focuses_and_moves_cursor_smoothly_to_the_middle(self):
        self.assertEqual(window.focus("0x1"), (True, ""))
        self.assertEqual((self.hypr.active, self.hypr.stage), ("0x1", "0x2"))
        self.assertNotIn(window.STAGE_KEY, self.hypr.keys)
        self.assertEqual(self.hypr.moves[-1], (500, 500))

    def test_stage_presses_super_shift_enter_and_moves_cursor_to_the_stage(self):
        self.assertEqual(window.stage("0x1"), (True, ""))
        self.assertEqual((self.hypr.active, self.hypr.stage), ("0x1", "0x1"))
        self.assertEqual(self.hypr.keys.count(window.STAGE_KEY), 1)
        self.assertEqual(self.hypr.moves[-1], (2500, 500))

    def test_stage_leaves_a_window_already_on_stage(self):
        self.assertEqual(window.stage("0x2"), (True, ""))
        self.assertEqual(self.hypr.keys, [])

    def test_stage_says_so_when_the_layout_is_not_the_stage(self):
        self.hypr.layout_on = False
        self.assertEqual(window.stage("0x1"), (False, "the stage layout is not on here"))

    def test_find_matches_spoken_names(self):
        self.assertEqual(window.find("T3 Code")[0]["address"], "0x1")
        self.assertEqual(window.find("zen")[0]["address"], "0x2")
        self.assertIsNone(window.find("discord")[0])

    def test_it_means_the_focused_window(self):
        self.assertEqual(window.find("it")[0]["address"], "0x2")
        self.assertEqual(window.find("")[0]["address"], "0x2")
        with mock.patch("builtins.print"):
            self.assertEqual(window.main(["stage"]), 0)
        self.assertEqual(self.hypr.stage, "0x2")

    def test_a_failed_warp_still_reports_the_focus(self):
        self.hypr.active = "0x1"
        with mock.patch("voice.window.desktop.mouse_move_smooth", return_value="ydotool failed"):
            self.assertEqual(window.focus("0x1"), (True, ""))

    def test_undo_gives_the_stage_back(self):
        with mock.patch.object(commands, "_save_history"), \
                mock.patch.object(commands, "HISTORY", commands.collections.deque(maxlen=30)):
            self.assertTrue(commands.run({"action": "stage_window", "window": "0x1", "name": "T3"})[0])
            self.assertEqual(self.hypr.stage, "0x1")
            self.assertEqual(commands.undo_last(), (True, "put the stage back"))
        self.assertEqual((self.hypr.stage, self.hypr.active), ("0x2", "0x2"))

    def test_the_cli_prints_one_line(self):
        with mock.patch("builtins.print") as said:
            self.assertEqual(window.main(["stage", "T3", "Code"]), 0)
        said.assert_called_once_with("staged com.t3tools.T3Code")

    def test_apps_skills_take_the_same_verbs(self):
        self.assertEqual(apps.focus_window({"target": "zen"}, {}), (True, "focused zen"))
        self.assertEqual(self.hypr.stage, "0x2")
        self.assertEqual(apps.stage_window({"target": "t3 code"}, {}), (True, "staged com.t3tools.T3Code"))
        self.assertEqual(self.hypr.stage, "0x1")

    def test_the_ears_run_focus_and_stage_apart(self):
        with mock.patch.object(commands, "_save_history"):
            self.assertTrue(commands._run_act({"action": "focus_window", "window": "0x1"})[0])
            self.assertEqual(self.hypr.stage, "0x2")
            self.assertTrue(commands._run_act({"action": "stage_window", "window": "0x1"})[0])
            self.assertEqual(self.hypr.stage, "0x1")


class TestRouteAndHub(unittest.TestCase):
    DESKTOP = {"windows": [{"address": "0xaa", "class": "zen", "focused": True},
                           {"address": "0xbb", "class": "com.t3tools.T3Code", "focused": False}]}

    def answer(self, action, choice):
        return {"desktop": action, "desktop_confidence": 0.95, "window": choice, "window_confidence": 0.95}

    def test_center_a_named_window_is_a_stage_act(self):
        with mock.patch.object(route.settings, "get", return_value=""):
            act = deskwords.command(self.answer("stage_window", "w2"), "center T3 Code", self.DESKTOP)
            self.assertEqual((act["action"], act["window"]), ("stage_window", "0xbb"))
            self.assertEqual(act["did"], "put com.t3tools.T3Code on the stage")
            act = deskwords.command(self.answer("stage_window", "focused"), "stage it", self.DESKTOP)
            self.assertEqual(act["window"], "0xaa")
            act = deskwords.command(self.answer("focus_window", "w1"), "focus zen", self.DESKTOP)
            self.assertEqual((act["action"], act["did"]), ("focus_window", "switched to zen"))

    def test_the_hub_tools_run_the_verb_on_the_desktop(self):
        seen = {}
        patch = mock.patch.object(settings, "get", return_value="")
        patch.start()
        self.addCleanup(patch.stop)

        def ssh(argv, **kwargs):
            seen["argv"] = argv
            return subprocess.CompletedProcess(argv, 0, stdout="staged com.t3tools.T3Code\n", stderr="")

        with mock.patch("subprocess.run", side_effect=ssh), mock.patch.object(settings, "lock_host", return_value="desk"):
            self.assertEqual(desktools.window_verb("stage", {"target": "T3 Code"}), "staged com.t3tools.T3Code")
        self.assertEqual(seen["argv"][0], "ssh")
        self.assertEqual(seen["argv"][-2], "desk")
        self.assertIn("-m voice.window stage 'T3 Code'", seen["argv"][-1])
        with mock.patch("subprocess.run", side_effect=ssh), mock.patch.object(settings, "lock_host", return_value="desk"), \
                mock.patch.dict("os.environ", {"DIABLO_DESKTOP_REPO": "~/code/diablo"}):
            desktools.window_verb("stage", {})
        self.assertTrue(seen["argv"][-1].startswith("cd code/diablo && "))
        self.assertTrue(seen["argv"][-1].endswith("-m voice.window stage ''"))
        self.assertEqual(desktools.window_verb("focus", {}), "say which window to focus")
        names = set(tools.names("session"))
        self.assertTrue({"focus_window", "stage_window"} <= names)


if __name__ == "__main__":
    unittest.main()
