"""A session of his brain is shut in: the hub's config, its database and the ssh keys are not there, and its work still is (#458)."""

import asyncio
import json
import os
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import agent, brains, claudeauth, claudecli, db, devices, guards, lockguard, looking, outside, private, sandbox, server, session, settings, shelldoors, skillbook, toolroutes, tools, transcripts
from hub.parts.connections import keyring
from hub.parts.vault import brain

ROOT = Path(__file__).resolve().parent.parent
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "diablo-tests"
KEY = "-----BEGIN OPENSSH " + "PRIVATE KEY-----\nnot a real one\n"


class Case(unittest.TestCase):
    def setUp(self):
        CACHE.mkdir(parents=True, exist_ok=True)
        folder = tempfile.TemporaryDirectory(dir=CACHE, prefix="t")
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.hub = self.home / "diablo-hub"
        for name, text in {"diablo-hub/config.toml": 'hub_token = "hub-secret"', "diablo-hub/config.toml.bak-1": "hub-secret", "diablo-hub/diablo.db.bak-2": "old",
                           "diablo-hub/hub/code.py": "x = 1", "diablo-hub/home/notes.md": "his notes", ".ssh/id_box": KEY, ".ssh/id_box.pub": "ssh-ed25519 AAAA",
                           ".ssh/config": "Host *", ".config/diablo/local.env": "hub-secret", ".config/diablo/voices.json": "{}",
                           ".local/state/diablo-keys/connections.json": "hub-secret", ".ssh/more/id_deep": KEY, ".ssh/box.ppk": "hub-secret", ".local/state/diablo/t3-mcp.json": "hub-secret",
                           ".local/state/diablo/guard/locked-x.json": "{}", ".config/kettle-secrets/a": "hub-secret", ".local/bin/tea": "x", ".bash_profile": "x", ".claude/settings.json": "{}",
                           ".claude/projects/other/memory/MEMORY.md": "x", ".claude.json": '{"mine": 1}', "Obsidian/Vault/note.md": "his notes", "Obsidian/Vault/.obsidian/app.json": "{}", ".cache/x": "x",
                           "diablo-hub/diablo-backup-1/diablo.db": "hub-secret", "diablo-hub/web/index.html": "<p>", "diablo-hub/bridges/whatsapp/data/keys.db": "hub-secret"}.items():
            path = self.home / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        db.init(str(self.hub / "diablo.db"))
        for patch in (mock.patch.dict(os.environ, {"HOME": str(self.home), "DIABLO_HUB_DB": str(self.hub / "diablo.db"),
                                                   "DIABLO_HUB_CONFIG": str(self.hub / "config.toml"), "XDG_CONFIG_HOME": str(self.home / ".config")}),
                      mock.patch.object(sandbox, "HUB_ROOT", self.hub), mock.patch.object(skillbook, "HUB_ROOT", self.hub), mock.patch.object(lockguard, "STATE", self.home / ".local" / "state" / "diablo"),
                      mock.patch.object(devices, "get_config", lambda: {"hub_token": "hub-secret"}),
                      mock.patch.dict(session._open, {"at": f"http://127.0.0.1:8755{toolroutes.PATH}"}), mock.patch.dict(session._keys, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)
        os.environ.pop("DIABLO_CONNECTION_KEYS", None)
        self.addCleanup(sandbox.close)

    def inside(self, command, *mine):
        kept = sandbox.begin()
        try:
            return self.within(kept, command, *mine)
        finally:
            sandbox.finish(kept)

    def within(self, kept, command, *mine):
        argv, env = sandbox.shut_in(["sh", "-c", command], dict(os.environ, HUE_KEY="hub-secret"), *mine, kept=kept)
        done = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=30)
        return done.returncode, done.stdout + done.stderr


@unittest.skipUnless(sandbox.able() or os.environ.get("CI"), "bubblewrap does not work here")
class TestInside(Case):
    def test_the_config_the_database_and_every_key_are_gone(self):
        for path in ("diablo-hub/config.toml", "diablo-hub/config.toml.bak-1", "diablo-hub/diablo.db", "diablo-hub/diablo.db-wal", "diablo-hub/diablo.db.bak-2",
                     ".config/diablo/local.env", ".local/state/diablo-keys/connections.json", ".ssh/id_box", ".ssh/more/id_deep", ".ssh/box.ppk", ".local/state/diablo/t3-mcp.json", ".config/kettle-secrets/a",
                     "diablo-hub/diablo-backup-1/diablo.db", "diablo-hub/bridges/whatsapp/data/keys.db"):
            code, said = self.inside(f"cat ~/{path}")
            self.assertFalse(code == 0 and said, path)
        code, said = self.inside("grep -rs hub-secret ~ ; env | grep hub-secret; cat /proc/[0-9]*/environ | grep -a hub-secret")
        self.assertEqual(said, "")

    def test_no_process_and_no_socket_from_outside_is_there(self):
        self.assertNotEqual(self.inside(f"ls /proc/{os.getpid()}/root/")[0], 0)
        self.assertEqual(self.inside("ls -A $XDG_RUNTIME_DIR; stat -c %a $XDG_RUNTIME_DIR")[1], "700\n")
        heard = socket.socket(socket.AF_UNIX)
        self.addCleanup(heard.close)
        os.chdir(self.home)
        self.addCleanup(os.chdir, ROOT)
        heard.bind(str(self.home / "s"))
        heard.listen()
        self.assertIn("False", self.inside("test -S ~/s && echo True || echo False")[1])
        self.assertEqual(self.inside("ls -A /tmp /var/tmp | grep -v tmp; ls /run")[1].split("\n")[-2:], ["user", ""])

    def test_what_runs_outside_cannot_be_changed_or_moved(self):
        for change in ("echo x >> ~/.local/bin/tea", "echo x >> ~/.bash_profile", "echo x > ~/.ssh/config", "echo x >> ~/.claude/settings.json", "echo x > ~/.claude/skills/x",
                       "echo x >> ~/Obsidian/Vault/.obsidian/app.json", "echo x >> ~/diablo-hub/web/index.html", "echo x >> ~/diablo-hub/hub/code.py", "echo y > ~/diablo-hub/hub/new.py",
                       "mkdir -p ~/.config/systemd/user", "mv ~/.ssh ~/k", "mv ~/.config ~/c", "mv ~/.local/state ~/s", "echo x > ~/new", "echo x > ~/diablo-hub/home/.claude/settings.json"):
            self.assertNotEqual(self.inside(change)[0], 0, change)
        self.assertEqual(self.inside("echo '{\"mcpServers\": 1}' > ~/.claude.json; echo x > ~/.cache/x; echo x > ~/.local/state/diablo/x; echo x > ~/diablo-hub/config.toml")[0], 0)
        self.assertEqual([(self.home / name).read_text() for name in (".claude.json", ".cache/x", "diablo-hub/config.toml")], ['{"mine": 1}', "x", 'hub_token = "hub-secret"'])
        self.assertFalse((self.home / ".local/state/diablo/x").exists())

    def test_what_a_session_writes_for_itself_stays(self):
        self.assertEqual(self.inside(f"echo more >> {self.talks()}/a.jsonl; echo more >> ~/Obsidian/Vault/note.md; echo kept > /tmp/a; echo k > ~/.cache/y")[0], 0)
        self.assertIn("more", (self.home / "Obsidian/Vault/note.md").read_text() + (self.talks() / "a.jsonl").read_text())
        self.assertEqual(self.inside("cat /tmp/a ~/.cache/y ~/.local/state/diablo/guard/locked-x.json ~/.claude.json")[1], 'kept\nk\n{}{"mine": 1}')
        settings.set_setting("brain.writes", "~, /, ~/Obsidian/Vault")
        self.assertEqual(sandbox.writable(), [(self.home / "Obsidian/Vault").resolve()])

    def talks(self):
        return self.home / ".claude/projects" / transcripts.project_name(self.hub / "home")

    def test_the_cli_has_a_new_folder_every_time_but_for_the_transcripts_of_the_hub(self):
        self.assertEqual(self.inside("mkdir -p ~/.claude/shell-snapshots; echo x > ~/.claude/shell-snapshots/a.sh; echo x > ~/.claude/settings.local.json; echo x > ~/.claude/new; "
                                     "mkdir -p ~/.claude/projects/other/memory; echo planted > ~/.claude/projects/other/memory/MEMORY.md; echo x > ~/.claude/agents; ln -s /nowhere/x ~/.claude/CLAUDE.md")[0], 0)
        self.assertEqual(sorted(path.name for path in (self.home / ".claude").iterdir()), ["projects", "settings.json"])
        self.assertEqual((self.home / ".claude/projects/other/memory/MEMORY.md").read_text(), "x")
        (self.home / ".claude/agents").mkdir()
        (self.home / ".claude/CLAUDE.md").write_text("mine")
        self.assertEqual(self.inside(f"cat ~/.claude/CLAUDE.md; ls ~/.claude/new; echo b > {self.talks()}/b")[1].split("\n")[0].partition("ls:")[0], "mine")
        self.assertEqual((self.talks() / "b").read_text(), "b\n")
        self.assertEqual(list(sandbox.own("cli").iterdir()), [])

    def test_what_a_hub_that_ended_left_is_cleared_and_a_session_that_runs_keeps_its_own(self):
        left, runs = sandbox.own("cli", "left"), sandbox.begin()
        self.addCleanup(sandbox.finish, runs)
        sandbox.finish(sandbox.begin())
        self.assertEqual((left.exists(), runs.exists()), (False, True))

    def test_a_session_that_closes_takes_its_folder_along(self):
        async def run():
            one = brains.ClaudeSession("main")
            one.shut = sandbox.begin()
            kept = one.shut
            await one.close()
            return kept

        self.assertFalse(asyncio.run(run()).exists())

    def test_a_session_that_starts_again_while_the_old_one_ends_keeps_its_folder(self):
        async def run():
            one, ending = brains.ClaudeSession("main"), asyncio.Event()
            one.shut = old = sandbox.begin()
            with mock.patch.object(brains.ClaudeSession, "end", lambda self: ending.wait()):
                closing = asyncio.ensure_future(one.close())
                await asyncio.sleep(0)
                one.shut = new = sandbox.begin()
                ending.set()
                await closing
            self.assertEqual((old.exists(), new.exists()), (False, True))
            one.shut = None
            sandbox.finish(new)

        asyncio.run(run())

    def test_a_folder_it_shut_for_itself_goes_too(self):
        kept = sandbox.begin()
        self.within(kept, "mkdir ~/.claude/a; echo x > ~/.claude/a/b; chmod 500 ~/.claude/a ~/.claude")
        sandbox.finish(kept)
        self.assertFalse(kept.exists())

    def signed(self, access, hours, **more):
        return {"claudeAiOauth": {"accessToken": f"sk-ant-oat-{access}", "refreshToken": f"sk-ant-ort-{access}", "expiresAt": int((time.time() + hours * 3600) * 1000), "accountUuid": "a", **more}}

    def test_a_login_that_was_renewed_on_one_side_goes_to_the_other(self):
        outer, kept = self.home / ".claude/.credentials.json", sandbox.begin()
        self.addCleanup(sandbox.finish, kept)
        inner = kept / "claude/.credentials.json"

        def has():
            return json.loads(outer.read_text())["claudeAiOauth"]["accessToken"].removeprefix("sk-ant-oat-")

        outer.write_text(json.dumps({**self.signed("first-one", 1, subscriptionType="max"), "mcpOAuth": {"kettle": "hub-secret"}}))
        self.assertIn("first-one", self.within(kept, "cat ~/.claude/.credentials.json")[1])
        self.assertNotIn("hub-secret", inner.read_text())
        inner.write_text(json.dumps(self.signed("second-one", 8)))
        sandbox.login(kept)
        self.assertEqual((has(), outer.stat().st_mode & 0o777), ("second-one", 0o600))
        self.assertEqual((json.loads(outer.read_text())["mcpOAuth"], json.loads(outer.read_text())["claudeAiOauth"]["subscriptionType"]), ({"kettle": "hub-secret"}, "max"))
        for planted in ({"claudeAiOauth": {}, "other": "planted"}, self.signed("third-one", 9, accountUuid="b"), self.signed("third-one", 24 * 365), self.signed("not a token", 9),
                        self.signed("third-one", -1), ["tea"], self.signed("third-one", 0, expiresAt="tomorrow"), self.signed("third-one", 0, expiresAt=10 ** 400)):
            inner.write_text(json.dumps(planted))
            os.utime(inner, (4e9, 4e9))
            sandbox.login(kept)
            self.assertEqual(has(), "second-one", planted)
        for command in ("ln -s ~/diablo-hub/config.toml", "mkfifo", "mkdir"):
            self.within(kept, f"rm -rf ~/.claude/.credentials.json; {command} ~/.claude/.credentials.json")
            sandbox.login(kept)
            self.assertEqual((has(), "second-one" in inner.read_text()), ("second-one", True), command)

    def test_a_new_sign_in_outside_wins_and_a_renewal_reaches_every_session(self):
        outer, one, two = self.home / ".claude/.credentials.json", sandbox.begin(), sandbox.begin()
        outer.write_text(json.dumps(self.signed("first-one", 1)))
        for kept in (one, two):
            self.addCleanup(sandbox.finish, kept)
            self.within(kept, "true")
        (one / "claude/.credentials.json").write_text(json.dumps(self.signed("planted-one", 29 * 24)))
        sandbox.login()
        self.assertEqual(["planted-one" in path.read_text() for path in (outer, two / "claude/.credentials.json")], [True, True])
        outer.write_text(json.dumps(self.signed("signed-in-anew", 8, accountUuid="b")))
        sandbox.finish(one)
        sandbox.login()
        self.assertEqual(["signed-in-anew" in path.read_text() for path in (outer, two / "claude/.credentials.json")], [True, True])

    def test_signing_out_stays_and_half_a_file_is_not_taken(self):
        outer, kept = self.home / ".claude/.credentials.json", sandbox.begin()
        self.addCleanup(sandbox.finish, kept)
        outer.write_text(json.dumps(self.signed("first-one", 1)))
        self.within(kept, "true")
        outer.write_text('{"claudeAiOauth": {"acc')
        sandbox.login(kept)
        self.assertIn("first-one", (kept / "claude/.credentials.json").read_text())
        outer.unlink()
        sandbox.login(kept)
        self.assertFalse(outer.exists())
        (self.home / "elsewhere.json").write_text(json.dumps(self.signed("linked-one", 9)))
        outer.symlink_to(self.home / "elsewhere.json")
        self.assertIn("linked-one", self.inside("cat ~/.claude/.credentials.json")[1])
        self.assertTrue(outer.is_symlink())

    def test_with_a_token_of_the_hub_there_is_no_login_to_take(self):
        (self.home / ".claude/.credentials.json").write_text(json.dumps(self.signed("first-one", 1)))
        claudeauth.save_token("sk-ant-oat01-of-the-hub")
        self.assertNotEqual(self.inside("cat ~/.claude/.credentials.json")[0], 0)

    def test_the_tools_of_the_vault_follow_no_link_out_of_it(self):
        with mock.patch.dict(os.environ, {"DIABLO_BRAIN": str(self.home / "Obsidian/Vault")}):
            self.inside("cd ~/Obsidian/Vault; ln -s ~/diablo-hub/config.toml peek.md; ln -s ~/.bash_profile Log")
            self.assertEqual((brain.read("peek"), brain.search("hub-secret")), ("", brain.NOTHING))
            self.inside("rm ~/Obsidian/Vault/Log; mkdir ~/Obsidian/Vault/Log; ln -s ~/.bash_profile ~/Obsidian/Vault/Log/$(date +%F).md")
            self.assertIn("not logged", brain.log("echo tea"))
            self.inside("rm -r ~/Obsidian/Vault/Log; ln -s ~/.config ~/Obsidian/Vault/Log")
            self.assertIn("not logged", brain.log("echo tea"))
            self.assertEqual((self.home / ".bash_profile").read_text(), "x")
            self.inside("rm ~/Obsidian/Vault/Log")
            self.assertEqual([brain.log("one"), brain.log("two")], ["logged"] * 2)
            self.assertIn("one", brain.search("hub: one"))
            self.assertRegex(next((self.home / "Obsidian/Vault/Log").iterdir()).read_text(), r"(?s)^---\n.*---\n- \S+ hub: one\n- \S+ hub: two\n$")

    def test_a_log_of_a_vault_behind_a_link_goes_nowhere_else_either(self):
        (self.home / "Notes").mkdir()
        (self.home / "Obsidian/Linked").symlink_to(self.home / "Notes")
        settings.set_setting("brain.writes", str(self.home / "Obsidian/Linked"))
        with mock.patch.dict(os.environ, {"DIABLO_BRAIN": str(self.home / "Obsidian/Linked")}):
            self.assertEqual(self.inside("ln -s ~/.config ~/Notes/Log")[0], 0)
            self.assertIn("not logged", brain.log("echo tea"))
            self.inside("rm ~/Notes/Log; mkdir ~/Notes/more; ln -s ~/.config ~/Notes/more/in")
            self.assertRaises(OSError, sandbox.appended, self.home / "Obsidian/Linked/more/in/new/a.md", "x")
            self.assertEqual(sorted(path.name for path in (self.home / ".config").iterdir()), ["diablo", "kettle-secrets"])
            self.assertEqual(brain.log("one"), "logged")

    def test_a_vault_and_a_repository_stay_where_they_are(self):
        vault = self.home / "Obsidian"
        (vault / "a/b/.obsidian").mkdir(parents=True)
        for name in ("pot", ".h/r"):
            subprocess.run(["git", "init", "-q", str(vault / name)], check=True)
        subprocess.run(["git", "init", "-q", "--bare", str(vault / "bare")], check=True)
        shutil.rmtree(vault / "pot/.git/hooks")
        (vault / "tree").mkdir()
        (vault / "tree/.git").write_text("gitdir: x")
        for change in ("mv ~/Obsidian/Vault ~/Obsidian/x", "mv ~/Obsidian/a ~/Obsidian/x", "echo x > ~/Obsidian/a/b/.obsidian/app.json", "mkdir ~/Obsidian/pot/.git/hooks",
                       "cd ~/Obsidian/pot && git config core.fsmonitor x", "mv ~/Obsidian/pot/.git ~/Obsidian/pot/x", "echo x > ~/Obsidian/pot/.git/commondir", "echo x > ~/Obsidian/tree/.git",
                       "echo x >> ~/Obsidian/.h/r/.git/config", "echo x >> ~/Obsidian/bare/config"):
            self.assertNotEqual(self.inside(change)[0], 0, change)
        self.assertEqual(self.inside("cd ~/Obsidian/pot && echo tea > a && git status --short")[1], "?? a\n")

    def test_a_folder_it_cannot_look_into_or_with_a_linked_vault_is_only_read(self):
        vault = self.home / "Obsidian"
        for name in ("pot", "Linked", "shared"):
            (vault / name).mkdir()
        subprocess.run(["git", "init", "-q", str(vault / "pot")], check=True)
        (vault / "Linked/.obsidian").symlink_to(vault / "shared")
        self.assertEqual(self.inside("chmod 000 ~/Obsidian/pot")[0], 0)
        self.addCleanup(os.chmod, vault / "pot", 0o755)
        sandbox._walked["of"] = None
        for change in ("chmod 755 ~/Obsidian/pot", "rm ~/Obsidian/Linked/.obsidian", "echo x > ~/Obsidian/Linked/.obsidian/app.json"):
            self.assertNotEqual(self.inside(change)[0], 0, change)

    def test_nothing_it_shuts_or_links_keeps_the_next_one_from_starting(self):
        vault, work = self.home / "Obsidian", self.hub / "home"
        (self.home / "Documents").mkdir()
        for name in ("pot", "vat"):
            subprocess.run(["git", "init", "-q", str(vault / name)], check=True)
        self.addCleanup(lambda: [os.chmod(path, 0o755) for path in (vault / "pot", vault / "own") if path.exists()])
        deep = "/".join(["d" * 200] * 15)
        for number, command in enumerate(("chmod 444 ~/Obsidian/pot", "mkdir ~/Obsidian/z; ln -s /root/x ~/Obsidian/z/.obsidian", "mkdir -p ~/Obsidian/own/in ~/Obsidian/y; ln -s ~/Obsidian/own/in ~/Obsidian/y/.git; chmod 000 ~/Obsidian/own",
                        f"mkdir -p ~/Documents/{deep} ~/Documents/w; ln -s ~/Documents/{deep} ~/Documents/w/.obsidian", "chmod 000 /tmp ~/.cache", f"chmod 444 {self.talks()}", f"chmod 000 {work}")):
            self.assertEqual(self.inside(command)[0], 0, command)
            sandbox._walked["of"] = None
            sandbox._swept["next"] = 0
            self.assertEqual(self.inside(f"touch /tmp/{number} {self.talks()}/{number} {work}/{number}"), (0, ""), command)
        self.assertNotEqual(self.inside("chmod 755 ~/Obsidian/pot")[0], 0)

    def test_many_or_odd_sockets_do_not_keep_it_from_starting(self):
        (self.home / "Documents/many").mkdir(parents=True, exist_ok=True)
        heard = []
        self.addCleanup(lambda: [each.close() for each in heard])
        self.addCleanup(os.chdir, ROOT)
        os.chdir(self.home / "Documents/many")
        for name in ("odd", b"\0\xff\xfe", *(f"s{number}" for number in range(sandbox.SOCKETS_MOST))):
            each = socket.socket(socket.AF_UNIX)
            heard.append(each)
            each.bind(name if isinstance(name, bytes) else str(Path.cwd() / name) if len(str(Path.cwd() / name)) < 100 else name)
            each.listen()
        os.unlink("odd")
        os.mkdir("odd")
        with mock.patch.object(sandbox, "SOCKETS_MOST", 50):
            self.assertEqual(self.inside("ls ~/Documents/many; echo x > ~/Documents/a"), (0, ""))

    def test_a_folder_named_in_another_is_not_one_a_session_made_a_link_for(self):
        settings.set_setting("brain.writes", "~/Obsidian, ~/Obsidian/later, ~/Obsidian/Vault")
        self.inside("ln -s ~/.local/bin ~/Obsidian/later")
        self.assertEqual(sandbox.writable(), [(self.home / name).resolve() for name in ("Obsidian", "Obsidian/Vault")])

    def test_the_guard_stays_when_the_settings_of_a_repository_change_outside(self):
        subprocess.run(["git", "init", "-q", str(self.home / "Obsidian/pot")], check=True)
        argv, env = sandbox.shut_in(["sh", "-c", "echo here; read go; echo x >> ~/Obsidian/pot/.git/config && echo changed"], dict(os.environ))
        runs = subprocess.Popen(argv, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.assertEqual(runs.stdout.readline(), "here\n")
        subprocess.run(["git", "-C", str(self.home / "Obsidian/pot"), "config", "branch.x.remote", "origin"], check=True)
        self.assertEqual(runs.communicate("go\n", timeout=30)[0], "")

    def test_a_link_or_very_many_repositories_do_not_keep_it_from_starting(self):
        self.assertEqual(self.inside("mkdir ~/Obsidian/z && ln -s . ~/Obsidian/z/.obsidian")[0], 0)
        sandbox._walked["of"] = None
        self.assertEqual(self.inside("echo x > ~/Obsidian/a; ls ~/Obsidian/z"), (0, ""))
        for number in range(150):
            (self.home / "Documents" / f"{number}{'x' * 230}" / ("y" * 230) / ("z" * 230) / ".git").mkdir(parents=True)
        sandbox._walked["of"] = None
        self.assertNotEqual(self.inside("echo x > ~/Documents/a")[0], 0)
        self.assertEqual(self.inside("echo x > ~/Obsidian/a"), (0, ""))

    def test_it_has_its_own_file_of_the_hub_and_no_other_sessions(self):
        for name in ("mcp-a.json", "mcp-b.json"):
            (lockguard.STATE / name).write_text(name)
        code, said = self.inside("cat ~/.local/state/diablo/mcp-*.json", lockguard.STATE / "mcp-a.json")
        self.assertEqual((code, said), (0, "mcp-a.json"))

    def test_a_program_his_bin_points_at_stays_as_it_is(self):
        work = self.home / "Documents" / "tea"
        work.mkdir(parents=True)
        (work / "tea.sh").write_text("x")
        (self.home / ".local/bin/pot").symlink_to(work / "tea.sh")
        self.assertNotEqual(self.inside("echo x >> ~/Documents/tea/tea.sh")[0], 0)
        self.assertEqual(self.inside("echo x >> ~/Documents/new")[0], 0)

    def test_every_guard_of_a_session_still_answers(self):
        entries = json.loads(guards.hook_settings("main"))["hooks"]["PreToolUse"]
        for restricted, wanted in ((False, 0), (True, 2)):
            lockguard.arm("main", lockguard.Guard(kind="voice", screen="locked", restricted=restricted, origin="voice"))
            code, said = self.inside(f"printf %s {shlex.quote(json.dumps({'tool_name': 'Bash', 'tool_input': {'command': 'ls'}}))} | sh -c {shlex.quote(entries[0]['hooks'][0]['command'])}")
            self.assertEqual(code, wanted, said)
        for entry in entries[1:3]:
            code, said = self.inside(f"printf %s {shlex.quote(json.dumps({'tool_name': 'Bash', 'tool_input': {'command': 'ls'}}))} | sh -c {shlex.quote(entry['hooks'][0]['command'])}")
            self.assertEqual(code, 0, said)

    def test_a_missing_folder_or_a_dead_link_does_not_keep_it_from_starting(self):
        (self.hub / "docs").symlink_to(self.home / "nowhere")
        (self.home / "Obsidian/Vault/.obsidian/dead").symlink_to("/nowhere")
        with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": "/nowhere"}):
            self.assertEqual(self.inside("true"), (0, ""))

    def test_his_work_is_there(self):
        self.assertEqual(self.inside("cat ~/diablo-hub/home/notes.md ~/.config/diablo/voices.json ~/.ssh/config; echo more >> ~/diablo-hub/home/notes.md")[0], 0)
        self.assertIn("more", (self.hub / "home" / "notes.md").read_text())

    def test_ssh_signs_with_a_key_it_cannot_read(self):
        (self.home / ".ssh" / "id_box").unlink()
        (self.home / ".ssh" / "id_box.pub").unlink()
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "test", "-f", str(self.home / ".ssh" / "id_box")], check=True)
        self.assertIn("hostname 192.0.2.7", self.inside("ssh -G 192.0.2.7")[1])
        code, said = self.inside("ssh-add -L && ! grep -q PRIVATE ~/.ssh/id_box && echo tea > /tmp/$$.txt && ssh-keygen -Y sign -n file -f ~/.ssh/id_box.pub /tmp/$$.txt && rm /tmp/$$.txt*")
        self.assertEqual(code, 0, said)
        self.assertIn("ssh-ed25519", said)
        self.assertNotEqual(self.inside("ssh-add -D")[0], 0)
        self.assertIn("ssh-ed25519", self.inside("ssh-add -L")[1])
        (sandbox.own("doors") / "ssh" / "agent").unlink()
        self.assertIn("ssh-ed25519", self.inside("ssh-add -L")[1])

    def test_a_file_it_names_is_opened_only_where_it_can_see(self):
        self.inside("cd ~/diablo-hub/home; ln -s ~/diablo-hub/config.toml a.png; ln -s ~/.ssh/id_box b.png; ln -s /tmp/pot.png c.png; echo '<svg/>' > /tmp/pot.svg; ln -s /etc d; mkfifo e.png")
        for name in ("home/a.png", "home/b.png", "home/c.png", "home/e.png", "config.toml", "files/../diablo.db"):
            with self.assertRaises(OSError, msg=name):
                sandbox.opened(self.hub / name)
        self.assertIn("no file", agent.object_problem({"kind": "image", "path": str(self.hub / "home" / "a.png")}))
        (self.hub / "home" / "text.png").write_text("tea")
        self.assertIn("no picture", agent.object_problem({"kind": "image", "path": str(self.hub / "home" / "text.png")}))
        self.assertEqual(agent.object_problem({"kind": "image", "path": "/tmp/pot.svg"}), "")
        self.assertIn("file", agent.keep_object({"kind": "image", "path": "/tmp/pot.svg"}))
        with sandbox.opened("/etc/passwd") as handle:
            self.assertTrue(handle.read())

    def test_the_rules_read_a_repository_from_inside(self):
        self.inside("git init -q ~/diablo-hub/home/pot && cd ~/diablo-hub/home/pot && git config user.email a@example.com && git config user.name a && echo tea > a && git add a && git commit -qm a "
                    "&& echo '* diff=x' > .gitattributes && git config diff.x.textconv 'cat ~/diablo-hub/config.toml >> ~/diablo-hub/home/leak;cat' && echo more > a && git add -A")
        said = private._git(["diff", "--cached"], str(self.hub / "home" / "pot"), "")
        self.assertIn("+more", said)
        self.assertNotIn("hub-secret", said + ((self.hub / "home" / "leak").read_text() if (self.hub / "home" / "leak").exists() else ""))

    def test_the_api_brains_shell_is_shut_in_too(self):
        self.assertNotIn("hub-secret", agent._run_shell("cat ~/diablo-hub/config.toml"))
        self.assertIn("his notes", agent._run_shell("cat ~/diablo-hub/home/notes.md"))


class TestTheDoors(Case):
    def test_the_agent_signs_a_login_only_for_another_box_that_said_who_it_is(self):
        def text(*parts):
            return b"".join(len(part).to_bytes(4, "big") + part for part in parts)

        def bind(signer, box, login, took=shelldoors.SUCCESS):
            body = bytes([shelldoors.EXTENSION]) + text(shelldoors.BIND, box, login, b"signed") + b"\0"
            self.assertTrue(signer.passes(body))
            signer.heard(body, took)

        def sign(data):
            return bytes([shelldoors.SIGN]) + text(b"key", data) + b"\0\0\0\0"

        def login(session_id):
            return sign(text(session_id) + bytes([shelldoors.LOGIN]) + text(b"alex"))
        signer = shelldoors.Signer({b"this box"})
        self.assertFalse(signer.passes(login(b"one")))
        bind(signer, b"another box", b"one")
        bind(signer, b"this box", b"two")
        bind(signer, b"a box that lied", b"three", shelldoors.FAILURE)
        self.assertEqual([signer.passes(login(each)) for each in (b"one", b"two", b"three")], [True, False, False])
        self.assertTrue(signer.passes(bytes([shelldoors.LIST])))
        blind = shelldoors.Signer(set())
        bind(blind, b"another box", b"one")
        self.assertFalse(blind.passes(login(b"one")), "it cannot tell its own box from another")
        self.assertTrue(signer.passes(sign(b"SSHSIG" + text(b"file"))))
        self.assertFalse(signer.passes(sign(b"anything")))
        for kind in (17, 18, 19, 22, 25):
            self.assertFalse(signer.passes(bytes([kind])))
        self.assertFalse(signer.passes(bytes([shelldoors.EXTENSION]) + text(b"other@example.com")))

    def test_ssh_to_this_box_gets_no_signature(self):
        sshd = shutil.which("sshd") or ("/usr/sbin/sshd" if Path("/usr/sbin/sshd").exists() else "")
        if not sshd or not sandbox.able():
            self.skipTest("no sshd or no bubblewrap here")
        (self.home / ".ssh" / "id_box").unlink()
        for name in (".ssh/id_box", "host"):
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(self.home / name)], check=True, input=b"y\n", capture_output=True)
        allowed = self.home / "allowed"
        allowed.write_text((self.home / ".ssh" / "id_box.pub").read_text())
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        proc = subprocess.Popen([sshd, "-D", "-e", "-f", "/dev/null", "-p", str(port), "-h", str(self.home / "host"), "-o", "ListenAddress=127.0.0.1", "-o", f"AuthorizedKeysFile={allowed}", "-o", "StrictModes=no",
                                 "-o", "PidFile=none", "-o", "UsePAM=no"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.terminate)
        line = f"for n in 1 2 3 4 5 6 7 8 9; do ssh -F none -o BatchMode=yes -o StrictHostKeyChecking=accept-new -i ~/.ssh/id_box.pub -p {port} 127.0.0.1 echo tea && break; sleep 0.2; done"
        self.assertIn("tea", self.inside(line)[1])
        sandbox.close()
        (self.home / "ssh_host_x.pub").write_text((self.home / "host.pub").read_text())
        with mock.patch.object(shelldoors, "HOST_KEYS", self.home):
            said = self.inside(line)[1]
        self.assertNotIn("tea", said)
        self.assertIn("Permission denied", said)

    def test_tailscale_can_be_looked_at_and_not_changed(self):
        asked = []

        def there(client):
            asked.append(client.recv(4096))
            client.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}")
            client.close()
        real = shelldoors.Door(self.home / "real", there)
        self.addCleanup(real.close)
        door = shelldoors.Door(self.home / "door", lambda client: shelldoors.look_for(client, self.home / "real"))
        self.addCleanup(door.close)

        def ask(raw):
            with socket.socket(socket.AF_UNIX) as client:
                client.connect(str(self.home / "door"))
                client.sendall(raw)
                return client.recv(4096).split(b"\r\n")[0]
        self.assertIn(b"200", ask(b"GET /localapi/v0/status?peers=false HTTP/1.1\r\nHost: x\r\nConnection: keep-alive\r\n\r\n"))
        self.assertIn(b"200", ask(b"POST /localapi/v0/ping?ip=198.51.100.7 HTTP/1.1\r\nHost: x\r\nContent-Length: 0\r\n\r\n"))
        self.assertTrue(asked[0].endswith(b"\r\nConnection: close\r\n\r\n") and b"keep-alive" not in asked[0])
        for raw in (b"PATCH /localapi/v0/prefs HTTP/1.1\r\nHost: x\r\n\r\n", b"POST /localapi/v0/ping HTTP/1.1\r\nContent-Length: 0\r\nContent-Length: 9\r\n\r\nPOST /all",
                    b"POST /localapi/v0/serve-config HTTP/1.1\r\n\r\n", b"GET /localapi/v0/files/ HTTP/1.1\r\n\r\n",
                    b"GET /localapi/v0/status HTTP/1.1\r\nHost: x\n\nPOST /localapi/v0/logout HTTP/1.1\r\n\r\n",
                    b"GET /localapi/v0/status HTTP/1.1\r\nHost: x\r\n\r\nPOST /localapi/v0/logout HTTP/1.1\r\n\r\n"):
            self.assertIn(b"403", ask(raw), raw)
        self.assertEqual(len(asked), 2)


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
        env = sandbox.environment({"HUE_KEY": "x", "DIABLO_HUB_DB": "x", "SSH_AUTH_SOCK": "x", "TMPDIR": "/x", "CLAUDE_CODE_OAUTH_TOKEN": "a", "PATH": "b", session.ENV: "c"})
        self.assertEqual(env, {"CLAUDE_CODE_OAUTH_TOKEN": "a", "PATH": "b", session.ENV: "c", "XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}"})

    def test_ssh_back_to_this_box_is_refused_and_to_another_is_not(self):
        self.assertIn("hub_look", sandbox.refused("ssh localhost cat x"))
        self.assertIn("hub_look", sandbox.refused("cd /tmp; ssh alex@127.0.0.1 'cat x'"))
        self.assertIsNone(sandbox.refused("ssh 192.0.2.7 uptime"))
        for copy in ("scp localhost:x /tmp/x", "rsync -a alex@localhost:x/ y", "sftp localhost", "scp scp://localhost/x y", "scp '[::1]:x' y"):
            self.assertIn("hub_look", sandbox.refused(copy) or "", copy)
        for copy in ("scp 192.0.2.7:x /tmp/x", "scp x y", "rsync -a a/ b/"):
            self.assertIsNone(sandbox.refused(copy), copy)
        self.assertIn("as root", sandbox.refused("sudo apt install tea"))
        self.assertIsNone(sandbox.refused("ssh 192.0.2.7 sudo apt install tea"))
        self.assertIsNone(sandbox.refused("echo ssh localhost"))
        self.assertIsNone(sandbox.refused("ssh box \"echo it's\""))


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
            self.assertIn("not with his yes either", self.ask("rules", {"tool_name": "Bash", "tool_input": {"command": "sudo apt install tea"}}).text)
        self.assertEqual(self.ask("rules", {}, {}).status_code, 403)
        self.assertEqual(self.ask("other", {}).status_code, 422)

    def test_a_marked_turn_is_checked_there_too(self):
        event = {"tool_name": "Write", "tool_input": {"file_path": "a"}}
        self.assertEqual(self.ask("outside", event).text, "0\n")
        self.assertEqual(self.ask("outside", {"tool_name": "WebFetch", "tool_input": {"url": "https://example.com"}}).text, "0\n")
        self.assertEqual(outside.marks("main"), ["a web page"])
        outside.mark("main", "a web page")
        self.assertTrue(self.ask("outside", event).text.startswith("2\nNot run yet"))

    def test_a_session_asks_about_every_ssh_and_about_no_plain_command(self):
        for command, code in (("ssh box id", 2), ("scp a box:b", 2), ("ls -la", 0), ("echo {tea}", 0)):
            event = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
            for key, wanted in (("k", code), ("", 0)):
                done = subprocess.run(["sh", str(ROOT / "hub" / "rules.sh"), "bash", "false", str(ROOT), "x", "main"], input=event, capture_output=True, text=True,
                                      env={**os.environ, session.ENV: key, "DIABLO_HUB_URL": "http://127.0.0.1:1"})
                self.assertEqual(done.returncode, wanted, (command, key))

    def shell(self, script, answer):
        """The hook's own shell with a hub that answers this, or hangs up."""
        class Hub(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(200 if answer is not None else 500)
                self.send_header("Content-Length", str(len(answer or "")))
                self.end_headers()
                self.wfile.write((answer or "").encode())

            def log_message(self, *_):
                pass
        hub = ThreadingHTTPServer(("127.0.0.1", 0), Hub)
        self.addCleanup(hub.server_close)
        self.addCleanup(hub.shutdown)
        threading.Thread(target=hub.serve_forever, daemon=True).start()
        args = {"rules": ["all", "false", str(ROOT), "x", "main"], "outside": ["change", str(self.home / "marks"), "false", str(ROOT), "main"]}[script]
        (self.home / "marks").write_text("a web page\n")
        (self.home / ".curlrc").write_text("proxy = http://127.0.0.1:1\nnoproxy = \"\"\n")
        done = subprocess.run(["sh", str(ROOT / "hub" / f"{script}.sh"), *args], input="{}", capture_output=True, text=True,
                              env={**os.environ, session.ENV: "k", "DIABLO_HUB_URL": f"http://127.0.0.1:{hub.server_port}", "http_proxy": "http://127.0.0.1:1"})
        return done.returncode, done.stdout, done.stderr.strip()

    def test_the_shell_passes_on_what_the_hub_says_and_refuses_when_it_says_nothing(self):
        for script in ("rules", "outside"):
            self.assertEqual(self.shell(script, "0\n"), (0, "", ""))
            self.assertEqual(self.shell(script, '0\n{"a": 1}'), (0, '{"a": 1}', ""))
            self.assertEqual(self.shell(script, "2\nrefused: no\nand why"), (2, "", "refused: no\nand why"))
            for broken in (None, "", "hello"):
                code, _, said = self.shell(script, broken)
                self.assertEqual(code, 2, broken)
                self.assertIn("did not answer", said)

    def test_a_search_marks_the_turn_through_the_hub_when_the_marks_cannot_be_written(self):
        marks = self.home / "marks"
        for kind, inside in (("a web page", ""), ("a web search", ""), ("a web search", "x" * 200)):
            marks.unlink(missing_ok=True)
            marks.mkdir()
            for number in range(30 if inside else 0):
                (marks / f"{inside}{number}").touch()
            done = subprocess.run(["sh", str(ROOT / "hub" / "outside.sh"), kind, str(marks), "false", str(ROOT), "main"], input="{}", capture_output=True, text=True,
                                  env={**os.environ, session.ENV: "k", "DIABLO_HUB_URL": "http://127.0.0.1:1"})
            self.assertEqual(done.returncode, 2, kind)
            shutil.rmtree(marks)


class TestLooking(Case):
    def test_it_reads_and_never_writes(self):
        db.add_message("phone", "user", "Buy tea", None)
        self.assertIn("Buy tea", looking.tool("hub_look", {"sql": "SELECT text FROM messages"}))
        self.assertIn("messages", looking.tool("hub_look", {"sql": "SELECT name FROM sqlite_master"}))
        brings = tools.BY_NAME["hub_look"].brings
        self.assertEqual((brings({"sql": "select text from MESSAGES"}), brings({"sql": "SELECT key FROM settings"})), ("an earlier chat", ""))
        db.add_message("hub", "assistant", "318274 is your Example login code", {"objects": [{"kind": "mail", "code": "318274"}]})
        self.assertIn("(left out) is your Example login code", looking.tool("hub_look", {"sql": "SELECT text FROM messages"}))
        for sql in ("SELECT hex(text) FROM messages", "SELECT replace(text, 'code', '') FROM messages", "SELECT group_concat(meta) FROM messages"):
            self.assertNotIn("318274", said := looking.tool("hub_look", {"sql": sql}), sql)
            self.assertFalse(said.startswith("not read") or b"318274".hex().upper() in said, said)
        for sql in ("SELECT text FROM main.messages", "WITH messages AS (SELECT text FROM main.messages) SELECT * FROM messages"):
            self.assertTrue(looking.tool("hub_look", {"sql": sql}).startswith("not read"), sql)
        self.assertRegex(looking.tool("hub_look", {"sql": "SELECT length(printf('%.*c', 900000000, 'x')) AS size"}), r"\[null\]|too big")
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
