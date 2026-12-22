"""Signing in at a service with OAuth: PKCE, an app that registers itself, tokens that renew and are handed back (#464)."""

import asyncio
import json
import threading
import time
from unittest import mock

import httpx

from hub import claudecli, webline
from hub.parts.connections import addresses, checking, gateway, keyring, servers, signin, store, wire
from hub.parts.connections.words import PROBLEMS
from tests import fakemcp, test_connections
from tests.fakesignin import DOOR, HOME, Service

URL = f"{HOME}/mcp"
PAGE = {"Host": "hub.example.net"}


class Case(test_connections.Case):
    def setUp(self):
        super().setUp()
        self.service = Service()
        self.enterContext(mock.patch.object(servers, "transport", fakemcp.transport(lambda request: self.service(request))))
        self.enterContext(mock.patch.object(addresses, "resolved", lambda host: []))
        self.told = []

        async def deliver(text, *_a, **_k):
            self.told.append(text)

        self.enterContext(mock.patch.object(checking.deliver, "deliver", deliver))
        signin._open.clear()

    def begin(self, status=200, page="https://hub.example.net", headers=None, **body):
        found = self.client.post("/v1/connections/sign-in", headers={**(headers or self.device), **PAGE}, json={"name": "Notes", "url": URL, "page": page, **body})
        self.assertEqual(found.status_code, status, found.text)
        return found.json()

    def land(self, address, status=200):
        found = self.client.get(address.removeprefix("https://hub.example.net"))
        self.assertEqual(found.status_code, status, found.text)
        return found

    def signed(self):
        self.land(self.service.agrees(self.begin()["url"]))
        return self.listed()

    def listed(self):
        return self.client.get("/v1/connections", headers=self.device).json()["connections"][0]

    def refused(self, code, **about):
        self.assertEqual(self.begin(400)["detail"], PROBLEMS[code])
        self.assertEqual(store.every(), [])

    def ages(self, seconds):
        """Moves the end of the token to so many seconds from now."""
        keyring.note("notes", ends=time.time() + seconds)


class TestSigningIn(Case):
    def test_he_signs_in_and_the_tools_are_there(self):
        started = self.begin()
        self.assertEqual((started["at"], started["paste"]), ("login.example.org", False))
        self.assertEqual(store.every(), [])
        found = self.land(self.service.agrees(started["url"]))
        self.assertIn("Notes is connected", found.text)
        self.assertIn("default-src 'none'", found.headers["content-security-policy"])
        row = self.listed()
        self.assertEqual((row["state"], row["auth"], row["has_key"], [tool["gate"] for tool in row["tools"]]), ("on", "oauth", True, ["ask", "ask"]))
        self.gate("allow", "find_note")
        self.assertIn("Buy milk", gateway.use("notes-find_note", {"words": "milk"}, gateway.Turn()))

    def test_no_token_is_ever_answered_or_shown(self):
        self.signed()
        self.gate("allow", "find_note")
        self.service.notes.result = lambda _: {"content": [{"type": "text", "text": "you sent access-token-1"}]}
        seen = [json.dumps(self.listed()), json.dumps(self.said), json.dumps(claudecli.mcp_config("main")), gateway.use("notes-find_note", {}, gateway.Turn()),
                json.dumps(self.client.get("/v1/settings", headers=self.device).json())]
        for text in seen:
            self.assertNotRegex(text, "(access|refresh)-token-")
        self.assertIn("refused", gateway.use("notes-find_note", {"words": "refresh-token-1"}, gateway.Turn()))

    def test_tokens_go_to_the_server_and_to_who_signs_in_alone(self):
        self.signed()
        for request in self.service.seen:
            if "access-token-1" in str(request.headers):
                self.assertEqual(str(request.url), URL)

    def test_a_state_works_once_and_only_when_the_hub_gave_it(self):
        address = self.service.agrees(self.begin()["url"])
        self.land(address)
        self.assertIn(PROBLEMS["late"], self.land(address, 400).text)
        self.land(f"{signin.LANDING}?code=x&state=made-up", 400)
        self.assertEqual(len(self.service.given), 1)

    def test_a_sign_in_is_over_after_ten_minutes(self):
        address = self.service.agrees(self.begin()["url"])
        with mock.patch.object(signin.time, "monotonic", lambda now=time.monotonic(): now + signin.OPEN_S + 1):
            self.land(address, 400)
        self.assertEqual((store.every(), self.service.given), ([], []))

    def test_he_says_no_there(self):
        self.assertIn(PROBLEMS["said_no"], self.land(self.service.agrees(self.begin()["url"], "no"), 400).text)
        self.assertEqual(store.every(), [])

    def test_an_answer_in_the_name_of_somebody_else_is_refused(self):
        for iss in ("&iss=https://other.example.org", ""):
            address = self.service.agrees(self.begin()["url"])
            self.land(address.replace(f"&iss={DOOR}", iss), 400)
        self.assertEqual(self.service.given, [])

    def test_the_page_says_nothing_of_what_it_was_sent(self):
        self.assertNotIn("<script", self.land(f"{signin.LANDING}?error=<script>x</script>&state=<script>", 400).text)

    def test_only_a_paired_device_starts_or_ends_one(self):
        self.begin(403, headers=test_connections.HUB)
        found = self.client.post("/v1/connections/signed-in", headers=test_connections.HUB, json={"address": "x"})
        self.assertEqual(found.status_code, 403)

    def test_without_https_he_brings_the_address_himself(self):
        for page in ("http://hub.example.net", "https://other.example.net", ""):
            started = self.begin(page=page)
            self.assertTrue(started["paste"])
        address = self.service.agrees(started["url"])
        self.assertTrue(address.startswith("http://127.0.0.1:"))
        wrong = self.client.post("/v1/connections/signed-in", headers=self.device, json={"address": "https://example.com/?code=1"})
        self.assertEqual((wrong.status_code, wrong.json()["detail"]), (400, PROBLEMS["paste"]))
        done = self.client.post("/v1/connections/signed-in", headers=self.device, json={"address": f" {address} "})
        self.assertEqual(done.json()["connections"][0]["state"], "on")

    def test_a_server_that_does_not_answer_after_the_sign_in_is_not_kept(self):
        address = self.service.agrees(self.begin()["url"])
        self.service.fails[URL] = httpx.Response(500)
        self.land(address, 400)
        self.assertEqual((store.every(), keyring.own()), ([], []))
        self.assertEqual(self.service.back, ["refresh-token-1", "access-token-1"])


class TestWhoSignsIn(Case):
    def test_no_pkce_no_sign_in(self):
        del self.service.meta["code_challenge_methods_supported"]
        self.refused("no_sign_in")

    def test_no_registration(self):
        del self.service.meta["registration_endpoint"]
        self.refused("no_register")

    def test_a_server_without_any(self):
        self.service.fails = {f"{HOME}/.well-known/oauth-protected-resource/mcp": httpx.Response(404), f"{DOOR}/.well-known/oauth-authorization-server": httpx.Response(404)}
        self.refused("no_sign_in")

    def test_another_ones_resource_or_issuer(self):
        self.service.about["resource"] = "https://bank.example.com/mcp"
        self.refused("strange")
        self.service.about["resource"] = URL
        self.service.meta["issuer"] = "https://bank.example.com"
        self.refused("strange")

    def test_addresses_on_his_own_network_are_not_asked(self):
        for name in ("authorization_endpoint", "token_endpoint", "registration_endpoint", "revocation_endpoint"):
            for address in ("http://login.example.org/x", "https://127.0.0.1/x", "https://box.local/x", "javascript:alert(1)", "https://[::1]/x"):
                with self.subTest(name=name, address=address), mock.patch.dict(self.service.meta, {name: address}):
                    self.refused("strange")
        self.assertEqual({request.url.host for request in self.service.seen}, {"notes.example.com", "login.example.org"})

    def test_a_name_that_leads_into_his_network(self):
        import ipaddress

        for inside in ("10.0.0.7", "169.254.169.254", "100.64.0.9", "::1"):
            with self.subTest(inside), mock.patch.object(addresses, "resolved", lambda host: [ipaddress.ip_address("203.0.113.0"), ipaddress.ip_address(inside)]):
                self.assertRaises(wire.Problem, addresses.named_by, URL, f"{DOOR}/token")

    def test_a_redirect_gets_nothing(self):
        address = self.service.agrees(self.begin()["url"])
        self.service.fails[f"{DOOR}/token"] = httpx.Response(307, headers={"Location": "https://other.example.org/token"})
        self.land(address, 400)
        self.assertNotIn("other.example.org", {request.url.host for request in self.service.seen})

    def test_too_much_and_nonsense(self):
        for answer, code in ((httpx.Response(200, content=b"x" * 400000), "large"), (httpx.Response(200, json={"access_token": 5}), "strange"),
                             (httpx.Response(200, json={"access_token": "a\nb"}), "strange"), (httpx.Response(200, json=[]), "strange"), (httpx.Response(503), "away")):
            address = self.service.agrees(self.begin()["url"])
            with self.subTest(code), mock.patch.dict(self.service.fails, {f"{DOOR}/token": answer}):
                self.assertIn(PROBLEMS[code], self.land(address, 400).text)


class TestKeepingIt(Case):
    def look(self):
        asyncio.run(checking.look())

    def test_a_token_is_renewed_before_it_ends(self):
        self.signed()
        self.look()
        self.assertEqual(len(self.service.given), 1)
        self.ages(signin.EARLY_S - 5)
        self.look()
        self.assertEqual((self.service.given[-1]["grant_type"], self.service.given[-1]["resource"], keyring.get("notes", URL)["refresh"]), ("refresh_token", URL, "refresh-token-2"))
        self.assertEqual((self.listed()["state"], self.told), ("on", []))

    def test_a_token_that_ended_early_is_renewed_and_the_call_runs_once(self):
        self.signed()
        self.gate("allow", "find_note")
        self.service.live = set()
        self.assertIn("Buy milk", gateway.use("notes-find_note", {}, gateway.Turn()))
        self.assertEqual(len(self.service.notes.ran), 1)

    def test_many_calls_at_once_renew_it_once(self):
        self.signed()
        self.ages(5)
        connection = store.get("notes")
        got = []
        threads = [threading.Thread(target=lambda: got.append(signin.access(connection, wire.Deadline(5), servers.transport))) for _ in range(6)]
        [thread.start() for thread in threads]
        [thread.join() for thread in threads]
        self.assertEqual((set(got), len(self.service.given)), ({"access-token-2"}, 2))

    def test_signed_out_there_he_hears_of_it_once(self):
        self.signed()
        self.service.renews = False
        self.ages(5)
        for _ in range(3):
            self.look()
        self.assertEqual((len(self.told), len(self.service.given)), (1, 2))
        row = self.listed()
        self.assertEqual((row["state"], row["problem"], row["signed_out"]), ("problem", PROBLEMS["signed_out"], True))
        self.service.renews = True
        self.land(self.service.agrees(self.begin(id="notes", name="", url="")["url"]))
        self.assertEqual((self.listed()["state"], len(store.every())), ("on", 1))

    def test_a_service_that_is_away_does_not_sign_him_out(self):
        self.signed()
        self.ages(5)
        with mock.patch.dict(self.service.fails, {f"{DOOR}/token": httpx.Response(503)}):
            self.look()
            self.assertEqual(signin.access(store.get("notes"), wire.Deadline(5), servers.transport), "access-token-1")
        self.assertEqual(self.told, [])
        self.look()
        self.assertEqual(keyring.get("notes", URL)["access"], "access-token-2")

    def test_removing_it_hands_the_tokens_back(self):
        self.signed()
        self.client.delete("/v1/connections/notes", headers=self.device)
        self.assertEqual((store.every(), keyring.own()), ([], []))
        end = time.monotonic() + 5
        while len(self.service.back) < 2 and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(self.service.back, ["refresh-token-1", "access-token-1"])

    def test_his_gates_stay_when_he_signs_in_again(self):
        self.signed()
        self.gate("blocked", "find_note")
        self.land(self.service.agrees(self.begin(id="notes", name="", url="")["url"]))
        self.assertEqual({tool["tool"]: tool["gate"] for tool in store.tools()}, {"find_note": "blocked", "add_note": "ask"})

    def test_another_address_needs_a_sign_in_of_its_own(self):
        self.signed()
        found = self.client.patch("/v1/connections/notes", headers=self.device, json={"url": "https://other.example.com/mcp"})
        self.assertEqual((found.status_code, store.get("notes")["address"]), (400, URL))
        self.assertEqual(self.client.patch("/v1/connections/notes", headers=self.device, json={"name": "My notes"}).status_code, 200)

    def test_tokens_renewed_while_it_was_removed_are_kept_nowhere(self):
        self.signed()
        self.ages(5)
        connection, real = store.get("notes"), signin._tokens

        def removed(*given):
            self.assertEqual(self.client.delete("/v1/connections/notes", headers=self.device).status_code, 200)
            return real(*given)
        with mock.patch.object(signin, "_tokens", removed), mock.patch.object(signin, "give_back") as given:
            self.assertRaises(wire.Problem, signin.access, connection, wire.Deadline(5), servers.transport)
        self.assertEqual((keyring.own(), store.every()), ([], []))
        self.assertIn("access-token-2", json.dumps([call.args[1] for call in given.call_args_list]))

    def test_a_renewed_token_breaks_off_no_call_under_way(self):
        self.signed()
        before = servers._of(store.get("notes"), wire.Deadline(5))
        self.ages(5)
        after = servers._of(store.get("notes"), wire.Deadline(5))
        self.assertIsNot(before, after)
        self.assertEqual((before.finished, before.client.is_closed), (False, False))


class TestTheLine(Case):
    def test_a_name_that_changed_since_it_was_looked_up_leads_nowhere(self):
        with mock.patch.object(webline, "_found", return_value=["127.0.0.1"]), mock.patch.object(webline.httpcore.SyncBackend, "connect_tcp") as went, \
                self.assertRaises(wire.Problem) as caught:
            signin.fetch("GET", f"{DOOR}/token", URL, wire.Deadline(2))
        self.assertEqual((caught.exception.code, went.call_count), ("away", 0))

    def test_nothing_packed_is_read(self):
        packed = httpx.MockTransport(lambda request: httpx.Response(200, headers={"Content-Encoding": "gzip"}, stream=httpx.ByteStream(b"x")))
        with self.assertRaises(wire.Problem) as caught:
            signin.fetch("GET", f"{DOOR}/token", URL, wire.Deadline(2), packed)
        self.assertEqual(caught.exception.code, "strange")
