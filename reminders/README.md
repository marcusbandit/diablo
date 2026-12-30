# diablo-reminders

Durable reminders for Diablo, the owner's butler agent on the hub box. Diablo sets a
reminder with a tool call, and at the due time a small systemd unit sends it to
the owner's app in Diablo's voice, through the hub, with Telegram as the fallback
while the hub is down. The reminders live in sqlite on disk, so restarting
diablo-hub.service, a crash or a Pi reboot loses nothing and repeats nothing.

Before this, Diablo could only remind through a session cron job, which lived in
the hub's memory and died with every restart.

## How it fits together

```
Diablo (claude session in diablo-hub)
  └ MCP server hub/mcp_server.py
      └ add_reminder / list_reminders / update_reminder / cancel_reminder
          └ hub/parts/reminders/reminders.py runs `remind --json ...`
              └ ~/.local/state/diablo/reminders.db   (sqlite, WAL)
                    ▲
diablo-reminders.service (systemd user unit, own process)
  └ `remind run`: claims due reminders, hands them to the hub's POST /v1/notify
                 (the app, and a ping on the phone); the hub's Telegram bot only
                 while the hub cannot be reached
```

- Store: `~/.local/state/diablo/reminders.db`, overridden by `REMIND_DB`.
- The app: each reminder goes to the hub's `POST /v1/notify` with kind `reminder`
  and the delivery's own client id, using the hub's `hub_token` from
  `config.toml` and `REMIND_HUB_URL`, else `DIABLO_HUB_URL`, else `DIABLO_HUB_BIND` on port 8755, from the box's local.env. The hub stores it in the main
  conversation, pings the phone, shows it as a card on the desktop and says it
  there (hub/parts/reminders/duereminders.py, Due reminders in docs/proactive.md). A repeat of
  the same client id is stored, pinged and said once. "sent" here means the hub
  took it; `list_reminders` with `include_past` adds what came of it.
- Telegram, the fallback: when the request never reaches the hub (no URL, no
  token, refused, no route, a connect timeout) or the hub refuses the token
  (401, 403), the reminder goes straight to Telegram instead. A hub that got
  it but keeps failing (another error, a read that timed out) is tried three
  times or for two minutes, whichever ends first, and then Telegram takes it,
  so a reminder is never dropped. The scheduler reads `telegram_bot_token` and `telegram_chat_id` from
  the hub's `diablo.db` settings at every send, the same values the hub's
  `notify` tool uses, with the hub's `config.toml` as the fallback for the token.
  After a send it adds the message to the hub's history as `notify` does, so
  Diablo knows what it said when Marcus answers.
- The unit is independent of diablo-hub.service. Restarting the hub does not
  touch it; restarting it does not touch the hub.

## Tasks

A reminder can be a task instead: something Diablo does himself at the due time, such as "mail
Jorbis in five hours". Set it with `add_reminder` and `task: true`, or `remind add --task`. At the
due time the scheduler hands the instruction to the hub (`POST /v1/scheduled`, the hub's own
`hub_token` from `config.toml`), which runs it as a brain turn in the main conversation and sends
Marcus the result in the app. The hub answers at once and works in the background, so
a long task never holds up a reminder.

Tasks keep every guarantee below. The delivery id is the request's `client_id`, and the hub runs
each `client_id` once, so a retry after a lost answer never runs a task twice. A hub that is down is
an ordinary failed send and is retried with the same backoff.

## Messages

A reminder can also be a message of his own, sent to Diablo at that time: `remind add --message`. It goes
the same road as a task, `POST /v1/scheduled`, with his words as they are.

## Changing one that is set

- `remind edit <id>` with `--text`, `--due`, `--repeat`. A bare clock time (`--due 08:00`) keeps the day it
  repeats on. A single one that is done can be given a new time and is on again.
- `remind pause <id>` and `remind resume <id>`. Nothing comes due while it is paused, an occurrence that had come due and
  never went out is let go, and resuming carries on from the next time ahead. A paused one is not in
  `remind list`; `--paused` adds them.
- `remind now <id>` makes one more occurrence, due now, through the same claim and delivery as any other. The
  series keeps its own next time, and a single one is done with it. It refuses while one is on its way. The
  scheduler notices the change within a second.

`remind when <due> --repeat <cadence>` prints the next times that would give and sets nothing. With
`--id <id>` it is what that change to an existing one would come to, `<due>` left out keeps its time.

`remind --json overview` is what the hub reads: every schedule that can still run with its `options` (a small
JSON object the store only carries), and what came due in the last 30 days with what became of it.

## Conditions

Every reminder carries what has to hold before it may reach him. A task or a message has none and runs on time.

| condition | what it means | a new one gets |
| --- | --- | --- |
| `awake` | he is up | on, off for a wake-up |
| `home` | he is home, the section below | off |
| `done` | it goes unsaid once he has done what it asks | on |
| `late` | how late it may still come: `auto`, `never` too late, or a number of minutes | `auto` |

`late auto` drops one whose own words are over (`moments.py`) and one that repeats when its day is past. A single chore
that names no time waits until he has seen it.

`remind only <id>` shows them, `--awake`, `--home` and `--done` with `on` or `off` and `--late` change them, and `remind add`
takes the same. A store from before there were conditions gets them when it is opened: only the new column is written, the
text, the times and the repeats stay as they are.

The scheduler judges `late` at every try. It sends the rest along, and the hub looks before each time it says, shows or pings
the reminder (`hub/parts/reminders/conditions.py`). A hub that answers `skipped` ends that occurrence: it is marked `dropped` with
the reason. While the hub is down, the Telegram fallback makes no sound between 23:00 and 09:00, except for a wake-up.

`remind did <id>` is for one he has done already. What was on its way goes, a single one is done with it, and of a series the
one still to come today is left out.

## Its purpose

Every reminder keeps why it exists beside its text and its time (`diablo_reminders/purpose.py`): the goal, what it hangs on, what
makes a time good or bad, and the limits no judgement may break.

| field | what it holds |
| --- | --- |
| `why`, `relates`, `timing` | the goal, what it goes with, and the wishes about its time, in words |
| `room_min` | how far it may move from its own time. 0 means the minute itself matters |
| `not_before`, `not_after` | clock limits on its own day, a night up to 04:00 counted with the day before |
| `apart_of`, `apart_min` | never sooner than that long after the last logged thing of that name |
| `place` | where he can do it: `home`, `desk`, `shop`, `out` or `anywhere` |
| `critical` | it is worthless later, so it comes at its minute wherever he is |
| `by` | `asked` while only the goal is known, `read` once the hub has worked out the rest |

`remind add --why` gives the goal and `remind why <id>` shows it all, with why the last one came when it did. The hub reads the rest
from the words, the talk it was set in and how it went before, for old ones too. New words for a reminder have it read again.

`remind move <id> <due> --because <reason>` has one occurrence come at another time. The series goes on from the time it had, a
moved one never reaches the time after it, and `remind list` says from when it was moved and why. The hub does this when his day
slips (The day slips, in docs/proactive.md). A reminder that may move waits up to ten minutes for a hub that cannot be reached
before Telegram takes it, since only the hub can judge it. One whose minute matters goes there at once.

## A question after a promise

A row with the source `promise` is the question the hub asks once after he said he would do something soon
(`hub/parts/reminders/promises.py`). It is kept here so a restart never loses it, and only `remind list --all` shows it.

## Where he can do it

A reminder he can only do at home waits until he is there (Where he can do it, in docs/proactive.md). The hub reads that from its
words and keeps it in the purpose as `place`. `remind home <id> on`, or `remind add --home-only`, says "only at home" whatever was
read, and `remind home <id> off` says "wherever I am".

While he is out the hub answers `held` with when to ask again, and the delivery stays pending: a restart keeps it, and cancelling
the reminder ends it. One that repeats is dropped when its day is over (04:00) or when it comes round again, a single one
after a week, and one about going to bed after six hours. Telegram never gets one that waits for home, because nothing there knows
where he is. A held one never shifts the series. Tasks and messages wait for nothing.

## Times, recurrence and DST

All times are wall clock times in the owner's zone: `DIABLO_TIMEZONE` from the box's local.env, else the box's own.
A reminder set while another zone was written there keeps the moment it comes next, and
its clock time in the new zone from then on. A reminder keeps its wall
time, and the UTC instant is worked out per occurrence, so a daily reminder at
13:00 stays at 13:00 across both DST switches.

- Recurrence: `none`, `hourly`, `daily`, `weekly` (on the weekday of the first time),
  `weekdays` (Monday to Friday; a weekend start moves to Monday), `every 3h` (any number of `m`, `h` or `d`),
  `cron 0 9 * * 1-5` (five fields, names such as `mon` allowed) and `manual`, which only `remind now` runs.
  Nothing repeats more often than every 15 minutes.
- An interval of an hour or less counts real time, so it also runs in the hour that comes twice in autumn. A longer
  one, and cron, keeps its clock times.
- A time in the spring gap, such as 02:30 on the last Sunday of March, fires an
  hour on, at 03:30.
- A time in the autumn overlap, such as 02:30 on the last Sunday of October,
  fires once, at the first 02:30, summer time.
- Due strings: `2026-11-08T13:00`, `2026-11-08 13:00`, ISO with an offset or
  `Z`, a clock time `13:00` (the next time it comes round), or relative `+20m`,
  `+1h30m`, `+2d`. Without an offset it is in the owner's zone.
  `now` only goes with `manual` and `cron`, which bring their own times.

What Marcus hears or reads about the next turn is plain words, all from `schedule.coming`: "later today" or
"tonight", "tomorrow", "on Thursday" within the week, "next Monday" a week on, and a short date such as
"on 4 January" further off. Days are the owner's calendar days. `--json` rows carry them as `next_words`. The exact
date and time stay in `next`, `next_local`, `remind list` and the confirmation of `remind add`.

A reminder goes out in its own words with nothing around them. Only one that comes more than two minutes late says when it
was due: "This was due at 17:08: Water the plants."

## Firing exactly once

Each occurrence goes through two committed steps:

1. Claim. In one `BEGIN IMMEDIATE` transaction the scheduler inserts a
   delivery row for the occurrence and moves the reminder to its next
   occurrence, or marks a one-off done. A unique key on (reminder, due time)
   means no occurrence can be claimed twice, even by two processes. A file
   lock also keeps a second `remind run` from starting at all.
2. Deliver. It marks the attempt `sending`, hands it to the hub (or, with the
   hub unreachable, Telegram), then marks it `sent`.

Missed reminders: whatever came due while nothing ran is claimed on startup and
sent late, saying when it was due, with any time left counted from now. One
whose moment has passed (`moments.py`: a meeting that is over, a wake-up from this
morning) never goes out with its own words. It is marked `dropped`, or, when it was
about an event or a deadline, goes to the hub alone with one question about how it went. A recurring reminder that came due
several times while the Pi was down is sent once, for the most recent missed
time, as long as that day is not over; the series then carries on from the
next future time.

A task or message that repeats is caught up on in the same way when only the hub was away: a new occurrence
takes the place of the ones still waiting, so he gets one run and it says how many times passed. It runs up to a week late.
A single message goes out late too, up to a week. A single task more than two hours late is not run: he hears that it
was missed.

When a send fails (the hub answers badly or too late, or the Telegram fallback
is down or refusing), the delivery goes
back to pending and is retried with backoff: 30 s, doubling, at most 30 min
apart, longer if Telegram asks for it with `retry_after`. A message that only
gets through after more than two minutes says it is late. After 24 hours of
failures (a week for a task or message) it is marked `failed` and stays visible in `remind list --all`.
Cancelling a reminder also stops a delivery that is waiting for a retry.

A hub that got the request but answered badly or timed out is retried through
the hub first: the client id makes the retry a no-op there, so a reminder it
stored lands once. Only when it keeps failing past that short window does
Telegram take it, which can show a reminder twice if the hub had stored it
after all; that trades a rare duplicate for never dropping one. The other gap
is on the Telegram fallback itself: Telegram has no idempotency key, so if the
process dies in the instant after Telegram accepted a message and before the
`sent` mark is written, the outcome is unknown. Recovery treats `sending` as
not sent and retries it once on the next start. That trades a rare duplicate
for never silently losing a reminder, which is the right way round for a
reminder.

The Pi has no real time clock. Until NTP syncs after a boot the clock runs
behind, never ahead, so a reminder can only be late, never early.

## The remind CLI

```
remind add 2026-11-08T13:00 "Time to go home and make dinner"
remind add 08:30 "Stand up" --repeat weekdays
remind add +20m "Check the oven"
remind list            # active ones
remind list --all      # with done, cancelled and how their last delivery went
remind add now "Sort the notes" --task --repeat "cron 0 9 * * 1-5"
remind edit 3 --due 08:00
remind pause 3         # and resume 3
remind now 3           # one run at once
remind home 3 on       # only when he is home, off to undo
remind only 3 --late 60    # its conditions
remind did 3           # he has done it
remind why 3           # what it is for, and why it came or comes when it does
remind move 3 01:00 --because "the first was late"    # this one time only
remind cancel 3
remind run             # the scheduler loop, what the unit runs
```

`--json` before the command prints JSON, which the hub shim uses. zsh
completion is `_remind` in `~/.local/share/zsh/site-functions`, bash completion
in `~/.local/share/bash-completion/completions/remind`; both complete
subcommands, `--repeat` values and, wherever one is asked for, the live reminder ids.

## Install on the hub box

```
deploy/install.sh            # the hub box: DIABLO_PI, else the hub in DIABLO_FLEET
deploy/install.sh hubbox     # or name the ssh host
```

It copies the code to `~/.local/lib/diablo-reminders`, writes the
`~/.local/bin/remind` wrapper and both completions, installs
`deploy/diablo-reminders.service` as a systemd user unit (the hub's user has linger,
so it starts at boot), enables and restarts it. It needs no sudo, keeps the stored
reminders, and leaves diablo-hub alone. Running it again updates in place.

Logs: `journalctl --user -u diablo-reminders`.

## Wiring the tools into Diablo

The hub carries the tools itself, as the reminders module in `hub/parts/reminders/reminders.py`. It runs
`remind --json`, hands back the sentence it prints and lists the upcoming reminders in the Home
panel of the app. A missing install comes back as a plain error. The charter tells Diablo that
every remind me order goes to `add_reminder`, never a session cron job. It ships with the hub
through `deploy/ship-hub.sh`.

| tool | arguments |
| --- | --- |
| `add_reminder` | `text`, `due` (ISO like `2026-11-08T13:00`, or `+20m`), `recurrence` (`none`, `daily`, `weekly`, `weekdays`), `home_only`, `awake`, `why` |
| `update_reminder` | `id`, `home_only`, `awake`, `late_minutes`, `did`, `why` |
| `list_reminders` | `include_past` (optional) |
| `cancel_reminder` | `id` |

## Tests

```
python3 -m unittest discover -s tests -t .
```

Standard library only. They cover due time parsing, recurrence, both DST
switches, restart recovery at every point of a delivery, exactly once firing
with concurrent schedulers, retries and backoff, the scheduler as a real
process killed with SIGKILL and started again, the CLI and the hub shim.
