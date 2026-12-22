"""The calendar as one HTML page for the central card on his desktop: the degree's ECTS as a bar, what
is coming up, and every term of the plan as a block in a grid, read left to right, with its exams.

hub/parts/study/calendar.py shown_plan() and block() give it the same data the app draws. It is plain
HTML with its own CSS, so it opens with no network, and every text in it is escaped."""

import datetime
from html import escape

STYLE = """
* { box-sizing: border-box; margin: 0; }
body { font: 15px/1.4 Inter, system-ui, sans-serif; color: #d0d7dd; padding: 4px 6px 18px; font-variant-numeric: tabular-nums; }
header { display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap; }
header b { font-size: 46px; line-height: 1; color: #eef2f5; font-weight: 650; }
header span { font-size: 17px; color: #a5aeb8; }
header i { font-style: normal; margin-left: auto; color: #a98fe0; font-weight: 600; }
.bar { display: flex; gap: 2px; height: 12px; margin: 14px 0 8px; border-radius: 6px; overflow: hidden; background: #262b31; }
.key { display: flex; flex-wrap: wrap; gap: 4px 20px; margin-bottom: 16px; color: #a5aeb8; }
.key span::before, li::before { content: ""; display: inline-block; width: 9px; height: 9px; border-radius: 50%; background: var(--c); margin-right: 8px; }
.warn { color: #e0915a; margin-bottom: 6px; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 12px; margin-top: 14px; }
section { background: #181b1f; border: 1px solid #262b31; border-radius: 14px; padding: 12px 14px; min-width: 0; }
section.now { border-color: #7fb3d4; }
h2 { font-size: 16px; color: #eef2f5; font-weight: 620; display: flex; justify-content: space-between; gap: 8px; margin-bottom: 8px; }
h2 small { font-size: 14px; font-weight: 450; color: #a5aeb8; }
ul { list-style: none; padding: 0; }
li { display: flex; align-items: baseline; padding: 4px 0; }
li::before { flex: none; }
li p { flex: 1; min-width: 0; overflow-wrap: anywhere; }
li em { font-style: normal; color: #a5aeb8; margin-left: 10px; white-space: nowrap; }
li em.grade { color: var(--c); }
li.date p { color: #d8c48c; }
"""
COLOURS = {"passed": "#6fc49a", "failed": "#f29ba8", "enrolled": "#7fb3d4", "planned": "#78838f", "unplaced": "#e0915a"}
DATE = "#d8c48c"


def day_text(entry):
    first = datetime.date.fromisoformat(entry["day"])
    text = f"{first.day} {first:%b}"
    if entry["until"]:
        last = datetime.date.fromisoformat(entry["until"])
        text += f" to {last.day} {last:%b}"
    return f"{text} {entry['at']}".strip()


def _course(course):
    mark = " ?" if course["unconfirmed"] else ""
    grade = f'<em class="grade">grade {escape(course["grade"])}</em>' if course["grade"] else ""
    return f'<li style="--c:{COLOURS[course["state"]]}"><p>{escape(course["name"])}{mark}</p>{grade}<em>{course["ects"]}</em></li>'


def _titled(entry):
    return f"{entry['title']} exam" if entry["kind"] == "exam" and "exam" not in entry["title"].lower() else entry["title"]


def _date(entry):
    mark = " ?" if entry["unconfirmed"] else ""
    return f'<li class="date" style="--c:{DATE}"><p>{escape(_titled(entry))}{mark}</p><em>{escape(day_text(entry))}</em></li>'


def _block(title, rows, side="", now=False):
    return (f'<section{" class=now" if now else ""}><h2>{escape(title)}<small>{escape(str(side))}</small></h2>'
            f'<ul>{"".join(rows)}</ul></section>')


def _bar(sums):
    full = max(sums["total"], sums["expected"]) or 1
    parts = [(COLOURS[name], sums[name]) for name in ("passed", "enrolled", "planned")]
    return "".join(f'<div style="width:{100 * value / full:.2f}%;background:{colour}"></div>' for colour, value in parts if value)


def coming(calendar, most):
    """What has not ended yet, soonest first: the first of what is kept here, and all of his own calendars in the days ahead."""
    ahead = [entry for entry in calendar["entries"] if (entry["until"] or entry["day"]) >= calendar["today"]]
    own = [entry for entry in ahead if not entry.get("source")][:most]
    return [entry for entry in ahead if entry.get("source") or entry in own]


def page(calendar, plan):
    """The whole page for one plan, the real one or a what-if; plan may be None when there are only dates."""
    ahead = coming(calendar, 8)
    body = []
    if plan:
        sums = plan["totals"]
        of = f" of {sums['total']} ECTS passed" if sums["total"] else " ECTS passed"
        body.append(f'<header><b>{sums["passed"]}</b><span>{of}</span>{"" if plan["real"] else f"<i>What-if: {escape(plan["name"])}</i>"}</header>')
        body.append(f'<div class="bar">{_bar(sums)}</div>')
        key = [("passed", "passed"), ("enrolled", "enrolled"), ("planned", "planned"), ("unplaced", "to place")]
        shown = [f'<span style="--c:{COLOURS[name]}">{sums[name]} {label}</span>' for name, label in key if sums[name]]
        if sums["total"]:
            shown.append(f'<span style="--c:#545d67">{sums["short"]} short</span>')
        body.append(f'<div class="key">{"".join(shown)}</div>')
        body += [f'<div class="warn">{escape(line)}</div>' for line in plan["warnings"]]
    blocks = []
    if ahead:
        blocks.append(_block("Coming up", map(_date, ahead)))
    if plan:
        if plan["loose"]:
            blocks.append(_block("Passed", map(_course, plan["loose"]), f"{sum(c['ects'] for c in plan['loose']):g} ECTS"))
        for term in plan["terms"]:
            dates = [e for e in calendar["entries"] if term["first"] <= e["day"] <= term["last"] and not e.get("source")]
            blocks.append(_block(term["name"], [*map(_course, term["courses"]), *map(_date, dates)], f"{term['ects']} ECTS", term["now"]))
        if plan["owed"]:
            blocks.append(_block("Still to place", map(_course, plan["owed"]), f"{plan['totals']['unplaced']} ECTS"))
        if plan["optional"]:
            blocks.append(_block("Optional", map(_course, plan["optional"]), f"{plan['totals']['optional']} ECTS"))
    body.append(f'<div class="grid">{"".join(blocks)}</div>')
    return f'<!doctype html><meta charset="utf-8"><style>{STYLE}</style><body>{"".join(body)}</body>'
