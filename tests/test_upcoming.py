import asyncio
import datetime as dt
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import brains, db, personas, settings, upcoming

CPH = ZoneInfo("Europe/Copenhagen")


def ts(day, hour, minute=0):
    return dt.datetime(2026, 12, day, hour, minute, tzinfo=CPH).timestamp()


def utc(day, hour, minute=0):
    return dt.datetime(2026, 12, day, hour, minute, tzinfo=CPH).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def reminder(text, day, hour, minute=0, recurrence="none", kind="remind", status="active"):
    return {"text": text, "next_due_utc": utc(day, hour, minute), "recurrence": recurrence, "kind": kind, "status": status}


NIGHT = ts(19, 3, 44)
ROWS = [
    reminder("Lights out. Finish the chapter.", 20, 3, 15, recurrence="daily"),
    reminder("Call the bank about the card. Have the papers ready.", 19, 9, 45),
    reminder("Wake up", 19, 11, 0, recurrence="daily"),
    reminder("Check the build and tell him", 19, 8, 0, kind="task"),
    reminder("Water the plants", 21, 9, 0),
]
ICS = "\r\n".join([
    "BEGIN:VCALENDAR",
    "BEGIN:VEVENT",
    "DTSTART;TZID=Europe/Copenhagen:20261219T130000",
    "SUMMARY:Dentist\\, Example Street 12",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "DTSTART:20261219T150000Z",
    "SUMMARY:Coffee with Alex Exa",
    " mple",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "DTSTART;TZID=Europe/Copenhagen:20261219T080000",
    "RRULE:FREQ=WEEKLY",
    "SUMMARY:Weekly standup",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "DTSTART;TZID=Europe/Copenhagen:20261219T100000",
    "STATUS:CANCELLED",
    "SUMMARY:Cancelled lunch",
    "END:VEVENT",
    "BEGIN:VEVENT",
    "DTSTART;VALUE=DATE:20261219",
    "SUMMARY:Holiday",
    "END:VEVENT",
    "END:VCALENDAR",
])


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))


class SourcesCase(Base):
    def test_reminders_keep_one_offs_and_mark_repeats_and_leave_tasks_out(self):
        found = upcoming.from_reminders(ROWS + [reminder("Gone", 19, 9, 0, status="cancelled"), {"text": "no time"}])
        self.assertEqual([f["title"] for f in found],
                         ["Lights out. Finish the chapter.", "Call the bank about the card. Have the papers ready.",
                          "Wake up", "Water the plants"])
        self.assertEqual([f["once"] for f in found], [False, True, False, True])

    def test_calendar_entries_timed_and_all_day(self):
        found = upcoming.from_calendar([
            {"kind": "exam", "title": "Algorithms", "day": "2026-12-19", "at": "14:00", "until": ""},
            {"kind": "deadline", "title": "Report", "day": "2026-12-18", "at": "", "until": "2026-12-20"},
            {"kind": "event", "title": "Bad", "day": "soon", "at": "", "until": ""},
        ])
        self.assertEqual(found[0]["title"], "exam: Algorithms")
        self.assertEqual(found[0]["at"], dt.datetime(2026, 12, 19, 14, 0, tzinfo=CPH))
        self.assertIsNone(found[1]["at"])
        self.assertEqual(found[1]["last"], dt.date(2026, 12, 20))
        self.assertEqual(len(found), 2)

    def test_the_feed_keeps_one_off_events_only(self):
        found = upcoming.from_ics(ICS)
        self.assertEqual([f["title"] for f in found], ["Dentist, Example Street 12", "Coffee with Alex Example", "Holiday"])
        self.assertEqual(found[0]["at"], dt.datetime(2026, 12, 19, 13, 0, tzinfo=CPH))
        self.assertEqual(found[1]["at"].astimezone(CPH).hour, 16)
        self.assertIsNone(found[2]["at"])

    def fresh(self):
        for cached in (upcoming._feed, upcoming._rows):
            cached.forget()
            self.addCleanup(cached.forget)

    def test_the_feed_is_read_once_then_refreshed_behind(self):
        self.fresh()
        with mock.patch.dict("os.environ", {upcoming.FEED_KEY: "https://calendar.example.com/private.ics"}), \
                mock.patch.object(upcoming, "fetch", return_value=upcoming.from_ics(ICS)) as fetch:
            self.assertEqual(len(upcoming.from_google()), 3)
            self.assertEqual(len(upcoming.from_google()), 3)
        self.assertEqual(fetch.call_count, 1)

    def test_no_feed_is_no_google(self):
        with mock.patch.dict("os.environ", {upcoming.FEED_KEY: ""}):
            self.assertIsNone(upcoming.from_google())

    def test_a_failed_feed_is_no_google(self):
        self.fresh()
        with mock.patch.dict("os.environ", {upcoming.FEED_KEY: "https://calendar.example.com/private.ics"}), \
                mock.patch.object(upcoming, "fetch", side_effect=OSError("down")):
            self.assertIsNone(upcoming.from_google())

    def test_reminders_are_read_once_until_one_is_written(self):
        self.fresh()
        with mock.patch.object(upcoming, "_read_rows", return_value=ROWS[:1]) as read:
            self.assertEqual(upcoming._reminder_rows(), ROWS[:1])
            self.assertEqual(upcoming._reminder_rows(), ROWS[:1])
            self.assertEqual(read.call_count, 1)
            read.return_value = ROWS[:2]
            upcoming.forget()
            self.assertEqual(upcoming._reminder_rows(), ROWS[:2])
        self.assertEqual(read.call_count, 2)

    def test_a_stale_read_happens_behind_the_turn(self):
        self.fresh()
        gate = threading.Event()

        def slow():
            gate.wait(5)
            return ROWS[:2]

        with mock.patch.object(upcoming, "_read_rows", return_value=ROWS[:1]):
            upcoming._reminder_rows()
        upcoming._rows.at = 0.0
        with mock.patch.object(upcoming, "_read_rows", side_effect=slow):
            self.assertEqual(upcoming._reminder_rows(), ROWS[:1])
            gate.set()
            for _ in range(100):
                if not upcoming._rows.busy:
                    break
                time.sleep(0.01)
        self.assertEqual(upcoming._reminder_rows(), ROWS[:2])

    def test_a_write_through_the_reminder_tool_forgets(self):
        from hub.modules import reminders

        with mock.patch.object(reminders, "run", return_value={"ok": True, "message": "done"}), \
                mock.patch.object(upcoming, "forget") as forget:
            reminders.call("cancel_reminder", {"id": 3})
            reminders.call("list_reminders", {})
        self.assertEqual(forget.call_count, 1)


class LineCase(Base):
    def note(self, now=NIGHT, rows=ROWS, entries=(), google=None):
        return upcoming.note(now, rows=rows, entries=list(entries), google=google)

    def test_the_call_at_a_quarter_to_ten_is_on_the_line_at_night(self):
        line = self.note()
        self.assertTrue(line.startswith("[upcoming in the next 24 h, Copenhagen time: "), line)
        self.assertIn("today 09:45, in 6 h 1 min: Call the bank about the card. Have the papers ready. (reminder)", line)
        self.assertTrue(line.endswith("His Google Calendar is not read here.]"), line)

    def test_daily_routine_is_left_out_unless_it_is_next(self):
        line = self.note()
        self.assertNotIn("Wake up", line)
        self.assertNotIn("Lights out", line)
        late = self.note(now=ts(20, 2, 0))
        self.assertIn("today 03:15, in 1 h 15 min: Lights out. Finish the chapter. (reminder, repeating)", late)

    def test_tasks_and_things_past_the_window_are_left_out(self):
        line = self.note()
        self.assertNotIn("Check the build", line)
        self.assertNotIn("Water the plants", line)

    def test_the_calendar_and_google_join_in_time_order(self):
        line = self.note(entries=[{"kind": "exam", "title": "Algorithms", "day": "2026-12-19", "at": "14:00", "until": ""}],
                         google=upcoming.from_ics(ICS))
        order = [line.index(word) for word in ("Call the bank", "Dentist", "exam: Algorithms", "Coffee", "Holiday")]
        self.assertEqual(order, sorted(order))
        self.assertIn("today all day: Holiday (google)", line)
        self.assertNotIn("Weekly standup", line)
        self.assertNotIn("Cancelled", line)
        self.assertNotIn("not read here", line)

    def test_tomorrow_is_named(self):
        line = self.note(now=ts(18, 22, 0))
        self.assertIn("tomorrow 09:45, in 11 h 45 min: Call the bank", line)

    def test_nothing_planned_says_so(self):
        self.assertEqual(self.note(rows=[], google=[]), "[upcoming in the next 24 h, Copenhagen time: nothing planned.]")

    def test_the_line_stays_short(self):
        many = [reminder(f"Thing number {n} " + "x" * 200, 19, 5 + n) for n in range(10)]
        line = self.note(rows=many)
        self.assertEqual(line.count("(reminder)"), upcoming.MOST)
        self.assertLess(len(line), 900)

    def test_off_gives_no_line(self):
        settings.set_setting("upcoming.enabled", "off")
        self.addCleanup(settings.set_setting, "upcoming.enabled", "on")
        self.assertEqual(self.note(), "")

    def test_a_broken_source_never_breaks_the_turn(self):
        with mock.patch.object(upcoming, "_reminder_rows", side_effect=RuntimeError("store down")):
            line = upcoming.note(NIGHT, entries=[], google=[])
        self.assertIn("nothing planned", line)


class SleepCase(Base):
    def words(self, now=NIGHT, rows=ROWS):
        return upcoming.sleep_words(now, rows=rows, entries=[], google=[])

    def test_the_morning_call_and_the_sleep_it_leaves(self):
        self.assertEqual(self.words(), "You have about 6 hours of sleep left before 09:45 this morning: Call the bank about the card.")
        self.assertEqual(self.words(now=ts(19, 5, 0)), "You have under 5 hours of sleep left before 09:45 this morning: Call the bank about the card.")
        self.assertEqual(self.words(now=ts(18, 23, 40)),
                         "You have about 10 hours of sleep left before 09:45 tomorrow: Call the bank about the card.")

    def test_an_afternoon_plan_is_today(self):
        rows = [reminder("Exam", 19, 13, 0)]
        self.assertEqual(self.words(now=ts(19, 2, 0), rows=rows), "You have about 11 hours of sleep left before 13:00 today: Exam.")

    def test_a_routine_reminder_is_never_the_plan(self):
        self.assertEqual(self.words(now=ts(19, 10, 0)), "")

    def test_too_far_off_is_no_plan(self):
        self.assertEqual(self.words(now=ts(18, 20, 0)), "")

    def test_spans(self):
        self.assertEqual(upcoming.span_words(30 * 60), "under an hour")
        self.assertEqual(upcoming.span_words(4.8 * 3600), "under 5 hours")
        self.assertEqual(upcoming.span_words(5.5 * 3600), "about 5 and a half hours")
        self.assertEqual(upcoming.span_words(1.1 * 3600), "about an hour")

    def test_what_counts_as_sleep(self):
        for text in ("Lights out. Finish the chapter.", "Bedtime", "Go to bed", "Time to sleep"):
            self.assertTrue(upcoming.about_sleep(text), text)
        for text in ("Change the bed sheets", "Take the creatine", "Call the bank"):
            self.assertFalse(upcoming.about_sleep(text), text)


class BracketCase(Base):
    def test_every_turn_of_his_carries_the_line_for_both_personas(self):
        soon = dt.datetime.fromtimestamp(time.time() + 3 * 3600, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows = [{"text": "Phone call with the clinic", "next_due_utc": soon, "recurrence": "none", "kind": "remind"}]
        db.set_setting("brain.backend", "api")
        seen = []

        async def run_api(conv, text, origin, **kwargs):
            seen.append(text)
            return brains.Turn(backend="api", text="Noted.")

        with mock.patch.object(brains, "run_api", new=run_api), \
                mock.patch.object(upcoming, "_reminder_rows", return_value=rows), \
                mock.patch.object(upcoming, "from_google", return_value=None), \
                mock.patch("hub.lockguard.screen", return_value="unlocked"):
            asyncio.run(brains.ask(brains.MAIN, "can I stay up a bit longer", origin="telegram"))
            asyncio.run(brains.ask(brains.MAIN, "can I stay up a bit longer", origin="telegram", persona=personas.MILIM))
            asyncio.run(brains.ask(brains.MAIN, "a job finished", origin="t3 watcher", machine=True))
        self.assertEqual(len(seen), 3)
        for text in seen[:2]:
            self.assertIn("[upcoming in the next 24 h", text)
            self.assertIn("Phone call with the clinic (reminder)", text)
        self.assertNotIn("[upcoming", seen[2])


if __name__ == "__main__":
    unittest.main()
