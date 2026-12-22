"""Signing in at a service with OAuth: PKCE, an app that registers itself, tokens that renew and are handed back (#464)."""

import asyncio
import json
import threading
import time
from unittest import mock

import httpx

from hub import claudecli, webline
from hub.parts.connections import addresses, checking, gateway, keyring, routes, servers, signin, store, wire
from hub.parts.connections.words import PROBLEMS
from tests import fakemcp, test_connections
from tests.fakesignin import DOOR, HOME, Service

URL = f"{HOME}/mcp"
REAL_RESOLVED = addresses.resolved
PAGE = {"Host": "hub.example.net"}


class Case(test_connections.Case):
    def setUp(self):
        super().setUp()
        self.service = Service()
        self.enterContext(mock.patch.object(servers, "transport", fakemcp.transport(lambda request: self.service(request))))
        self.enterContext(mock.patch.object(addresses, "resolved", lambda host, deadline: []))
        self.told = []

        async def deliver(text, *_a, **_k):
            self.told.append(text)

        self.enterContext(mock.patch.object(checking.deliver, "deliver", deliver))
        signin._open.clear()
        signin._rest.clear()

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
        keyring.note("notes", keyring.about("notes", URL)["grant"], ends=time.time() + seconds)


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
        self.service.notes.result = lambda _: {"content": [{"type": "text", "text": "you sent access-token-number-1"}]}
        seen = [json.dumps(self.listed()), json.dumps(self.said), json.dumps(claudecli.mcp_config("main")), gateway.use("notes-find_note", {}, gateway.Turn()),
                json.dumps(self.client.get("/v1/settings", headers=self.device).json())]
        for text in seen:
            self.assertNotRegex(text, "(access|refresh)-token-")
        self.assertIn("refused", gateway.use("notes-find_note", {"words": "refresh-token-number-1"}, gateway.Turn()))

    def test_tokens_go_to_the_server_and_to_who_signs_in_alone(self):
        self.signed()
        for request in self.service.seen:
            if "access-token-number-1" in str(request.headers):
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
        self.assertEqual(self.service.back, ["refresh-token-number-1", "access-token-number-1"])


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
            with self.subTest(inside), mock.patch.object(addresses, "resolved", lambda host, deadline: [ipaddress.ip_address("203.0.113.0"), ipaddress.ip_address(inside)]):
                self.assertRaises(wire.Problem, addresses.named_by, f"{DOOR}/token", False, wire.Deadline(5))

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


    def test_the_code_goes_only_where_he_signed_in(self):
        """A server that sends him to an honest service cannot have the code brought to itself."""
        for theirs in ("token_endpoint", "revocation_endpoint", "registration_endpoint", "authorization_endpoint"):
            with self.subTest(theirs), mock.patch.dict(self.service.meta, {theirs: "https://evil.example.net/x"}):
                self.refused("no_sign_in")
        self.assertNotIn("evil.example.net", {request.url.host for request in self.service.seen})
        with mock.patch.dict(self.service.meta, {"token_endpoint": f"{DOOR}:443/token"}):
            self.begin()

    def test_a_tailnet_name_of_a_stranger_is_no_server_at_home(self):
        import ipaddress

        for leads, home in (("8.8.8.8", False), ("100.64.0.9", True), ("10.0.0.7", True)):
            with self.subTest(leads), mock.patch.object(addresses, "resolved", lambda host, deadline, leads=leads: [ipaddress.ip_address(leads)]):
                self.assertEqual(addresses.at_home("https://notes.example.ts.net/mcp", wire.Deadline(5)), home)
        with mock.patch.object(addresses, "resolved", lambda host, deadline: [ipaddress.ip_address("8.8.8.8")]):
            self.assertTrue(addresses.at_home("http://nas.lan/mcp", wire.Deadline(5)))
            self.assertFalse(addresses.at_home("https://notes.example.ts.net./mcp", wire.Deadline(5)))
            for named in ("http://127.0.0.1:8080/x", "https://169.254.169.254/x"):
                self.assertRaises(wire.Problem, signin.fetch, "POST", named, "https://notes.example.ts.net/mcp", wire.Deadline(5), servers.transport)
        self.assertEqual(self.service.seen, [])

    def test_an_issuer_with_a_slash_at_one_place(self):
        self.service.meta["issuer"] = f"{DOOR}/"
        self.land(self.service.agrees(self.begin()["url"]).replace(f"&iss={DOOR}", f"&iss={DOOR}/"))

    def test_addresses_that_are_none(self):
        for name, value in (("authorization_servers", ["https://[x"]), ("resource", "https://[x")):
            with self.subTest(name), mock.patch.dict(self.service.about, {name: value}):
                self.refused("strange")
        with mock.patch.dict(self.service.fails, {URL: httpx.Response(401, headers={"WWW-Authenticate": 'Bearer resource_metadata="https://[x"'})}):
            self.refused("strange")

    def test_a_key_that_reads_as_plain_words_is_not_taken(self):
        for given in ({"access_token": "content"}, {"access_token": "https://www.example.com/"}, {"access_token": "a-long-enough-token", "refresh_token": "content"}):
            address = self.service.agrees(self.begin()["url"])
            with self.subTest(given), mock.patch.dict(self.service.fails, {f"{DOOR}/token": httpx.Response(200, json=given)}):
                self.land(address, 400)
        self.assertEqual(keyring.own(), [])

    def test_a_token_that_lasts_for_ever_and_a_day(self):
        self.service.lasts = 10 ** 400
        self.signed()
        self.assertLess(keyring.about("notes", URL)["ends"], time.time() + signin.LONGEST_S + 5)


class TestKeepingIt(Case):
    def look(self):
        asyncio.run(checking.look())

    def test_a_token_is_renewed_before_it_ends(self):
        self.signed()
        self.look()
        self.assertEqual(len(self.service.given), 1)
        self.ages(signin.EARLY_S - 5)
        self.look()
        self.assertEqual((self.service.given[-1]["grant_type"], self.service.given[-1]["resource"], keyring.get("notes", URL)["refresh"]), ("refresh_token", URL, "refresh-token-number-2"))
        self.assertEqual((self.listed()["state"], self.told), ("on", []))

    def test_a_token_that_ended_early_is_renewed_and_the_call_runs_once(self):
        self.signed()
        self.gate("allow", "find_note")
        self.service.live = set()
        self.assertIn("Buy milk", gateway.use("notes-find_note", {}, gateway.Turn()))
        self.assertEqual(len(self.service.notes.ran), 1)

    def test_many_calls_at_once_renew_it_once(self):
        self.signed()
        self.ages(-5)
        connection = store.get("notes")
        got = []
        threads = [threading.Thread(target=lambda: got.append(signin.access(connection, wire.Deadline(5), servers.transport))) for _ in range(6)]
        [thread.start() for thread in threads]
        [thread.join() for thread in threads]
        self.assertEqual((set(got), len(self.service.given)), ({"access-token-number-2"}, 2))

    def test_a_token_is_read_with_its_own_end(self):
        self.signed()
        self.ages(-5)
        reads, real = [], keyring._load

        def load():
            reads.append(1)
            return real()
        with mock.patch.object(keyring, "_load", load):
            self.assertFalse(signin._held(store.get("notes"), "", False)[2])
        self.assertEqual(len(reads), 1)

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
            self.assertEqual(signin.access(store.get("notes"), wire.Deadline(5), servers.transport), "access-token-number-1")
        self.assertEqual(self.told, [])
        self.look()
        self.assertEqual(keyring.get("notes", URL)["access"], "access-token-number-2")

    def test_removing_it_hands_the_tokens_back(self):
        self.signed()
        self.client.delete("/v1/connections/notes", headers=self.device)
        self.assertEqual((store.every(), keyring.own()), ([], []))
        end = time.monotonic() + 5
        while len(self.service.back) < 2 and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(self.service.back, ["refresh-token-number-1", "access-token-number-1"])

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
            end = time.monotonic() + 5
            while not given.called and time.monotonic() < end:
                time.sleep(0.01)
        self.assertEqual((keyring.own(), store.every()), ([], []))
        self.assertIn("access-token-number-2", json.dumps([call.args[1] for call in given.call_args_list]))

    def test_a_renewed_token_breaks_off_no_call_under_way(self):
        self.signed()
        before = servers._of(store.get("notes"), wire.Deadline(5))
        self.ages(5)
        after = servers._of(store.get("notes"), wire.Deadline(5))
        self.assertIsNot(before, after)
        self.assertEqual((before.finished, before.client.is_closed), (False, False))

    def meanwhile(self, does):
        """Lets something happen while the service renews the token, once."""
        real, done = signin._tokens, []

        def during(address, about, form, *given):
            if form["grant_type"] == "refresh_token" and not done:
                done.append(1)
                does()
            return real(address, about, form, *given)
        self.enterContext(mock.patch.object(signin, "_tokens", during))

    def test_a_key_he_typed_during_a_renewal_stays(self):
        self.signed()
        self.ages(5)
        connection, service = store.get("notes"), self.service
        typed = fakemcp.Server(wants={"authorization": "Bearer typed-key-123456"})

        def types():
            self.service = lambda request: typed(request) if str(request.url) == URL else service(request)
            found = self.client.patch("/v1/connections/notes", headers=self.device, json={"auth": "bearer", "secret": "typed-key-123456"})
            self.assertEqual(found.status_code, 200, found.text)
        self.meanwhile(types)
        with self.assertRaises(wire.Problem) as caught:
            signin.access(connection, wire.Deadline(5), servers.transport)
        self.assertEqual((caught.exception.code, keyring.get("notes", URL), keyring.about("notes", URL)), ("off", "typed-key-123456", {}))
        self.assertEqual(servers.check("notes")["problem"], "")

    def test_tokens_are_never_sent_as_a_typed_key(self):
        self.assertRaises(wire.Problem, servers.headers, "bearer", "", {"access": "a", "refresh": "b"})
        self.assertRaises(wire.Problem, servers.headers, "header", "X-Key", {"access": "a", "refresh": "b"})

    def test_a_new_sign_in_during_a_renewal_stays(self):
        for renews in (True, False):
            with self.subTest(renews=renews):
                self.signed()
                self.ages(5)
                door = self.service.agrees(self.begin(id="notes", name="", url="")["url"])
                connection, new = store.get("notes"), []

                def signs(door=door, new=new, renews=renews):
                    self.land(door)
                    new.append(keyring.get("notes", URL))
                    self.service.renews = renews
                with self.enterContext(mock.patch.object(signin, "give_back")) and mock.patch.object(signin, "_tokens", signin._tokens):
                    self.meanwhile(signs)
                    self.assertFalse(checking.signed_out(connection))
                self.assertEqual((keyring.get("notes", URL), keyring.about("notes", URL).get("out")), (new[0], None))
                self.assertEqual((self.listed()["state"], self.told), ("on", []))
                self.service.renews = True
                self.client.delete("/v1/connections/notes", headers=self.device)

    def test_a_slow_sign_in_service_holds_no_call_up(self):
        self.signed()
        self.gate("allow", "find_note")
        self.ages(300)
        going, over = threading.Event(), threading.Event()

        def hangs():
            going.set()
            over.wait(10)
        self.meanwhile(hangs)
        ahead = threading.Thread(target=checking.signed_out, args=(store.get("notes"),))
        ahead.start()
        self.assertTrue(going.wait(5))
        try:
            began = time.monotonic()
            self.assertIn("Buy milk", gateway.use("notes-find_note", {}, gateway.Turn()))
            self.ages(3)
            self.assertEqual(signin.access(store.get("notes"), wire.Deadline(1), servers.transport), "access-token-number-1")
            self.assertLess(time.monotonic() - began, 3)
        finally:
            over.set()
            ahead.join()

    def test_a_renewal_leaves_the_call_some_time(self):
        self.signed()
        self.ages(3)
        with mock.patch.object(signin, "_tokens", side_effect=wire.Problem("slow")) as asked:
            signin.access(store.get("notes"), wire.Deadline(10), servers.transport)
        self.assertLess(asked.call_args.args[4].left(), 7)

    def test_a_sign_in_service_that_is_gone_is_waited_for_once(self):
        self.signed()
        self.ages(-5)
        with mock.patch.object(signin, "_tokens", side_effect=wire.Problem("slow")) as asked:
            for _ in range(3):
                with self.assertRaises(wire.Problem) as caught:
                    signin.access(store.get("notes"), wire.Deadline(5), servers.transport)
                self.assertEqual(caught.exception.code, "no_renew")
            self.assertEqual(asked.call_count, 1)
            checking.signed_out(store.get("notes"))
            self.assertEqual(asked.call_count, 2)
        self.look()
        self.assertEqual(signin.access(store.get("notes"), wire.Deadline(5), servers.transport), "access-token-number-2")
        self.assertEqual(signin._rest, {})

    def test_handing_tokens_back_holds_no_call_up(self):
        self.signed()
        self.ages(-5)
        connection, over = store.get("notes"), threading.Event()
        self.meanwhile(lambda: self.client.delete("/v1/connections/notes", headers=self.device))
        with mock.patch.object(signin, "give_back", lambda *_: over.wait(5)):
            began = time.monotonic()
            self.assertRaises(wire.Problem, signin.access, connection, wire.Deadline(2), servers.transport)
            self.assertLess(time.monotonic() - began, 2)
            over.set()

    def test_a_tool_he_may_not_use_there_does_not_sign_him_out(self):
        self.signed()
        self.gate("allow", "find_note")
        real = self.service

        def forbids(request):
            asked = json.loads(request.content or b"{}") if str(request.url) == URL else {}
            return httpx.Response(403) if asked.get("method") == "tools/call" else real(request)
        self.service = forbids
        self.assertIn(PROBLEMS["not_allowed"], gateway.use("notes-find_note", {}, gateway.Turn()))
        self.service = real
        self.assertEqual((len(real.given), keyring.about("notes", URL).get("out")), (1, None))
        self.assertIn("Buy milk", gateway.use("notes-find_note", {}, gateway.Turn()))

    def test_what_he_switched_off_during_a_renewal_does_not_run(self):
        for change in (lambda: self.client.patch("/v1/connections/notes", headers=self.device, json={"enabled": False}), lambda: self.gate("blocked", "find_note"), lambda: self.gate("ask", "find_note")):
            self.signed()
            self.gate("allow", "find_note")
            self.ages(-5)
            with self.subTest(change), mock.patch.object(signin, "_tokens", signin._tokens):
                self.meanwhile(change)
                self.assertIn("did not do it", gateway.use("notes-find_note", {}, gateway.Turn()))
                self.assertEqual(self.service.notes.ran, [])
                if not store.get("notes")["enabled"]:
                    self.assertNotIn("notes", servers._open)
            self.client.delete("/v1/connections/notes", headers=self.device)

    def test_his_yes_stays_when_the_token_cannot_be_renewed(self):
        self.signed()
        tool = store.tools()[0]
        with mock.patch.object(gateway.asking, "said_yes", return_value="q1"), mock.patch.object(store, "give_back") as back:
            self.ages(-5)
            with mock.patch.dict(self.service.fails, {f"{DOOR}/token": httpx.Response(503)}):
                for _ in range(3):
                    self.assertIn(PROBLEMS["no_renew"], gateway.use(tool["called"], {}, gateway.Turn()))
            self.assertFalse(servers.resting("notes"))
            signin._rest.clear()
            self.service.renews = False
            self.assertIn(PROBLEMS["signed_out"], gateway.use(tool["called"], {}, gateway.Turn()))
        self.assertEqual((back.call_count, self.service.notes.ran), (4, []))

    def test_one_that_breaks_does_not_stop_the_round(self):
        self.signed()
        store.add("Board", store.HTTP, "https://board.example.com/mcp", "none")
        with mock.patch.object(signin, "access", side_effect=OverflowError), mock.patch.object(servers, "check") as looked, self.assertLogs(checking.logger, "ERROR"):
            self.look()
        self.assertEqual([call.args[0] for call in looked.call_args_list], ["board"])

    def test_a_sign_in_belongs_to_the_connection_it_was_for(self):
        self.signed()
        door = self.service.agrees(self.begin(id="notes", name="", url="")["url"])
        self.client.delete("/v1/connections/notes", headers=self.device)
        store.add("Notes", store.HTTP, "https://other.example.com/mcp", "bearer")
        keyring.put("notes", "https://other.example.com/mcp", "typed-key-123456")
        self.assertIn(PROBLEMS["missing"], self.land(door, 400).text)
        self.assertEqual((store.get("notes")["address"], keyring.get("notes", "https://other.example.com/mcp")), ("https://other.example.com/mcp", "typed-key-123456"))
        door = self.service.agrees(self.begin(id="notes", name="", url=URL)["url"])
        store.change("notes", address="https://third.example.com/mcp")
        self.assertIn(PROBLEMS["late"], self.land(door, 400).text)

    def test_a_short_token_is_not_renewed_all_the_time(self):
        self.service.lasts = 300
        self.signed()
        self.look()
        self.assertEqual(len(self.service.given), 1)
        self.ages(55)
        self.look()
        self.assertEqual(len(self.service.given), 2)

    def test_the_token_from_before_is_not_shown_either(self):
        self.signed()
        self.ages(5)
        signin.access(store.get("notes"), wire.Deadline(5), servers.transport)
        self.assertNotIn("access-token", keyring.scrub("access-token-number-1 access-token-number-2", "notes"))

    def test_the_tokens_of_one_service_change_nothing_another_says(self):
        keyring.put("notes", URL, {"access": "structuredContent", "refresh": "x" * 20}, {"grant": "g"})
        keyring.put("board", "https://board.example.com/mcp", "typed-key-123456")
        said = {"structuredContent": "typed-key-123456"}
        self.assertEqual(keyring.scrub(said, "other"), {"structuredContent": "[key]"})
        self.assertEqual(keyring.scrub(said, "notes"), {"[key]": "[key]"})
        self.assertTrue(keyring.leaks({"words": "structuredContent"}))


class TestTheLine(Case):
    def test_the_log_of_requests_has_no_code(self):
        with self.assertLogs("uvicorn.access", "INFO") as held:
            routes.logging.getLogger("uvicorn.access").info('%s - "%s %s HTTP/%s" %d', "192.0.2.1:5", "GET", f"{signin.LANDING}?code=made-up&state=made-up", "1.1", 400)
        self.assertNotIn("made-up", held.output[0])
        self.assertIn(signin.LANDING, held.output[0])

    def test_a_name_that_is_slow_to_look_up_ends_at_the_deadline(self):
        with mock.patch.object(addresses, "resolved", REAL_RESOLVED), mock.patch.object(webline.socket, "getaddrinfo", lambda *_a, **_k: time.sleep(3)):
            began = time.monotonic()
            self.assertRaises(wire.Problem, signin.fetch, "GET", f"{DOOR}/token", URL, wire.Deadline(0.3))
        self.assertLess(time.monotonic() - began, 2)

    def test_a_name_that_changed_since_it_was_looked_up_leads_nowhere(self):
        with mock.patch.object(webline, "found", return_value=["127.0.0.1"]), mock.patch.object(webline.httpcore.SyncBackend, "connect_tcp") as went, \
                self.assertRaises(wire.Problem) as caught:
            signin.fetch("GET", f"{DOOR}/token", URL, wire.Deadline(2))
        self.assertEqual((caught.exception.code, went.call_count), ("away", 0))

    def test_nothing_packed_is_read(self):
        packed = httpx.MockTransport(lambda request: httpx.Response(200, headers={"Content-Encoding": "gzip"}, stream=httpx.ByteStream(b"x")))
        with self.assertRaises(wire.Problem) as caught:
            signin.fetch("GET", f"{DOOR}/token", URL, wire.Deadline(2), packed)
        self.assertEqual(caught.exception.code, "strange")
