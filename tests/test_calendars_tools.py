"""What Diablo does in his calendars: his own events on his word, one with others in it only after his yes (#465)."""

import datetime as dt
import json
import types
import unittest
from unittest import mock

import httpx

from hub import answering, connectors, footprint, guards, packs, parts, questions
from hub.parts.calendar import accounts, asking, doing, ics, icswrite, store, writing
from tests.test_calendars import BERLIN, HUB
from tests.test_calendars_signin import MAIL, SignIn, timed

CTX = types.SimpleNamespace(persona="", conv="main", brain="session", turn="")
SAM = {"email": "sam@example.com", "displayName": "Sam", "responseStatus": "accepted"}
TODAY = dt.datetime(2026, 12, 18, 12, 0, tzinfo=BERLIN)


class Clock(dt.datetime):
    @classmethod
    def now(cls, tz=None):
        return TODAY.astimezone(tz) if tz else TODAY.replace(tzinfo=None)


class Tools(SignIn):
    def setUp(self):
        super().setUp()

        def post(url, json=None, timeout=None, headers=None):
            return self.client.post(f"/v1/{url.partition('/v1/')[2]}", json=json, headers=headers)

        for patch in (mock.patch.object(asking.httpx, "post", post), mock.patch.object(asking, "get_config", return_value={"hub_token": "test-token"}),
                      mock.patch.object(asking.dt, "datetime", Clock)):
            patch.start()
            self.addCleanup(patch.stop)

    def do(self, tool, **arguments):
        return getattr(asking, tool)(arguments, CTX)

    def id(self, words, **more):
        return self.do("find", words=words, **more).rpartition("[")[2].partition("]")[0]

    def card(self):
        return next(each for each in questions.pending() if doing.own(each))

    def tap(self, choice=0, card=None):
        card = card or self.card()
        return doing.settled({**questions.get(card["id"]), "answer": {"choices": [choice]}})


class TestReading(Tools):
    def test_a_day_in_one_with_his_exams(self):
        from hub.parts.study import calendar as study

        study.put_entry({"kind": "exam", "title": "Algebra", "day": "2026-12-19", "time": "09:00"})
        self.google.events[MAIL].append(timed("b", "Review", "2026-12-19T15:00:00Z", "2026-12-19T16:00:00Z", organizer={"email": "sam@example.com", "displayName": "Sam"},
                                              attendees=[{"email": MAIL, "self": True, "responseStatus": "needsAction"}, SAM]))
        self.signed()
        said = self.do("agenda", day="2026-12-19").split("\n")
        self.assertEqual(said[:2], ["tomorrow, Saturday 2026-12-19", "- 09:00: exam: Algebra (kept by the hub, calendar_list)"])
        self.assertRegex(said[2], rf"^- 13:00 to 14:00: Dentist \({MAIL}; at Example Street 12\) \[\d+-[0-9a-f]{{10}}\]$")
        self.assertRegex(said[3], r"^- 16:00 to 17:00: Review \(.*; with Sam; called by Sam; he has not answered yet\) \[")
        self.assertEqual(len(said), 4)
        self.assertIn("- nothing", self.do("agenda", day="2026-12-24"))
        self.assertIn("no date", self.do("agenda", day="soon"))

    def test_it_says_what_it_does_not_have(self):
        self.assertIn("not connected to the hub", self.do("agenda"))
        self.signed()
        self.assertNotIn("not connected", self.do("agenda"))

    def test_finding_by_any_word(self):
        self.signed()
        for words in ("dentist", "example street", "papers"):
            self.assertIn("Dentist", self.do("find", words=words))
        self.assertIn("Nothing by those words", self.do("find", words="plumber"))


class TestHisOwn(Tools):
    def test_make_move_and_cancel_on_his_word(self):
        self.signed()
        self.assertEqual(self.do("create", title="Lunch", day="2026-12-20", time="12:30", minutes=45, place="Cafe"), f"Lunch is in {MAIL}: Sunday 20 December, 12:30 to 13:15.")
        method, _, mails, body = self.google.wrote[-1]
        self.assertEqual((method, mails, body["start"], body["location"]), ("POST", "none", {"dateTime": "2026-12-20T12:30:00+01:00", "timeZone": "Europe/Berlin"}, "Cafe"))
        self.assertEqual(self.do("move", event=self.id("dentist"), day="2026-12-25", time="10:00"), "Dentist is now Friday 25 December, 10:00 to 11:00.")
        self.assertIn("10:00 to 11:00: Dentist", self.do("agenda", day="2026-12-25"))
        self.assertEqual(self.do("cancel", event=self.id("dentist")), "Dentist is cancelled.")
        self.assertIn("Nothing by", self.do("find", words="dentist"))
        self.assertEqual([wrote[2] for wrote in self.google.wrote], ["none"] * 3)
        self.assertEqual(questions.pending(), [])

    def test_only_what_he_named_changes(self):
        self.signed()
        self.do("move", event=self.id("dentist"), title="Dentist, check")
        self.assertEqual(self.google.wrote[-1][3], {"summary": "Dentist, check"})
        self.do("move", event=self.id("check"), time="15:00")
        event = self.google.events[MAIL][0]
        self.assertEqual((event["start"]["dateTime"], event["end"]["dateTime"], event["location"]), ("2026-12-19T15:00:00+01:00", "2026-12-19T16:00:00+01:00", "Example Street 12"))
        self.do("move", event=self.id("check"), all_day=True)
        self.assertEqual((event["start"]["date"], event["start"]["dateTime"], event["end"]["date"]), ("2026-12-19", None, "2026-12-20"))
        self.assertIn("say what is to change", self.do("move", event=self.id("check")))

    def test_whole_days_a_night_and_a_repeat(self):
        self.signed()
        self.assertIn("Monday 21 December to Wednesday 23 December, all day", self.do("create", title="Trip", day="2026-12-21", last_day="2026-12-23"))
        self.assertEqual((self.google.wrote[-1][3]["start"], self.google.wrote[-1][3]["end"]), ({"date": "2026-12-21"}, {"date": "2026-12-24"}))
        self.assertIn("Monday 21 December, 22:00 to 02:00", self.do("create", title="Party", day="2026-12-21", time="22:00", end="02:00"))
        self.assertEqual(self.google.wrote[-1][3]["end"]["dateTime"], "2026-12-22T02:00:00+01:00")
        self.do("create", title="Football", day="2026-12-22", time="18:00", repeats="week", until="2027-03-30")
        self.assertEqual(self.google.wrote[-1][3]["recurrence"], ["RRULE:FREQ=WEEKLY;UNTIL=20270330T215959Z"])

    def test_one_of_a_repeat_or_all_of_them(self):
        self.google.events[MAIL] = [timed("r_1", "Lecture", "2026-12-21T09:00:00+01:00", "2026-12-21T10:00:00+01:00", recurringEventId="r")]
        self.signed()
        master = timed("r", "Lecture", "2026-06-01T09:00:00+02:00", "2026-06-01T10:00:00+02:00")
        master["start"]["timeZone"] = "Europe/Berlin"
        real = self.google.writes

        def writes(request, calendar, key, asked):
            if key != "r":
                return real(request, calendar, key, asked)
            if request.method != "GET":
                self.google.wrote.append((request.method, key, asked["sendUpdates"], json.loads(request.content) if request.content else None))
            return httpx.Response(200, json=master)

        self.google.writes = writes
        event = self.id("lecture")
        self.do("move", event=event, time="11:00")
        self.assertEqual(self.google.wrote[-1][1], "r_1")
        self.do("move", event=event, which="all", time="13:30", minutes=30)
        self.assertEqual((self.google.wrote[-1][1], self.google.wrote[-1][3]["start"]["dateTime"], self.google.wrote[-1][3]["end"]["dateTime"]), ("r", "2026-06-01T11:30:00+02:00", "2026-06-01T12:00:00+02:00"))
        self.assertIn("only get another time of day", self.do("move", event=event, which="all", day="2026-12-22"))
        self.do("cancel", event=event, which="all")
        self.assertEqual(self.google.wrote[-1][:2], ("DELETE", "r"))

    def test_what_cannot_be_is_said_and_nothing_is_written(self):
        self.signed()
        event = self.id("dentist")
        for said, tool, arguments in (("must be a date", "create", {"title": "x", "day": "Friday"}), ("must be a time", "create", {"title": "x", "day": "2026-12-20", "time": "25:00"}), ("needs a title", "create", {"title": " ", "day": "2026-12-20"}),
                                      ("before the day", "create", {"title": "x", "day": "2026-12-20", "last_day": "2026-12-19"}), ("no mail address", "create", {"title": "x", "day": "2026-12-20", "people": ["Sam"]}),
                                      ("no calendar", "create", {"title": "x", "day": "2026-12-20", "calendar": "Team"}), ("repeats must be", "create", {"title": "x", "day": "2026-12-20", "repeats": "hour"}),
                                      ("starts on a weekday", "create", {"title": "x", "day": "2026-12-20", "repeats": "weekday"}), ("no such event", "move", {"event": "9-0000000000", "day": "2026-12-20"}), ("no such event", "cancel", {"event": "1; drop"}),
                                      ("nobody invited him", "answer", {"event": event, "answer": "yes"}), ("right kind", "create", {"title": "x", "day": "2026-12-20", "minutes": "long"})):
            self.assertIn(said, self.do(tool, **arguments), arguments)
        self.assertEqual(self.google.wrote, [])

    def test_a_change_there_meanwhile_is_not_overwritten(self):
        self.signed()
        event = self.id("dentist")
        self.google.events[MAIL][0]["etag"] = '"1"'
        real = self.google.writes

        def writes(request, calendar, key, asked):
            if request.method == "PATCH":
                self.google.events[MAIL][0]["etag"] = '"2"'
            return real(request, calendar, key, asked)

        self.google.writes = writes
        self.assertIn("changed in the meantime", self.do("move", event=event, time="15:00"))
        self.google.events[MAIL].clear()
        self.assertIn("Not done", self.do("move", event=event, time="15:00"))


class TestOthers(Tools):
    def setUp(self):
        super().setUp()
        self.google.events[MAIL].append(timed("m", "Planning", "2026-12-21T10:00:00+01:00", "2026-12-21T11:00:00+01:00", attendees=[{"email": MAIL, "self": True, "responseStatus": "accepted"}, SAM]))
        self.google.events[MAIL].append(timed("i", "Review", "2026-12-22T10:00:00+01:00", "2026-12-22T11:00:00+01:00", organizer={"email": "sam@example.com", "displayName": "Sam"},
                                              attendees=[{"email": MAIL, "self": True, "responseStatus": "needsAction"}, SAM]))
        self.signed()

    def test_moving_waits_for_his_yes(self):
        said = self.do("move", event=self.id("planning"), time="14:00")
        self.assertIn("A card for this is up", said)
        self.assertEqual(self.google.wrote, [])
        card = self.card()
        self.assertEqual(card["question"], "Change Planning for everybody?")
        fields = {each["label"]: each["value"] for each in card["approval"]["fields"]}
        self.assertEqual((fields["Was"], fields["When"]), ("Monday 21 December, 10:00 to 11:00", "Monday 21 December, 14:00 to 15:00"))
        self.assertIn("sam@example.com", card["approval"]["body"])
        self.assertTrue(card["paired"])
        self.assertEqual(self.tap(), "Planning is now Monday 21 December, 14:00 to 15:00.")
        self.assertEqual([wrote[:3] for wrote in self.google.wrote], [("PATCH", "m", "all")])

    def test_a_no_does_nothing(self):
        self.do("cancel", event=self.id("planning"))
        self.assertEqual(self.tap(1), "I left it as it was.")
        self.assertEqual(self.google.wrote, [])

    def test_a_yes_counts_only_for_what_the_card_said(self):
        self.do("cancel", event=self.id("planning"))
        self.google.events[MAIL][1]["attendees"].append({"email": "kim@example.com"})
        with self.assertRaises(questions.Refused):
            self.tap()
        self.assertEqual(self.google.wrote, [])

    def test_somebody_joined_since_the_copy_was_read(self):
        self.google.events[MAIL][0]["attendees"] = [{"email": MAIL, "self": True}, SAM]
        self.assertIn("A card", self.do("cancel", event=self.id("dentist")))
        self.assertEqual(self.google.wrote, [])

    def test_inviting_somebody_asks_and_says_who(self):
        self.assertIn("A card", self.do("create", title="Dinner", day="2026-12-20", time="19:00", people=["kim@example.com"]))
        self.assertIn("kim@example.com", self.card()["approval"]["body"])
        self.tap()
        self.assertEqual((self.google.wrote[-1][2], self.google.wrote[-1][3]["attendees"]), ("all", [{"email": "kim@example.com"}]))

    def test_an_invitation_is_answered_and_never_moved(self):
        event = self.id("review")
        self.assertIn("only they can change it", self.do("move", event=event, time="12:00"))
        self.do("answer", event=event, answer="maybe")
        self.tap()
        self.assertEqual([each["responseStatus"] for each in self.google.wrote[-1][3]["attendees"]], ["tentative", "accepted"])
        self.do("cancel", event=event)
        self.assertEqual(self.card()["question"], "Decline Review?")
        self.tap()
        self.assertEqual(self.google.wrote[-1][3]["attendees"][0]["responseStatus"], "declined")
        self.assertIn("Nothing by", self.do("find", words="review"))

    def test_the_hubs_own_token_cannot_say_the_yes(self):
        self.do("cancel", event=self.id("planning"))
        card = self.card()
        self.client.post(f"/v1/questions/{card['id']}/answer", json={"choices": [0]}, headers=HUB)
        self.assertEqual((questions.get(card["id"])["state"], self.google.wrote), ("pending", []))

    def test_the_card_is_one_a_short_yes_can_answer(self):
        self.do("cancel", event=self.id("planning"))
        self.assertEqual([each["id"] for each in answering.cards()], [self.card()["id"]])

    def test_the_same_wish_twice_is_one_card(self):
        for _ in range(2):
            self.do("cancel", event=self.id("planning"))
        self.assertEqual(len([each for each in questions.pending() if doing.own(each)]), 1)

    def test_a_service_that_is_away_keeps_the_card(self):
        self.do("cancel", event=self.id("planning"))
        self.google.status = httpx.Response(503)
        with self.assertRaises(questions.Problem):
            self.tap()


class TestOutlookWrites(Tools):
    def test_every_kind_of_change(self):
        self.graph.events["AAA=/1"] = [
            {"id": "a/1", "iCalUId": "a", "subject": "Dentist", "start": {"dateTime": "2026-12-19T12:00:00.0000000", "timeZone": "UTC"}, "end": {"dateTime": "2026-12-19T13:00:00.0000000", "timeZone": "UTC"}, "isOrganizer": True, "attendees": []},
            {"id": "b", "iCalUId": "b", "subject": "Planning", "start": {"dateTime": "2026-12-20T12:00:00.0000000", "timeZone": "UTC"}, "end": {"dateTime": "2026-12-20T13:00:00.0000000", "timeZone": "UTC"}, "isOrganizer": True,
             "attendees": [{"type": "required", "emailAddress": {"address": "sam@example.com"}}]}]
        self.signed("outlook")
        self.assertEqual(self.do("move", event=self.id("dentist"), time="15:00"), "Dentist is now Saturday 19 December, 15:00 to 16:00.")
        self.assertEqual(self.graph.wrote[-1], ("PATCH", "a/1", {"isAllDay": False, "start": {"dateTime": "2026-12-19T15:00:00", "timeZone": "Europe/Berlin"}, "end": {"dateTime": "2026-12-19T16:00:00", "timeZone": "Europe/Berlin"}}))
        self.do("create", title="Yoga", day="2026-12-21", time="18:00", repeats="two weeks")
        self.assertEqual(self.graph.wrote[-1][2]["recurrence"], {"pattern": {"type": "weekly", "interval": 2, "daysOfWeek": ["monday"], "firstDayOfWeek": "monday"},
                                                                 "range": {"type": "noEnd", "startDate": "2026-12-21", "recurrenceTimeZone": "Europe/Berlin"}})
        self.do("cancel", event=self.id("planning"))
        self.assertEqual(len(self.graph.wrote), 2)
        self.tap()
        self.assertEqual(self.graph.wrote[-1][:2], ("POST", "b/cancel"))


class TestCaldavWrites(Tools):
    REPEAT = ["UID:r", "DTSTART;TZID=Europe/Berlin:20261207T090000", "DTEND;TZID=Europe/Berlin:20261207T100000", "RRULE:FREQ=WEEKLY", "SUMMARY:Lecture", "X-OWN:kept", "BEGIN:VALARM", "TRIGGER:-PT10M", "DESCRIPTION:Alarm", "END:VALARM"]

    def setUp(self):
        super().setUp()
        self.path = self.dav.add("Home", ["UID:a", "DTSTART;TZID=Europe/Berlin:20261219T130000", "DTEND;TZID=Europe/Berlin:20261219T140000", "SUMMARY:Dentist"], self.REPEAT)
        self.caldav()

    def files(self):
        return list(self.dav.calendars[self.path]["files"].values())

    def when(self, words):
        return [line.partition(": ")[0][2:] for line in self.do("find", words=words, until="2027-01-05").split("\n") if line.startswith("- ")]

    def test_make_move_and_cancel(self):
        self.do("create", title="Lunch, long", day="2026-12-20", time="12:30", note="Bring\nthe papers; all")
        self.assertIn("SUMMARY:Lunch\\, long", self.files()[-1])
        self.assertIn("DTSTART:20261220T113000Z", self.files()[-1])
        self.do("move", event=self.id("dentist"), day="2026-12-22", time="10:00")
        self.assertIn("DTSTART;TZID=Europe/Berlin:20261222T100000", self.files()[0])
        self.assertIn("SEQUENCE:1", self.files()[0])
        self.do("cancel", event=self.id("dentist"))
        self.assertFalse([each for each in self.files() if "Dentist" in each])

    def test_one_of_a_repeat(self):
        self.assertEqual(self.when("lecture"), ["09:00 to 10:00"] * 3)
        self.do("move", event=self.id("lecture", until="2026-12-22"), time="11:00")
        self.assertEqual(self.when("lecture"), ["11:00 to 12:00", "09:00 to 10:00", "09:00 to 10:00"])
        self.do("move", event=self.id("lecture", until="2026-12-22"), title="Guest lecture")
        self.assertEqual(self.when("guest"), ["11:00 to 12:00"])
        self.do("cancel", event=self.id("guest"))
        self.assertEqual(self.when("lecture"), ["09:00 to 10:00"] * 2)
        self.assertEqual(self.files()[1].count("BEGIN:VEVENT"), 1)
        self.assertIn("X-OWN:kept", self.files()[1])
        self.assertIn("DESCRIPTION:Alarm", self.files()[1])

    def test_all_of_a_repeat_keep_their_exceptions(self):
        self.do("cancel", event=self.id("lecture", until="2026-12-22"))
        self.do("move", event=self.id("lecture", until="2026-12-29"), title="Late lecture")
        self.do("move", event=self.id("lecture", since="2027-01-01", until="2027-01-05"), which="all", time="14:00", minutes=90)
        self.assertEqual(self.when("lecture"), ["14:00 to 15:00", "14:00 to 15:30"])
        self.do("cancel", event=self.id("lecture", since="2027-01-01"), which="all")
        self.assertEqual(self.when("lecture"), [])

    def test_a_repeat_brings_its_zone(self):
        self.do("create", title="Football", day="2026-12-22", time="18:00", repeats="week")
        text = self.files()[-1]
        self.assertIn("BEGIN:VTIMEZONE", text)
        zone = ics.zones(ics.unfold(text))["Europe/Berlin"]
        for month in range(1, 13):
            for hour in (0, 1, 4, 12):
                at = dt.datetime(2027, month, 28, hour)
                self.assertEqual(at.replace(tzinfo=zone).utcoffset(), at.replace(tzinfo=BERLIN).utcoffset(), at)
        self.assertEqual(self.when("football"), ["18:00 to 19:00"] * 2)

    def test_a_change_there_meanwhile_is_not_overwritten(self):
        event = self.id("dentist")
        real = self.dav.file

        def file(request, files, path):
            answer = real(request, files, path)
            if request.method == "GET":
                self.dav.tags[path] = 7
            return answer

        self.dav.file = file
        with mock.patch.object(writing.Caldav, "fresh", lambda writer, account, calendar, event: event):
            self.assertIn("changed in the meantime", self.do("move", event=event, time="15:00"))

    def test_an_invitation_is_answered(self):
        self.dav.calendars[self.path]["files"][f"{self.path}i.ics"] = "\r\n".join(["BEGIN:VCALENDAR", "BEGIN:VEVENT", "UID:i", "DTSTART:20261223T100000Z", "SUMMARY:Review", "ORGANIZER;CN=Sam:mailto:sam@example.com",
                                                                                  "ATTENDEE;RSVP=TRUE;PARTSTAT=NEEDS-ACTION;CN=\"Alex; E\":mailto:alex@example.com", "END:VEVENT", "END:VCALENDAR"])
        accounts.look(store.accounts()[0]["id"])
        self.do("answer", event=self.id("review"), answer="yes")
        self.tap()
        self.assertIn("ATTENDEE;CN=\"Alex; E\";PARTSTAT=ACCEPTED:mailto:alex@example.com", self.files()[-1].replace("\r\n ", ""))

    def test_a_long_line_is_folded_by_bytes(self):
        text = icswrite.folded(["SUMMARY:" + "\u00e6\u00f8\u00e5" * 60])
        self.assertTrue(all(len(line.encode()) <= 75 for line in text.split("\r\n")))
        self.assertEqual(ics.unfold(text)[0], "SUMMARY:" + "\u00e6\u00f8\u00e5" * 60)

    def test_a_feed_cannot_be_written(self):
        self.ask("POST", kind="ics", address="https://calendar.example.org/private/basic.ics", name="Work")
        store.change_calendar(store.calendars()[0]["id"], shown=0)
        event = next(each for each in store.events("2026-12-19", "2026-12-19"))
        self.assertIn("only be read", self.do("cancel", event=doing.id_of(event["calendar"], event["key"])))


class TestConnector(Tools):
    CALENDAR = "claude.ai Google Calendar"

    def test_it_stays_until_google_is_signed_in_here(self):
        self.assertNotIn(self.CALENDAR, connectors.left_out())
        self.assertIn("mcp__claude_ai_Google_Calendar__list_events", packs.render("mail"))
        self.ask("POST", kind="ics", address="https://calendar.google.com/private/basic.ics")
        self.signed("outlook")
        self.assertNotIn(self.CALENDAR, connectors.left_out())
        account = self.signed()
        self.assertIn(self.CALENDAR, connectors.left_out())
        settings = json.loads(footprint.session_settings("main"))
        self.assertIn({"serverName": self.CALENDAR}, settings["deniedMcpServers"])
        self.assertTrue([each for each in settings["hooks"]["PreToolUse"] if each["matcher"] == "mcp__claude_ai_Google_Calendar__.*"])
        self.assertNotIn("Google_Calendar", packs.render("mail"))
        self.assertIn("mcp__claude_ai_Google_Drive__search_files", packs.render("mail"))
        store.change_account(account["id"], problem="signed_out")
        self.assertNotIn(self.CALENDAR, connectors.left_out())

    def test_a_part_that_cannot_tell_takes_nothing_away(self):
        with mock.patch.object(parts, "hooks", return_value=[mock.Mock(side_effect=RuntimeError("db gone"))]):
            self.assertEqual(connectors.left_out(), connectors.NEVER)

    def test_the_gate_of_gmail_is_as_it_was(self):
        self.assertIn("mcp__claude_ai_Gmail__.*", guards.hook_settings("main"))


if __name__ == "__main__":
    unittest.main()
