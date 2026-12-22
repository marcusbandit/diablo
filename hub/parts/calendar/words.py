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
    "client": "The client ID or the secret is not right.",
    "client_google": "That is not a client ID. It ends in .apps.googleusercontent.com.",
    "client_outlook": "That is not an application ID.",
    "client_secret": "That is not a client secret.",
    "api_off": "The Google Calendar API is off in your Google project. Turn it on there and check again.",
    "unticked": "I was not allowed to see and change your calendars. Sign in again and tick every box.",
    "other_account": "You signed in with another account than this one.",
    "standby": "The main hub is away. Try again when it is back.",
}
CARD = {
    "header": "Calendar",
    "what": "Event",
    "was": "Was",
    "when": "When",
    "where": "Where",
    "calendar": "Calendar",
    "repeats": "Repeats",
    "until": "Until",
    "answer": "Your answer",
    "answers": {"yes": "Yes", "no": "No", "maybe": "Maybe"},
    "one": "Only this one",
    "all": "Every one of them",
    "every": {"day": "Every day", "weekday": "Every weekday", "week": "Every week", "two weeks": "Every two weeks", "month": "Every month", "year": "Every year"},
    "people": "They get a mail: {people}",
    "no": "Leave it",
    "ask": {
        "make": {"question": "Invite them to {title}?", "yes": "Invite"},
        "move": {"question": "Change {title} for everybody?", "yes": "Change it"},
        "cancel": {"question": "Cancel {title} for everybody?", "yes": "Cancel it"},
        "yes": {"question": "Accept {title}?", "yes": "Accept"},
        "no": {"question": "Decline {title}?", "yes": "Decline"},
        "maybe": {"question": "Answer maybe to {title}?", "yes": "Answer maybe"},
    },
    "done": {
        "make": "{title} is in {calendar}: {when}.",
        "move": "{title} is now {when}.",
        "cancel": "{title} is cancelled.",
        "yes": "You said yes to {title}, {when}.",
        "no": "You said no to {title}.",
        "maybe": "You said maybe to {title}, {when}.",
    },
    "left": "I left it as it was.",
    "other": "It changed in the meantime, so I did nothing. Ask me again.",
    "failed": "I could not do it. {why}",
}
PANEL = {"title": "Coming up", "today": "Today", "tomorrow": "Tomorrow", "day": "All day"}
SPAN = "{first} to {last}"
NAMES = {"ics": "Calendar", "feed": "Google Calendar", "google": "Google", "outlook": "Outlook"}
OUT = "{name} signed me out of your calendar. Sign in again under Calendars so I can keep it up to date."
