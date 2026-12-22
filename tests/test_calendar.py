import datetime
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from hub import charter, db, devices, duty, events, lockguard, mcp_server, modules, packs, sections, server, toolcall, tools
from hub.parts.study import studyplan
from hub.parts.desktop import screentools
from hub.parts.study import calendar
from hub.parts.study import store as studystore

TOKEN = "test-token"
HEADERS = {"X-Diablo-Token": TOKEN}
TODAY = datetime.date(2030, 10, 1)

COURSES = [
    {"code": "X100", "name": "Basket Weaving", "ects": 10, "runs": ["autumn"], "state": "passed", "grade": "10"},
    {"code": "X110", "name": "Knots", "ects": 5, "runs": ["spring"], "state": "failed", "grade": "00"},
    {"code": "X200", "name": "Kite Design", "ects": 10, "runs": ["autumn", "january"], "term": "autumn 2030", "state": "enrolled"},
    {"code": "X210", "name": "Lantern Lab", "ects": 5, "runs": ["january"], "term": "January 2031", "unconfirmed": True},
    {"code": "X300", "name": "River Maps", "ects": 7.5, "runs": ["spring"], "term": "spring 2031"},
    {"code": "X400", "name": "Cloud Reading", "ects": 5, "runs": ["spring"]},
    {"code": "X500", "name": "Pottery", "ects": 5, "optional": True},
]


class CalendarCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        clock = mock.patch.object(calendar, "today", return_value=TODAY)
        clock.start()
        self.addCleanup(clock.stop)

    def call(self, tool, /, **arguments):
        return toolcall.run(tool, arguments)

    def plan(self, variant=None):
        return studyplan.read(variant)[2]

    def totals(self, variant=None):
        return studyplan.totals(self.plan(variant))

    def fill(self):
        self.call("study_degree", degree="BSc Applied Whimsy", total=60)
        out = self.call("study_course", courses=COURSES)
        self.assertNotIn("not done", out)


class CourseRulesTest(CalendarCase):
    def setUp(self):
        super().setUp()
        self.fill()

    def course(self, key):
        return self.plan()["courses"][key]

    def test_part_of_a_name_finds_a_course_and_leaves_its_name(self):
        self.call("study_course", courses=[{"name": "kite", "term": "January 2031"}])
        self.assertEqual((self.course("x200")["name"], self.course("x200")["period"]), ("Kite Design", "january"))

    def test_a_new_course_whose_name_another_one_holds_is_added(self):
        self.call("study_course", courses=[{"name": "River", "ects": 5}])
        self.assertEqual(self.course("x300")["ects"], 7.5)
        self.assertEqual(self.course("river")["ects"], 5)

    def test_a_re_exam_in_the_same_term_is_a_new_try(self):
        self.call("study_course", courses=[{"code": "X200", "grade": "00"}])
        self.call("study_course", courses=[{"code": "X200", "term": "January 2031"}])
        course = self.course("x200")
        self.assertEqual((course["state"], course["tries"]), ("planned", [{"term": "2030-autumn", "period": "", "grade": "00"}]))

    def test_a_retake_told_with_its_grade_keeps_the_old_try(self):
        self.call("study_course", courses=[{"code": "X200", "grade": "00"}])
        self.call("study_course", courses=[{"code": "X200", "term": "autumn 2031", "grade": "7"}])
        course = self.course("x200")
        self.assertEqual((course["state"], course["grade"], len(course["tries"])), ("passed", "7", 1))

    def test_a_zero_and_a_missed_exam_are_failures(self):
        for grade in ("0", "00", "-3", "absent", "no show", "ikke mødt"):
            self.call("study_course", courses=[{"code": "X200", "grade": grade}])
            self.assertEqual(self.course("x200")["state"], "failed", grade)

    def test_a_code_of_only_signs_is_no_code(self):
        self.call("study_course", courses=[{"code": "?", "name": "Sundials", "ects": 5}])
        self.assertEqual(self.course("sundials")["code"], "")


class PlacesTest(unittest.TestCase):
    def test_a_season_and_a_year_name_a_term_and_its_short_period(self):
        for said, want in (("autumn 2030", ("2030-autumn", "")), ("F31", ("2031-spring", "")), ("2031-spring", ("2031-spring", "")),
                           ("January 2031", ("2030-autumn", "january")), ("jun 2031", ("2031-spring", "june")), ("efterår 2030", ("2030-autumn", ""))):
            self.assertEqual(studyplan.place_of(said), want, said)
        for bad in ("2030", "autumn", "winter 2030", "", "autumn 1800"):
            with self.assertRaises(studyplan.PlanError):
                studyplan.place_of(bad)

    def test_terms_follow_each_other_and_hold_january_and_june(self):
        self.assertEqual(studyplan.next_term("2030-autumn"), "2031-spring")
        self.assertEqual(studyplan.next_term("2031-spring"), "2031-autumn")
        self.assertEqual(studyplan.term_span("2030-autumn"), (datetime.date(2030, 8, 1), datetime.date(2031, 1, 31)))
        self.assertEqual(sorted(["2031-autumn", "2031-spring", "2030-autumn"], key=studyplan.term_rank), ["2030-autumn", "2031-spring", "2031-autumn"])


class StoreTest(CalendarCase):
    def test_the_plan_outlives_a_reopen_of_the_database(self):
        self.fill()
        before = self.plan()
        db.init(db.path())
        self.assertEqual(self.plan(), before)
        self.assertEqual(before["terms"], ["2030-autumn", "2031-spring"])

    def test_totals_are_computed_from_the_courses(self):
        self.fill()
        self.assertEqual(self.totals(), {
            "passed": 10, "enrolled": 10, "planned": 12.5, "unplaced": 10, "failed": 5, "optional": 5, "unconfirmed": 5,
            "total": 60, "expected": 32.5, "short": 27.5, "left": 17.5})

    def test_changing_a_course_keeps_what_was_not_said(self):
        self.fill()
        self.call("study_course", courses=[{"code": "x300", "term": "spring 2032"}])
        course = self.plan()["courses"]["x300"]
        self.assertEqual((course["name"], course["ects"], course["state"], course["term"]), ("River Maps", 7.5, "planned", "2032-spring"))
        self.call("study_course", courses=[{"name": "river maps", "term": "none"}])
        course = self.plan()["courses"]["x300"]
        self.assertEqual((course["state"], course["term"]), ("unplaced", ""))

    def test_a_result_follows_the_grade_and_keeps_the_term(self):
        self.fill()
        self.call("study_course", courses=[{"code": "X200", "grade": "7"}, {"code": "X210", "grade": "-3"}])
        courses = self.plan()["courses"]
        self.assertEqual((courses["x200"]["state"], courses["x200"]["grade"], courses["x200"]["term"]), ("passed", "7", "2030-autumn"))
        self.assertEqual((courses["x210"]["state"], courses["x210"]["term"], courses["x210"]["period"]), ("failed", "2030-autumn", "january"))
        self.assertEqual(self.totals()["unplaced"], 15)

    def test_a_retake_keeps_the_failed_try(self):
        self.fill()
        self.call("study_course", courses=[{"code": "X200", "grade": "00"}])
        self.call("study_course", courses=[{"code": "X200", "term": "autumn 2031"}])
        course = self.plan()["courses"]["x200"]
        self.assertEqual((course["state"], course["grade"], course["term"]), ("planned", "", "2031-autumn"))
        self.assertEqual(course["tries"], [{"term": "2030-autumn", "period": "", "grade": "00"}])
        self.assertIn("failed before in Autumn 2030 with 00", self.call("study_plan"))

    def test_a_result_can_be_taken_back(self):
        self.fill()
        self.call("study_course", courses=[{"code": "X200", "grade": "00"}])
        self.call("study_course", courses=[{"code": "X200", "state": "enrolled"}])
        course = self.plan()["courses"]["x200"]
        self.assertEqual((course["state"], course["grade"], course["term"], course["tries"]), ("enrolled", "", "2030-autumn", []))

    def test_one_bad_course_stores_none_of_the_batch(self):
        self.fill()
        before = self.plan()
        for bad in ({"code": "X999"}, {"code": "X999", "name": "Ghost"}, {"code": "X400", "state": "lost"}, {"code": "X400", "state": "planned"},
                    {"code": "X400", "term": "someday"}, {"code": "X400", "state": "passed", "grade": "00"}, {"code": "X400", "runs": ["winter"]},
                    {"code": "X400", "ects": "many"}, "X400"):
            out = self.call("study_course", courses=[{"code": "X300", "term": "none"}, bad])
            self.assertTrue(out.startswith("not done"), (bad, out))
            self.assertEqual(self.plan(), before)

    def test_a_name_that_could_be_several_is_asked_about(self):
        self.call("study_course", courses=[{"code": "A1", "name": "Weaving one", "ects": 5}, {"code": "A2", "name": "Weaving two", "ects": 5}])
        self.assertIn("could be", self.call("study_remove", course="weaving"))
        self.assertIn("removed A1", self.call("study_remove", course="a1"))

    def test_terms_are_added_in_a_row_and_only_empty_ones_go(self):
        self.assertIn("name the first one", self.call("study_term", action="add"))
        self.fill()
        self.assertIn("Autumn 2031, Spring 2032", self.call("study_term", action="add", count=2))
        self.assertIn("still holds X300", self.call("study_term", action="remove", term="spring 2031"))
        self.assertIn("removed Spring 2032", self.call("study_term", action="remove", term="spring 2032"))
        self.assertEqual(self.plan()["terms"], ["2030-autumn", "2031-spring", "2031-autumn"])

    def test_two_writers_at_once_lose_nothing(self):
        self.fill()
        def add(n):
            for i in range(5):
                self.call("study_course", courses=[{"code": f"W{n}{i}", "name": f"Writer {n} {i}", "ects": 1}])
        threads = [threading.Thread(target=add, args=(n,)) for n in range(4)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(len(self.plan()["courses"]), len(COURSES) + 20)


class SeasonTest(CalendarCase):
    def test_a_course_in_a_season_it_does_not_run_in_is_warned_about(self):
        self.fill()
        self.assertEqual(studyplan.warnings(self.plan()), [])
        out = self.call("study_course", courses=[{"code": "X300", "term": "autumn 2031"}])
        self.assertIn("Warning: X300 River Maps sits in Autumn 2031 but runs in spring", out)
        self.assertIn("Warning:", self.call("study_plan"))

    def test_the_short_period_counts_on_its_own(self):
        self.fill()
        self.call("study_course", courses=[{"code": "X400", "term": "June 2031"}, {"code": "X210", "term": "autumn 2030"}])
        self.assertEqual(studyplan.warnings(self.plan()), ["X400 Cloud Reading sits in June of Spring 2031 but runs in spring"])

    def test_unknown_seasons_and_passed_courses_are_left_alone(self):
        self.call("study_course", courses=[{"name": "Mystery", "ects": 5, "term": "autumn 2030"},
                                           {"code": "S1", "name": "Spring thing", "ects": 5, "runs": ["spring"], "term": "autumn 2029", "state": "passed"}])
        self.assertEqual(studyplan.warnings(self.plan()), [])


class VariantTest(CalendarCase):
    def setUp(self):
        super().setUp()
        self.fill()
        self.real = self.plan()
        self.call("study_variant", action="start", name="Extra year")

    def test_a_what_if_never_touches_the_real_plan(self):
        self.call("study_term", action="add", count=2, variant="extra year")
        out = self.call("study_course", courses=[{"code": "X300", "term": "spring 2032"}, {"code": "Z1", "name": "Juggling", "ects": 5}], variant="Extra year")
        self.assertIn("the real plan is unchanged", out)
        self.call("study_remove", course="X400", variant="Extra year")
        self.call("study_degree", total=90, variant="Extra year")
        self.assertEqual(self.plan(), self.real)
        what_if = self.plan("Extra year")
        self.assertEqual(what_if["terms"], ["2030-autumn", "2031-spring", "2031-autumn", "2032-spring"])
        self.assertEqual((what_if["courses"]["x300"]["term"], what_if["total"]), ("2032-spring", 90))
        self.assertIn("z1", what_if["courses"])
        self.assertNotIn("x400", what_if["courses"])
        self.assertIn("a what-if, not the real plan", self.call("study_plan", variant="Extra year"))
        self.assertIn("What-ifs: Extra year", self.call("study_plan"))

    def test_the_real_plans_changes_and_results_show_in_every_what_if(self):
        self.call("study_course", courses=[{"code": "X300", "term": "spring 2032"}, {"code": "X200", "term": "autumn 2031"}], variant="Extra year")
        self.call("study_course", courses=[{"code": "X200", "grade": "12"}, {"code": "X300", "note": "bring boots"}, {"code": "X400", "term": "spring 2031"}])
        courses = self.plan("Extra year")["courses"]
        self.assertEqual((courses["x200"]["state"], courses["x200"]["grade"], courses["x200"]["term"]), ("passed", "12", "2030-autumn"))
        self.assertEqual((courses["x300"]["term"], courses["x300"]["note"]), ("2032-spring", "bring boots"))
        self.assertEqual(courses["x400"]["term"], "2031-spring")

    def test_a_planned_retake_in_a_what_if_outlives_the_real_failure(self):
        self.call("study_course", courses=[{"code": "X200", "term": "autumn 2031"}], variant="Extra year")
        self.call("study_course", courses=[{"code": "X210", "note": "x", "term": "autumn 2030"}], variant="Extra year")
        self.call("study_course", courses=[{"code": "X200", "grade": "00"}, {"code": "X210", "grade": "00"}])
        courses = self.plan("Extra year")["courses"]
        self.assertEqual((courses["x200"]["state"], courses["x200"]["term"]), ("planned", "2031-autumn"))
        self.assertEqual(courses["x210"]["state"], "failed")

    def test_adopting_needs_his_word_and_keeps_the_old_plan_and_the_other_what_ifs(self):
        self.call("study_course", courses=[{"code": "X300", "term": "spring 2032"}], variant="Extra year")
        self.call("study_variant", action="start", name="Lighter")
        self.call("study_course", courses=[{"code": "X400", "term": "spring 2031"}], variant="Lighter")
        wanted, other = self.plan("Extra year"), self.plan("Lighter")
        self.assertIn("ask him first", self.call("study_variant", action="adopt", name="Extra year"))
        self.assertEqual(self.plan(), self.real)
        self.assertIn("is the real plan now", self.call("study_variant", action="adopt", name="Extra year", confirmed=True))
        self.assertEqual(self.plan(), wanted)
        self.assertEqual(self.plan("Before Extra year"), self.real)
        self.assertEqual(self.plan("Lighter"), other)
        self.assertEqual([row["name"] for row in studyplan.every()], ["Real plan", "Lighter", "Before Extra year"])

    def test_names_start_from_another_one_and_dropping(self):
        self.call("study_course", courses=[{"code": "X300", "term": "spring 2032"}], variant="Extra year")
        self.assertIn("already a what-if", self.call("study_variant", action="start", name="extra  year"))
        self.assertIn("name of its own", self.call("study_variant", action="start", name="real plan"))
        self.call("study_variant", action="start", name="Two extra years", **{"from": "Extra year"})
        self.assertEqual(self.plan("Two extra years"), self.plan("Extra year"))
        self.assertIn("no what-if called Nope", self.call("study_plan", variant="Nope"))
        self.assertIn("never dropped", self.call("study_variant", action="drop", name="real plan"))
        self.assertIn("Dropped", self.call("study_variant", action="drop", name="Two extra years"))
        self.assertEqual(self.plan(), self.real)

    def test_a_what_if_about_a_result_already_in_keeps_its_own_answer(self):
        self.call("study_course", courses=[{"code": "X100", "term": "autumn 2031", "state": "planned"}], variant="Extra year")
        self.assertEqual(self.plan("Extra year")["courses"]["x100"]["state"], "planned")
        self.assertEqual(self.plan()["courses"]["x100"]["state"], "passed")

    def test_a_real_result_that_comes_later_wins_in_the_what_if(self):
        self.call("study_course", courses=[{"code": "X200", "term": "autumn 2031"}], variant="Extra year")
        self.call("study_course", courses=[{"code": "X200", "grade": "7"}])
        self.assertEqual(self.plan("Extra year")["courses"]["x200"]["state"], "passed")

    def test_a_re_exam_in_the_same_term_outlives_the_real_failure(self):
        self.call("study_course", courses=[{"code": "X200", "term": "January 2031"}], variant="Extra year")
        self.call("study_course", courses=[{"code": "X200", "grade": "00"}])
        course = self.plan("Extra year")["courses"]["x200"]
        self.assertEqual((course["state"], course["period"]), ("planned", "january"))

    def test_a_course_added_to_both_plans_still_reads(self):
        new = {"code": "X600", "name": "Sundials", "ects": 5, "term": "autumn 2031"}
        self.call("study_course", courses=[new], variant="Extra year")
        self.call("study_course", courses=[{**new, "state": "passed", "grade": "7"}])
        self.assertEqual(self.plan("Extra year")["courses"]["x600"]["state"], "passed")

    def test_a_what_if_is_only_found_by_its_whole_name(self):
        self.assertIn("no what-if called Extra;", self.call("study_variant", action="drop", name="Extra"))
        self.assertIn("no what-if called", self.call("study_variant", action="adopt", name="year", confirmed=True))
        self.assertEqual(self.plan(), self.real)

    def test_after_adopting_the_adopted_row_is_gone(self):
        old = studyplan.every()[1]["id"]
        self.call("study_variant", action="adopt", name="Extra year", confirmed=True)
        self.assertNotIn(old, [row["id"] for row in studyplan.every()])

    def test_a_write_to_an_unknown_what_if_is_refused(self):
        self.assertIn("no what-if called", self.call("study_course", courses=[{"code": "X300", "term": "none"}], variant="typo"))
        self.assertEqual(self.plan(), self.real)


class EntriesTest(CalendarCase):
    def test_an_exam_takes_its_course(self):
        self.fill()
        out = self.call("calendar_add", course="X200", day="2030-12-10", time="9:00")
        self.assertIn("2030-12-10 09:00 Exam: Kite Design", out)
        entry = studystore.calendar_entries()[0]
        self.assertEqual((entry["kind"], entry["ref"], entry["at"]), ("exam", "x200", "09:00"))
        self.call("calendar_add", id=entry["id"], day="2030-12-12", unconfirmed=True)
        changed = studystore.calendar_entry(entry["id"])
        self.assertEqual((changed["day"], changed["title"], changed["unconfirmed"]), ("2030-12-12", "Kite Design", True))
        self.assertIn("2030-12-12", self.call("study_plan"))

    def test_the_list_starts_today_and_a_span_counts_until_its_last_day(self):
        self.call("calendar_add", title="Past", day="2030-09-01")
        self.call("calendar_add", title="Trip", day="2030-09-28", until="2030-10-03")
        self.call("calendar_add", title="Essay", day="2030-11-01", kind="deadline")
        out = self.call("calendar_list")
        self.assertNotIn("Past", out)
        self.assertLess(out.index("Trip"), out.index("Essay"))
        self.assertNotIn("Trip", self.call("calendar_list", kind="deadline"))
        self.assertIn("Past", self.call("calendar_list", **{"from": "2030-08-01", "to": "2030-09-15"}))

    def test_bad_entries_are_refused(self):
        for bad in ({"title": "x"}, {"day": "2030-11-01"}, {"title": "x", "day": "soon"}, {"title": "x", "day": "2030-11-01", "time": "25:00"},
                    {"title": "x", "day": "2030-11-01", "time": "9:00 PM"},
                    {"title": "x", "day": "2030-11-01", "until": "2030-10-01"}, {"title": "x", "day": "2030-11-01", "kind": "party"},
                    {"course": "nothing", "day": "2030-11-01"}, {"id": 99, "day": "2030-11-01"}):
            self.assertTrue(self.call("calendar_add", **bad).startswith("not done"), bad)
        self.assertEqual(studystore.calendar_entries(), [])
        self.assertIn("no calendar entry", self.call("calendar_remove", id=4))

    def test_removing(self):
        self.call("calendar_add", title="Essay", day="2030-11-01")
        self.assertIn("Removed", self.call("calendar_remove", id=studystore.calendar_entries()[0]["id"]))
        self.assertEqual(studystore.calendar_entries(), [])


class PanelTest(CalendarCase):
    def setUp(self):
        super().setUp()
        patches = [mock.patch.object(target, "get_config", return_value={"hub_token": TOKEN}) for target in (server, devices)]
        for patch in (*patches, mock.patch.object(duty, "get_config", return_value={})):
            patch.start()
            self.addCleanup(patch.stop)
        self.client = TestClient(server.app)

    def test_the_panel_carries_every_plan_and_the_dates(self):
        self.fill()
        self.call("study_variant", action="start", name="Extra year")
        self.call("calendar_add", course="X200", day="2030-12-10")
        got = self.client.get("/v1/sections/calendar/panel", headers=HEADERS)
        self.assertEqual(got.status_code, 200, got.text)
        block = got.json()["objects"][0]
        self.assertEqual((block["kind"], block["today"], len(block["entries"])), ("calendar", "2030-10-01", 1))
        plans = block["study"]["plans"]
        self.assertEqual([(p["name"], p["real"]) for p in plans], [("Real plan", True), ("Extra year", False)])
        real = plans[0]
        self.assertEqual([(t["name"], t["number"], t["now"], t["ects"]) for t in real["terms"]], [("Autumn 2030", 1, True, 15), ("Spring 2031", 2, False, 7.5)])
        self.assertEqual([c["code"] for c in real["loose"]], ["X100"])
        self.assertEqual([c["code"] for c in real["owed"]], ["X110", "X400"])
        self.assertEqual([c["code"] for c in real["optional"]], ["X500"])
        self.assertEqual(real["totals"]["short"], 27.5)
        self.assertEqual({o["kind"] for o in got.json()["objects"][1:]}, {"list"})

    def test_an_empty_calendar_still_has_its_block(self):
        block = calendar.panel({})[0]
        self.assertEqual((block["entries"], block["study"]["plans"]), ([], []))
        self.assertIn("no study plan yet", self.call("study_plan"))

    def test_writing_refreshes_the_panel_and_reading_does_not(self):
        with mock.patch.object(events, "publish") as publish:
            self.call("study_plan")
            publish.assert_not_called()
            self.call("study_degree", degree="BSc Applied Whimsy", total=60)
            publish.assert_called_once()

    def test_its_tools_are_known_and_wait_for_an_unlocked_desk(self):
        names = {tool["name"] for tool in calendar.TOOLS}
        self.assertEqual({name for name in names if tools.refreshes(name) == "calendar"}, names - {"study_plan", "calendar_list"})
        listed = {tool["name"] for tool in mcp_server.tools()}
        self.assertTrue(names | {"calendar_show"} <= listed)
        self.assertFalse([name for name in names | {"calendar_show"} if lockguard.allowed(name)])
        for name in names | {"calendar_show"}:
            self.assertTrue(tools.get(name).label)
        self.assertIn("study_plan", charter.PACKED["study"])
        self.assertEqual(set(packs.house_tools("study")), {f"mcp__diablo__{name}" for name in names | {"calendar_show"}})
        self.assertEqual(sections.default_panels("calendar"), ["calendar"])


class ScreenTest(CalendarCase):
    def test_the_desktop_page_is_whole_escaped_and_loads_nothing(self):
        self.fill()
        self.call("study_course", courses=[{"code": "X600", "name": "<script>alert(1)</script>", "ects": 5, "term": "spring 2031"}])
        self.call("calendar_add", course="X200", day="2030-12-10", time="09:00")
        card = calendar.screen()
        self.assertEqual((card["title"], card["size"]), ("BSc Applied Whimsy", "large"))
        for text in ("Autumn 2030", "Kite Design exam", "grade 10", "10 Dec 09:00", "Still to place", "22.5 short", "Lantern Lab ?"):
            self.assertIn(text, card["html"])
        self.assertNotIn("<script", card["html"])
        self.assertNotIn("http", card["html"])

    def test_the_tool_opens_it_and_says_why_not(self):
        with mock.patch.object(screentools, "screen_call", return_value=(None, {"item": 7})) as post:
            self.assertIn("calendar is empty", screentools.calendar_show({}))
            post.assert_not_called()
            self.fill()
            self.call("study_variant", action="start", name="Extra year")
            self.assertIn("#7", screentools.calendar_show({"variant": "extra year"}))
            self.assertIn("What-if: Extra year", post.call_args[0][1]["html"])
            self.assertIn("no what-if", screentools.calendar_show({"variant": "typo"}))


if __name__ == "__main__":
    unittest.main()
