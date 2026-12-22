"""What his calendars tell of: a new event, a changed one, one that starts soon (#465)."""

import asyncio
import datetime as dt
import time
import unittest
from unittest import mock

import httpx

from hub import happened
from hub.parts.calendar import accounts, news, store, telling
from tests.test_calendars import BERLIN
from tests.test_calendars_signin import MAIL, timed
from tests.test_calendars_tools import SAM, TODAY, Tools

SAMS = {"organizer": {"email": "sam@example.com", "displayName": "Sam"}, "attendees": [{"email": MAIL, "self": True, "responseStatus": "accepted"}, SAM]}


class News(Tools):
    def setUp(self):
        super().setUp()
        news.forget()
        telling._soon.clear()
        self.heard, self.wanted, self.takes = [], True, True

        async def tell(event):
            self.heard.append(event)
            return self.takes

        begun, clock = time.time(), time.time
        for patch in (mock.patch.object(time, "time", lambda: TODAY.timestamp() + clock() - begun), mock.patch.object(happened, "tell", tell), mock.patch.object(happened, "waited_for", lambda kind: self.wanted)):
            patch.start()
            self.addCleanup(patch.stop)
        self.signed()
        self.mine = self.google.events[MAIL]

    def read(self):
        """The next round: what the calendars tell of now."""
        self.heard.clear()
        accounts.look(store.accounts()[0]["id"])
        asyncio.run(telling.news_out())
        return [(each.kind.partition(".")[2], each.fields.get("change", ""), each.title) for each in self.heard]

    def add(self, key="m", title="Planning", day="2026-12-21", start="10:00", end="11:00", **more):
        self.mine.append(timed(key, title, f"{day}T{start}:00+01:00", f"{day}T{end}:00+01:00", **more))
        return self.mine[-1]


class TestChanges(News):
    def test_the_first_read_is_no_news(self):
        self.assertEqual(self.read(), [])

    def test_a_new_one_says_who_and_when(self):
        self.add(location="Room 4", description="Bring the plan", **SAMS)
        self.assertEqual(self.read(), [("new", "", "Planning")])
        event = self.heard[0]
        self.assertEqual((event.fields["who"], event.fields["calendar"], event.proven), ("Sam", MAIL, False))
        for each in ("When: Monday 21 December, 10:00 to 11:00", "Where: Room 4", "With: Sam", "Bring the plan"):
            self.assertIn(each, event.text)
        self.assertEqual(self.read(), [])

    def test_moved_called_off_and_changed(self):
        event = self.add(**SAMS)
        self.read()
        event["start"]["dateTime"], event["end"]["dateTime"] = "2026-12-21T14:00:00+01:00", "2026-12-21T15:00:00+01:00"
        self.assertEqual(self.read(), [("changed", "moved", "Planning")])
        self.assertIn("It was: Monday 21 December, 10:00 to 11:00", self.heard[0].text)
        event["summary"] = "Planning, short"
        self.assertEqual(self.read(), [("changed", "other", "Planning, short")])
        self.mine.remove(event)
        self.assertEqual(self.read(), [("changed", "cancelled", "Planning, short")])

    def test_a_repeat_is_one_piece_of_news(self):
        for at, day in enumerate(("2026-12-21", "2026-12-28", "2027-01-04")):
            self.add(key=f"r_{at}", title="Lecture", day=day, recurringEventId="r")
        self.assertEqual(self.read(), [("new", "", "Lecture")])
        for each in self.mine[1:]:
            each["location"] = "Hall 2"
        self.assertEqual(self.read(), [("changed", "other", "Lecture")])
        del self.mine[1:]
        self.assertEqual(self.read(), [("changed", "cancelled", "Lecture")])

    def test_what_is_over_and_what_only_came_into_the_window_is_none(self):
        late = (dt.datetime.now(BERLIN).date() + dt.timedelta(days=accounts.AHEAD_DAYS)).isoformat()
        self.add(day=(dt.datetime.now(BERLIN).date() - dt.timedelta(days=3)).isoformat())
        with mock.patch.object(news, "found", wraps=news.found) as found:
            self.assertEqual(self.read(), [])
            self.assertEqual(found.call_args.args[2], late)
        far = (dt.date.fromisoformat(late) + dt.timedelta(days=1)).isoformat()
        self.add(key="far", title="Yearly", day=far)
        with mock.patch.object(accounts, "window", lambda: (dt.date(2026, 11, 1), dt.date.fromisoformat(far))):
            self.assertEqual(self.read(), [])

    def test_a_read_that_fails_or_ends_early_is_none(self):
        self.add(**SAMS)
        self.google.status = httpx.Response(503)
        self.assertEqual(self.read(), [])
        self.google.status = None
        self.assertEqual(self.read(), [("new", "", "Planning")])
        calendar = store.calendars()[0]
        self.assertFalse(store.replace(calendar["id"], [], False)["whole"])

    def test_what_diablo_did_is_none(self):
        self.do("create", title="Lunch", day="2026-12-20", time="12:30")
        self.do("move", event=self.id("dentist"), day="2026-12-23", time="10:00")
        self.do("cancel", event=self.id("lunch"))
        self.assertEqual(self.read(), [])
        self.add(**SAMS)
        self.assertEqual(self.read(), [("new", "", "Planning")])

    def test_what_he_said_yes_to_on_a_card_is_none(self):
        self.do("create", title="Dinner", day="2026-12-20", time="19:00", people=["kim@example.com"])
        self.tap()
        self.assertEqual(self.read(), [])

    def test_what_was_not_taken_in_is_told_again(self):
        self.add(**SAMS)
        self.takes = False
        self.assertEqual(self.read(), [("new", "", "Planning")])
        first = self.heard[0].key
        self.takes = True
        self.assertEqual(self.read(), [("new", "", "Planning")])
        self.assertEqual(self.heard[0].key, first)
        self.assertEqual(self.read(), [])

    def test_nothing_is_told_that_nobody_waits_for(self):
        self.wanted = False
        self.add(**SAMS)
        self.assertEqual(self.read(), [])
        self.wanted = True
        self.assertEqual(self.read(), [])

    def test_the_same_event_in_two_calendars_is_one(self):
        event = {**store.events("2026-12-19", "2026-12-19")[0], "uid": "same"}
        one, two = (telling.event({"change": change, "event": {**event, "key": key, "in": name}, "was": None, "at": 1.0}).key for change, key, name in (("new", "a", "Home"), ("new", "b", "Work")))
        self.assertEqual(one, two)


class TestSoon(News):
    def soon(self, at):
        self.heard.clear()
        asyncio.run(telling.soon_out(dt.datetime.fromisoformat(at).timestamp()))
        return [each.title for each in self.heard]

    def test_once_a_quarter_of_an_hour_before(self):
        self.add(key="day", title="Holiday", start="00:00", end="01:00")
        self.mine[-1].update(start={"date": "2026-12-19"}, end={"date": "2026-12-20"})
        self.read()
        self.assertEqual(self.soon("2026-12-19T12:44:00+01:00"), [])
        self.takes = False
        self.assertEqual(self.soon("2026-12-19T12:45:00+01:00"), ["Dentist"])
        self.takes = True
        self.assertEqual(self.soon("2026-12-19T12:46:00+01:00"), ["Dentist"])
        self.assertIn("Where: Example Street 12", self.heard[0].text)
        self.assertEqual(self.soon("2026-12-19T12:47:00+01:00"), [])
        self.assertEqual(self.soon("2026-12-19T13:00:00+01:00"), [])

    def test_a_failure_in_one_does_not_stop_the_other(self):
        self.add(day="2026-12-21")
        accounts.look(store.accounts()[0]["id"])
        with mock.patch.object(telling, "soon_out", side_effect=RuntimeError("no")):
            asyncio.run(telling.round())
        self.assertEqual([each.kind for each in self.heard], ["calendar.new"])


class TestDeclared(unittest.TestCase):
    def test_each_kind_and_its_fields(self):
        from hub.parts.calendar.triggers import DECLARED

        self.assertEqual([each.kind for each in DECLARED], ["calendar.new", "calendar.changed", "calendar.soon"])
        self.assertTrue(all(each.who in {field.name for field in each.fields} and not each.own for each in DECLARED))
        options = {value for field in DECLARED[1].fields if field.name == "change" for value, _ in field.options}
        self.assertEqual(options, {news.MOVED, news.CANCELLED, news.OTHER})


if __name__ == "__main__":
    unittest.main()
