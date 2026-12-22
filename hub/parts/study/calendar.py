"""Calendar: the owner's own plans over time, kept on the hub and never written to Google Calendar.

Two things are in it. Dated entries (an exam, a deadline, an event) live in calendar_entries, one row
each; a new kind is one more line in KINDS. The study plan (hub/parts/study/studyplan.py) gives it terms and
courses, the real plan and the what-ifs beside it. The panel carries both, so a client draws one
timeline; another long running plan would join it as its own key in the block, the way `study` does.

Every writing tool works on the real plan unless it names a what-if, and only study_variant adopt,
with his word for it, turns a what-if into the real plan.
"""

import datetime
import re
import time

from ... import owner, upcoming
from . import calendarpage, studyplan
from . import store
from .studyplan import PlanError, flat
from ...modules.common import ActFailed

ID = "calendar"
TITLE = "Calendar"
CACHES = ()

KINDS = {"exam": "Exam", "deadline": "Deadline", "event": "Event"}
MAX_BATCH = 80
SOON = 12
NEAR_DAYS = 7

VARIANT = {"type": "string", "description": "the what-if to use, by name; left out, the real plan"}
PLACE = "a season and a year, like \"autumn 2030\", \"spring 2031\", \"January 2031\" or \"June 2031\""

TOOLS = owner.fill_all([
    {
        "name": "study_plan",
        "description": (
            "Read {owner}'s study plan: the degree and its computed ECTS totals (passed, expected, unplaced, short of the "
            "degree), every term with its courses, what is not placed yet, courses sitting in a season they do not run in, "
            "his dated exams, and which what-ifs exist. Read it before answering anything about his courses, terms, ECTS or "
            "when he graduates, and never add ECTS up yourself. Anything marked unconfirmed is a guess; say so."
        ),
        "inputSchema": {"type": "object", "properties": {"variant": VARIANT}},
    },
    {
        "name": "study_course",
        "description": (
            "Add courses to the study plan or change them, one or several at once: put one in a term or move it (term), take it "
            "out again (term none), set a result (state passed or failed, with the grade), or fix its name, ECTS or seasons. A "
            "course is found by its code, else by its name, and fields left out stay as they are; a new one needs a name and "
            "ects. Moving a failed course to another term plans the retake and keeps the failed try. A question like \"what if I "
            "moved it to spring\" goes in a what-if (study_variant), never in the real plan."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "courses": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "code": {"type": "string"},
                            "name": {"type": "string"},
                            "ects": {"type": "number"},
                            "runs": {"type": "array", "items": {"type": "string", "enum": list(studyplan.SEASONS)},
                                     "description": "every season it runs in; a course over autumn and January has both"},
                            "term": {"type": "string", "description": f"where he takes it: {PLACE}; none takes it out of its term"},
                            "state": {"type": "string", "enum": list(studyplan.STATES)},
                            "grade": {"type": "string", "description": "the grade as it stands on his transcript"},
                            "optional": {"type": "boolean", "description": "an elective he is only considering, so it is not owed"},
                            "unconfirmed": {"type": "boolean", "description": "true when something about it is a guess; false once he confirms it"},
                            "note": {"type": "string"},
                        },
                    },
                },
                "variant": VARIANT,
            },
            "required": ["courses"],
        },
    },
    {
        "name": "study_remove",
        "description": "Take a course out of the study plan altogether, by its code or name, when he says it does not belong there. To only take it out of its term, use study_course with term none.",
        "inputSchema": {"type": "object", "properties": {"course": {"type": "string"}, "variant": VARIANT}, "required": ["course"]},
    },
    {
        "name": "study_term",
        "description": (
            "Add terms to the study plan or remove an empty one. add with no term adds the next one after the last; count 2 "
            "adds an extra year. A term holds its January or June too. \"What if I take an extra year\" starts a what-if first "
            "(study_variant start) and adds the terms there."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["add", "remove"]},
                "term": {"type": "string", "description": PLACE},
                "count": {"type": "integer", "description": "how many terms in a row to add, 1 when left out"},
                "variant": VARIANT,
            },
            "required": ["action"],
        },
    },
    {
        "name": "study_degree",
        "description": "Set what the study plan is for: the degree's name, its total ECTS, and a note on anything open about the plan as a whole.",
        "inputSchema": {
            "type": "object",
            "properties": {"degree": {"type": "string"}, "total": {"type": "number", "description": "the degree's ECTS"},
                           "note": {"type": "string"}, "variant": VARIANT},
        },
    },
    {
        "name": "study_variant",
        "description": (
            "What-ifs of the study plan, kept beside the real one and never changing it. start makes one with a short name, the "
            "same as the real plan (or as the one in from) until you change it by naming it as variant in the other study tools. "
            "drop deletes one. adopt makes it the real plan and keeps the old one as a what-if: only when {owner} has said in his "
            "own words that this is now the plan, with confirmed true."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["start", "drop", "adopt"]},
                "name": {"type": "string"},
                "from": {"type": "string", "description": "start: another what-if to begin from"},
                "confirmed": {"type": "boolean", "description": "adopt: he said this is the plan now"},
            },
            "required": ["action", "name"],
        },
    },
    {
        "name": "calendar_add",
        "description": (
            "Put a dated item in {owner}'s Diablo calendar, or change one by its id from calendar_list: an exam, a deadline or an "
            "event only you two keep. course ties an exam to a course in his study plan. This calendar lives on the hub and never "
            "touches his own calendars such as Google or Outlook; a reminder at a time still goes to add_reminder."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "integer", "description": "the entry to change; left out, a new one"},
                "title": {"type": "string", "description": "left out for an exam with a course, the course's name"},
                "day": {"type": "string", "description": "YYYY-MM-DD"},
                "until": {"type": "string", "description": "the last day when it spans several, YYYY-MM-DD"},
                "time": {"type": "string", "description": "HH:MM, when it has one"},
                "kind": {"type": "string", "enum": list(KINDS)},
                "course": {"type": "string", "description": "a course's code or name"},
                "note": {"type": "string"},
                "unconfirmed": {"type": "boolean"},
            },
        },
    },
    {
        "name": "calendar_list",
        "description": "Read the dated items in {owner}'s Diablo calendar, with their ids: what is coming from today on, or between two days.",
        "inputSchema": {
            "type": "object",
            "properties": {"from": {"type": "string", "description": "YYYY-MM-DD, today when left out"},
                           "to": {"type": "string", "description": "YYYY-MM-DD"}, "kind": {"type": "string", "enum": list(KINDS)}},
        },
    },
    {
        "name": "calendar_remove",
        "description": "Take a dated item out of {owner}'s Diablo calendar by its id from calendar_list.",
        "inputSchema": {"type": "object", "properties": {"id": {"type": "integer"}}, "required": ["id"]},
    },
])


def today():
    return datetime.date.today()


def _day(value, what="day"):
    try:
        return datetime.date.fromisoformat(flat(value, 40)).isoformat()
    except ValueError:
        raise PlanError(f"{what} must be a date like 2031-05-20, not {value!r}")


def _time(value):
    text = flat(value, 40)
    if not text:
        return ""
    got = re.fullmatch(r"(\d{1,2})[:.](\d{2})", text)
    if not got or int(got[1]) > 23 or int(got[2]) > 59:
        raise PlanError(f"time must be on the 24 hour clock, like 21:00, not {value!r}")
    return f"{int(got[1]):02}:{got[2]}"


def _id(value):
    text = str(value if value is not None else "").strip().lstrip("#")
    if not text.isdigit():
        raise PlanError("give the entry's id from calendar_list")
    return int(text)


def put_entry(raw):
    """Adds a dated entry, or changes the one whose id is given. Returns (entry, was it new)."""
    old, now = None, time.time()
    if raw.get("id") is not None:
        old = store.calendar_entry(_id(raw["id"]))
        if old is None:
            raise PlanError(f"no calendar entry {raw['id']}")
    entry = dict(old) if old else {"kind": "event", "title": "", "day": "", "until": "", "at": "", "ref": "", "note": "",
                                   "unconfirmed": False, "created": now}
    if raw.get("kind") is not None:
        kind = flat(raw["kind"]).lower()
        if kind not in KINDS:
            raise PlanError(f"no kind {raw['kind']!r}; use one of {', '.join(KINDS)}")
        entry["kind"] = kind
    if raw.get("course") is not None:
        entry["ref"] = ""
        if flat(raw["course"]):
            plan = studyplan.read()[2]
            key = studyplan.find(plan, raw["course"])
            if key is None:
                raise PlanError(f"no course {raw['course']} in the study plan")
            entry["ref"] = key
            entry["title"] = entry["title"] or plan["courses"][key]["name"]
            if not old and raw.get("kind") is None:
                entry["kind"] = "exam"
    if raw.get("title") is not None:
        entry["title"] = flat(raw["title"])
    if raw.get("day") is not None:
        entry["day"] = _day(raw["day"])
    if raw.get("until") is not None:
        entry["until"] = _day(raw["until"], "until") if flat(raw["until"]) else ""
    if raw.get("time") is not None:
        entry["at"] = _time(raw["time"])
    if raw.get("note") is not None:
        entry["note"] = flat(raw["note"], studyplan.MAX_NOTE)
    if raw.get("unconfirmed") is not None:
        entry["unconfirmed"] = studyplan.truth(raw["unconfirmed"])
    if not entry["title"] or not entry["day"]:
        raise PlanError("a calendar entry needs a title and a day")
    if entry["until"] and entry["until"] < entry["day"]:
        raise PlanError("until is before the day it starts")
    if entry["until"] == entry["day"]:
        entry["until"] = ""
    entry["updated"] = now
    entry["id"] = store.put_calendar_entry(entry, old["id"] if old else None)
    return entry, old is None


def entry_text(entry):
    when = entry["day"] + (f" to {entry['until']}" if entry["until"] else "") + (f" {entry['at']}" if entry["at"] else "")
    extra = [entry["note"]] if entry["note"] else []
    if entry["unconfirmed"]:
        extra.append("unconfirmed")
    return f"{when} {KINDS.get(entry['kind'], entry['kind'])}: {entry['title']}" + (f" ({'; '.join(extra)})" if extra else "") + f" [{entry['id']}]"


def sums_text(plan):
    t = studyplan.totals(plan)
    if not t["total"]:
        return f"{t['passed']} ECTS passed, {t['expected']} expected with what is placed, {t['unplaced']} unplaced; the degree's total is not set."
    text = f"{t['passed']} of {t['total']} ECTS passed, {t['expected']} expected with what is placed, {t['short']} short of the degree, {t['unplaced']} unplaced."
    if t["unconfirmed"]:
        text += f" {t['unconfirmed']} of the expected are unconfirmed."
    if t["left"]:
        text += f" {t['left']} are missing even with every unplaced course placed."
    return text


def course_text(course):
    bits = [f"{course['ects']} ECTS", course["state"] + (f" {course['grade']}" if course["grade"] else "")]
    if course["period"]:
        bits.append(f"in {course['period'].capitalize()}")
    if course["runs"]:
        bits.append("runs " + ", ".join(course["runs"]))
    if course["optional"]:
        bits.append("optional")
    for old in course["tries"]:
        bits.append("failed before" + (f" in {studyplan.term_name(old['term'])}" if old["term"] else "") + (f" with {old['grade']}" if old["grade"] else ""))
    if course["unconfirmed"]:
        bits.append("unconfirmed")
    if course["note"]:
        bits.append(course["note"])
    return f"- {studyplan.title(course)}: {'; '.join(bits)}"


def groups(plan):
    """The courses as a timeline: (per term, results with no term, still to place, optional ones)."""
    courses = plan["courses"].values()
    terms = [(key, [c for c in courses if c["term"] == key]) for key in plan["terms"]]
    loose = [c for c in courses if not c["term"]]
    return (terms, [c for c in loose if c["state"] == "passed"],
            [c for c in courses if c["state"] in ("failed", "unplaced") and not c["optional"]],
            [c for c in courses if c["state"] in ("failed", "unplaced") and c["optional"]])


def plan_text(name=None):
    shown, real, plan = studyplan.read(name)
    others = [row["name"] for row in studyplan.every() if not row["real"] and row["name"] != shown]
    if real and not plan["courses"] and not plan["terms"]:
        return "There is no study plan yet. Set the degree with study_degree, then add courses with study_course."
    lines = [f"{shown}{'' if real else ' (a what-if, not the real plan)'}: {plan['degree'] or 'study plan'}. {sums_text(plan)}"]
    if plan["note"]:
        lines.append(f"Note: {plan['note']}")
    lines += [f"Warning: {line}." for line in studyplan.warnings(plan)]
    terms, loose, owed, optional = groups(plan)
    if loose:
        lines += ["Passed, term not noted:", *map(course_text, loose)]
    for number, (key, held) in enumerate(terms, 1):
        first, last = studyplan.term_span(key)
        mark = ", now" if first <= today() <= last else ""
        lines.append(f"Term {number}, {studyplan.term_name(key)}{mark}, {studyplan.tidy(sum(c['ects'] for c in held))} ECTS:" + ("" if held else " empty"))
        lines += map(course_text, held)
    if owed:
        lines += ["Still to place:", *map(course_text, owed)]
    if optional:
        lines += ["Optional, not owed:", *map(course_text, optional)]
    soon = store.calendar_entries(today().isoformat())[:SOON]
    if soon:
        lines += ["Coming up:", *(f"- {entry_text(e)}" for e in soon)]
    if others:
        lines.append(f"What-ifs: {', '.join(others)}.")
    return "\n".join(lines)


def _where(shown, real):
    return "In the real plan" if real else f"In the what-if {shown}, the real plan is unchanged"


def put_courses(raws, variant=None):
    if isinstance(raws, dict):
        raws = [raws]
    if not isinstance(raws, list) or not raws:
        raise PlanError("give at least one course")
    if len(raws) > MAX_BATCH:
        raise PlanError(f"at most {MAX_BATCH} courses at a time")
    shown, real, plan, done = studyplan.edit(lambda plan: [studyplan.put_course(plan, raw) for raw in raws], variant)
    lines = [f"{_where(shown, real)}:"]
    touched = []
    for key, how in done:
        if key in touched:
            continue
        touched.append(key)
        course = plan["courses"][key]
        place = f" in {studyplan.term_name(course['term'])}" if course["term"] else ""
        grade = f" with {course['grade']}" if course["grade"] else ""
        lines.append(f"- {how} {studyplan.title(course)}, {course['ects']} ECTS, {course['state']}{grade}{place}")
        wrong = studyplan.out_of_season(course)
        if wrong:
            lines.append(f"  Warning: {wrong}.")
    return "\n".join([*lines, sums_text(plan)])


def _variant(arguments):
    action, name = arguments.get("action"), arguments.get("name")
    if action == "start":
        shown = studyplan.start_variant(name, arguments.get("from"))
        return f"Started the what-if {shown}. Name it as variant to change it; the real plan stays as it is."
    if action == "drop":
        return f"Dropped the what-if {studyplan.drop_variant(name)}."
    if action == "adopt":
        if arguments.get("confirmed") is not True:
            raise PlanError("this replaces the real plan; ask him first, then call it again with confirmed true")
        shown, kept = studyplan.adopt(name)
        return f"{shown} is the real plan now. The old plan is kept as the what-if {kept}. {sums_text(studyplan.read()[2])}"
    raise PlanError("action is start, drop or adopt")


def call(name, arguments):
    arguments = arguments or {}
    variant = arguments.get("variant")
    try:
        if name == "study_plan":
            return plan_text(variant)
        if name == "study_course":
            return put_courses(arguments.get("courses") or ([arguments] if arguments.get("code") or arguments.get("name") else []), variant)
        if name == "study_remove":
            shown, real, plan, gone = studyplan.edit(lambda plan: studyplan.remove_course(plan, arguments.get("course")), variant)
            return f"{_where(shown, real)}: removed {studyplan.title(gone)}. {sums_text(plan)}"
        if name == "study_term":
            if arguments.get("action") == "remove":
                shown, real, plan, key = studyplan.edit(lambda plan: studyplan.remove_term(plan, arguments.get("term")), variant)
                return f"{_where(shown, real)}: removed {studyplan.term_name(key)}."
            if arguments.get("action") != "add":
                raise PlanError("action is add or remove")
            shown, real, plan, added = studyplan.edit(
                lambda plan: studyplan.add_terms(plan, arguments.get("term"), arguments.get("count")), variant)
            return f"{_where(shown, real)}: added {', '.join(map(studyplan.term_name, added))}."
        if name == "study_degree":
            shown, real, plan, _ = studyplan.edit(lambda plan: studyplan.set_degree(plan, arguments), variant)
            return f"{_where(shown, real)}: {plan['degree'] or 'the degree'}. {sums_text(plan)}"
        if name == "study_variant":
            return _variant(arguments)
        if name == "calendar_add":
            entry, new = put_entry(arguments)
            return f"{'Added' if new else 'Changed'}: {entry_text(entry)}."
        if name == "calendar_list":
            first = _day(arguments["from"], "from") if arguments.get("from") else today().isoformat()
            last = _day(arguments["to"], "to") if arguments.get("to") else None
            rows = store.calendar_entries(first, last, arguments.get("kind"))
            return "\n".join(f"- {entry_text(e)}" for e in rows) or "Nothing in the calendar there."
        if name == "calendar_remove":
            entry = store.calendar_entry(_id(arguments.get("id")))
            if entry is None:
                raise PlanError(f"no calendar entry {arguments.get('id')}")
            store.remove_calendar_entry(entry["id"])
            return f"Removed: {entry_text(entry)}."
    except PlanError as error:
        return f"not done: {error}"
    raise LookupError(name)


def act(action, args):
    raise ActFailed(f"the calendar has no action {action}")


def _course(course, key):
    return {"key": key, **{name: course[name] for name in studyplan.COURSE_FIELDS}, "warning": studyplan.out_of_season(course)}


def shown_plan(row):
    plan = row["plan"]
    keys = {id(course): key for key, course in plan["courses"].items()}
    draw = lambda held: [_course(course, keys[id(course)]) for course in held]
    terms, loose, owed, optional = groups(plan)
    blocks = []
    for number, (key, held) in enumerate(terms, 1):
        first, last = studyplan.term_span(key)
        blocks.append({"key": key, "name": studyplan.term_name(key), "number": number, "first": first.isoformat(),
                       "last": last.isoformat(), "now": first <= today() <= last,
                       "ects": studyplan.tidy(sum(c["ects"] for c in held)), "courses": draw(held)})
    return {"id": row["id"], "name": row["name"], "real": row["real"], "degree": plan["degree"], "note": plan["note"],
            "totals": studyplan.totals(plan), "warnings": studyplan.warnings(plan), "terms": blocks,
            "loose": draw(loose), "owed": draw(owed), "optional": draw(optional)}


def beside():
    """What his own calendars have in the days ahead, as entries: a number below zero for an id, and where each is from."""
    found = [entry for entry in upcoming.dated(today(), today() + datetime.timedelta(days=NEAR_DAYS)) if entry.get("source")]
    return [{"id": -at, "ref": "", **{name: entry.get(name) or "" for name in ("kind", "title", "day", "until", "at", "note", "source")}, "unconfirmed": bool(entry.get("unconfirmed"))}
            for at, entry in enumerate(found, 1)]


def block():
    own = [{name: e[name] for name in ("id", "kind", "title", "day", "until", "at", "ref", "note", "unconfirmed")} for e in store.calendar_entries()]
    return {"kind": "calendar", "title": TITLE, "today": today().isoformat(), "kinds": KINDS,
            "entries": sorted(own + beside(), key=lambda entry: (entry["day"], entry["at"])),
            "study": {"plans": [shown_plan(row) for row in studyplan.every()]}}


def screen(name=None):
    """The calendar as show_on_screen takes it: the large card with the page for the plan named."""
    shown, real, _ = studyplan.read(name)
    whole = block()
    plan = next((p for p in whole["study"]["plans"] if p["name"] == shown and p["real"] == real), None)
    if plan is None and not whole["entries"]:
        raise PlanError("the calendar is empty; there is no study plan and no dated item yet")
    return {"title": (plan["degree"] if plan else "") or TITLE, "size": "large", "html": calendarpage.page(whole, plan)}


def panel(section):
    """The calendar block for app/, then plain lists of the real plan for a client that cannot draw it."""
    whole = block()
    blocks = [whole]
    soon = [e for e in whole["entries"] if (e["until"] or e["day"]) >= whole["today"]][:SOON]
    if soon:
        blocks.append({"kind": "list", "title": "Coming up", "icon": "calendar", "items": [
            {"title": e["title"], "detail": e.get("source") or KINDS.get(e["kind"], e["kind"]), "trailing": f"{e['day']} {e['at']}".strip()} for e in soon]})
    for plan in whole["study"]["plans"]:
        if plan["real"]:
            rows = [(term["name"], term["courses"]) for term in plan["terms"]] + [("Still to place", plan["owed"])]
            blocks += [{"kind": "list", "title": name, "icon": "calendar", "items": [
                {"title": studyplan.title(c), "detail": f"{c['ects']} ECTS", "trailing": c["grade"] or c["state"]} for c in held]}
                for name, held in rows if held]
    return blocks
