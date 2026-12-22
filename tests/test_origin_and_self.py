import asyncio
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import brains, charter, db, devices, doors, duty, parts, server, skillbook
from hub.parts.telegram import bot

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}


class OriginCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        for target in (server, devices):
            config = mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN})
            config.start()
            self.addCleanup(config.stop)
        self.client = TestClient(server.app)

    def pair(self, name):
        token = f"device-{name}"
        db.create_device(name, devices._hash(token))
        return {"X-Diablo-Token": token}

    def chat(self, headers, **body):
        ask = mock.AsyncMock(return_value=brains.Turn(text="Done.", backend="claude"))
        with mock.patch.object(server.brains, "ask", ask), mock.patch.object(server, "publish"):
            response = self.client.post("/v1/chat", headers=headers, json={"text": "hi", **body})
        self.assertEqual(response.status_code, 200)
        return ask.call_args.kwargs["origin"]


class TestOriginFor(unittest.TestCase):
    def test_machine_token_keeps_the_old_wording(self):
        self.assertEqual(devices.origin_for({"master": True}, "phone"), "phone app")
        self.assertEqual(devices.origin_for({"master": True}, ""), "fleet app")

    def test_paired_device_names_client_and_device(self):
        caller = {"master": False, "device": {"name": "deskbox desktop"}}
        self.assertEqual(devices.origin_for(caller, "desktop"), "desktop app on deskbox desktop")
        self.assertEqual(devices.origin_for(caller, "web"), "web app on deskbox desktop")

    def test_only_real_clients_have_kinds(self):
        self.assertEqual(sorted(devices.KINDS), ["assist", "desktop", "launcher", "phone", "voice", "watch", "web"])


class TestChatOrigin(OriginCase):
    def test_paired_desktop_says_client_and_device(self):
        origin = self.chat(self.pair("deskbox desktop"), source="desktop")
        self.assertEqual(origin, "desktop app on deskbox desktop")

    def test_section_follows_the_device(self):
        from hub import sections
        section = sections.live("diablo")
        with mock.patch.object(server.sections, "live", return_value={**section, "id": "workout", "name": "Workout"}), \
                mock.patch.object(server.sections, "note_for", return_value="note"), \
                mock.patch.object(server.sections, "conv_for", return_value="sec-workout"):
            origin = self.chat(self.pair("deskbox desktop"), source="desktop", section="workout")
        self.assertEqual(origin, "desktop app on deskbox desktop, section Workout")

    def test_machine_token_is_unchanged(self):
        self.assertEqual(self.chat(HEADERS, source="phone"), "phone app")


class TestHostLine(unittest.TestCase):
    def test_primary_names_the_host(self):
        with mock.patch.object(brains.socket, "gethostname", return_value="hubbox"), \
                mock.patch.object(duty, "is_standby", return_value=False):
            head = brains.prefix("desktop app on deskbox desktop", ["a note"])
        lines = head.split("\n")
        self.assertTrue(lines[0].startswith("[desktop app on deskbox desktop, "))
        self.assertEqual(lines[1], "[running on hubbox]")
        self.assertEqual(lines[2], "a note")

    def test_standby_is_marked(self):
        with mock.patch.object(brains.socket, "gethostname", return_value="sparebox"), \
                mock.patch.object(duty, "is_standby", return_value=True):
            self.assertEqual(brains.host_line(), "[running on sparebox, standby]")

    def test_charter_is_untouched_by_the_host(self):
        first = charter.charter()
        with mock.patch.object(brains.socket, "gethostname", return_value="elsewhere"):
            brains.prefix("telegram")
        self.assertEqual(charter.charter(), first)


class TestMachineTurns(unittest.TestCase):
    def test_device_named_watcher_is_not_a_machine(self):
        with mock.patch.object(brains.settings, "get", return_value="on"), \
                mock.patch.object(brains.jev, "decide", return_value={"x": 1}) as decide:
            result = brains.jev_answer("hi", "desktop app on watcher tablet", "", ())
        self.assertEqual(result, {"x": 1})
        decide.assert_called_once()

    def test_machine_flag_skips_jev(self):
        with mock.patch.object(brains.settings, "get", return_value="on"), \
                mock.patch.object(brains.jev, "decide") as decide:
            self.assertIsNone(brains.jev_answer("hi", "t3 watcher", "", (), True))
        decide.assert_not_called()

    def test_tier_only_forced_for_machine_flag(self):
        decision = mock.MagicMock(tier="light", handoff=None)
        with mock.patch.object(brains.route, "route", return_value=decision) as route_call, \
                mock.patch.object(brains.route, "log"), mock.patch.object(brains.route, "enabled", return_value=True):
            brains.pick_tier("main", "hi", None, "desktop app on watcher tablet")
            self.assertTrue(route_call.call_args.kwargs["handoff"])
            brains.pick_tier("main", "hi", None, "t3 watcher", machine=True)
            self.assertFalse(route_call.call_args.kwargs["handoff"])

    def test_watchers_pass_the_flag(self):
        source = (Path(brains.__file__).parent / "parts" / "t3" / "watch.py").read_text()
        self.assertEqual(source.count("machine=True"), 2)


class TestApiHostLine(unittest.TestCase):
    def test_run_api_hands_the_host_line_to_the_agent(self):
        seen = {}

        def fake(text, cfg, brain, ctx):
            seen.update(ctx)
            return "ok", []

        with mock.patch.object(brains.agent, "run_agent", fake), \
                mock.patch.object(brains.socket, "gethostname", return_value="sparebox"), \
                mock.patch.object(duty, "is_standby", return_value=True):
            asyncio.run(brains.run_api("main", "hi", "telegram"))
        self.assertEqual(seen["host_line"], "[running on sparebox, standby]")

    def test_agent_prompt_carries_the_line(self):
        source = (Path(brains.__file__).parent / "agent.py").read_text()
        self.assertIn("ctx.get(\"host_line\")", source)


class SkillCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.src = Path(self.tmp.name) / "src"
        self.home = Path(self.tmp.name) / "home"
        (self.src / "alpha").mkdir(parents=True)
        (self.src / "alpha" / "SKILL.md").write_text("one")
        self.parts = Path(self.tmp.name) / "parts"
        for name, folder in (("SKILLS_SRC", self.src), ("PARTS_SRC", self.parts)):
            patch = mock.patch.object(skillbook, name, folder)
            patch.start()
            self.addCleanup(patch.stop)
        env = mock.patch.dict("os.environ", {"DIABLO_HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)

    def installed(self, name="alpha"):
        return self.home / ".claude" / "skills" / name / "SKILL.md"


class TestInstallSkills(SkillCase):
    def test_copies_into_the_brain_home(self):
        self.assertEqual(brains.install_skills(), ["alpha"])
        self.assertEqual(self.installed().read_text(), "one")

    def test_unchanged_source_is_not_copied_again(self):
        brains.install_skills()
        with mock.patch.object(brains.shutil, "copytree") as copy:
            brains.install_skills()
        copy.assert_not_called()

    def test_changed_source_replaces_the_copy(self):
        brains.install_skills()
        (self.src / "alpha" / "SKILL.md").write_text("two")
        (self.installed().parent / "stray.txt").write_text("x")
        brains.install_skills()
        self.assertEqual(self.installed().read_text(), "two")
        self.assertFalse((self.installed().parent / "stray.txt").exists())

    def test_removed_skill_is_removed_but_foreign_ones_stay(self):
        brains.install_skills()
        foreign = self.home / ".claude" / "skills" / "mine"
        foreign.mkdir()
        (foreign / "SKILL.md").write_text("keep")
        (self.src / "beta").mkdir()
        (self.src / "beta" / "SKILL.md").write_text("b")
        brains.install_skills()
        self.assertTrue(self.installed("beta").exists())
        (self.src / "alpha" / "SKILL.md").unlink()
        (self.src / "alpha").rmdir()
        brains.install_skills()
        self.assertFalse(self.installed().parent.exists())
        self.assertTrue(self.installed("beta").exists())
        self.assertTrue((foreign / "SKILL.md").exists())

    def test_the_skill_of_a_part_comes_and_goes_with_it(self):
        lamp = self.parts / "hue" / "skills" / "lamp"
        lamp.mkdir(parents=True)
        (lamp / "SKILL.md").write_text("light")
        for on, names in ((True, ["alpha", "lamp"]), (False, ["alpha"]), (True, ["alpha", "lamp"])):
            with mock.patch.object(parts, "running", lambda part: on):
                self.assertEqual(brains.install_skills(), names)
            self.assertEqual(self.installed("lamp").exists(), on)
            self.assertIn("lamp", skillbook.repo_names())

    def test_a_skill_he_switched_off_stays_off_while_its_part_was_off(self):
        lamp = self.parts / "hue" / "skills" / "lamp"
        lamp.mkdir(parents=True)
        (lamp / "SKILL.md").write_text("light")
        with mock.patch.object(parts, "running", lambda part: True):
            brains.install_skills()
        skillbook.switch("lamp", False)
        for on in (False, True):
            with mock.patch.object(parts, "running", lambda part: on):
                brains.install_skills()
        self.assertFalse(self.installed("lamp").exists())
        self.assertTrue((skillbook.off_dir() / "lamp" / "SKILL.md").exists())

    def test_a_skill_switched_on_while_its_part_is_off_waits_for_the_part(self):
        lamp = self.parts / "hue" / "skills" / "lamp"
        lamp.mkdir(parents=True)
        (lamp / "SKILL.md").write_text("light")
        with mock.patch.object(parts, "running", lambda part: True):
            brains.install_skills()
        skillbook.switch("lamp", False)
        with mock.patch.object(parts, "running", lambda part: False):
            brains.install_skills()
            skillbook.switch("lamp", True)
            brains.install_skills()
        self.assertFalse(self.installed("lamp").exists())
        with mock.patch.object(parts, "running", lambda part: True):
            brains.install_skills()
        self.assertTrue(self.installed("lamp").exists())

    def test_a_skill_kept_off_goes_with_the_folder_of_its_part(self):
        lamp = self.parts / "hue" / "skills" / "lamp"
        lamp.mkdir(parents=True)
        (lamp / "SKILL.md").write_text("light")
        with mock.patch.object(parts, "running", lambda part: True):
            brains.install_skills()
        skillbook.switch("lamp", False)
        with mock.patch.object(parts, "running", lambda part: False):
            brains.install_skills()
        shutil.rmtree(lamp)
        brains.install_skills()
        self.assertFalse((skillbook.off_dir() / "lamp").exists())

    def test_start_removes_the_old_opencode_config(self):
        self.home.mkdir(parents=True, exist_ok=True)
        (self.home / "opencode.json").write_text("{}")
        brains.ensure_skills()
        self.assertFalse((self.home / "opencode.json").exists())

    def test_a_failing_copy_is_logged_not_raised(self):
        with mock.patch.object(brains.shutil, "copytree", side_effect=OSError("read only")):
            self.assertIsNone(brains.ensure_skills())

    def test_spawn_does_not_copy(self):
        import inspect
        self.assertNotIn("install_skills", inspect.getsource(brains.ClaudeSession.spawn))

    def test_startup_copies_off_the_loop(self):
        import inspect
        source = inspect.getsource(server.on_startup)
        self.assertIn("asyncio.to_thread(brains.ensure_skills)", source)


class TestShippedSkill(unittest.TestCase):
    def setUp(self):
        self.text = (Path(brains.__file__).parent / "skills" / "diablo-self" / "SKILL.md").read_text()

    def test_short_with_front_matter(self):
        self.assertLess(len(self.text.splitlines()), 120)
        self.assertTrue(self.text.startswith("---\nname: diablo-self\n"))
        self.assertIn("description:", self.text.split("\n---")[0])
        for dash in (chr(0x2014), chr(0x2013)):
            self.assertNotIn(dash, self.text)

    def test_health_check_uses_the_tailnet_address(self):
        self.assertNotIn("127.0.0.1:8755", self.text)
        self.assertIn("tailscale ip -4", self.text)

    def test_telegram_wording_matches_the_bot(self):
        self.assertEqual((bot.TelegramChat.app, doors.chat_origin(bot.TelegramChat.app)), ("telegram", "telegram"))
        self.assertIn(doors.chat_origin(bot.TelegramChat.app, voice=True), self.text)
        self.assertNotIn("Telegram,", self.text)


if __name__ == "__main__":
    unittest.main()


class TestSpokenBrain(unittest.TestCase):
    def decide(self, origin, explicit=False, setting=None, machine=False, tier="chat"):
        decision = mock.MagicMock(tier=tier, handoff=None, explicit=explicit, model="claude-opus-5-6", effort="medium",
                                  background=())
        decision.adjusted = []
        values = {"route.spoken": setting}
        with mock.patch.object(brains.route, "route", return_value=decision), \
                mock.patch.object(brains.route, "log"), mock.patch.object(brains.route, "enabled", return_value=True), \
                mock.patch.object(brains.route.settings, "get", side_effect=lambda key, *a: values.get(key)):
            return brains.pick_tier("main", "what is on my calendar", None, origin, machine=machine)

    def test_spoken_work_that_needs_planning_is_marked_as_thinking(self):
        decision = self.decide("spoken aloud at his desk, transcribed by Whisper, the reply is spoken aloud")
        self.assertEqual((decision.model, decision.effort), ("claude-opus-5-6", "medium"))
        self.assertTrue(decision.think)

    def test_typed_lines_and_voice_notes_keep_the_tier_model(self):
        for origin in ("telegram", "desktop app on watcher tablet", "telegram voice note"):
            decision = self.decide(origin)
            self.assertEqual((decision.model, decision.effort), ("claude-opus-5-6", "medium"), origin)

    def test_asking_aloud_for_the_big_brain_sends_it_to_the_background(self):
        decision = self.decide("spoken aloud at his desk", explicit=True)
        self.assertEqual((decision.model, decision.effort), ("claude-opus-5-6", "medium"))
        self.assertEqual(decision.background, ("claude-opus-5-6", "medium"))
        self.assertFalse(decision.think)

    def test_a_locked_desk_keeps_the_asked_for_work_in_front_on_the_thinking_brain(self):
        from hub import route

        decision = route.Decision(subject="other", tier="deep", reason="", path=["x"], explicit=True)
        decision.model, decision.effort = "claude-opus-5-6", "medium"
        decision.background, decision.think = ("claude-opus-5-6", "high"), False
        with mock.patch.object(route.settings, "get", return_value=None):
            brains.keep_in_front(decision)
        self.assertEqual(decision.background, ())
        self.assertEqual((decision.model, decision.effort, decision.think), ("claude-opus-5-6", "medium", True))

    def test_a_spoken_line_that_needs_no_planning_runs_at_medium(self):
        for tier in ("fast", "voice", "standard"):
            decision = self.decide("spoken aloud at his desk", tier=tier)
            self.assertEqual((decision.model, decision.effort), ("claude-opus-5-6", "medium"), tier)
            self.assertFalse(decision.think)

    def test_a_plain_spoken_line_has_no_background_run(self):
        self.assertEqual(self.decide("spoken aloud at his desk").background, ())

    def test_the_background_run_gets_the_asked_for_brain_and_lands_in_the_app(self):
        from hub import route

        decision = route.Decision(subject="other", tier="deep", reason="", path=["x"], explicit=True)
        decision.background = ("claude-opus-5-6", "high")
        seen = {}

        async def side(conv, text, images, on_step, picked=None, on_say=None, origin="", guard=None, key=None, recap=None, order=""):
            seen.update(model=picked.model, effort=picked.effort, text=text, origin=origin)
            return brains.Turn(text="Here is the deep answer.", did="answered")

        deliver, recorded = self.run_deep(decision, side, locked_later=False)
        self.assertEqual((seen["model"], seen["effort"]), ("claude-opus-5-6", "high"))
        self.assertTrue(seen["text"].endswith("prove it"))
        self.assertEqual(deliver.await_args.args[0], "Here is the deep answer.")
        self.assertTrue(deliver.await_args.kwargs["meta"]["deep"])
        self.assertEqual(recorded.call_args.args[1], "prove it")

    def test_a_desk_that_locks_before_the_background_run_starts_stops_it(self):
        from hub import route

        decision = route.Decision(subject="other", tier="deep", reason="", path=["x"], explicit=True)
        decision.background = ("claude-opus-5-6", "high")
        side = mock.AsyncMock()
        deliver, recorded = self.run_deep(decision, side, locked_later=True)
        side.assert_not_called()
        recorded.assert_not_called()
        self.assertIn("locked", deliver.await_args.args[0])

    def run_deep(self, decision, side, locked_later):
        from hub import lockguard

        guard = lockguard.Guard(kind="voice", screen="unlocked", origin="spoken aloud at his desk")
        later = lockguard.Guard(kind="voice", screen="locked" if locked_later else "unlocked",
                                restricted=locked_later, origin=guard.origin)

        async def go():
            with mock.patch.object(brains, "run_side", side), mock.patch.object(brains.busy_turns, "_publish"), \
                    mock.patch.object(brains.lockguard, "for_turn", return_value=later), \
                    mock.patch.object(brains, "record_turn") as recorded, mock.patch.object(brains, "usage_log"), \
                    mock.patch("hub.deliver.deliver", new=mock.AsyncMock()) as deliver:
                await brains.launch_deep("main", "prove it", None, decision, guard)
                return deliver, recorded

        return asyncio.run(go())

    def test_machine_turns_are_never_switched(self):
        decision = self.decide("spoken aloud at his desk", machine=True)
        self.assertEqual(decision.model, "claude-opus-5-6")

    def test_the_setting_picks_or_turns_it_off(self):
        self.assertEqual(self.decide("spoken aloud", setting="claude-sonnet-5-5|high").model, "claude-sonnet-5-5")
        self.assertEqual(self.decide("spoken aloud", setting="off").model, "claude-opus-5-6")
