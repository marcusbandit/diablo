import asyncio
import json
import os
import stat
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import brains, claudeauth, db, think
from hub.parts.mail import mailbox

SPENT = ("Failed to authenticate: this login reached its time limit and cannot be renewed. Run `claude auth login` "
         "to sign in again, or use `claude setup-token` and set CLAUDE_CODE_OAUTH_TOKEN for unattended jobs")
TOKEN = "sk-ant-oat01-" + "A1b2_C3d4-" * 8


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        self.token_file = Path(self.tmp.name) / "claude-token"
        patcher = mock.patch.dict(os.environ, {"DIABLO_CLAUDE_TOKEN_FILE": str(self.token_file)})
        patcher.start()
        self.addCleanup(patcher.stop)


class TestState(Case):
    def test_the_spent_login_message_is_an_auth_error(self):
        self.assertTrue(claudeauth.is_auth_error(SPENT))
        self.assertTrue(claudeauth.is_auth_error("OAuth token has expired"))
        self.assertFalse(claudeauth.is_auth_error("the lights are off"))
        self.assertFalse(claudeauth.is_auth_error(""))

    def test_a_saved_token_goes_into_every_claude_env(self):
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", claudeauth.env({}))
        claudeauth.save_token(TOKEN)
        self.assertEqual(claudeauth.env({})["CLAUDE_CODE_OAUTH_TOKEN"], TOKEN)
        self.assertEqual(stat.S_IMODE(self.token_file.stat().st_mode), 0o600)

    def test_broken_publishes_once_and_fixed_clears(self):
        with mock.patch.object(claudeauth.events, "publish") as publish:
            claudeauth.broken(SPENT)
            claudeauth.broken(SPENT)
            self.assertTrue(claudeauth.needed())
            claudeauth.fixed()
            claudeauth.fixed()
        self.assertFalse(claudeauth.needed())
        self.assertEqual([c.args[0]["needed"] for c in publish.call_args_list], [True, False])

    def test_the_token_stops_at_the_prose_after_it(self):
        self.assertEqual(claudeauth.find_token(f"token:\n{TOKEN}\nStore this token securely."), TOKEN)
        self.assertEqual(claudeauth.find_token(f"{TOKEN[:30]}\r\n{TOKEN[30:]}\r\n\r\nStore it"), TOKEN)
        self.assertEqual(claudeauth.find_token("nothing here"), "")

    def test_a_bare_link_stops_before_its_repeat(self):
        text = "use the url https://claude.ai/oauth/authorize?abc_1https://claude.ai/oauth/authorize?abc_1 next"
        self.assertEqual(claudeauth.BARE_LINK.search(text).group(0), "https://claude.ai/oauth/authorize?abc_1")

    def test_tells_at_most_every_half_hour(self):
        self.assertTrue(claudeauth.should_tell(now=10_000))
        self.assertFalse(claudeauth.should_tell(now=10_000 + 60))
        self.assertTrue(claudeauth.should_tell(now=10_000 + claudeauth.TELL_EVERY_S + 1))


class TestFallback(Case):
    def setUp(self):
        super().setUp()
        db.set_setting("provider.openrouter.api_key", "or-test")
        db.set_setting("llm_api_key", "fw-test")

    def test_a_spent_login_goes_to_gemini_and_says_so_once(self):
        seen = []

        async def run_api(conv, text, origin, brain=None, label=""):
            seen.append(brain)
            return brains.Turn(backend="api", model=label, text="It is noon.")

        failed = brains.Turn(backend="claude", error=SPENT, auth=True)
        with mock.patch.object(brains, "run_api", new=run_api):
            first = asyncio.run(brains.run_fallback("main", "time?", "voice", failed))
            second = asyncio.run(brains.run_fallback("main", "time?", "voice", failed))
        self.assertEqual(seen[0], ("https://openrouter.ai/api/v1", "or-test", "google/gemini-3.8-flash"))
        self.assertTrue(first.text.startswith(brains.SIGN_IN_NOTE))
        self.assertEqual(second.text, "It is noon.")
        self.assertEqual(first.model, "google/gemini-3.8-flash")

    def test_a_failed_gemini_falls_through_to_the_api_brain(self):
        calls = []

        async def run_api(conv, text, origin, brain=None, label=""):
            calls.append(brain)
            return brains.Turn(backend="api", text=brains.agent.FALLBACK if brain else "Hi.")

        with mock.patch.object(brains, "run_api", new=run_api):
            turn = asyncio.run(brains.run_fallback("main", "hi", "voice", brains.Turn(error=SPENT, auth=True)))
        self.assertEqual(len(calls), 2)
        self.assertTrue(turn.text.endswith("Hi."))

    def test_any_other_failure_keeps_the_api_brain(self):
        api = mock.AsyncMock(return_value=brains.Turn(backend="api", text="Hi."))
        with mock.patch.object(brains, "run_api", new=api):
            turn = asyncio.run(brains.run_fallback("main", "hi", "voice", brains.Turn(error="claude exited with code 1")))
        self.assertEqual(turn.text, "Hi.")
        self.assertEqual(api.call_args.kwargs, {})

    def test_without_gemini_the_api_brain_still_answers_and_tells(self):
        db.set_setting("provider.openrouter.api_key", "")
        api = mock.AsyncMock(return_value=brains.Turn(backend="api", text="Hi."))
        with mock.patch.object(brains, "run_api", new=api):
            turn = asyncio.run(brains.run_fallback("main", "hi", "voice", brains.Turn(error=SPENT, auth=True)))
        self.assertTrue(turn.text.startswith(brains.SIGN_IN_NOTE))


class FakeProc:
    def __init__(self, lines):
        self.stdout = self
        self.lines = [json.dumps(line).encode() + b"\n" for line in lines]
        self.returncode = None

    async def readline(self):
        return self.lines.pop(0) if self.lines else b""

    async def wait(self):
        self.returncode = 1


class TestSession(Case):
    def test_the_login_error_becomes_an_error_and_is_never_said(self):
        session = brains.ClaudeSession("main")
        session.proc = FakeProc([
            {"type": "assistant", "message": {"content": [{"type": "text", "text": SPENT}]}},
            {"type": "result", "is_error": True, "result": SPENT},
        ])
        said = []

        async def on_say(line):
            said.append(line)

        result = brains.Turn(backend="claude")
        with mock.patch.object(claudeauth.events, "publish"):
            asyncio.run(session._read(result, None, on_say))
        self.assertEqual(result.text, "")
        self.assertTrue(result.auth)
        self.assertEqual(said, [])
        self.assertTrue(claudeauth.needed())


class TestSessionKeepsReplies(Case):
    def test_a_reply_about_logins_is_said_and_kept(self):
        line = "You're not logged in to the router page, sir. Run claude auth login if you want."
        session = brains.ClaudeSession("main")
        session.proc = FakeProc([
            {"type": "assistant", "message": {"content": [{"type": "text", "text": line}]}},
            {"type": "result", "is_error": False, "result": line},
        ])
        said = []

        async def on_say(text):
            said.append(text)

        result = brains.Turn(backend="claude")
        asyncio.run(session._read(result, None, on_say))
        self.assertEqual(result.text, line)
        self.assertTrue(said)
        self.assertFalse(claudeauth.needed())

    def test_the_spent_login_never_reaches_first_text(self):
        session = brains.ClaudeSession("main")
        session.proc = FakeProc([
            {"type": "assistant", "message": {"content": [{"type": "text", "text": SPENT}]}},
            {"type": "result", "is_error": True, "result": SPENT},
        ])
        result = brains.Turn(backend="claude")
        with mock.patch.object(claudeauth.events, "publish"):
            asyncio.run(session._read(result, None, None))
        self.assertEqual(result.first_text, "")


class TestMail(Case):
    def test_a_spent_login_neither_counts_a_try_nor_notifies(self):
        stored = {}

        def write(sql, args=()):
            if sql.startswith("INSERT"):
                stored["attempts"] = args[-1]

        notify = mock.AsyncMock()
        with mock.patch.object(mailbox, "query", return_value=[{"id": 1, "error": "x", "attempts": 2}]), \
                mock.patch.object(mailbox, "write", side_effect=write), \
                mock.patch.object(mailbox, "notify", new=notify), \
                mock.patch.object(mailbox, "handle_mail", side_effect=think.SignInNeeded(SPENT)):
            asyncio.run(mailbox.handle_one("acct", "a@example.com", 7, {"from": {"addr": "b@example.com"}, "subject": "s"}))
        self.assertEqual(stored["attempts"], 2)
        notify.assert_not_called()


FAKE_SETUP = textwrap.dedent(f"""\
    #!{sys.executable}
    import sys
    sys.stdout.write("Welcome\\r\\n\\x1b]8;id=x;https://claude.ai/oauth/authorize?abc\\x1b\\\\link\\x1b]8;;\\x1b\\\\\\r\\nPaste code here if prompted > ")
    sys.stdout.flush()
    code = sys.stdin.readline().strip()
    if code != "good#state":
        sys.stdout.write("\\r\\nInvalid code\\r\\n"); sys.exit(1)
    sys.stdout.write("\\r\\nYour OAuth token:\\r\\n\\r\\n{TOKEN[:30]}\\r\\n{TOKEN[30:]}\\r\\n\\r\\nStore this token securely.\\r\\n")
""")


class TestLogin(Case):
    def fake(self):
        path = Path(self.tmp.name) / "claude"
        path.write_text(FAKE_SETUP)
        path.chmod(0o755)
        return str(path)

    def test_start_gives_the_link_and_finish_the_token(self):
        login = claudeauth.Login()
        self.addCleanup(login.stop)
        self.assertEqual(login.start(self.fake()), "https://claude.ai/oauth/authorize?abc")
        self.assertTrue(login.active())
        self.assertEqual(login.finish("good#state"), TOKEN)
        self.assertFalse(login.active())

    def test_a_bad_code_is_refused(self):
        login = claudeauth.Login()
        self.addCleanup(login.stop)
        login.start(self.fake())
        with self.assertRaises(RuntimeError):
            login.finish("nope")

    def test_finish_without_start(self):
        with self.assertRaises(LookupError):
            claudeauth.Login().finish("x")


if __name__ == "__main__":
    unittest.main()
