# The standby hub

The always-on hub is the primary and the only writer of record. A second box runs the same `hub/`
code as a standby so the phone still reaches Diablo when the primary is off. Issue #11.

## Roles

A hub is a standby when its config.toml has a `[standby]` table with `primary`, the primary's URL.
A standby never starts the Telegram bot and never runs the T3 Code watchers, so exactly one
host polls Telegram: the primary. Telegram is down while the primary is down; the phone is the way in.

## States

| State | When | `/v1/health` | Writes |
|---|---|---|---|
| mirror | the primary answers | 503 | none |
| active | the primary missed 6 probes in a row, 10 s apart | 200 | `/v1/chat`, `PUT /v1/sections`, `/v1/facts`, `/v1/messages`, `/v1/artifacts/…` |
| draining | the primary passed 2 probes in a row while active | 503 | none |

`GET /v1/standby/status` answers in every state, without a token, and says which state the
host is in, when the last snapshot came, and how many writes wait for the primary. `GET /v1/proof` answers in
every state too (docs/api.md, The hub proves itself).

The primary and the standby both have to run a version with `/v1/proof` before an app proves its token at either. An app
that did it once asks it of both from then on, so neither goes back to a version from before it.

## Data flow

In mirror the standby asks the primary every 60 s for what changed. The first time that happens the
primary starts a log, the table `changes` (hub/changes.py): triggers write one line for every row
added, changed or taken out, with a random mark. `GET /v1/standby/changes` sends the rows behind the
lines after the standby's own last one, and the standby writes them in one transaction and checks that
every table holds as many rows as on the primary. A device's `last_seen` is not logged, so on the
standby it is as old as the last whole copy.

It takes a whole copy instead, `GET /v1/standby/snapshot`, for its first one, every 8 hours, after it
served, and whenever the two went apart: the primary answers 409 when it does not hold the standby's
last line with that mark (a write on the standby, a primary restored from a backup or cut off by a
power loss, a standby too far behind), and the standby refuses changes that do not fit or add up. An
older primary has no such route and an older standby never asks for it, so those pairs keep to whole
copies. The primary answers with a `VACUUM INTO` copy of diablo.db, or 304 when nothing changed, and
the standby swaps the copy in. The copy comes in chunks with its full size in `X-Snapshot-Size`:
a primary that starts stopping mid-send ends it early, or answers 503 with `X-Hub-Restarting` before it
starts one, and the standby throws a short copy away or skips that pull, and pulls again next minute. A standby that never got a snapshot never goes active.

Going active, the standby moves its message id counter to the next whole million at least a
million above the highest id it has seen. The phone keys messages by hub id and pulls with an
id cursor, so ids the primary has never used keep its history consistent across both hosts. It also
clears the primary's Claude session ids, which do not exist on the standby, and leaves each
conversation a one time handover note with its last few messages, so the fresh session knows
where it was.

Scheduled work (docs/api.md) is mirrored with its history, and none of it runs here: the reminder service posts to the
primary only, and the loop that tries a run again never starts on a standby. Each run also carries the box that began
it, so a copy of the database never takes one up. An occurrence that comes due while the primary is down waits in the
reminder service and is made once when the primary is back.

The watermark lives in `standby.json` beside the database, so a restart mid outage keeps the
queue.

## Failback

Draining waits for running turns, closes the brain sessions, and posts every message from the
watermark up, every new fact and the section list to `POST /v1/standby/replay` on the primary. The
primary keeps the ids and times, skips rows it already has, stores a clashing id under a new one,
merges sections newest edit wins, raises the usual message events, and leaves each changed
conversation a handover note saying what the standby said. The artifacts it changed go first, one by one (docs/artifacts.md). Only then does the standby take a
fresh snapshot and go back to mirror. A failed replay stays in draining and retries on the
next probe; if the primary goes down again the standby goes active with the same queue.

## Known gap

A Telegram line the primary stores between coming back and the replay finishing gets an id below
the phone's cursor, so the phone does not show it. It is in the primary's history and the brain
sees it.

## Running it

- `deploy/ship-standby.sh` ships hub/ and web/ to `~/diablo-hub` on the standby box, makes the venv,
  copies the primary's config.toml once with the `[standby]` table added, and restarts the user unit
  `diablo-standby.service`.
- `journalctl --user -u diablo-standby` on the standby box shows the state changes.
