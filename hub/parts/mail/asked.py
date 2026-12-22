"""What the mail part answers when the hub asks: a tap on a mail card, and whether an approval waits before a restart."""

import logging

from ... import questions
from . import mailbox

logger = logging.getLogger(__name__)

OPEN_APPROVALS = ("pending", "held", "running")


def decide(question):
    """A tap on a mail card goes through mailbox.queue_decision, the Mail panel's own path, so the two can never
    contradict each other; the mail loop carries it out within seconds and says so in the app if it fails."""
    decision = questions.decision(question)
    try:
        return mailbox.queue_decision(int(question["action"]["id"]), decision)
    except (LookupError, ValueError) as error:
        raise questions.Refused(str(error)) from None


def restart_reasons():
    """Why the hub should not restart now: an approval that waits for him or is being carried out."""
    try:
        marks = ",".join("?" for _ in OPEN_APPROVALS)
        rows = mailbox.query(f"SELECT id, status FROM approvals WHERE status IN ({marks})", OPEN_APPROVALS)
    except Exception as error:
        if "no such table" in str(error):
            return []
        logger.exception("could not read the approvals")
        return ["the approvals could not be read, so I cannot tell whether one waits for him"]
    if not rows:
        return []
    return [f"{len(rows)} approval{'s' if len(rows) != 1 else ''} (request {', '.join('#' + str(r['id']) for r in rows[:5])}) not settled yet"]


def sender():
    """The tool that sends a mail he said yes to."""
    return "mail_send"
