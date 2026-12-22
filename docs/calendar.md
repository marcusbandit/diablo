# Diablo's calendar

Plans over time that the hub keeps itself (`hub/parts/study/calendar.py`). It never reads or writes
Google Calendar. Two things are in it so far: dated entries, and a study plan.

## Dated entries

One row each in `calendar_entries`: `kind` (`exam`, `deadline`, `event`), `title`, `day`, `until` for
something over several days, `at` for a time, `ref` (the course an exam belongs to), `note` and
`unconfirmed`. The tools are `calendar_add` (an `id` changes one), `calendar_list` and
`calendar_remove`.

Entries in the next day also ride on the `[upcoming]` line of every turn of his (hub/upcoming.py, docs/proactive.md "The morning's plan").

Another kind of entry is one more line in `KINDS`, and a name for it in `app/src/strings.ts`
(`calendar.kinds`). The app draws a kind it has no name for as well.

## The study plan

`hub/parts/study/studyplan.py` holds the model. A plan is one JSON document in `study_plans`: the degree, its
total ECTS, a note, the terms and the courses.

- A **term** is an autumn (August to January, its January period in it) or a spring (February to July,
  its June period in it). "January 2031" is therefore a place in autumn 2030.
- A **course** has a code, a name, ECTS, the seasons it runs in (`autumn`, `january`, `spring`, `june`,
  any of them), a state, and a term once it is placed. `optional` marks an elective that is only
  considered; `unconfirmed` marks a guess.
- The **state** is `passed`, `failed`, `enrolled`, `planned` or `unplaced`, and it follows what he
  says: a grade makes a course passed or failed, a term makes an unplaced one planned, and
  another term or period for a failed one plans the retake and keeps the old try in `tries`.

Nothing that can be computed is stored. `totals()` answers:

| Sum | Meaning |
|---|---|
| `passed`, `enrolled`, `planned` | ECTS in that state |
| `expected` | those three together: what he ends with if all of it goes well |
| `unplaced` | failed and unplaced courses that still need a term, electives left out |
| `optional` | the electives |
| `unconfirmed` | how much of `expected` is marked as a guess |
| `short` | the degree's total less `expected` |
| `left` | what would still be missing with every unplaced course placed too |

`warnings()` lists every enrolled or planned course that sits in a season it does not run in. A
course whose seasons are not known gives none.

## What-ifs

"What if I take an extra year" is a what-if: a plan with a name of its own, beside the real one.
It is stored as the differences from the real plan and laid over it when it is read, so:

- nothing done to a what-if can change the real plan;
- a change to the real plan, such as a result, shows in every what-if that did not decide otherwise
  about that course;
- a result that comes in after a what-if moved the course wins there too, unless the what-if already
  retakes it later. A what-if about a result that was already in (`over`) keeps its own answer;
- `study_variant` `adopt` is the only way a what-if becomes the real plan. It needs `confirmed`, which
  Diablo gives only after the owner said so, and the plan it replaces stays as "Before <name>".

Every study tool takes `variant`; without it, it means the real plan. An edit is one database
transaction, so a batch with one bad course stores nothing, and the MCP server and the hub cannot
lose each other's writes.

## Where it shows

- **The app**: the Calendar room (`app/app/calendar.tsx`), from the panel's `calendar` block
  (docs/api.md). Changes are said to Diablo; a line sent from the room names the what-if on screen.
- **The desktop**: `calendar_show` opens it in the central card as an HTML page
  (`hub/parts/study/calendarpage.py`), through the same route as `show_on_screen`.
- **Other clients** show the plain `list` blocks beside the `calendar` block.

From his locked desk these tools wait, since grades are in them (`hub/lockguard.py`).
