"""What the charter says while this part is on, by its place in hub/charter.py."""

from ...part import Passage

CHARTER = (
    Passage("tools", """- Every remind me order goes to add_reminder, never a session cron job, which dies with the hub.""", order=20),
)
