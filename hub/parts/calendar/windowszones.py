"""The names Windows gives time zones, which Microsoft's calendars use, as the names everybody else has. The ones left out are not guessed."""

from zoneinfo import ZoneInfo

NAMES = {
    "utc": "UTC", "tzone://microsoft/utc": "UTC", "gmt": "Europe/London", "greenwich": "Atlantic/Reykjavik", "w. europe": "Europe/Berlin", "central europe": "Europe/Budapest", "romance": "Europe/Paris",
    "central european": "Europe/Warsaw", "e. europe": "Europe/Chisinau", "fle": "Europe/Kiev", "gtb": "Europe/Bucharest", "turkey": "Europe/Istanbul", "russian": "Europe/Moscow",
    "israel": "Asia/Jerusalem", "egypt": "Africa/Cairo", "south africa": "Africa/Johannesburg", "arab": "Asia/Riyadh", "arabian": "Asia/Dubai", "pakistan": "Asia/Karachi",
    "india": "Asia/Kolkata", "se asia": "Asia/Bangkok", "china": "Asia/Shanghai", "singapore": "Asia/Singapore", "taipei": "Asia/Taipei", "tokyo": "Asia/Tokyo", "korea": "Asia/Seoul",
    "w. australia": "Australia/Perth", "aus central": "Australia/Darwin", "cen. australia": "Australia/Adelaide", "e. australia": "Australia/Brisbane", "aus eastern": "Australia/Sydney",
    "new zealand": "Pacific/Auckland", "newfoundland": "America/St_Johns", "atlantic": "America/Halifax", "eastern": "America/New_York", "us eastern": "America/Indiana/Indianapolis",
    "central": "America/Chicago", "canada central": "America/Regina", "mountain": "America/Denver", "us mountain": "America/Phoenix", "pacific": "America/Los_Angeles",
    "alaskan": "America/Anchorage", "hawaiian": "Pacific/Honolulu", "sa pacific": "America/Bogota", "e. south america": "America/Sao_Paulo", "argentina": "America/Argentina/Buenos_Aires",
}


def zone(name):
    """The zone of a name, Windows' own or the usual one, or None when it is not known."""
    name = str(name or "").strip()
    try:
        return ZoneInfo(NAMES.get(name.lower().removesuffix(" standard time"), name)) if name else None
    except (KeyError, OSError, ValueError):
        return None
