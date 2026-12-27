"""When a reminder's own words stop being true, and what may still be said then.

Found on 2026-12-21: a reminder for a meeting was read aloud many hours after it, with its first wording, "in 30
minutes, have your notes ready". A reminder is written for the minute it comes due, so
whoever says, shows or pings it later asks here first:

    stale_at    when its words are over: the clock time or time left it names, else WINDOW_S after it came due
                for one that is only about that minute (get up, get ready, head out, lights out). None for a
                chore that is as true tonight as it was at noon.
    now_words   the words as they hold now: the time left counted from now, "tomorrow" that has become today,
                a good morning in the evening gone.
    lasting     the words for something that stays up, such as a card: no time left that runs out under it.
    follow_up   the one question worth asking once it is over ("How was the meeting with Alex?"), and from
                when, or None when silence is better.

Only the reminder's words, the moment it came due and the clock are read, by rules and with no model. This
file is the same in hub/ and reminders/diablo_reminders/, which ship on their own; tests/test_moments.py
holds the two together.
"""

import datetime as dt
import re

WINDOW_S = 30 * 60
FLOOR_S = 5 * 60
SETTLE_S = 3600
PAST_S = 3 * 3600
SAME_S = 10 * 60
DRIFT_S = 90
NIGHT_END = 4
TEXT_MOST = 90

NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
           "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
           "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "forty-five": 45,
           "forty five": 45, "twenty-five": 25, "twenty five": 25, "thirty-five": 35, "thirty five": 35, "fifty": 50,
           "fifty-five": 55, "fifty five": 55, "sixty": 60, "ninety": 90, "a couple of": 2, "a few": 3}
NUM = r"(?:\d+(?:[.,]\d+)?|" + "|".join(sorted(NUMBERS, key=len, reverse=True)) + ")"
MIN, HOUR = r"(?:minutes?|mins?)\b", r"(?:hours?|hrs?)\b"
SPAN = (rf"(?:{NUM}\s+{HOUR}\s+and\s+a\s+half|{NUM}\s+and\s+a\s+half\s+{HOUR}|half\s+an\s+hour\b|three\s+quarters\s+of\s+an\s+hour\b"
        rf"|(?:a\s+)?quarter\s+of\s+an\s+hour\b|{NUM}\s+{HOUR}(?:\s+(?:and\s+)?{NUM}\s+{MIN})?|{NUM}\s+{MIN})")
AMOUNT_RE = re.compile(rf"({NUM})\s+(?:and\s+a\s+half\s+)?({HOUR}|{MIN})", re.I)
IN_RE = re.compile(rf"\b(?:in|within)\s+(?:about\s+|just\s+)?(?P<span>{SPAN})(?!\s+of\b)", re.I)
UNTIL_RE = re.compile(rf"\b(?P<span>{SPAN})(?=\s+(?:until|till|to\s+go|left|from\s+now)\b)", re.I)
HAVE_RE = re.compile(rf"\byou(?:\s+still)?(?:['’]ve|\s+have)(?:\s+got)?\s+(?:about\s+)?(?P<span>{SPAN})(?=\s*(?:[.,;!?]|$)|\s+(?:left|until|till|to\s+go)\b)", re.I)
HAVE_CLAUSE_RE = re.compile(rf",?\s*(?:and\s+|so\s+)?you(?:\s+still)?(?:['’]ve|\s+have)(?:\s+got)?\s+(?:about\s+)?{SPAN}(?:\s+left|\s+to\s+go)?(?=\s*(?:[.,;!?]|$))", re.I)
IN_CLAUSE_RE = re.compile(rf",?\s*\b(?:in|within)\s+(?:about\s+|just\s+)?(?P<span>{SPAN})(?!\s+of\b)", re.I)

MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
MONTH = "(" + "|".join(MONTHS) + ")"
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
DATE_RES = (re.compile(rf"\b(?P<day>\d{{1,2}})(?:st|nd|rd|th|\.)?\s+(?:of\s+)?(?P<month>{MONTH})\b", re.I),
            re.compile(rf"\b(?P<month>{MONTH})\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\b", re.I))
ISO_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
WEEKDAY_RE = re.compile(r"\b(next\s+)?(" + "|".join(WEEKDAYS) + r")\b(?!['’])", re.I)
AFTER_RE = re.compile(r"\b(?:the\s+)?day\s+after\s+tomorrow\b", re.I)
TOMORROW_RE = re.compile(r"\btomorrow\b(?!['’])", re.I)
OTHER_DAY_RE = re.compile(r"\byesterday\b|\bnext\s+(?:week|month|year)\b|\bin\s+(?:\w+\s+){1,3}(?:days?|weeks?|months?)\b"
                          r"|\bon\s+the\s+\d{1,2}(?:st|nd|rd|th)\b", re.I)

CLOCK_RE = re.compile(
    r"(?<![\d:.])(?:(?P<h>[01]?\d|2[0-3]):(?P<m>[0-5]\d)(?![\d:])(?:\s*(?P<ap>[ap])\.?m\b\.?)?"
    r"|(?P<h2>1[0-2]|[1-9])\s*(?P<ap2>[ap])\.?m\b\.?"
    r"|(?:(?<=\bat )|(?<=\bby )|(?<=\buntil )|(?<=\btill )|(?<=\bbefore )|(?<=\bkl )|(?<=\bkl\. ))"
    r"(?:(?P<h3>2[0-3]|1\d|0?\d)(?:\.(?P<m3>[0-5]\d))?(?=\s*(?:[,;!?)]|\.(?!\d)|$)|\s+(?:o['’]clock|sharp|today|tonight|tomorrow|in|on|with|at|and|to)\b)"
    r"|(?P<named>noon|midnight)\b))", re.I)
OPEN_START_RE = re.compile(r"\b(?:after|since|from|than)\s+$", re.I)
JOIN_RE = re.compile(r"^\s*(?:-|\u2013|to|until|till|and)\s*$", re.I)
IT_IS_RE = re.compile(r"\bit(?:['’]s|\s+is)\s+(?:now\s+|already\s+)?$", re.I)
SENTENCE_END_RE = re.compile(r"(?<=[.!?])(?<!kl\.)\s+|\n+", re.I)

UP = r"(?:get(?:ting)?\s+(?:yourself\s+)?(?:up|out\s+of\s+bed)|wak(?:e|ing)(?:\s+up)?|rise\s+and\s+shine|stå\s+op|vågn(?:\s+op)?)"
UP_RE = re.compile(rf"(?:^|\btime\s+to\s+|\bto\s+|[.!,]\s*){UP}\b|\bout\s+of\s+bed\b", re.I)
SLEEP_RE = re.compile(r"\blights?[\s-]*(?:out|off)\b|\bbed\s?time\b|\b(?:go|get|head|off|time|ready)\s+(?:to|for|into)\s+(?:bed|sleep)\b"
                      r"|\binto\s+bed\b|\bbed\s+by\b|\bwind(?:ing)?\s+down\b", re.I)
PREP_RE = re.compile(r"\bget(?:ting)?\s+(?:yourself\s+)?ready\b|\bget(?:ting)?\s+dressed\b|\bhead(?:ing)?\s+(?:out|off)\b|\bset(?:ting)?\s+off\b"
                     r"|\btime\s+to\s+(?:leave|head)\b|\bleave\s+(?:right\s+)?now\b|\bon\s+your\s+way\b|\bany\s+minute\b"
                     r"|\babout\s+to\s+(?:start|begin|leave)\b|\b(?:starts?|starting|begins?|leaves?|leaving)\s+(?:right\s+)?(?:now|soon|shortly)\b", re.I)
ASIDE_RE = re.compile(r"\b(?:before|after|when|once|while|until|till|if|so|since|unless|without|about|alarm)\b", re.I)
HAPPENS_RE = re.compile(r"\b(?:starts?|begins?|leaves?|departs?|arrives?|opens?|closes?|bus|train|flight|plane|ferry|film|movie|show|game|"
                        r"match|stream|guests?|meet|be\s+(?:at|in|on|there|home|ready))\b", re.I)
AT_RE = re.compile(r",?\s*\bat\s+$", re.I)
GREETING_RE = re.compile(r"^\s*good\s+(?P<part>morning|afternoon|evening)\b(?:,?\s+(?:sir|\w+))?\s*[.,!]\s*", re.I)
UP_AND_RE = re.compile(rf"^\s*(?:it(?:['’]s|\s+is)\s+)?(?:time\s+to\s+)?{UP}(?:\s+now)?\s*,?\s+(?:and|then)\s+(?:then\s+)?(?=\w)", re.I)
ERRAND_RE = re.compile(r"(?:[.!?,]\s+|\b(?:and|then)\s+)(?:(?:and|then)\s+)*(?=(?:call|ring|phone|text|e-?mail|mail|message|write|send|pick\s+up|buy|order|pay|"
                       r"book|return|submit|hand\s+in)\s+(?!me\b))", re.I)
NOW_RE = re.compile(r"\s+(?:right\s+)?now\b(?=\s*(?:[.,:;!]|$))", re.I)
PARTS = ((re.compile(r"\bthis\s+morning\b", re.I), 12), (re.compile(r"\bthis\s+afternoon\b", re.I), 18),
         (re.compile(r"\bthis\s+evening\b|\btonight\b|\btoday\b", re.I), 24 + NIGHT_END))

EVENT = (r"(?:meeting|appointment|interview|exam|lecture|class|lesson|presentation|party|lunch|dinner|brunch|breakfast|concert|"
         r"workshop|seminar|rehearsal|dentist|doctor|haircut|ceremony|wedding|reception|check-?up)")
NAME = r"[A-ZÆØÅ][\w'’-]*"
WITH = rf"(?:\s+with\s+(?:(?:the|your)\s+\w+|{NAME}(?:\s+{NAME})?(?:(?:,\s*|,?\s+and\s+|\s+&\s+){NAME}(?:\s+{NAME})?)*))?"
EVENT_RES = (re.compile(rf"\b(?P<own>(?i:the|your|a|an))\s+(?P<what>(?:[\w-]+\s+)?(?i:{EVENT})){WITH}"),
             re.compile(rf"^(?P<own>)(?P<what>(?:(?i:team|group|project|board|job|staff|lab)\s+|{NAME}['’]s\s+)?(?i:{EVENT})){WITH}"),
             re.compile(rf"(?:^|\b(?P<own>(?i:the|your|a))\s+)(?P<what>(?i:(?:phone\s+|video\s+)?call))(?=\s+with\s){WITH}"))
LEAD = (r"^\s*(?:please\s+)?(?:(?:it(?:['’]s|\s+is)\s+)?time\s+to\s+|remember\s+to\s+|don['’]?t\s+forget\s+to\s+|you\s+(?:need|have|wanted)\s+to\s+"
        r"|go\s+and\s+)?(?:please\s+)?")
VERB = (r"(?P<verb>call|ring|phone|text|email|e-mail|mail|message|write\s+to|write|send|pick\s+up|collect|fetch|buy|order|pay|book|cancel|"
        r"return|submit|hand\s+in|turn\s+in|drop\s+off|post|water|feed|talk\s+to|speak\s+to|speak\s+with|ask|make|cook|bake|clean|"
        r"wash|vacuum|empty|hang\s+up|take|renew|sign\s+up\s+for|sign|register\s+for|apply\s+for|fill\s+in|fill\s+out|check|meet|visit|"
        r"get\s+to|go\s+to)")
ACTION_RE = re.compile(LEAD + VERB + r"\s+(?P<what>.+)$", re.I | re.S)
OBJECT_END_RE = re.compile(rf"[.,:;!?(\n]|\s+(?:right\s+)?now\b|\s+(?:today|tonight|tomorrow|this\s+(?:morning|afternoon|evening)|before|until|till|so|"
                           rf"because|while|when|if|and\s+then|then|on\s+(?:{'|'.join(WEEKDAYS)}))\b"
                           rf"|\s+(?:in|within)\s+(?:about\s+)?{SPAN}|\s+(?:at|by|from|around|kl\.?)\s+(?:\d|noon|midnight)|\s+and\s+(?!the\b|your\b|[A-ZÆØÅ])", re.I)
MINE_RE = re.compile(r"\bmy\b", re.I)


def squeeze(text):
    return " ".join(str(text or "").split())


def seconds(span):
    """A time left in words ("half an hour", "2 hours and 10 minutes") in seconds, or None."""
    low = squeeze(span).lower()
    if re.search(r"three quarters of an hour", low):
        return 45 * 60
    if re.search(r"quarter of an hour", low):
        return 15 * 60
    if re.search(r"half an hour", low):
        return 30 * 60
    total = 0.0
    for amount, unit in AMOUNT_RE.findall(low):
        amount = amount.replace(",", ".")
        count = float(NUMBERS[amount]) if amount in NUMBERS else float(amount)
        total += count * (3600 if unit.startswith("h") else 60)
    if "and a half" in low:
        total += 1800
    return total or None


def span_words(left):
    minutes = max(1, round(left / 60))
    hours, rest = divmod(minutes, 60)
    if minutes == 30:
        return "half an hour"
    if not hours:
        return "a minute" if minutes == 1 else f"{minutes} minutes"
    whole = "an hour" if hours == 1 else f"{hours} hours"
    if not rest:
        return whole
    if rest == 30:
        return f"{whole} and a half" if hours == 1 else f"{hours} and a half hours"
    return f"{whole} and {rest} minute{'' if rest == 1 else 's'}"


def local(at, zone):
    return dt.datetime.fromtimestamp(float(at), zone)


def wall(day, hour, minute, zone):
    """The instant of a wall time on a day; hour may run past midnight."""
    day += dt.timedelta(days=hour // 24)
    return dt.datetime(day.year, day.month, day.day, hour % 24, minute, tzinfo=zone).timestamp()


def sentences(text):
    """(start, end) of each sentence in text."""
    out, start = [], 0
    for found in SENTENCE_END_RE.finditer(text):
        out.append((start, found.start()))
        start = found.end()
    out.append((start, len(text)))
    return [(a, b) for a, b in out if text[a:b].strip()]


def named_day(sentence, due_day):
    """The day a sentence names: a date, None when it names one that cannot be told, False when it names none."""
    found = ISO_RE.search(sentence)
    if found:
        try:
            return dt.date(*(int(part) for part in found.groups()))
        except ValueError:
            return None
    for pattern in DATE_RES:
        found = pattern.search(sentence)
        if not found:
            continue
        month = MONTHS.index(found["month"].lower()) + 1
        try:
            day = dt.date(due_day.year, month, int(found["day"]))
            return day.replace(year=day.year + 1) if (due_day - day).days > 180 else day
        except ValueError:
            return None
    if AFTER_RE.search(sentence):
        return due_day + dt.timedelta(days=2)
    if TOMORROW_RE.search(sentence):
        return due_day + dt.timedelta(days=1)
    if OTHER_DAY_RE.search(sentence):
        return None
    found = WEEKDAY_RE.search(sentence)
    if found:
        ahead = (WEEKDAYS.index(found[2].lower()) - due_day.weekday()) % 7
        return due_day + dt.timedelta(days=ahead or (7 if found[1] else 0))
    return False


def clock_at(found, day, due, zone):
    """The instant a clock time in the text means, or None. Without a day it is the next one after the reminder
    came due, or one just before it."""
    if found["named"]:
        hours, minute = [12 if found["named"].lower() == "noon" else 24], 0
    else:
        hour = int(found["h"] or found["h2"] or found["h3"])
        minute = int(found["m"] or found["m3"] or 0)
        half = (found["ap"] or found["ap2"] or "").lower()
        if half:
            hours = [hour % 12 + (12 if half == "p" else 0)]
        elif 1 <= hour <= 12 and not (found["h"] or found["h3"]).startswith("0"):
            hours = [hour, hour % 12 + 12]
        else:
            hours = [hour]
    if day:
        return min((wall(day, hour, minute, zone) for hour in hours), key=lambda at: (at < due - 60, abs(at - due)))
    base = local(due, zone).date()
    near = [wall(base + dt.timedelta(days=shift), hour, minute, zone) for shift in (-1, 0, 1) for hour in hours]
    ahead = [at for at in near if at >= due - 60]
    behind = [at for at in near if due - PAST_S <= at < due - 60]
    bare = bool(found["h3"]) and not found["m3"]
    return max(behind) if behind and not bare else min(ahead) if ahead else None


def spots(text, due, zone):
    """Every moment the words name: {"from", "to", "at", "end", "sentence", "kind"}, from and to being places in the
    text, at and end instants. kind is clock, now ("it is 11:00"), in, until or have."""
    out, due_day, day = [], local(due, zone).date(), False
    for start, end in sentences(text):
        sentence = text[start:end]
        named = named_day(sentence, due_day)
        day = named if named is not False else day
        clocks = []
        for found in CLOCK_RE.finditer(sentence):
            at = None if day is None else clock_at(found, day, due, zone)
            before = sentence[:found.start()]
            if clocks and JOIN_RE.match(sentence[clocks[-1]["to"] - start:found.start()]):
                last = clocks[-1]
                last.update(to=start + found.end(), shut=True)
                if last["at"] is not None and at is not None:
                    last["end"] = at if at >= last["at"] else at + 24 * 3600
                continue
            clocks.append({"from": start + found.start(), "to": start + found.end(), "at": at, "end": at, "sentence": (start, end),
                           "kind": "now" if IT_IS_RE.search(before) else "clock", "opens": bool(OPEN_START_RE.search(before)), "shut": False})
        clocks = [c for c in clocks if c["at"] is not None and (c["shut"] or not c["opens"])]
        out += clocks
        for kind, pattern in (("in", IN_RE), ("have", HAVE_RE), ("until", UNTIL_RE)):
            for found in pattern.finditer(sentence):
                left = seconds(found["span"])
                if left is None or any(s["from"] <= start + found.start("span") < s["to"] for s in out if s["kind"] in ("in", "until", "have")):
                    continue
                out.append({"from": start + found.start("span"), "to": start + found.end("span"), "at": due + left, "end": due + left,
                            "sentence": (start, end), "kind": kind})
    named = [s["at"] for s in out if s["kind"] == "clock"]
    for spot in out:
        if spot["kind"] in ("in", "until", "have"):
            same = [at for at in named if abs(at - spot["at"]) <= SAME_S]
            if same:
                spot["at"] = spot["end"] = min(same, key=lambda at: abs(at - spot["at"]))
                spot["clock"] = True
    return out


def errand(text):
    """What a wake-up asks beside getting up ("Time to get up, and ring the plumber", "Open the curtains, then text
    Alex"), "" when nothing."""
    greeting = GREETING_RE.match(text)
    rest = text[greeting.end():] if greeting else text
    lead = UP_AND_RE.match(rest) or (ERRAND_RE.search(rest) if UP_RE.search(rest) else None)
    return rest[lead.end():].strip() if lead else ""


def is_about(pattern, text):
    """Whether a reminder itself asks for this, not a side remark such as "before you go to bed"."""
    for start, end in sentences(text):
        found = pattern.search(text[start:end])
        if found and not ASIDE_RE.search(text[start:start + found.start()]):
            return True
    return False


def wakes(text):
    """Whether a reminder is there to get him out of bed. One about going to bed that only names the morning is not."""
    text = squeeze(text)
    return is_about(UP_RE, text) and not SLEEP_RE.search(text)


def later_part(text, due, zone):
    """(the second thing a reminder asks, when the first is over) when that one has a later deadline of its own
    ("Dentist at 14:00, and pick up the parcel before 18:00"), else None."""
    for found in ERRAND_RE.finditer(text):
        head, tail = text[:found.start()].strip(" ,"), text[found.end():].strip()
        first, last = words_end(head, due, zone), words_end(tail, due, zone)
        if first and last and last > first:
            return tail, first
    return None


def stale_at(text, due, zone):
    """When the words are no longer true, or None for a reminder that names no moment."""
    text, due = squeeze(text), float(due)
    rest = errand(text)
    if rest:
        return stale_at(rest, due, zone)
    later = later_part(text, due, zone)
    return stale_at(later[0], due, zone) if later else words_end(text, due, zone)


def own_hour(text, spot, due):
    """A chore that names the hour it comes at ("Take your medicine at 08:00"): that hour is no deadline."""
    start, end = spot["sentence"]
    return (spot["kind"] == "clock" and not spot["shut"] and abs(spot["at"] - due) <= SAME_S and bool(AT_RE.search(text[start:spot["from"]]))
            and not event_in(text, spot["sentence"]) and not HAPPENS_RE.search(text[start:end]) and not is_about(PREP_RE, text))


def words_end(text, due, zone):
    found = spots(text, due, zone)
    ends, near = [], False
    for spot in found:
        if spot["kind"] == "now" or own_hour(text, spot, due):
            continue
        event = bool(event_in(text, spot["sentence"]))
        last = spot["at"] if event else spot["end"]
        if last > due:
            ends.append(last)
        elif event or last >= due - 60:
            near = True
    if is_about(UP_RE, text) or is_about(SLEEP_RE, text) or (not ends and (near or is_about(PREP_RE, text))):
        ends.append(due + WINDOW_S)
    came = local(due, zone)
    base = came.date() - dt.timedelta(days=1) if came.hour < NIGHT_END else came.date()
    for pattern, hour in PARTS:
        shut = wall(base, hour, 0, zone)
        if pattern.search(text) and shut > due:
            ends.append(shut)
    return max(min(ends), due + FLOOR_S) if ends else None


def over(text, due, now, zone):
    end = stale_at(text, due, zone)
    return end is not None and float(now) >= end


def day_over(came, now, zone):
    """Whether the day something came on has passed, a night counting with the day before it."""
    first = local(float(came) + PAST_S, zone)
    day = first.date() if first.hour < NIGHT_END else first.date() + dt.timedelta(days=1)
    return float(now) >= wall(day, NIGHT_END, 0, zone)


def tidy(text):
    text = re.sub(r"\s+([.,;:!?])", r"\1", squeeze(text))
    text = re.sub(r"^[\s,;:]+", "", text)
    text = re.sub(r",+(?=[.!?;:])", "", text)
    return text


def capital(text):
    return text[:1].upper() + text[1:]


def now_words(text, due, now, zone, anew=False):
    """The words as they hold now. The same words back while the reminder is fresh. anew is for a snooze, a new
    reminder at that moment: it still asks all it asked, and its "now" is true again."""
    whole, due, now = str(text or "").strip(), float(due), float(now)
    if now - due < DRIFT_S:
        return whole
    text, cut = squeeze(whole), False
    if not anew:
        later = later_part(text, due, zone)
        if errand(text) and now - due >= WINDOW_S:
            text, cut = errand(text), True
        elif later and now >= later[1]:
            text, cut = later[0], True
    changes = []
    for spot in spots(text, due, zone):
        if own_hour(text, spot, due):
            if now - due >= WINDOW_S or anew:
                lead = AT_RE.search(text[:spot["from"]])
                changes.append((lead.start(), spot["to"], ""))
            continue
        old = text[spot["from"]:spot["to"]]
        left = spot["at"] - now
        if spot["kind"] == "now":
            changes.append((spot["from"], spot["to"], local(now, zone).strftime("%H:%M")))
        elif spot["kind"] in ("in", "until", "have") and left > 0:
            new = span_words(left)
            changes.append((spot["from"], spot["to"], capital(new) if old[:1].isupper() else new))
        elif spot["kind"] == "in":
            clause = next((c for c in IN_CLAUSE_RE.finditer(text) if c.start("span") == spot["from"]), None)
            if clause:
                changes.append((clause.start(), clause.end(), ""))
    for start, end, new in sorted(changes, reverse=True):
        text = text[:start] + new + text[end:]
    days = (local(now, zone).date() - local(due, zone).date()).days
    if days == 1:
        text = AFTER_RE.sub("\0", text)
        text = re.sub(r"\btomorrow\s+(morning|afternoon|evening)\b", r"this \1", text, flags=re.I)
        text = re.sub(r"\btomorrow\s+night\b", "tonight", text, flags=re.I)
        text = TOMORROW_RE.sub("today", text).replace("\0", "tomorrow")
    greeting = GREETING_RE.match(text)
    if greeting:
        hour = local(now, zone).hour
        if greeting["part"].lower() != ("morning" if 4 <= hour < 12 else "afternoon" if 12 <= hour < 18 else "evening"):
            text = capital(text[greeting.end():]) or text
    if now - due >= WINDOW_S and not anew:
        text = NOW_RE.sub("", text)
    if text == squeeze(whole):
        return whole
    text = tidy(text)
    return capital(text) if whole[:1].isupper() and not cut else text


def lasting(text, due, zone):
    """The words for a card or a list, which stay up while the time runs: "in 30 minutes" becomes its clock time,
    or goes when the clock time is there already."""
    whole = str(text or "").strip()
    text = squeeze(whole)
    found = spots(text, float(due), zone)
    changes = []
    for spot in found:
        if spot["kind"] == "in":
            clause = next((c for c in IN_CLAUSE_RE.finditer(text) if c.start("span") == spot["from"]), None)
            if clause and spot.get("clock"):
                changes.append((clause.start(), clause.end(), ""))
            elif clause:
                lead = re.match(r",?\s*", clause[0])[0]
                word = "at" if re.match(r",?\s*in\b", clause[0], re.I) else "by"
                word = capital(word) if clause[0][len(lead):len(lead) + 1].isupper() else word
                changes.append((clause.start(), clause.end(), f"{lead}{word} {local(spot['at'], zone).strftime('%H:%M')}"))
        elif spot["kind"] == "have" and spot.get("clock"):
            clause = next((c for c in HAVE_CLAUSE_RE.finditer(text) if c.start() <= spot["from"] < c.end()), None)
            if clause and clause.start() > spot["sentence"][0]:
                changes.append((clause.start(), clause.end(), ""))
    if not changes:
        return whole
    for start, end, new in sorted(changes, reverse=True):
        text = text[:start] + new + text[end:]
    return capital(tidy(text)) if whole[:1].isupper() else tidy(text)


def event_in(text, sentence):
    """The event a sentence is about, as (start, how to name it), or None."""
    start, end = sentence
    part = text[start:end]
    for pattern in EVENT_RES:
        found = pattern.search(part)
        if not found:
            continue
        what = part[found.start("what"):found.end()].strip().rstrip(".,")
        first = what.split(" ", 1)[0]
        owned = first.endswith(("'s", "’s"))
        if not found["own"] and not owned and not first.isupper():
            what = what[:1].lower() + what[1:]
        return start + found.start("what"), what if owned else f"the {what}"
    return None


def action_in(text):
    """What the first sentence asks him to do, as (start and end of its object, verb, object), or None."""
    for start, end in sentences(text):
        part = text[start:end]
        greeting = GREETING_RE.match(part)
        if greeting and greeting.end() >= len(part):
            continue
        offset = greeting.end() if greeting else 0
        found = ACTION_RE.match(part[offset:])
        if not found:
            return None
        cut = OBJECT_END_RE.search(found["what"])
        what = found["what"][:cut.start()] if cut else found["what"]
        what = MINE_RE.sub("your", what.strip())
        if not what or re.search(r"\d", what) or len(what) > TEXT_MOST:
            return None
        at = start + offset + found.start("what")
        return at, at + len(what), squeeze(found["verb"]).lower(), what
    return None


def follow_up(text, due, zone):
    """(question, from when it may be asked) for a reminder whose words are over, or None to let it go. Only a
    reminder with a time of its own gets one: an event he was going to, or something to do before it."""
    text, due = squeeze(text), float(due)
    end = stale_at(text, due, zone)
    if end is None:
        return None
    timed = [s for s in spots(text, due, zone) if s["kind"] != "now"]
    doing = action_in(text)
    for spot in timed:
        event = event_in(text, spot["sentence"])
        if event and not (doing and doing[0] <= event[0] + 4 and event[0] <= doing[1]):
            return f"How was {event[1]}?", max(spot["at"] + SETTLE_S, spot["end"], end)
    if not doing or not timed or is_about(UP_RE, text) or is_about(SLEEP_RE, text):
        return None
    _, _, verb, what = doing
    if verb in ("go to", "get to"):
        return f"Did you make it to {what}?", end + SETTLE_S
    return f"Did you {verb} {what}?", end
