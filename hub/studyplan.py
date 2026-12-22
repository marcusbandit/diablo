"""The study plan: terms, courses and the degree they add up to, with what-ifs kept beside the real one.

A plan is one document: {degree, total, note, terms: [key], courses: {key: course}}. A term is
"2030-autumn" or "2030-spring"; an autumn term holds its January period and a spring term its June
period, so January 2031 belongs to 2030-autumn. A course runs in any of SEASONS, sits in at most one
term (and, when it is known, in that term's January or June) and has one of STATES. A failed course
stays in the term it was failed in until it is placed again; the old try is then kept in `tries`.

The real plan is stored whole. A what-if is stored as what it changes: the courses and terms it adds,
removes or moves. It is laid over the real plan when it is read, so a result written into the real
plan shows in every what-if, and nothing done to a what-if can reach the real plan. Only adopt()
does that, and it keeps the plan it replaces as a what-if.

Every sum comes from totals(); none is stored.
"""

import datetime
import re

from .parts.study import store

SEASONS = ("autumn", "january", "spring", "june")
STATES = ("passed", "failed", "enrolled", "planned", "unplaced")
PLACED = ("enrolled", "planned")
HOLDS = {"autumn": ("autumn", "january"), "spring": ("spring", "june")}
PERIODS = ("january", "june")
REAL = "Real plan"
PLACE_FIELDS = ("state", "term", "period", "grade", "tries")
COURSE_FIELDS = ("code", "name", "ects", "runs", "state", "term", "period", "grade", "tries", "optional", "unconfirmed", "note")
DEGREE_FIELDS = ("degree", "total", "note")
FAIL_GRADES = ("00", "0", "-3", "ig", "ib", "em", "f", "ikke godkendt", "ikke bestået", "fail", "failed", "not passed", "absent", "no show", "ikke mødt")
MAX_NAME, MAX_NOTE, MAX_COURSES, MAX_TERMS = 80, 300, 200, 30

SEASON_WORDS = {
    "autumn": "autumn", "fall": "autumn", "efterår": "autumn", "e": "autumn",
    "spring": "spring", "forår": "spring", "f": "spring",
    "january": "january", "jan": "january", "januar": "january",
    "june": "june", "jun": "june", "juni": "june",
}
MONTHS = {"autumn": (8, 1), "spring": (2, 7)}


class PlanError(ValueError):
    pass


def flat(text, limit=MAX_NAME):
    return re.sub(r"\s+", " ", str(text if text is not None else "")).strip()[:limit].strip()


def slug(text):
    return re.sub(r"[^\w]+", "-", flat(text).lower()).strip("-")


def empty():
    return {"degree": "", "total": 0, "note": "", "terms": [], "courses": {}}


def number(value, what="ects"):
    try:
        got = float(str(value).strip().replace(",", "."))
    except ValueError:
        raise PlanError(f"{what} must be a number, not {value!r}")
    if not 0 <= got <= 1000:
        raise PlanError(f"{what} must be between 0 and 1000")
    return int(got) if got == int(got) else round(got, 2)


def tidy(value):
    return int(value) if value == int(value) else round(value, 2)


def truth(value):
    return value.strip().lower() in ("true", "yes", "1") if isinstance(value, str) else bool(value)


def seasons_of(value):
    if value is None:
        return []
    given = re.split(r"[,/+&]|\band\b|\bor\b", value) if isinstance(value, str) else list(value)
    found = set()
    for word in given:
        low = str(word).strip().lower()
        if not low:
            continue
        if low not in SEASON_WORDS:
            raise PlanError(f"no season {word!r}; use {', '.join(SEASONS)}")
        found.add(SEASON_WORDS[low])
    return [season for season in SEASONS if season in found]


def place_of(value):
    """(term key, period) from "autumn 2030", "January 2031", "2031-spring" or "F31"."""
    low = flat(value).lower()
    word, year = re.search(r"[^\W\d_]+", low), re.search(r"\d{4}|\d{2}", low)
    season = SEASON_WORDS.get(word.group(0)) if word else None
    if season is None or year is None:
        raise PlanError(f"no term {value!r}; say a season and a year, like autumn 2030 or January 2031")
    when = int(year.group(0))
    when += 2000 if when < 100 else 0
    if not 1990 <= when <= 2100:
        raise PlanError(f"no term {value!r}; the year is out of range")
    if season == "january":
        return f"{when - 1}-autumn", "january"
    if season == "june":
        return f"{when}-spring", "june"
    return f"{when}-{season}", ""


def term_rank(key):
    year, season = key.split("-")
    return int(year) * 2 + (season == "autumn")


def term_name(key):
    year, season = key.split("-")
    return f"{season.capitalize()} {year}"


def term_span(key):
    """First and last day of a term: August to January, or February to July."""
    year, season = key.split("-")
    year = int(year)
    if season == "autumn":
        return datetime.date(year, 8, 1), datetime.date(year + 1, 1, 31)
    return datetime.date(year, 2, 1), datetime.date(year, 7, 31)


def next_term(key):
    year, season = key.split("-")
    return f"{int(year) + 1}-spring" if season == "autumn" else f"{year}-autumn"


def failed_grade(grade):
    return flat(grade).lower() in FAIL_GRADES


def find(plan, said):
    """The key of the course he means, by its code or by enough of its name."""
    wanted = slug(said)
    if not wanted:
        raise PlanError("say which course, by its code or name")
    if wanted in plan["courses"]:
        return wanted
    exact = [key for key, c in plan["courses"].items() if wanted in (slug(c["code"]), slug(c["name"]))]
    if len(exact) == 1:
        return exact[0]
    near = exact or [key for key, c in plan["courses"].items() if wanted in slug(c["name"])]
    if len(near) == 1:
        return near[0]
    if near:
        raise PlanError(f"{said} could be {', '.join(title(plan['courses'][key]) for key in near[:5])}; use the code")
    return None


def title(course):
    return f"{course['code']} {course['name']}".strip()


def _settle(plan):
    """Terms in order, every placed course's term among them."""
    used = {c["term"] for c in plan["courses"].values() if c["term"]}
    plan["terms"] = sorted(set(plan["terms"]) | used, key=term_rank)
    return plan


def _named(plan, name, new):
    """The course a name without a code means: the one called exactly that, else, unless it comes with
    ECTS and so may be a new course, the only one whose name holds it."""
    same = [key for key, c in plan["courses"].items() if slug(c["name"]) == slug(name)]
    return find(plan, name) if len(same) > 1 or not (same or new) else same[0] if same else None


def put_course(plan, raw):
    """Adds a course, or changes the one it names. Found by its code, a name given with it is its new
    name. Returns (key, what happened)."""
    if not isinstance(raw, dict):
        raise PlanError("a course is an object with a code or a name")
    code, name = flat(raw.get("code"), 20), flat(raw.get("name"))
    code = code if slug(code) else ""
    if code:
        key = next((k for k, c in plan["courses"].items() if slug(code) in (k, slug(c["code"]))), None)
        if key is None and name:
            key = next((k for k, c in plan["courses"].items() if not c["code"] and slug(c["name"]) == slug(name)), None)
    else:
        key = _named(plan, name, new=raw.get("ects") is not None) if slug(name) else None
    old = plan["courses"].get(key)
    if old is None:
        if not name:
            raise PlanError(f"no course {code or 'without a name'} in the plan; give its name and ECTS to add it")
        if raw.get("ects") is None:
            raise PlanError(f"how many ECTS is {name}? give ects to add it")
        if len(plan["courses"]) >= MAX_COURSES:
            raise PlanError(f"at most {MAX_COURSES} courses")
        key = slug(code or name)
        if not key or key in plan["courses"]:
            raise PlanError(f"give {name} a code of its own")
    course = dict(old) if old else {
        "code": "", "name": "", "ects": 0, "runs": [], "state": "unplaced", "term": "", "period": "", "grade": "",
        "tries": [], "optional": False, "unconfirmed": False, "note": ""}
    course["code"] = code or course["code"]
    if name and (code or not old):
        course["name"] = name
    if raw.get("ects") is not None:
        course["ects"] = number(raw["ects"])
    if raw.get("runs") is not None:
        course["runs"] = seasons_of(raw["runs"])
    for flag in ("optional", "unconfirmed"):
        if raw.get(flag) is not None:
            course[flag] = truth(raw[flag])
    if raw.get("note") is not None:
        course["note"] = flat(raw["note"], MAX_NOTE)
    _place(course, raw, old)
    plan["courses"][key] = course
    _settle(plan)
    return key, "changed" if old else "added"


def _place(course, raw, old):
    """The course's state, term and grade after what he said, kept in step with each other. A failed
    course planned in another term or period, or given a result there, is a new try and keeps the old
    one; planned where it was failed, it is a result taken back."""
    state = flat(raw.get("state")).lower() or None
    if state is not None and state not in STATES:
        raise PlanError(f"no state {raw['state']!r}; use one of {', '.join(STATES)}")
    grade = None if raw.get("grade") is None else flat(raw["grade"], 20)
    if grade and state is None:
        state = "failed" if failed_grade(grade) else "passed"
    if grade and state not in ("passed", "failed"):
        raise PlanError(f"a {state} course has no grade yet; say passed or failed")
    if grade and state == "passed" and failed_grade(grade):
        raise PlanError(f"{grade} is not a passing grade; say failed")
    moved = None
    if raw.get("term") is not None:
        said = flat(raw["term"]).lower()
        moved = ("", "") if said in ("", "none", "unplaced") else place_of(said)
    before = course["state"]
    elsewhere = bool(moved and moved[0]) and moved != (course["term"], course["period"]) and moved != (course["term"], "")
    if state is None and moved is not None:
        if not moved[0]:
            state = before if before in ("passed", "failed") else "unplaced"
        elif before == "unplaced" or (before in ("failed", "enrolled") and elsewhere):
            state = "planned"
    again = state in PLACED or (grade is not None and (course["term"] or state == "passed"))
    if before == "failed" and elsewhere and again:
        course["tries"] = [*course["tries"], {"term": course["term"], "period": course["period"], "grade": course["grade"]}]
    if moved is not None:
        course["term"], course["period"] = moved
    course["state"] = state or before
    if grade is not None:
        course["grade"] = grade
    if course["state"] == "unplaced":
        course["term"] = course["period"] = course["grade"] = ""
    elif course["state"] in PLACED:
        course["grade"] = ""
        if not course["term"]:
            raise PlanError(f"which term is {title(course)} {course['state']} in?")
    elif old and state in ("passed", "failed") and state != before and grade is None:
        course["grade"] = ""


def remove_course(plan, said):
    key = find(plan, said)
    if key is None:
        raise PlanError(f"no course {said} in the plan")
    return plan["courses"].pop(key)


def add_terms(plan, term=None, count=1):
    """Adds one named term, or the next `count` after the last one. Returns the new keys."""
    count = int(number(1 if count is None else count, "count"))
    if not 1 <= count <= 8:
        raise PlanError("add between 1 and 8 terms at a time")
    if term:
        key = place_of(term)[0]
    elif plan["terms"]:
        key = next_term(plan["terms"][-1])
    else:
        raise PlanError("the plan has no terms yet; name the first one, like autumn 2030")
    added = []
    for _ in range(count):
        if key not in plan["terms"]:
            added.append(key)
        key = next_term(key)
    if not added:
        raise PlanError(f"{term_name(place_of(term)[0])} is already in the plan")
    if len(plan["terms"]) + len(added) > MAX_TERMS:
        raise PlanError(f"at most {MAX_TERMS} terms")
    plan["terms"] = plan["terms"] + added
    _settle(plan)
    return added


def remove_term(plan, term):
    key = place_of(term)[0]
    if key not in plan["terms"]:
        raise PlanError(f"{term_name(key)} is not in the plan")
    held = [title(c) for c in plan["courses"].values() if c["term"] == key]
    if held:
        raise PlanError(f"{term_name(key)} still holds {', '.join(held)}; move them first")
    plan["terms"].remove(key)
    return key


def set_degree(plan, raw):
    if raw.get("degree") is not None:
        plan["degree"] = flat(raw["degree"])
    if raw.get("total") is not None:
        plan["total"] = number(raw["total"], "total")
    if raw.get("note") is not None:
        plan["note"] = flat(raw["note"], MAX_NOTE)


def out_of_season(course):
    """Why a course cannot be taken where it sits, or "". Nothing is said when its seasons are unknown."""
    if course["state"] not in PLACED or not course["runs"] or not course["term"]:
        return ""
    if course["period"]:
        fits = course["period"] in course["runs"]
        where = f"{course['period'].capitalize()} of {term_name(course['term'])}"
    else:
        fits = set(HOLDS[course["term"].split("-")[1]]) & set(course["runs"])
        where = term_name(course["term"])
    if fits:
        return ""
    return f"{title(course)} sits in {where} but runs in {' and '.join(s if s in ('autumn', 'spring') else s.capitalize() for s in course['runs'])}"


def totals(plan):
    """expected is passed plus placed. unplaced leaves optional courses out: they are choices, not
    owed. short is what passed and placed courses leave missing of the degree, and left is what is
    still missing once every unplaced course is placed too."""
    sums = dict.fromkeys(("passed", "enrolled", "planned", "unplaced", "failed", "optional", "unconfirmed"), 0)
    for course in plan["courses"].values():
        ects, state = course["ects"], course["state"]
        if state in ("passed", "enrolled", "planned"):
            sums[state] += ects
            if course["unconfirmed"]:
                sums["unconfirmed"] += ects
        elif course["optional"]:
            sums["optional"] += ects
        else:
            sums["unplaced"] += ects
            if state == "failed":
                sums["failed"] += ects
    expected = sums["passed"] + sums["enrolled"] + sums["planned"]
    out = {**sums, "total": plan["total"], "expected": expected, "short": max(0, plan["total"] - expected),
           "left": max(0, plan["total"] - expected - sums["unplaced"])}
    return {name: tidy(value) for name, value in out.items()}


def warnings(plan):
    return [line for line in (out_of_season(c) for c in plan["courses"].values()) if line]


def _bundle(course):
    return {name: course[name] for name in PLACE_FIELDS}


def diff(base, plan):
    """What a what-if changes, field by field, with a course's place and state always kept
    together, beside the ones of the real plan they were chosen over."""
    courses = {}
    for key, course in plan["courses"].items():
        old = base["courses"].get(key)
        if old is None:
            courses[key] = dict(course)
            continue
        changed = {name: course[name] for name in COURSE_FIELDS if name not in PLACE_FIELDS and course[name] != old[name]}
        if _bundle(course) != _bundle(old):
            changed.update(_bundle(course), over=_bundle(old))
        if changed:
            courses[key] = changed
    return {
        "degree": {name: plan[name] for name in DEGREE_FIELDS if plan[name] != base[name]},
        "terms": [key for key in plan["terms"] if key not in base["terms"]],
        "terms_gone": [key for key in base["terms"] if key not in plan["terms"]],
        "courses": courses,
        "courses_gone": [key for key in base["courses"] if key not in plan["courses"]],
    }


def _settled_since(old, changed):
    """Whether the real plan got a result for the course after the what-if supposed something else."""
    if _bundle(old) == changed.get("over"):
        return False
    if old["state"] == "passed":
        return True
    if old["state"] != "failed" or changed["state"] not in PLACED:
        return False
    return changed["term"] == old["term"] and changed["period"] in ("", old["period"])


def overlay(base, changes):
    plan = {**{name: base[name] for name in DEGREE_FIELDS}, **changes.get("degree", {})}
    gone = set(changes.get("terms_gone", ()))
    plan["terms"] = [key for key in base["terms"] if key not in gone] + list(changes.get("terms", ()))
    dropped = set(changes.get("courses_gone", ()))
    plan["courses"] = {key: dict(c) for key, c in base["courses"].items() if key not in dropped}
    for key, changed in changes.get("courses", {}).items():
        old = plan["courses"].get(key)
        if old is None:
            if all(name in changed for name in COURSE_FIELDS):
                plan["courses"][key] = dict(changed)
            continue
        if "state" in changed and _settled_since(old, changed):
            changed = {name: value for name, value in changed.items() if name not in PLACE_FIELDS}
        plan["courses"][key] = {**old, **{name: value for name, value in changed.items() if name != "over"}}
    return _settle(plan)


def _real(rows):
    for row in rows:
        if row["is_real"]:
            return row
    return None


def _base(rows):
    row = _real(rows)
    return row["data"] if row else empty()


def _pick(rows, name):
    wanted = slug(name)
    if wanted in ("", "real", "real-plan", "the-real-plan", "main"):
        return None
    named = [row for row in rows if not row["is_real"]]
    for row in named:
        if slug(row["name"]) == wanted:
            return row
    have = ", ".join(row["name"] for row in named)
    raise PlanError(f"no what-if called {flat(name)}; " + (f"there is {have}" if have else "there are none"))


def read(name=None):
    """(shown name, is it the real plan, the plan) for the real plan or the what-if named."""
    rows = store.study_plans()
    row = _pick(rows, name)
    if row is None:
        return REAL, True, _settle(_base(rows))
    return row["name"], False, overlay(_base(rows), row["data"])


def every():
    rows = store.study_plans()
    base = _base(rows)
    out = [{"id": 0, "name": REAL, "real": True, "plan": _settle(base)}] if _real(rows) else []
    return out + [{"id": row["id"], "name": row["name"], "real": False, "plan": overlay(base, row["data"])}
                  for row in rows if not row["is_real"]]


def edit(change, name=None):
    """Runs change(plan) on the real plan or the what-if named and stores it, all or nothing.
    Returns (shown name, is it the real plan, the stored plan, what change returned)."""
    with store.study_edit() as plans:
        rows = plans.rows()
        row, base = _pick(rows, name), _base(rows)
        if row is None:
            got = change(base)
            plans.put_real(REAL, base)
            return REAL, True, base, got
        plan = overlay(base, row["data"])
        got = change(plan)
        changes = diff(base, plan)
        plans.put(row["id"], row["name"], changes)
        return row["name"], False, overlay(base, changes), got


def start_variant(name, like=None):
    """A new what-if, the same as the real plan or as another what-if until it is changed."""
    shown = flat(name, 60)
    if not slug(shown) or slug(shown) in ("real", "real-plan", "the-real-plan", "main"):
        raise PlanError("give the what-if a name of its own, like Extra year")
    with store.study_edit() as plans:
        rows = plans.rows()
        if _real(rows) is None:
            raise PlanError("there is no real plan yet to try a what-if on")
        if any(slug(row["name"]) == slug(shown) for row in rows if not row["is_real"]):
            raise PlanError(f"there is already a what-if called {shown}")
        source, base = _pick(rows, like), _base(rows)
        plans.add(shown, diff(base, overlay(base, source["data"])) if source else diff(base, base))
    return shown


def drop_variant(name):
    with store.study_edit() as plans:
        row = _pick(plans.rows(), name)
        if row is None:
            raise PlanError("the real plan is never dropped; name a what-if")
        plans.drop(row["id"])
        return row["name"]


def adopt(name):
    """The what-if becomes the real plan; the plan it replaces stays as a what-if, and every other
    what-if keeps showing what it showed. Returns (its name, the name the old plan got)."""
    with store.study_edit() as plans:
        rows = plans.rows()
        row = _pick(rows, name)
        if row is None:
            raise PlanError("name the what-if that becomes the real plan")
        old = _settle(_base(rows))
        new = overlay(old, row["data"])
        taken = {slug(r["name"]) for r in rows if r["id"] != row["id"]}
        kept = f"Before {row['name']}"
        turn = 2
        while slug(kept) in taken:
            kept, turn = f"Before {row['name']} {turn}", turn + 1
        for other in rows:
            if not other["is_real"] and other["id"] != row["id"]:
                plans.put(other["id"], other["name"], diff(new, overlay(old, other["data"])))
        plans.put_real(REAL, new)
        plans.drop(row["id"])
        plans.add(kept, diff(new, old))
        return row["name"], kept
