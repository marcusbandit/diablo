"""A reminder whose moment has passed by the time it can go out: the Pi was off, or the hub was."""

from datetime import timedelta
from unittest import mock

from diablo_reminders import scheduler, telegram, voice
from diablo_reminders.telegram import HubDown
from tests.test_scheduler import ADDED, SUNDAY, SUNDAY_UTC, Base

MEETING = "Meeting with Alex and Robin at 13:30, in 30 minutes. Have your notes ready."


class Metas:
    def __init__(self, error=None):
        self.sent, self.error = [], error

    def send(self, text, meta=None):
        if self.error:
            raise self.error
        self.sent.append((text, meta))


class AfterAnOutage(Base):
    def tick(self, text, late, recurrence="none"):
        self.store.add(text, SUNDAY, recurrence, now=ADDED)
        self.reopen()
        scheduler.tick(self.store, self.sender, SUNDAY_UTC + late)
        return self.store.deliveries()[0]["status"]

    def test_a_meeting_hours_ago_goes_out_as_a_question(self):
        self.assertEqual(self.tick(MEETING, timedelta(hours=8)), "sent")
        self.assertEqual(self.sender.sent, ["How was the meeting with Alex and Robin?"])

    def test_a_wake_up_hours_ago_is_dropped(self):
        self.assertEqual(self.tick("It's 13:00, time to get up. Open the curtains.", timedelta(hours=4)), "dropped")
        self.assertEqual(self.sender.sent, [])

    def test_a_repeating_meeting_is_dropped(self):
        self.assertEqual(self.tick(MEETING, timedelta(hours=8), "weekly"), "dropped")

    def test_one_still_ahead_counts_from_now(self):
        self.assertEqual(self.tick(MEETING, timedelta(minutes=18)), "sent")
        self.assertIn("This was due at 13:00", self.sender.sent[0])
        self.assertIn("in 12 minutes", self.sender.sent[0])
        self.assertNotIn("in 30 minutes", self.sender.sent[0])

    def test_a_chore_still_comes_late(self):
        self.assertEqual(self.tick("Water the plants.", timedelta(hours=8)), "sent")
        self.assertIn("Water the plants.", self.sender.sent[0])

    def test_a_task_is_none_of_this(self):
        row = {"kind": "task", "text": MEETING, "due_at": SUNDAY_UTC.timestamp()}
        self.assertEqual(scheduler.out_of_time(row, SUNDAY_UTC + timedelta(hours=8)), ("", ""))

    def test_telegram_never_gets_a_passed_one(self):
        spare = Metas()
        sender = telegram.Fallback(Metas(HubDown("off")), spare)
        with self.assertRaises(HubDown):
            sender.send("How was the meeting with Alex?", {"passed": True})
        sender.send("Water the plants.", {})
        self.assertEqual([text for text, _ in spare.sent], ["Water the plants."])

    def test_the_hub_is_told_it_has_passed(self):
        self.store.add(MEETING, SUNDAY, now=ADDED)
        found = Metas()
        scheduler.tick(self.store, found, SUNDAY_UTC + timedelta(hours=8))
        self.assertTrue(found.sent[0][1]["passed"])

    def test_the_request_to_the_hub_says_so(self):
        with mock.patch.object(telegram, "post_hub", return_value={"ok": True, "id": None}) as post:
            telegram.HubSender().send("How was the meeting?", {"client_id": "task-1-2-3", "passed": True})
            telegram.HubSender().send("Water the plants.", {"client_id": "task-1-2-4"})
        self.assertEqual([call.args[1].get("passed") for call in post.call_args_list], [True, None])

    def test_on_time_the_words_are_his(self):
        row = {"text": MEETING, "due_local": SUNDAY.strftime("%Y-%m-%dT%H:%M"), "due_at": SUNDAY_UTC.timestamp(), "reminder_id": 1}
        self.assertIn(MEETING, voice.render(row, SUNDAY_UTC + timedelta(seconds=20)))
