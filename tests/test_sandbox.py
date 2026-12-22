"""A session of his brain is shut in: the hub's config, its database and the ssh keys are not there, and its work still is (#458)."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import agent, brains, claudecli, config, db, devices, lockguard, looking, outside, rules, sandbox, server, session, settings, toolroutes, tools
from hub.parts.connections import keyring

ROOT = Path(__file__).resolve().parent.parent
KEY = "-----BEGIN OPENSSH " + "PRIVATE KEY-----\nnot a real one\n"


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.home() if os.environ.get("CI") else None)
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.hub = self.home / "diablo-hub"
        for name, text in {"diablo-hub/config.toml": 'hub_token = "hub-secret"', "diablo-hub/config.toml.bak-1": "hub-secret", "diablo-hub/diablo.db.bak-2": "old",
                           "diablo-hub/hub/code.py": "x = 1", "diablo-hub/home/notes.md": "his notes", ".ssh/id_box": KEY, ".ssh/id_box.pub": "ssh-ed25519 AAAA",
                           ".ssh/config": "Host *", ".config/diablo/local.env": "hub-secret", ".config/diablo/voices.json": "{}",
                           ".local/state/diablo-keys/connections.json": "hub-secret", "run/systemd/private": "x", "diablo-hub/bridges/whatsapp/data/keys.db": "hub-secret"}.items():
            path = self.home / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        db.init(str(self.hub / "diablo.db"))
        for patch in (mock.patch.dict(os.environ, {"HOME": str(self.home), "XDG_RUNTIME_DIR": str(self.home / "run"), "DIABLO_HUB_DB": str(self.hub / "diablo.db"),
                                                   "DIABLO_HUB_CONFIG": str(self.hub / "config.toml"), "XDG_CONFIG_HOME": str(self.home / ".config")}),
                      mock.patch.object(sandbox, "HUB_ROOT", self.hub), mock.patch.object(lockguard, "STATE", self.home / "locks"),
                      mock.patch.object(devices, "get_config", lambda: {"hub_token": "hub-secret"}),
                      mock.patch.dict(session._open, {"at": f"http://127.0.0.1:8755{toolroutes.PATH}"}), mock.patch.dict(session._keys, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)
        os.environ.pop("DIABLO_CONNECTION_KEYS", None)
        self.addCleanup(sandbox.close)

    def inside(self, command):
        done = subprocess.run(sandbox.wrap(["sh", "-c", command]), env=sandbox.environment(dict(os.environ, HUE_KEY="hub-secret")), capture_output=True, text=True, timeout=30)
        return done.returncode, done.stdout + done.stderr


@unittest.skipUnless(sandbox.able(), "bubblewrap does not work here")
class TestInside(Case):
    def test_the_config_the_database_and_every_key_are_gone(self):
        for path in ("diablo-hub/config.toml", "diablo-hub/config.toml.bak-1", "diablo-hub/diablo.db", "diablo-hub/diablo.db-wal", "diablo-hub/diablo.db.bak-2",
                     ".config/diablo/local.env", ".local/state/diablo-keys/connections.json", ".ssh/id_box", "diablo-hub/bridges/whatsapp/data/keys.db"):
            code, said = self.inside(f"cat ~/{path}")
            self.assertFalse(code == 0 and said, path)
        code, said = self.inside("grep -rs hub-secret ~ ; env | grep hub-secret; cat /proc/[0-9]*/environ | grep -a hub-secret")
        self.assertEqual(said, "")

    def test_no_process_of_the_hub_is_there_to_look_through(self):
        self.assertNotEqual(self.inside(f"ls /proc/{os.getpid()}/root/")[0], 0)
        self.assertNotIn("private", self.inside("ls $XDG_RUNTIME_DIR/systemd")[1])

    def test_his_work_is_there_and_the_code_cannot_be_changed(self):
        self.assertEqual(self.inside("cat ~/diablo-hub/home/notes.md ~/.config/diablo/voices.json ~/.ssh/config; echo more >> ~/diablo-hub/home/notes.md")[0], 0)
        self.assertIn("more", (self.hub / "home" / "notes.md").read_text())
        self.assertNotEqual(self.inside("echo y >> ~/diablo-hub/hub/code.py")[0], 0)
        self.assertNotEqual(self.inside("echo y > ~/diablo-hub/hub/new.py")[0], 0)

    def test_ssh_signs_with_a_key_it_cannot_read(self):
        (self.home / ".ssh" / "id_box").unlink()
        (self.home / ".ssh" / "id_box.pub").unlink()
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "test", "-f", str(self.home / ".ssh" / "id_box")], check=True)
        self.assertIn("hostname 192.0.2.7", self.inside("ssh -G 192.0.2.7")[1])
        code, said = self.inside("ssh-add -L && ! grep -q PRIVATE ~/.ssh/id_box && echo tea > /tmp/$$.txt && ssh-keygen -Y sign -n file -f ~/.ssh/id_box.pub /tmp/$$.txt && rm /tmp/$$.txt*")
        self.assertEqual(code, 0, said)
        self.assertIn("ssh-ed25519", said)

    def test_the_api_brains_shell_is_shut_in_too(self):
        self.assertNotIn("hub-secret", agent._run_shell("cat ~/diablo-hub/config.toml"))
        self.assertIn("his notes", agent._run_shell("cat ~/diablo-hub/home/notes.md"))


class TestTheSwitch(Case):
    def test_off_by_the_setting_by_the_tools_and_where_it_cannot_be(self):
        with mock.patch.object(sandbox, "able", lambda: "/usr/bin/bwrap"):
            self.assertTrue(sandbox.on())
            settings.set_setting("brain.sandbox", "off")
            self.assertFalse(sandbox.on())
            settings.set_setting("brain.sandbox", "on")
            settings.set_setting("brain.tools", "beside")
            self.assertFalse(sandbox.on())
            settings.set_setting("brain.tools", "hub")
        with mock.patch.object(sandbox, "able", lambda: ""):
            self.assertFalse(sandbox.on())
            self.assertEqual(sandbox.state(), "missing")

    def test_the_environment_loses_the_keys_and_keeps_the_brains_own(self):
        with mock.patch.object(sandbox, "agent", lambda: ""):
            env = sandbox.environment({"HUE_KEY": "x", "DIABLO_HUB_DB": "x", "SSH_AUTH_SOCK": "x", "CLAUDE_CODE_OAUTH_TOKEN": "a", "PATH": "b", session.ENV: "c"})
        self.assertEqual(env, {"CLAUDE_CODE_OAUTH_TOKEN": "a", "PATH": "b", session.ENV: "c"})

    def test_ssh_back_to_this_box_is_refused_and_to_another_is_not(self):
        sandbox.is_here.cache_clear()
        self.addCleanup(sandbox.is_here.cache_clear)
        self.assertIn("hub_look", sandbox.refused("ssh localhost cat x"))
        self.assertIn("hub_look", sandbox.refused("cd /tmp; ssh alex@127.0.0.1 'cat x'"))
        self.assertIsNone(sandbox.refused("ssh 192.0.2.7 uptime"))
        for copy in ("scp localhost:x /tmp/x", "rsync -a alex@localhost:x/ y", "sftp localhost", "scp scp://localhost/x y"):
            self.assertIn("hub_look", sandbox.refused(copy) or "", copy)
        for copy in ("scp 192.0.2.7:x /tmp/x", "scp x y", "rsync -a a/ b/"):
            self.assertIsNone(sandbox.refused(copy), copy)
        self.assertIn("as root", sandbox.refused("sudo apt install tea"))
        self.assertIsNone(sandbox.refused("ssh 192.0.2.7 sudo apt install tea"))
        self.assertIsNone(sandbox.refused("echo ssh localhost"))


class TestTheHooks(Case):
    def ask(self, which, event, headers=None):
        headers = headers if headers is not None else claudecli.mcp_config("main")["mcpServers"]["diablo"]["headers"]
        return TestClient(server.app).post(f"{toolroutes.HOOKS}/{which}", headers=headers, content=json.dumps(event))

    def test_the_rules_are_read_in_the_hub(self):
        reply = self.ask("rules", {"tool_name": "Bash", "tool_input": {"command": "sudo rm -rf /srv/x"}})
        code, _, said = reply.text.partition("\n")
        self.assertEqual(code, "2")
        self.assertIn("root", said)
        self.assertEqual(self.ask("rules", {"tool_name": "Bash", "tool_input": {"command": "ls"}}).text, "0\n")
        with mock.patch.object(sandbox, "able", lambda: "/usr/bin/bwrap"):
            self.assertIn("hub_look", self.ask("rules", {"tool_name": "Bash", "tool_input": {"command": "ssh localhost id"}}).text)
        self.assertEqual(self.ask("rules", {}, {}).status_code, 403)
        self.assertEqual(self.ask("other", {}).status_code, 422)

    def test_a_marked_turn_is_checked_there_too(self):
        event = {"tool_name": "Write", "tool_input": {"file_path": "a"}}
        self.assertEqual(self.ask("outside", event).text, "0\n")
        outside.mark("main", "a web page")
        self.assertTrue(self.ask("outside", event).text.startswith("2\nNot run yet"))

    def test_a_session_asks_about_every_ssh_and_about_no_plain_command(self):
        for command, code in (("ssh box id", 2), ("scp a box:b", 2), ("ls -la", 0), ("echo {tea}", 0)):
            event = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
            for key, wanted in (("k", code), ("", 0)):
                done = subprocess.run(["sh", str(ROOT / "hub" / "rules.sh"), "bash", "false", str(ROOT), "x", "main"], input=event, capture_output=True, text=True,
                                      env={**os.environ, session.ENV: key, "DIABLO_HUB_URL": "http://127.0.0.1:1"})
                self.assertEqual(done.returncode, wanted, (command, key))

    def shell(self, script, answer, **env):
        """The hook's own shell with a curl that gives this answer."""
        fake = self.home / "bin" / "curl"
        fake.parent.mkdir(exist_ok=True)
        fake.write_text(f"#!/bin/sh\ncat >/dev/null\n{answer}\n")
        fake.chmod(0o755)
        args = {"rules": ["all", "false", str(ROOT), "x", "main"], "outside": ["change", str(self.home / "marks"), "false", str(ROOT), "main"]}[script]
        (self.home / "marks").write_text("a web page\n")
        done = subprocess.run(["sh", str(ROOT / "hub" / f"{script}.sh"), *args], input="{}", capture_output=True, text=True,
                              env={**os.environ, "PATH": f"{fake.parent}:{os.environ['PATH']}", session.ENV: "k", "DIABLO_HUB_URL": "http://127.0.0.1:1"})
        return done.returncode, done.stdout, done.stderr.strip()

    def test_the_shell_passes_on_what_the_hub_says_and_refuses_when_it_says_nothing(self):
        for script in ("rules", "outside"):
            self.assertEqual(self.shell(script, "printf '0\\n'"), (0, "", ""))
            self.assertEqual(self.shell(script, "printf '0\\n{\"a\": 1}'"), (0, '{"a": 1}', ""))
            self.assertEqual(self.shell(script, "printf '2\\nrefused: no\\nand why'"), (2, "", "refused: no\nand why"))
            for broken in ("exit 7", "printf ''", "printf 'hello'"):
                code, _, said = self.shell(script, broken)
                self.assertEqual(code, 2, broken)
                self.assertIn("did not answer", said)


class TestLooking(Case):
    def test_it_reads_and_never_writes(self):
        db.add_message("phone", "user", "Buy tea", None)
        self.assertIn("Buy tea", looking.tool("hub_look", {"sql": "SELECT text FROM messages"}))
        self.assertIn("messages", looking.tool("hub_look", {"sql": "SELECT name FROM sqlite_master"}))
        brings = tools.BY_NAME["hub_look"].brings
        self.assertEqual((brings({"sql": "select text from MESSAGES"}), brings({"sql": "SELECT key FROM settings"})), ("an earlier chat", ""))
        db.add_message("hub", "assistant", "318274 is your Example login code", {"objects": [{"kind": "mail", "code": "318274"}]})
        self.assertIn("(left out) is your Example login code", looking.tool("hub_look", {"sql": "SELECT text FROM messages"}))
        for sql in ("DELETE FROM messages", "UPDATE messages SET text = 'x'", "ATTACH '/tmp/x.db' AS x", "PRAGMA writable_schema = 1", "DROP VIEW settings",
                    "SELECT 1; DELETE FROM messages", "SELECT load_extension('x')"):
            self.assertTrue(looking.tool("hub_look", {"sql": sql}).startswith("not read"), sql)

    def test_what_opens_the_hub_is_kept_back(self):
        settings.set_setting("tts_api_key", "sk-invented")
        settings.set_setting("brain.backend", "claude")
        said = looking.tool("hub_look", {"sql": "SELECT key, value FROM settings"})
        self.assertNotIn("sk-invented", said)
        self.assertIn("kept back", said)
        self.assertIn("claude", said)
        for sql in ("SELECT value FROM main.settings", "SELECT * FROM devices", "SELECT count(*) FROM pair_codes", "WITH a AS (SELECT * FROM main.settings) SELECT * FROM a",
                    "SELECT (SELECT value FROM main.settings LIMIT 1)", "SELECT value FROM settings UNION SELECT value FROM main.settings",
                    "WITH settings AS (SELECT value FROM main.settings) SELECT * FROM settings"):
            said = looking.tool("hub_look", {"sql": sql})
            self.assertTrue(said.startswith("not read"), f"{sql}: {said}")

    def test_a_long_answer_ends(self):
        self.assertIn("only the first", looking.tool("hub_look", {"sql": "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n WHERE i < 5000) SELECT i FROM n"}))
        with mock.patch.object(looking, "SECONDS", 0.05):
            self.assertIn("too long", looking.tool("hub_look", {"sql": "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT count(*) FROM n"}))


if __name__ == "__main__":
    unittest.main()
