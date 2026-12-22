"""What he reads about his calendars: why one cannot be read."""

from ..connections.words import PROBLEMS as LINK_PROBLEMS

PROBLEMS = {
    **LINK_PROBLEMS,
    "missing": "That account is gone.",
    "key": "The name or password is not right.",
    "no_calendar": "There is no calendar at that address.",
    "gone": "It is not there any more.",
    "changed": "It changed in the meantime.",
    "not_allowed": "You may not do that in this calendar.",
    "user": "Enter the name you sign in with.",
    "secret": "Enter the password.",
    "color": "That is not a color.",
    "feed": "That address is set in the hub's local.env. Remove it there.",
    "standby": "The main hub is away. Try again when it is back.",
}
NAMES = {"ics": "Calendar", "feed": "Google Calendar"}
