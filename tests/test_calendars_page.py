"""All of his calendars in one: the page, the Today row and the study panel show the same days (#465)."""

import datetime as dt
from unittest import mock

from hub import components, parts, upcoming
from hub.parts.calendar import panel, store
from hub.parts.study import calendar as study
from tests.test_calendars import BERLIN
from tests.test_calendars_signin import MAIL, SignIn, timed
from tests.test_calendars_tools import Clock

FRIDAY, SATURDAY = dt.date(2026, 12, 18), dt.date(2026, 12, 19)


class Page(SignIn):
    def setUp(self):
        super().setUp()
        for patch in (mock.patch("hub.parts.calendar.routes.dt.datetime", Clock), mock.patch.object(study, "today", return_value=FRIDAY)):
            patch.start()
            self.addCleanup(patch.stop)

    def agenda(self, days=3):
        return self.client.get(f"/v1/calendars/agenda?days={days}", headers=self.device).json()


class TestAgenda(Page):
    def test_his_calendars_and_his_exams_in_one(self):
        study.put_entry({"kind": "exam", "title": "Algebra", "day": "2026-12-19", "time": "09:00"})
        self.google.events[MAIL] += [
            timed("b", "Exam Algebra", "2026-12-19T09:00:00+01:00", "2026-12-19T11:00:00+01:00"),
            {"id": "c", "status": "confirmed", "summary": "Trip", "start": {"date": "2026-12-17"}, "end": {"date": "2026-12-20"}},
        ]
        self.signed()
        found = self.agenda()
        self.assertEqual(found["today"], "2026-12-18")
        self.assertEqual([(each["kind"], each["title"], each["at"], each["end"], each["source"]) for each in found["entries"]],
                         [("event", "Trip", "", "", MAIL), ("exam", "Algebra", "09:00", "", ""), ("event", "Dentist", "13:00", "14:00", MAIL)])
        self.assertEqual((found["entries"][0]["until"], found["entries"][2]["color"], found["entries"][2]["note"]), ("2026-12-19", "#9fe1e7", "Example Street 12"))

    def test_only_the_days_asked_for(self):
        self.signed()
        self.assertEqual(self.agenda(1)["entries"], [])
        self.assertEqual(self.client.get("/v1/calendars/agenda?days=400", headers=self.device).status_code, 422)
        self.assertEqual(self.client.get("/v1/calendars/agenda").status_code, 403)

    def test_a_calendar_he_turned_off_is_in_none_of_it(self):
        account = self.signed()
        calendar = next(each for each in store.calendars(account["id"]) if each["name"] == MAIL)
        self.ask("PATCH", f"/{account['id']}/{calendar['id']}", shown=False)
        self.assertEqual((self.agenda()["entries"], study.beside()), ([], []))


class TestTiles(Page):
    def at(self, clock):
        class Now(dt.datetime):
            @classmethod
            def now(cls, tz=None):
                return dt.datetime.fromisoformat(clock).replace(tzinfo=BERLIN)

        return mock.patch.object(panel.dt, "datetime", Now)

    def test_the_next_thing_is_the_tile(self):
        self.signed()
        for clock, said in (("2026-12-17T10:00", None), ("2026-12-18T10:00", ("Tomorrow: Dentist", "13:00")), ("2026-12-19T13:30", ("Dentist", "13:00")), ("2026-12-19T14:00", None)):
            with self.at(clock):
                found = panel.summary()
            self.assertEqual(found and (found["label"], found["value"]), said, clock)

    def test_the_list_says_the_day_and_from_when_to_when(self):
        self.signed()
        with self.at("2026-12-18T10:00"):
            rows = panel.panel("calendars")[0]["items"]
        self.assertEqual(rows, [{"title": "Dentist", "detail": f"Tomorrow {MAIL}", "trailing": "13:00 to 14:00"}])
        with self.at("2027-02-01T10:00"):
            self.assertEqual(panel.panel("calendars"), [])

    def test_something_over_several_days(self):
        self.google.events[MAIL].append(timed("c", "Conference", "2026-12-17T09:00:00+01:00", "2026-12-20T17:00:00+01:00"))
        self.signed()
        for clock, said, tile in (("2026-12-17T08:00", "09:00", "Conference"), ("2026-12-18T10:00", "All day", "Tomorrow: Dentist"), ("2026-12-20T10:00", "00:00 to 17:00", None)):
            with self.at(clock):
                self.assertEqual(panel.panel("calendars")[0]["items"][0]["trailing"], said, clock)
                self.assertEqual((panel.summary() or {}).get("label"), tile, clock)

    def test_a_full_week_does_not_push_an_exam_out(self):
        study.put_entry({"kind": "exam", "title": "Algebra", "day": "2027-01-05", "time": "09:00"})
        self.google.events[MAIL] += [timed(f"m{at}", f"Meeting {at}", f"2026-12-{19 + at % 5}T{10 + at // 5:02d}:00:00+01:00", f"2026-12-{19 + at % 5}T{10 + at // 5:02d}:30:00+01:00") for at in range(14)]
        self.google.page = 50
        self.signed()
        self.assertIn("Algebra", [each["title"] for each in study.panel("calendar")[1]["items"]])
        self.assertIn("Algebra", study.screen()["html"])

    def test_the_study_calendar_has_them_beside_his_own(self):
        study.put_entry({"kind": "exam", "title": "Algebra", "day": "2026-12-19", "time": "09:00"})
        self.signed()
        blocks = study.panel("calendar")
        self.assertEqual([(each["title"], each.get("source", ""), each["id"] > 0) for each in blocks[0]["entries"]], [("Algebra", "", True), ("Dentist", MAIL, False)])
        self.assertEqual([(each["title"], each["detail"]) for each in blocks[1]["items"]], [("Algebra", "Exam"), ("Dentist", MAIL)])


class TestDated(Page):
    def test_what_ended_or_is_yet_to_come_is_left_out_and_each_is_there_once(self):
        rows = [{"kind": "event", "title": "Old", "day": "2026-12-17"}, {"kind": "event", "title": "Later", "day": "2026-12-20"},
                {"kind": "event", "title": "Algebra exam", "day": "2026-12-19", "at": "09:00", "source": "Work"},
                {"kind": "exam", "title": "Algebra", "day": "2026-12-19", "at": "09:00"}, {"kind": "event", "title": "Trip", "day": "2026-12-10", "until": "2026-12-18"}]
        with mock.patch.object(parts, "hooks", lambda name: [lambda first, last: rows] if name == "calendar" else []):
            self.assertEqual([(each["title"], each["kind"]) for each in upcoming.dated(FRIDAY, SATURDAY)], [("Trip", "event"), ("Algebra", "exam")])


class TestScreen(Page):
    def test_nothing_of_how_a_page_is_shown_goes_out(self):
        self.assertNotIn("setup", components.screens([comp.id for comp in components.COMPONENTS])[0])
