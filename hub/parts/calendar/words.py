"""What he reads about his calendars: why one cannot be read."""

from ..connections.words import PROBLEMS as LINK_PROBLEMS

SETTINGS = {"calendar.connector": "off"}
PROBLEMS = {
    **LINK_PROBLEMS,
    "missing": "That account was not found.",
    "key": "The username or password is not right. Check both and try again.",
    "no_calendar": "There is no calendar at that address. Check the address and try again.",
    "gone": "It is not there anymore.",
    "changed": "It changed since I last checked. Try again.",
    "not_allowed": "You do not have permission to do that in this calendar.",
    "user": "Enter the email or username you sign in with.",
    "secret": "Enter the password.",
    "color": "That is not a valid color.",
    "feed": "That address is set in the hub's local.env. Remove it there.",
    "client": "The client ID or secret is not right. Check both and try again.",
    "client_google": "That is not a client ID. It ends in .apps.googleusercontent.com.",
    "client_outlook": "That is not an Application (client) ID.",
    "client_secret": "That is not a client secret.",
    "api_off": "The Google Calendar API is off in your Google project. Turn it on there and check again.",
    "api_off_new": "The Google Calendar API is off in your Google project. Turn it on there and sign in again.",
    "unticked": "I do not have permission to see and change your calendars. Sign in again and check every box.",
    "other_account": "You signed in with a different account. Sign in again with this one.",
    "large": "It repeats too often for me to see everyone in it.",
    "standby": "The main hub is offline. Try again when it is back.",
}
CARD = {
    "header": "Calendar",
    "what": "Event",
    "new": "New title",
    "removed": "Removed",
    "note": "Note",
    "was": "Was",
    "when": "When",
    "where": "Where",
    "calendar": "Calendar",
    "repeats": "Repeats",
    "until": "Until",
    "answer": "Your answer",
    "answers": {"yes": "Yes", "no": "No", "maybe": "Maybe"},
    "one": "Only this one",
    "all": "All of them",
    "every": {"day": "Every day", "weekday": "Every weekday", "week": "Every week", "two weeks": "Every two weeks", "month": "Every month", "year": "Every year"},
    "people": "They will get an email: {people}",
    "more": "{people} and {count} more",
    "no": "Leave it",
    "ask": {
        "make": {"question": "Invite them to {title}?", "yes": "Invite"},
        "move": {"question": "Change {title} for everyone?", "yes": "Change it"},
        "cancel": {"question": "Cancel {title} for everyone?", "yes": "Cancel it"},
        "yes": {"question": "Accept {title}?", "yes": "Accept"},
        "no": {"question": "Decline {title}?", "yes": "Decline"},
        "maybe": {"question": "Answer maybe to {title}?", "yes": "Answer maybe"},
    },
    "done": {
        "make": "{title} is in {calendar}: {when}.",
        "move": "{title} is now {when}.",
        "cancel": "{title} is canceled.",
        "yes": "You said yes to {title}, {when}.",
        "no": "You said no to {title}.",
        "maybe": "You said maybe to {title}, {when}.",
    },
    "left": "I left it as it was.",
    "other": "It changed since I last checked, so I left it alone. Ask me again.",
    "unsure": "I got no answer about {title}, so I do not know if it went through. Check your calendar before you ask me again.",
    "failed": "I could not do it. {why}",
}
PANEL = {"title": "Coming up", "today": "Today", "tomorrow": "Tomorrow", "day": "All day"}
SPAN = "{first} to {last}"
TRIGGERS = {
    "new": {"title": "A new event", "who": "Who created it", "calendar": "Calendar"},
    "changed": {"title": "A changed event", "who": "Who created it", "calendar": "Calendar", "change": "What changed", "options": {"moved": "Moved", "cancelled": "Canceled", "other": "Something else"}},
    "soon": {"title": "An event starts soon", "who": "Who created it", "calendar": "Calendar"},
}
NAMES = {"ics": "Calendar", "feed": "Google Calendar", "google": "Google", "outlook": "Outlook"}
OUT = "{name} signed me out of your calendar. Sign in again under Calendars so I can keep it up to date."
