"""A session of his brain has its tools from the hub and a key of its own, and that key opens nothing else (#458)."""

import asyncio
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import brains, claudecli, db, devices, duty, lockguard, outside, questions, server, session, settings, toolcall, toolroutes, tools
from hub.part import ACT, READ, Tool
from hub.parts.browser import calls
from hub.parts.connections import gateway

ROUTES = Path(__file__).with_name("golden") / "routes.txt"
TOKEN = "hub-token-of-a-test-0123456789abcdef"
SEEN = []


def handler(name, arguments, ctx):
    SEEN.append((name, arguments, ctx, session.told("DIABLO_CONVERSATION"), session.told("DIABLO_TURN")))
    return "done"


def tool(name, does=READ, **more):
    return Tool(name=name, run="test_session_tools:handler", label="the kettle", private=False, locked=False, loaded=0, does=does, package="", **more)


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db.init(str(Path(folder.name) / "hub.db"))
        SEEN.clear()
        listed = [tool("kettle_look"), tool("kettle_boil", ACT)]
        for patch in (mock.patch.object(lockguard, "STATE", Path(folder.name)), mock.patch.object(devices, "get_config", lambda: {"hub_token": TOKEN}),
                      mock.patch.dict(session._open, {"at": f"http://127.0.0.1:8755{toolroutes.PATH}"}), mock.patch.dict(session._keys, clear=True),
                      mock.patch.dict(tools.BY_NAME, {each.name: each for each in listed}), mock.patch.dict(tools.OWNERS, {each.name: "brain" for each in listed})):
            patch.start()
            self.addCleanup(patch.stop)
        self.client = TestClient(server.app)

    def config(self, *asked, **more):
        return claudecli.mcp_config(*asked, **more)["mcpServers"]["diablo"]

    def rpc(self, method, headers, **params):
        reply = self.client.post(toolroutes.PATH, headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
        self.assertEqual(reply.status_code, 200, reply.text)
        text = reply.text
        if text.startswith("event:") or text.startswith(":"):
            text = next(line[6:] for line in text.splitlines() if line.startswith("data: "))
        return json.loads(text)["result"]


class TestWhatASessionHas(Case):
    def test_neither_the_hubs_token_nor_its_database(self):
        for entry in (self.config("main"), self.config("main", "side-1", "milim")):
            self.assertEqual(entry["type"], "http")
            self.assertNotIn(TOKEN, json.dumps(entry))
            self.assertNotIn("diablo.db", json.dumps(entry))
        self.assertNotEqual(self.config("main")["headers"], self.config("main")["headers"])
        self.assertEqual(self.config("main", key="k")["headers"], {session.HEADER: "k"})

    def test_the_switch_and_a_process_that_is_no_hub_go_back_to_a_process_beside_it(self):
        settings.set_setting("brain.tools", "beside")
        self.assertEqual(self.config("main")["type"], "stdio")
        self.assertEqual(session.environment(""), {})
        settings.set_setting("brain.tools", "hub")
        self.assertEqual(self.config("main")["type"], "http")
        session.serve("")
        self.assertEqual(self.config("main")["env"]["DIABLO_CONVERSATION"], "main")

    def test_each_process_has_a_key_of_its_own_that_ends_with_it(self):
        started = []

        class Process:
            returncode, stdin, stdout, stderr = None, mock.Mock(), None, None

            def kill(self):
                self.returncode = -9

            async def wait(self):
                self.returncode = 0

        async def spawn(*argv, env, **_):
            headers = json.loads(Path(argv[argv.index("--mcp-config") + 1]).read_text())["mcpServers"]["diablo"]["headers"]
            started.append((headers[session.HEADER], env))
            return Process()

        def ping(key):
            return self.client.post(toolroutes.PATH, headers={session.HEADER: key}, json={"id": 1, "method": "ping"}).status_code

        async def go(end):
            made = brains.ClaudeSession("main", fork_from="abc", turn_key="side-1", asks="main")
            await made.spawn("m", "high", "")
            key, env = started[-1]
            self.assertEqual((env[session.ENV], env["DIABLO_HUB_URL"], ping(key)), (key, "http://127.0.0.1:8755", 200))
            self.assertEqual(session.whose(key), claudecli.identity("main", "side-1", asks="main"))
            made.current()
            self.assertEqual(list(session._keys), [key])
            if end == "close":
                await made.close()
            elif end == "kill":
                made.kill()
            else:
                await made.spawn("m", "high", "")
            self.assertEqual(ping(key), 403)

        with mock.patch.object(brains, "STATE", lockguard.STATE), mock.patch.object(brains, "executable", return_value="/bin/claude"), \
                mock.patch.object(brains.footprint, "arguments", return_value=[]), mock.patch.object(brains.asyncio, "create_subprocess_exec", spawn):
            for end in ("close", "kill", "again"):
                session._keys.clear()
                asyncio.run(go(end))
        self.assertEqual(len({key for key, _ in started}), 4)

    def test_a_standby_serves_its_sessions_itself_also_while_it_hands_back(self):
        with mock.patch.dict(os.environ, {"DIABLO_HUB_URL": "http://198.51.100.1:8755", "DIABLO_HUB_BIND": "198.51.100.2"}):
            self.assertEqual((devices.public_url(), devices.own_url()), ("http://198.51.100.1:8755", "http://198.51.100.2:8755"))
        with mock.patch.dict(os.environ, {"DIABLO_HUB_BIND": "0.0.0.0"}):
            self.assertEqual(devices.own_url(), "http://127.0.0.1:8755")
        for state, open_ in (("active", True), ("draining", True), ("mirror", False)):
            with mock.patch.object(duty, "is_standby", return_value=True), mock.patch.dict(duty.now, {"state": state}):
                self.assertEqual({duty.allowed("POST", path) for path in (toolroutes.PATH, "/v1/gate/check")}, {open_}, state)

    def test_a_step_in_his_browser_says_which_turn_asked_for_it(self):
        with session.of(session.Session(turn="turn-7")), mock.patch.object(calls.httpx, "post", side_effect=calls.httpx.ConnectError("away")) as post:
            self.assertIn("did not answer", calls.through_hub("/v1/browser/act", {"steps": []}, toolcall.Call(brain="session", conv="main"), 5))
        self.assertEqual(post.call_args.kwargs["json"]["turn"], "turn-7")

    def test_its_connections_go_by_the_key_and_not_by_what_it_says_it_is(self):
        seen = []

        async def answered(message, turn):
            seen.append(turn)
            return {"ok": True}
        found = {"notes-find": ({"id": "notes"}, {"called": "notes-find"})}
        with mock.patch.object(gateway, "offered", return_value=found), mock.patch.object(gateway.catalog, "specs", return_value=[]), mock.patch.object(gateway, "answered", answered):
            headers = claudecli.mcp_config("main", "side-1")["mcpServers"]["connections"]["headers"]
            self.assertNotIn(gateway.SECRET, headers.values())
            reply = self.client.post(gateway.PATH, headers={**headers, "X-Guard": "nobody", "X-Conversation": "other"}, json={"id": 1, "method": "ping"})
            self.assertEqual(reply.status_code, 200)
            self.assertEqual(self.client.post(gateway.PATH, headers={session.HEADER: "x"}, json={"id": 1}).status_code, 404)
        self.assertEqual((seen[0].conv, seen[0].guard), ("main", "main|side-1"))


class TestTheTools(Case):
    def test_they_are_listed_and_run_as_the_session_the_key_belongs_to(self):
        headers = self.config("main", "side-1", "milim")["headers"]
        self.assertEqual(self.rpc("initialize", headers)["serverInfo"]["name"], "diablo")
        self.assertIn("recall_facts", [each["name"] for each in self.rpc("tools/list", headers)["tools"]])
        with mock.patch.object(toolroutes.mcp_server.toolcall, "held", return_value=None) as held:
            said = self.rpc("tools/call", dict(headers, **{"X-Conversation": "other"}), name="kettle_look", arguments={"for": "Alex"})
        self.assertEqual(held.call_args.args[1], "main|side-1")
        self.assertEqual(said, {"content": [{"type": "text", "text": "done"}], "isError": False})
        name, arguments, ctx, conv, turn = SEEN[0]
        self.assertEqual((name, arguments, ctx.brain, ctx.conv, ctx.guard, ctx.persona), ("kettle_look", {"for": "Alex"}, "session", "main", "main|side-1", "milim"))
        self.assertEqual((conv, turn), ("main", "side-1"))
        self.assertIsNone(session._now.get())

    def test_a_long_call_gives_a_sign_of_life(self):
        held = threading.Event()
        threading.Timer(0.3, held.set).start()
        with mock.patch.object(toolroutes, "BEAT_S", 0.05), mock.patch.object(toolroutes.mcp_server, "handle", lambda _: held.wait(5) and {"late": True}):
            reply = self.client.post(toolroutes.PATH, headers=self.config("main")["headers"], json={"id": 7, "method": "tools/call"})
        self.assertTrue(reply.text.startswith(": working"))
        self.assertIn('"late": true', reply.text)

    def test_bad_messages_and_unknown_methods(self):
        headers = self.config("main")["headers"]
        self.assertEqual(self.client.post(toolroutes.PATH, headers=headers, content=b"no").status_code, 400)
        self.assertEqual(self.client.post(toolroutes.PATH, headers=headers, json={"method": "notifications/initialized"}).status_code, 202)
        self.assertEqual(self.client.post(toolroutes.PATH, headers=headers, json={"id": 1, "method": "x"}).json()["error"]["code"], -32601)


class TestTheKeyOpensNothingElse(Case):
    def headers(self):
        return self.config("main")["headers"]

    def test_it_answers_no_approval(self):
        asked = questions.ask("main", {"question": "Shall I send the mail to Alex?", "options": [{"label": "Yes, send the mail"}, {"label": "No, don't send it"}]})
        key = self.headers()[session.HEADER]
        for headers in (self.headers(), {"X-Diablo-Token": key}, {"X-Diablo-Token": key, session.HEADER: key}):
            reply = self.client.post(f"/v1/questions/{asked['id']}/answer", headers=headers, json={"choices": [0]})
            self.assertEqual(reply.status_code, 403)
        self.assertEqual(questions.get(asked["id"])["state"], "pending")

    def test_every_route_but_its_own_three_refuses_it(self):
        key, tried = self.headers()[session.HEADER], 0
        for line in ROUTES.read_text().partition("\n\n")[0].splitlines():
            method, path, *_ = line.split()
            if path in (toolroutes.PATH, gateway.PATH, "/v1/gate/check") or not path.startswith("/v1/"):
                continue
            url = path.replace("{", "").replace("}", "").replace(":path", "")
            reply = self.client.request(method, url, headers={session.HEADER: key, "X-Diablo-Token": key, "Authorization": f"Bearer {key}"})
            if reply.status_code not in (401, 403):
                self.assertEqual(reply.status_code, self.client.request(method, url).status_code, line)
            tried += 1
        self.assertGreater(tried, 200)

    def test_the_check_takes_the_key_and_not_the_callers_word(self):
        outside.mark("main|side-1", "a web page")
        headers = self.config("main", "side-1")["headers"]
        body = {"tool": "kettle_boil", "arguments": {}, "guard": "main"}
        self.assertFalse(self.client.post("/v1/gate/check", headers=headers, json=body).json()["run"])
        self.assertTrue(self.client.post("/v1/gate/check", headers=self.headers(), json=dict(body, guard="main|side-1")).json()["run"])
        self.assertEqual(self.client.post("/v1/gate/check", headers={session.HEADER: "x"}, json=body).status_code, 403)

    def test_a_hook_asks_with_the_key_and_leaves_the_token_out(self):
        sent = []

        def opened(request, timeout):
            sent.append(dict(request.header_items()))
            return mock.MagicMock(__enter__=lambda _: mock.Mock(read=lambda *_: b'{"run": true, "said": ""}'))
        key = session.start(claudecli.identity("main"))
        with mock.patch.dict(os.environ, session.environment(key)), mock.patch("urllib.request.urlopen", opened):
            self.assertEqual(outside.ask_hub({"tool": "Bash"}), "")
        self.assertIn(key, sent[0].values())
        self.assertNotIn("X-diablo-token", sent[0])


if __name__ == "__main__":
    unittest.main()
