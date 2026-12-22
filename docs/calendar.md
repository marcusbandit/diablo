# Diablo's calendar

Two parts keep it. `hub/parts/calendar` holds a copy of the owner's own calendars, whichever service they
are at. `hub/parts/study` keeps what only Diablo knows: dated entries such as exams and deadlines, and a
study plan. Whoever asks what is coming up gets both as one.

## His own calendars

The part is on once an account is connected, and everything else works without it.

| Kind | What he gives | Reads | Writes |
|---|---|---|---|
| `caldav` | an address, a name and an app password: iCloud, Fastmail, Nextcloud, mailbox.org | yes | yes |
| `ics` | a secret iCal address | yes | no |

`DIABLO_CALENDAR_ICS` in the hub's local.env is one more `ics` account, with the id `feed`, there while the
address is. Google takes no app password over CalDAV, so its way in without a sign in is the secret address.

- **The copy** (`store.py`). `syncing.py` reads every account again after five minutes, an `ics` one after
  fifteen, and replaces the window of each calendar in one step: a month back and 400 days ahead. So a
  question never waits for the network, a calendar is never half there, and with the network down the last
  copy answers. A calendar not reached for an hour is named as such on the `[upcoming]` line, and
  the morning is then not known to be free.
- **Repeats** (`repeats.py`, `ics.py`). Every occurrence in the window is a row of its own, with its
  exceptions, extra dates and moved occurrences. A rule stands on the clock of its zone, so nine in the
  morning stays nine over both changes of the hour. A zone only the file knows, such as Outlook's
  "W. Europe Standard Time", is read from the file. A rule nobody here reads (`BYWEEKNO`, by the hour)
  keeps its first day, and the line says not every event is listed.
- **Twice the same** (`agenda.py`). Events with the same start and the same iCal id or title are one, also when
  one is Diablo's own exam. The one he may change stands for the others. What he declined is left out.
- **Keys** stand in the file of his connections (`hub/parts/connections/keyring.py`) under
  `calendar-<account>`, never in the database, an answer, a log or a prompt. A password goes only to the
  server he named and to hosts beside it, such as iCloud's `p01-caldav`.
- What a calendar says is what others wrote. Square brackets in a title become round ones on the
  `[upcoming]` line, so a title cannot pose as a note of the hub.

The routes are in docs/api.md, "Calendars".

## Dated entries

One row each in `calendar_entries`: `kind` (`exam`, `deadline`, `event`), `title`, `day`, `until` for
something over several days, `at` for a time, `ref` (the course an exam belongs to), `note` and
`unconfirmed`. The tools are `calendar_add` (an `id` changes one), `calendar_list` and
`calendar_remove`. They are kept by `hub/parts/study/calendar.py` and never go to his own calendars.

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
