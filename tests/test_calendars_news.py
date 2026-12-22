"""What his calendars tell of: a new event, a changed one, one that starts soon (#465)."""

import asyncio
import datetime as dt
import time
import unittest
from unittest import mock

import httpx

from hub import happened
from hub.parts.calendar import accounts, news, shape, store, telling
from tests import test_orders
from tests.test_calendars import BERLIN
from tests.test_calendars_signin import MAIL, timed
from tests.test_calendars_tools import SAM, TODAY, Tools

SAMS = {"organizer": {"email": "sam@example.com", "displayName": "Sam"}, "attendees": [{"email": MAIL, "self": True, "responseStatus": "accepted"}, SAM]}


class News(Tools):
    def setUp(self):
        super().setUp()
        news.forget()
        telling._soon.clear()
        telling._last.clear()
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
        self.assertEqual((event.fields["who"], event.fields["calendar"], event.proven), ("sam@example.com", MAIL, False))
        for each in ("When: Monday 21 December, 10:00 to 11:00", "Where: Room 4", "Created by: Sam <sam@example.com>", "With: Sam <sam@example.com>", "Bring the plan"):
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

    def test_the_link_to_its_online_meeting_in_the_note_is_none(self):
        event = self.add(description="Bring the plan", **SAMS)
        self.read()
        event["hangoutLink"] = "https://meet.google.com/abc-defg-hij"
        self.assertEqual(self.read(), [])
        event["description"] = "Bring nothing"
        self.assertEqual(self.read(), [("changed", "other", "Planning")])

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

    def test_what_others_do_after_him_is_told(self):
        event = self.add(**SAMS)
        for at, day in enumerate(("2026-12-22", "2026-12-29", "2027-01-05")):
            self.add(key=f"r_{at}", title="Standup", day=day, recurringEventId="r")
        self.read()
        self.do("answer", event=self.id("planning"), answer="maybe")
        self.tap(card=self.card())
        self.do("move", event=self.id("standup", until="2026-12-23"), time="12:00")
        self.assertEqual(self.read(), [])
        event["start"]["dateTime"], event["end"]["dateTime"] = "2026-12-22T14:00:00+01:00", "2026-12-22T15:00:00+01:00"
        self.mine[-1]["location"] = "Hall 2"
        self.assertEqual(self.read(), [("changed", "moved", "Planning"), ("changed", "other", "Standup")])
        self.assertIn("only this one of a repeat", self.heard[1].text)

    def test_what_kept_him_from_writing_is_told(self):
        event = self.add(etag='"1"')
        self.read()
        real = self.google.writes

        def writes(request, calendar, key, asked):
            if request.method == "PATCH":
                event.update(etag='"2"', location="Room 9")
            return real(request, calendar, key, asked)

        with mock.patch.object(self.google, "writes", writes):
            self.assertIn("Not done", self.do("move", event=self.id("planning"), time="15:00"))
        self.assertEqual(self.read(), [("changed", "other", "Planning")])

    def test_a_repeat_he_makes_that_began_today_is_none(self):
        def writes(request, calendar, key, asked):
            for at, day in enumerate(("2026-12-18", "2026-12-25")):
                self.add(key=f"w_{at}", title="Water plants", day=day, start="08:00", end="09:00", recurringEventId="w")
            return httpx.Response(200, json={"id": "w"})

        with mock.patch.object(self.google, "writes", writes), mock.patch.object(accounts, "refresh", return_value=False):
            self.do("create", title="Water plants", day="2026-12-18", time="08:00", repeats="week")
        self.assertEqual(self.read(), [])

    def test_a_long_note_that_was_cut_for_its_link_is_none(self):
        link = "https://teams.microsoft.com/meet/123456789"
        for note, same in (("n" * 3000, True), ("n " * 1975, True), ("n " * 2250, True), ("", True)):
            had = note[:shape.NOTE_CHARS].strip()
            self.assertEqual(news._way_added(had, shape.with_way(note, "", link)), same)
        self.assertFalse(news._way_added("Bring the numbers", f"Bring\n\n{link}"))

    def test_new_ids_on_each_read_are_none(self):
        dentist = self.row("a", "Dentist")
        many = {f"a{at}": {**dentist, "key": f"a{at}", "uid": f"a{at}", "title": f"Class {at}"} for at in range(3000)}
        for turn in range(3):
            self.mine[:] = [timed(f"{turn}-{at}", f"Class {at}", f"2026-12-2{at}T10:00:00+01:00", f"2026-12-2{at}T11:00:00+01:00") for at in range(3)]
            telling._last.clear()
            said = self.read()
        self.assertEqual(said, [])
        begun = time.perf_counter()
        self.assertEqual(news.found(many, {f"b{at}": {**each, "key": f"b{at}", "uid": f"b{at}"} for at, each in enumerate(many.values())}, "2028-01-01", "2026-12-18", 0), [])
        self.assertLess(time.perf_counter() - begun, 2)

    def row(self, key, title, **more):
        return {**store.events("2026-12-19", "2026-12-19")[0], "key": key, "uid": key, "title": title, **more}

    def test_one_he_said_no_to_hides_no_other(self):
        rows = [self.row(f"r{at}", "Standup", uid="r", series="r", day=f"2026-12-2{at}", last=f"2026-12-2{at}", start=2e9 + at, answer="no" if at == 0 else "yes") for at in range(3)]
        now = {each["key"]: each for each in rows}
        self.assertEqual([(each["change"], each["event"]["key"]) for each in news.found({}, now, "2028-01-01", "2026-12-18", 0)], [("new", "r1")])
        moved = {key: {**each, "end": 3e9} for key, each in now.items()}
        self.assertEqual([(each["change"], each["event"]["key"], each["one"]) for each in news.found(now, moved, "2028-01-01", "2026-12-18", 0)], [("moved", "r1", False)])

    def test_one_that_cannot_be_read_keeps_no_other_quiet(self):
        event, calendar = self.row("a", "Dentist"), store.calendars()[0]

        def said(had, now, was_whole, whole):
            news.forget()
            news.seen(calendar, {"before": TODAY.timestamp(), "whole": whole, "was_whole": was_whole, "had": had, "now": now}, 400)
            return [item["change"] for item in news.taken()]

        self.assertEqual(said({}, {"a": event}, False, False), ["new"])
        self.assertEqual(said({"a": event}, {}, False, False), [])
        self.assertEqual(said({"a": event}, {}, True, False) + said({}, {"a": event}, False, True), [])

    def item(self, change, calendar="Home", at=1.0, was=None, **more):
        return {"change": change, "event": {**self.row("a", "Planning", uid="p"), "in": calendar, **more}, "was": was, "at": at, "one": False}

    def test_from_one_calendar_to_another_is_a_move(self):
        gone, came = self.item("cancelled"), self.item("new", "Work")
        self.assertEqual(telling.together([gone, came]), [])
        later = self.item("new", "Work", start=2e9, day="2026-12-24")
        self.assertEqual([(each["change"], each["was"]["in"]) for each in telling.together([gone, later])], [("moved", "Home")])
        self.assertEqual([each["change"] for each in telling.together([gone])], ["cancelled"])
        dentist = self.item("cancelled", uid="a@google.com")
        self.assertEqual(telling.together([dentist]), [])

    def tells(self, *items):
        self.heard.clear()
        news.back(list(items))
        asyncio.run(telling.news_out())
        return [each.fields.get("change") for each in self.heard], [each.key for each in self.heard]

    def test_the_same_change_in_two_calendars_is_told_once_and_again_after_another(self):
        there, back = self.item("moved", start=2e9), self.item("moved", start=2.1e9, at=2.0)
        said, keys = self.tells(there, {**there, "event": {**there["event"], "in": "Work", "uid": "", "series": "x"}}, back, {**there, "at": 3.0})
        self.assertEqual((said, len(set(keys))), (["moved"] * 3, 3))

    def test_who_made_it_is_an_address_or_not_known(self):
        host = {"name": "Sam", "mail": "sam@example.org"}
        for each, by in (({"host": host, "his": False}, "Sam <sam@example.org>"), ({"host": {"name": "", "mail": MAIL}, "his": True, "maker": host}, "Sam <sam@example.org>"),
                         ({"host": {"name": "", "mail": MAIL}, "his": True}, ""), ({"host": None, "his": True}, "not known")):
            self.assertEqual(telling.maker(each), by)
        for each, by in (({"host": host, "his": False}, "sam@example.org"), ({"host": {"name": "", "mail": MAIL}, "his": True}, ""), ({"host": None, "his": True}, "not known"),
                         ({"host": {"name": "sam@example.org", "mail": ""}, "his": False}, "not known")):
            self.assertEqual(telling.address(each), by)

    def test_one_switched_on_again_starts_over(self):
        calendar = store.calendars()[0]
        store.change_calendar(calendar["id"], shown=0)
        self.add(**SAMS)
        store.change_calendar(calendar["id"], shown=1)
        self.assertEqual(self.read(), [])

    def test_a_read_over_midnight_reached_no_further_than_when_it_began(self):
        calendar = store.calendars()[0]
        store.replace(calendar["id"], [], True, 5.0)
        self.assertEqual(store.calendars()[0]["synced"], 5.0)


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


class TestOrder(test_orders.Case):
    """A standing order of his on what a calendar tells."""

    def moved(self, mail):
        start = dt.datetime(2026, 12, 21, 10, tzinfo=BERLIN)
        was, now = (dict(shape.event(key="m", title="Planning", start=at, end=at + dt.timedelta(hours=1), host=shape.person("Sam", mail), his=False), **{"in": "Work"})
                    for at in (start, start + dt.timedelta(hours=4)))
        return telling.event({"change": news.MOVED, "event": now, "was": was, "at": time.time()})

    def test_one_on_who_and_what_changed_starts(self):
        self.order(kind="calendar.changed", filters={"who": "sam@example.com", "change": "moved"})
        self.assertTrue(happened.waited_for("calendar.changed"))
        self.assertFalse(happened.waited_for("calendar.new"))
        self.tell(self.moved("sam@example.org"))
        self.assertEqual(self.runs(), [])
        self.tell(self.moved("sam@example.com"))
        self.assertEqual([run["state"] for run in self.runs()], ["done"])
        self.assertIn("It was: Monday 21 December, 10:00 to 11:00", self.prompts[0])


class TestDeclared(unittest.TestCase):
    def test_each_kind_and_its_fields(self):
        from hub.parts.calendar.triggers import DECLARED

        self.assertEqual([each.kind for each in DECLARED], ["calendar.new", "calendar.changed", "calendar.soon"])
        self.assertTrue(all(each.who in {field.name for field in each.fields} and not each.own for each in DECLARED))
        options = {value for field in DECLARED[1].fields if field.name == "change" for value, _ in field.options}
        self.assertEqual(options, {news.MOVED, news.CANCELLED, news.OTHER})


if __name__ == "__main__":
    unittest.main()
