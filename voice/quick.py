"""Questions with one quick answer, answered here with no model: the time, the weather, the bus.

Each returns (words to say, card to show) in well under a second: the clock is local, the
weather one Open-Meteo call, the bus one Rejseplanen departure board. Anything they cannot
answer goes on to the hub as before.

A quick answer is said with nothing checked after it, so it only answers a question its data covers in
full: the weather now, today's or tomorrow's, at home; the time here or in a named place; the next
departures of his own bus. A question that names anything more, another day, a time of day, another
place or a detail, goes on to the hub, which says a short line that it is checking and then looks it
up. Until 2026-12-21 "What's the weather like on Christmas Eve?" got today's figures.
"""

import datetime
import re

import httpx

TIME = re.compile(r"\b(what(?:'s| is)? the time|what time is it|time is it|tell me the time|what'?s the clock)\b", re.I)
WEATHER = re.compile(r"\b(weather|raining|rain today|rain tomorrow|will it rain|temperature outside|how (?:cold|warm|hot) (?:is it|will it be)|forecast)\b", re.I)
BUS = re.compile(r"\b(bus|buses|next departure|when does the .* leave)\b", re.I)
TOMORROW = re.compile(r"\btomorrow\b", re.I)
PLACE = re.compile(r"\b(?:in|at)\s+(?!the\s+(?:moment|morning|evening|afternoon)\b)([a-z][\w .,'-]*?)\W*$", re.I)
FILLER = re.compile(r"(?:\W+(?:right now|now|please|currently|at the moment|diablo))+\W*$", re.I)

# Home and the bus stop are per-box values from ~/.config/diablo/config.toml (home_name,
# home_lat, home_lon, bus_stop_id, bus_stop_name, bus_line, bus_toward), never written here.
# Without them the weather and bus questions go on to the hub like any other line.
REJSEPLAN = "https://www.rejseplan.dk/bin/rest.exe"

SKY = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "cloudy", 45: "fog", 48: "fog", 51: "drizzle",
       53: "drizzle", 55: "drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain",
       67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow", 80: "showers",
       81: "showers", 82: "heavy showers", 85: "snow showers", 86: "snow showers", 95: "thunder",
       96: "thunder and hail", 99: "thunder and hail"}


QUESTION = re.compile(r"^\W*(?:diablo\W+)?(?:what|when|how|will|is|does|do|tell me|whats|what's|when's|hey)\b", re.I)
WORK = re.compile(r"\b(add|make|build|create|write|fix|change|thread|card|app|code|dashboard|widget|feature)\b", re.I)
QUICK_WORDS = 10

# The words a quick question may hold besides its subject. Any other word in it (Friday, Christmas, Eve,
# morning, weekend, Paris, snow, the 24th) is something the quick data does not cover.
ASKING = frozenset("""
    a am an and are at be can could do does doing get going gonna hey hi how how's hows i in is it it'll it's
    its just know like looking me moment my now ok okay oh out please right so tell the there's to uh um well
    what what's whats will would you diablo milim sir current currently here home outside
""".split())
COVERS = {
    "time": frozenset("time clock".split()),
    "weather": frozenset("""
        weather forecast rain raining rainy temperature temperatures degrees cold warm hot chilly today
        tomorrow tomorrow's today's for many
    """.split()),
    "bus": frozenset("""
        bus buses busses next departure departures leave leaves leaving come comes coming arrive arrives
        when when's whens long until till time times our there
    """.split()),
}
WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)?")
OUT_THERE = re.compile(r"\bout there\b", re.I)
# Words that put the question on today, and the words of now. Beside tomorrow they make two days.
TODAY = frozenset("today today's".split())
NOW = frozenset("now current currently".split())
TOMORROWS = frozenset("tomorrow tomorrow's".split())
# A question about how the day will go, rather than how it is right now, gets the day's figures.
LATER = frozenset("will it'll going gonna be".split())


def may_answer(text):
    """Whether answer() may take the line, by its words alone and without looking anything up."""
    text = str(text or "")
    return len(text.split()) <= QUICK_WORDS and not WORK.search(text) and bool(TIME.search(text) or WEATHER.search(text) or BUS.search(text))


def answer(text, cfg=None, now=None):
    """(words, card) for a quick question, or None when the line is not one: a short question,
    not a request that only mentions the weather or a bus ("add a weather card to the dashboard")."""
    text = str(text or "")
    if len(text.split()) > QUICK_WORDS or WORK.search(text):
        return None
    if not (QUESTION.search(text) or text.rstrip().endswith("?")):
        return None
    if TIME.search(text):
        asked = FILLER.sub("", text)
        where = PLACE.search(asked)
        if where and where.group(1).strip().lower() not in ("home", "here"):
            return place_time_answer(where.group(1)) if covered(asked[:where.start()], "time") else None
        return time_answer(now) if covered(text, "time") else None
    if WEATHER.search(text):
        if not covered(text, "weather"):
            return None
        said = set(question_words(text))
        return weather_answer(tomorrow=bool(TOMORROW.search(text)), cfg=cfg,
                              today=bool(said & TODAY or said & LATER and not said & NOW))
    if BUS.search(text) and re.search(r"\b(when|next|how long|leave|come|coming|here|time)\b", text, re.I):
        return bus_answer(cfg=cfg, now=now) if covered(text, "bus", _bus_words(cfg)) else None
    return None


def question_words(text):
    """The question's words, lower case. "out there" is outside, where a bare "there" is some other place."""
    return [word.lower() for word in WORD.findall(OUT_THERE.sub("outside", str(text or "").replace("\u2019", "'")))]


def covered(text, kind, extra=()):
    """True when every word of the question is a word of asking or of what the quick data covers.
    Tomorrow beside today or now is two days, and the weather answer covers one."""
    said = question_words(text)
    allowed = ASKING | COVERS[kind] | set(extra)
    if kind == "weather" and set(said) & TOMORROWS and set(said) & (TODAY | NOW):
        return False
    return all(word in allowed for word in said)


def _bus_words(cfg):
    """His own line and the stop it goes toward may be named in the question."""
    cfg = cfg or {}
    return question_words(" ".join(str(_pick(cfg, *keys) or "") for keys in (("bus.line", "bus_line"), ("bus.toward", "bus_toward"))))


def time_answer(now=None):
    now = now or datetime.datetime.now()
    clock = now.strftime("%H:%M")
    return f"It's {clock}.", {"kind": "time", "title": "Now", "big": clock,
                              "lines": [now.strftime("%A %-d %B")]}


def place_time_answer(place, at=None):
    """The time in a named place, or None when the zone is unknown so the hub can say so."""
    from hub import clock

    there = clock.local(place, at)
    if there is None:
        return None
    name, zone, moment = there
    clock_text = moment.strftime("%H:%M")
    return f"It's {clock_text} in {name}.", {"kind": "time", "title": name, "big": clock_text,
                                             "lines": [moment.strftime("%A %-d %B"), zone]}


def _pick(cfg, *keys):
    for key in keys:
        value = cfg.get(key)
        if value not in (None, ""):
            return value
    return None


def home(cfg):
    """{name, lat, lon} from the local config, or None when this box has no home set."""
    cfg = cfg or {}
    lat, lon = _pick(cfg, "home_lat", "home.lat"), _pick(cfg, "home_lon", "home.lon")
    if lat is None or lon is None:
        return None
    return {"name": str(_pick(cfg, "home_name", "home.name") or "home"), "lat": float(lat), "lon": float(lon)}


def weather_answer(tomorrow=False, cfg=None, client=None, today=False):
    """Tomorrow's range, today's range and rain chance (today), or the weather right now."""
    place = home(cfg)
    if place is None:
        return None
    get = (client or httpx).get
    try:
        data = get("https://api.open-meteo.com/v1/forecast", params={
            "latitude": place["lat"], "longitude": place["lon"], "timezone": "auto", "forecast_days": 2,
            "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
            "hourly": "precipitation_probability",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
            "wind_speed_unit": "ms"}, timeout=4).json()
    except (httpx.HTTPError, ValueError) as error:
        return f"I couldn't get the weather: {error}.", None
    now, day = data.get("current") or {}, data.get("daily") or {}
    i = 1 if tomorrow else 0

    def at(key, default=None):
        values = day.get(key) or []
        return values[i] if len(values) > i else default

    low, high = round(at("temperature_2m_min", 0)), round(at("temperature_2m_max", 0))
    sky, rain = SKY.get(at("weather_code"), "mixed"), at("precipitation_probability_max", 0)
    rain_from = _rain_from(data.get("hourly") or {}, i)
    if tomorrow:
        words = f"Tomorrow {low} to {high} degrees, {sky}" + (f", rain likely from {rain_from}." if rain_from else ".")
        card = {"kind": "weather", "title": f"Tomorrow · {place['name']}", "big": f"{low}° to {high}°",
                "lines": [sky + (f", rain from {rain_from}" if rain_from else ""), f"rain chance {rain}%"]}
    elif today:
        words = f"Today {low} to {high} degrees, {sky}" + (
            f", rain likely from {rain_from}." if rain_from else f", rain chance {rain} percent.")
        card = {"kind": "weather", "title": f"Today · {place['name']}", "big": f"{low}° to {high}°",
                "lines": [sky + (f", rain from {rain_from}" if rain_from else ""), f"rain chance {rain}%"]}
    else:
        temp, feels = round(now.get("temperature_2m", 0)), round(now.get("apparent_temperature", 0))
        now_sky = SKY.get(now.get("weather_code"), "mixed")
        words = f"{temp} degrees and {now_sky}" + (f", rain from {rain_from}." if rain_from else ".")
        card = {"kind": "weather", "title": f"Now · {place['name']}", "big": f"{temp}°",
                "lines": [f"{now_sky}, feels like {feels}°, wind {round(now.get('wind_speed_10m', 0))} m/s",
                          f"today {low}° to {high}°" + (f", rain from {rain_from}" if rain_from else f", rain chance {rain}%")]}
    return words, card


def _rain_from(hourly, day_index, threshold=50):
    """The first hour of the day (from now, for today) with rain likelier than threshold."""
    times, chances = hourly.get("time") or [], hourly.get("precipitation_probability") or []
    today = datetime.date.today() + datetime.timedelta(days=day_index)
    hour_now = datetime.datetime.now().hour
    for stamp, chance in zip(times, chances):
        try:
            moment = datetime.datetime.fromisoformat(stamp)
        except ValueError:
            continue
        if moment.date() != today or (day_index == 0 and moment.hour < hour_now):
            continue
        if (chance or 0) >= threshold:
            return moment.strftime("%H:%M")
    return None


def bus_answer(cfg=None, now=None, client=None):
    cfg = cfg or {}
    stop, line = _pick(cfg, "bus.stop_id", "bus_stop_id"), _pick(cfg, "bus.line", "bus_line")
    toward = _pick(cfg, "bus.toward", "bus_toward")
    if not (stop and line and toward):
        return None
    stop, line, toward = str(stop), str(line), str(toward)
    stop_name = str(_pick(cfg, "bus.stop_name", "bus_stop_name") or "the stop")
    get = (client or httpx).get
    try:
        board = get(f"{REJSEPLAN}/departureBoard", params={"id": stop, "format": "json"}, timeout=5,
                    follow_redirects=True).json().get("DepartureBoard") or {}
    except (httpx.HTTPError, ValueError) as error:
        return f"I couldn't reach Rejseplanen: {error}.", None
    rows = board.get("Departure") or []
    rows = rows if isinstance(rows, list) else [rows]
    now = now or datetime.datetime.now()
    upcoming = []
    for row in rows:
        if str(row.get("line") or "") != line and line not in str(row.get("name") or ""):
            continue
        if toward.lower() not in str(row.get("direction") or "").lower():
            continue
        when = _when(row.get("rtDate") or row.get("date"), row.get("rtTime") or row.get("time"), now)
        if when is not None and when >= now - datetime.timedelta(minutes=1):
            upcoming.append((when, bool(row.get("rtTime"))))
    if not upcoming:
        return f"No {line} toward {toward} in the next while.", {
            "kind": "bus", "title": f"{line} → {toward} St. · {stop_name}", "big": "none soon",
            "lines": ["nothing on the board right now"]}
    upcoming.sort()
    minutes = [max(0, round((when - now).total_seconds() / 60)) for when, _ in upcoming[:3]]
    first = "now" if minutes[0] == 0 else f"in {minutes[0]} minute{'s' if minutes[0] != 1 else ''}"
    then = f", then {minutes[1]}" if len(minutes) > 1 else ""
    words = f"The {line} to {toward} comes {first}{then}."
    card = {"kind": "bus", "title": f"{line} → {toward} St. · {stop_name}",
            "big": "now" if minutes[0] == 0 else f"{minutes[0]} min",
            "lines": [("then " + ", ".join(f"{m} min" for m in minutes[1:])) if len(minutes) > 1 else "",
                      " · ".join(when.strftime("%H:%M") for when, _ in upcoming[:3])
                      + ("" if upcoming[0][1] else ", timetable, no live data")]}
    return words, card


def _when(date, clock, now):
    try:
        day = datetime.datetime.strptime(str(date), "%d.%m.%y").date() if date else now.date()
        hour, minute = (int(x) for x in str(clock).split(":"))
        return datetime.datetime.combine(day, datetime.time(hour, minute))
    except (ValueError, TypeError):
        return None
