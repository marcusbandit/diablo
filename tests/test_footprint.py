"""What a fresh session of the hub starts with stays small, and nothing he relies on is left out (#597)."""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import brains, charter, footprint, lockguard, mcp_server, modules, personas

CHARTER_CHARS = 25800
LOADED_TOOL_CHARS = 15500
DEFERRED_NAME_CHARS = 5000
SKILL_CHARS = 3500


def listed(persona):
    with mock.patch.dict("os.environ", {"DIABLO_PERSONA": persona}):
        return mcp_server.tools()


def flag(argv, name):
    return argv[argv.index(name) + 1]


class TestBudget(unittest.TestCase):
    """Each part of the fixed start has its own ceiling, so a failure says what grew. Raise one only
    after `python -m hub.footprint` on the Pi still prints at most 30,000 tokens for both."""

    def test_the_charter(self):
        for text in (charter.CHARTER, charter.MILIM_CHARTER):
            self.assertLessEqual(len(text), CHARTER_CHARS, text[:20])

    def test_the_tools_loaded_up_front(self):
        for persona in personas.PERSONAS:
            loaded = [tool for tool in listed(persona) if tool.get("_meta")]
            size = sum(len(json.dumps({k: v for k, v in tool.items() if k != "_meta"})) for tool in loaded)
            self.assertLessEqual(size, LOADED_TOOL_CHARS, persona)

    def test_the_names_of_the_other_tools(self):
        names = [f"mcp__diablo__{tool['name']}" for tool in listed(personas.DIABLO) if not tool.get("_meta")]
        self.assertLessEqual(len("\n".join(names)), DEFERRED_NAME_CHARS)

    def test_the_skill_list_is_capped_however_many_he_learns(self):
        self.assertLessEqual(int(footprint.environment({})["SLASH_COMMAND_TOOL_CHAR_BUDGET"]), SKILL_CHARS)

    def test_only_the_built_in_tools_he_uses(self):
        self.assertLessEqual(len(footprint.BUILTINS), 9)


class TestWhatIsLeftOut(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        patch = mock.patch.dict("os.environ", {"CLAUDE_CONFIG_DIR": self.folder.name})
        patch.start()
        self.addCleanup(patch.stop)

    def put(self, text):
        (Path(self.folder.name) / "settings.json").write_text(text)

    def test_the_box_rules_never_load(self):
        argv = footprint.arguments("main")
        settings = json.loads(flag(argv, "--settings"))
        self.assertEqual(flag(argv, "--setting-sources"), "project")
        self.assertIn("**/.claude/rules/**", settings["claudeMdExcludes"])
        self.assertIn("**/CLAUDE.md", settings["claudeMdExcludes"])
        self.assertEqual(flag(argv, "--system-prompt"), charter.charter())
        self.assertNotIn("--append-system-prompt", argv)

    def test_her_session_is_as_small_as_his(self):
        argv = footprint.arguments("main", personas.MILIM)
        self.assertEqual(flag(argv, "--system-prompt"), charter.charter(personas.MILIM))
        self.assertEqual(flag(argv, "--tools"), flag(footprint.arguments("main"), "--tools"))

    def test_the_hooks_of_the_box_still_guard_the_session(self):
        guard = [{"matcher": "Bash", "hooks": [{"type": "command", "command": "guard"}]}]
        self.put(json.dumps({"hooks": {"PreToolUse": guard, "Stop": guard}, "model": "other"}))
        settings = json.loads(footprint.session_settings("main"))
        own = json.loads(lockguard.hook_settings("main"))["hooks"]["PreToolUse"]
        self.assertEqual(settings["hooks"]["PreToolUse"], own + guard)
        self.assertEqual(settings["hooks"]["Stop"], guard)
        self.assertNotIn("model", settings)

    def test_a_broken_or_missing_settings_file_keeps_the_lock_guard(self):
        own = json.loads(lockguard.hook_settings("main"))["hooks"]
        for text in (None, "{", "[]", '{"hooks": []}', '{"hooks": {"PreToolUse": "x"}}'):
            if text is not None:
                self.put(text)
            self.assertEqual(json.loads(footprint.session_settings("main"))["hooks"], own, text)


class TestNothingHeNeedsIsGone(unittest.TestCase):
    def test_no_t3_tool_is_denied(self):
        argv = footprint.arguments("main")
        self.assertNotIn("--disallowedTools", argv)
        denied = [entry["serverName"] for entry in json.loads(flag(argv, "--settings"))["deniedMcpServers"]]
        self.assertFalse([name for name in denied if "t3" in name.lower()])

    def test_his_calendar_and_drive_are_reachable_and_gmail_is_not(self):
        for name in ("Google Calendar", "Google Drive", "Google Docs"):
            self.assertNotIn(f"claude.ai {name}", footprint.CONNECTORS_LEFT_OUT)
        self.assertIn("claude.ai Gmail", footprint.CONNECTORS_LEFT_OUT)

    def test_every_built_in_the_lock_and_the_charter_count_on(self):
        for name in ("Bash", "Skill", "ToolSearch", "WebSearch", "WebFetch"):
            self.assertIn(name, footprint.BUILTINS)

    def test_the_charter_lists_exactly_the_loaded_tools(self):
        line = next(line for line in charter.CHARTER.splitlines() if "quick tools are loaded already" in line)
        said = set(re.findall(r"[a-z0-9]+(?:_[a-z0-9]+)+|\bguests\b|\bnow\b", line.split("already:")[1].split(".")[0]))
        self.assertEqual(said, set(mcp_server.ALWAYS_LOADED))

    def test_every_tool_the_charter_names_exists(self):
        with mock.patch.object(modules, "module_enabled", return_value=True, create=True):
            names = {tool["name"] for persona in personas.PERSONAS for tool in listed(persona)}
        for name in ("workout_log", "meal_status", "food_delivery_options", "phone_command", "phone_trip", "desk_call",
                     "room_camera", "emit_object", "restart_self", "review_wake_clips", "stage_window", "show_on_screen"):
            self.assertIn(name, charter.whole())
            self.assertIn(name, names)

    def test_rules_never_wait_for_a_tool(self):
        for text in (charter.CHARTER, charter.MILIM_CHARTER):
            for piece in ("is locked\n", "# Buying things for him", "guests", "say-so",
                          "never delete projects, threads or worktrees unless he says so"):
                self.assertIn(piece, text)

    def test_a_rule_kept_with_its_tool_is_still_there(self):
        said = {tool["name"]: json.dumps(tool) for tool in listed(personas.DIABLO)}
        for name, piece in (("restart_self", "call it first"), ("restart_self", "t3_thread_send"), ("restart_self", "never stop or restart the unit by hand"),
                            ("review_wake_clips", "Only file yes or no when he said so")):
            self.assertIn(piece, said[name])


class TestTheSessionUsesIt(unittest.TestCase):
    def test_a_change_to_the_start_respawns_the_session(self):
        session = brains.ClaudeSession("main")
        with mock.patch.object(session, "alive", return_value=True), \
                mock.patch.object(brains, "mcp_config", return_value={"mcpServers": {}}):
            session.signature = session.current()[1]
            self.assertTrue(session.current()[0])
            with mock.patch.object(footprint, "BUILTINS", ("Bash",)):
                self.assertFalse(session.current()[0])


if __name__ == "__main__":
    unittest.main()
