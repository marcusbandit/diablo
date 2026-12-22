"""Signing in at Google and Microsoft for his calendars: with his own app, once, and with no token in sight (#465)."""

import asyncio
import json
import logging
import threading
import time
import unittest
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import httpx

from hub import db, deliver
from hub.parts.calendar import accounts, agenda, signing, store, syncing
from hub.parts.connections import keyring, signin
from hub.parts.connections.wire import Problem
from tests.fakecalendars import GOOGLE_CLIENT, GOOGLE_SECRET, OUTLOOK_CLIENT, Google, Graph
from tests.test_calendars import HUB, Case

PAGE = "https://hub.example.net"
MAIL = "alex@example.com"


def timed(key, title, start, end, **more):
    return {"id": key, "iCalUID": f"{key}@google.com", "status": "confirmed", "summary": title, "start": {"dateTime": start}, "end": {"dateTime": end}, "organizer": {"email": MAIL, "self": True}, **more}


class SignIn(Case):
    def setUp(self):
        super().setUp()
        self.google, self.graph = Google(MAIL), Graph("alex.work@example.com")
        self.google.calendars = [{"id": MAIL, "summary": MAIL, "backgroundColor": "#9fe1e7", "accessRole": "owner", "primary": True, "selected": True},
                                 {"id": "team#1@group.calendar.google.com", "summary": "Team", "accessRole": "reader", "selected": True},
                                 {"id": "old@group.calendar.google.com", "summary": "Old", "accessRole": "owner"}]
        self.google.events = {MAIL: [timed("a", "Dentist", "2026-12-19T13:00:00+01:00", "2026-12-19T14:00:00+01:00", location="Example Street 12", description="Bring <b>papers</b><br>and &amp; ID")],
                              "team#1@group.calendar.google.com": [], "old@group.calendar.google.com": []}
        self.graph.calendars = [{"id": "AAA=/1", "name": "Calendar", "hexColor": "", "isDefaultCalendar": True, "canEdit": True}]
        self.graph.events = {"AAA=/1": []}
        for host in ("accounts.google.com", "oauth2.googleapis.com", "www.googleapis.com"):
            self.services.hosts[host] = lambda request: self.google(request)
        for host in ("login.microsoftonline.com", "graph.microsoft.com"):
            self.services.hosts[host] = lambda request: self.graph(request)
        self.addCleanup(signin._open.clear)
        self.addCleanup(signin._rest.clear)
        public = mock.patch.object(signin.addresses, "resolved", return_value=[])
        public.start()
        self.addCleanup(public.stop)

    def begin(self, kind="google", page=PAGE, status=200, **more):
        app = {"google": {"client": GOOGLE_CLIENT, "secret": GOOGLE_SECRET}, "outlook": {"client": OUTLOOK_CLIENT}}[kind] if "id" not in more and "client" not in more else {}
        return self.ask("POST", "/sign-in", status=status, headers={**self.device, "host": "hub.example.net"}, kind=kind, page=page, **{**app, **more})

    def lands(self, url, status=200):
        found = urlsplit(url)
        answer = self.client.get(f"{found.path}?{found.query}")
        self.assertEqual(answer.status_code, status, answer.text)
        return answer.text

    def signed(self, kind="google", **more):
        service = self.google if kind == "google" else self.graph
        self.lands(service.agrees(self.begin(kind, **more)["url"]))
        return next(each for each in store.accounts() if each["kind"] == kind)


class TestGoogle(SignIn):
    def test_signing_in_brings_every_calendar_and_event(self):
        begun = self.begin()
        self.assertEqual((begun["at"], begun["paste"]), ("accounts.google.com", False))
        asked = {name: values[0] for name, values in parse_qs(urlsplit(begun["url"]).query).items()}
        self.assertEqual((asked["access_type"], asked["prompt"], asked["redirect_uri"]), ("offline", "consent", f"{PAGE}/v1/calendars/signed-in"))
        self.assertIn("Google is connected", self.lands(self.google.agrees(begun["url"])))
        found = self.ask("GET")["accounts"][0]
        self.assertEqual((found["name"], found["user"], found["problem"]), ("Google", MAIL, ""))
        self.assertEqual([(each["name"], each["color"], each["shown"], each["writes"]) for each in found["calendars"]],
                         [(MAIL, "#9fe1e7", True, True), ("Team", store.COLORS[0], True, False), ("Old", store.COLORS[1], False, True)])
        event = agenda.between("2026-12-19", "2026-12-19")[0]
        self.assertEqual((event["title"], event["place"], event["note"], event["his"], event["others"]), ("Dentist", "Example Street 12", "Bring papers\nand & ID", True, 0))
        self.assertTrue(agenda.state()["google"])

    def test_every_shape_of_event(self):
        self.google.events[MAIL] = [
            {"id": "d", "iCalUID": "d", "status": "confirmed", "summary": "Trip", "start": {"date": "2026-12-18"}, "end": {"date": "2026-12-20"}, "transparency": "transparent"},
            timed("r_1", "Lecture", "2026-12-19T09:00:00Z", "2026-12-19T10:00:00Z", recurringEventId="r"),
            {"id": "x", "status": "cancelled"},
            timed("w", "Home", "2026-12-19T09:00:00Z", "2026-12-19T10:00:00Z", eventType="workingLocation"),
            timed("i", "Review", "2026-12-19T15:00:00-05:00", "2026-12-19T16:00:00-05:00", organizer={"email": "sam@example.com"},
                  attendees=[{"email": MAIL, "self": True, "responseStatus": "needsAction"}, {"email": "sam@example.com", "displayName": "Sam", "organizer": True, "responseStatus": "accepted"}, {"email": "room", "resource": True}]),
            {"id": "b", "iCalUID": "b", "start": {"dateTime": "2026-12-19T21:00:00Z"}, "end": {"dateTime": "2026-12-19T22:00:00Z"}}]
        self.signed()
        found = {each["title"]: each for each in agenda.between("2026-12-19", "2026-12-19")}
        self.assertEqual(sorted(found), ["Lecture", "Review", "Trip", "busy"])
        self.assertEqual((found["Trip"]["day"], found["Trip"]["last"], found["Trip"]["start"], found["Trip"]["free"]), ("2026-12-18", "2026-12-19", None, True))
        self.assertEqual((found["Lecture"]["series"], found["Review"]["his"], found["Review"]["answer"], found["Review"]["others"]), ("r", False, "open", 1))
        self.assertEqual(time.gmtime(found["Review"]["start"])[3], 20)

    def test_an_event_that_makes_no_sense_takes_no_other_with_it(self):
        self.google.events[MAIL] += [timed("a", "Odd", "0001-01-01T00:00:00+10:00", "0001-01-01T00:00:00+10:00"), timed("b", "Odd", "soon", "later"), timed("c", "Odd", "2026-12-19T09:00:00Z", "2026-12-19T10:00:00Z", attendees=[{"email": 7}], organizer="me")]
        self.assertEqual(self.signed()["problem"], "")
        self.assertEqual((self.titles(), agenda.state()["whole"]), (["Dentist"], False))

    def test_no_token_or_secret_in_the_answers_the_log_or_the_database(self):
        with self.assertLogs(level=logging.DEBUG) as heard:
            self.signed()
            self.google.live.clear()
            accounts.look(store.accounts()[0]["id"])
            answer = json.dumps(self.ask("GET"))
        with db.read() as conn:
            kept = json.dumps([[tuple(row) for row in conn.execute(f"SELECT * FROM {table}")] for table in ("calendar_accounts", "calendar_calendars", "calendar_events", "settings")])
        for secret in ("access-token", "refresh-token", GOOGLE_SECRET, "code-1"):
            self.assertNotIn(secret, answer + kept + json.dumps(self.said) + "".join(line for line in heard.output if "test-client" not in line and "testserver" not in line))

    def test_a_token_that_ends_is_renewed_and_google_sends_no_new_refresh_token(self):
        account = self.signed()
        for _ in range(2):
            self.google.live.clear()
            self.assertEqual(accounts.look(account["id"]), "")
        self.assertEqual([form["grant_type"] for form in self.google.given], ["authorization_code", "refresh_token", "refresh_token"])

    def test_signed_out_is_told_once_and_the_copy_stays(self):
        account = self.signed()
        self.google.live.clear()
        self.google.renews = False
        self.assertEqual(syncing.look(time.time() + 1000), ["Google"])
        self.assertEqual(syncing.look(time.time() + 2000), [])
        found = self.ask("GET")["accounts"][0]
        self.assertEqual((found["signed_out"], found["problem"]), (True, "You are signed out. Sign in again."))
        self.assertEqual(self.titles(), ["Dentist"])
        self.google.renews = True
        self.signed(id=account["id"])
        self.assertEqual(([each["id"] for each in store.accounts()], store.accounts()[0]["problem"]), ([account["id"]], ""))
        self.assertEqual(self.google.back, [])

    def test_the_loop_tells_him_on_his_own_page(self):
        said = []

        async def told(text, **more):
            said.append(text)

        async def rest(seconds, turns=[True, False]):
            return turns.pop(0)

        with mock.patch.object(syncing, "look", return_value=["Google"]), mock.patch.object(deliver, "deliver", told), mock.patch.object(syncing.loops, "rest", rest):
            asyncio.run(syncing.run())
        self.assertEqual(said, ["Google signed me out of your calendar. Sign in again under Calendars so I can keep it up to date."])

    def test_signing_in_again_with_another_account_is_refused(self):
        account = self.signed()
        self.google.calendars[0] = {**self.google.calendars[0], "id": "sam@example.com"}
        self.assertIn("different account", self.lands(self.google.agrees(self.begin(id=account["id"])["url"]), status=400))
        self.assertEqual(store.accounts()[0]["user"], MAIL)

    def test_the_same_account_twice_stays_one(self):
        self.signed()
        self.signed()
        self.assertEqual(len(store.accounts()), 1)

    def test_a_box_he_did_not_tick(self):
        real = self.google.answer
        denied = httpx.Response(403, json={"error": {"code": 403, "errors": [{"reason": "insufficientPermissions"}]}})
        self.google.answer = lambda request, path, asked: denied if path[-1] == "events" else real(request, path, asked)
        self.assertIn("check every box", self.lands(self.google.agrees(self.begin()["url"]), status=400))
        self.assertEqual((store.accounts(), keyring._load()), ([], {}))
        for _ in range(100):
            if len(self.google.back) == 2:
                break
            time.sleep(0.01)
        self.assertEqual(len(self.google.back), 2)

    def answers(self, path, answer):
        """From now on Google answers this at every address that ends so."""
        real = self.google.answer
        self.google.answer = lambda request, parts, asked: answer(request) if parts[-1] == path else real(request, parts, asked)

    def test_a_second_sign_in_that_fails_leaves_the_first_alone(self):
        account = self.signed()
        for status in (503, 403, 429):
            self.google.status = httpx.Response(status, json={"error": {}})
            self.lands(self.google.agrees(self.begin()["url"]), status=400)
            self.google.status = None
            self.assertEqual((accounts.look(account["id"]), self.google.back), ("", []))
        self.google.calendars[0] = {**self.google.calendars[0], "id": "sam@example.com"}
        self.google.events["sam@example.com"] = []
        self.signed()
        self.lands(self.google.agrees(self.begin(id=account["id"])["url"]), status=400)
        self.assertEqual(self.google.back, [])

    def test_a_box_left_out_the_second_time_keeps_the_tokens_that_work(self):
        account = self.signed()
        real = self.google.answer
        self.answers("events", lambda request: httpx.Response(403, json={"error": {"code": 403}}))
        self.assertIn("check every box", self.lands(self.google.agrees(self.begin(id=account["id"])["url"]), status=400))
        self.google.answer = real
        self.google.live.clear()
        self.assertEqual((accounts.look(account["id"]), self.titles(), self.google.back), ("", ["Dentist"], []))

    def test_a_renewal_under_way_does_not_end_the_new_sign_in(self):
        account = self.signed()
        out, on, real = threading.Event(), threading.Event(), self.google.tokens

        def tokens(form):
            if form["grant_type"] == "refresh_token" and not out.is_set():
                out.set()
                on.wait(5)
            return real(form)

        self.google.tokens = tokens
        self.google.live.clear()
        renewal = threading.Thread(target=accounts.look, args=(account["id"],))
        renewal.start()
        self.assertTrue(out.wait(5))
        landed = self.google.agrees(self.begin(id=account["id"])["url"])
        again = threading.Thread(target=self.lands, args=(landed,))
        again.start()
        time.sleep(0.2)
        on.set()
        renewal.join(10)
        again.join(10)
        self.google.live.clear()
        self.assertEqual((accounts.look(account["id"]), self.google.back), ("", []))

    def test_one_calendar_he_may_not_read_is_not_the_account(self):
        self.google.events["team#1@group.calendar.google.com"] = None
        real = self.google.answer
        self.google.answer = lambda request, path, asked: httpx.Response(403, json={"error": {"code": 403}}) if path[3:4] == ["team#1@group.calendar.google.com"] else real(request, path, asked)
        self.assertEqual((self.signed()["problem"], self.titles()), ("not_allowed", ["Dentist"]))

    def test_an_account_he_removes_meanwhile_leaves_no_token_behind(self):
        account = self.signed()
        real = self.google.answer

        def answer(request, path, asked):
            if store.account(account["id"]) and path[-1] == "calendarList":
                accounts.remove(account["id"])
            return real(request, path, asked)

        landed = self.google.agrees(self.begin(id=account["id"])["url"])
        self.google.answer = answer
        self.assertIn("was not found", self.lands(landed, status=400))
        self.assertEqual((store.accounts(), keyring._load()), ([], {}))

    def test_a_page_without_rows_is_no_empty_calendar(self):
        account = self.signed()
        calendars = store.calendars()
        for path in ("calendarList", "events"):
            real = self.google.answer
            self.answers(path, lambda request: httpx.Response(200, json={"message": "try later"}))
            self.assertEqual((accounts.look(account["id"]), self.titles()), ("strange", ["Dentist"]))
            self.google.answer = real
        self.assertEqual([(each["id"], each["color"], each["shown"]) for each in store.calendars()], [(each["id"], each["color"], each["shown"]) for each in calendars])

    def test_a_token_refused_once_is_not_told_as_the_end(self):
        account = self.signed()
        self.google.status = httpx.Response(401, json={})
        self.assertEqual(syncing.look(time.time() + 1000), [])
        self.google.status = None
        self.assertEqual(accounts.look(account["id"]), "")
        self.google.live.clear()
        self.google.renews = False
        self.assertEqual(syncing.look(time.time() + 2000), ["Google"])

    def test_the_api_that_is_off_when_he_signs_in(self):
        self.google.status = httpx.Response(403, json={"error": {"errors": [{"reason": "accessNotConfigured"}]}})
        self.assertIn("sign in again", self.lands(self.google.agrees(self.begin()["url"]), status=400))

    def test_the_log_of_requests_has_no_code(self):
        log = logging.getLogger("uvicorn.access")
        with self.assertLogs(log, "INFO") as held:
            log.info('%s - "%s %s HTTP/%s" %d', "192.0.2.1:5", "GET", f"{signing.LANDING}?code=made-up&state=made-up", "1.1", 200)
        self.assertNotIn("made-up", held.output[0])

    def test_what_google_says_beyond_its_status(self):
        account = self.signed()
        for reason, code in (("rateLimitExceeded", "busy"), ("accessNotConfigured", "api_off"), ("forbidden", "not_allowed")):
            self.google.status = httpx.Response(403, json={"error": {"errors": [{"reason": reason}]}})
            self.assertEqual(accounts.look(account["id"]), code)
        self.google.status = httpx.Response(200, text="<html>Welcome to this wifi</html>")
        self.assertEqual(accounts.look(account["id"]), "strange")
        self.assertEqual(self.titles(), ["Dentist"])

    def test_removing_it_hands_the_tokens_back(self):
        account = self.signed()
        self.ask("DELETE", f"/{account['id']}")
        for _ in range(100):
            if len(self.google.back) == 2:
                break
            time.sleep(0.01)
        self.assertEqual((len(self.google.back), keyring._load(), self.titles()), (2, {}, []))


class TestOutlook(SignIn):
    def test_signing_in_and_every_shape_of_event(self):
        def graph(key, title, start, end, **more):
            return {"id": key, "iCalUId": key, "subject": title, "start": {"dateTime": f"{start}.0000000", "timeZone": "UTC"}, "end": {"dateTime": f"{end}.0000000", "timeZone": "UTC"}, "isOrganizer": True, "attendees": [], **more}

        self.graph.events["AAA=/1"] = [
            graph("a", "Planning", "2026-12-19T12:00:00", "2026-12-19T13:00:00", location={"displayName": "Room 2"}),
            graph("b", "Off", "2026-12-19T00:00:00", "2026-12-20T00:00:00", isAllDay=True, showAs="oof"),
            graph("c", "Gone", "2026-12-19T12:00:00", "2026-12-19T13:00:00", isCancelled=True),
            graph("d", "Review", "2026-12-19T15:00:00", "2026-12-19T16:00:00", isOrganizer=False, seriesMasterId="s", organizer={"emailAddress": {"name": "Sam", "address": "sam@example.com"}}, responseStatus={"response": "tentativelyAccepted"},
                  attendees=[{"type": "required", "status": {"response": "none"}, "emailAddress": {"name": "Alex", "address": "Alex.Work@Example.com"}}, {"type": "resource", "emailAddress": {"name": "Room"}}]),
            graph("e", "Skipped", "2026-12-19T18:00:00", "2026-12-19T19:00:00", isOrganizer=False, responseStatus={"response": "declined"})]
        account = self.signed("outlook")
        self.assertEqual((account["user"], store.calendars()[0]["writes"]), ("alex.work@example.com", True))
        found = {each["title"]: each for each in agenda.between("2026-12-19", "2026-12-19")}
        self.assertEqual(sorted(found), ["Off", "Planning", "Review"])
        self.assertEqual((found["Off"]["start"], found["Off"]["day"], found["Off"]["last"]), (None, "2026-12-19", "2026-12-19"))
        self.assertEqual((found["Review"]["answer"], found["Review"]["series"], found["Review"]["others"]), ("maybe", "s", 1))
        self.assertFalse(agenda.state()["google"])
        self.assertNotIn("client_secret", self.graph.given[0])

    def test_a_second_account_takes_the_same_app(self):
        self.assertFalse(self.ask("GET", "/doors?page=" + PAGE)["outlook"]["known"])
        self.signed("outlook")
        self.assertTrue(self.ask("GET", "/doors?page=" + PAGE)["outlook"]["known"])
        self.graph.mail = "work@example.org"
        self.lands(self.graph.agrees(self.begin("outlook", client="")["url"]))
        self.assertEqual([each["user"] for each in store.accounts()], ["alex.work@example.com", "work@example.org"])


class TestDoors(SignIn):
    def test_the_way_back_follows_where_he_has_the_app_open(self):
        def doors(page, host):
            return self.client.get("/v1/calendars/doors", params={"page": page}, headers={**self.device, "host": host}).json()

        found = doors(PAGE, "hub.example.net")
        self.assertEqual((found["google"]["back"], found["google"]["paste"]), (f"{PAGE}/v1/calendars/signed-in", False))
        self.assertIn("clientType=web", found["google"]["open"])
        found = doors("http://hub.example.net:8755", "hub.example.net:8755")
        self.assertEqual((found["google"]["back"], found["google"]["paste"]), ("http://127.0.0.1:8755/v1/calendars/signed-in", True))
        self.assertIn("clientType=desktop", found["google"]["open"])
        self.assertEqual(found["outlook"]["back"], "http://localhost:8755/v1/calendars/signed-in")

    def test_he_brings_the_address_when_the_page_cannot_be_the_hubs(self):
        begun = self.begin(page="http://hub.example.net")
        self.assertTrue(begun["paste"])
        self.ask("POST", "/signed-in", status=400, address="https://example.com/")
        landed = self.google.agrees(begun["url"])
        self.ask("POST", "/signed-in", status=403, headers=HUB, address=landed)
        self.assertEqual(self.ask("POST", "/signed-in", address=landed)["accounts"][0]["user"], MAIL)
        self.assertEqual(self.ask("POST", "/signed-in", status=400, address=landed)["detail"], "That sign-in expired. Start again.")

    def test_signing_in_again_goes_the_way_his_app_knows(self):
        account = self.signed()
        self.google.live.clear()
        begun = self.begin(page="http://127.0.0.1:8755", id=account["id"])
        self.assertFalse(begun["paste"])
        self.assertIn("hub.example.net", begun["url"])

    def test_a_sign_in_ends_only_where_it_began(self):
        landed = self.google.agrees(self.begin()["url"])
        self.assertEqual(self.client.get(landed.replace("/v1/calendars/", "/v1/connections/").replace(PAGE, "")).status_code, 400)
        self.lands(landed)
        with self.assertRaises(Problem):
            signin.finish({"state": "nobody"}, landing=signing.LANDING)

    def test_what_does_not_look_like_an_app_is_refused_before_he_leaves(self):
        self.begin(status=400, client="alex@example.com", secret=GOOGLE_SECRET)
        self.begin(status=400, client=GOOGLE_CLIENT, secret="short")
        self.begin("outlook", status=400, client="my app")
        self.begin(status=404, id="google-nobody")
        self.ask("POST", "/sign-in", status=403, headers=HUB, kind="google", client=GOOGLE_CLIENT, secret=GOOGLE_SECRET, page=PAGE)

    def test_a_wrong_secret_or_a_no_leaves_nothing_behind(self):
        begun = self.begin(client=GOOGLE_CLIENT, secret="GOCSPX-another-secret-99")
        self.assertIn("The client ID or secret is not right.", self.lands(self.google.agrees(begun["url"]), status=400))
        self.assertIn("not finished", self.lands(self.google.agrees(self.begin()["url"], answer="no"), status=400))
        self.assertEqual((store.accounts(), keyring._load(), signin._open), ([], {}, {}))


if __name__ == "__main__":
    unittest.main()
