# Diablo's calendar

Two parts keep it. `hub/parts/calendar` holds a copy of the owner's own calendars, whichever service they
are at. `hub/parts/study` keeps what only Diablo knows: dated entries such as exams and deadlines, and a
study plan. Whoever asks what is coming up gets both as one.

## His own calendars

The part is on once an account is connected, and everything else works without it.

| Kind | What he gives | Reads | Writes |
|---|---|---|---|
| `caldav` | an address, a name and an app password: iCloud, Fastmail, Nextcloud, mailbox.org | yes | yes |
| `google` | a sign in, with an app of his own | yes | yes |
| `outlook` | a sign in, with an app of his own | yes | yes |
| `ics` | a secret iCal address | yes | no |

`DIABLO_CALENDAR_ICS` in the hub's local.env is one more `ics` account, with the id `feed`, there while the
address is. Google takes no app password over CalDAV, so its way in without a sign in is the secret address.

### Signing in at Google and Microsoft

Neither lets an app register itself, so he makes one there once and gives the hub what it goes by
(`signing.py`). What the ways cost him, and why it is this one:

| Way | Steps | Writes | |
|---|---|---|---|
| an app of his own, Google's "Personal mode" | one page at Google, then sign in | yes | taken |
| an app in testing at Google | the same and a consent screen | yes | signs him out every 7 days |
| a device code | the same app | no | Google leaves calendars out of it |
| Google's own MCP server | the same app | yes | no fewer steps |
| an app password over CalDAV | | | Google takes none |
| a secret iCal address | copy one address | no | there as `ics` |

An app in Personal mode lets in only the account that made it, so each Google account has its own. It needs no
check by Google. The 7 day limit is of apps in testing with outside users, which this is not. Google's pages do
not say so of Personal mode in as many words, so the hub also tells him once when a sign in ends, and signing in again keeps
his app. At Microsoft it is a public app without a secret, since those run out, and one app serves every account of
his. Registering one needs a directory, which a private Microsoft account without Azure has to make first.

- The rest is the sign in of his connections (docs/connections.md): PKCE, tokens in the keyring, renewed before they
  end. `signin.opened` starts it for an app that is known, and a sign in ends only at the page of the part that
  began it.
- The way back is the hub's own page when he has the web app open over https, and then his app at Google is of the kind
  "web". Otherwise it is an address on 127.0.0.1 that nobody answers, he pastes it, and the kind is "desktop".
  Signing in again goes the way his app knows.
- Signing in with an account that is there already keeps it as one. Its old tokens are not handed back then, since Google
  ends the new ones along with them. The same goes for a sign in that fails while an account stands on the same app. Removing an
  account does hand them back.
- He is asked to see and change events and to see the list of calendars, nothing else of his account.

### The copy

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
  server he named; iCloud alone may pass it on to another host of its own, such as `p01-caldav`.
- **The way into an online meeting** is a field of its own at Google, at Outlook and in calendar files. It is put at the end of the note when it
  stands nowhere else, so it is found with the event (docs/meetings.md).
- What a calendar says is what others wrote. Square brackets in a title become round ones on the
  `[upcoming]` line, so a title cannot pose as a note of the hub. An invitation he has not answered is there without its title.
  A look at an event somebody else made marks the turn (hub/outside.py), so a change in it is held to his own words.

### What Diablo does in them

`calendar_agenda` and `calendar_find` read the copy, his exams and deadlines with it. `calendar_create`, `calendar_move`,
`calendar_cancel` and `calendar_answer` go to the hub (`POST /v1/calendars/wishes`), which alone has the keys.

- An event only he is in changes on his plain words. One with somebody else in it waits on a card, since they get
  a mail: who gets it, what it was and what it will be (`doing.py`). A short yes in the chat counts as a tap on it.
- The event is read again at its service before it is judged or touched. So somebody who joined since the last read
  counts, and what is written counts only for the event as it was read then: Google, CalDAV and Outlook get its tag
  (`If-Match`), and a CalDAV server without a firm tag is asked once more. Outlook takes no tag with an answer. For a repeat the tag is that of the
  whole of it, so at Google and Outlook a guest added to one occurrence in the seconds before the write is not seen. After his yes the wish is worked out once more,
  and when it no longer says what the card said, nothing is done and he is told. A service that cannot be reached
  leaves the card up.
- An event somebody else called cannot be moved, and taking it out declines it.
- One of a repeat is changed alone unless he says all of them. All of them can get another time of day, title, place or note, or
  go; for another day of the week he makes a new one. Before all of them are touched everybody in any of them is looked up, so
  a guest in one occurrence puts the whole of it on a card. How far they move is counted from the time the repeat
  itself has that day, in the zone it is kept in (`windowszones.py` knows Windows' names); an unknown zone is refused.
  An occurrence that was moved before is named on the card: on CalDAV it gets the new time of day too, and Google and
  Outlook do as they see fit. A new title, place, note or guest goes into every occurrence.
- A note that is longer than what the hub holds of it is not replaced.
- When no answer comes to a write nobody knows if it was carried out. The copy is read again, and unless that shows it, he is told
  to look first instead of that it failed.
- On a CalDAV server only the lines meant are written, and everything else in the file stays as it was
  (`icswrite.py`). The server sends the mails, as iCloud and Fastmail do.

Once a Google account is signed in here and can be written to, his sessions go without the claude.ai Google Calendar
connector (`leaving.py`, hub/connectors.py): it is not loaded, not named in a pack and refused if it shows up. Until then, when
that sign in ends, and on the standby, which can write to none of them, it is there as before. The hub cannot see whose
account the connector has. When it is another one of his he keeps it with "Uses Google Calendar through Claude too" in Settings
(`calendar.connector`). A session that runs already keeps what it began with.

### Where he sees them

- **Calendars** in the web app (`web/src/views/parts/calendars.tsx`, `web/src/views/calendars`). It is there before anything is
  connected and walks him through it: the ways there are, then each step with the page to open, and a check at once.
  After that it shows the days ahead in one, and each account with its calendars, their colours and a switch for each.
- **Today** has the next thing with a time today or tomorrow (`panel.py`).
- **The Calendar room** of the study part shows the next seven days of his own calendars among his exams and
  deadlines. Those rows carry a `source`, are not his to change there and count for no term.
- **`upcoming.dated`** is what all of them read, so they never differ.

### What they tell of

Work he asked for can start on `calendar.new`, `calendar.changed` (moved, canceled or something else) and `calendar.soon`, a
quarter of an hour before (`triggers.py`, `telling.py`, hub/happened.py). `store.replace` says what each read found next to the one
before it, and `news.py` makes the news out of that:

- A repeat is one piece of news however many of its times differ, and the text says whether it is only one of them.
- The same change in a second calendar is not told again, and an event that went from one calendar to another was moved.
- The first read of a calendar is none, nor is what changed while it was switched off, what is over, or a day that only now
  came into the copy. While some of a calendar cannot be read, an event that is missing from it is not said to be canceled.
- What Diablo changed himself is none. Its names are noted right before the write and forgotten once the copy has it, so what
  somebody does to it after that is told. After a write without an answer they stay for half an hour.
- What was not taken in is told again the next minute, with the same key.

What these say is what somebody else wrote, so none is `proven`. `who` is the address of whoever created the event, and the text has the name with it; it is empty
when that is him and "not known" when the calendar does not say.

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
