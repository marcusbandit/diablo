# Sync with the hub boxes

The training data lives on the desktop box and is mirrored to the standby box and the Pi by Syncthing, so
the Diablo hub on either box can show it and add to it, and the app shows it from the hub. Two
folders, and every file in them has one writer, so nothing ever conflicts:

| folder id | path on every box | desktop box | standby box | Pi | what |
| --- | --- | --- | --- | --- | --- |
| `pushup` | `~/.local/state/pushup` | send only | receive only | receive only | `log.jsonl` and `overview.json` |
| `pushup-inbox` | `~/.local/state/pushup-inbox` | receive only | send and receive | send and receive | training and sets from other devices |

The standby box and the Pi also pass the files on between each other, so the Pi stays current from
the standby box while the desktop box is off. The Diablo hub writes its own inbox file,
`diablo-<hostname>.jsonl`, through its `workout_log` tool (hub/parts/workout/workout.py).

`pushup` carries an allow-list `.stignore` on both boxes, so the daemon's own state files
(`next_due`, `day_start` and the rest) stay local:

    !/log.jsonl
    !/overview.json
    *

`pushup sync` writes the overview at once and lists what the inbox holds.

## log.jsonl

One JSON object a line, appended by pushup on the desktop box only. Never edit it from elsewhere.

- A card's set: `{"ts", "exercise", "reps", "did", "result"}`, plus `session_id` and `set_no` when
  the card is a session of several sets, and `swapped`, the moves he tabbed past on that card.
  A few lines from December 2026 carry a `circuit` id, from when moves shared a session. `reps` is the goal, `did` what got done;
  `result` is `done`, `skip`, `pass` (a rest day or bonus card let go, never held against you) or `lost`
  (the card died). Holds count seconds.
- A set logged by hand: `{"ts", "exercise", "did", "result": "manual", "source"}`.
- A part that hurts: `{"ts", "result": "hurt", "part", "spots"}`, and `"result": "healed"` when it's
  better. `part` is `push`, `pull`, `legs` or `core`; `spots`, when they were picked, is a list of
  `[muscle, side]` pairs like `["triceps", "left"]`, side being the person's own left or right.
- Training: `{"ts", "result": "session", "activity", "minutes", "effort", "source"}`. `effort` is `easy`,
  `normal` or `hard`.

Exercise and activity names are the keys of `EXERCISES`, `STRETCHES` and `ACTIVITIES` in `catalog.py`,
which also maps each to the muscles it works.

## overview.json

Rewritten after every log line and every 15 minutes by the daemon, so a reader needs none of
pushup's rules. `schema` goes up when a field changes meaning.

- `schema`: 1. `generated`: unix time. `day`: the date the day counts as; a day runs until 07:00.
- `mode`: `mixed` or `challenge`. `day_ends` is the hour the day's cards stop, `earliest` the time (`12:00`) they start.
- `today`: `sets`, `line` (the day in words: "10 sets: 99 push-ups in 7 sets, ..."), `trained` (sessions).
- `streak`: days in a row with a set or training. `last`: the last set, `{ts, exercise, did}`.
- `week`: the last seven days on the body. `work` and `stretch` are 0 to 1 per muscle, `work_raw` in
  push-up equivalents, `stretch_raw` in seconds held, `neglected` the three muscles that got least. The abs
  are `upper abs` and `lower abs`; an overview from before December 2026 has one `abs`.
- `timeline`: four weeks by muscle group. `first` is the first date, `days` the count. `work` and `sets`
  hold a list per group (`push`, `pull`, `legs`, `core`), one number a day. A set counts for the groups
  it mainly works. `sessions` is `[{day, what, groups}]` with `day` an index into those lists, `moves`
  the move behind most of each group's sets, `recent` the last seven days newest first as
  `{date, sets, lines}`.
- `plan`: today from the weekly split. `focus`, `label`, `reason`, `rest`, `gentle`, `moves` (the day's own, one from each
  family, what it still owes first), `round` (the same split into `done` and `left`, and `next`, the next card's move; null
  on a rest day), `list` (every move that takes turns, `[{id, group, family, daily, needs}]` with `daily` true when the family comes
  up every day and `needs` the gear it lacks), `families` (the family of every move pushup knows), `daily_families`, `stretches`, `needs` (the gear
  every other move lacks), `week` (the same by date for the next seven
  days), and `hurting_muscles` and `hurting_tendons`, the spots he said hurt. `recovery` is the config's
  setting: `reported`, or `estimated`, the only one where `sore_parts` and `sore_tendons` (guessed
  from the log) are ever filled.
- `challenge`: null outside the challenge, otherwise `day`, `days`, `start`, `done` and `target` (push-ups),
  `left`, `deadline` (unix time), `bss` and `rows` (`sets` of `cap` today, `goal`), `feet_up`,
  `stretching`, `history` (`[{day, done, target, trained}]`), `trained` (today's sessions that count as
  the day's training, described; while it isn't empty no cards come).

## The inbox

Each writer keeps its own file, `~/.local/state/pushup-inbox/<writer>.jsonl` on the standby box, and only
appends to it. pushup reads every file there as part of its log: a real session makes the rest of its day a rest
day, and the receipts and the overview count it all. With `recovery = "estimated"` the cards also
steer around muscles a session tired.

    {"id": "hc-7f3a", "ts": 1793900000, "result": "session", "activity": "climbing", "minutes": 90, "effort": "hard", "source": "health-connect"}
    {"id": "ph-0912", "ts": 1793903600, "result": "manual", "exercise": "inverted rows", "did": 10, "source": "phone"}

- Only `session` and `manual` lines count. A `ts` in the future or before 2020, more than a day of
  `minutes`, or a `did` that isn't a whole number from 1 to 1000 makes the line count for nothing.
- `id` makes a line count once, across files too. Give every line one; a line without it is matched
  on its time, result and name.
- A session of an activity this box already logged that day, with `pushup train`, counts once: the
  one logged here wins.
- `exercise` goes through the catalog's names and aliases, so `rows` is inverted rows; `catalog.RENAMED` maps old names such as `body rows` on read. Use the
  `EXERCISES` and `STRETCHES` keys where you can.
- An `activity` pushup doesn't know counts as `other` and keeps its own name for display, so map
  Health Connect's types to the `ACTIVITIES` keys where one fits. A missing or unknown `effort` is `normal`.
- `source` defaults to the file's name.

### Sets in sessions, from Diablo

The hub's `workout_log` tool and the app's Workout room write one `manual` line per set, so every
set counts as a set here with no change to pushup. Two more fields group them into a session, a
few sets of one exercise:

    {"id": "diablo-1a2b3c4d5e6f", "ts": 1793903600, "logged": 1793903600, "result": "manual", "exercise": "push-ups", "did": 12, "session_id": "s-0a1b2c3d4e", "set_no": 1, "source": "app"}
    {"id": "diablo-6f5e4d3c2b1a", "ts": 1793903690, "logged": 1793903690, "result": "manual", "exercise": "push-ups", "did": 10, "session_id": "s-0a1b2c3d4e", "set_no": 2, "source": "app"}
    {"id": "diablo-0f0e0d0c0b0a", "ts": 1793903800, "logged": 1793903800, "result": "close", "session_id": "s-0a1b2c3d4e", "source": "diablo"}

- `exercise` is always one id from `hub/parts/workout/exercises.py`, which uses the `EXERCISES` keys
  where pushup knows the move, so there are no near duplicates. Moves that never come up on a card
  (bench press, chin-ups, deadlifts and the rest) are in `catalog.LOGGED`, so a logged set lands on
  the muscles it worked instead of counting as push.
- `effort` (`easy`, `normal` or `hard`) on a `manual` line is how the set felt, from the app's
  Workout page. pushup keeps it as it keeps any other plain field; the hub's history and next
  suggestion read it.
- A session stays open until a `close` line names it or `workout.session_gap_min` (20) minutes
  pass without a set. pushup ignores `close` lines, since only `session` and `manual` count.
- Older lines without `session_id` still count and still show, each as a session of one set.

### A rest after a set said to Diablo

"I did 5 of these" logs the set as above, then the hub writes a `rest_timer` line, unless the set
was from earlier (`minutes_ago`), it was the session's last set (`workout.sets`, 3), or the rest
would run into the night (from `workout.day_ends`, 3, to 07:00):

    {"id": "diablo-2b3c4d5e6f7a", "ts": 1793903700, "logged": 1793903700, "result": "rest_timer", "until": 1793904000, "minutes": 5, "exercise": "push-ups", "session_id": "s-0a1b2c3d4e", "set_no": 3, "sets": 3, "did": 10, "timed": 0, "source": "diablo"}

- `until` is when the rest ends: 5 minutes, or `rest_minutes` when he names another length.
- pushup's daemon shows the newest one it has not shown yet as the rest bubble, then set `set_no`'s
  card. A set logged on that card rests again, until `sets` are done. A newer `rest_timer` takes
  over from one still running, so saying the next set early starts that rest instead.
- It never counts as training: `read_inbox` leaves it out of the entries.

Settings changed by voice (workout_config) are config lines. Every one newer than the last applied is applied, oldest
first, within seconds of syncing in:

    {"id": "diablo-3c4d5e6f7a8b", "ts": 1793903800, "logged": 1793903800, "result": "config", "add": ["wall sit"], "remove": ["dips"], "source": "diablo"}

- `add` and `remove` change the list, or the stretches for a stretch. The last move left stays.
- `split`, `goals` and `gear` replace those settings; a partial `split` only changes the days it names.
- `earliest` (`"12:00"`) is the time of day before which no card comes up by itself.
