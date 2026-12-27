"""The words a reminder goes out in: his own, with nothing around them. No dashes, ever."""

from . import moments, schedule
from .store import HIDDEN

LATE_AFTER_SECONDS = 120

LINES = {
    "late": "This was due {when}: {text}",
    "missed": "I missed this {when}: {text}\nShall I still do it?",
}


def is_late(due_at, now):
    return now.timestamp() - due_at > LATE_AFTER_SECONDS


def render(delivery, now):
    """The text for one delivery row joined with its reminder."""
    text = moments.now_words(delivery["text"], delivery["due_at"], now.timestamp(), schedule.TZ)
    text = moments.capital(text) if text != str(delivery["text"]).strip() else text
    if not delivery.get("held") and delivery.get("source") != HIDDEN and is_late(delivery["due_at"], now):
        text = LINES["late"].format(when=schedule.earlier(schedule.parse_wall(delivery["due_local"]), now), text=text)
    return clean(text)


SOURCES = {"cli": "Marcus set it by hand", "diablo": "you set it in a conversation", "app": "Marcus set it in the app"}


def task(delivery, now):
    """The instruction the hub's brain gets for a scheduled task. It says where the task came from and never claims
    more authority than that: the brain judges it like any other order."""
    due = schedule.parse_wall(delivery["due_local"])
    origin = SOURCES.get(delivery.get("source") or "", "set earlier")
    head = f"[scheduled task #{delivery['reminder_id']} for {schedule.describe(due, now, with_year=True)}, {origin}"
    if delivery.get("manual"):
        head += ", he asked for it now"
    elif is_late(delivery["due_at"], now):
        head += ", running late"
    missed = int(delivery.get("missed") or 0)
    if missed:
        head += f", the one run for this and {missed} earlier {'time' if missed == 1 else 'times'} that passed"
    head += "] Do this now, yourself, then say in one or two lines what you did:"
    return clean(f"{head}\n{str(delivery['text']).strip()}")


def stale_task(delivery, now):
    """A task more than two hours past its time is not run blind; Marcus hears it was missed instead."""
    due = schedule.parse_wall(delivery["due_local"])
    return clean(LINES["missed"].format(when=schedule.earlier(due, now), text=str(delivery["text"]).strip()))


def clean(message):
    """Belt and braces for the house rule: no em or en dashes reach Marcus."""
    return message.replace("\u2014", ", ").replace("\u2013", "-")
