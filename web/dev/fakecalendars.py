"""The calendars of the fake hub. Every service is answered here, so nothing goes out: a CalDAV server at caldav.icloud.com and
cloud.example.com takes the name alex@example.com with the password `calendar-key-123`, calendar.example.org has a secret
address, and Google and Microsoft take any app that looks like one."""

import datetime as dt
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tests import fakecaldav, fakecalendars, fakemcp  # noqa: E402

KEY = "calendar-key-123"
MAIL = "alex@example.com"
FEED = "https://calendar.example.org/private-0123456789abcdef/basic.ics"


def on(days, clock="", minutes=60, name="DTSTART"):
    """The start and the end of an event some days from now, as lines of a calendar file."""
    day = dt.date.today() + dt.timedelta(days=days)
    if not clock:
        return [f"DTSTART;VALUE=DATE:{day:%Y%m%d}", f"DTEND;VALUE=DATE:{day + dt.timedelta(days=minutes):%Y%m%d}"]
    start = dt.datetime.combine(day, dt.time.fromisoformat(clock))
    return [f"DTSTART;TZID=Europe/Berlin:{start:%Y%m%dT%H%M%S}", f"DTEND;TZID=Europe/Berlin:{start + dt.timedelta(minutes=minutes):%Y%m%dT%H%M%S}"]


def server(address):
    dav = fakecaldav.Caldav(user=MAIL, password=KEY, home=address)
    dav.add("Home", ["UID:a", *on(1, "13:00", 30), "SUMMARY:Dentist", "LOCATION:Example Street 12"], ["UID:b", *on(3, "19:00", 150), "SUMMARY:Dinner with Kim"],
            ["UID:c", *on(-20, "07:30", 45), "RRULE:FREQ=DAILY;INTERVAL=2", "SUMMARY:Swimming"], color="#6fc49a")
    dav.add("Family", ["UID:d", *on(4, minutes=3), "SUMMARY:Visit to Sometown"], color="#e0915a")
    dav.add("Birthdays", ["UID:e", *on(2, minutes=1), "SUMMARY:Sam turns 30"], color="#a98fe0", writes=False)
    return dav


def ready():
    from hub.parts.calendar import net

    feed = fakecaldav.ics(["UID:f", *on(0, "23:00", 45), "SUMMARY:Lecture recording"], ["UID:g", *on(2, "10:15", 105), "SUMMARY:Algebra lecture"])
    google, graph = fakecalendars.Google(MAIL), fakecalendars.Graph("alex.work@example.com")
    net.transport = fakemcp.transport(fakecaldav.Services(**{
        "caldav.icloud.com": server("https://caldav.icloud.com"), "cloud.example.com": server("https://cloud.example.com"), "calendar.example.org": lambda request: httpx.Response(200, text=feed),
        "oauth2.googleapis.com": google, "www.googleapis.com": google, "login.microsoftonline.com": graph, "graph.microsoft.com": graph}))


def seed():
    from hub.parts.calendar import accounts, store

    accounts.add("caldav", "https://caldav.icloud.com/", name="iCloud", user=MAIL, password=KEY)
    accounts.add("ics", FEED, name="Lectures")
    birthdays = next(each for each in store.calendars() if each["name"] == "Birthdays")
    store.change_calendar(birthdays["id"], shown=0)
