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

ZONE = ZoneInfo("Europe/Berlin")
READ = [{"google": True, "whole": True, "late": []}]


def ts(day, hour, minute=0):
    return dt.datetime(2026, 12, day, hour, minute, tzinfo=ZONE).timestamp()


def utc(day, hour, minute=0):
    return dt.datetime(2026, 12, day, hour, minute, tzinfo=ZONE).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def reminder(text, day, hour, minute=0, recurrence="none", kind="remind", status="active"):
    return {"text": text, "next_due_utc": utc(day, hour, minute), "recurrence": recurrence, "kind": kind, "status": status}


NIGHT = ts(19, 2, 30)
ROWS = [
    reminder("Lights out. Finish the chapter.", 20, 2, 0, recurrence="daily"),
    reminder("Call the bank about the card. Have the papers ready.", 19, 8, 15),
    reminder("Wake up", 19, 11, 0, recurrence="daily"),
    reminder("Check the build and tell him", 19, 7, 0, kind="task"),
    reminder("Water the plants", 21, 9, 0),
]
def theirs(title, start=None, day="2026-12-19", until="", source="Home", repeats=False):
    return {"kind": "event", "title": title, "day": day, "until": until, "at": "", "starts": start, "source": source, "repeats": repeats, "unconfirmed": False}


OWN = [theirs("Dentist, Example Street 12", ts(19, 13)), theirs("Coffee with Alex Example", ts(19, 16)), theirs("Lecture", ts(19, 10), repeats=True),
       theirs("Holiday", day="2026-12-17", until="2026-12-23")]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db.init(str(Path(self.tmp.name) / "diablo.db"))
        upcoming._rows.forget()
        self.addCleanup(upcoming._rows.forget)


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
        self.assertEqual(found[0]["at"], dt.datetime(2026, 12, 19, 14, 0, tzinfo=ZONE))
        self.assertIsNone(found[1]["at"])
        self.assertEqual(found[1]["last"], dt.date(2026, 12, 20))
        self.assertEqual(len(found), 2)

    def test_his_own_calendars_give_one_offs_repeats_and_whole_days(self):
        found = upcoming.from_calendar(OWN)
        self.assertEqual([f["title"] for f in found], [each["title"] for each in OWN])
        self.assertEqual(found[2]["at"], dt.datetime(2026, 12, 19, 10, 0, tzinfo=ZONE))
        self.assertTrue(found[2]["once"] and found[2]["repeats"])
        self.assertEqual((found[3]["at"], found[3]["day"], found[3]["last"]), (None, dt.date(2026, 12, 17), dt.date(2026, 12, 23)))

    def test_the_first_read_comes_right_after_boot(self):
        with mock.patch.object(upcoming.time, "monotonic", return_value=5.0), \
                mock.patch.object(upcoming, "_read_rows", return_value=ROWS[:1]) as read:
            self.assertEqual(upcoming._reminder_rows(), ROWS[:1])
        self.assertEqual(read.call_count, 1)

    def test_reminders_are_read_once_until_one_is_written(self):
        with mock.patch.object(upcoming, "_read_rows", return_value=ROWS[:1]) as read:
            self.assertEqual(upcoming._reminder_rows(), ROWS[:1])
            self.assertEqual(upcoming._reminder_rows(), ROWS[:1])
            self.assertEqual(read.call_count, 1)
            read.return_value = ROWS[:2]
            upcoming.forget()
            self.assertEqual(upcoming._reminder_rows(), ROWS[:2])
        self.assertEqual(read.call_count, 2)

    def test_a_stale_read_happens_behind_the_turn(self):
        gate = threading.Event()

        def slow():
            gate.wait(5)
            return ROWS[:2]

        with mock.patch.object(upcoming, "_read_rows", return_value=ROWS[:1]):
            upcoming._reminder_rows()
        upcoming._rows.at = time.monotonic() - upcoming.ROWS_S - 1
        with mock.patch.object(upcoming, "_read_rows", side_effect=slow):
            self.assertEqual(upcoming._reminder_rows(), ROWS[:1])
            gate.set()
            for _ in range(200):
                if not upcoming._rows.busy:
                    break
                time.sleep(0.01)
        self.assertEqual(upcoming._reminder_rows(), ROWS[:2])

    def test_a_write_during_a_background_read_is_read_at_once(self):
        gate = threading.Event()

        def slow():
            gate.wait(5)
            return ROWS[:1]

        with mock.patch.object(upcoming, "_read_rows", return_value=ROWS[:1]):
            upcoming._reminder_rows()
        upcoming._rows.at = time.monotonic() - upcoming.ROWS_S - 1
        with mock.patch.object(upcoming, "_read_rows", side_effect=slow):
            upcoming._reminder_rows()
        upcoming.forget()
        with mock.patch.object(upcoming, "_read_rows", return_value=ROWS[:2]):
            self.assertEqual(upcoming._reminder_rows(), ROWS[:2])
            gate.set()
            time.sleep(0.05)
            self.assertEqual(upcoming._reminder_rows(), ROWS[:2])

    def test_a_failed_first_read_is_not_retried_on_every_turn(self):
        with mock.patch.object(upcoming, "_read_rows", return_value=None) as read:
            self.assertIsNone(upcoming._reminder_rows())
            self.assertIsNone(upcoming._reminder_rows())
        self.assertEqual(read.call_count, 1)

    def test_a_write_through_the_reminder_tool_forgets(self):
        from hub.parts.reminders import reminders

        with mock.patch.object(reminders, "run", return_value={"ok": True, "message": "done"}), \
                mock.patch.object(upcoming, "forget") as forget:
            reminders.call("cancel_reminder", {"id": 3})
            reminders.call("list_reminders", {})
        self.assertEqual(forget.call_count, 1)


class LineCase(Base):
    def note(self, now=NIGHT, rows=ROWS, entries=(), read=()):
        return upcoming.note(now, rows=rows, entries=list(entries), read=list(read))

    def test_the_morning_call_is_on_the_line_at_night(self):
        line = self.note()
        self.assertTrue(line.startswith("[upcoming in the next 24 h, local time: "), line)
        self.assertIn("today 08:15, in 5 h 45 min: Call the bank about the card. Have the papers ready. (reminder)", line)
        self.assertTrue(line.endswith("His Google Calendar is not read here.]"), line)

    def test_daily_routine_is_left_out_unless_it_is_next(self):
        line = self.note()
        self.assertNotIn("Wake up", line)
        self.assertNotIn("Lights out", line)
        late = self.note(now=ts(20, 1, 0))
        self.assertIn("today 02:00, in 1 h: Lights out. Finish the chapter. (reminder, repeating)", late)

    def test_tasks_and_things_past_the_window_are_left_out(self):
        line = self.note()
        self.assertNotIn("Check the build", line)
        self.assertNotIn("Water the plants", line)

    def test_the_calendar_and_google_join_in_time_order(self):
        line = self.note(entries=[{"kind": "exam", "title": "Algorithms", "day": "2026-12-19", "at": "14:00", "until": ""}, *OWN],
                         read=READ)
        order = [line.index(word) for word in ("Call the bank", "Lecture", "Dentist", "exam: Algorithms", "Coffee", "Holiday")]
        self.assertEqual(order, sorted(order))
        self.assertIn("today 10:00, in 7 h 30 min: Lecture (Home, repeating)", line)
        self.assertIn("today all day until 2026-12-23: Holiday (Home)", line)
        self.assertNotIn("not read", line)

    def test_tomorrow_is_named(self):
        line = self.note(now=ts(18, 22, 0))
        self.assertIn("tomorrow 08:15, in 10 h 15 min: Call the bank", line)

    def test_nothing_planned_says_so(self):
        self.assertEqual(self.note(rows=[], read=READ), "[upcoming in the next 24 h, local time: nothing planned.]")

    def test_an_unread_source_is_never_a_free_morning(self):
        with mock.patch.object(upcoming, "_reminder_rows", return_value=None):
            line = upcoming.note(NIGHT, entries=[], read=READ)
        self.assertEqual(line, "[upcoming in the next 24 h, local time: nothing found. His reminders could not be read.]")
        with mock.patch.object(upcoming, "_calendar_rows", side_effect=RuntimeError("db gone")):
            line = upcoming.note(NIGHT, rows=[], read=READ)
        self.assertIn("His calendar could not be read.", line)
        self.assertIn("Not every event of his calendars is listed.", self.note(read=[{"google": True, "whole": False, "late": []}]))

    def test_the_line_stays_short(self):
        many = [reminder(f"Thing number {n} " + "x" * 200, 19, 3 + n) for n in range(10)]
        line = self.note(rows=many)
        self.assertEqual(line.count("(reminder)"), upcoming.MOST)
        self.assertLess(len(line), 900)

    def test_off_gives_no_line(self):
        settings.set_setting("upcoming.enabled", "off")
        self.addCleanup(settings.set_setting, "upcoming.enabled", "on")
        self.assertEqual(self.note(), "")

    def test_a_broken_source_never_breaks_the_turn(self):
        with mock.patch.object(upcoming, "_reminder_rows", side_effect=RuntimeError("store down")):
            line = upcoming.note(NIGHT, entries=[], read=READ)
        self.assertIn("nothing found", line)


class SleepCase(Base):
    def words(self, now=NIGHT, rows=ROWS, entries=(), read=READ):
        return upcoming.sleep_words(now, rows=rows, entries=list(entries), read=read)

    def test_the_morning_call_and_the_sleep_it_leaves(self):
        self.assertEqual(self.words(), "You have under 6 hours of sleep left before 08:15 this morning: Call the bank about the card.")
        self.assertEqual(self.words(now=ts(19, 3, 15)), "You have about 5 hours of sleep left before 08:15 this morning: Call the bank about the card.")
        self.assertEqual(self.words(now=ts(18, 22, 10)),
                         "You have about 10 hours of sleep left before 08:15 tomorrow: Call the bank about the card.")

    def test_an_afternoon_plan_is_today(self):
        rows = [reminder("Exam", 19, 13, 0)]
        self.assertEqual(self.words(now=ts(19, 2, 0), rows=rows), "You have about 11 hours of sleep left before 13:00 today: Exam.")

    def test_a_repeating_event_is_a_plan(self):
        self.assertEqual(self.words(rows=[], entries=OWN),
                         "You have about 7 and a half hours of sleep left before 10:00 this morning: Lecture.")

    def test_a_routine_reminder_is_never_the_plan(self):
        self.assertEqual(self.words(now=ts(19, 10, 0)), "")

    def test_too_far_off_is_no_plan(self):
        self.assertEqual(self.words(now=ts(18, 20, 0)), "")

    def test_unknown_is_not_free(self):
        self.assertIsNone(self.words(rows=[], read=[{"google": True, "whole": False, "late": []}]))
        self.assertIsNone(self.words(rows=[], read=[{"google": True, "whole": True, "late": ["Home"]}]))
        with mock.patch.object(upcoming, "_reminder_rows", return_value=None):
            self.assertIsNone(upcoming.sleep_words(NIGHT, entries=[], read=READ))
        with mock.patch.object(upcoming, "_calendar_rows", side_effect=RuntimeError("db gone")):
            self.assertIsNone(upcoming.sleep_words(NIGHT, rows=[], read=READ))
        self.assertEqual(self.words(rows=[], read=[]), "")

    def test_spans(self):
        self.assertEqual(upcoming.span_words(30 * 60), "under an hour")
        self.assertEqual(upcoming.span_words(50 * 60), "under an hour")
        self.assertEqual(upcoming.span_words(4.8 * 3600), "under 5 hours")
        self.assertEqual(upcoming.span_words(5.5 * 3600), "about 5 and a half hours")
        self.assertEqual(upcoming.span_words(1.1 * 3600), "about an hour")
        self.assertEqual(upcoming.span_words(1.5 * 3600), "about an hour and a half")
        self.assertEqual(upcoming.span_words(1.8 * 3600), "under 2 hours")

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
