import datetime as dt
import sys
import unittest
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hub.parts.reminders import moments

ZONE = ZoneInfo("Europe/Copenhagen")
MEETING = "Meeting with Alex and Robin at 13:00 at the office, in 30 minutes. Bring your notes."


def at(day, hour, minute=0):
    return dt.datetime(2026, 9, day, hour, minute, tzinfo=ZONE).timestamp()


def stale(text, due):
    end = moments.stale_at(text, due, ZONE)
    return end and moments.local(end, ZONE).strftime("%d %H:%M")


def after(text, due):
    found = moments.follow_up(text, due, ZONE)
    return found and (found[0], moments.local(found[1], ZONE).strftime("%d %H:%M"))


class SameFileCase(unittest.TestCase):
    def test_the_hub_and_the_reminder_service_read_words_the_same_way(self):
        self.assertEqual((ROOT / "hub" / "parts" / "reminders" / "moments.py").read_text(), (ROOT / "reminders" / "diablo_reminders" / "moments.py").read_text())


class StaleCase(unittest.TestCase):
    def test_a_moment_ends(self):
        noon = at(21, 12)
        cases = (
            (MEETING, at(21, 12, 30), "21 13:00"),
            ("Good morning. It's 11:30, time to get up. The meeting with Alex is at 13:00, so you have an hour and a half.", at(21, 11, 30), "21 12:00"),
            ("Good morning! It's 11:00, time to get up. Open the curtains.", at(21, 11), "21 11:30"),
            ("Get up!", at(21, 15), "21 15:30"),
            ("Half an hour until you start getting ready for bed at 1:30.", at(21, 1), "21 01:30"),
            ("Fifteen minutes until bedtime prep. Save your work.", at(21, 1, 15), "21 01:30"),
            ("Lights out. Finish the chapter, so you wake fresh by 11:00.", at(21, 2), "21 02:30"),
            ("Time to wind down. Bed by midnight gives you 8 hours before the 08:00 wake-up.", at(20, 23, 30), "21 00:00"),
            ("Get ready to go.", noon, "21 12:30"),
            ("Get ready for the party at 20:00.", at(21, 19), "21 20:00"),
            ("Call the library now: 555 0100, open 12:00 to 13:00 today.", noon, "21 13:00"),
            ("Call the dentist before 4 pm.", noon, "21 16:00"),
            ("Pick up the parcel by 18.", noon, "21 18:00"),
            ("Be at the station at 5.", noon, "21 17:00"),
            ("Take the pizza out in 10 minutes.", noon, "21 12:10"),
            ("Dentist tomorrow at 9.", at(21, 20), "22 09:00"),
            ("Buy tickets for the concert on Friday at 20:00.", noon, "25 20:00"),
            ("Dentist on Friday. Be there at 09:45.", noon, "25 09:45"),
            ("The exam is on 14 January at 09:00.", noon, "14 09:00"),
            ("Pack tonight, the bus goes tomorrow at 09:50.", at(21, 22, 30), "22 04:00"),
            ("Drink some water this morning.", at(21, 9), "21 12:00"),
        )
        for text, due, end in cases:
            with self.subTest(text=text):
                self.assertEqual(stale(text, due), end)

    def test_a_chore_does_not(self):
        for text in ("Water the plants.", "Hop time, sir. Two or three minutes this first week, and stop once it aches.",
                     "Time for your language practice.", "Time to take your creatine.", "Call the bank now.",
                     "Weigh one, and tell me how many you ate on Monday, so I can correct Monday's protein.",
                     "Good morning! Water the plants.", "Time to get up, and ring Alex Example about the boat.",
                     "Good morning! It's 12:00, time to get up. Open the curtains, then text Alex about the trip.",
                     "Call the bank, they are open after 14:00.", "Take 5 g with water at 5 km pace."):
            with self.subTest(text=text):
                self.assertIsNone(stale(text, at(21, 12)))

    def test_what_is_only_said_beside_the_task_ends_nothing(self):
        for text in ("Wash the sheets before you go to bed.", "Set an alarm to get up early.", "Get the slides ready for the talk.",
                     "Read about waking up without coffee."):
            with self.subTest(text=text):
                self.assertIsNone(stale(text, at(21, 15)))

    def test_a_chore_at_the_hour_it_names_stays_and_loses_the_hour(self):
        for hour, minute in ((8, 0), (7, 55)):
            due = at(21, hour, minute)
            self.assertIsNone(stale("Take your medicine at 08:00.", due))
            self.assertEqual(moments.now_words("Take your medicine at 08:00.", due, at(21, 11), ZONE), "Take your medicine.")
        for text in ("The bus leaves at 08:00.", "Meet Alex at 08:00.", "Be at the station at 08:00.", "Meeting with Alex at 08:00."):
            with self.subTest(text=text):
                self.assertIsNotNone(stale(text, at(21, 8)))

    def test_a_second_deadline_outlives_the_first(self):
        text = "Dentist at 14:00, and pick up the parcel before 18:00."
        self.assertEqual(stale(text, at(21, 13)), "21 18:00")
        self.assertEqual(moments.now_words(text, at(21, 13), at(21, 13, 30), ZONE), text)
        self.assertEqual(moments.now_words(text, at(21, 13), at(21, 15), ZONE), "pick up the parcel before 18:00.")

    def test_a_twelve_hour_time_is_the_next_one(self):
        for text, due, end in (("Meeting with Alex at 2:30.", at(21, 14), "21 14:30"), ("Lights out at 1:30.", at(21, 1), "21 01:30"),
                               ("Meeting with Alex at 02:30.", at(21, 14), "22 02:30"), ("Meeting with Alex at 9:00.", at(21, 9, 10), "21 09:40")):
            with self.subTest(text=text):
                self.assertEqual(stale(text, due), end)

    def test_its_own_words_are_never_over_the_moment_it_comes(self):
        for text in (MEETING, "It's 12:30, time to get up.", "Leave now.", "Meeting at 12:31."):
            self.assertFalse(moments.over(text, at(21, 12, 30), at(21, 12, 34), ZONE), text)

    def test_a_snoozed_meeting_is_over_too(self):
        self.assertEqual(stale("Meeting with Alex at 13:00. Have your notes ready.", at(21, 13, 10)), "21 13:40")

    def test_the_clock_change_keeps_the_wall_time(self):
        due = dt.datetime(2027, 3, 28, 1, 30, tzinfo=ZONE).timestamp()
        self.assertEqual(moments.local(moments.stale_at("Call with Alex at 09:00.", due, ZONE), ZONE).strftime("%H:%M"), "09:00")

    def test_a_day_ends_at_night_not_at_midnight(self):
        self.assertFalse(moments.day_over(at(20, 22, 30), at(21, 1), ZONE))
        self.assertTrue(moments.day_over(at(20, 22, 30), at(21, 9), ZONE))
        self.assertFalse(moments.day_over(at(20, 14), at(20, 21), ZONE))


class WordsCase(unittest.TestCase):
    def words(self, text, due, now):
        return moments.now_words(text, due, now, ZONE)

    def test_fresh_words_are_untouched(self):
        text = "Meeting  at 13:00,\n\nin 30 minutes."
        self.assertEqual(self.words(text, at(21, 12, 30), at(21, 12, 31)), text)

    def test_the_time_left_is_counted_from_now(self):
        half = at(21, 12, 30)
        cases = ((MEETING, 45, "Meeting with Alex and Robin at 13:00 at the office, in 15 minutes. Bring your notes."),
                 ("Half an hour until the doors open.", 40, "20 minutes until the doors open."),
                 ("The call is at 14:00, so you have an hour and a half.", 60, "The call is at 14:00, so you have an hour."),
                 ("It's 12:30, time to get up.", 40, "It's 12:40, time to get up."),
                 ("You have 30 minutes until the meeting.", 55, "You have 5 minutes until the meeting."),
                 ("You have an hour left to finish the report.", 50, "You have 40 minutes left to finish the report."),
                 ("The exam starts in 3 hours.", 50, "The exam starts in 2 hours and 40 minutes."))
        for text, minute, now in cases:
            with self.subTest(text=text):
                self.assertEqual(self.words(text, half, at(21, 12) + minute * 60), now)

    def test_words_the_clock_contradicts_go(self):
        self.assertEqual(self.words("Good morning! Call the bank now.", at(21, 9), at(21, 20)), "Call the bank.")
        self.assertEqual(self.words("Dentist tomorrow at 9, pack tomorrow morning.", at(21, 20), at(22, 8)), "Dentist today at 9, pack this morning.")
        self.assertEqual(self.words("Time to get up, and ring Alex Example.", at(21, 9), at(21, 10)), "ring Alex Example.")
        self.assertEqual(self.words("It's 9:00, time to get up. Open the curtains, then text Alex about the trip.", at(21, 9), at(21, 10)),
                         "text Alex about the trip.")
        self.assertEqual(self.words("Call with Alex, in 10 minutes.", at(21, 9), at(21, 9, 30)), "Call with Alex.")

    def test_a_snooze_keeps_all_it_asked(self):
        for text in ("Time to get up, and ring the plumber.", "Call the bank now."):
            self.assertEqual(moments.now_words(text, at(21, 9), at(21, 9, 40), ZONE, anew=True), text)

    def test_a_card_holds_no_time_that_runs_out(self):
        for text, kept in ((MEETING, "Meeting with Alex and Robin at 13:00 at the office. Bring your notes."),
                           ("The call is at 14:00, so you have an hour and a half.", "The call is at 14:00."),
                           ("In 10 minutes the call starts.", "At 12:40 the call starts."), ("Water the plants.", "Water the plants.")):
            with self.subTest(text=text):
                self.assertEqual(moments.lasting(text, at(21, 12, 30), ZONE), kept)


class FollowCase(unittest.TestCase):
    def test_what_is_worth_asking(self):
        noon = at(21, 12)
        cases = ((MEETING, at(21, 12, 30), ("How was the meeting with Alex and Robin?", "21 14:00")),
                 ("Get ready for the party at 20:00.", at(21, 19), ("How was the party?", "21 21:00")),
                 ("Video call with Alex at 15:00 to 16:30.", at(21, 14, 50), ("How was the video call with Alex?", "21 16:30")),
                 ("Alex's party at 20:00.", at(21, 19), ("How was Alex's party?", "21 21:00")),
                 ("Take your laptop, the meeting is at 13:00.", noon, ("How was the meeting?", "21 14:00")),
                 ("Call the dentist before 4 pm.", noon, ("Did you call the dentist?", "21 16:00")),
                 ("Make dinner at 18:00.", noon, ("Did you make dinner?", "21 18:00")),
                 ("Pick up my parcel by 18:00.", noon, ("Did you pick up your parcel?", "21 18:00")),
                 ("Go to the gym at 17:00.", noon, ("Did you make it to the gym?", "21 18:00")))
        for text, due, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(after(text, due), expected)

    def test_what_is_not(self):
        for text in ("Time to get up.", "Lights out at 2:00.", "Five minutes until you head out for the 12:10 bus.", "Water the plants.",
                     "Get ready to leave.", "Fifteen minutes until bedtime prep. Save your work."):
            with self.subTest(text=text):
                self.assertIsNone(after(text, at(21, 12)))

    def test_no_question_looks_ahead(self):
        for text in (MEETING, "Call the bank by 16:00.", "Get ready for the exam at 14:00."):
            asked = after(text, at(21, 12, 30))[0]
            self.assertRegex(asked, r"^(How was|Did you) .+\?$")
            self.assertNotRegex(asked.lower(), r"\d|ready|\bin\b|minutes|\u2013|\u2014")
