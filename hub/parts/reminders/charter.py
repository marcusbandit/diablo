"""What the charter says while this part is on, by its place in hub/charter.py."""

from ...part import Passage

CHARTER = (
    Passage("tools", """- Remind me orders go to add_reminder, your own later work to the schedule, never a cron job.""", order=20),
    Passage("source", "list_reminders, or "),
)
