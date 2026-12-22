"""Putting an artifact online (hub/parts/publish, docs/publish.md), against a Cloudflare that is only made up here: nothing ever goes out."""

import base64
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from hub import components, db, devices, duty, gate, owner, questions, server, settings, toolcall
from hub.parts.artifacts import artifacts
from hub.parts.connections import keyring
from hub.parts.publish import chart, cloudflare, hosts, online, pages, scan, store, tool

REAL_COMPONENTS = True
ACCOUNT = "0123456789abcdef" * 2
TOKEN = "cf-made-up-token-0123456789"
# Put together here, so nothing in this file looks like an address of a real machine.
AT_HOME, FOLDER, TAILNET = ".".join(["192", "168", "4", "20"]), "/".join(["", "home", "sam"]), ".".join(["box", "tail0123", "ts", "net"])
CALLERS = {"hub-token": {"master": True}, "his": {"master": False, "device": {"id": 1, "name": "laptop", "waits": None}},
           "waiting": {"master": False, "device": {"id": 2, "name": "a browser", "waits": 1.0}}}


class Cloudflare:
    """The six calls of theirs this part makes, and what they leave behind."""

    def __init__(self):
        self.asked, self.next, self.scripts, self.uploads = [], {}, {}, {}
        self.accounts, self.home = [{"id": ACCOUNT}], "sample"

    def __call__(self, request):
        path = request.url.path.removeprefix("/client/v4")
        self.asked.append((request.method, path, request.headers["authorization"], request.content))
        for part, answer in list(self.next.items()):
            if part in f"{request.method} {path}":
                del self.next[part]
                if isinstance(answer, Exception):
                    raise answer
                return answer
        if request.headers["authorization"] not in (f"Bearer {TOKEN}", "Bearer upload-jwt"):
            return self.bad(401, 10000, "Authentication error")
        if path == "/accounts":
            return self.good(self.accounts)
        if path.endswith("/workers/scripts"):
            return self.good([])
        if path.endswith("/workers/subdomain"):
            return self.good({"subdomain": self.home}) if self.home else self.bad(404, 10007, "no subdomain")
        if path.endswith("/assets-upload-session"):
            [(name, about)] = json.loads(request.content)["manifest"].items()
            self.name = path.split("/")[-2]
            return self.good({"jwt": "upload-jwt", "buckets": [[about["hash"]]]})
        if path.endswith("/assets/upload"):
            self.uploads[self.name] = base64.b64decode(re.search(rb"\r\n\r\n(.*?)\r\n--", request.content, re.S)[1])
            return self.good({"jwt": "done-jwt"}, 201)
        name = path.split("/scripts/")[1].split("/")[0]
        if request.method == "DELETE":
            return self.good(None) if self.scripts.pop(name, None) else self.bad(404, 10007, "no such script")
        if path.endswith("/subdomain"):
            self.scripts[name]["open"] = json.loads(request.content)
            return self.good({})
        self.scripts[name] = {"page": self.uploads[name].decode(), "meta": json.loads(re.search(rb'name="metadata".*?\r\n\r\n(.*?)\r\n--', request.content, re.S)[1])}
        return self.good({})

    @staticmethod
    def good(result, status=200):
        return httpx.Response(status, json={"success": True, "result": result, "errors": []})

    @staticmethod
    def bad(status, code, message):
        return httpx.Response(status, json={"success": False, "result": None, "errors": [{"code": code, "message": message}]})


class Case(unittest.TestCase):
    connected = True

    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict("os.environ", {"DIABLO_CONNECTION_KEYS": str(folder / "keys" / "keys.json"), "DIABLO_HUB_URL": "http://hub.example.com:8755",
                                                         "DIABLO_OWNER_NAME": "Alex", "DIABLO_OWNER_FULL_NAME": "Alex Example"}))
        db.init(str(folder / "hub.db"))
        components.forget()
        self.addCleanup(components.forget)
        self.enterContext(mock.patch.object(devices, "authorized", CALLERS.get))
        self.host = Cloudflare()
        self.enterContext(mock.patch.object(cloudflare, "client", lambda: httpx.Client(transport=httpx.MockTransport(self.host))))
        self.read, self.found = [], []
        self.enterContext(mock.patch.object(scan, "ask", self.look))
        self.client = TestClient(server.app)
        if self.connected:
            self.call("POST", "/v1/publish/connect", json={"token": TOKEN})
            self.host.asked.clear()

    def look(self, text):
        self.read.append(text)
        if isinstance(self.found, Exception):
            raise self.found
        return self.found

    def call(self, method, path, status=200, token="his", **more):
        found = self.client.request(method, path, headers={"X-Diablo-Token": token}, **more)
        self.assertEqual(found.status_code, status, found.text)
        return found.json()

    def tool(self, name, **arguments):
        return toolcall.run(name, arguments, toolcall.Call(brain="api", conv="main"))

    def page(self, content="<h1>Tea timer</h1><p>Three minutes.</p>", kind="html", title="Tea timer"):
        return artifacts.create(kind, title, content)["id"]

    def yes(self, artifact):
        said = self.tool("publish_put", artifact=artifact)
        self.assertIn("Not run yet", said)
        [card] = questions.pending("main")
        questions.choose(card, [0])
        return card

    def put(self, artifact):
        seen = self.call("GET", f"/v1/publish/pages/{artifact}")
        return self.call("POST", f"/v1/publish/pages/{artifact}", json={"version": seen["version"], "mark": seen["mark"]})


class SettingUp(Case):
    connected = False

    def test_off_until_a_token_works(self):
        self.assertIn("Online page", self.tool("publish_put", artifact=self.page()))
        seen = self.call("GET", "/v1/publish")
        self.assertEqual((seen["on"], seen["home"], seen["pages"]), (False, "", []))
        self.assertIn("workers_scripts", seen["host"]["token_page"])
        self.assertEqual(self.host.asked, [])
        self.assertIn("does not work", self.call("POST", "/v1/publish/connect", 409, json={"token": "a-wrong-token-0123456789"})["detail"])
        self.assertFalse(self.call("GET", "/v1/publish")["on"])
        seen = self.call("POST", "/v1/publish/connect", json={"token": f" {TOKEN}\n"})
        self.assertEqual((seen["on"], seen["home"]), (True, "sample.workers.dev"))
        self.assertNotIn(TOKEN, json.dumps(seen))
        self.assertNotIn(TOKEN, json.dumps(settings.get_all()))
        self.assertEqual(keyring.get("publish", f"cloudflare:{ACCOUNT}"), TOKEN)
        self.assertIn("publish_put", [each.name for each in toolcall.offered("session")])

    def test_what_is_wrong_with_a_token_is_said(self):
        for change, words in (({"accounts": []}, "cannot change Workers"), ({"accounts": [{"id": ACCOUNT}, {"id": "f" * 32}]}, "more than one account"),
                              ({"home": ""}, "needs a workers.dev address")):
            with self.subTest(words), mock.patch.multiple(self.host, **change):
                self.assertIn(words, self.call("POST", "/v1/publish/connect", 409, json={"token": TOKEN})["detail"])
        self.host.next = {"/workers/scripts": Cloudflare.bad(403, 10000, "no")}
        self.assertIn("cannot change Workers", self.call("POST", "/v1/publish/connect", 409, json={"token": TOKEN})["detail"])
        self.host.next = {"/accounts": httpx.ConnectError("away")}
        self.assertIn("did not answer", self.call("POST", "/v1/publish/connect", 502, json={"token": TOKEN})["detail"])

    def test_only_a_device_of_his_connects(self):
        for token in ("hub-token", "waiting"):
            self.call("POST", "/v1/publish/connect", 403, token=token, json={"token": TOKEN})
            self.call("POST", "/v1/publish/disconnect", 403, token=token, json={})
        self.assertEqual(self.host.asked, [])


class Putting(Case):
    def test_only_a_device_of_his_puts_one_there(self):
        made = self.page()
        seen = self.call("GET", f"/v1/publish/pages/{made}")
        for token in ("hub-token", "waiting"):
            self.call("POST", f"/v1/publish/pages/{made}", 403, token=token, json={"version": 1, "mark": seen["mark"]})
        self.assertEqual(self.host.asked, [])

    def test_nothing_goes_out_before_his_yes_and_then_exactly_that(self):
        made = self.page()
        card = self.yes(made)
        self.assertEqual(self.host.asked, [])
        self.assertTrue(card["paired"])
        shown = {field["label"]: field["value"] for field in card["approval"]["fields"]}
        self.assertEqual((shown["Title"], shown["Version"], shown["Looks personal"]), ("Tea timer", "1", "No personal details found"))
        self.assertRegex(shown["Address"], r"^https://tea-timer-[0-9a-f]{10}\.sample\.workers\.dev/$")
        self.assertIn("Three minutes.", card["approval"]["body"])
        self.assertEqual(questions.public(card)["approval"]["page"], {"artifact": made, "version": 1})
        said = self.tool("publish_put", artifact=made)
        self.assertIn(shown["Address"], said)
        [(name, script)] = self.host.scripts.items()
        self.assertEqual(shown["Address"], f"https://{name}.sample.workers.dev/")
        self.assertEqual(script["open"], {"enabled": True, "previews_enabled": False})
        self.assertNotIn("main_module", script["meta"])
        self.assertNotIn("bindings", script["meta"])
        self.assertIn("Content-Security-Policy: default-src 'none'", script["meta"]["assets"]["config"]["_headers"])
        self.assertEqual(script["page"], self.call("GET", f"/v1/publish/pages/{made}")["page"])
        self.assertIn("Not run yet", self.tool("publish_put", artifact=made))

    def test_a_change_after_his_yes_asks_again(self):
        made = self.page()
        self.yes(made)
        artifacts.update(made, 1, content="<p>Another text</p>")
        self.assertIn("Not run yet", self.tool("publish_put", artifact=made))
        self.assertEqual(self.host.scripts, {})

    def test_a_version_that_comes_in_right_after_his_yes_was_found_does_not_go_out(self):
        made = self.page()
        self.yes(made)
        plan, seen = online.plan, []

        def then_changed(*args):
            found = plan(*args)
            if not seen:
                artifacts.update(made, 1, content="<p>Another text</p>")
            seen.append(found)
            return found

        with mock.patch.object(online, "plan", then_changed):
            self.assertIn("This changed", self.tool("publish_put", artifact=made))
        self.assertEqual(self.host.scripts, {})

    def test_from_the_web_app_only_what_he_saw(self):
        made = self.page()
        seen = self.call("GET", f"/v1/publish/pages/{made}")
        artifacts.update(made, 1, title="Other")
        self.assertIn("This changed", self.call("POST", f"/v1/publish/pages/{made}", 409, json={"version": 1, "mark": seen["mark"]})["detail"])
        self.assertEqual(self.host.scripts, {})
        [page] = self.put(made)["pages"]
        self.assertEqual((page["title"], page["version"], page["newest"], page["state"]), ("Other", 1, 1, "online"))

    def test_an_update_keeps_its_address_and_says_what_it_replaces(self):
        made = self.page()
        [before] = self.put(made)["pages"]
        artifacts.update(made, 1, content="<p>Four minutes.</p>", title="Coffee timer")
        [listed] = self.call("GET", "/v1/publish")["pages"]
        self.assertEqual((listed["version"], listed["newest"]), (1, 2))
        seen = self.call("GET", f"/v1/publish/pages/{made}")
        self.assertIn({"label": "Version", "value": "2, replacing 1"}, seen["fields"])
        self.assertIn("Replace the online page", seen["question"])
        [after] = self.put(made)["pages"]
        self.assertEqual((after["address"], after["version"], after["first"]), (before["address"], 2, before["first"]))
        [script] = self.host.scripts.values()
        self.assertIn("Four minutes.", script["page"])

    def test_taking_down_deletes_it_there(self):
        made = self.page()
        self.put(made)
        self.assertIn("Tea timer (artifact", self.tool("publish_list"))
        self.assertIn("taken down", self.tool("publish_down", artifact=made))
        self.assertEqual((self.host.scripts, self.tool("publish_list")), ({}, "nothing is online"))
        self.assertIn("not online", self.tool("publish_down", artifact=made))
        self.put(made)
        self.assertEqual(self.call("DELETE", f"/v1/publish/pages/{made}", token="hub-token")["pages"], [])
        self.put(made)
        self.host.scripts.clear()
        self.assertEqual(self.call("DELETE", f"/v1/publish/pages/{made}")["pages"], [])

    def test_a_failure_changes_nothing_and_an_unclear_end_stays_on_the_list(self):
        made = self.page()
        for part, answer, status, listed in (("assets-upload-session", httpx.ReadTimeout("slow"), 502, 0), ("assets/upload", Cloudflare.bad(400, 1, "no"), 502, 0),
                                             ("PUT /", Cloudflare.bad(400, 1, "too many"), 502, 0), ("POST /accounts/%s/workers/scripts/%s/subdomain" % (ACCOUNT, online.named(made, "Tea timer")), Cloudflare.bad(400, 1, "no"), 502, 0),
                                             ("PUT /", httpx.ReadTimeout("slow"), 504, 1)):
            with self.subTest(part=part, answer=answer):
                seen = self.call("GET", f"/v1/publish/pages/{made}")
                self.host.next = {part: answer}
                self.call("POST", f"/v1/publish/pages/{made}", status, json={"version": 1, "mark": seen["mark"]})
                self.assertEqual(self.host.scripts, {})
                self.assertEqual([page["state"] for page in self.call("GET", "/v1/publish")["pages"]], ["unsure"] * listed)
        [page] = self.put(made)["pages"]
        self.assertEqual(page["state"], "online")
        artifacts.update(made, 1, content="<p>Two</p>")
        seen = self.call("GET", f"/v1/publish/pages/{made}")
        self.host.next = {"PUT /": Cloudflare.bad(400, 1, "no")}
        self.call("POST", f"/v1/publish/pages/{made}", 502, json={"version": 2, "mark": seen["mark"]})
        self.assertEqual([(page["version"], page["state"]) for page in self.call("GET", "/v1/publish")["pages"]], [(1, "online")])

    def test_his_yes_stands_when_nothing_went_out(self):
        made = self.page()
        self.yes(made)
        self.host.next = {"assets-upload-session": httpx.ConnectError("away")}
        self.assertIn("did not answer", self.tool("publish_put", artifact=made))
        self.assertIn("online, version 1", self.tool("publish_put", artifact=made))

    def test_what_cannot_go(self):
        gone = self.page()
        artifacts.change(gone, deleted=True)
        for made, words in ((self.page("a,b\n1,2", "table"), "Only web pages"), (gone, "Deleted"), ("0" * 12, "Artifact not found")):
            self.assertIn(words, self.tool("publish_put", artifact=made))
        with mock.patch.object(duty, "is_standby", return_value=True):
            with self.assertRaises(hosts.Problem) as raised:
                online.put(self.page())
        self.assertEqual(raised.exception.code, "standby")
        self.assertEqual(self.host.asked, [])

    def test_another_account_leaves_the_pages_of_the_first_alone(self):
        made = self.page()
        self.put(made)
        self.assertIn("still have pages", self.call("POST", "/v1/publish/disconnect", 409, json={})["detail"])
        self.assertFalse(self.call("POST", "/v1/publish/disconnect", json={"leave": True})["on"])
        self.assertEqual(keyring.get("publish", f"cloudflare:{ACCOUNT}"), "")
        self.host.accounts = [{"id": "f" * 32}]
        self.call("POST", "/v1/publish/connect", json={"token": TOKEN})
        self.assertIn("another account", self.tool("publish_down", artifact=made))
        self.assertEqual(len(self.host.scripts), 1)


class What(Case):
    def test_nothing_of_the_hub_goes_out(self):
        settings.set_setting("provider.openrouter.api_key", "sk-secret-key-1")
        for text, words in ((TOKEN, "key or password"), ("sk-secret-key-1", "key or password"), ("sk-secret&#45;key-1", "key or password"),
                            ("data:text/plain;base64," + base64.b64encode(b"sk-secret-key-1").decode(), "key or password"),
                            ("http://hub.example.com:8755/v1", "hub address"), (TAILNET, "hub address")):
            with self.subTest(text):
                self.assertIn(words, self.tool("publish_put", artifact=self.page(f"<p>{text}</p>")))
        page = self.call("GET", f"/v1/publish/pages/{self.page()}")["page"]
        self.assertFalse(re.search(r"diablo|hub|https?:|/v1/", page, re.I))
        self.assertEqual(self.host.asked, [])

    def test_personal_details_are_named_on_the_card(self):
        photo = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff\xe1\0\x10Exif\0\0" + bytes(40)).decode()
        made = self.page(f"""<p>Call Sam Sample at +45 12 34 56 78 or sam@example.com. He lives at Example Street 12, near 55.12345, 12.54321.
            From {AT_HOME}, {FOLDER}/notes. Card 4111 1111 1111 1111, written by alex example.</p><!-- old: kim@example.com --><img src="{photo}">""")
        self.found = ["Sam Sample", "Not On The Page", "sam@example.com"]
        seen = self.call("GET", f"/v1/publish/pages/{made}")
        for words in ("Phone number: +45 12 34 56 78", "Email address: sam@example.com", "Email address: kim@example.com", "Street address: Example Street 12", "Exact location: 55.12345, 12.54321",
                      f"Home network address: {AT_HOME}", f"User folder name: {FOLDER}", "ID, card or account number: 4111 1111 1111 1111", "Your name: alex example", "Personal: Sam Sample", "Photo that may include"):
            self.assertIn(words, seen["body"])
        self.assertNotIn("Not On The Page", seen["body"])
        self.assertIn("Phone number", next(field["value"] for field in seen["fields"] if field["label"] == "Looks personal"))
        self.call("GET", f"/v1/publish/pages/{made}")
        self.assertEqual(len(self.read), 1)
        self.assertNotIn("base64", self.read[0])

    def test_plain_numbers_are_not_personal(self):
        page = pages.whole("html", "X", "<p>In 2026 it cost 1,250.50 and 12.5%, version 1.2.3, 10:30 to 11:45, 2026-12-22, 1234 5678, 198.51.100.7.</p>")
        self.assertEqual(scan.shapes(page), [])

    def test_the_card_says_when_nobody_could_read_it(self):
        self.found = RuntimeError("signed out")
        made = self.page()
        seen = self.call("GET", f"/v1/publish/pages/{made}")
        self.assertIn({"label": "Looks personal", "value": "Diablo could not check this for personal details"}, seen["fields"])
        self.found = []
        self.assertIn("could not check", json.dumps(self.call("GET", f"/v1/publish/pages/{made}")))
        with db.write() as conn:
            conn.execute("UPDATE publish_looks SET at = at - 7200")
        self.assertIn("No personal details", json.dumps(self.call("GET", f"/v1/publish/pages/{made}")))

    def test_the_card_says_what_will_not_work_there(self):
        for content, words in (("<script>parent.postMessage({ask: 1}, '*')</script><p>x</p>", "Asking Diablo"), ("<p>x</p><img src='https://example.com/a.png'>", "Loading things from the web"),
                               ("<p>x</p><script>navigator.geolocation.watchPosition(f)</script>", "Using the camera")):
            seen = self.call("GET", f"/v1/publish/pages/{self.page(content)}")
            self.assertIn(words, next(field["value"] for field in seen["fields"] if field["label"] == "Won't work online"))
        self.assertNotIn("Won't work", json.dumps(self.call("GET", f"/v1/publish/pages/{self.page()}")["fields"]))

    def test_a_document_a_drawing_and_a_chart_stand_by_themselves(self):
        document = pages.whole("markdown", "Plan", "# The plan\n\n[down](#the-end)\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n<script>alert(1)</script>\n\n[bad](javascript:alert(1))\n\n## The end")
        self.assertIn('<h2 id="the-end">', document)
        self.assertIn("<td>1</td>", document)
        self.assertNotIn("<script", document)
        self.assertNotIn('href="javascript', document)
        self.assertNotIn("script-src", document)
        self.assertIn("<svg", pages.whole("svg", "Fox", "<svg viewBox='0 0 1 1'></svg>"))
        for kind in ("line", "area", "bar", "pie"):
            drawn = pages.whole("chart", "Costs & more", json.dumps({"type": kind, "labels": ["May", "<b>June"], "series": [{"name": "Tea", "values": [3, 4.5]}], "unit": "kr"}))
            self.assertIn("<svg", drawn)
            self.assertIn("Costs &amp; more", drawn)
            self.assertNotIn("<b>June", drawn)
        self.assertEqual(chart.drawn("{}"), "")
        self.assertIn("Could not draw", tool.words_of(hosts.Problem("chart")))

    def test_a_long_page_fits_on_the_card(self):
        made = self.page("<p>" + " ".join(f"word{i}" for i in range(5000)) + " " + " ".join(f"person{i}@example.com" for i in range(60)) + "</p>", title="A very long title " * 6)
        card = self.yes(made)
        self.assertIn("more characters", card["approval"]["body"])
        self.assertIn("more\n", card["approval"]["body"])

    def test_names_for_addresses(self):
        for title in ("Tea timer", "Ærø på øen", "!!!", "日本語", "a" * 200):
            name = online.named("0" * 12, title)
            self.assertRegex(name, cloudflare.NAME)
            self.assertLessEqual(len(name), 63)
        self.assertNotEqual(online.named("0" * 12, "x"), online.named("1" * 12, "x"))

    def test_the_brain_cannot_name_a_page_on_a_card_of_its_own(self):
        asked = questions.clean({"question": "Do it?", "options": ["Yes", "No"], "approval": {"fields": [{"label": "A", "value": "b"}], "page": {"artifact": "0" * 12, "version": 1}}})
        self.assertNotIn("page", asked["approval"])


if __name__ == "__main__":
    unittest.main()
