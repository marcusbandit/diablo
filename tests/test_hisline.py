"""What the parts may answer at once (hub/hisline.py): each only looks at a line that is for it."""

import asyncio
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hub import answering, hisline, parts, questions
from hub.parts.workout import cardwords
from hub.parts.desktop import interview, proactive, waiting
from hub.parts.t3 import newthread, t3settle
from hub.parts.reminders import duereminders
from hub.parts.desktop import said as desktop
from hub.parts.practice import said as practice
from hub.parts.reminders import said as reminders
from hub.parts.t3 import said as t3
from hub.parts.workout import said as workout

# What each asks first, when the line may be for it, and what that says to a line that is not.
ASKS = {
    desktop.interviewed: (interview, "turn", mock.AsyncMock, None),
    desktop.put_off: (waiting, "put_off", mock.Mock, None),
    desktop.offered: (proactive, "pending_offer", mock.Mock, None),
    reminders.reminded: (duereminders, "awaiting_reply", mock.Mock, None),
    reminders.carded: (answering, "card_said", mock.Mock, (None, None)),
    t3.settled: (t3settle, "answered", mock.Mock, None),
    t3.opened: (newthread, "plan", mock.Mock, None),
    workout.carded: (cardwords, "command", mock.Mock, None),
}


def line(**more):
    body = types.SimpleNamespace(client_id=None, persona=None, desktop=None, context=None, host=None, practice=None)
    return hisline.Line(**{"text": "about the build: yes", "source": "app", "section": {"id": "diablo"}, "conv": "main", "body": body, **more})


class Gates(unittest.TestCase):
    def asked(self, run, said):
        """Whether the part looked at this line."""
        where, name, kind, nothing = ASKS[run]
        with mock.patch.object(where, name, kind(return_value=nothing)) as asks, mock.patch.object(questions, "live", return_value=[]):
            self.assertIsNone(asyncio.run(run(said)))
        return asks.called

    def test_every_reply_of_a_part_is_here(self):
        self.assertEqual(set(ASKS) | {practice.practised}, set(parts.replies()))

    def test_a_new_line_of_his_is_looked_at(self):
        for run in ASKS:
            self.assertTrue(self.asked(run, line()), run)

    def test_a_line_that_goes_with_another_or_a_file_is_not(self):
        for run in ASKS:
            self.assertFalse(self.asked(run, line(alone=False, plain=False)), run)

    def test_a_line_that_waited_in_the_queue_opens_a_thread_and_no_more(self):
        waited = line(written=1.0, plain=False)
        for run in ASKS:
            self.assertEqual(self.asked(run, waited), run is t3.opened, run)

    def test_another_room_has_only_new_threads(self):
        for run in ASKS:
            self.assertEqual(self.asked(run, line(conv="section-home", plain=False)), run is t3.opened, run)


if __name__ == "__main__":
    unittest.main()
